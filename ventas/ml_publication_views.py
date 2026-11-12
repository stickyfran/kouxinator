from __future__ import annotations

import json
from decimal import Decimal
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from integrations.mercadolibre_pull import (
    MLPullConfig,
    MLPullError,
    get_item_detail,
    list_items,
    update_item,
    update_item_description,
    update_item_pictures,
)
from integrations.mercadolibre_push import (
    ml_price_for_modelo_and_link,
    ml_price_for_precio_lista,
    run_ml_price_push_for_queryset,
    single_modelo_ml_price_push,
)
from produccion.models import ConfiguracionIntegraciones, Modelo, PrecioCategoria
from ventas.models import ModeloMercadoLibre


def invalidate_ml_pubs_cache():
    """Incrementa la versión del caché de publicaciones ML para invalidar todas las páginas."""
    ver = cache.get("ml_pubs:ver") or 1
    cache.set("ml_pubs:ver", int(ver) + 1, 86400)


@login_required
def ml_publications_list(request):
    """
    Lista las publicaciones de MercadoLibre del vendedor.
    Cruza cada publicación con ModeloMercadoLibre para mostrar si está vinculada a un Modelo local
    y calcula el precio sugerido y neto estimado según el esquema de costos + comisión de ML (Clásica vs Premium).
    """
    offset = int(request.GET.get('offset', 0))
    limit = int(request.GET.get('limit', 20))
    status = request.GET.get('status', '').strip() or None
    query = request.GET.get('q', '').strip() or None

    cfg_db = ConfiguracionIntegraciones.get_solo()
    comision_clasica = cfg_db.ml_comision_clasica_porcentaje or Decimal("16.50")
    comision_premium = cfg_db.ml_comision_premium_porcentaje or Decimal("33.00")
    costo_fijo = cfg_db.ml_costo_fijo_por_venta or Decimal("0.00")

    items = []
    total = 0
    error_msg = None

    try:
        cfg = MLPullConfig.from_db()
        refresh = request.GET.get('refresh') == '1'
        if refresh:
            invalidate_ml_pubs_cache()
        ver = cache.get("ml_pubs:ver") or 1
        cache_key = f"ml_pubs:v{ver}:{offset}:{limit}:{status or ''}:{query or ''}"
        res = None if refresh else cache.get(cache_key)
        if res is None:
            res = list_items(cfg, offset=offset, limit=limit, status=status, query=query)
            cache.set(cache_key, res, 3600)
        total = res.get('total', 0)
        raw_items = res.get('results', [])

        # Buscar todos los vínculos existentes para optimizar la consulta
        ml_ids = [it['id'] for it in raw_items if it.get('id')]
        links = ModeloMercadoLibre.objects.filter(ml_item_id__in=ml_ids).select_related('modelo')
        link_map = {l.ml_item_id: l for l in links}
        cat_map = {c.letra: c for c in PrecioCategoria.objects.all()}

        for it in raw_items:
            item_id = it.get('id', '')
            link = link_map.get(item_id)
            precio_actual = Decimal(str(it.get('price', 0)))
            listing_type_id = it.get('listing_type_id', '')

            if link and listing_type_id and link.listing_type_id != listing_type_id:
                ModeloMercadoLibre.objects.filter(ml_item_id=item_id).update(listing_type_id=listing_type_id)

            comision_pct = comision_premium if listing_type_id == 'gold_pro' else comision_clasica
            comision_monto = (precio_actual * comision_pct / Decimal("100")).quantize(Decimal("0.01"))

            precio_sugerido = None
            costo_produccion = Decimal("0.00")
            neto_estimado = None
            es_premium = listing_type_id == 'gold_pro'

            if link and link.modelo:
                precio_sugerido = ml_price_for_modelo_and_link(
                    link.modelo, link=link, listing_type_id=listing_type_id, cat_map=cat_map
                )
                costo_produccion = link.modelo.costo_total
                neto_estimado = (precio_actual - comision_monto - costo_fijo - costo_produccion).quantize(Decimal("0.01"))
            else:
                neto_estimado = (precio_actual - comision_monto - costo_fijo).quantize(Decimal("0.01"))

            items.append({
                'id': item_id,
                'title': it.get('title', ''),
                'price': precio_actual,
                'precio_sugerido': precio_sugerido,
                'thumbnail': it.get('thumbnail', ''),
                'status': it.get('status', ''),
                'available_quantity': it.get('available_quantity', 0),
                'permalink': it.get('permalink', ''),
                'category_id': it.get('category_id', ''),
                'listing_type_id': listing_type_id,
                'es_premium': es_premium,
                'comision_pct': comision_pct,
                'comision_monto': comision_monto,
                'costo_fijo': costo_fijo,
                'costo_produccion': costo_produccion,
                'neto_estimado': neto_estimado,
                'link': link,
                'modelo': link.modelo if link else None,
            })

    except MLPullError as e:
        error_msg = str(e)
    except Exception as e:
        error_msg = f"Error al consultar Mercado Libre: {e}"

    context = {
        'items': items,
        'total': total,
        'offset': offset,
        'limit': limit,
        'status': status or '',
        'query': query or '',
        'comision_clasica': comision_clasica,
        'comision_premium': comision_premium,
        'costo_fijo': costo_fijo,
        'error_msg': error_msg,
    }
    if request.GET.get('partial') == '1':
        return render(request, 'ventas/partials/_ml_publications_content.html', context)
    return render(request, 'ventas/ml_publications_list.html', context)


@login_required
def ml_publication_edit(request, ml_item_id):
    """
    Página de edición completa para una publicación individual de Mercado Libre.
    Muestra desglose de neto estimado contemplando envío/comisiones/cuotas de ML.
    """
    cfg_db = ConfiguracionIntegraciones.get_solo()
    comision_clasica = cfg_db.ml_comision_clasica_porcentaje or Decimal("16.50")
    comision_premium = cfg_db.ml_comision_premium_porcentaje or Decimal("33.00")
    costo_fijo = cfg_db.ml_costo_fijo_por_venta or Decimal("0.00")

    item = None
    error_msg = None
    link = ModeloMercadoLibre.objects.filter(ml_item_id=ml_item_id, ml_variation_id__isnull=True).select_related('modelo').first()
    if not link:
        link = ModeloMercadoLibre.objects.filter(ml_item_id=ml_item_id).select_related('modelo').first()

    precio_sugerido = None
    neto_info = None
    all_modelos = Modelo.objects.filter(is_deleted=False).order_by('nombre', 'talle', 'color')
    modelos_agrupados = []
    _seen_nombres = set()
    for m in all_modelos:
        key = (m.nombre or '').strip().lower()
        if key not in _seen_nombres:
            _seen_nombres.add(key)
            modelos_agrupados.append(m)

    # Links para variaciones
    existing_var_links = ModeloMercadoLibre.objects.filter(
        ml_item_id=ml_item_id, ml_variation_id__isnull=False
    ).select_related('modelo')
    variation_links = {str(vl.ml_variation_id): vl for vl in existing_var_links}

    try:
        cfg = MLPullConfig.from_db()
        res = get_item_detail(cfg, ml_item_id)
        if res.get('ok') and res.get('item'):
            item = res['item']
        else:
            item = res

        if item:
            precio_actual = Decimal(str(item.get('price', 0)))
            listing_type_id = item.get('listing_type_id', '')
            comision_pct = comision_premium if listing_type_id == 'gold_pro' else comision_clasica
            comision_monto = (precio_actual * comision_pct / Decimal("100")).quantize(Decimal("0.01"))
            costo_prod = link.modelo.costo_total if (link and link.modelo) else Decimal("0.00")
            neto_limpio = (precio_actual - comision_monto - costo_fijo - costo_prod).quantize(Decimal("0.01"))

            neto_info = {
                'listing_type_id': listing_type_id,
                'es_premium': listing_type_id == 'gold_pro',
                'tipo_nombre': 'Premium (Cuotas sin interés)' if listing_type_id == 'gold_pro' else 'Clásica',
                'comision_pct': comision_pct,
                'comision_monto': comision_monto,
                'costo_fijo': costo_fijo,
                'costo_produccion': costo_prod,
                'neto_limpio': neto_limpio,
            }

            if listing_type_id:
                ModeloMercadoLibre.objects.filter(ml_item_id=ml_item_id).exclude(
                    listing_type_id=listing_type_id
                ).update(listing_type_id=listing_type_id)

            if link and link.modelo:
                precio_sugerido = ml_price_for_modelo_and_link(
                    link.modelo, link=link, listing_type_id=listing_type_id
                )

            if 'variations' in item and isinstance(item['variations'], list):
                for var in item['variations']:
                    var_id_str = str(var.get('id', ''))
                    vl = variation_links.get(var_id_str)
                    var['link'] = vl
                    var['modelo_id'] = vl.modelo_id if vl else None

    except MLPullError as e:
        error_msg = str(e)
    except Exception as e:
        error_msg = f"Error al cargar la publicación: {e}"

    context = {
        'ml_item_id': ml_item_id,
        'item': item,
        'link': link,
        'modelo': link.modelo if link else None,
        'precio_sugerido': precio_sugerido,
        'neto_info': neto_info,
        'comision_clasica': comision_clasica,
        'comision_premium': comision_premium,
        'costo_fijo': costo_fijo,
        'error_msg': error_msg,
        'all_modelos': all_modelos,
        'modelos_agrupados': modelos_agrupados,
        'variation_links': variation_links,
    }
    return render(request, 'ventas/ml_publication_edit.html', context)


# ─────────────────────────────────────────────────────────────
# ENDPOINTS AJAX PARA EDICIÓN INDIVIDUAL DE CAMPOS
# ─────────────────────────────────────────────────────────────

@login_required
@require_POST
def ajax_ml_update_title(request):
    """Actualiza el título de una publicación."""
    ml_item_id = request.POST.get('ml_item_id', '').strip()
    title = request.POST.get('title', '').strip()

    if not ml_item_id or not title:
        return JsonResponse({'ok': False, 'error': 'Falta ml_item_id o título.'}, status=400)
    if len(title) > 60:
        return JsonResponse({'ok': False, 'error': 'El título no puede superar los 60 caracteres.'}, status=400)

    try:
        cfg = MLPullConfig.from_db()
        res = update_item(cfg, ml_item_id, {'title': title})
        invalidate_ml_pubs_cache()
        return JsonResponse({'ok': True, 'item': res})
    except MLPullError as e:
        return JsonResponse({'ok': False, 'error': str(e)}, status=400)
    except Exception as e:
        return JsonResponse({'ok': False, 'error': f"Error inesperado: {e}"}, status=500)


@login_required
@require_POST
def ajax_ml_update_price(request):
    """Actualiza el precio de una publicación."""
    ml_item_id = request.POST.get('ml_item_id', '').strip()
    price_str = request.POST.get('price', '').strip()

    if not ml_item_id or not price_str:
        return JsonResponse({'ok': False, 'error': 'Falta ml_item_id o precio.'}, status=400)

    try:
        price = float(price_str)
        if price <= 0:
            return JsonResponse({'ok': False, 'error': 'El precio debe ser positivo.'}, status=400)
    except ValueError:
        return JsonResponse({'ok': False, 'error': 'Precio inválido.'}, status=400)

    try:
        cfg = MLPullConfig.from_db()
        res = update_item(cfg, ml_item_id, {'price': price})
        invalidate_ml_pubs_cache()
        return JsonResponse({'ok': True, 'item': res})
    except MLPullError as e:
        return JsonResponse({'ok': False, 'error': str(e)}, status=400)
    except Exception as e:
        return JsonResponse({'ok': False, 'error': f"Error inesperado: {e}"}, status=500)


@login_required
@require_POST
def ajax_ml_update_description(request):
    """Actualiza la descripción de una publicación."""
    ml_item_id = request.POST.get('ml_item_id', '').strip()
    description = request.POST.get('description', '').strip()

    if not ml_item_id:
        return JsonResponse({'ok': False, 'error': 'Falta ml_item_id.'}, status=400)

    try:
        cfg = MLPullConfig.from_db()
        res = update_item_description(cfg, ml_item_id, description)
        return JsonResponse({'ok': True, 'data': res})
    except MLPullError as e:
        return JsonResponse({'ok': False, 'error': str(e)}, status=400)
    except Exception as e:
        return JsonResponse({'ok': False, 'error': f"Error inesperado: {e}"}, status=500)


@login_required
@require_POST
def ajax_ml_update_stock(request):
    """Actualiza la cantidad disponible (stock) de una publicación."""
    ml_item_id = request.POST.get('ml_item_id', '').strip()
    qty_str = request.POST.get('available_quantity', '').strip()

    if not ml_item_id or not qty_str:
        return JsonResponse({'ok': False, 'error': 'Falta ml_item_id o cantidad.'}, status=400)

    try:
        qty = int(qty_str)
        if qty < 0:
            return JsonResponse({'ok': False, 'error': 'La cantidad no puede ser negativa.'}, status=400)
    except ValueError:
        return JsonResponse({'ok': False, 'error': 'Cantidad inválida.'}, status=400)

    try:
        cfg = MLPullConfig.from_db()
        res = update_item(cfg, ml_item_id, {'available_quantity': qty})
        invalidate_ml_pubs_cache()
        return JsonResponse({'ok': True, 'item': res})
    except MLPullError as e:
        return JsonResponse({'ok': False, 'error': str(e)}, status=400)
    except Exception as e:
        return JsonResponse({'ok': False, 'error': f"Error inesperado: {e}"}, status=500)


@login_required
@require_POST
def ajax_ml_update_status(request):
    """Pausa, activa o cierra una publicación ('active', 'paused', 'closed')."""
    ml_item_id = request.POST.get('ml_item_id', '').strip()
    status = request.POST.get('status', '').strip().lower()

    if not ml_item_id or status not in ['active', 'paused', 'closed']:
        return JsonResponse({'ok': False, 'error': 'Estado inválido. Opciones: active, paused, closed.'}, status=400)

    try:
        cfg = MLPullConfig.from_db()
        res = update_item(cfg, ml_item_id, {'status': status})
        invalidate_ml_pubs_cache()
        return JsonResponse({'ok': True, 'item': res})
    except MLPullError as e:
        return JsonResponse({'ok': False, 'error': str(e)}, status=400)
    except Exception as e:
        return JsonResponse({'ok': False, 'error': f"Error inesperado: {e}"}, status=500)


@login_required
@require_POST
def ajax_ml_update_images(request):
    """Actualiza la lista de imágenes ordenadas para una publicación."""
    ml_item_id = request.POST.get('ml_item_id', '').strip()
    pictures_json = request.POST.get('pictures_json', '').strip()

    if not ml_item_id or not pictures_json:
        return JsonResponse({'ok': False, 'error': 'Falta ml_item_id o datos de imágenes.'}, status=400)

    try:
        pictures = json.loads(pictures_json)
        if not isinstance(pictures, list):
            return JsonResponse({'ok': False, 'error': 'Formato de imágenes inválido.'}, status=400)
    except Exception:
        return JsonResponse({'ok': False, 'error': 'JSON de imágenes inválido.'}, status=400)

    try:
        cfg = MLPullConfig.from_db()
        res = update_item_pictures(cfg, ml_item_id, pictures)
        invalidate_ml_pubs_cache()
        return JsonResponse({'ok': True, 'item': res})
    except MLPullError as e:
        return JsonResponse({'ok': False, 'error': str(e)}, status=400)
    except Exception as e:
        return JsonResponse({'ok': False, 'error': f"Error inesperado: {e}"}, status=500)


@login_required
@require_POST
def ajax_ml_upload_image(request):
    """
    Sube una nueva imagen a una publicación de Mercado Libre.
    Recibe ml_item_id e 'image_file' (o 'image_url').
    """
    import os
    from django.core.files.base import ContentFile
    from django.core.files.storage import default_storage

    ml_item_id = request.POST.get('ml_item_id', '').strip()
    image_url = request.POST.get('image_url', '').strip()
    image_file = request.FILES.get('image_file')

    if not ml_item_id or (not image_file and not image_url):
        return JsonResponse({'ok': False, 'error': 'Falta ml_item_id o archivo de imagen.'}, status=400)

    try:
        cfg = MLPullConfig.from_db()
        detail_res = get_item_detail(cfg, ml_item_id)
        item = detail_res.get('item', detail_res)
        current_pictures = item.get('pictures', [])
        payload_pictures = [{'id': pic['id']} for pic in current_pictures if pic.get('id')]

        if image_file:
            filename = f"ml_{ml_item_id}_{image_file.name}"
            saved_path = default_storage.save(os.path.join('ml_temp', filename), ContentFile(image_file.read()))
            full_media_url = default_storage.url(saved_path)
            public_url = request.build_absolute_uri(full_media_url)
            payload_pictures.append({'source': public_url})
        elif image_url:
            payload_pictures.append({'source': image_url})

        res = update_item_pictures(cfg, ml_item_id, payload_pictures)
        invalidate_ml_pubs_cache()
        return JsonResponse({'ok': True, 'item': res})
    except MLPullError as e:
        return JsonResponse({'ok': False, 'error': str(e)}, status=400)
    except Exception as e:
        return JsonResponse({'ok': False, 'error': f"Error inesperado al subir imagen: {e}"}, status=500)


@login_required
@require_POST
def ajax_ml_delete_image(request):
    """
    Elimina una imagen de una publicación de Mercado Libre por su picture_id.
    """
    ml_item_id = request.POST.get('ml_item_id', '').strip()
    picture_id = request.POST.get('picture_id', '').strip()

    if not ml_item_id or not picture_id:
        return JsonResponse({'ok': False, 'error': 'Falta ml_item_id o picture_id.'}, status=400)

    try:
        cfg = MLPullConfig.from_db()
        detail_res = get_item_detail(cfg, ml_item_id)
        item = detail_res.get('item', detail_res)
        current_pictures = item.get('pictures', [])

        updated_pictures = [{'id': pic['id']} for pic in current_pictures if pic.get('id') and pic['id'] != picture_id]

        if not updated_pictures:
            return JsonResponse({'ok': False, 'error': 'No se puede eliminar la única imagen de la publicación.'}, status=400)

        res = update_item_pictures(cfg, ml_item_id, updated_pictures)
        invalidate_ml_pubs_cache()
        return JsonResponse({'ok': True, 'item': res})
    except MLPullError as e:
        return JsonResponse({'ok': False, 'error': str(e)}, status=400)
    except Exception as e:
        return JsonResponse({'ok': False, 'error': f"Error inesperado al eliminar imagen: {e}"}, status=500)


@login_required
@require_POST
def ajax_ml_update_variation(request):
    """
    Actualiza precio y/o disponible_quantity de una variación en Mercado Libre.
    """
    ml_item_id = request.POST.get('ml_item_id', '').strip()
    variation_id = request.POST.get('variation_id', '').strip()
    price_str = request.POST.get('price', '').strip()
    qty_str = request.POST.get('available_quantity', '').strip()

    if not ml_item_id or not variation_id:
        return JsonResponse({'ok': False, 'error': 'Falta ml_item_id o variation_id.'}, status=400)

    var_payload = {'id': int(variation_id) if variation_id.isdigit() else variation_id}
    if price_str:
        try:
            var_payload['price'] = float(price_str)
        except ValueError:
            return JsonResponse({'ok': False, 'error': 'Precio inválido.'}, status=400)
    if qty_str:
        try:
            var_payload['available_quantity'] = int(qty_str)
        except ValueError:
            return JsonResponse({'ok': False, 'error': 'Cantidad inválida.'}, status=400)

    try:
        cfg = MLPullConfig.from_db()
        res = update_item(cfg, ml_item_id, {'variations': [var_payload]})
        invalidate_ml_pubs_cache()
        return JsonResponse({'ok': True, 'item': res})
    except MLPullError as e:
        return JsonResponse({'ok': False, 'error': str(e)}, status=400)
    except Exception as e:
        return JsonResponse({'ok': False, 'error': f"Error inesperado al actualizar variación: {e}"}, status=500)


@login_required
@require_POST
def ajax_ml_link_modelo(request):
    """
    Vincula o desvincula un Modelo local con una publicación o variación de Mercado Libre.
    """
    ml_item_id = request.POST.get('ml_item_id', '').strip()
    variation_id = request.POST.get('variation_id', '').strip() or None
    modelo_id = request.POST.get('modelo_id', '').strip()

    if not ml_item_id:
        return JsonResponse({'ok': False, 'error': 'Falta ml_item_id.'}, status=400)

    if not modelo_id:
        ModeloMercadoLibre.objects.filter(ml_item_id=ml_item_id, ml_variation_id=variation_id).delete()
        invalidate_ml_pubs_cache()
        return JsonResponse({'ok': True, 'linked': False})

    listing_type_id = request.POST.get('listing_type_id', '').strip()
    if not listing_type_id:
        try:
            cfg = MLPullConfig.from_db()
            detail = get_item_detail(cfg, ml_item_id)
            it = detail.get('item', detail) if isinstance(detail, dict) else {}
            listing_type_id = (it.get('listing_type_id') or '').strip()
        except Exception:
            listing_type_id = ''

    modelo = get_object_or_404(Modelo, pk=modelo_id)
    defaults = {'modelo': modelo}
    if listing_type_id:
        defaults['listing_type_id'] = listing_type_id
    link, _ = ModeloMercadoLibre.objects.update_or_create(
        ml_item_id=ml_item_id,
        ml_variation_id=variation_id,
        defaults=defaults
    )
    invalidate_ml_pubs_cache()
    return JsonResponse({'ok': True, 'linked': True, 'modelo_nombre': str(modelo)})


# ─────────────────────────────────────────────────────────────
# PUSH MASIVO Y PUSH INDIVIDUAL DE PRECIOS ML
# ─────────────────────────────────────────────────────────────

@login_required
def edicion_masiva_ml_push(request):
    """
    Push masivo de precios hacia MercadoLibre (todos los Modelos vinculados via ModeloMercadoLibre).
    GET: Pre-check (devuelve cantidad de modelos vinculados vs no vinculados).
    POST: Ejecuta el push de precios calculados con markup + comisión de ML.
    """
    qs_all = Modelo.objects.filter(is_deleted=False)
    linked_modelo_ids = set(ModeloMercadoLibre.objects.values_list('modelo_id', flat=True))

    # Pre-check (GET)
    if request.method == 'GET':
        with_ml = qs_all.filter(id__in=linked_modelo_ids).count()
        without_ml = qs_all.exclude(id__in=linked_modelo_ids).count()
        return JsonResponse({
            'total_linked': with_ml,
            'total_unlinked': without_ml,
        })

    # POST: Ejecutar push
    dry_run = (request.POST.get('dry_run') or '').strip() == '1'
    is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'

    linked_qs = qs_all.filter(id__in=linked_modelo_ids)

    result = {
        'ok': False,
        'updated': 0,
        'dry_run': dry_run,
        'skipped': 0,
        'conflicts': None,
        'errors': None,
        'items_sent': 0,
        'error_msg': None,
    }

    try:
        res, items, skipped, conflicts = run_ml_price_push_for_queryset(linked_qs, dry_run=dry_run)
        result.update({
            'ok': True,
            'updated': res.get('updated', 0),
            'skipped': skipped,
            'conflicts': conflicts,
            'errors': res.get('errors'),
            'items_sent': len(items),
        })
    except MLPullError as e:
        result['error_msg'] = str(e)
        if is_ajax:
            return JsonResponse(result, status=400)
        messages.error(request, f'Mercado Libre Push: {e}')
        return redirect('produccion:edicion_masiva_precios')
    except Exception as e:
        result['error_msg'] = f"Error inesperado: {e}"
        if is_ajax:
            return JsonResponse(result, status=500)
        messages.error(request, f'Mercado Libre Push: {e}')
        return redirect('produccion:edicion_masiva_precios')

    if is_ajax:
        return JsonResponse(result)

    verb = 'Simulación' if dry_run else 'Sincronización'
    messages.success(
        request,
        f'{verb} Mercado Libre OK. Actualizados={result["updated"]} (enviados {result["items_sent"]})',
    )
    if conflicts:
        messages.warning(request, f'Conflictos de precio detectados en {len(conflicts)} ítems ML.')
    return redirect('produccion:edicion_masiva_precios')


@login_required
def modelo_push_mercadolibre(request, pk):
    """
    Push de precio individual para un modelo específico hacia MercadoLibre.
    """
    modelo = get_object_or_404(Modelo, pk=pk)
    dry_run = (request.POST.get('dry_run') or '').strip() == '1'

    try:
        res, price = single_modelo_ml_price_push(modelo, dry_run=dry_run)
        verb = 'Simulación' if dry_run else 'Push'
        messages.success(
            request,
            f"Mercado Libre {verb} OK para '{modelo.nombre}': precio calculado {price} ARS. Actualizados={res.get('updated')}"
        )
        if res.get('errors'):
            messages.warning(request, f"Errores reportados por ML: {res.get('errors')}")
    except MLPullError as e:
        messages.error(request, f"Error Mercado Libre push: {e}")
    except Exception as e:
        messages.error(request, f"Error inesperado en push a ML: {e}")

    return redirect('produccion:modelo_edit', pk=pk)
