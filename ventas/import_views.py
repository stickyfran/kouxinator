"""Vistas: importar pedidos desde WooCommerce y Mercado Libre.

Solo se expone el flujo de **prefill** — los datos del pedido externo se
cargan en Venta rápida (cliente, envío, notas y canal), pero **no** se
insertan ítems automáticamente. El usuario decide manualmente si vende
desde stock o produce, como en cualquier venta.
"""
from __future__ import annotations

import secrets
from datetime import timedelta
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpResponseBadRequest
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
from integrations.woocommerce import WooConfig, WooError, get_order as woo_get_order, list_orders
from kouxinator.roles import permiso_required
from ventas.external_import_services import (
    mercadolibre_order_to_prefill,
    woo_order_to_prefill,
    _resolve_canal_web,
)
from ventas.models import MercadoLibreToken, PedidoExternoVinculo, Pedido, EstadoPedido, MetodoPago


@login_required
@permiso_required('ventas.crear')
def importaciones_hub(request):
    """Índice de importaciones externas."""
    cfg = WooConfig.from_db()
    woo_ok = bool((cfg.base_url or '').strip() and (cfg.consumer_key or (cfg.username and cfg.app_password)))
    ml_ok = False
    try:
        MercadoLibreConfig.from_db()
        ml_ok = MercadoLibreToken.objects.exclude(access_token='').exists()
    except MercadoLibreError:
        pass
    return render(request, 'ventas/importaciones_hub.html', {
        'woo_configured': woo_ok,
        'ml_configured': ml_ok,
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
    status = (request.GET.get('status') or '').strip() or None
    try:
        orders, hdr = list_orders(cfg, page=page, per_page=20, status=status, order='desc', orderby='date')
    except WooError as e:
        messages.error(request, f'WooCommerce: {e}')
        orders, hdr = [], {}

    total_pages = int(hdr.get('X-WP-TotalPages') or 1)
    total = int(hdr.get('X-WP-Total') or len(orders))
    prev_page = page - 1 if page > 1 else None
    next_page = page + 1 if page < total_pages else None

    # ── Buscar órdenes ya importadas o ignoradas ──
    imported_ids = set(
        PedidoExternoVinculo.objects.filter(source=PedidoExternoVinculo.SOURCE_WOOCOMMERCE)
        .values_list('external_id', flat=True)
    )

    show_imported = request.GET.get('show_imported') == '1'

    rows = []
    for o in orders:
        oid = str(o.get('id', ''))
        already_imported = oid in imported_ids
        if already_imported and not show_imported:
            continue
        first = (o.get('billing') or {}).get('first_name') or ''
        last = (o.get('billing') or {}).get('last_name') or ''
        shipping = o.get('shipping') or {}
        billing = o.get('billing') or {}
        city = (shipping.get('city') or billing.get('city') or '').strip()
        state = (shipping.get('state') or billing.get('state') or '').strip()
        addr_parts = [p for p in [city, state] if p]
        rows.append({
            'id': oid,
            'status': o.get('status', ''),
            'date': o.get('date_created', ''),
            'total': o.get('total', '0'),
            'currency': o.get('currency', 'ARS'),
            'customer': f'{first} {last}'.strip(),
            'direction': ', '.join(addr_parts) if addr_parts else '—',
            'already_imported': already_imported,
        })

    return render(request, 'ventas/importaciones_woocommerce.html', {
        'orders': rows,
        'page': page,
        'total_pages': max(1, total_pages),
        'total': total,
        'status_filter': status or '',
        'prev_page': prev_page,
        'next_page': next_page,
        'show_imported': show_imported,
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
    """Acción masiva: marca órdenes seleccionadas como Finalizado (ventas previas al sistema)."""
    order_ids = request.POST.getlist('order_ids')
    if not order_ids:
        messages.warning(request, 'No seleccionaste ninguna orden.')
        return redirect('ventas:woocommerce_orders')

    try:
        cfg = WooConfig.from_db()
    except WooError as e:
        messages.error(request, str(e))
        return redirect('ventas:woocommerce_orders')

    canal = _resolve_canal_web()
    if not canal:
        messages.error(request, 'No hay ningún canal de venta configurado.')
        return redirect('ventas:woocommerce_orders')

    estado, _ = EstadoPedido.objects.get_or_create(
        nombre='Finalizado',
        defaults={'color': '#22c55e', 'icono': 'fa-check-circle'},
    )
    metodo_pago = MetodoPago.objects.filter(activo=True).first()

    creados = 0
    omitidos = 0
    errores = []

    with transaction.atomic():
        for oid in order_ids:
            oid_str = str(oid).strip()
            if not oid_str:
                continue

            # Verificar si ya existe un vínculo
            if PedidoExternoVinculo.objects.filter(
                source=PedidoExternoVinculo.SOURCE_WOOCOMMERCE,
                external_id=oid_str,
            ).exists():
                omitidos += 1
                continue

            # Obtener datos del pedido desde WooCommerce
            try:
                order = woo_get_order(cfg, int(oid_str))
            except WooError as e:
                errores.append(f'#{oid_str}: {e}')
                continue

            billing = order.get('billing') or {}
            first = (billing.get('first_name') or '').strip()
            last = (billing.get('last_name') or '').strip()
            nombre_comprador = (first + ' ' + last).strip() or 'Cliente Woo'
            moneda = 'USD' if (order.get('currency') or '').upper() == 'USD' else 'ARS'

            # Crear Pedido mínimo (sin items)
            pedido = Pedido.objects.create(
                canal=canal,
                estado_logistico=estado,
                cliente=None,
                nombre_comprador=nombre_comprador,
                metodo_pago=metodo_pago,
                moneda_pago=moneda,
                monto_sena=Decimal('0'),
                telefono_envio='',
                direccion_envio='',
                localidad_envio='',
                notas=f'Venta previa al sistema — WooCommerce #{oid_str}',
                requiere_envio=False,
                estado_envio='',
            )

            # Crear vínculo para que no aparezca más en la lista
            PedidoExternoVinculo.objects.create(
                source=PedidoExternoVinculo.SOURCE_WOOCOMMERCE,
                external_id=oid_str,
                pedido=pedido,
            )
            creados += 1

    if creados:
        messages.success(
            request,
            f'{creados} pedido(s) marcado(s) como Finalizado (ventas previas al sistema).',
        )
    if omitidos:
        messages.info(request, f'{omitidos} pedido(s) ya estaban importados y se omitieron.')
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
