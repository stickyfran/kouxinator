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

import re

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from integrations.mercadolibre_pull import (
    MLPullConfig,
    MLPullError,
    pull_order_detail as ml_pull_order_detail,
    pull_orders as ml_pull_orders,
    trigger_sync,
)
from integrations.woocommerce import WooConfig, WooError, get_order as woo_get_order, list_orders, update_order_status
from koux_flexible.roles import permiso_required

from ventas.external_import_services import (
    mercadolibre_order_to_prefill,
    woo_order_to_prefill,
)
from ventas.models import PedidoExternoVinculo, PedidoExternoIgnorado, MLPendingItem, MLOrderClaim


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
def mercadolibre_orders_list(request):
    """Lista órdenes ML desde el plugin WP (pull) con datos enriquecidos."""
    try:
        cfg = MLPullConfig.from_db()
    except MLPullError as e:
        messages.error(request, f'ML Pull: {e}')
        return redirect('ventas:importaciones_hub')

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

    # Fetch already-imported vinculaciones
    imported_ids = set(
        PedidoExternoVinculo.objects.filter(
            source=PedidoExternoVinculo.SOURCE_MERCADOLIBRE,
            external_id__in=ml_order_ids,
        ).values_list('external_id', flat=True)
    )

    rows = []
    for r in orders:
        oid = r.get('ml_order_id', '')
        total_amount = r.get('total_amount')
        if total_amount is None:
            total_amount = 0
        buyer = r.get('buyer') or {}
        items = r.get('items') or []
        raw_json = r.get('raw_json') or {}

        # Try to get date from raw_json, fallback to top-level
        date_created = r.get('date_created', '')
        if not date_created and raw_json:
            date_created = raw_json.get('date_created', '')

        # Count pending claims
        order_claims = claims_by_order.get(oid, [])
        open_claims = [c for c in order_claims if c.status in ('open', 'under_review')]

        rows.append({
            'id': oid,
            'status': r.get('status', ''),
            'total': total_amount,
            'currency_id': r.get('currency_id', 'ARS'),
            'buyer_nickname': buyer.get('nickname', ''),
            'buyer_name': f"{buyer.get('first_name', '')} {buyer.get('last_name', '')}".strip(),
            'date_created': date_created,
            'items_count': len(items),
            'already_imported': oid in imported_ids,
            'open_claims_count': len(open_claims),
            'total_claims_count': len(order_claims),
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
        request,
        'Datos del pedido de Mercado Libre cargados en Venta rápida. Agregá los items manualmente.',
    )
    return redirect('ventas:venta_rapida')


# ─── Tablero de revision: items ML sin vinculo ─────────────────
@login_required
@permiso_required('ventas.crear')
def mercadolibre_pending_items(request):
    """Tablero de revision: items ML sin vinculo a Modelo local."""
    from .models import MLPendingItem, ModeloMercadoLibre
    from produccion.models import Modelo

    items = MLPendingItem.objects.filter(resolved=False).select_related('suggested_modelo')

    if request.method == 'POST' and 'resolve_item' in request.POST:
        item_id = request.POST.get('item_id', '')
        modelo_id = request.POST.get('modelo_id', '')
        if item_id and modelo_id:
            try:
                item = MLPendingItem.objects.get(pk=item_id, resolved=False)
                modelo = Modelo.objects.get(pk=modelo_id)
                ModeloMercadoLibre.objects.get_or_create(
                    ml_item_id=item.ml_item_id,
                    defaults={
                        'modelo': modelo,
                        'notas': f'Vinculado desde tablero. Order: {item.ml_order_id}',
                    },
                )
                item.resolved = True
                item.suggested_modelo = modelo
                item.save()
                messages.success(request, f'Item {item.ml_item_id} vinculado a {modelo}.')
            except (MLPendingItem.DoesNotExist, Modelo.DoesNotExist) as e:
                messages.error(request, str(e))
            except Exception as e:
                messages.error(request, f'Error al vincular: {e}')
        return redirect('ventas:mercadolibre_pending_items')

    modelos = Modelo.objects.filter(is_deleted=False).order_by('nombre')

    # Auto-suggest by keyword matching on title
    items_with_suggestions = []
    for item in items:
        suggested = None
        if item.ml_item_title and not item.suggested_modelo_id:
            keywords = item.ml_item_title.lower().split()
            for kw in keywords:
                if len(kw) < 3:
                    continue
                match = Modelo.objects.filter(
                    is_deleted=False,
                    nombre__icontains=kw,
                ).first()
                if match:
                    suggested = match
                    break
            if not suggested:
                # Try matching color names from title
                for color_word in ['negro', 'blanco', 'rojo', 'azul', 'verde', 'gris', 'rosa', 'lila', 'bordo']:
                    if color_word in item.ml_item_title.lower():
                        match = Modelo.objects.filter(
                            is_deleted=False,
                            color__icontains=color_word,
                        ).first()
                        if match:
                            suggested = match
                            break
        items_with_suggestions.append({
            'item': item,
            'suggested': suggested or item.suggested_modelo,
        })

    return render(request, 'ventas/ml_pending_items.html', {
        'items_with_suggestions': items_with_suggestions,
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


# ─── API: conteo de items pendientes / reclamos abiertos de ML ──
@login_required
def ml_pending_count_api(request):
    """
    API lightweight (GET). Retorna JSON con la cantidad de items
    pendientes de vínculo + reclamos abiertos en Mercado Libre.

    Solo consulta DB local (no golpea el plugin WP). Cachea 5 min.
    """
    cached = cache.get('ml_pending_count')
    if cached is not None:
        return JsonResponse(cached)

    # Check if ML is configured
    try:
        MLPullConfig.from_db()
    except MLPullError:
        result = {'count': 0, 'has_pending': False, 'error': 'not_configured'}
        cache.set('ml_pending_count', result, 300)
        return JsonResponse(result)

    pending_items_count = 0
    open_claims_count = 0

    try:
        pending_items_count = MLPendingItem.objects.filter(resolved=False).count()
    except Exception:
        pass

    try:
        open_claims_count = MLOrderClaim.objects.filter(
            status__in=['open', 'under_review']
        ).count()
    except Exception:
        pass

    total = pending_items_count + open_claims_count

    result = {
        'count': total,
        'has_pending': total > 0,
        'pending_items_count': pending_items_count,
        'open_claims_count': open_claims_count,
    }
    cache.set('ml_pending_count', result, 300)  # 5 min TTL
    return JsonResponse(result)
