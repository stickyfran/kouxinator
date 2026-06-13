"""Vistas: importar pedidos desde WooCommerce y Mercado Libre.

Solo se expone el flujo de **prefill** — los datos del pedido externo se
cargan en Venta rápida (cliente, envío, notas y canal), pero **no** se
insertan ítems automáticamente. El usuario decide manualmente si vende
desde stock o produce, como en cualquier venta.
"""
from __future__ import annotations

import re
import secrets
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.http import HttpResponseBadRequest, JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from integrations.mercadolibre import (
    MercadoLibreConfig,
    MercadoLibreError,
    authorization_url,
    exchange_code_for_tokens,
    ensure_fresh_token,
    get_my_user,
    get_order as ml_get_order,
    search_orders,
)
from integrations.woocommerce import WooConfig, WooError, get_order as woo_get_order, list_orders, update_order_status
from kouxinator.roles import permiso_required
from ventas.external_import_services import (
    mercadolibre_order_to_prefill,
    woo_order_to_prefill,
)
from ventas.models import MercadoLibreToken, PedidoExternoVinculo, PedidoExternoIgnorado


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
    ml_config_ok = False
    ml_token_ok = False
    try:
        MercadoLibreConfig.from_db()
        ml_config_ok = True
        ml_token_ok = MercadoLibreToken.objects.exclude(access_token='').exists()
    except MercadoLibreError:
        pass
    return render(request, 'ventas/importaciones_hub.html', {
        'woo_configured': woo_ok,
        'ml_configured': ml_token_ok,
        'ml_config_ok': ml_config_ok,
        'ml_token_ok': ml_token_ok,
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
    imported_ids = set(
        PedidoExternoVinculo.objects.filter(source=PedidoExternoVinculo.SOURCE_WOOCOMMERCE)
        .values_list('external_id', flat=True)
    )
    ignored_ids = set(
        PedidoExternoIgnorado.objects.filter(source=PedidoExternoIgnorado.SOURCE_WOOCOMMERCE)
        .values_list('external_id', flat=True)
    )
    imported_ids.update(ignored_ids)

    rows = []
    badge_counts = {'pending': 0, 'processing': 0, 'completed': 0, 'imported': 0}
    for o in orders:
        oid = str(o.get('id', ''))
        already = oid in imported_ids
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
    """Acción masiva: marca órdenes seleccionadas como ignoradas (no crear Pedido local).
    Solo afecta la lista de WooCommerce — no toca el resto del sistema."""
    order_ids = request.POST.getlist('order_ids')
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

        try:
            # Marcar como completado en WooCommerce
            update_order_status(cfg, int(oid_str), 'completed')
        except WooError as e:
            errores.append(f'#{oid_str}: {e}')
            continue

        # Ocultar de la lista local (sin crear Pedido)
        PedidoExternoIgnorado.objects.create(
            source=PedidoExternoIgnorado.SOURCE_WOOCOMMERCE,
            external_id=oid_str,
        )
        marcados += 1

    if marcados:
        messages.success(
            request,
            f'{marcados} pedido(s) marcado(s) como Finalizado en WooCommerce. '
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


@login_required
@permiso_required('ventas.crear')
def mercadolibre_oauth_start(request):
    try:
        cfg = MercadoLibreConfig.from_db()
    except MercadoLibreError as e:
        messages.error(request, str(e))
        return redirect('ventas:importaciones_hub')
    state = secrets.token_urlsafe(24)
    request.session['ml_oauth_state'] = state
    return redirect(authorization_url(cfg, state))


@login_required
@permiso_required('ventas.crear')
def mercadolibre_oauth_callback(request):
    expected_state = request.session.pop('ml_oauth_state', None)
    got_state = request.GET.get('state')
    if not expected_state or not got_state or expected_state != got_state:
        return HttpResponseBadRequest('State inválido.')
    code = request.GET.get('code')
    if not code:
        messages.error(request, 'Mercado Libre no devolvió código de autorización.')
        return redirect('ventas:importaciones_hub')
    try:
        cfg = MercadoLibreConfig.from_db()
        data = exchange_code_for_tokens(cfg, code)
        access = data.get('access_token', '')
        refresh = data.get('refresh_token', '')
        exp_sec = int(data.get('expires_in') or 3600)
        me = get_my_user(access, timeout_s=cfg.timeout_s)
        seller_id = str(me.get('id', ''))
        MercadoLibreToken.objects.update_or_create(
            pk=1,
            defaults={
                'seller_id': seller_id,
                'access_token': access,
                'refresh_token': refresh,
                'expires_at': timezone.now() + timedelta(seconds=max(exp_sec - 120, 300)),
            },
        )
        messages.success(request, 'Mercado Libre conectado.')
    except MercadoLibreError as e:
        messages.error(request, str(e))
    return redirect('ventas:mercadolibre_orders')


@login_required
@permiso_required('ventas.crear')
def mercadolibre_orders_list(request):
    try:
        cfg = MercadoLibreConfig.from_db()
    except MercadoLibreError as e:
        messages.error(request, str(e))
        return redirect('ventas:importaciones_hub')

    token_row = MercadoLibreToken.objects.filter(pk=1).first()
    if not token_row or not token_row.access_token:
        messages.warning(request, 'Conectá Mercado Libre primero.')
        return redirect('ventas:importaciones_hub')

    try:
        access = ensure_fresh_token(cfg, token_row)
        seller = token_row.seller_id
        if not seller:
            me = get_my_user(access, timeout_s=cfg.timeout_s)
            seller = str(me.get('id', ''))
            token_row.seller_id = seller
            token_row.save(update_fields=['seller_id'])
        offset = max(0, int(request.GET.get('offset') or 0))
        data = search_orders(access, seller, offset=offset, limit=50, timeout_s=cfg.timeout_s)
    except MercadoLibreError as e:
        messages.error(request, str(e))
        return redirect('ventas:importaciones_hub')

    results = data.get('results') or []
    paging = data.get('paging') or {}
    total = int(paging.get('total') or len(results))
    limit = 50
    prev_offset = offset - limit if offset >= limit else None
    next_offset = offset + limit if offset + len(results) < total else None

    rows = []
    for r in results:
        oid = str(r.get('id', ''))
        rows.append({
            'id': oid,
            'status': r.get('status', ''),
            'total': r.get('total_amount') or r.get('paid_amount'),
        })

    return render(request, 'ventas/importaciones_mercadolibre.html', {
        'orders': rows,
        'offset': offset,
        'total': total,
        'prev_offset': prev_offset,
        'next_offset': next_offset,
    })


@login_required
@permiso_required('ventas.crear')
@require_POST
def mercadolibre_order_prefill(request, order_id: int):
    try:
        cfg = MercadoLibreConfig.from_db()
        token_row = MercadoLibreToken.objects.filter(pk=1).first()
        if not token_row:
            raise MercadoLibreError('Sin token')
        access = ensure_fresh_token(cfg, token_row)
        order = ml_get_order(access, order_id, timeout_s=cfg.timeout_s)
    except MercadoLibreError as e:
        messages.error(request, str(e))
        return redirect('ventas:mercadolibre_orders')

    request.session['venta_rapida_prefill'] = mercadolibre_order_to_prefill(order)
    messages.info(
        request,
        'Datos del pedido de Mercado Libre cargados en Venta rápida. Agregá los items manualmente.',
    )
    return redirect('ventas:venta_rapida')


# ─── API: conteo de pedidos WooCommerce sin procesar ────────────
@login_required
def woo_pending_count_api(request):
    """
    API lightweight (GET). Retorna JSON con la cantidad de pedidos
    pendientes/procesando en WooCommerce.

    Usa cache de 5 minutos para no golpear la API de WooCommerce
    en cada request. Solo pide 1 resultado por página (lee header
    X-WP-Total) para minimizar transferencia/tiempo.
    """
    cached = cache.get('woo_pending_count')
    if cached is not None:
        return JsonResponse(cached)

    try:
        cfg = WooConfig.from_db()
    except WooError:
        result = {'count': 0, 'has_unprocessed': False, 'error': 'not_configured'}
        cache.set('woo_pending_count', result, 300)
        return JsonResponse(result)

    total = 0
    for status in ('pending', 'processing'):
        try:
            orders, hdr = list_orders(cfg, status=status, per_page=1, order='desc')
            total += int(hdr.get('X-WP-Total') or 0)
        except WooError:
            pass  # Silently skip on API errors

    result = {'count': total, 'has_unprocessed': total > 0}
    cache.set('woo_pending_count', result, 300)  # 5 min TTL
    return JsonResponse(result)
