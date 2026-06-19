"""
Servicio de integración con Correo Argentino.

## Tracking (consulta)
- Consulta es siempre **a pedido** (no hay workers/cron).
- Resultado se cachea sólo en el `MovimientoEnvio` que la disparó.
- NO modifica `pedido.estado_envio` ni el flujo manual.

## Etiquetas (generación)
- Genera un envío en el sistema OER de Correo Argentino vía web scraping.
- Requiere datos del remitente configurados en ConfiguracionIntegraciones.
- Devuelve número de seguimiento y PDF de la etiqueta.

La configuración (URL, timeout, etc.) se lee desde
`ConfiguracionIntegraciones`, configurable desde Ajustes → Integraciones.
Si no hay configuración, se usan valores por defecto.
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
    '(KHTML, like Gecko) Chrome/124.0 Safari/537.36 Koux Flexible/1.0'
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


# ─────────────── Config del remitente ───────────────


def _get_remitente_config() -> dict:
    """Lee los datos del remitente desde ConfiguracionIntegraciones (singleton)."""
    from produccion.models import ConfiguracionIntegraciones
    cfg = ConfiguracionIntegraciones.get_solo()
    return {
        'nombre': cfg.correo_remitente_nombre.strip(),
        'domicilio': cfg.correo_remitente_domicilio.strip(),
        'cp': cfg.correo_remitente_cp.strip(),
        'localidad': cfg.correo_remitente_localidad.strip(),
        'provincia': cfg.correo_remitente_provincia.strip(),
        'telefono': cfg.correo_remitente_telefono.strip(),
        'cuit': cfg.correo_remitente_cuit.strip(),
        'email': cfg.correo_remitente_email.strip(),
        'oer_url': cfg.correo_oer_url.strip() or DEFAULT_PRELOAD_URL,
        'servicio_tipo': cfg.correo_servicio_tipo.strip() or 'Paquete Postal',
        'timeout': cfg.correo_tracking_timeout_s or DEFAULT_TIMEOUT_S,
        'user_agent': cfg.correo_tracking_user_agent.strip() or DEFAULT_USER_AGENT,
    }


# ─────────────── Parsers de respuesta OER ───────────────


class _CorreoOerParser(HTMLParser):
    """
    Extrae número de seguimiento y URL del PDF de etiqueta desde la respuesta
    HTML del formulario OER de Correo Argentino.

    Busca patrones como:
    - "N[°º] de seguimiento[:]? XX123456789AR"
    - href=".../formularios/etiqueta/..." o href="...pdf..."
    """

    TRACKING_RE = re.compile(r'[A-Z]{2}\d{9}AR')

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tracking_number: str = ''
        self.pdf_url: str = ''
        self._current_tag: str = ''

    def handle_starttag(self, tag, attrs):
        self._current_tag = tag.lower()
        if tag == 'a':
            for name, val in attrs:
                if name == 'href' and val:
                    href = val.strip()
                    if 'etiqueta' in href.lower() or href.lower().endswith('.pdf'):
                        # Relative URL → absolute
                        if href.startswith('/'):
                            self.pdf_url = 'https://www.correoargentino.com.ar' + href
                        elif not href.startswith('http'):
                            self.pdf_url = 'https://www.correoargentino.com.ar/' + href.lstrip('/')
                        else:
                            self.pdf_url = href

    def handle_data(self, data):
        text = data.strip()
        if not text:
            return
        # Buscar tracking number en el texto
        if not self.tracking_number:
            m = self.TRACKING_RE.search(text)
            if m:
                self.tracking_number = m.group(0)

    def handle_endtag(self, tag):
        self._current_tag = ''


def _parse_oer_response(html: str) -> dict:
    """
    Parsea la respuesta HTML del formulario OER.

    Returns:
        {
            'tracking_number': str (vacío si no se encuentra),
            'pdf_url': str (vacío si no se encuentra),
        }
    """
    if not html:
        return {'tracking_number': '', 'pdf_url': ''}

    parser = _CorreoOerParser()
    try:
        parser.feed(html)
    except Exception:
        logger.exception('Falla parseando respuesta OER de Correo Argentino')
        return {'tracking_number': '', 'pdf_url': ''}

    return {
        'tracking_number': parser.tracking_number,
        'pdf_url': parser.pdf_url,
    }


# ─────────────── API: generación de etiquetas ───────────────


def generar_etiqueta(datos_envio: dict) -> dict:
    """
    Genera una etiqueta de envío en Correo Argentino vía formulario OER.

    Utiliza los datos del remitente configurados en
    ``ConfiguracionIntegraciones`` (Ajustes → Integraciones).

    Args:
        datos_envio: {
            'destinatario_nombre': str,
            'destinatario_domicilio': str,
            'destinatario_cp': str,
            'destinatario_localidad': str,
            'destinatario_provincia': str,
            'destinatario_telefono': str,
            'destinatario_email': str ('', opcional),
            'peso_gramos': int,            # peso del paquete en gramos
            'alto_cm': float | '',         # opcional
            'ancho_cm': float | '',        # opcional
            'largo_cm': float | '',        # opcional
            'servicio': str,               # tipo de servicio (usa default si vacío)
            'valor_declarado': float | '', # opcional
            'observaciones': str,          # opcional
        }

    Returns:
        {
            'ok': bool,
            'numero_seguimiento': str,
            'etiqueta_pdf_url': str,        # URL original del PDF en CA
            'etiqueta_pdf_bytes': bytes,    # contenido del PDF descargado
            'consultado_en': datetime,
            'error': str,
        }
    """
    consultado_en = timezone.now()
    rem = _get_remitente_config()

    if not rem['nombre']:
        return {
            'ok': False,
            'numero_seguimiento': '',
            'etiqueta_pdf_url': '',
            'etiqueta_pdf_bytes': b'',
            'consultado_en': consultado_en,
            'error': 'Faltan datos del remitente. Configuralos en Ajustes → Integraciones.',
        }

    nombre = (datos_envio.get('destinatario_nombre') or '').strip()
    domicilio = (datos_envio.get('destinatario_domicilio') or '').strip()
    cp = (datos_envio.get('destinatario_cp') or '').strip()
    localidad = (datos_envio.get('destinatario_localidad') or '').strip()
    provincia = (datos_envio.get('destinatario_provincia') or '').strip()
    telefono = (datos_envio.get('destinatario_telefono') or '').strip()

    if not all([nombre, domicilio, cp, localidad, provincia, telefono]):
        return {
            'ok': False,
            'numero_seguimiento': '',
            'etiqueta_pdf_url': '',
            'etiqueta_pdf_bytes': b'',
            'consultado_en': consultado_en,
            'error': 'Faltan datos del destinatario (nombre, domicilio, CP, localidad, provincia, teléfono).',
        }

    peso_gramos = int(datos_envio.get('peso_gramos') or 0)
    if peso_gramos <= 0:
        return {
            'ok': False,
            'numero_seguimiento': '',
            'etiqueta_pdf_url': '',
            'etiqueta_pdf_bytes': b'',
            'consultado_en': consultado_en,
            'error': 'El peso debe ser mayor a 0 gramos.',
        }

    oer_url = rem['oer_url']
    timeout = rem['timeout']
    user_agent = rem['user_agent']

    headers = {
        'User-Agent': user_agent,
        'Accept': 'text/html,application/xhtml+xml,application/json,*/*;q=0.9',
        'Accept-Language': 'es-AR,es;q=0.9,en;q=0.8',
        'Origin': 'https://www.correoargentino.com.ar',
        'Referer': oer_url,
    }

    # Armar datos del formulario OER
    form_data = {
        # Remitente
        'remitente_nombre': rem['nombre'],
        'remitente_domicilio': rem['domicilio'],
        'remitente_cp': rem['cp'],
        'remitente_localidad': rem['localidad'],
        'remitente_provincia': rem['provincia'],
        'remitente_telefono': rem['telefono'],
        'remitente_cuit': rem['cuit'],
        'remitente_email': rem['email'],
        # Destinatario
        'destinatario_nombre': nombre,
        'destinatario_domicilio': domicilio,
        'destinatario_cp': cp,
        'destinatario_localidad': localidad,
        'destinatario_provincia': provincia,
        'destinatario_telefono': telefono,
        'destinatario_email': (datos_envio.get('destinatario_email') or '').strip(),
        # Paquete (enviar gramos y kg por si el formulario espera cualquiera)
        'peso_gramos': str(peso_gramos),
        'peso_kg': str(peso_gramos / 1000),
        'peso': str(peso_gramos / 1000),
        'alto': str(datos_envio.get('alto_cm') or ''),
        'ancho': str(datos_envio.get('ancho_cm') or ''),
        'largo': str(datos_envio.get('largo_cm') or ''),
        # Servicio
        'servicio': (datos_envio.get('servicio') or rem['servicio_tipo']).strip(),
        'valor_declarado': str(datos_envio.get('valor_declarado') or ''),
        'observaciones': (datos_envio.get('observaciones') or '')[:500],
    }

    try:
        with requests.Session() as session:
            session.headers.update(headers)
            try:
                session.get(oer_url, timeout=timeout)
            except requests.RequestException:
                logger.debug('Preload OER falló (continuamos)')

            response = session.post(
                oer_url,
                data=form_data,
                timeout=timeout,
            )
        response.raise_for_status()
    except requests.Timeout:
        return {
            'ok': False,
            'numero_seguimiento': '',
            'etiqueta_pdf_url': '',
            'etiqueta_pdf_bytes': b'',
            'consultado_en': consultado_en,
            'error': 'Tiempo de espera agotado al generar etiqueta en Correo Argentino',
        }
    except requests.RequestException as exc:
        return {
            'ok': False,
            'numero_seguimiento': '',
            'etiqueta_pdf_url': '',
            'etiqueta_pdf_bytes': b'',
            'consultado_en': consultado_en,
            'error': f'Error de red al generar etiqueta en Correo Argentino: {exc}'[:240],
        }

    # Parsear respuesta
    parsed = _parse_oer_response(response.text)
    tracking = parsed['tracking_number']
    pdf_url = parsed['pdf_url']

    if not tracking:
        # Verificar si hay mensaje de error en la respuesta
        html_lower = response.text.lower()
        if 'error' in html_lower or 'disculpe' in html_lower or 'no se pudo' in html_lower:
            return {
                'ok': False,
                'numero_seguimiento': '',
                'etiqueta_pdf_url': '',
                'etiqueta_pdf_bytes': b'',
                'consultado_en': consultado_en,
                'error': 'Correo Argentino rechazó la solicitud. Revisá los datos del remitente y destinatario.',
            }
        return {
            'ok': False,
            'numero_seguimiento': '',
            'etiqueta_pdf_url': '',
            'etiqueta_pdf_bytes': b'',
            'consultado_en': consultado_en,
            'error': 'No se pudo obtener el número de seguimiento de la respuesta de Correo Argentino.',
        }

    # Descargar PDF de la etiqueta (si hay URL)
    pdf_bytes = b''
    if pdf_url:
        try:
            pdf_resp = requests.get(
                pdf_url,
                headers={
                    'User-Agent': user_agent,
                    'Referer': oer_url,
                },
                timeout=timeout,
            )
            if pdf_resp.status_code == 200:
                pdf_bytes = pdf_resp.content
        except requests.RequestException:
            logger.warning(f'No se pudo descargar el PDF de etiqueta desde {pdf_url}')

    return {
        'ok': True,
        'numero_seguimiento': tracking,
        'etiqueta_pdf_url': pdf_url,
        'etiqueta_pdf_bytes': pdf_bytes,
        'consultado_en': consultado_en,
        'error': '',
    }
