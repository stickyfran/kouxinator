"""
Lógica de exportación a Google Sheets.
Genera 4 hojas: Ventas 90d, Modelos en Stock, Cortes en Talleres, Pedidos en Talleres.
"""
import json
import logging
from datetime import timedelta
from decimal import Decimal

import gspread
from google.oauth2.service_account import Credentials

from django.db.models import Count, Q
from django.utils import timezone

logger = logging.getLogger(__name__)

SCOPES = [
    'https://www.googleapis.com/auth/spreadsheets',
    'https://www.googleapis.com/auth/drive',
]


def _get_client(credenciales_json: str) -> gspread.Client:
    """Autentica con las credenciales de service account y devuelve el cliente gspread."""
    info = json.loads(credenciales_json)
    creds = Credentials.from_service_account_info(info, scopes=SCOPES)
    return gspread.authorize(creds)


def _dec(val) -> str:
    """Convierte Decimal/None a string limpio para la hoja."""
    if val is None:
        return ''
    if isinstance(val, Decimal):
        return str(val.quantize(Decimal('0.01')))
    return str(val)


def _fecha(dt) -> str:
    """Formatea datetime a string legible."""
    if dt is None:
        return ''
    return dt.strftime('%d/%m/%Y %H:%M')


def _fecha_corta(dt) -> str:
    if dt is None:
        return ''
    return dt.strftime('%d/%m/%Y')


# ──────────────────────────────────────────────────────────────
# Sheet builders
# ──────────────────────────────────────────────────────────────

def _build_ventas_90d() -> list[list[str]]:
    """Ventas de los últimos 90 días."""
    from django.db.models import Prefetch
    from ventas.models import Pedido, DetallePedido
    from ventas.report_views import _metodo_pago_display_pedido

    hace_90 = timezone.now() - timedelta(days=90)
    pedidos = (
        Pedido.objects
        .filter(fecha_creacion__gte=hace_90)
        .select_related('canal', 'estado_logistico', 'cliente', 'metodo_pago')
        .prefetch_related(
            Prefetch(
                'items',
                queryset=DetallePedido.objects.filter(is_deleted=False).select_related('metodo_pago'),
            ),
        )
        .annotate(n_items=Count('items', filter=Q(items__is_deleted=False)))
        .order_by('-fecha_creacion')
    )

    rows = [[
        'Pedido #', 'Fecha', 'Canal', 'Estado', 'Cliente', 'Comprador',
        'Método Pago', 'Moneda', 'Monto Total', 'Items', 'Notas',
    ]]
    for p in pedidos:
        n_items = p.n_items
        monedas = set()
        for it in p.items.all():
            if not it.is_deleted:
                monedas.add(it.moneda_pago or 'ARS')
        if len(monedas) == 1:
            moneda_col = list(monedas)[0]
        elif len(monedas) > 1:
            moneda_col = 'mixto'
        else:
            moneda_col = p.moneda_pago or ''
        rows.append([
            str(p.pk),
            _fecha(p.fecha_creacion),
            str(p.canal) if p.canal else '',
            str(p.estado_logistico) if p.estado_logistico else '',
            str(p.cliente) if p.cliente else '',
            p.nombre_comprador,
            _metodo_pago_display_pedido(p),
            moneda_col,
            _dec(p.monto_total),
            str(n_items),
            p.notas[:200] if p.notas else '',
        ])
    return rows


def _build_modelos_stock() -> list[list[str]]:
    """Todos los modelos que tienen al menos 1 unidad en Stock disponible (local)."""
    from produccion.models import Modelo, q_stock_disponible_local

    modelos = (
        Modelo.objects
        .select_related('taller_corte', 'taller_confeccion')
        .annotate(
            en_stock=Count('unidades', filter=q_stock_disponible_local('unidades__')),
        )
        .filter(en_stock__gt=0)
        .order_by('nombre', 'talle', 'color')
    )

    rows = [[
        'Modelo', 'Talle', 'Color', 'Género', 'Precio Lista',
        'Unidades en Stock', 'Taller Corte', 'Taller Confección',
    ]]
    for m in modelos:
        rows.append([
            m.nombre,
            m.talle,
            m.color,
            m.get_genero_display(),
            _dec(m.precio_lista),
            str(m.en_stock),
            str(m.taller_corte) if m.taller_corte else '',
            str(m.taller_confeccion) if m.taller_confeccion else '',
        ])
    return rows


def _build_cortes_talleres() -> list[list[str]]:
    """Unidades en etapa de corte (PENDIENTE, CORTE, CORTE_LISTO) en talleres."""
    from produccion.models import UnidadFisica

    unidades = (
        UnidadFisica.objects
        .filter(estado_produccion__in=['PENDIENTE', 'CORTE', 'CORTE_LISTO'])
        .select_related('modelo', 'taller_corte')
        .order_by('estado_produccion', '-fecha_creacion')
    )

    rows = [[
        'Unidad #', 'Modelo', 'Talle', 'Color', 'Estado',
        'Taller Corte', 'Costo Corte', 'Pagado', 'Fecha Corte', 'Fecha Creación',
    ]]
    for u in unidades:
        rows.append([
            str(u.pk),
            u.modelo.nombre,
            u.modelo.talle,
            u.modelo.color,
            u.get_estado_produccion_display(),
            str(u.taller_corte) if u.taller_corte else '',
            _dec(u.costo_corte_real),
            'Sí' if u.pagado_corte else 'No',
            _fecha(u.fecha_corte),
            _fecha(u.fecha_creacion),
        ])
    return rows


def _build_pedidos_talleres() -> list[list[str]]:
    """Unidades actualmente en talleres (CORTE, CORTE_LISTO, CONFECCION)."""
    from produccion.models import UnidadFisica

    unidades = (
        UnidadFisica.objects
        .filter(estado_produccion__in=['CORTE', 'CORTE_LISTO', 'CONFECCION'])
        .select_related('modelo', 'taller_corte', 'taller_confeccion')
        .order_by('estado_produccion', '-fecha_creacion')
    )

    rows = [[
        'Unidad #', 'Modelo', 'Talle', 'Color', 'Estado',
        'Taller Corte', 'Taller Confección', 'Costo Corte', 'Costo Confección',
        'Pagado Corte', 'Pagado Confección', 'Fecha Corte', 'Fecha Confección',
    ]]
    for u in unidades:
        rows.append([
            str(u.pk),
            u.modelo.nombre,
            u.modelo.talle,
            u.modelo.color,
            u.get_estado_produccion_display(),
            str(u.taller_corte) if u.taller_corte else '',
            str(u.taller_confeccion) if u.taller_confeccion else '',
            _dec(u.costo_corte_real),
            _dec(u.costo_confeccion_real),
            'Sí' if u.pagado_corte else 'No',
            'Sí' if u.pagado_confeccion else 'No',
            _fecha(u.fecha_corte),
            _fecha(u.fecha_confeccion),
        ])
    return rows


# ──────────────────────────────────────────────────────────────
# Función principal
# ──────────────────────────────────────────────────────────────

SHEETS_CONFIG = [
    ('Ventas 90 días', _build_ventas_90d),
    ('Modelos en Stock', _build_modelos_stock),
    ('Cortes en Talleres', _build_cortes_talleres),
    ('Pedidos en Talleres', _build_pedidos_talleres),
]


def exportar_a_gsheets() -> str:
    """
    Ejecuta la exportación completa a Google Sheets.
    Devuelve string vacío si éxito, o mensaje de error.
    """
    from produccion.models import ConfiguracionGSheets

    config = ConfiguracionGSheets.get_solo()

    if not config.credenciales_json.strip():
        return 'No se configuraron las credenciales de Google (JSON vacío).'
    if not config.spreadsheet_id.strip():
        return 'No se configuró el ID del Spreadsheet.'

    try:
        client = _get_client(config.credenciales_json)
        spreadsheet = client.open_by_key(config.spreadsheet_id.strip())

        existing_sheets = {ws.title: ws for ws in spreadsheet.worksheets()}

        for sheet_title, builder in SHEETS_CONFIG:
            rows = builder()

            if sheet_title in existing_sheets:
                ws = existing_sheets[sheet_title]
                ws.clear()
            else:
                ws = spreadsheet.add_worksheet(title=sheet_title, rows=len(rows), cols=len(rows[0]) if rows else 1)

            if rows:
                ws.update(rows, value_input_option='USER_ENTERED')

        # Borrar la hoja "Sheet1" por defecto si existe y hay otras hojas
        all_sheets = spreadsheet.worksheets()
        if len(all_sheets) > len(SHEETS_CONFIG):
            for ws in all_sheets:
                if ws.title == 'Sheet1' or (ws.title == 'Hoja 1'):
                    spreadsheet.del_worksheet(ws)

        config.ultimo_export = timezone.now()
        config.ultimo_error = ''
        config.save()
        logger.info('Exportación a Google Sheets completada exitosamente.')
        return ''

    except Exception as e:
        error_msg = str(e)
        config.ultimo_error = error_msg
        config.save(update_fields=['ultimo_error'])
        logger.error('Error exportando a Google Sheets: %s', error_msg)
        return error_msg
