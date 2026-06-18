"""
Servicio de consulta de tracking de Correo Argentino.

Diseño:
- Consulta es siempre **a pedido** (no hay workers/cron).
- Resultado se cachea sólo en el `MovimientoEnvio` que la disparó.
- NO modifica `pedido.estado_envio` ni el flujo manual.
- La configuración (URL, timeout, etc.) se lee desde
  `ConfiguracionIntegraciones`, configurable desde Ajustes → Integraciones.
  Si no hay configuración, se usan valores por defecto.

Resultado:
    {
        'estado': str,
        'eventos': [{'fecha': str, 'estado': str, 'sucursal': str}],
        'consultado_en': datetime,
        'error': str | '',
    }
"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime
from html.parser import HTMLParser
from typing import Optional

import requests
from django.utils import timezone

logger = logging.getLogger(__name__)


# ─────────────── Defaults ───────────────

DEFAULT_TRACKING_URL = (
    'https://www.correoargentino.com.ar/formularios/ondnc'
)
DEFAULT_PRELOAD_URL = (
    'https://www.correoargentino.com.ar/formularios/oer'
)
DEFAULT_TIMEOUT_S = 12
DEFAULT_USER_AGENT = (
    'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 '
    '(KHTML, like Gecko) Chrome/124.0 Safari/537.36 Kouxinator/1.0'
)


def _get_config():
    """Lee la configuración desde ConfiguracionIntegraciones (singleton)."""
    from produccion.models import ConfiguracionIntegraciones
    cfg = ConfiguracionIntegraciones.get_solo()
    return {
        'track_url': cfg.correo_tracking_url.strip() or DEFAULT_TRACKING_URL,
        'preload_url': cfg.correo_tracking_preload_url.strip() or DEFAULT_PRELOAD_URL,
        'timeout': cfg.correo_tracking_timeout_s or DEFAULT_TIMEOUT_S,
        'user_agent': cfg.correo_tracking_user_agent.strip() or DEFAULT_USER_AGENT,
    }


# ─────────────── Parsers ───────────────


class _CorreoTablaParser(HTMLParser):
    """
    Extrae filas {fecha, estado, sucursal} de la tabla HTML de eventos del
    formulario de Correo Argentino. Tolerante a cambios menores: cualquier
    `<table>` con al menos 3 columnas por fila se considera candidato.
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.in_table = False
        self.in_row = False
        self.in_cell = False
        self.current_row: list[str] = []
        self.current_cell_chunks: list[str] = []
        self.tables: list[list[list[str]]] = []
        self.current_table: list[list[str]] = []

    def handle_starttag(self, tag, attrs):
        if tag == 'table':
            self.in_table = True
            self.current_table = []
        elif tag == 'tr' and self.in_table:
            self.in_row = True
            self.current_row = []
        elif tag in ('td', 'th') and self.in_row:
            self.in_cell = True
            self.current_cell_chunks = []

    def handle_endtag(self, tag):
        if tag == 'table' and self.in_table:
            if self.current_table:
                self.tables.append(self.current_table)
            self.in_table = False
            self.current_table = []
        elif tag == 'tr' and self.in_row:
            if self.current_row:
                self.current_table.append(self.current_row)
            self.in_row = False
            self.current_row = []
        elif tag in ('td', 'th') and self.in_cell:
            text = ' '.join(' '.join(self.current_cell_chunks).split()).strip()
            self.current_row.append(text)
            self.in_cell = False
            self.current_cell_chunks = []

    def handle_data(self, data):
        if self.in_cell:
            self.current_cell_chunks.append(data)


def _normalize_event(row: list[str]) -> Optional[dict]:
    """Convierte una fila de tabla (>=3 columnas) en un dict de evento."""
    cleaned = [c.strip() for c in row if c is not None]
    cleaned = [c for c in cleaned if c]
    if len(cleaned) < 2:
        return None

    fecha = cleaned[0]
    sucursal = cleaned[-1] if len(cleaned) >= 3 else ''
    if len(cleaned) >= 3:
        estado = ' / '.join(cleaned[1:-1])
    else:
        estado = cleaned[1]

    if not re.search(r'\d', fecha) and not estado:
        return None
    return {'fecha': fecha, 'estado': estado, 'sucursal': sucursal}


def _parse_html_eventos(html: str) -> list[dict]:
    """Extrae eventos desde un HTML completo. Si no encuentra nada, devuelve []."""
    if not html:
        return []
    parser = _CorreoTablaParser()
    try:
        parser.feed(html)
    except Exception:  # pragma: no cover — parser tolerante
        logger.exception('Falla parseando HTML de Correo Argentino')
        return []

    candidate_rows: list[list[str]] = []
    for table in parser.tables:
        for row in table:
            if len(row) < 2:
                continue
            if any(re.search(r'\d{1,2}[/-]\d{1,2}', c) for c in row):
                candidate_rows.append(row)

    eventos: list[dict] = []
    for row in candidate_rows:
        ev = _normalize_event(row)
        if ev:
            eventos.append(ev)
    return eventos


def _parse_json_eventos(payload) -> list[dict]:
    """Soporta respuestas JSON con distintas formas habituales."""
    if not payload:
        return []
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except (TypeError, ValueError):
            return []

    if isinstance(payload, dict):
        for key in ('events', 'eventos', 'tracking', 'data', 'history'):
            value = payload.get(key)
            if isinstance(value, list) and value:
                items = value
                break
        else:
            items = []
    elif isinstance(payload, list):
        items = payload
    else:
        return []

    eventos: list[dict] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        fecha = (
            it.get('fecha') or it.get('date') or it.get('fechaEvento')
            or it.get('fecha_evento') or ''
        )
        estado = (
            it.get('estado') or it.get('descripcion') or it.get('description')
            or it.get('motivo') or it.get('status') or ''
        )
        sucursal = (
            it.get('sucursal') or it.get('oficina') or it.get('location')
            or it.get('lugar') or ''
        )
        if not (fecha or estado):
            continue
        eventos.append({
            'fecha': str(fecha),
            'estado': str(estado),
            'sucursal': str(sucursal),
        })
    return eventos


# ─────────────── API pública ───────────────


def consultar_estado(numero_seguimiento: str) -> dict:
    """
    Consulta el estado de un envío a Correo Argentino.

    La configuración (URL, timeout, User-Agent) se lee desde
    ConfiguracionIntegraciones, configurable desde Ajustes → Integraciones.

    Devuelve siempre la misma estructura de dict, incluso ante errores. El
    llamador es responsable de persistir el resultado donde corresponda.
    """
    numero = (numero_seguimiento or '').strip()
    consultado_en = timezone.now()

    if not numero:
        return {
            'estado': '',
            'eventos': [],
            'consultado_en': consultado_en,
            'error': 'Sin número de seguimiento',
        }

    cfg = _get_config()
    track_url = cfg['track_url']
    preload_url = cfg['preload_url']
    timeout = cfg['timeout']

    headers = {
        'User-Agent': cfg['user_agent'],
        'Accept': 'text/html,application/xhtml+xml,application/json,*/*;q=0.9',
        'Accept-Language': 'es-AR,es;q=0.9,en;q=0.8',
        'Origin': 'https://www.correoargentino.com.ar',
        'Referer': preload_url,
        'X-Requested-With': 'XMLHttpRequest',
    }

    try:
        with requests.Session() as session:
            session.headers.update(headers)
            try:
                session.get(preload_url, timeout=timeout)
            except requests.RequestException:
                # El preload sirve para obtener cookies; si falla seguimos igual.
                logger.debug('Preload Correo Argentino falló (continuamos)')

            response = session.post(
                track_url,
                data={
                    'cubicacion': '',
                    'imposiciones': numero,
                    'numero': numero,
                    'tracking': numero,
                },
                timeout=timeout,
            )
        response.raise_for_status()
    except requests.Timeout:
        return {
            'estado': '',
            'eventos': [],
            'consultado_en': consultado_en,
            'error': 'Tiempo de espera agotado al consultar Correo Argentino',
        }
    except requests.RequestException as exc:
        return {
            'estado': '',
            'eventos': [],
            'consultado_en': consultado_en,
            'error': f'Error de red consultando Correo Argentino: {exc}'[:240],
        }

    eventos: list[dict] = []
    content_type = (response.headers.get('Content-Type') or '').lower()
    if 'json' in content_type:
        try:
            eventos = _parse_json_eventos(response.json())
        except ValueError:
            eventos = []

    if not eventos:
        eventos = _parse_html_eventos(response.text)

    if not eventos:
        text = (response.text or '').strip()
        if not text or 'no se encontr' in text.lower() or 'sin resultados' in text.lower():
            return {
                'estado': '',
                'eventos': [],
                'consultado_en': consultado_en,
                'error': 'Correo Argentino no devolvió eventos para este número',
            }
        return {
            'estado': '',
            'eventos': [],
            'consultado_en': consultado_en,
            'error': 'No se pudo interpretar la respuesta de Correo Argentino',
        }

    estado_actual = (eventos[0].get('estado') or '').strip()
    return {
        'estado': estado_actual[:120],
        'eventos': eventos[:50],
        'consultado_en': consultado_en,
        'error': '',
    }
