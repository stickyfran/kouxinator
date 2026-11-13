"""Vistas: importar pedidos desde WooCommerce y Mercado Libre.

Solo se expone el flujo de **prefill** — los datos del pedido externo se
cargan en Venta rápida (cliente, envío, notas y canal), pero **no** se
insertan ítems automáticamente. El usuario decide manualmente si vende
desde stock o produce, como en cualquier venta.

NOTA sobre Mercado Libre:
La integración con ML ahora se maneja desde el plugin de WordPress
(que está en koux.com.ar). Django hace pull de las órdenes ML desde
el plugin WP via REST API con HMAC auth.
Las vistas OAuth directas están deprecadas. Usar la config en WP Admin.
"""
from __future__ import annotations

import threading

import re
import logging
from datetime import datetime
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.db.models import F
from django.http import JsonResponse, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST
from django.utils import timezone
from django.utils.dateparse import parse_datetime

logger = logging.getLogger(__name__)

from integrations.mercadolibre_pull import (
    MLPullConfig,
    MLPullError,
    fetch_and_process_shipment_label,
    parse_ml_label_error,
    pull_order_detail as ml_pull_order_detail,
    pull_orders as ml_pull_orders,
    trigger_sync,
    pull_claims,
    mark_claim_processed,
    pull_messages,
    mark_message_processed,
    reply_order_message,
    pull_unanswered_questions,
    reply_question,
)
from integrations.woocommerce import WooConfig, WooError, get_order as woo_get_order, list_orders, update_order_status
from koux_flexible.roles import permiso_required

from ventas.external_import_services import (
    mercadolibre_order_to_prefill,
    woo_order_to_prefill,
)
from ventas.models import (
    PedidoExternoVinculo,
    PedidoExternoIgnorado,
    MLPendingItem,
    MLOrderClaim,
    MLOrderMessage,
    MLQuestion,
)


# ── Argentina CP → Provincia matching ─────────────────────────
# Rango de códigos postales por provincia (primeros 2-4 dígitos)
_CP_PROVINCE_MAP: list[tuple[int, int, str, str]] = [
    (1000, 1499, 'CABA', 'Ciudad Autónoma de Buenos Aires'),
    (1600, 1899, 'B', 'Buenos Aires'),
    (2700, 2999, 'B', 'Buenos Aires'),
    (6000, 8599, 'B', 'Buenos Aires'),
    (4700, 5399, 'K', 'Catamarca'),
    (3500, 3799, 'H', 'Chaco'),
    (9100, 9399, 'U', 'Chubut'),
    (5000, 6299, 'X', 'Córdoba'),
    (3400, 3499, 'W', 'Corrientes'),
    (2800, 3299, 'E', 'Entre Ríos'),
    (3600, 3699, 'P', 'Formosa'),
    (4600, 4699, 'Y', 'Jujuy'),
    (6300, 6599, 'L', 'La Pampa'),
    (5300, 5399, 'F', 'La Rioja'),
    (5500, 5699, 'M', 'Mendoza'),
    (3300, 3399, 'N', 'Misiones'),
    (8300, 8399, 'Q', 'Neuquén'),
    (8300, 8599, 'R', 'Río Negro'),
    (4400, 4599, 'A', 'Salta'),
    (5400, 5499, 'J', 'San Juan'),
    (5700, 5899, 'D', 'San Luis'),
    (9000, 9499, 'Z', 'Santa Cruz'),
    (2000, 3599, 'S', 'Santa Fe'),
    (4200, 4399, 'G', 'Santiago del Estero'),
    (9410, 9420, 'V', 'Tierra del Fuego'),
    (4000, 4199, 'T', 'Tucumán'),
]


def _extract_cp(raw: str) -> int | None:
    """Extrae el código postal numérico de una dirección.
    Soportes: '1460', 'C1024CWN' → 1024, 'B1638ABC' → 1638, etc."""
    if not raw:
        return None
    # Buscar 3-5 dígitos consecutivos
    nums = re.findall(r'\d{3,5}', raw)
    if nums:
        return int(nums[0])
    return None


def _cp_to_province(cp: int) -> tuple[str, str] | None:
    """Retorna (letra, nombre_provincia) para un código postal argentino."""
    for lo, hi, letra, nombre in _CP_PROVINCE_MAP:
        if lo <= cp <= hi:
            return letra, nombre
    return None


@login_required
@permiso_required('ventas.crear')
def importaciones_hub(request):
    """Índice de importaciones externas."""
    cfg = WooConfig.from_db()
    woo_ok = bool((cfg.base_url or '').strip() and (cfg.consumer_key or (cfg.username and cfg.app_password)))
    ml_configured = False
    try:
        MLPullConfig.from_db()
        ml_configured = True
    except (MLPullError, Exception):
        pass
    # Count pending ML items without local model link
    ml_pending_count = 0
    if ml_configured:
        try:
            from .models import MLPendingItem
            ml_pending_count = MLPendingItem.objects.filter(resolved=False).count()
        except Exception:
            pass

    return render(request, 'ventas/importaciones_hub.html', {
        'woo_configured': woo_ok,
        'ml_configured': ml_configured,
        'ml_pending_count': ml_pending_count,
    })


@login_required
@permiso_required('ventas.crear')
def woocommerce_orders_list(request):
    try:
        cfg = WooConfig.from_db()
    except WooError as e:
        messages.error(request, str(e))
        return redirect('ventas:importaciones_hub')

    page = max(1, int(request.GET.get('page') or 1))
    try:
        orders, hdr = list_orders(cfg, page=page, per_page=50, order='desc', orderby='date')
    except WooError as e:
        messages.error(request, f'WooCommerce: {e}')
        orders, hdr = [], {}

    total_pages = int(hdr.get('X-WP-TotalPages') or 1)
    total = int(hdr.get('X-WP-Total') or len(orders))
    prev_page = page - 1 if page > 1 else None
    next_page = page + 1 if page < total_pages else None

    # ── IDs ya procesados ──
    vinculos = {
        v.external_id: v.pedido_id
        for v in PedidoExternoVinculo.objects.filter(source=PedidoExternoVinculo.SOURCE_WOOCOMMERCE)
    }
    ignored_ids = set(
        PedidoExternoIgnorado.objects.filter(source=PedidoExternoIgnorado.SOURCE_WOOCOMMERCE)
        .values_list('external_id', flat=True)
    )

    rows = []
    badge_counts = {'pending': 0, 'processing': 0, 'completed': 0, 'imported': 0, 'cancelled': 0}
    for o in orders:
        oid = str(o.get('id', ''))
        already = oid in vinculos or oid in ignored_ids
        status_w = (o.get('status') or '').strip().lower()
        first = (o.get('billing') or {}).get('first_name') or ''
        last = (o.get('billing') or {}).get('last_name') or ''
        shipping = o.get('shipping') or {}
        billing = o.get('billing') or {}
        city = (shipping.get('city') or billing.get('city') or '').strip()
        state = (shipping.get('state') or billing.get('state') or '').strip()

        # ── Extraer CP → Provincia ──
        postcode_raw = (shipping.get('postcode') or billing.get('postcode') or '').strip()
        cp_num = _extract_cp(postcode_raw)
        province_info = _cp_to_province(cp_num) if cp_num else None
        province_label = province_info[1] if province_info else ''

        # Badge group
        if already:
            badge_counts['imported'] += 1
        elif status_w == 'completed':
            badge_counts['completed'] += 1
        elif status_w == 'processing':
            badge_counts['processing'] += 1
        elif status_w in ('cancelled', 'refunded', 'failed', 'trash'):
            badge_counts['cancelled'] += 1
        else:
            badge_counts['pending'] += 1

        direction_parts = [p for p in [city, state] if p]
        if province_label:
            direction_parts.append(province_label)

        rows.append({
            'id': oid,
            'status': status_w,
            'date': o.get('date_created', ''),
            'total': o.get('total', '0'),
            'currency': o.get('currency', 'ARS'),
            'customer': f'{first} {last}'.strip(),
            'direction': ', '.join(direction_parts) if direction_parts else '—',
            'already_imported': already,
            'pedido_id': vinculos.get(oid),
            'province_label': province_label,
        })

    return render(request, 'ventas/importaciones_woocommerce.html', {
        'orders': rows,
        'page': page,
        'total_pages': max(1, total_pages),
        'total': total,
        'prev_page': prev_page,
        'next_page': next_page,
        'badge_counts': badge_counts,
    })


@login_required
@permiso_required('ventas.crear')
@require_POST
def woocommerce_order_prefill(request, order_id: int):
    try:
        cfg = WooConfig.from_db()
        order = woo_get_order(cfg, order_id)
    except WooError as e:
        messages.error(request, str(e))
        return redirect('ventas:woocommerce_orders')

    request.session['venta_rapida_prefill'] = woo_order_to_prefill(order)
    messages.info(
        request,
        'Datos del pedido WooCommerce cargados en Venta rápida. Agregá los items manualmente.',
    )
    return redirect('ventas:venta_rapida')


@login_required
@permiso_required('ventas.crear')
@require_POST
def woocommerce_bulk_action(request):
    """Acción sobre órdenes de WooCommerce (masiva o individual).
    action_type:
      - 'completed': Marca la orden como 'completed' en WooCommerce y la ignora localmente.
      - 'cancelled': Marca la orden como 'cancelled' en WooCommerce y la ignora localmente.
      - 'ignore_local': Solo la oculta localmente sin modificar WooCommerce.
    """
    order_ids = request.POST.getlist('order_ids')
    action_type = request.POST.get('action_type', 'completed').strip()

    if not order_ids:
        messages.warning(request, 'No seleccionaste ninguna orden.')
        return redirect('ventas:woocommerce_orders')

    try:
        cfg = WooConfig.from_db()
    except WooError as e:
        messages.error(request, str(e))
        return redirect('ventas:woocommerce_orders')

    marcados = 0
    omitidos = 0
    errores = []

    for oid in order_ids:
        oid_str = str(oid).strip()
        if not oid_str:
            continue

        # Verificar si ya existe como ignorado o importado
        already = (
            PedidoExternoIgnorado.objects.filter(
                source=PedidoExternoIgnorado.SOURCE_WOOCOMMERCE,
                external_id=oid_str,
            ).exists()
            or PedidoExternoVinculo.objects.filter(
                source=PedidoExternoVinculo.SOURCE_WOOCOMMERCE,
                external_id=oid_str,
            ).exists()
        )
        if already:
            omitidos += 1
            continue

        if action_type in ('completed', 'cancelled'):
            try:
                update_order_status(cfg, int(oid_str), action_type)
            except WooError as e:
                errores.append(f'#{oid_str}: {e}')
                continue

        # Ocultar de la lista local (sin crear Pedido)
        PedidoExternoIgnorado.objects.get_or_create(
            source=PedidoExternoIgnorado.SOURCE_WOOCOMMERCE,
            external_id=oid_str,
        )
        marcados += 1

    status_labels = {
        'completed': 'Finalizado (completed)',
        'cancelled': 'Cancelado (cancelled)',
        'ignore_local': 'Oculto localmente',
    }
    label = status_labels.get(action_type, 'Procesado')

    if marcados:
        cache.delete('woo_pending_count')
        messages.success(
            request,
            f'{marcados} pedido(s) marcado(s) como {label} en WooCommerce. '
            'No aparecerán más en esta lista.',
        )
    if omitidos:
        messages.info(request, f'{omitidos} pedido(s) ya estaban procesados y se omitieron.')
    if errores:
        for err in errores[:5]:
            messages.warning(request, err)
        if len(errores) > 5:
            messages.warning(request, f'…y {len(errores) - 5} error(es) más.')

    return redirect('ventas:woocommerce_orders')


def _parse_ml_date(val):
    if not val:
        return None
    if isinstance(val, datetime):
        if timezone.is_naive(val):
            return timezone.make_aware(val, timezone.utc)
        return val
    try:
        s = str(val).strip()
        dt = parse_datetime(s)
        if not dt:
            dt = datetime.fromisoformat(s)
        if timezone.is_naive(dt):
            dt = timezone.make_aware(dt, timezone.utc)
        return dt
    except Exception:
        return None


@login_required
@permiso_required('ventas.crear')
def mercadolibre_orders_list(request):
    """Lista órdenes ML desde el plugin WP (pull) con datos enriquecidos."""
    try:
        cfg = MLPullConfig.from_db()
    except MLPullError as e:
        messages.error(request, f'ML Pull: {e}')
        return redirect('ventas:importaciones_hub')

    # Auto-sync local claims/messages/questions at most once every 30s
    sync_lock_key = 'ml_local_sync_lock'
    if not cache.get(sync_lock_key):
        sync_mercadolibre_data_local(cfg)
        cache.set(sync_lock_key, True, 30)

    try:
        offset = max(0, int(request.GET.get('offset') or 0))
        data = ml_pull_orders(cfg, offset=offset, limit=50)
    except MLPullError as e:
        messages.error(request, str(e))
        return redirect('ventas:importaciones_hub')

    orders = data.get('orders') or []
    total = data.get('total', 0)
    limit = 50
    prev_offset = offset - limit if offset >= limit else None
    next_offset = offset + limit if offset + len(orders) < total else None

    # Collect all ML order IDs to batch-fetch claims & vinculaciones
    ml_order_ids = [r.get('ml_order_id', '') for r in orders if r.get('ml_order_id')]

    # Fetch claims for these orders
    from .models import MLOrderClaim, PedidoExternoVinculo
    claims_qs = MLOrderClaim.objects.filter(ml_order_id__in=ml_order_ids)
    claims_by_order: dict[str, list] = {}
    for c in claims_qs:
        claims_by_order.setdefault(c.ml_order_id, []).append(c)

    vinculos = {
        v.external_id: v.pedido_id
        for v in PedidoExternoVinculo.objects.filter(
            source=PedidoExternoVinculo.SOURCE_MERCADOLIBRE,
            external_id__in=ml_order_ids,
        )
    }
    ignored_ids = set(
        PedidoExternoIgnorado.objects.filter(
            source=PedidoExternoIgnorado.SOURCE_MERCADOLIBRE,
            external_id__in=ml_order_ids,
        ).values_list('external_id', flat=True)
    )

    badge_counts = {'pending': 0, 'completed': 0, 'imported': 0, 'cancelled': 0}

    rows = []
    for r in orders:
        oid = r.get('ml_order_id', '')
        total_amount = r.get('total_amount')
        if total_amount is None:
            total_amount = 0
        buyer = r.get('buyer') or {}
        raw_json = r.get('raw_json') or {}
        items = (
            r.get('order_items')
            or r.get('items')
            or (raw_json.get('order_items') if isinstance(raw_json, dict) else None)
            or []
        )
        items_count = 0
        items_parts = []
        for oi in items:
            if not isinstance(oi, dict):
                continue
            qty = int(oi.get('quantity') or 1)
            items_count += qty
            item_info = oi.get('item') if isinstance(oi.get('item'), dict) else {}
            title = (item_info.get('title') or oi.get('title') or '').strip()
            attrs = [
                str(va['value_name']).strip()
                for va in (item_info.get('variation_attributes') or [])
                if isinstance(va, dict) and va.get('value_name')
            ]
            attr_str = f" ({', '.join(attrs)})" if attrs else ''
            if title:
                items_parts.append(f"{qty}x {title}{attr_str}")
        if not items_count and items:
            items_count = len(items)
        items_summary = ' | '.join(items_parts)

        # Try to get date from raw_json, fallback to top-level
        date_created = r.get('date_created', '')
        if not date_created and raw_json:
            date_created = raw_json.get('date_created', '')

        date_created_dt = _parse_ml_date(date_created)

        # Count pending claims
        order_claims = claims_by_order.get(oid, [])
        open_claims = [c for c in order_claims if c.status in ('open', 'under_review')]

        already = oid in vinculos or oid in ignored_ids
        status_ml = r.get('status', '')
        
        # Badge group
        if already:
            badge_counts['imported'] += 1
        elif status_ml in ('paid', 'shipped', 'delivered'):
            badge_counts['completed'] += 1
        elif status_ml == 'cancelled':
            badge_counts['cancelled'] += 1
        else:
            badge_counts['pending'] += 1

        # Datos de envío Mercado Envíos
        shipping = r.get('shipping') or (raw_json.get('shipping') if isinstance(raw_json, dict) else None) or {}
        shipment_id = None
        shipping_status = None
        shipping_substatus = None
        buyer_provincia = ''
        buyer_direccion = ''
        receiver_name = ''
        if isinstance(shipping, dict):
            shipment_id = shipping.get('id')
            shipping_status = shipping.get('status')
            shipping_substatus = shipping.get('substatus')
            rec_addr = shipping.get('receiver_address') or {}
            if isinstance(rec_addr, dict):
                state_obj = rec_addr.get('state') or {}
                city_obj = rec_addr.get('city') or {}
                buyer_provincia = (state_obj.get('name') or '').strip() if isinstance(state_obj, dict) else ''
                city_name = (city_obj.get('name') or '').strip() if isinstance(city_obj, dict) else ''
                addr_line = (rec_addr.get('address_line') or '').strip()
                if not addr_line:
                    street = (rec_addr.get('street_name') or '').strip()
                    num = (rec_addr.get('street_number') or '').strip()
                    addr_line = f"{street} {num}".strip()
                buyer_direccion = addr_line
                if city_name and city_name.lower() != buyer_provincia.lower() and city_name.lower() not in buyer_direccion.lower():
                    buyer_direccion = f"{buyer_direccion}, {city_name}" if buyer_direccion else city_name
                receiver_name = (rec_addr.get('receiver_name') or '').strip()
        elif isinstance(shipping, (int, str)) and shipping:
            shipment_id = str(shipping)

        has_shipping = bool(shipment_id)

        ML_ORDER_STATUS_LABELS = {
            'paid': 'Pagado',
            'confirmed': 'Confirmado',
            'payment_required': 'Pago pendiente',
            'payment_in_process': 'Pago en proceso',
            'partially_paid': 'Pago parcial',
            'shipped': 'En camino',
            'delivered': 'Entregado',
            'cancelled': 'Cancelado',
            'invalid': 'Inválido',
        }
        ML_SHIP_STATUS_LABELS = {
            'pending': 'Pendiente',
            'handling': 'En preparación',
            'ready_to_ship': 'Listo para enviar',
            'shipped': 'En camino',
            'delivered': 'Entregado',
            'not_delivered': 'No entregado',
            'cancelled': 'Cancelado',
            'to_be_agreed': 'A convenir',
        }
        status_label = ML_ORDER_STATUS_LABELS.get(status_ml, status_ml or '—')
        shipping_status_label = ML_SHIP_STATUS_LABELS.get(shipping_status, shipping_status or '')

        buyer_full_name = f"{buyer.get('first_name', '')} {buyer.get('last_name', '')}".strip()
        buyer_display_name = buyer_full_name or receiver_name

        rows.append({
            'id': oid,
            'status': status_ml,
            'status_label': status_label,
            'total': total_amount,
            'currency_id': r.get('currency_id', 'ARS'),
            'buyer_nickname': buyer.get('nickname', ''),
            'buyer_name': buyer_display_name,
            'buyer_provincia': buyer_provincia,
            'buyer_direccion': buyer_direccion,
            'date_created': date_created,
            'date_created_dt': date_created_dt,
            'items_count': items_count,
            'items_summary': items_summary,
            'already_imported': already,
            'pedido_id': vinculos.get(oid),
            'shipment_id': shipment_id,
            'shipping_status': shipping_status,
            'shipping_status_label': shipping_status_label,
            'shipping_substatus': shipping_substatus,
            'has_shipping': has_shipping,
            'open_claims_count': len(open_claims),
            'total_claims_count': len(order_claims),
        })

    # Ordenar de más reciente a más antiguo independientemente del filtro o formato de fecha
    def _order_sort_key(item):
        dt = item.get('date_created_dt')
        if dt:
            return dt
        return datetime.min.replace(tzinfo=timezone.utc)

    rows.sort(key=_order_sort_key, reverse=True)

    # Cargar reclamos y mensajes para el tab integrado
    from .models import MLOrderMessage
    active_only = request.GET.get('active', '1') == '1'
    
    claims_list = MLOrderClaim.objects.select_related('pedido__cliente').order_by(F('date_created').desc(nulls_last=True))
    messages_list = MLOrderMessage.objects.select_related('pedido__cliente').order_by(F('date_created').desc(nulls_last=True))
    
    if active_only:
        claims_list = claims_list.filter(status__in=['open', 'under_review'])
        messages_list = messages_list.filter(is_unread=True)

    from .models import MLQuestion
    from integrations.mercadolibre_pull import get_item_detail
    questions_list = list(MLQuestion.objects.filter(status='unanswered').order_by(F('date_created').desc(nulls_last=True)))
    if questions_list:
        cfg_q = MLPullConfig.from_db()
        for q in questions_list:
            q_meta = cache.get(f"ml_item_meta:{q.ml_item_id}")
            if q_meta is None:
                try:
                    detail = get_item_detail(cfg_q, q.ml_item_id)
                    q_meta = {
                        'title': detail.get('title') or q.ml_item_title or q.ml_item_id,
                        'thumbnail': detail.get('thumbnail') or detail.get('secure_thumbnail') or '',
                    }
                    cache.set(f"ml_item_meta:{q.ml_item_id}", q_meta, 86400)
                except Exception:
                    q_meta = {'title': q.ml_item_title or q.ml_item_id, 'thumbnail': ''}
            q.item_title_display = q_meta.get('title') or q.ml_item_title or q.ml_item_id
            q.item_thumbnail = q_meta.get('thumbnail') or ''

    return render(request, 'ventas/importaciones_mercadolibre.html', {
        'orders': rows,
        'offset': offset,
        'total': total,
        'prev_offset': prev_offset,
        'next_offset': next_offset,
        'badge_counts': badge_counts,
        'claims': claims_list,
        'messages': messages_list,
        'questions': questions_list,
        'active_only': active_only,
    })


@login_required
@permiso_required('ventas.crear')
@require_POST
def mercadolibre_order_prefill(request, order_id):
    """Carga datos de una orden ML en Venta rápida (desde el plugin WP)."""
    try:
        cfg = MLPullConfig.from_db()
        detail = ml_pull_order_detail(cfg, str(order_id))
        order = detail.get('order', {})
        if not order:
            raise MLPullError('La orden no tiene datos completos.')
    except MLPullError as e:
        messages.error(request, str(e))
        return redirect('ventas:mercadolibre_orders')

    request.session['venta_rapida_prefill'] = mercadolibre_order_to_prefill(order)
    messages.info(
        request, 'Datos de la orden Mercado Libre cargados en Venta rápida. Agregá los items manualmente.'
    )
    return redirect('ventas:venta_rapida')


@login_required
@permiso_required('ventas.crear', 'envios.gestionar')
def mercadolibre_order_label(request, ml_order_id):
    """Descarga e imprime directamente la etiqueta de envío de Mercado Libre para una orden ML."""
    shipment_id = request.GET.get('shipment_id', '').strip()

    try:
        cfg = MLPullConfig.from_db()

        if not shipment_id:
            order_detail = ml_pull_order_detail(cfg, str(ml_order_id))
            if not order_detail.get('ok'):
                messages.error(request, "No se pudo obtener el detalle de la orden en Mercado Libre.")
                return redirect(request.META.get('HTTP_REFERER') or 'ventas:mercadolibre_orders')

            shipping = order_detail.get('order', {}).get('shipping', {})
            shipment_id = shipping.get('id') if isinstance(shipping, dict) else None

            if not shipment_id:
                messages.error(
                    request,
                    f"La orden ML #{ml_order_id} no posee un envío (shipment) registrado en Mercado Libre.",
                )
                return redirect(request.META.get('HTTP_REFERER') or 'ventas:mercadolibre_orders')

        pdf_bytes, filename, content_type = fetch_and_process_shipment_label(cfg, shipment_id)

        response = HttpResponse(pdf_bytes, content_type=content_type)
        response['Content-Disposition'] = f'inline; filename="{filename}"'
        return response

    except MLPullError as e:
        messages.error(request, parse_ml_label_error(e))
        return redirect(request.META.get('HTTP_REFERER') or 'ventas:mercadolibre_orders')
    except Exception as e:
        logger.exception(f"Error al descargar etiqueta ML para orden {ml_order_id}")
        messages.error(request, "Ocurrió un error inesperado al descargar la etiqueta de Mercado Libre.")
        return redirect(request.META.get('HTTP_REFERER') or 'ventas:mercadolibre_orders')


@login_required
@permiso_required('ventas.crear')
@require_POST
def mercadolibre_bulk_action(request):
    """Acción masiva: marca órdenes seleccionadas como ignoradas/archivadas (no crear Pedido local)."""
    order_ids = request.POST.getlist('order_ids')
    if not order_ids:
        messages.warning(request, 'No seleccionaste ninguna orden.')
        return redirect('ventas:mercadolibre_orders')

    marcados = 0
    omitidos = 0
    errores = []

    for oid in order_ids:
        try:
            _, created = PedidoExternoIgnorado.objects.get_or_create(
                source=PedidoExternoIgnorado.SOURCE_MERCADOLIBRE,
                external_id=str(oid).strip()
            )
            if created:
                marcados += 1
            else:
                omitidos += 1
        except Exception as e:
            errores.append(f'Error en #{oid}: {e}')

    if marcados:
        messages.success(request, f'Se marcaron {marcados} pedidos como archivados.')
    if omitidos:
        messages.info(request, f'{omitidos} pedidos ya estaban archivados.')
    for err in errores:
        messages.error(request, err)

    return redirect('ventas:mercadolibre_orders')


# ─── Tablero de revision: items ML sin vinculo ─────────────────
@login_required
@permiso_required('ventas.crear')
def mercadolibre_pending_items(request):
    """Tablero de revisión y mapeo de publicaciones de Mercado Libre a Modelos locales."""
    from .models import MLPendingItem, ModeloMercadoLibre
    from produccion.models import Modelo
    from django.db.models import Count

    # Escaneo dinámico de órdenes recientes para poblar items sin mapear
    try:
        cfg = MLPullConfig.from_db()
        cache_key = 'ml_pending_items_scan_v3'
        if not cache.get(cache_key):
            data = ml_pull_orders(cfg, limit=100)
            orders = data.get('orders') or []
            linked_item_ids = set(ModeloMercadoLibre.objects.values_list('ml_item_id', flat=True))

            for order in orders:
                oid = str(order.get('ml_order_id', ''))
                raw_json = order.get('raw_json') or {}
                for row in raw_json.get('order_items') or []:
                    it = row.get('item') or {}
                    item_id = str(it.get('id', '') or '')
                    if item_id and item_id not in linked_item_ids:
                        title = it.get('title') or ''
                        qty = row.get('quantity') or 1
                        unit_price = row.get('unit_price') or 0
                        MLPendingItem.objects.get_or_create(
                            ml_order_id=oid,
                            ml_item_id=item_id,
                            defaults={
                                'ml_item_title': title,
                                'quantity': qty,
                                'unit_price': unit_price,
                            }
                        )
            cache.set(cache_key, True, 120)  # cachear escaneo por 2 minutos
    except Exception:
        pass

    if request.method == 'POST':
        action = request.POST.get('action', '')
        ml_item_id = request.POST.get('ml_item_id', '').strip()
        modelo_id = request.POST.get('modelo_id', '').strip()

        if action == 'unlink' and ml_item_id:
            ModeloMercadoLibre.objects.filter(ml_item_id=ml_item_id).delete()
            MLPendingItem.objects.filter(ml_item_id=ml_item_id).update(resolved=False)
            messages.success(request, f'Vínculo eliminado para la publicación {ml_item_id}.')
            return redirect('ventas:mercadolibre_pending_items')

        if action == 'link' and ml_item_id and modelo_id:
            try:
                modelo = Modelo.objects.get(pk=modelo_id)
                ModeloMercadoLibre.objects.update_or_create(
                    ml_item_id=ml_item_id,
                    defaults={
                        'modelo': modelo,
                        'notas': 'Vinculado desde el panel interactivo.',
                    },
                )
                MLPendingItem.objects.filter(ml_item_id=ml_item_id).update(
                    resolved=True,
                    suggested_modelo=modelo,
                )
                messages.success(request, f'Publicación {ml_item_id} vinculada exitosamente a {modelo}.')
            except Modelo.DoesNotExist:
                messages.error(request, 'El modelo seleccionado no existe.')
            except Exception as e:
                messages.error(request, f'Error al vincular: {e}')
            return redirect('ventas:mercadolibre_pending_items')

    # Obtener items únicos pendientes (agrupados por ml_item_id)
    pending_qs = (
        MLPendingItem.objects.filter(resolved=False)
        .values('ml_item_id', 'ml_item_title')
        .annotate(total_qty=Count('ml_order_id'))
        .order_by('-total_qty')
    )

    # Obtener modelos únicos por nombre y color
    modelos_qs = Modelo.objects.filter(is_deleted=False).order_by('nombre', 'color')
    modelos = []
    seen_modelos = set()
    for m in modelos_qs:
        key = (m.nombre.strip().lower(), m.color.strip().lower())
        if key not in seen_modelos:
            seen_modelos.add(key)
            modelos.append(m)

    pending_items = []
    for p in pending_qs:
        item_id = p['ml_item_id']
        title = p['ml_item_title'] or ''
        suggested = None
        if title:
            keywords = title.lower().split()
            for kw in keywords:
                if len(kw) < 3:
                    continue
                match = Modelo.objects.filter(is_deleted=False, nombre__icontains=kw).first()
                if match:
                    # Encontrar el modelo representativo en la lista filtrada
                    for mod in modelos:
                        if mod.nombre.strip().lower() == match.nombre.strip().lower() and mod.color.strip().lower() == match.color.strip().lower():
                            suggested = mod
                            break
                    if suggested:
                        break
            if not suggested:
                for color_word in ['negro', 'blanco', 'rojo', 'azul', 'verde', 'gris', 'rosa', 'lila', 'bordo']:
                    if color_word in title.lower():
                        match = Modelo.objects.filter(is_deleted=False, color__icontains=color_word).first()
                        if match:
                            for mod in modelos:
                                if mod.nombre.strip().lower() == match.nombre.strip().lower() and mod.color.strip().lower() == match.color.strip().lower():
                                    suggested = mod
                                    break
                            if suggested:
                                break

        pending_items.append({
            'ml_item_id': item_id,
            'ml_item_title': title,
            'suggested': suggested,
            'total_qty': p['total_qty'],
        })

    # Obtener publicaciones ya vinculadas (mapeadas)
    linked_items = ModeloMercadoLibre.objects.select_related('modelo').all().order_by('ml_item_id')

    return render(request, 'ventas/ml_pending_items.html', {
        'pending_items': pending_items,
        'linked_items': linked_items,
        'modelos': modelos,
    })


# ─── Reintentar importación de ML (desde tablero de pending items) ──


@login_required
@permiso_required('ventas.crear')
@require_POST
def mercadolibre_retry_import(request):
    """Dispara sync de órdenes ML desde el plugin WP y redirige al tablero."""
    try:
        cfg = MLPullConfig.from_db()
        trigger_sync(cfg)
        messages.success(
            request,
            'Sincronización con Mercado Libre disparada. '
            'Las órdenes nuevas aparecerán en la lista en unos segundos.',
        )
    except MLPullError as e:
        messages.error(request, f'Error al disparar sincronización: {e}')
    except Exception as e:
        messages.error(request, f'Error inesperado: {e}')
    return redirect('ventas:mercadolibre_pending_items')


# ─── API: conteo de pedidos WooCommerce sin procesar ────────────
@login_required
def woo_pending_count_api(request):
    """
    API lightweight (GET). Retorna JSON con la cantidad de pedidos
    pendientes reales y por enviar en WooCommerce.
    """
    if not getattr(request, '_swr_bg', False):
        cached = cache.get('woo_pending_count')
        if cached is not None and 'to_ship_orders_count' in cached:
            return JsonResponse(cached)
        stale = cache.get('woo_pending_count_stale')
        if stale is not None and 'to_ship_orders_count' in stale:
            if not cache.get('woo_pending_count_refreshing'):
                cache.set('woo_pending_count_refreshing', 1, 60)
                def _bg_woo():
                    try:
                        class _BgReq:
                            _swr_bg = True
                            user = request.user
                        woo_pending_count_api(_BgReq())
                    finally:
                        cache.delete('woo_pending_count_refreshing')
                threading.Thread(target=_bg_woo, daemon=True).start()
            return JsonResponse(stale)

    try:
        cfg = WooConfig.from_db()
    except WooError:
        result = {'count': 0, 'to_ship_orders_count': 0, 'has_unprocessed': False, 'error': 'not_configured'}
        cache.set('woo_pending_count', result, 300)
        return JsonResponse(result)

    total = 0
    to_ship_count = 0
    try:
        # Obtener los 50 pedidos más recientes
        orders, hdr = list_orders(cfg, page=1, per_page=50, order='desc', orderby='date')
        woo_order_ids = [str(o.get('id', '')) for o in orders if o.get('id')]

        imported_ids = set(PedidoExternoVinculo.objects.filter(
            source=PedidoExternoVinculo.SOURCE_WOOCOMMERCE,
            external_id__in=woo_order_ids
        ).values_list('external_id', flat=True))

        ignored_ids = set(PedidoExternoIgnorado.objects.filter(
            source=PedidoExternoIgnorado.SOURCE_WOOCOMMERCE,
            external_id__in=woo_order_ids
        ).values_list('external_id', flat=True))

        for o in orders:
            oid = str(o.get('id', ''))
            if not oid:
                continue
            status_w = (o.get('status') or '').strip().lower()
            if oid not in imported_ids and oid not in ignored_ids and status_w not in ('cancelled', 'completed', 'refunded', 'failed', 'trash'):
                total += 1
            if status_w == 'processing':
                to_ship_count += 1
    except Exception:
        pass

    result = {
        'count': total,
        'to_ship_orders_count': to_ship_count,
        'has_unprocessed': (total + to_ship_count) > 0,
    }
    cache.set('woo_pending_count', result, 300)  # 5 min TTL
    cache.set('woo_pending_count_stale', result, 3600)
    return JsonResponse(result)


# ─── API: conteo de items pendientes / reclamos abiertos de ML ──
@login_required
def ml_pending_count_api(request):
    """
    API lightweight (GET). Retorna JSON con la cantidad de órdenes por importar,
    órdenes por enviar, reclamos abiertos, mensajes sin leer y preguntas sin responder.
    """
    if not getattr(request, '_swr_bg', False):
        cached = cache.get('ml_pending_count')
        if cached is not None and 'to_ship_orders_count' in cached:
            return JsonResponse(cached)
        stale = cache.get('ml_pending_count_stale')
        if stale is not None and 'to_ship_orders_count' in stale:
            if not cache.get('ml_pending_count_refreshing'):
                cache.set('ml_pending_count_refreshing', 1, 60)
                def _bg_ml():
                    try:
                        class _BgReq:
                            _swr_bg = True
                            user = request.user
                        ml_pending_count_api(_BgReq())
                    finally:
                        cache.delete('ml_pending_count_refreshing')
                threading.Thread(target=_bg_ml, daemon=True).start()
            return JsonResponse(stale)

    try:
        cfg = MLPullConfig.from_db()
    except MLPullError:
        result = {
            'count': 0,
            'has_pending': False,
            'pending_items_count': 0,
            'open_claims_count': 0,
            'pending_orders_count': 0,
            'to_ship_orders_count': 0,
            'unread_messages_count': 0,
            'unanswered_questions_count': 0,
            'error': 'not_configured',
        }
        cache.set('ml_pending_count', result, 300)
        return JsonResponse(result)

    try:
        sync_mercadolibre_data_local(cfg)
    except Exception:
        pass

    pending_items_count = 0
    open_claims_count = 0
    pending_orders_count = 0
    to_ship_orders_count = 0
    unread_messages_count = 0

    try:
        pending_items_count = MLPendingItem.objects.filter(resolved=False).count()
    except Exception:
        pass

    try:
        open_claim_ids = set(
            MLOrderClaim.objects.filter(
                status__in=['open', 'under_review']
            ).values_list('ml_claim_id', flat=True)
        )
        try:
            claims_data = pull_claims(cfg, limit=50)
            for cl in (claims_data.get('claims') or []):
                cid = str(cl.get('ml_claim_id') or '')
                if cid and (cl.get('status') or '').strip().lower() in ('open', 'under_review'):
                    open_claim_ids.add(cid)
        except Exception:
            pass
        open_claims_count = len(open_claim_ids)
    except Exception:
        pass

    try:
        from .models import MLOrderMessage
        unread_messages_count = MLOrderMessage.objects.filter(is_unread=True).count()
    except Exception:
        pass

    try:
        data = ml_pull_orders(cfg, offset=0, limit=50)
        orders = data.get('orders') or []
        ml_order_ids = [str(r.get('ml_order_id', '')) for r in orders if r.get('ml_order_id')]

        imported_ids = set(PedidoExternoVinculo.objects.filter(
            source=PedidoExternoVinculo.SOURCE_MERCADOLIBRE,
            external_id__in=ml_order_ids
        ).values_list('external_id', flat=True))

        ignored_ids = set(PedidoExternoIgnorado.objects.filter(
            source=PedidoExternoIgnorado.SOURCE_MERCADOLIBRE,
            external_id__in=ml_order_ids
        ).values_list('external_id', flat=True))

        pending_orders_count = sum(
            1 for oid in ml_order_ids
            if oid not in imported_ids and oid not in ignored_ids
        )

        for r in orders:
            status_ml = (r.get('status') or '').strip().lower()
            if status_ml in ('cancelled', 'invalid'):
                continue
            raw_json = r.get('raw_json') or {}
            shipping = r.get('shipping') or (raw_json.get('shipping') if isinstance(raw_json, dict) else {}) or {}
            if not isinstance(shipping, dict):
                continue
            ship_status = (shipping.get('status') or '').strip().lower()
            ship_sub = (shipping.get('substatus') or '').strip().lower()
            if ship_status in ('pending', 'handling', 'ready_to_ship') and ship_sub not in ('dropped_off', 'shipped', 'delivered', 'cancelled'):
                to_ship_orders_count += 1
    except Exception:
        pass

    unanswered_questions_count = 0
    try:
        from .models import MLQuestion
        unanswered_questions_count = MLQuestion.objects.filter(status='unanswered').count()
    except Exception:
        pass

    total = pending_orders_count + to_ship_orders_count + open_claims_count + unread_messages_count + unanswered_questions_count

    result = {
        'count': total,
        'has_pending': total > 0,
        'pending_items_count': pending_items_count,
        'open_claims_count': open_claims_count,
        'pending_orders_count': pending_orders_count,
        'to_ship_orders_count': to_ship_orders_count,
        'unread_messages_count': unread_messages_count,
        'unanswered_questions_count': unanswered_questions_count,
    }
    cache.set('ml_pending_count', result, 300)  # 5 min TTL
    cache.set('ml_pending_count_stale', result, 3600)
    return JsonResponse(result)


@login_required
def mercadolibre_claims_list(request):
    """Muestra lista de reclamos y mensajes de Mercado Libre."""
    claims = MLOrderClaim.objects.select_related('pedido').order_by('-date_created')
    messages_qs = MLOrderMessage.objects.select_related('pedido').order_by('-date_created')

    active_only = request.GET.get('active', '1') == '1'
    if active_only:
        claims = claims.filter(status__in=['open', 'under_review'])
        messages_qs = messages_qs.filter(is_unread=True)

    return render(request, 'ventas/mercadolibre_reclamos.html', {
        'claims': claims,
        'messages': messages_qs,
        'active_only': active_only,
    })


@login_required
@permiso_required('ventas.crear')
def woocommerce_pending_items(request):
    """Tablero de revisión y mapeo de publicaciones WooCommerce a Modelos locales."""
    from produccion.models import Modelo
    from django.db.models import Q

    try:
        cfg = WooConfig.from_db()
    except WooError as e:
        messages.error(request, f'WooCommerce: {e}')
        return redirect('ventas:importaciones_hub')

    if request.method == 'POST':
        action = request.POST.get('action', '')
        sku = request.POST.get('sku', '').strip()
        product_id = request.POST.get('product_id', '').strip()
        modelo_id = request.POST.get('modelo_id', '').strip()

        manual_val = request.POST.get('manual_val', '').strip()
        id_type = request.POST.get('id_type', '').strip()
        if manual_val and id_type:
            if id_type == 'sku':
                sku = manual_val
            elif id_type == 'product_id':
                product_id = manual_val

        if action == 'unlink':
            if sku:
                Modelo.objects.filter(woocommerce_sku=sku).update(woocommerce_sku='')
            if product_id:
                Modelo.objects.filter(woocommerce_product_id=int(product_id)).update(woocommerce_product_id=None)
            messages.success(request, 'Vínculo eliminado.')
            return redirect('ventas:woocommerce_pending_items')

        if action == 'link' and modelo_id:
            try:
                base_modelo = Modelo.objects.get(pk=modelo_id)
                # Buscar todas las variaciones con el mismo nombre y color
                variations = Modelo.objects.filter(
                    is_deleted=False,
                    nombre__iexact=base_modelo.nombre.strip(),
                    color__iexact=base_modelo.color.strip()
                )
                if sku:
                    Modelo.objects.filter(woocommerce_sku=sku).update(woocommerce_sku='')
                    variations.update(woocommerce_sku=sku)
                if product_id:
                    Modelo.objects.filter(woocommerce_product_id=int(product_id)).update(woocommerce_product_id=None)
                    variations.update(woocommerce_product_id=int(product_id))
                messages.success(request, f'Vinculado exitosamente "{base_modelo.nombre} ({base_modelo.color})" a WooCommerce.')
            except Modelo.DoesNotExist:
                messages.error(request, 'El modelo seleccionado no existe.')
            return redirect('ventas:woocommerce_pending_items')

    # Pull de órdenes recientes para escanear SKUs sin mapear
    pending_items = []
    try:
        cache_key = 'woo_pending_items_scan_v4'
        cached_pending = cache.get(cache_key)
        if cached_pending is None:
            orders, hdr = list_orders(cfg, page=1, per_page=100, order='desc', orderby='date')
            
            # Obtener SKUs y Product IDs ya mapeados
            mapped_skus = set(Modelo.objects.exclude(woocommerce_sku='').values_list('woocommerce_sku', flat=True))
            mapped_product_ids = set(Modelo.objects.filter(woocommerce_product_id__isnull=False).values_list('woocommerce_product_id', flat=True))

            unmapped_map = {}
            for o in orders:
                for line in o.get('line_items') or []:
                    sku = (line.get('sku') or '').strip()
                    product_id = line.get('product_id')
                    
                    try:
                        p_id = int(product_id) if product_id else None
                    except (ValueError, TypeError):
                        p_id = None

                    is_mapped = False
                    if sku and sku in mapped_skus:
                        is_mapped = True
                    if p_id and p_id in mapped_product_ids:
                        is_mapped = True

                    if not is_mapped:
                        title = line.get('name') or 'Producto WooCommerce'
                        key = sku if sku else f"ID_{product_id}"
                        if key not in unmapped_map:
                            unmapped_map[key] = {
                                'sku': sku,
                                'product_id': product_id,
                                'title': title,
                                'count': 0,
                            }
                        unmapped_map[key]['count'] += int(line.get('quantity') or 1)

            cached_pending = list(unmapped_map.values())
            cache.set(cache_key, cached_pending, 120)  # cachear por 2 min

        pending_items = cached_pending
    except Exception as e:
        messages.warning(request, f'No se pudieron escanear pedidos de WooCommerce: {e}')

    # Modelos locales únicos por nombre y color
    modelos_qs = Modelo.objects.filter(is_deleted=False).order_by('nombre', 'color')
    modelos = []
    seen_modelos = set()
    for m in modelos_qs:
        key = (m.nombre.strip().lower(), m.color.strip().lower())
        if key not in seen_modelos:
            seen_modelos.add(key)
            modelos.append(m)

    # Modelos ya vinculados a WooCommerce (tienen SKU o Product ID), agrupados para visualización condensada
    raw_linked = Modelo.objects.filter(is_deleted=False).filter(
        Q(woocommerce_product_id__isnull=False) | ~Q(woocommerce_sku='')
    ).order_by('nombre', 'color')
    
    linked_items = []
    seen_links = set()
    for l in raw_linked:
        if l.woocommerce_sku:
            link_key = ('sku', l.woocommerce_sku)
        else:
            link_key = ('product_id', l.woocommerce_product_id)
            
        if link_key not in seen_links:
            seen_links.add(link_key)
            linked_items.append(l)

    return render(request, 'ventas/woo_pending_items.html', {
        'pending_items': pending_items,
        'linked_items': linked_items,
        'modelos': modelos,
        'cfg': cfg,
    })


def sync_mercadolibre_data_local(cfg: MLPullConfig):
    """Sincroniza reclamos, mensajes y preguntas locales desde el plugin de WordPress."""
    from notificaciones.models import Notificacion

    # 1. Sync claims
    try:
        claims_data = pull_claims(cfg, limit=50)
        for claim in claims_data.get("claims") or []:
            ml_claim_id = str(claim.get("ml_claim_id") or "")
            ml_order_id = str(claim.get("ml_order_id") or "")
            if ml_claim_id and ml_order_id:
                vinculo = PedidoExternoVinculo.objects.filter(
                    source=PedidoExternoVinculo.SOURCE_MERCADOLIBRE,
                    external_id=ml_order_id,
                ).select_related('pedido').first()
                pedido_obj = vinculo.pedido if vinculo else None
                date_created = _parse_ml_date(claim.get('date_created')) or timezone.now()
                _, created = MLOrderClaim.objects.update_or_create(
                    ml_claim_id=ml_claim_id,
                    ml_order_id=ml_order_id,
                    defaults={
                        'pedido': pedido_obj,
                        'claim_type': claim.get("type", ""),
                        'status': claim.get("status", ""),
                        'date_created': date_created,
                        'raw_json': claim,
                    },
                )
                if created:
                    try:
                        ref_txt = f'Pedido #{pedido_obj.id}' if pedido_obj else f'ML #{ml_order_id}'
                        Notificacion.objects.create(
                            tipo='NUEVO_RECLAMO_ML',
                            titulo=f'Nuevo reclamo ML — {ref_txt}',
                            mensaje=f'Claim #{ml_claim_id} ({claim.get("type", "") or "reclamo"}) en {ref_txt}.',
                            enlace='/ventas/importaciones/mercadolibre/?vista=reclamos',
                        )
                    except Exception:
                        pass
                mark_claim_processed(cfg, ml_claim_id)
    except Exception as e:
        logger.warning(f"Error syncing claims: {e}")

    # 2. Sync messages
    try:
        messages_data = pull_messages(cfg, limit=50)
        for msg in messages_data.get("messages") or []:
            ml_message_id = str(msg.get("ml_message_id") or "")
            ml_order_id = str(msg.get("ml_order_id") or "")
            if ml_message_id and ml_order_id:
                vinculo = PedidoExternoVinculo.objects.filter(
                    source=PedidoExternoVinculo.SOURCE_MERCADOLIBRE,
                    external_id=ml_order_id,
                ).select_related('pedido').first()
                pedido_obj = vinculo.pedido if vinculo else None
                date_created = _parse_ml_date(msg.get('date_created')) or timezone.now()
                is_unread = bool(msg.get("is_unread", True))
                _, created = MLOrderMessage.objects.update_or_create(
                    ml_message_id=ml_message_id,
                    ml_order_id=ml_order_id,
                    defaults={
                        'pedido': pedido_obj,
                        'sender_role': msg.get("sender_role", "buyer"),
                        'sender_name': msg.get("sender_name", ""),
                        'message_text': msg.get("message_text", ""),
                        'is_unread': is_unread,
                        'date_created': date_created,
                    },
                )
                if created and is_unread and msg.get("sender_role", "buyer") != "seller":
                    try:
                        Notificacion.objects.create(
                            tipo='NUEVO_MENSAJE_ML',
                            titulo=f'Nuevo mensaje ML — Orden #{ml_order_id}',
                            mensaje=(msg.get("message_text", "") or "")[:180],
                            enlace='/ventas/importaciones/mercadolibre/?vista=mensajes',
                        )
                    except Exception:
                        pass
                mark_message_processed(cfg, ml_message_id)
    except Exception as e:
        logger.warning(f"Error syncing messages: {e}")

    # 3. Sync questions
    try:
        questions_data = pull_unanswered_questions(cfg)
        for q in questions_data.get("questions") or []:
            ml_question_id = q.get("ml_question_id", "")
            if ml_question_id:
                existing_q = MLQuestion.objects.filter(ml_question_id=ml_question_id).only('status').first()
                if existing_q and existing_q.status in ('answered', 'closed_unanswered'):
                    continue
                date_created = _parse_ml_date(q.get('date_created')) or timezone.now()
                MLQuestion.objects.update_or_create(
                    ml_question_id=ml_question_id,
                    defaults={
                        'ml_item_id': q.get("ml_item_id", ""),
                        'ml_item_title': q.get("ml_item_title", ""),
                        'question_text': q.get("question_text", ""),
                        'status': q.get("status", "unanswered"),
                        'answer_text': q.get("answer_text", ""),
                        'date_created': date_created,
                    },
                )
    except Exception as e:
        logger.warning(f"Error syncing questions: {e}")


@login_required
@permiso_required('ventas.crear')
@require_POST
def mercadolibre_reply_message(request):
    """Envía un mensaje post-venta y actualiza localmente el chat."""
    ml_order_id = request.POST.get('ml_order_id', '').strip()
    message_text = request.POST.get('message_text', '').strip()

    if not ml_order_id or not message_text:
        return JsonResponse({'ok': False, 'error': 'Faltan parámetros ml_order_id o message_text'}, status=400)

    try:
        cfg = MLPullConfig.from_db()
    except Exception as e:
        return JsonResponse({'ok': False, 'error': f'Configuración inválida: {e}'}, status=500)

    try:
        # Enviar vía plugin WP a Mercado Libre
        reply_order_message(cfg, ml_order_id, message_text)

        # Buscar el pedido vinculado
        vinculo = PedidoExternoVinculo.objects.filter(
            source=PedidoExternoVinculo.SOURCE_MERCADOLIBRE,
            external_id=ml_order_id,
        ).select_related('pedido').first()

        # Guardar localmente para simular respuesta en el chat local
        if vinculo:
            import uuid
            # Generar un ID local único
            ml_message_id = f"local-reply-{uuid.uuid4()}"
            MLOrderMessage.objects.create(
                pedido=vinculo.pedido,
                ml_message_id=ml_message_id,
                ml_order_id=ml_order_id,
                sender_role='seller',
                sender_name=request.user.get_full_name() or request.user.username,
                message_text=message_text,
                is_unread=False,
                date_created=timezone.now(),
            )
            # Marcar mensajes del comprador de este pedido como leídos ya que respondimos
            MLOrderMessage.objects.filter(pedido=vinculo.pedido, is_unread=True).update(is_unread=False)

        return JsonResponse({'ok': True})
    except Exception as e:
        err_str = str(e)
        if 'not_active_item' in err_str or 'Item must be active' in err_str:
            MLQuestion.objects.filter(ml_question_id=ml_question_id).update(
                status='closed_unanswered',
            )
            return JsonResponse({
                'ok': False,
                'archived': True,
                'error': 'La publicación está pausada o finalizada en Mercado Libre y no admite respuestas. La pregunta fue archivada.',
            }, status=400)
        if 'not_unanswered_question' in err_str or 'is not unanswered' in err_str:
            MLQuestion.objects.filter(ml_question_id=ml_question_id).update(
                status='answered',
            )
            return JsonResponse({
                'ok': False,
                'archived': True,
                'error': 'Esta pregunta ya fue respondida o cerrada en Mercado Libre. Se quitó de pendientes.',
            }, status=400)
        return JsonResponse({'ok': False, 'error': err_str}, status=500)


@login_required
@permiso_required('ventas.crear')
def mercadolibre_questions(request):
    """Muestra la lista de preguntas pre-venta."""
    try:
        cfg = MLPullConfig.from_db()
    except Exception:
        cfg = None

    # Intentar forzar sync de preguntas si hay config
    if cfg:
        # Sincronizamos en segundo plano ligero
        try:
            questions_data = pull_unanswered_questions(cfg)
            for q in questions_data.get("questions") or []:
                ml_question_id = q.get("ml_question_id", "")
                if ml_question_id:
                    date_created = _parse_ml_date(q.get('date_created')) or timezone.now()
                    MLQuestion.objects.update_or_create(
                        ml_question_id=ml_question_id,
                        defaults={
                            'ml_item_id': q.get("ml_item_id", ""),
                            'ml_item_title': q.get("ml_item_title", ""),
                            'question_text': q.get("question_text", ""),
                            'status': q.get("status", "unanswered"),
                            'answer_text': q.get("answer_text", ""),
                            'date_created': date_created,
                        },
                    )
        except Exception:
            pass

    # Traer de la DB
    questions = MLQuestion.objects.filter(status='unanswered').order_by('-date_created')
    return render(request, 'ventas/mercadolibre_preguntas.html', {
        'questions': questions,
    })


@login_required
@permiso_required('ventas.crear')
@require_POST
def mercadolibre_reply_question(request):
    """Envía la respuesta a una pregunta pre-venta y actualiza localmente."""
    ml_question_id = request.POST.get('ml_question_id', '').strip()
    answer_text = request.POST.get('answer_text', '').strip()

    if not ml_question_id or not answer_text:
        return JsonResponse({'ok': False, 'error': 'Faltan parámetros ml_question_id o answer_text'}, status=400)

    try:
        cfg = MLPullConfig.from_db()
    except Exception as e:
        return JsonResponse({'ok': False, 'error': f'Configuración inválida: {e}'}, status=500)

    try:
        # Enviar vía plugin WP a Mercado Libre
        reply_question(cfg, ml_question_id, answer_text)

        # Actualizar base de datos local
        MLQuestion.objects.filter(ml_question_id=ml_question_id).update(
            status='answered',
            answer_text=answer_text,
            answered_at=timezone.now(),
        )
        cache.delete('ml_pending_count')
        cache.delete('ml_pending_count_stale')

        return JsonResponse({'ok': True})
    except Exception as e:
        err_str = str(e)
        if 'not_active_item' in err_str or 'Item must be active' in err_str:
            MLQuestion.objects.filter(ml_question_id=ml_question_id).update(
                status='closed_unanswered',
            )
            cache.delete('ml_pending_count')
            cache.delete('ml_pending_count_stale')
            return JsonResponse({
                'ok': False,
                'archived': True,
                'error': 'La publicación está pausada o finalizada en Mercado Libre y no admite respuestas. La pregunta fue archivada.',
            }, status=400)
        if 'not_unanswered_question' in err_str or 'is not unanswered' in err_str:
            MLQuestion.objects.filter(ml_question_id=ml_question_id).update(
                status='answered',
            )
            cache.delete('ml_pending_count')
            cache.delete('ml_pending_count_stale')
            return JsonResponse({
                'ok': False,
                'archived': True,
                'error': 'Esta pregunta ya fue respondida o cerrada en Mercado Libre. Se quitó de pendientes.',
            }, status=400)
        return JsonResponse({'ok': False, 'error': err_str}, status=500)


@login_required
def mercadolibre_order_messages(request, ml_order_id):
    """Devuelve el historial completo de mensajes vinculados a una orden."""
    msgs = MLOrderMessage.objects.filter(ml_order_id=ml_order_id).order_by('date_created')
    data = []
    for m in msgs:
        data.append({
            'ml_message_id': m.ml_message_id,
            'sender_role': m.sender_role,
            'sender_name': m.sender_name or m.sender_role,
            'message_text': m.message_text,
            'is_unread': m.is_unread,
            'date_created': m.date_created.isoformat() if m.date_created else None,
        })
    # Marcar como leídos al abrirlos
    MLOrderMessage.objects.filter(ml_order_id=ml_order_id, is_unread=True).update(is_unread=False)
    return JsonResponse({'ok': True, 'messages': data})

