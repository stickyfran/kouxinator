from django.shortcuts import render, get_object_or_404, redirect
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.urls import reverse
from django.utils.safestring import mark_safe
from django.db.models import Count, Sum, Q, Subquery, OuterRef, DecimalField as DFDecimalField, Exists, Case, When, Value, IntegerField
from django.db.models.functions import Coalesce
from django.core.paginator import Paginator
from django.core.cache import cache
from django.http import HttpResponse, HttpResponseBadRequest, JsonResponse
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.utils import timezone
from django.core.files.base import ContentFile
from django.views.decorators.http import require_POST
from django.views.decorators.csrf import csrf_exempt
from decimal import Decimal, InvalidOperation
from datetime import timedelta
from urllib.parse import urlparse
import csv, json, io
import logging
import socket
from PIL import Image
from .models import CanalVenta, EstadoPedido, Pedido, DetallePedido, Cliente, CostoTramoEnvio, MovimientoEnvio, MetodoPago, EsquemaPrecioCanal, TRANSICIONES_ENVIO, ESTADO_ENVIO_DICT, ESTADO_ENVIO_CHOICES, sincronizar_estado_logistico, ImagenPedido, PagoPedido, RemitoMayorista, DetalleRemito, PedidoExternoVinculo
from .pedido_canal_cliente import canal_modo_cliente, cliente_mayorista_uruguay
from .pedido_deposito_sync import sincronizar_deposito_unidades_stock_pedido
from .pedido_produccion_cancel import cancelar_produccion_pedido
from .forms import CanalVentaForm, EstadoPedidoForm, PedidoForm, ClienteForm, MetodoPagoForm, EsquemaPrecioCanalFormSet, PagoPedidoForm
from produccion.models import UnidadFisica, Modelo, DepositoMovimiento, Taller, q_stock_disponible_local
from auditoria.utils import audit_crear, audit_editar, audit_eliminar, snapshot
from koux_flexible.roles import permiso_required, tiene_permiso
from koux_flexible.theme_tokens import (
    BADGE_CREATED, BADGE_EDITED, BADGE_DELETED,
    BADGE_ITEM_ADDED, BADGE_ITEM_DELETED, BADGE_ITEM_RESTORED, BADGE_ITEM_MODIFIED,
    BADGE_PAYMENT, BADGE_PAYMENT_DELETED, BADGE_SHIPPING,
    FASE_DEFAULTS, SUBFASE_CORTE_COLOR, SUBFASE_CONFECCION_COLOR,
    SUBFASE_LISTO_COLOR, SUBFASE_PROCESANDO_FALLBACK, ESTADO_DEFAULTS
)


logger = logging.getLogger('ventas.views')

def _fmt_num(val):
    """Formatea un número como string sin decimales innecesarios."""
    try:
        d = Decimal(str(val))
        return str(int(d)) if d == d.to_integral_value() else str(d.normalize())
    except Exception:
        return str(val)

def _metodo_name(mp_id):
    """Devuelve el nombre de un método de pago por ID."""
    if not mp_id or mp_id == 'None':
        return '—'
    try:
        from .models import MetodoPago
        return MetodoPago.objects.filter(pk=int(mp_id)).values_list('nombre', flat=True).first() or f'ID {mp_id}'
    except Exception:
        return f'ID {mp_id}'

def _format_change_value(field, val):
    """Formatea un valor para mostrar en el resumen de cambios."""
    if val == '' or val == 'None' or val is None:
        return '—'
    if field == 'requiere_envio':
        return 'Sí' if val in ('True', '1', True) else 'No'
    if field in ('monto_sena', 'costo_insumos_manual', 'costo_corte_manual', 'costo_confeccion_manual'):
        return f'${_fmt_num(val)}'
    if field == 'canal_id':
        try:
            from .models import CanalVenta
            return CanalVenta.objects.filter(pk=int(val)).values_list('nombre', flat=True).first() or f'ID {val}'
        except Exception:
            return f'ID {val}'
    if field == 'cliente_id':
        try:
            from .models import Cliente
            return Cliente.objects.filter(pk=int(val)).values_list('nombre', flat=True).first() or '—'
        except Exception:
            return '—'
    return val if val else '—'

def _safe_redirect(next_url, fallback_url):
    """Prevent open redirects by only accepting relative paths.
    fallback_url can be a string URL name or a tuple (url_name, *args).
    """
    if next_url:
        parsed = urlparse(next_url)
        if not parsed.netloc and not parsed.scheme:
            return redirect(next_url)
    if isinstance(fallback_url, tuple):
        return redirect(fallback_url[0], *fallback_url[1:])
    return redirect(fallback_url)


def _ajax_or_redirect(request, msg, redirect_url):
    """Return JSON for AJAX requests, or redirect with message.
    redirect_url: nombre de URL (str) o tupla (nombre, *args) como en _safe_redirect.
    """
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({'ok': True, 'msg': msg})
    messages.success(request, msg)
    if isinstance(redirect_url, tuple):
        return redirect(redirect_url[0], *redirect_url[1:])
    return redirect(redirect_url)


def _metodos_pago_cached():
    """MetodoPago activos cacheados 10 min (rara vez cambia)."""
    result = cache.get('metodos_pago_activos')
    if result is None:
        result = list(MetodoPago.objects.filter(activo=True))
        cache.set('metodos_pago_activos', result, 600)
    return result


def _resolve_metodo_moneda_from_post(metodo_raw, moneda_raw):
    """Parse método (FK) y moneda ARS/USD desde POST de formularios."""
    metodo = None
    tid = (metodo_raw or '').strip()
    if tid:
        try:
            pk = int(tid)
            metodo = MetodoPago.objects.filter(pk=pk, activo=True).first()
            if metodo is None:
                metodo = MetodoPago.objects.filter(pk=pk).first()
        except ValueError:
            pass
    moneda = (moneda_raw or 'ARS').strip().upper()
    if moneda not in ('ARS', 'USD'):
        moneda = 'ARS'
    return metodo, moneda


def _remito_cobro_desde_detalles(pedido, detalles):
    """Texto de método y si el total va en USD según ítems (fallback pedido legacy)."""
    nombres_metodo = []
    seen = set()
    for d in detalles:
        if getattr(d, 'metodo_pago_id', None):
            nm = d.metodo_pago.nombre
            if nm not in seen:
                seen.add(nm)
                nombres_metodo.append(nm)
    if nombres_metodo:
        metodo_display = nombres_metodo[0] if len(nombres_metodo) == 1 else 'Varios: ' + ', '.join(nombres_metodo)
    elif getattr(pedido, 'metodo_pago_id', None):
        metodo_display = pedido.metodo_pago.nombre
    else:
        metodo_display = ''

    monedas = {(getattr(d, 'moneda_pago', None) or 'ARS') for d in detalles}
    if not detalles:
        monedas = {(pedido.moneda_pago or 'ARS')}
    total_usd_suffix = monedas == {'USD'}
    moneda_mixed = len(monedas) > 1

    return {
        'metodo_display': metodo_display,
        'total_usd_suffix': total_usd_suffix,
        'moneda_mixed': moneda_mixed,
    }


def _parse_post_money_decimal(raw, *, allow_empty: bool = False) -> Decimal:
    raw = (raw or '').strip().replace(' ', '')
    if raw == '':
        if allow_empty:
            return Decimal('0')
        raise InvalidOperation('empty')
    if ',' in raw and '.' in raw:
        # Ambos presentes: coma es decimal, punto es separador de miles → "1.234,56"
        raw = raw.replace('.', '').replace(',', '.')
    elif '.' in raw and ',' not in raw:
        # Solo puntos: podría ser "33.000" (miles) o "33.50" (decimal legado)
        # Heurística: si hay más de un punto, o el último grupo tiene 3 dígitos
        # y NO tiene exactamente 2 dígitos al final, asumimos separador de miles
        parts = raw.split('.')
        if len(parts) >= 3 or (len(parts) == 2 and len(parts[-1]) == 3):
            raw = raw.replace('.', '')
        # else: un solo punto con 1 o 2 dígitos → tratar como decimal (sin cambios)
    else:
        # Solo comas: "1.234,56" ya fue manejado arriba, aquí es "1234,56"
        raw = raw.replace(',', '.')
    return Decimal(raw)


def _prepare_pedido_detalle_updates_from_post(request, pedido):
    """Valida POST detalle_<pk>_* sin escribir la BD. Devuelve (updates, errores)."""
    errors = []
    updates = []
    for detalle in pedido.items.filter(is_deleted=False):
        pfx = f'detalle_{detalle.pk}_'
        precio_key = f'{pfx}precio_final_cobrado'
        cost_any = any(
            f'{pfx}{name}' in request.POST
            for name in ('costo_insumos_manual', 'costo_corte_manual', 'costo_confeccion_manual')
        )
        if precio_key not in request.POST and not cost_any:
            continue

        if precio_key in request.POST:
            try:
                nuevo_precio = _parse_post_money_decimal(request.POST.get(precio_key))
            except (InvalidOperation, ValueError):
                errors.append(
                    f'Precio inválido en la línea #{detalle.pk}. Usá números (ej: 1500 o 1500,50).'
                )
                continue
            if nuevo_precio < 0:
                errors.append(f'El precio no puede ser negativo (línea #{detalle.pk}).')
                continue
        else:
            nuevo_precio = detalle.precio_final_cobrado

        try:
            costo_insumos = (
                _parse_post_money_decimal(request.POST.get(f'{pfx}costo_insumos_manual'), allow_empty=True)
                if f'{pfx}costo_insumos_manual' in request.POST
                else detalle.costo_insumos_manual
            )
            costo_corte = (
                _parse_post_money_decimal(request.POST.get(f'{pfx}costo_corte_manual'), allow_empty=True)
                if f'{pfx}costo_corte_manual' in request.POST
                else detalle.costo_corte_manual
            )
            costo_confeccion = (
                _parse_post_money_decimal(request.POST.get(f'{pfx}costo_confeccion_manual'), allow_empty=True)
                if f'{pfx}costo_confeccion_manual' in request.POST
                else detalle.costo_confeccion_manual
            )
        except (InvalidOperation, ValueError):
            errors.append(f'Costos inválidos en la línea #{detalle.pk}.')
            continue

        mp, mon = _resolve_metodo_moneda_from_post(
            request.POST.get(f'{pfx}metodo_pago') if f'{pfx}metodo_pago' in request.POST else str(detalle.metodo_pago_id or ''),
            (
                request.POST.get(f'{pfx}moneda_pago')
                if f'{pfx}moneda_pago' in request.POST
                else (detalle.moneda_pago or 'ARS')
            ),
        )

        updates.append({
            'detalle_id': detalle.pk,
            'precio': nuevo_precio,
            'costo_insumos': costo_insumos,
            'costo_corte': costo_corte,
            'costo_confeccion': costo_confeccion,
            'metodo': mp,
            'moneda': mon,
        })
    return updates, errors


def _flush_pedido_detalle_updates(request, pedido, updates):
    """Persiste líneas preparadas y recalcula total."""
    if not updates:
        pedido._history_user = request.user
        pedido.calcular_total()
        return
    ids = [u['detalle_id'] for u in updates]
    detalle_by_id = {
        d.pk: d for d in pedido.items.filter(pk__in=ids, is_deleted=False)
    }
    for u in updates:
        detalle = detalle_by_id.get(u['detalle_id'])
        if not detalle:
            continue
        antes = snapshot(detalle)
        detalle.precio_final_cobrado = u['precio']
        detalle.metodo_pago = u['metodo']
        detalle.moneda_pago = u['moneda']
        detalle.costo_insumos_manual = u['costo_insumos']
        detalle.costo_corte_manual = u['costo_corte']
        detalle.costo_confeccion_manual = u['costo_confeccion']
        detalle._history_user = request.user
        detalle.save(update_fields=[
            'precio_final_cobrado', 'metodo_pago_id', 'moneda_pago',
            'costo_insumos_manual', 'costo_corte_manual', 'costo_confeccion_manual',
        ])
        audit_editar(request, detalle, antes)
    pedido._history_user = request.user
    pedido.calcular_total()


# ─── Dashboard Ventas ─────────────────────────────────────────
@login_required
@permiso_required('ventas.ver')
def dashboard(request):
    # Auto-corregir pedidos "En Producción" con producción completa → "Listo para Entregar"
    # Cacheado 30s para no ejecutar en cada request
    if not cache.get('_dashboard_autocorrect'):
        tiene_items_incompletos = DetallePedido.objects.filter(
            pedido=OuterRef('pk'), is_deleted=False,
        ).exclude(unidad_fisica__estado_produccion__in=['STOCK', 'VENDIDO'])
        tiene_items = DetallePedido.objects.filter(pedido=OuterRef('pk'), is_deleted=False)
        pedidos_listos_ids = list(
            Pedido.objects.filter(estado_logistico__nombre='En Producción')
            .annotate(
                incompletos=Exists(tiene_items_incompletos),
                con_items=Exists(tiene_items),
            )
            .filter(incompletos=False, con_items=True)
            .values_list('pk', flat=True)
        )
        if pedidos_listos_ids:
            estado_listo, _ = EstadoPedido.objects.get_or_create(
                nombre='Listo para Entregar',
                defaults=ESTADO_DEFAULTS['Listo para Entregar'],
            )
            Pedido.objects.filter(pk__in=pedidos_listos_ids).update(estado_logistico=estado_listo)
        cache.set('_dashboard_autocorrect', True, 30)

    # Get filter params
    estado_envio_filter = request.GET.get('estado_envio', '').strip()
    raw_canales = request.GET.getlist('canal')
    parsed_canales = []
    for c in raw_canales:
        for item in str(c).split(','):
            item = item.strip()
            if item:
                parsed_canales.append(item)
    canales_filter = list(dict.fromkeys(parsed_canales))
    canal_filter = ','.join(canales_filter) if canales_filter else ''
    q = request.GET.get('q', '').strip()
    year_filter = request.GET.get('year', '').strip()
    month_filter = request.GET.get('month', '').strip()
    
    # Estados que forman parte de "Procesando"
    procesando_states = ['ENVIAR', 'EN_CAMINO', 'CAMBIO', 'DEVOLUCION', 'ENVIO_KOUX', 'RECIBIDO_KOUX', 'CAMBIO_ENVIAR', 'CAMBIO_EN_CAMINO']
    
    # Base querysets — excluir pedidos de clientes mayoristas (se ven en Pedidos)
    pedidos_qs = Pedido.objects.exclude(cliente__es_mayorista=True)
    
    # Build per-dimension base querysets for badge counts
    base_for_canal_badges = Pedido.objects.exclude(cliente__es_mayorista=True)
    base_for_envio_badges = Pedido.objects.exclude(cliente__es_mayorista=True)
    
    # Apply filters
    if estado_envio_filter:
        if estado_envio_filter == 'procesando':
            # "Procesando" = estados de envío activos o estados logísticos intermedios,
            # pero NUNCA incluir pedidos ya Finalizados/Cancelados (p. ej. Devolución finalizada).
            _procesando_q = (
                Q(estado_envio__in=procesando_states)
                | Q(estado_logistico__nombre__in=['En Producción', 'Listo para Entregar'])
            ) & ~Q(estado_logistico__nombre__in=['Finalizado', 'Cancelado'])
            pedidos_qs = pedidos_qs.filter(_procesando_q)
            base_for_canal_badges = base_for_canal_badges.filter(_procesando_q)
        else:
            pedidos_qs = pedidos_qs.filter(estado_envio=estado_envio_filter)
            base_for_canal_badges = base_for_canal_badges.filter(estado_envio=estado_envio_filter)
    
    if canales_filter:
        pedidos_qs = pedidos_qs.filter(canal_id__in=canales_filter)
        base_for_envio_badges = base_for_envio_badges.filter(canal_id__in=canales_filter)
    
    # Busqueda
    if q:
        pedidos_qs = pedidos_qs.filter(
            Q(notas__icontains=q) | Q(cliente__nombre__icontains=q) | Q(nombre_comprador__icontains=q) | Q(pk__icontains=q)
            | Q(items__unidad_fisica__modelo__nombre__icontains=q)
            | Q(items__unidad_fisica__modelo__color__icontains=q)
            | Q(items__descripcion__icontains=q)
        ).distinct()
    
    # Stats block — cacheado 60s por combo de filtros (salvo con búsqueda de texto)
    # Versionado del cache key para evitar servir stats viejas si cambia la lógica
    canales_cache_token = '_'.join(sorted(canales_filter))
    stats_cache_key = f'dash_stats_v3__{canales_cache_token}__{estado_envio_filter}'
    cached_stats = cache.get(stats_cache_key) if not q else None
    if cached_stats:
        total_pedidos = cached_stats['total_pedidos']
        monto_total = cached_stats['monto_total']
        por_canal = cached_stats['por_canal']
        por_estado = cached_stats['por_estado']
        procesando_count = cached_stats['procesando_count']
    else:
        if q:
            # Con búsqueda de texto el queryset usa .distinct() (por el JOIN con
            # items). En ese caso .count() lo envuelve en subquery, pero
            # aggregate(Sum) sumaría duplicados; los dejamos separados.
            total_pedidos = pedidos_qs.count()
            monto_total = pedidos_qs.aggregate(total=Sum('monto_total'))['total'] or 0
        else:
            agg = pedidos_qs.aggregate(
                total_pedidos=Count('id'),
                monto_total=Sum('monto_total'),
            )
            total_pedidos = agg['total_pedidos'] or 0
            monto_total = agg['monto_total'] or 0
        # Agrupación directa en SQL: evita materializar cientos de IDs de pedidos en Python
        # y elimina el filtro WHERE pedido_id IN (...)
        canal_stats_map = {
            row['canal_id']: row
            for row in base_for_canal_badges.values('canal_id')
            .annotate(c=Count('id'), s=Coalesce(Sum('monto_total'), Decimal('0'), output_field=DFDecimalField()))
        }
        por_canal = list(CanalVenta.objects.all())
        for c in por_canal:
            info = canal_stats_map.get(c.pk, {})
            c.num_pedidos = info.get('c', 0)
            c.total_ventas = info.get('s', Decimal('0'))

        estado_stats_map = dict(
            pedidos_qs.values_list('estado_logistico_id')
            .annotate(c=Count('id'))
        )
        por_estado = list(EstadoPedido.objects.all())
        for e in por_estado:
            e.num_pedidos = estado_stats_map.get(e.pk, 0)
        procesando_count = base_for_envio_badges.filter(
            (
                Q(estado_envio__in=procesando_states)
                | Q(estado_logistico__nombre__in=['En Producción', 'Listo para Entregar'])
            ) & ~Q(estado_logistico__nombre__in=['Finalizado', 'Cancelado'])
        ).count()
        if not q:
            cache.set(stats_cache_key, {
                'total_pedidos': total_pedidos,
                'monto_total': monto_total,
                'por_canal': por_canal,
                'por_estado': por_estado,
                'procesando_count': procesando_count,
            }, 120)

    # Historial: filtrar por fecha, mantener como queryset (no materializar)
    fecha_hace_3_meses = timezone.now() - timedelta(days=90)
    
    if year_filter:
        pedidos_qs = pedidos_qs.filter(fecha_creacion__year=int(year_filter))
    if month_filter:
        pedidos_qs = pedidos_qs.filter(fecha_creacion__month=int(month_filter))
    
    if not year_filter and not month_filter:
        pedidos_qs = pedidos_qs.filter(fecha_creacion__gte=fecha_hace_3_meses)
    
    # Prioridad: activos (producción/envío/cambio/devolución) primero, finalizados/cancelados al final
    _priority = Case(
        When(estado_logistico__nombre__in=['Finalizado', 'Cancelado'], then=Value(2)),
        default=Value(1),
        output_field=IntegerField(),
    )
    historial_qs = pedidos_qs.select_related(
        'canal', 'estado_logistico', 'cliente', 'metodo_pago'
    ).prefetch_related(
        'items__unidad_fisica__modelo',
        'movimientos_envio__registrado_por',
        'pagos',
    ).annotate(
        _priority=_priority,
    ).order_by('_priority', '-fecha_creacion')

    # Paginar ANTES de materializar (solo trae 20 de la DB)
    paginator = Paginator(historial_qs, 20)
    page = paginator.get_page(request.GET.get('page', 1))
    page_pedidos = list(page.object_list)

    # Pre-cargar costos estandar (cacheado 10 min — rara vez cambia)
    costos_std_cache = cache.get('costos_tramo_std')
    if costos_std_cache is None:
        costos_std_cache = dict(CostoTramoEnvio.objects.values_list('tramo', 'costo_estandar'))
        cache.set('costos_tramo_std', costos_std_cache, 600)

    # Estado produccion labels para el stepper
    ESTADO_PROD_LABELS = dict(UnidadFisica.ESTADOS)
    ESTADO_PROD_ICON = {
        'PENDIENTE': ('fa-clock', 'slate'),
        'CORTE': ('fa-cut', 'yellow'),
        'CORTE_LISTO': ('fa-check', 'amber'),
        'CONFECCION': ('fa-tshirt', 'blue'),
        'STOCK': ('fa-warehouse', 'emerald'),
        'VENDIDO': ('fa-check-circle', 'green'),
        'PERSONALIZADA': ('fa-pencil-ruler', 'purple'),
    }

    resumen_procesando = {
        'fabricacion': 0,
        'arreglos': 0,
        'listos': 0,
        'en_correo': 0,
        'cambios_devoluciones': 0,
    }

    # Pre-computar transiciones SOLO para los 20 pedidos de la pagina
    for p in page_pedidos:
        p.is_procesando = (
            (p.estado_envio in procesando_states or 
             (p.estado_logistico and p.estado_logistico.nombre in ['En Producción', 'Listo para Entregar']))
            and (not p.estado_logistico or p.estado_logistico.nombre not in ['Finalizado', 'Cancelado'])
        )

        if p.is_procesando:
            if p.estado_envio in ['EN_CAMINO', 'ENVIAR']:
                resumen_procesando['en_correo'] += 1
            elif p.estado_envio in ['CAMBIO', 'DEVOLUCION', 'ENVIO_KOUX', 'RECIBIDO_KOUX', 'CAMBIO_ENVIAR', 'CAMBIO_EN_CAMINO']:
                resumen_procesando['cambios_devoluciones'] += 1
            elif p.estado_logistico and p.estado_logistico.nombre == 'Listo para Entregar':
                resumen_procesando['listos'] += 1
            else:
                has_arreglo = any(d.tipo_item == 'ARREGLO' for d in p.items.all())
                if has_arreglo:
                    resumen_procesando['arreglos'] += 1
                else:
                    resumen_procesando['fabricacion'] += 1

        p.progreso_info = compute_progreso(p)
        p.transiciones_inline = []
        p.accion_entregar = False
        p.tiene_produccion = False
        p.items_produccion_info = []
        if p.estado_envio:
            estado_logistico_nombre = p.estado_logistico.nombre if p.estado_logistico else ''
            for estado_key in TRANSICIONES_ENVIO.get(p.estado_envio, []):
                if p.estado_envio == 'RECIBIDO_KOUX' and estado_logistico_nombre == 'Devolución':
                    continue
                tramo = ''
                costo_std = Decimal('0')
                if estado_key == 'EN_CAMINO':
                    tramo = 'ENVIO_INICIAL'
                elif estado_key == 'ENVIO_KOUX':
                    tramo = 'DEVOLUCION'
                elif estado_key == 'CAMBIO_EN_CAMINO':
                    tramo = 'CAMBIO'
                if tramo:
                    costo_std = costos_std_cache.get(tramo, Decimal('0'))
                p.transiciones_inline.append({
                    'key': estado_key,
                    'label': ESTADO_ENVIO_DICT[estado_key],
                    'costo_std': costo_std,
                    'tramo': tramo,
                })
        else:
            nombre_estado = p.estado_logistico.nombre if p.estado_logistico else ''
            items_prefetch = list(p.items.all())
            if items_prefetch and nombre_estado not in ('Finalizado', 'Cancelado'):
                tiene_prod = False
                todos_listos = True
                for d in items_prefetch:
                    u = d.unidad_fisica
                    if not u:
                        continue
                    estado = u.estado_produccion
                    if estado not in ('STOCK', 'VENDIDO'):
                        todos_listos = False
                    if estado != 'VENDIDO':
                        tiene_prod = True
                    icon_data = ESTADO_PROD_ICON.get(estado, ('fa-circle', 'slate'))
                    if u.modelo:
                        desc = f"{u.modelo.nombre} · {u.modelo.color} · {u.modelo.talle}"
                    elif u.es_personalizada:
                        desc = d.descripcion or u.notas_medidas or 'Personalizada'
                    else:
                        desc = d.descripcion or f'Unidad #{u.pk}'
                    p.items_produccion_info.append({
                        'desc': desc,
                        'estado': estado,
                        'estado_label': ESTADO_PROD_LABELS.get(estado, estado),
                        'icon': icon_data[0],
                        'color': icon_data[1],
                        'unidad_pk': u.pk,
                    })
                if p.items_produccion_info:
                    p.tiene_produccion = tiene_prod or todos_listos
                if todos_listos and items_prefetch:
                    p.accion_entregar = True

    # Unidades disponibles para cambio (solo si hay alguno con esa transicion)
    tiene_cambio_enviar = any(
        any(t['key'] == 'CAMBIO_ENVIAR' for t in getattr(p, 'transiciones_inline', []))
        for p in page_pedidos
    )
    unidades_disponibles_cambio = []
    unidades_cambio_options_html = mark_safe('<option value="">— No cambiar —</option>')
    if tiene_cambio_enviar:
        unidades_con_pedido = DetallePedido.objects.filter(
            is_deleted=False
        ).values_list('unidad_fisica_id', flat=True)
        unidades_disponibles_cambio = list(UnidadFisica.objects.filter(
            estado_produccion__in=['STOCK', 'PERSONALIZADA']
        ).exclude(
            id__in=unidades_con_pedido
        ).select_related('modelo').order_by('modelo__nombre'))

        opts_parts = ['<option value="">— No cambiar —</option>']
        for u in unidades_disponibles_cambio:
            m_nom = getattr(u.modelo, 'nombre', '') or 'S/M'
            m_tal = getattr(u.modelo, 'talle', '') or ''
            m_col = getattr(u.modelo, 'color', '') or ''
            opts_parts.append(f'<option value="{u.pk}">#{u.pk} {m_nom} {m_tal} {m_col}</option>')
        unidades_cambio_options_html = mark_safe(''.join(opts_parts))
    
    # Procesando color (cached 5 min)
    procesando_color = cache.get('procesando_color')
    if procesando_color is None:
        procesando_color = SUBFASE_PROCESANDO_FALLBACK
        en_cambio = EstadoPedido.objects.filter(nombre='En Cambio').values_list('color', flat=True).first()
        if en_cambio:
            procesando_color = en_cambio
        cache.set('procesando_color', procesando_color, 300)
    
    envio_estados_con_conteo = [{
        'key': 'procesando',
        'label': 'Procesando',
        'count': procesando_count,
        'color': procesando_color
    }]
    
    total_envios = sum(item['count'] for item in envio_estados_con_conteo)

    # Comprobantes fiscales de los pedidos en la pagina actual
    from fiscal.models import ComprobanteVenta
    page_pks = [p.pk for p in page_pedidos]
    comprobantes_map = {}
    if page_pks:
        for cv in ComprobanteVenta.objects.filter(pedido_id__in=page_pks).select_related('jurisdiccion'):
            comprobantes_map[cv.pedido_id] = cv
    
    # Anos disponibles (cached 5 min)
    anos_disponibles = cache.get('ventas_anos_disponibles')
    if anos_disponibles is None:
        anos_disponibles = sorted(
            set(Pedido.objects.values_list('fecha_creacion__year', flat=True).distinct()),
            reverse=True
        )
        cache.set('ventas_anos_disponibles', anos_disponibles, 300)
    
    # Datos para modal de agregar item (para transiciones de cambio)
    # Cacheado 10 min: esta lista rara vez cambia y puede tener miles de filas.
    todos_modelos = cache.get('todos_modelos_list')
    if todos_modelos is None:
        todos_modelos = list(
            Modelo.objects.values(
                'pk', 'nombre', 'talle', 'color', 'genero', 'precio_lista'
            )
        )
        cache.set('todos_modelos_list', todos_modelos, 600)
    
    contexto = {
        'total_pedidos': total_pedidos,
        'monto_total': monto_total,
        'por_canal': por_canal,
        'por_estado': por_estado,
        'historial_ventas': page,
        'comprobantes_map': comprobantes_map,
        'paginator': paginator,
        'page_obj': page,
        'resumen_procesando': resumen_procesando,
        'envio_estados_con_conteo': envio_estados_con_conteo,
        'total_envios': total_envios,
        'estado_envio_filter': estado_envio_filter,
        'procesando_color': procesando_color,
        'procesando_states': procesando_states,
        'canal_filter': canal_filter,
        'canales_filter': [str(c) for c in canales_filter],
        'unidades_disponibles_cambio': unidades_disponibles_cambio,
        'unidades_cambio_options_html': unidades_cambio_options_html,
        'metodos_pago': _metodos_pago_cached(),
        'q': q,
        'year_filter': year_filter,
        'month_filter': month_filter,
        'anos_disponibles': anos_disponibles,
        'todos_modelos_json': json.dumps(todos_modelos, cls=DjangoJSONEncoder),
        'metodos_pago_json': json.dumps([{'pk': m.pk, 'nombre': m.nombre} for m in _metodos_pago_cached()], cls=DjangoJSONEncoder),
    }
    return render(request, 'ventas/dashboard.html', contexto)


# ─── Clientes ─────────────────────────────────────────────────
@login_required
@permiso_required('clientes.ver')
def cliente_list(request):
    clientes = Cliente.objects.annotate(num_pedidos=Count('pedido', filter=Q(pedido__is_deleted=False)))
    q = request.GET.get('q', '').strip()
    if q:
        clientes = clientes.filter(
            Q(nombre__icontains=q) | Q(telefono__icontains=q) | Q(email__icontains=q)
        )
    paginator = Paginator(clientes, 20)
    page = paginator.get_page(request.GET.get('page'))
    return render(request, 'ventas/cliente_list.html', {'clientes': page, 'q': q})


@login_required
@permiso_required('clientes.crear')
def cliente_create(request):
    form = ClienteForm(request.POST or None)
    if form.is_valid():
        cliente = form.save()
        audit_crear(request, cliente)
        messages.success(request, 'Cliente creado.')
        return redirect('ventas:cliente_list')
    return render(request, 'ventas/cliente_form.html', {'form': form, 'titulo': 'Nuevo Cliente'})


@login_required
@permiso_required('clientes.editar')
def cliente_edit(request, pk):
    cliente = get_object_or_404(Cliente, pk=pk)
    antes = snapshot(cliente)
    form = ClienteForm(request.POST or None, instance=cliente)
    if form.is_valid():
        cliente = form.save()
        audit_editar(request, cliente, antes)
        messages.success(request, 'Cliente actualizado.')
        return redirect('ventas:cliente_list')
    return render(request, 'ventas/cliente_form.html', {'form': form, 'titulo': f'Editar {cliente.nombre}'})


@login_required
@permiso_required('clientes.eliminar')
def cliente_delete(request, pk):
    cliente = get_object_or_404(Cliente.all_objects, pk=pk)
    if request.method == 'POST':
        audit_eliminar(request, cliente)
        cliente.soft_delete(user=request.user)
        return _ajax_or_redirect(request, 'Cliente eliminado.', 'ventas:cliente_list')
    return render(request, 'ventas/confirm_delete.html', {'objeto': cliente, 'tipo': 'Cliente'})


@login_required
@permiso_required('clientes.ver')
def cliente_export(request):
    clientes = Cliente.objects.annotate(num_pedidos=Count('pedido', filter=Q(pedido__is_deleted=False)))
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="clientes.csv"'
    response.write('\ufeff')
    writer = csv.writer(response, delimiter=';')
    writer.writerow(['Nombre', 'Teléfono', 'Email', 'Pedidos', 'Notas'])
    for c in clientes:
        writer.writerow([c.nombre, c.telefono, c.email, c.num_pedidos, c.notas])
    return response


# ─── Canales de Venta ────────────────────────────────────────
@login_required
@permiso_required('canales.ver')
def canal_list(request):
    """Redirige a la página unificada de canales y métodos de pago."""
    return redirect('produccion:canales_metodos')


@login_required
@permiso_required('canales.gestionar')
def canal_create(request):
    form = CanalVentaForm(request.POST or None)
    formset = EsquemaPrecioCanalFormSet(request.POST or None)
    if form.is_valid() and formset.is_valid():
        canal = form.save()
        formset.instance = canal
        formset.save()
        audit_crear(request, canal)
        cache.delete('canales_all_cache')
        cache.delete('esquemas_precios_matriz')
        messages.success(request, 'Canal de venta creado.')
        return redirect('ventas:canal_list')
    return render(request, 'ventas/canal_form.html', {
        'form': form, 'formset': formset, 'titulo': 'Nuevo Canal',
        'metodos_pago': _metodos_pago_cached(),
    })


@login_required
@permiso_required('canales.gestionar')
def canal_edit(request, pk):
    canal = get_object_or_404(CanalVenta, pk=pk)
    antes = snapshot(canal)
    form = CanalVentaForm(request.POST or None, instance=canal)
    formset = EsquemaPrecioCanalFormSet(request.POST or None, instance=canal)
    if form.is_valid() and formset.is_valid():
        canal = form.save()
        formset.save()
        audit_editar(request, canal, antes)
        cache.delete('canales_all_cache')
        cache.delete('esquemas_precios_matriz')
        messages.success(request, 'Canal actualizado.')
        return redirect('ventas:canal_list')
    return render(request, 'ventas/canal_form.html', {
        'form': form, 'formset': formset, 'titulo': f'Editar {canal.nombre}',
        'metodos_pago': _metodos_pago_cached(),
    })


@login_required
@permiso_required('canales.gestionar')
def canal_delete(request, pk):
    canal = get_object_or_404(CanalVenta.all_objects, pk=pk)
    if request.method == 'POST':
        audit_eliminar(request, canal)
        canal.soft_delete(user=request.user)
        cache.delete('canales_all_cache')
        cache.delete('esquemas_precios_matriz')
        return _ajax_or_redirect(request, 'Canal eliminado.', 'ventas:canal_list')
    return render(request, 'ventas/confirm_delete.html', {'objeto': canal, 'tipo': 'Canal de Venta'})


# ─── Métodos de Pago ─────────────────────────────────────────
@login_required
@permiso_required('canales.ver')
def metodo_pago_list(request):
    """Redirige a la página unificada de canales y métodos de pago."""
    return redirect('produccion:canales_metodos')


@login_required
@permiso_required('canales.gestionar')
def metodo_pago_create(request):
    form = MetodoPagoForm(request.POST or None)
    if form.is_valid():
        metodo = form.save()
        audit_crear(request, metodo)
        messages.success(request, 'Método de pago creado.')
        return redirect('ventas:metodo_pago_list')
    return render(request, 'ventas/metodo_pago_form.html', {'form': form, 'titulo': 'Nuevo Método de Pago'})


@login_required
@permiso_required('canales.gestionar')
def metodo_pago_edit(request, pk):
    metodo = get_object_or_404(MetodoPago, pk=pk)
    antes = snapshot(metodo)
    form = MetodoPagoForm(request.POST or None, instance=metodo)
    if form.is_valid():
        metodo = form.save()
        audit_editar(request, metodo, antes)
        messages.success(request, 'Método de pago actualizado.')
        return redirect('ventas:metodo_pago_list')
    return render(request, 'ventas/metodo_pago_form.html', {'form': form, 'titulo': f'Editar {metodo.nombre}'})


@login_required
@permiso_required('canales.gestionar')
def metodo_pago_delete(request, pk):
    metodo = get_object_or_404(MetodoPago, pk=pk)
    if request.method == 'POST':
        audit_eliminar(request, metodo)
        metodo.delete()
        return _ajax_or_redirect(request, 'Método de pago eliminado.', 'ventas:metodo_pago_list')
    return render(request, 'ventas/confirm_delete.html', {'objeto': metodo, 'tipo': 'Método de Pago'})


# ─── Estados de Pedido ────────────────────────────────────────
@login_required
@permiso_required('estados.gestionar')
def estado_list(request):
    estados = EstadoPedido.objects.annotate(num_pedidos=Count('pedido', filter=Q(pedido__is_deleted=False)))
    return render(request, 'ventas/estado_list.html', {'estados': estados})


ICON_CHOICES = [
    ('fa-tag', 'Etiqueta'),
    ('fa-check-circle', 'Entregado'),
    ('fa-truck', 'Envío'),
    ('fa-exchange-alt', 'Cambio'),
    ('fa-undo', 'Devolución'),
    ('fa-store', 'Local'),
    ('fa-box-archive', 'Archivado'),
    ('fa-box-open', 'Preparar'),
    ('fa-shipping-fast', 'Express'),
    ('fa-ban', 'Cancelado'),
    ('fa-flag-checkered', 'Finalizado'),
    ('fa-clock', 'Pendiente'),
    ('fa-star', 'Destacado'),
    ('fa-check-double', 'Doble check'),
    ('fa-barcode', 'Código'),
]


@login_required
@permiso_required('estados.gestionar')
def estado_create(request):
    form = EstadoPedidoForm(request.POST or None)
    if form.is_valid():
        estado = form.save()
        audit_crear(request, estado)
        cache.delete('estados_all_cache')
        messages.success(request, 'Estado creado.')
        return redirect('ventas:estado_list')
    return render(request, 'ventas/estado_form.html', {'form': form, 'titulo': 'Nuevo Estado', 'icon_choices': ICON_CHOICES})


@login_required
@permiso_required('estados.gestionar')
def estado_edit(request, pk):
    estado = get_object_or_404(EstadoPedido, pk=pk)
    antes = snapshot(estado)
    form = EstadoPedidoForm(request.POST or None, instance=estado)
    if form.is_valid():
        estado = form.save()
        audit_editar(request, estado, antes)
        cache.delete('estados_all_cache')
        messages.success(request, 'Estado actualizado.')
        return redirect('ventas:estado_list')
    return render(request, 'ventas/estado_form.html', {'form': form, 'titulo': f'Editar {estado.nombre}', 'icon_choices': ICON_CHOICES})


@login_required
@permiso_required('estados.gestionar')
def estado_delete(request, pk):
    estado = get_object_or_404(EstadoPedido.all_objects, pk=pk)
    messages.error(request, 'Los estados de pedido no pueden eliminarse porque son gestionados por el sistema.')
    return redirect('ventas:estado_list')


# ─── Helper: Compute unified "Progreso" column data ───────────
PROGRESO_FASES = FASE_DEFAULTS

PROD_LABELS_CORTOS = {
    'PENDIENTE': 'Corte pendiente a asignar',
    'CORTE': 'en corte',
    'CORTE_LISTO': 'corte listo',
    'CONFECCION': 'en confección',
    'STOCK': 'listo',
    'VENDIDO': 'listo',
    'PERSONALIZADA': 'Corte pendiente a asignar',
}

def _compute_produccion_detalle(pedido):
    """Calcula el resumen de producción para un pedido en fase PRODUCCIÓN.
    Ej: '2 listos · 1 en corte · 1 Corte pendiente a asignar'"""
    items = list(pedido.items.all())
    if not items:
        return "Sin ítems"
    conteo = {}
    sin_unidad = 0
    for item in items:
        u = item.unidad_fisica
        if not u:
            sin_unidad += 1
            continue
        label = PROD_LABELS_CORTOS.get(u.estado_produccion, u.estado_produccion.lower())
        conteo[label] = conteo.get(label, 0) + 1
    partes = []
    for label in ['listo', 'en confección', 'corte listo', 'en corte', 'Corte pendiente a asignar']:
        if conteo.get(label, 0) > 0:
            partes.append(f"{conteo[label]} {label}")
    if sin_unidad > 0:
        partes.append(f"{sin_unidad} sin asignar")
    return " · ".join(partes) if partes else "Sin ítems asignados"


def compute_progreso(pedido):
    """Retorna dict con fase + detalle para la columna Progreso unificada.
    
    Returns:
        dict con keys: fase, fase_label, fase_color, fase_icono, detalle, tracking
    """
    envio = pedido.estado_envio or ''
    log_nombre = pedido.estado_logistico.nombre if pedido.estado_logistico else ''
    
    # Tracking del último movimiento de envío
    tracking = None
    if hasattr(pedido, 'movimientos_envio'):
        movs = list(pedido.movimientos_envio.all())
        if movs:
            ultimo = movs[-1]
            if ultimo.numero_seguimiento:
                tracking = ultimo.numero_seguimiento

    # Por defecto: PRODUCCIÓN
    fase = 'PRODUCCION'
    detalle = 'Pendiente de inicio'
    
    # 1 — Cancelado
    if log_nombre == 'Cancelado':
        fase = 'CANCELADO'
        detalle = 'Pedido cancelado'
    
    # 2 — Finalizado (pero no desde cancelado)
    elif log_nombre == 'Finalizado':
        fase = 'FINALIZADO'
        if pedido.requiere_envio:
            detalle = 'Pedido completado'
        else:
            detalle = 'Entrega en local'
    
    # 3 — Cambio
    elif envio in ('CAMBIO', 'CAMBIO_ENVIAR', 'CAMBIO_EN_CAMINO', 'CAMBIO_ENTREGADO') or log_nombre == 'Cambio':
        fase = 'CAMBIO'
        if envio == 'CAMBIO' or (not envio and log_nombre == 'Cambio'):
            detalle = 'Cambio solicitado'
        elif envio == 'CAMBIO_ENVIAR':
            detalle = 'Preparando envío de cambio'
        elif envio == 'CAMBIO_EN_CAMINO':
            detalle = 'Cambio en camino'
        elif envio == 'CAMBIO_ENTREGADO':
            detalle = 'Cambio entregado'
    
    # 4 — Devolución
    elif envio in ('DEVOLUCION', 'ENVIO_KOUX', 'RECIBIDO_KOUX') or log_nombre == 'Devolución':
        fase = 'DEVOLUCION'
        if envio == 'DEVOLUCION' or (not envio and log_nombre == 'Devolución'):
            detalle = 'Devolución solicitada'
        elif envio == 'ENVIO_KOUX':
            detalle = 'En camino a Koux'
        elif envio == 'RECIBIDO_KOUX':
            detalle = 'Recibido en Koux'
    
    # 5 — Envío
    elif envio in ('ENVIAR', 'EN_CAMINO', 'ENTREGADO') or log_nombre in ('Proceso de Envío', 'Enviado', 'Entregado'):
        fase = 'ENVIO'
        if envio == 'ENVIAR' or log_nombre == 'Proceso de Envío':
            detalle = 'Empaquetar'
        elif envio == 'EN_CAMINO' or log_nombre == 'Enviado':
            detalle = 'En camino'
        elif envio == 'ENTREGADO' or log_nombre == 'Entregado':
            detalle = 'Entregado'
    
    # 6 — Producción
    elif log_nombre in ('En Producción', 'Listo para Entregar', 'Pendiente de Pago', 'Listo para Enviar'):
        fase = 'PRODUCCION'
        if log_nombre == 'Pendiente de Pago':
            detalle = 'Esperando confirmación de pago'
        elif log_nombre == 'En Producción':
            detalle = _compute_produccion_detalle(pedido)
        elif log_nombre == 'Listo para Entregar':
            detalle = 'Todos los ítems listos'
        elif log_nombre == 'Listo para Enviar':
            detalle = 'Listo para despachar'
    
    f = PROGRESO_FASES[fase]
    fase_color = f['color']
    fase_label = f['label']
    fase_icono = f['icono']
    
    if fase == 'PRODUCCION':
        items = list(pedido.items.all())
        estados_activos = [
            item.unidad_fisica.estado_produccion 
            for item in items 
            if item.unidad_fisica
        ]
        if estados_activos:
            all_corte = all(est in ('CORTE', 'CORTE_LISTO') for est in estados_activos)
            all_confeccion = all(est == 'CONFECCION' for est in estados_activos)
            if all_corte:
                fase_icono = 'fa-scissors'
                fase_color = SUBFASE_CORTE_COLOR
                fase_label = 'Corte'
            elif all_confeccion:
                fase_icono = 'fa-tshirt'
                fase_color = SUBFASE_CONFECCION_COLOR
                fase_label = 'Confección'

    if log_nombre == 'Listo para Entregar':
        fase_color = SUBFASE_LISTO_COLOR
        fase_label = 'Listo para Entregar'
    return {
        'fase': fase,
        'fase_label': fase_label,
        'fase_color': fase_color,
        'fase_icono': fase_icono,
        'detalle': detalle,
        'tracking': tracking,
    }


# ─── Pedidos ──────────────────────────────────────────────────
@login_required
@permiso_required('ventas.ver')
def pedido_list(request):
    pedidos = Pedido.objects.select_related('canal', 'estado_logistico', 'cliente').prefetch_related(
        'items__unidad_fisica__modelo', 'movimientos_envio__registrado_por', 'pagos',
    ).annotate(
        num_items=Count('items')
    )
    canal = request.GET.get('canal')
    if canal:
        pedidos = pedidos.filter(canal_id=canal)
    fase = request.GET.get('fase') or request.GET.get('estado')
    
    # Build Q filters for each fase
    fase_qs = {
        'produccion': Q(estado_logistico__nombre__in=['En Producción', 'Listo para Entregar', 'Pendiente de Pago', 'Listo para Enviar']),
        'envio': Q(estado_envio__in=['ENVIAR', 'EN_CAMINO', 'ENTREGADO']) | Q(estado_logistico__nombre__in=['Proceso de Envío', 'Enviado', 'Entregado']),
        'cambio': Q(estado_envio__in=['CAMBIO', 'CAMBIO_ENVIAR', 'CAMBIO_EN_CAMINO', 'CAMBIO_ENTREGADO']) | Q(estado_logistico__nombre='Cambio'),
        'devolucion': Q(estado_envio__in=['DEVOLUCION', 'ENVIO_KOUX', 'RECIBIDO_KOUX']) | Q(estado_logistico__nombre='Devolución'),
        'finalizados': Q(estado_logistico__nombre='Finalizado'),
        'cancelados': Q(estado_logistico__nombre='Cancelado'),
    }
    
    if fase in fase_qs:
        pedidos = pedidos.filter(fase_qs[fase])
    elif fase:
        # Backward compat: si es un número (ID de EstadoPedido), filtrar por ese estado
        pedidos = pedidos.filter(estado_logistico_id=fase)

    # Date range filter
    fecha_desde = request.GET.get('fecha_desde')
    fecha_hasta = request.GET.get('fecha_hasta')
    if fecha_desde:
        pedidos = pedidos.filter(fecha_creacion__date__gte=fecha_desde)
    if fecha_hasta:
        pedidos = pedidos.filter(fecha_creacion__date__lte=fecha_hasta)

    q = request.GET.get('q', '').strip()
    if q:
        pedidos = pedidos.filter(
            Q(notas__icontains=q) | Q(cliente__nombre__icontains=q) | Q(pk__icontains=q)
        )

    # Ordenar por fecha descendente (más reciente primero)
    pedidos = pedidos.order_by('-fecha_creacion')
    
    # Calcular conteos por fase (cached 60s)
    fase_counts = cache.get('pedido_fase_counts')
    if fase_counts is None:
        base = Pedido.objects.exclude(cliente__es_mayorista=True)
        fase_counts = {}
        for fk, fq in fase_qs.items():
            fase_counts[fk] = base.filter(fq).count()
        cache.set('pedido_fase_counts', fase_counts, 60)

    # Conteos de canal (cached 60s)
    canal_counts = cache.get('pedido_canal_counts')
    if canal_counts is None:
        canal_counts = dict(
            Pedido.objects.values_list('canal_id').annotate(c=Count('id')).values_list('canal_id', 'c')
        )
        cache.set('pedido_canal_counts', canal_counts, 60)

    paginator = Paginator(pedidos, 20)
    page = paginator.get_page(request.GET.get('page'))
    
    # Pre-computar progreso para cada pedido en la página
    for p in page.object_list:
        p.progreso_info = compute_progreso(p)

    # Pre-cargar canales (cache 5 min)
    canales_all = cache.get('canales_all_cache')
    if canales_all is None:
        canales_all = list(CanalVenta.objects.all())
        cache.set('canales_all_cache', canales_all, 300)

    # Comprobantes fiscales de los pedidos en la página actual
    from fiscal.models import ComprobanteVenta
    page_pks = [p.pk for p in page.object_list]
    comprobantes_map = {}
    if page_pks:
        for cv in ComprobanteVenta.objects.filter(pedido_id__in=page_pks).select_related('jurisdiccion'):
            comprobantes_map[cv.pedido_id] = cv

    from produccion.models import TipoCambio
    tipo_cambio = float(TipoCambio.dolar_actual())

    return render(request, 'ventas/pedido_list.html', {
        'pedidos': page,
        'comprobantes_map': comprobantes_map,
        'canales': canales_all,
        'canal_actual': canal,
        'fase_actual': fase,
        'fase_counts': fase_counts,
        'canal_counts': canal_counts,
        'fecha_desde': fecha_desde or '',
        'fecha_hasta': fecha_hasta or '',
        'q': q,
        'PROGRESO_FASES': PROGRESO_FASES,
        'tipo_cambio': tipo_cambio,
    })


@login_required
@permiso_required('ventas.crear')
def pedido_create(request):
    form = PedidoForm(request.POST or None)
    if form.is_valid():
        pedido = form.save(commit=False)
        if not pedido.estado_logistico_id:
            estado_ini, _ = EstadoPedido.objects.get_or_create(
                nombre='Finalizado',
                defaults=ESTADO_DEFAULTS['Finalizado'],
            )
            pedido.estado_logistico = estado_ini
        pedido.save()
        audit_crear(request, pedido)
        messages.success(request, f'Pedido #{pedido.pk} creado. Ahora agregá los detalles.')
        return redirect('ventas:pedido_detail', pk=pedido.pk)
    return render(request, 'ventas/pedido_form.html', {'form': form, 'titulo': 'Nuevo Pedido'})


@login_required
@permiso_required('ventas.editar')
def pedido_edit(request, pk):
    """Redirect to detail page which now handles editing inline."""
    return redirect('ventas:pedido_detail', pk=pk)


def _obtener_historiales_produccion(unidades_ids):
    if not unidades_ids:
        return {}
    from produccion.models import UnidadFisica
    Hist = UnidadFisica.history.model
    records = list(
        Hist.objects.filter(id__in=unidades_ids)
        .select_related('history_user', 'taller_confeccion', 'taller_corte')
        .order_by('id', 'history_date')
    )
    estados_dict = dict(UnidadFisica.ESTADOS)
    resultado = {}
    
    for r in records:
        uid = r.id
        if uid not in resultado:
            resultado[uid] = []
            
        taller = r.taller_confeccion.nombre if r.taller_confeccion else (r.taller_corte.nombre if r.taller_corte else None)
        user_name = (r.history_user.get_full_name() or r.history_user.username) if r.history_user else 'Sistema'
        estado_lbl = estados_dict.get(r.estado_produccion, r.estado_produccion)
        
        item = {
            'date': r.history_date,
            'estado_code': r.estado_produccion,
            'estado_label': estado_lbl,
            'taller': taller,
            'user': user_name,
            'history_type': r.history_type,
        }
        
        prev_list = resultado[uid]
        if prev_list:
            last = prev_list[-1]
            if last['estado_code'] == item['estado_code'] and last['taller'] == item['taller']:
                continue
                
        resultado[uid].append(item)
        
    return resultado


def _format_money(val):
    if val is None or val == '':
        return '—'
    try:
        d = Decimal(str(val))
        if d == d.to_integral():
            s = f"{int(d):,}".replace(',', '.')
        else:
            s = f"{d:,.2f}".replace(',', 'X').replace('.', ',').replace('X', '.')
        return f"${s}"
    except Exception:
        return str(val)


def _compilar_historial_unificado_pedido(pedido):
    """Compila un historial cronológico unificado con:
    1. Modificaciones de cabecera del pedido (Pedido.history)
    2. Modificaciones de ítems (DetallePedido.history: agregados, editados, eliminados, restaurados)
    3. Pagos del pedido (PagoPedido.history + fallback a RegistroAuditoria)
    4. Movimientos de envío (MovimientoEnvio)
    """
    events = []

    PEDIDO_FIELD_LABELS = {
        'canal': 'Canal',
        'canal_id': 'Canal',
        'estado_logistico': 'Estado',
        'estado_logistico_id': 'Estado',
        'cliente': 'Mayorista',
        'cliente_id': 'Mayorista',
        'nombre_comprador': 'Cliente / Minorista',
        'dni_cuit_cuil': 'DNI / CUIT / CUIL',
        'metodo_pago': 'Método de pago',
        'metodo_pago_id': 'Método de pago',
        'moneda_pago': 'Moneda',
        'monto_sena': 'Seña',
        'moneda_sena': 'Moneda de seña',
        'monto_total': 'Monto total',
        'telefono_envio': 'Teléfono',
        'email_envio': 'Email',
        'direccion_envio': 'Dirección',
        'localidad_envio': 'Localidad',
        'requiere_envio': 'Requiere envío',
        'notas': 'Notas',
        'estado_envio': 'Estado de envío',
    }
    _canal_qs = getattr(CanalVenta, 'all_objects', CanalVenta.objects).all()
    _cliente_qs = getattr(Cliente, 'all_objects', Cliente.objects).all()
    _mp_qs = getattr(MetodoPago, 'all_objects', MetodoPago.objects).all()
    _est_qs = getattr(EstadoPedido, 'all_objects', EstadoPedido.objects).all()
    _FK_LOOKUPS = {
        'canal': {c.pk: str(c) for c in _canal_qs},
        'canal_id': {c.pk: str(c) for c in _canal_qs},
        'cliente': {c.pk: str(c) for c in _cliente_qs},
        'cliente_id': {c.pk: str(c) for c in _cliente_qs},
        'metodo_pago': {m.pk: str(m) for m in _mp_qs},
        'metodo_pago_id': {m.pk: str(m) for m in _mp_qs},
        'estado_logistico': {e.pk: str(e) for e in _est_qs},
        'estado_logistico_id': {e.pk: str(e) for e in _est_qs},
    }

    def _humanize_value(field, value):
        if value is None or value == '':
            return '—'
        if field in _FK_LOOKUPS:
            return _FK_LOOKUPS[field].get(value, f'#{value}')
        if field in {'monto_total', 'monto_sena'}:
            return _format_money(value)
        if field == 'estado_envio':
            return ESTADO_ENVIO_DICT.get(value, str(value))
        if isinstance(value, bool):
            return 'Sí' if value else 'No'
        return str(value)

    # 1. Historial de datos de cabecera de Pedido
    try:
        pedido_records = list(pedido.history.all().order_by('history_date')[:100])
        for i, record in enumerate(pedido_records):
            prev = pedido_records[i - 1] if i > 0 else None
            if record.history_type == '+':
                events.append({
                    'history_date': record.history_date,
                    'history_user': record.history_user,
                    'badge': 'Creado',
                    'badge_class': BADGE_CREATED,
                    'icon': 'fa-plus',
                    'description': f'Pedido #{pedido.pk} creado.',
                    'changes': [],
                })
            elif record.history_type == '~' and prev is not None:
                changes = []
                try:
                    delta = record.diff_against(prev)
                    for ch in delta.changes:
                        fld = ch.field
                        if fld in {'fecha_creacion', 'last_modified', 'is_deleted', 'deleted_at', 'deleted_by'}:
                            continue
                        changes.append({
                            'field': fld,
                            'label': PEDIDO_FIELD_LABELS.get(fld, fld.replace('_id', '').replace('_', ' ').capitalize()),
                            'old_display': _humanize_value(fld, ch.old),
                            'new_display': _humanize_value(fld, ch.new),
                        })
                except Exception:
                    changes = []
                if changes:
                    events.append({
                        'history_date': record.history_date,
                        'history_user': record.history_user,
                        'badge': 'Editado',
                        'badge_class': BADGE_EDITED,
                        'icon': 'fa-pen',
                        'description': '',
                        'changes': changes,
                    })
            elif record.history_type == '-':
                events.append({
                    'history_date': record.history_date,
                    'history_user': record.history_user,
                    'badge': 'Eliminado',
                    'badge_class': BADGE_DELETED,
                    'icon': 'fa-trash',
                    'description': f'Pedido #{pedido.pk} eliminado.',
                    'changes': [],
                })
    except Exception:
        pass

    # 2. Historial de ítems (DetallePedido)
    try:
        det_recs = list(DetallePedido.history.filter(pedido_id=pedido.pk).order_by('history_date')[:150])
        u_ids = [d.unidad_fisica_id for d in det_recs if d.unidad_fisica_id]
        from produccion.models import UnidadFisica
        unidades = {u.pk: u for u in UnidadFisica.objects.filter(pk__in=u_ids).select_related('modelo')}
        metodos = {m.pk: m.nombre for m in _mp_qs}

        def _get_item_desc(rec):
            if rec.unidad_fisica_id and rec.unidad_fisica_id in unidades:
                u = unidades[rec.unidad_fisica_id]
                if u.modelo:
                    m = u.modelo
                    return f"#{u.pk} {m.nombre} ({m.talle} · {m.color})"
                return f"#{u.pk} {rec.descripcion or 'Personalizada'}"
            return rec.descripcion or f"Ítem #{rec.id}"

        for i, rec in enumerate(det_recs):
            prev = None
            for j in range(i - 1, -1, -1):
                if det_recs[j].id == rec.id:
                    prev = det_recs[j]
                    break
            item_desc = _get_item_desc(rec)
            price_str = _format_money(rec.precio_final_cobrado)
            mp_name = metodos.get(rec.metodo_pago_id, '') or 'Sin método'
            mon_name = rec.moneda_pago or 'ARS'

            if rec.history_type == '+':
                events.append({
                    'history_date': rec.history_date,
                    'history_user': rec.history_user,
                    'badge': 'Ítem agregado',
                    'badge_class': BADGE_ITEM_ADDED,
                    'icon': 'fa-box',
                    'description': f"Agregado: {item_desc} — {price_str} ({mp_name} · {mon_name})",
                    'changes': [],
                })
            elif rec.history_type == '~' and prev is not None:
                try:
                    delta = rec.diff_against(prev)
                    diffs = {c.field: (c.old, c.new) for c in delta.changes}
                except Exception:
                    diffs = {}
                if 'is_deleted' in diffs and diffs['is_deleted'][1] is True:
                    events.append({
                        'history_date': rec.history_date,
                        'history_user': rec.history_user or getattr(rec, 'deleted_by', None),
                        'badge': 'Ítem eliminado',
                        'badge_class': BADGE_ITEM_DELETED,
                        'icon': 'fa-trash',
                        'description': f"Eliminado: {item_desc} — {price_str}",
                        'changes': [],
                    })
                elif 'is_deleted' in diffs and diffs['is_deleted'][0] is True and diffs['is_deleted'][1] is False:
                    events.append({
                        'history_date': rec.history_date,
                        'history_user': rec.history_user,
                        'badge': 'Ítem restaurado',
                        'badge_class': BADGE_ITEM_RESTORED,
                        'icon': 'fa-undo',
                        'description': f"Restaurado: {item_desc} — {price_str}",
                        'changes': [],
                    })
                else:
                    item_changes = []
                    for fld, (o, n) in diffs.items():
                        if fld in {'deleted_at', 'deleted_by', 'is_deleted'}:
                            continue
                        if fld == 'precio_final_cobrado':
                            item_changes.append({
                                'field': fld,
                                'label': 'Precio cobrado',
                                'old_display': _format_money(o),
                                'new_display': _format_money(n),
                            })
                        elif fld in {'metodo_pago_id', 'metodo_pago'}:
                            item_changes.append({
                                'field': fld,
                                'label': 'Método de pago',
                                'old_display': metodos.get(o, '—'),
                                'new_display': metodos.get(n, '—'),
                            })
                        elif fld == 'moneda_pago':
                            item_changes.append({
                                'field': fld,
                                'label': 'Moneda',
                                'old_display': str(o or '—'),
                                'new_display': str(n or '—'),
                            })
                        elif fld in {'costo_insumos_manual', 'costo_corte_manual', 'costo_confeccion_manual'}:
                            lbl = fld.replace('_manual', '').replace('_', ' ').capitalize()
                            item_changes.append({
                                'field': fld,
                                'label': lbl,
                                'old_display': _format_money(o),
                                'new_display': _format_money(n),
                            })
                        elif fld == 'unidad_fisica_id':
                            item_changes.append({
                                'field': fld,
                                'label': 'Unidad física',
                                'old_display': f'#{o}' if o else '—',
                                'new_display': f'#{n}' if n else '—',
                            })
                    if item_changes:
                        events.append({
                            'history_date': rec.history_date,
                            'history_user': rec.history_user,
                            'badge': 'Ítem modificado',
                            'badge_class': BADGE_ITEM_MODIFIED,
                            'icon': 'fa-pen',
                            'description': f"Modificado: {item_desc}",
                            'changes': item_changes,
                        })
            elif rec.history_type == '-':
                events.append({
                    'history_date': rec.history_date,
                    'history_user': rec.history_user,
                    'badge': 'Ítem eliminado',
                    'badge_class': BADGE_ITEM_DELETED,
                    'icon': 'fa-trash',
                    'description': f"Eliminado: {item_desc} — {price_str}",
                    'changes': [],
                })
    except Exception:
        pass

    # 3. Pagos (PagoPedido.history + fallback a RegistroAuditoria)
    recorded_pago_timestamps = set()
    try:
        metodos = {m.pk: m.nombre for m in _mp_qs}
        for p_hist in PagoPedido.history.filter(pedido_id=pedido.pk).order_by('history_date')[:60]:
            p_monto = _format_money(p_hist.monto)
            p_mon = p_hist.moneda or 'ARS'
            p_met = metodos.get(p_hist.metodo_pago_id, '') or 'Sin método'
            recorded_pago_timestamps.add(p_hist.history_date.strftime('%Y%m%d%H%M%S'))
            if p_hist.history_type == '+':
                events.append({
                    'history_date': p_hist.history_date,
                    'history_user': p_hist.history_user,
                    'badge': 'Pago registrado',
                    'badge_class': BADGE_PAYMENT,
                    'icon': 'fa-money-bill-wave',
                    'description': f"{p_monto} ({p_mon}) — {p_met}{f' · {p_hist.notas}' if p_hist.notas else ''}",
                    'changes': [],
                })
            elif p_hist.history_type == '-':
                events.append({
                    'history_date': p_hist.history_date,
                    'history_user': p_hist.history_user,
                    'badge': 'Pago eliminado',
                    'badge_class': BADGE_PAYMENT_DELETED,
                    'icon': 'fa-times-circle',
                    'description': f"{p_monto} ({p_mon}) — {p_met}",
                    'changes': [],
                })
    except Exception:
        pass

    # Fallback de pagos históricos registrados antes de la migración
    try:
        from auditoria.models import RegistroAuditoria
        pagos_audit = RegistroAuditoria.objects.filter(modelo__iexact='pago de pedido').order_by('fecha')
        for r in pagos_audit:
            pid = r.cambios.get('pedido', {}).get('new') or r.cambios.get('pedido', {}).get('old')
            if pid == pedido.pk or (r.objeto_repr and f"Pedido #{pedido.pk}" in r.objeto_repr):
                ts_key = r.fecha.strftime('%Y%m%d%H%M%S')
                if ts_key not in recorded_pago_timestamps:
                    monto_val = r.cambios.get('monto', {}).get('new') or r.cambios.get('monto', {}).get('old')
                    moneda_val = r.cambios.get('moneda', {}).get('new') or r.cambios.get('moneda', {}).get('old') or 'ARS'
                    is_del = r.accion == 'ELIMINAR'
                    events.append({
                        'history_date': r.fecha,
                        'history_user': r.usuario,
                        'badge': 'Pago eliminado' if is_del else 'Pago registrado',
                        'badge_class': BADGE_PAYMENT_DELETED if is_del else BADGE_PAYMENT,
                        'icon': 'fa-times-circle' if is_del else 'fa-money-bill-wave',
                        'description': f"{_format_money(monto_val)} ({moneda_val}) — {r.objeto_repr.split('—')[0].strip()}",
                        'changes': [],
                    })
    except Exception:
        pass

    # 4. Movimientos de envío
    try:
        for mov in pedido.movimientos_envio.all().order_by('fecha')[:40]:
            info_extra = []
            if mov.tramo:
                info_extra.append(f"Tramo: {mov.tramo}")
            if mov.numero_seguimiento:
                info_extra.append(f"Guía: {mov.numero_seguimiento}")
            if mov.notas:
                info_extra.append(f"Notas: {mov.notas}")
            extra_str = f" ({' · '.join(info_extra)})" if info_extra else ""
            est_ant = ESTADO_ENVIO_DICT.get(mov.estado_anterior, mov.estado_anterior or 'Inicio')
            est_nue = ESTADO_ENVIO_DICT.get(mov.estado_nuevo, mov.estado_nuevo)
            events.append({
                'history_date': mov.fecha,
                'history_user': mov.usuario,
                'badge': 'Envío',
                'badge_class': BADGE_SHIPPING,
                'icon': 'fa-truck',
                'description': f"Estado de envío: {est_ant} → {est_nue}{extra_str}",
                'changes': [],
            })
    except Exception:
        pass

    # Ordenar por fecha descendente (más recientes primero)
    events.sort(key=lambda x: x['history_date'], reverse=True)
    return events[:120]


@login_required
@permiso_required('ventas.ver')
def pedido_detail(request, pk):
    from produccion.models import Taller
    pedido = get_object_or_404(Pedido.objects.select_related('canal', 'estado_logistico', 'cliente').prefetch_related('pagos', 'items'), pk=pk)
    detalles = pedido.items.select_related('unidad_fisica__modelo', 'metodo_pago')

    # Auto-corregir: si todos los items están en STOCK/VENDIDO y el estado es "En Producción"
    nombre_estado = pedido.estado_logistico.nombre if pedido.estado_logistico else ''
    if nombre_estado == 'En Producción' and detalles.exists():
        total = detalles.count()
        listos = detalles.filter(
            unidad_fisica__estado_produccion__in=['STOCK', 'VENDIDO']
        ).count()
        if total == listos:
            estado_listo, _ = EstadoPedido.objects.get_or_create(
                nombre='Listo para Entregar',
                defaults=ESTADO_DEFAULTS['Listo para Entregar'],
            )
            pedido.estado_logistico = estado_listo
            pedido.save(update_fields=['estado_logistico'])

    # Form de edición inline del pedido
    show_edit_panel = False
    edit_form = PedidoForm(instance=pedido)
    if request.method == 'POST' and 'edit_pedido' in request.POST:
        if not tiene_permiso(request.user, 'ventas.editar'):
            messages.error(request, 'No tenés permisos para editar pedidos.')
            return redirect('ventas:pedido_detail', pk=pk)
        antes = snapshot(pedido)
        # ── Capturar estado previo de detalles para deshacer ──
        detalles_antes = {}
        for d in pedido.items.filter(is_deleted=False):
            detalles_antes[str(d.pk)] = {
                'precio_final_cobrado': str(d.precio_final_cobrado),
                'metodo_pago_id': d.metodo_pago_id,
                'moneda_pago': d.moneda_pago or 'ARS',
                'costo_insumos_manual': str(d.costo_insumos_manual or '0'),
                'costo_corte_manual': str(d.costo_corte_manual or '0'),
                'costo_confeccion_manual': str(d.costo_confeccion_manual or '0'),
            }
        pedido_antes = {
            'canal_id': pedido.canal_id,
            'cliente_id': pedido.cliente_id,
            'nombre_comprador': pedido.nombre_comprador or '',
            'monto_sena': str(pedido.monto_sena),
            'moneda_sena': pedido.moneda_sena or 'ARS',
            'telefono_envio': pedido.telefono_envio or '',
            'email_envio': pedido.email_envio or '',
            'direccion_envio': pedido.direccion_envio or '',
            'localidad_envio': pedido.localidad_envio or '',
            'requiere_envio': pedido.requiere_envio,
            'notas': pedido.notas or '',
        }
        request.session[f'pedido_undo_{pk}'] = {
            'pedido': pedido_antes,
            'detalles': detalles_antes,
        }
        # ──────────────────────────────────────────────────────
        estado_previo_nombre = pedido.estado_logistico.nombre if pedido.estado_logistico else ''
        edit_form = PedidoForm(request.POST, instance=pedido)
        updates, line_errors = _prepare_pedido_detalle_updates_from_post(request, pedido)
        if edit_form.is_valid() and not line_errors:
            with transaction.atomic():
                pedido = edit_form.save(commit=False)
                pedido._history_user = request.user
                # Sin envío no debe quedar colgado el flujo fiscal de estado_envio
                if not pedido.requiere_envio:
                    pedido.estado_envio = ''
                elif pedido.estado_envio:
                    sincronizar_estado_logistico(pedido, pedido.estado_envio)
                pedido.save()
                _flush_pedido_detalle_updates(request, pedido, updates)

                # ── Parse and create new items added inline (like venta_rapida) ──
                # 1. Stock items
                items_data = []
                i = 0
                while f'items[{i}][modelo_pk]' in request.POST:
                    item_modelo_pk = request.POST.get(f'items[{i}][modelo_pk]')
                    item_precio = request.POST.get(f'items[{i}][precio]', '0')
                    item_cantidad = request.POST.get(f'items[{i}][cantidad]', '1')
                    item_metodo = request.POST.get(f'items[{i}][metodo_pago]', '')
                    item_moneda = request.POST.get(f'items[{i}][moneda]', 'ARS')
                    if item_modelo_pk and item_precio:
                        try:
                            items_data.append({
                                'modelo_pk': int(item_modelo_pk),
                                'precio': Decimal(item_precio),
                                'cantidad': int(item_cantidad),
                                'metodo_pago': item_metodo,
                                'moneda': item_moneda,
                            })
                        except (ValueError, InvalidOperation):
                            pass
                    i += 1

                for item in items_data:
                    try:
                        item_modelo = Modelo.objects.get(pk=item['modelo_pk'])
                        unidades_a_asignar = list(
                            item_modelo.unidades.filter(q_stock_disponible_local()).order_by('pk')[:item['cantidad']]
                        )
                        if len(unidades_a_asignar) < item['cantidad']:
                            messages.error(request, f'Stock insuficiente para {item_modelo}.')
                            continue
                        
                        mp_line, mon_line = _resolve_metodo_moneda_from_post(item['metodo_pago'], item['moneda'])
                        for unidad in unidades_a_asignar:
                            DetallePedido.all_objects.filter(unidad_fisica=unidad).delete()
                            detalle = DetallePedido(
                                pedido=pedido,
                                unidad_fisica=unidad,
                                precio_final_cobrado=item['precio'],
                                estado_previo=unidad.estado_produccion,
                                metodo_pago=mp_line,
                                moneda_pago=mon_line,
                            )
                            detalle._history_user = request.user
                            detalle.save()
                            if pedido.cliente and pedido.cliente.es_mayorista and pedido.cliente.deposito_id:
                                deposito_mayorista = pedido.cliente.deposito
                                if unidad.deposito_id != deposito_mayorista.pk:
                                    if unidad.deposito_id:
                                        DepositoMovimiento.objects.create(
                                            deposito=unidad.deposito,
                                            unidad_fisica=unidad,
                                            tipo_movimiento='SALIDA',
                                            usuario=request.user,
                                            notas=f'Transferido a depósito de {pedido.cliente.nombre}',
                                        )
                                    unidad.deposito = deposito_mayorista
                                    DepositoMovimiento.objects.create(
                                        deposito=deposito_mayorista,
                                        unidad_fisica=unidad,
                                        tipo_movimiento='ENTRADA',
                                        usuario=request.user,
                                        notas=f'Reservado para Pedido #{pedido.pk}',
                                    )
                                unidad.pedido = pedido
                                unidad.save()
                            else:
                                unidad.estado_produccion = 'VENDIDO'
                                unidad.pedido = pedido
                                unidad.fecha_vendido = timezone.now()
                                if unidad.deposito_id:
                                    DepositoMovimiento.objects.create(
                                        deposito=unidad.deposito,
                                        unidad_fisica=unidad,
                                        tipo_movimiento='SALIDA',
                                        usuario=request.user,
                                        notas='Venta directa desde depósito',
                                    )
                                    unidad.deposito = None
                                unidad.save()
                            audit_crear(request, detalle)
                    except Modelo.DoesNotExist:
                        pass

                # 2. Producing items
                producir_items = []
                k = 0
                while f'producir[{k}][modelo_pk]' in request.POST:
                    p_modelo_pk = request.POST.get(f'producir[{k}][modelo_pk]', '').strip()
                    p_ref_modelo_pk = request.POST.get(f'producir[{k}][ref_modelo_pk]', '').strip()
                    p_talle_override = request.POST.get(f'producir[{k}][talle_override]', '').strip()
                    p_precio = request.POST.get(f'producir[{k}][precio]', '0')
                    p_cantidad = request.POST.get(f'producir[{k}][cantidad]', '1')
                    p_notas = request.POST.get(f'producir[{k}][notas]', '').strip()
                    p_metodo = request.POST.get(f'producir[{k}][metodo_pago]', '')
                    p_moneda = request.POST.get(f'producir[{k}][moneda]', 'ARS')
                    if (p_modelo_pk or p_ref_modelo_pk) and p_precio:
                        try:
                            producir_items.append({
                                'modelo_pk': int(p_modelo_pk) if p_modelo_pk else None,
                                'ref_modelo_pk': int(p_ref_modelo_pk) if p_ref_modelo_pk else None,
                                'talle_override': p_talle_override or None,
                                'precio': Decimal(p_precio),
                                'cantidad': int(p_cantidad),
                                'notas': p_notas,
                                'metodo_pago': p_metodo,
                                'moneda': p_moneda,
                            })
                        except (ValueError, InvalidOperation):
                            pass
                    k += 1

                for pitem in producir_items:
                    modelo_final = None
                    if pitem['modelo_pk']:
                        try:
                            modelo_final = Modelo.objects.get(pk=pitem['modelo_pk'])
                        except Modelo.DoesNotExist:
                            continue
                    elif pitem['ref_modelo_pk']:
                        try:
                            ref = Modelo.objects.get(pk=pitem['ref_modelo_pk'])
                            modelo_final, _ = Modelo.objects.get_or_create(
                                nombre=ref.nombre,
                                talle=pitem['talle_override'],
                                color=ref.color,
                                defaults={
                                    'genero': ref.genero,
                                    'precio_lista': ref.precio_lista,
                                    'taller_corte': ref.taller_corte,
                                    'taller_confeccion': ref.taller_confeccion,
                                }
                            )
                        except Modelo.DoesNotExist:
                            continue
                    if modelo_final:
                        mp_line, mon_line = _resolve_metodo_moneda_from_post(pitem['metodo_pago'], pitem['moneda'])
                        for _ in range(pitem['cantidad']):
                            unidad = UnidadFisica.objects.create(
                                modelo=modelo_final,
                                estado_produccion='PENDIENTE',
                                pedido=pedido,
                                notas_produccion=pitem['notas'],
                            )
                            detalle = DetallePedido(
                                pedido=pedido,
                                unidad_fisica=unidad,
                                precio_final_cobrado=pitem['precio'],
                                estado_previo='PENDIENTE',
                                metodo_pago=mp_line,
                                moneda_pago=mon_line,
                            )
                            detalle._history_user = request.user
                            detalle.save()
                            audit_crear(request, unidad)
                            audit_crear(request, detalle)
                        estado_prod, _ = EstadoPedido.objects.get_or_create(nombre='En Producción')
                        pedido.estado_logistico = estado_prod
                        pedido.save(update_fields=['estado_logistico'])

                # 3. Custom/libre items
                custom_items = []
                j = 0
                while f'custom[{j}][descripcion]' in request.POST:
                    desc = request.POST.get(f'custom[{j}][descripcion]', '').strip()
                    c_precio = request.POST.get(f'custom[{j}][precio]', '0')
                    c_cantidad = request.POST.get(f'custom[{j}][cantidad]', '1')
                    c_metodo = request.POST.get(f'custom[{j}][metodo_pago]', '')
                    c_moneda = request.POST.get(f'custom[{j}][moneda]', 'ARS')
                    c_notas = request.POST.get(f'custom[{j}][notas]', '').strip()
                    if desc and c_precio:
                        try:
                            custom_items.append({
                                'descripcion': desc,
                                'precio': Decimal(c_precio),
                                'cantidad': int(c_cantidad),
                                'metodo_pago': c_metodo,
                                'moneda': c_moneda,
                                'notas': c_notas,
                            })
                        except (ValueError, InvalidOperation):
                            pass
                    j += 1

                for citem in custom_items:
                    mp_line, mon_line = _resolve_metodo_moneda_from_post(citem['metodo_pago'], citem['moneda'])
                    for _ in range(citem['cantidad']):
                        unidad = UnidadFisica.objects.create(
                            modelo=None,
                            es_personalizada=True,
                            notas_medidas=citem['descripcion'],
                            notas_produccion=citem['notas'],
                            estado_produccion='PENDIENTE',
                            pedido=pedido,
                        )
                        detalle = DetallePedido(
                            pedido=pedido,
                            unidad_fisica=unidad,
                            descripcion=citem['descripcion'],
                            precio_final_cobrado=citem['precio'],
                            estado_previo='PENDIENTE',
                            metodo_pago=mp_line,
                            moneda_pago=mon_line,
                        )
                        detalle._history_user = request.user
                        detalle.save()
                        audit_crear(request, unidad)
                        audit_crear(request, detalle)
                    estado_prod, _ = EstadoPedido.objects.get_or_create(nombre='En Producción')
                    pedido.estado_logistico = estado_prod
                    pedido.save(update_fields=['estado_logistico'])

                # 4. Arreglo items
                arreglo_items = []
                a = 0
                while f'arreglo[{a}][descripcion]' in request.POST:
                    a_desc = request.POST.get(f'arreglo[{a}][descripcion]', '').strip()
                    a_precio = request.POST.get(f'arreglo[{a}][precio]', '0')
                    a_cantidad = request.POST.get(f'arreglo[{a}][cantidad]', '1')
                    a_metodo = request.POST.get(f'arreglo[{a}][metodo_pago]', '')
                    a_moneda = request.POST.get(f'arreglo[{a}][moneda]', 'ARS')
                    a_taller_id = request.POST.get(f'arreglo[{a}][taller_confeccion_id]', '').strip()
                    a_notas = request.POST.get(f'arreglo[{a}][notas]', '').strip()
                    if a_desc and a_precio:
                        try:
                            arreglo_items.append({
                                'descripcion': a_desc,
                                'precio': Decimal(a_precio),
                                'cantidad': int(a_cantidad),
                                'metodo_pago': a_metodo,
                                'moneda': a_moneda,
                                'taller_confeccion_id': int(a_taller_id) if a_taller_id else None,
                                'notas': a_notas,
                            })
                        except (ValueError, InvalidOperation):
                            pass
                    a += 1

                if arreglo_items:
                    taller_ids = [item['taller_confeccion_id'] for item in arreglo_items if item['taller_confeccion_id']]
                    talleres_arreglo = Taller.objects.in_bulk(taller_ids)
                    for aitem in arreglo_items:
                        mp_a, mon_a = _resolve_metodo_moneda_from_post(aitem['metodo_pago'], aitem['moneda'])
                        taller_conf = talleres_arreglo.get(aitem['taller_confeccion_id']) if aitem['taller_confeccion_id'] else None
                        if taller_conf:
                            estado = 'CONFECCION'
                            estado_previo = 'CONFECCION'
                        else:
                            estado = 'PENDIENTE'
                            estado_previo = 'PENDIENTE'
                        for _ in range(aitem['cantidad']):
                            unidad = UnidadFisica.objects.create(
                                modelo=None,
                                es_personalizada=True,
                                es_arreglo=True,
                                notas_medidas=aitem['descripcion'],
                                notas_produccion=aitem['notas'],
                                estado_produccion=estado,
                                taller_confeccion=taller_conf,
                                fecha_confeccion=timezone.now() if taller_conf else None,
                                pedido=pedido,
                            )
                            detalle = DetallePedido(
                                pedido=pedido,
                                unidad_fisica=unidad,
                                descripcion=aitem['descripcion'],
                                precio_final_cobrado=aitem['precio'],
                                estado_previo=estado_previo,
                                tipo_item='ARREGLO',
                                metodo_pago=mp_a,
                                moneda_pago=mon_a,
                            )
                            detalle._history_user = request.user
                            detalle.save()
                            audit_crear(request, unidad)
                            audit_crear(request, detalle)
                        if taller_conf:
                            estado_prod, _ = EstadoPedido.objects.get_or_create(nombre='En Producción')
                            pedido.estado_logistico = estado_prod
                            pedido.save(update_fields=['estado_logistico'])

                pedido._history_user = request.user
                pedido.calcular_total()
            audit_editar(request, pedido, antes)
            # Si el pedido pasa a Cancelado, cancelar producción no fabricada (PENDIENTE/CORTE/PERSONALIZADA)
            estado_nuevo_nombre = pedido.estado_logistico.nombre if pedido.estado_logistico else ''
            if estado_previo_nombre != 'Cancelado' and estado_nuevo_nombre == 'Cancelado':
                u_c, d_c = cancelar_produccion_pedido(pedido, request.user)
                if u_c:
                    pedido.calcular_total()
                    messages.info(
                        request,
                        f'Cancelación: se dieron de baja {u_c} unidad(es) de producción no fabricadas (se preserva historial).',
                    )
            n_sync = sincronizar_deposito_unidades_stock_pedido(pedido, request.user)
            if n_sync:
                messages.info(
                    request,
                    f'Se alinearon {n_sync} unidad(es) en STOCK al depósito del mayorista o "Pedidos" según el pedido.',
                )
            undo_url = reverse('ventas:pedido_undo', args=[pk])
            # ── Calcular resumen de cambios ──
            cambios_lines = []
            # Pedido fields
            field_labels = {
                'canal_id': 'Canal',
                'cliente_id': 'Mayorista',
                'nombre_comprador': 'Nombre comprador',
                'monto_sena': 'Seña',
                'moneda_sena': 'Moneda seña',
                'telefono_envio': 'Teléfono (envío)',
                'email_envio': 'Email (envío)',
                'direccion_envio': 'Dirección (envío)',
                'localidad_envio': 'Localidad',
                'requiere_envio': 'Requiere envío',
                'notas': 'Notas',
            }
            for field, label in field_labels.items():
                old_val = pedido_antes.get(field)
                if field == 'canal_id':
                    new_val = pedido.canal_id
                elif field == 'cliente_id':
                    new_val = pedido.cliente_id
                elif field == 'monto_sena':
                    new_val = str(pedido.monto_sena)
                elif field == 'requiere_envio':
                    new_val = pedido.requiere_envio
                else:
                    new_val = str(getattr(pedido, field, '') or '')
                old_val = str(old_val or '')
                if old_val != new_val:
                    old_display = _format_change_value(field, old_val)
                    new_display = _format_change_value(field, new_val)
                    cambios_lines.append(f'• {label}: {old_display} → {new_display}')

            # Detalle fields
            for d in pedido.items.filter(is_deleted=False):
                d_key = str(d.pk)
                if d_key in detalles_antes:
                    dd = detalles_antes[d_key]
                    old_precio = dd.get('precio_final_cobrado', '0')
                    new_precio = str(d.precio_final_cobrado)
                    if old_precio != new_precio:
                        cambios_lines.append(
                            f'• Ítem #{d.pk}: ${_fmt_num(old_precio)} → ${_fmt_num(new_precio)}'
                        )
                    old_mp = str(dd.get('metodo_pago_id') or '')
                    new_mp = str(d.metodo_pago_id or '')
                    if old_mp != new_mp:
                        old_name = _metodo_name(old_mp)
                        new_name = _metodo_name(new_mp)
                        cambios_lines.append(
                            f'• Ítem #{d.pk} método pago: {old_name} → {new_name}'
                        )
                    old_mon = dd.get('moneda_pago', 'ARS')
                    new_mon = d.moneda_pago or 'ARS'
                    if old_mon != new_mon:
                        cambios_lines.append(
                            f'• Ítem #{d.pk} moneda: {old_mon} → {new_mon}'
                        )
                    for cost_key, cost_label in [
                        ('costo_insumos_manual', 'Costo insumos'),
                        ('costo_corte_manual', 'Costo corte'),
                        ('costo_confeccion_manual', 'Costo confección'),
                    ]:
                        old_cost = dd.get(cost_key, '0')
                        new_cost = str(getattr(d, cost_key, '0') or '0')
                        if old_cost != new_cost:
                            cambios_lines.append(
                                f'• Ítem #{d.pk} {cost_label}: ${_fmt_num(old_cost)} → ${_fmt_num(new_cost)}'
                            )
            # ──────────────────────────────────

            if cambios_lines:
                cambios_html = ''.join(f'<span class="block text-xs font-medium leading-relaxed">{line}</span>' for line in cambios_lines)
                msg = (
                    f'Pedido actualizado.'
                    f'<div class="mt-2 mb-2">{cambios_html}</div>'
                    f'<a href="{undo_url}" class="inline-flex items-center gap-1 px-3 py-1 rounded-lg border border-green-300 bg-green-100 text-green-800 text-xs font-bold hover:bg-green-200 transition cursor-pointer no-underline">'
                    f'<i class="fas fa-undo-alt"></i> Deshacer cambios'
                    f'</a>'
                )
            else:
                msg = (
                    f'Pedido actualizado (sin cambios detectados). '
                    f'<a href="{undo_url}" class="inline-flex items-center gap-1 px-3 py-1 ml-2 rounded-lg border border-green-300 bg-green-100 text-green-800 text-xs font-bold hover:bg-green-200 transition cursor-pointer no-underline">'
                    f'<i class="fas fa-undo-alt"></i> Deshacer cambios'
                    f'</a>'
                )
            messages.success(request, mark_safe(msg))
            return redirect('ventas:pedido_detail', pk=pedido.pk)
        if line_errors:
            for msg in line_errors[:5]:
                messages.error(request, msg)
            if len(line_errors) > 5:
                messages.error(request, f'…y {len(line_errors) - 5} error(es) más en líneas del pedido.')
        if not edit_form.is_valid():
            messages.error(request, 'Revisá los datos del pedido.')
        show_edit_panel = True

    # Flujo de envío
    movimientos = pedido.movimientos_envio.all()
    movimientos_con_seguimiento = [m for m in movimientos if m.numero_seguimiento]
    transiciones_posibles = []
    if pedido.estado_envio:
        estado_logistico_nombre = pedido.estado_logistico.nombre if pedido.estado_logistico else ''
        # Pre-cache costos estándar (single query instead of N)
        costos_std_cache = dict(
            CostoTramoEnvio.objects.values_list('tramo', 'costo_estandar')
        )
        for estado_key in TRANSICIONES_ENVIO.get(pedido.estado_envio, []):
            # RECIBIDO_KOUX con Devolución → no hay más transiciones (ya es Finalizado)
            if pedido.estado_envio == 'RECIBIDO_KOUX' and estado_logistico_nombre == 'Devolución':
                continue
            tramo = ''
            costo_std = Decimal('0')
            if estado_key == 'EN_CAMINO':
                tramo = 'ENVIO_INICIAL'
            elif estado_key == 'ENVIO_KOUX':
                tramo = 'DEVOLUCION'
            elif estado_key == 'CAMBIO_EN_CAMINO':
                tramo = 'CAMBIO'
            if tramo:
                costo_std = costos_std_cache.get(tramo, Decimal('0'))
            transiciones_posibles.append({
                'key': estado_key,
                'label': ESTADO_ENVIO_DICT[estado_key],
                'costo_std': costo_std,
                'tramo': tramo,
            })

    # Unidades disponibles para cambio:
    # - Si existe la transición CAMBIO_ENVIAR en el flujo actual, o
    # - Si NO hay estado_envio (venta/entrega sin envío): permitir iniciar cambio igual.
    unidades_disponibles_cambio = []
    tiene_cambio_enviar = (not pedido.estado_envio) or any(t['key'] == 'CAMBIO_ENVIAR' for t in transiciones_posibles)
    if tiene_cambio_enviar:
        # Excluir unidades que ya tienen un DetallePedido activo (no soft-deleted)
        unidades_con_pedido = DetallePedido.objects.filter(
            is_deleted=False
        ).values_list('unidad_fisica_id', flat=True)
        unidades_disponibles_cambio = UnidadFisica.objects.filter(
            estado_produccion__in=['STOCK', 'PERSONALIZADA']
        ).exclude(
            id__in=unidades_con_pedido
        ).select_related('modelo').order_by('modelo__nombre')

    # Camperas cambiadas (detalles soft-deleted) para mostrar el historial de cambios
    items_cambiados = DetallePedido.all_objects.filter(
        pedido=pedido, is_deleted=True
    ).select_related('unidad_fisica__modelo').order_by('-pk')

    # Comprobante fiscal (si existe)
    comprobante_fiscal = None
    try:
        comprobante_fiscal = pedido.comprobante_fiscal
    except Exception:
        pass

    # Datos para modal de agregar item (producción/libre)
    # Todos los modelos para cascada de producción
    todos_modelos = list(
        Modelo.objects.values(
            'pk', 'nombre', 'talle', 'color', 'genero', 'precio_lista'
        )
    )

    stock_rows = (
        UnidadFisica.objects.filter(q_stock_disponible_local())
        .values(
            'modelo_id',
            'modelo__nombre',
            'modelo__genero',
            'modelo__talle',
            'modelo__color',
            'modelo__precio_lista',
        )
        .annotate(stock_disponible=Count('id'))
    )
    modelos_con_stock = [
        {
            'pk': r['modelo_id'],
            'nombre': r['modelo__nombre'],
            'genero': r['modelo__genero'],
            'talle': r['modelo__talle'],
            'color': r['modelo__color'],
            'precio_lista': str(r['modelo__precio_lista']),
            'stock_disponible': r['stock_disponible'],
        }
        for r in stock_rows
    ]
    modelos_con_stock.sort(
        key=lambda x: (
            x['nombre'],
            Modelo.TALLES_STANDARD.index(x['talle']) if x['talle'] in Modelo.TALLES_STANDARD else 999,
            x['color'],
        )
    )

    # Historial unificado del pedido (datos generales, ítems, pagos, envíos)
    pedido_historial_diff = _compilar_historial_unificado_pedido(pedido)

    # Historial de precios por ítems (solo modificaciones)
    historial_precios = []
    try:
        HistDet = DetallePedido.history.model
        historial_precios = list(
            HistDet.objects.filter(pedido_id=pedido.pk, history_type='~')
            .only('id', 'pedido_id', 'precio_final_cobrado', 'history_date', 'history_user', 'history_type')
            .order_by('-history_date')[:80]
        )
    except Exception:
        historial_precios = []

    cm_rows = Cliente.objects.filter(es_mayorista=True, is_deleted=False).values('pk', 'telefono', 'email', 'direccion')
    clientes_contacto_json = json.dumps(
        {str(r['pk']): {'telefono': r['telefono'] or '', 'email': r['email'] or '', 'direccion': r['direccion'] or ''} for r in cm_rows},
        cls=DjangoJSONEncoder,
    )
    cu = cliente_mayorista_uruguay()

    # ── ML Claims ──
    ml_claims = pedido.ml_claims.all()[:10]

    from produccion.models import TipoCambio
    tipo_cambio = float(TipoCambio.dolar_actual())

    # ── Adjuntar historial de producción a las unidades ──
    u_ids = [d.unidad_fisica_id for d in detalles if d.unidad_fisica_id]
    historiales_prod = _obtener_historiales_produccion(u_ids)
    for d in detalles:
        if d.unidad_fisica:
            d.unidad_fisica.historial_list = historiales_prod.get(d.unidad_fisica_id, [])

    return render(request, 'ventas/pedido_detail.html', {
        'pedido': pedido,
        'detalles': detalles,
        'items_cambiados': items_cambiados,
        'imagenes': pedido.imagenes.all(),
        'pagos_pedido': pedido.pagos.select_related('metodo_pago'),
        'metodos_pago': _metodos_pago_cached(),
        'monto_restante': pedido.monto_total - (pedido.monto_sena or Decimal('0')),
        'edit_form': edit_form,
        'show_edit_panel': show_edit_panel,
        'movimientos': movimientos,
        'movimientos_con_seguimiento': movimientos_con_seguimiento,
        'transiciones_posibles': transiciones_posibles,
        'unidades_disponibles_cambio': unidades_disponibles_cambio,
        'items_activos': pedido.items.filter(is_deleted=False).select_related('unidad_fisica__modelo'),
        'comprobante_fiscal': comprobante_fiscal,
        'todos_modelos_json': json.dumps(todos_modelos, cls=DjangoJSONEncoder),
        'modelos_con_stock_json': json.dumps(modelos_con_stock, cls=DjangoJSONEncoder),
        'metodos_pago_json': json.dumps([{'pk': m.pk, 'nombre': m.nombre} for m in _metodos_pago_cached()], cls=DjangoJSONEncoder),
        'pedido_historial_diff': pedido_historial_diff,
        'historial_precios': historial_precios,
        'clientes_contacto_json': clientes_contacto_json,
        'pedido_canal_modo_cliente': canal_modo_cliente(pedido.canal.nombre) if pedido.canal_id else 'otro',
        'cliente_uruguay_pk': cu.pk if cu else None,
        'talleres_confeccion': list(
            Taller.objects.filter(tipo__in=['CONFECCION', 'AMBOS']).only(
                'pk', 'nombre', 'precio_estandar_confeccion',
            ).order_by('nombre')
        ),
        'talleres_corte': list(
            Taller.objects.filter(tipo__in=['CORTE', 'AMBOS']).only(
                'pk', 'nombre', 'precio_estandar_corte',
            ).order_by('nombre')
        ),
        'ml_claims': ml_claims,
        'tipo_cambio': tipo_cambio,
    })


@login_required
@permiso_required('ventas.editar')
def agregar_item_pedido(request, pk):
    """Agrega un item de producción, desde stock local o personalizado a un pedido existente."""
    pedido = get_object_or_404(Pedido, pk=pk)
    
    # Detectar si viene del dashboard para redirigir correctamente
    from_dashboard = request.POST.get('from_dashboard', request.GET.get('from_dashboard', '')) == '1'
    
    if request.method != 'POST':
        if from_dashboard:
            return redirect('ventas:dashboard')
        return redirect('ventas:pedido_detail', pk=pk)

    tipo_item = request.POST.get('tipo_item', '').strip()  # 'producir', 'stock' o 'libre'

    if tipo_item == 'producir':
        # Item a producir (cascada modelo/talle/color)
        p_modelo_pk = request.POST.get('modelo_pk', '').strip()
        p_ref_modelo_pk = request.POST.get('ref_modelo_pk', '').strip()
        p_talle_override = request.POST.get('talle_override', '').strip()
        p_precio = request.POST.get('precio', '0').strip()
        p_cantidad = request.POST.get('cantidad', '1').strip()
        p_notas = request.POST.get('notas', '').strip()

        if not (p_modelo_pk or p_ref_modelo_pk):
            messages.error(request, 'Seleccioná un modelo para el item a producir.')
            if from_dashboard:
                return redirect('ventas:dashboard')
            return redirect('ventas:pedido_detail', pk=pk)

        try:
            precio = Decimal(p_precio)
            cantidad = int(p_cantidad)
        except (ValueError, InvalidOperation):
            messages.error(request, 'Precio o cantidad inválidos.')
            if from_dashboard:
                return redirect('ventas:dashboard')
            return redirect('ventas:pedido_detail', pk=pk)

        # Resolver modelo
        modelo_final = None
        if p_modelo_pk:
            try:
                modelo_final = Modelo.objects.get(pk=int(p_modelo_pk))
            except Modelo.DoesNotExist:
                messages.error(request, f'Modelo #{p_modelo_pk} no existe.')
                if from_dashboard:
                    return redirect('ventas:dashboard')
                return redirect('ventas:pedido_detail', pk=pk)
        else:
            # Crear modelo nuevo basado en referencia
            try:
                ref = Modelo.objects.get(pk=int(p_ref_modelo_pk))
                modelo_final, _ = Modelo.objects.get_or_create(
                    nombre=ref.nombre,
                    talle=p_talle_override,
                    color=ref.color,
                    defaults={
                        'genero': ref.genero,
                        'precio_lista': ref.precio_lista,
                        'taller_corte': ref.taller_corte,
                        'taller_confeccion': ref.taller_confeccion,
                    }
                )
            except Modelo.DoesNotExist:
                messages.error(request, f'Modelo de referencia #{p_ref_modelo_pk} no existe.')
                if from_dashboard:
                    return redirect('ventas:dashboard')
                return redirect('ventas:pedido_detail', pk=pk)

        mp_line, mon_line = _resolve_metodo_moneda_from_post(
            request.POST.get('metodo_pago'),
            request.POST.get('moneda_pago'),
        )

        # Crear unidades a producir
        with transaction.atomic():
            for _ in range(cantidad):
                unidad = UnidadFisica.objects.create(
                    modelo=modelo_final,
                    estado_produccion='PENDIENTE',
                    pedido=pedido,
                    notas_produccion=p_notas,
                )
                detalle = DetallePedido.objects.create(
                    pedido=pedido,
                    unidad_fisica=unidad,
                    precio_final_cobrado=precio,
                    estado_previo='PENDIENTE',
                    metodo_pago=mp_line,
                    moneda_pago=mon_line,
                )
                audit_crear(request, unidad)
                audit_crear(request, detalle)

            # Actualizar estado del pedido a "En Producción"
            estado_prod, _ = EstadoPedido.objects.get_or_create(nombre='En Producción')
            pedido.estado_logistico = estado_prod
            pedido.save(update_fields=['estado_logistico'])
            pedido.calcular_total()

        msg_extra = ' Ahora podés seleccionar el nuevo item en el cambio.' if from_dashboard else ''
        messages.success(request, f'Se agregaron {cantidad} unidad(es) de {modelo_final} a producir.{msg_extra}')

    elif tipo_item == 'stock':
        p_modelo_pk = request.POST.get('modelo_pk', '').strip()
        p_precio = request.POST.get('precio', '0').strip()
        p_cantidad = request.POST.get('cantidad', '1').strip()

        if not p_modelo_pk:
            messages.error(request, 'Seleccioná un modelo con stock disponible.')
            if from_dashboard:
                return redirect('ventas:dashboard')
            return redirect('ventas:pedido_detail', pk=pk)

        try:
            precio = Decimal(p_precio)
            cantidad = int(p_cantidad)
        except (ValueError, InvalidOperation):
            messages.error(request, 'Precio o cantidad inválidos.')
            if from_dashboard:
                return redirect('ventas:dashboard')
            return redirect('ventas:pedido_detail', pk=pk)

        if cantidad < 1:
            messages.error(request, 'La cantidad debe ser al menos 1.')
            if from_dashboard:
                return redirect('ventas:dashboard')
            return redirect('ventas:pedido_detail', pk=pk)

        try:
            item_modelo = Modelo.objects.get(pk=int(p_modelo_pk))
        except (Modelo.DoesNotExist, ValueError):
            messages.error(request, 'El modelo seleccionado no existe.')
            if from_dashboard:
                return redirect('ventas:dashboard')
            return redirect('ventas:pedido_detail', pk=pk)

        unidades_a_asignar = list(
            item_modelo.unidades.filter(q_stock_disponible_local()).order_by('pk')[:cantidad]
        )
        if len(unidades_a_asignar) < cantidad:
            messages.error(
                request,
                f'Stock insuficiente para {item_modelo}: hay {len(unidades_a_asignar)} disponible(s), pediste {cantidad}.',
            )
            if from_dashboard:
                return redirect('ventas:dashboard')
            return redirect('ventas:pedido_detail', pk=pk)

        mp_line, mon_line = _resolve_metodo_moneda_from_post(
            request.POST.get('metodo_pago'),
            request.POST.get('moneda_pago'),
        )

        with transaction.atomic():
            for unidad in unidades_a_asignar:
                DetallePedido.all_objects.filter(unidad_fisica=unidad).delete()

                detalle = DetallePedido.objects.create(
                    pedido=pedido,
                    unidad_fisica=unidad,
                    precio_final_cobrado=precio,
                    estado_previo=unidad.estado_produccion,
                    metodo_pago=mp_line,
                    moneda_pago=mon_line,
                )
                if pedido.cliente and pedido.cliente.es_mayorista and pedido.cliente.deposito_id:
                    deposito_mayorista = pedido.cliente.deposito
                    if unidad.deposito_id != deposito_mayorista.pk:
                        if unidad.deposito_id:
                            DepositoMovimiento.objects.create(
                                deposito=unidad.deposito,
                                unidad_fisica=unidad,
                                tipo_movimiento='SALIDA',
                                usuario=request.user,
                                notas=f'Transferido a depósito de {pedido.cliente.nombre}',
                            )
                        unidad.deposito = deposito_mayorista
                        DepositoMovimiento.objects.create(
                            deposito=deposito_mayorista,
                            unidad_fisica=unidad,
                            tipo_movimiento='ENTRADA',
                            usuario=request.user,
                            notas=f'Reservado para Pedido #{pedido.pk}',
                        )
                    unidad.pedido = pedido
                    unidad.save()
                else:
                    unidad.estado_produccion = 'VENDIDO'
                    unidad.pedido = pedido
                    unidad.fecha_vendido = timezone.now()
                    if unidad.deposito_id:
                        DepositoMovimiento.objects.create(
                            deposito=unidad.deposito,
                            unidad_fisica=unidad,
                            tipo_movimiento='SALIDA',
                            usuario=request.user,
                            notas='Venta directa desde depósito',
                        )
                        unidad.deposito = None
                    unidad.save()
                audit_crear(request, detalle)

            pedido.calcular_total()
            sincronizar_deposito_unidades_stock_pedido(pedido, request.user)

        msg_extra = ' Ahora podés seleccionar el nuevo item en el cambio.' if from_dashboard else ''
        messages.success(
            request,
            f'Se agregaron {cantidad} unidad(es) de {item_modelo} desde stock.{msg_extra}',
        )

    elif tipo_item == 'libre':
        # Item personalizado libre
        desc = request.POST.get('descripcion', '').strip()
        p_precio = request.POST.get('precio', '0').strip()
        p_cantidad = request.POST.get('cantidad', '1').strip()
        p_notas = request.POST.get('notas', '').strip()

        if not desc:
            messages.error(request, 'Ingresá una descripción para el item.')
            if from_dashboard:
                return redirect('ventas:dashboard')
            return redirect('ventas:pedido_detail', pk=pk)

        try:
            precio = Decimal(p_precio)
            cantidad = int(p_cantidad)
        except (ValueError, InvalidOperation):
            messages.error(request, 'Precio o cantidad inválidos.')
            if from_dashboard:
                return redirect('ventas:dashboard')
            return redirect('ventas:pedido_detail', pk=pk)

        mp_line, mon_line = _resolve_metodo_moneda_from_post(
            request.POST.get('metodo_pago'),
            request.POST.get('moneda_pago'),
        )

        # Crear unidades personalizadas
        with transaction.atomic():
            for _ in range(cantidad):
                unidad = UnidadFisica.objects.create(
                    modelo=None,
                    es_personalizada=True,
                    notas_medidas=desc,
                    notas_produccion=p_notas,
                    estado_produccion='PENDIENTE',
                    pedido=pedido,
                )
                detalle = DetallePedido.objects.create(
                    pedido=pedido,
                    unidad_fisica=unidad,
                    descripcion=desc,
                    precio_final_cobrado=precio,
                    estado_previo='PENDIENTE',
                    metodo_pago=mp_line,
                    moneda_pago=mon_line,
                )
                audit_crear(request, unidad)
                audit_crear(request, detalle)

            # Actualizar estado del pedido a "En Producción"
            estado_prod, _ = EstadoPedido.objects.get_or_create(nombre='En Producción')
            pedido.estado_logistico = estado_prod
            pedido.save(update_fields=['estado_logistico'])
            pedido.calcular_total()

        msg_extra = ' Ahora podés seleccionar el nuevo item en el cambio.' if from_dashboard else ''
        messages.success(request, f'Se agregaron {cantidad} item(s) personalizado(s) "{desc}".{msg_extra}')

    elif tipo_item == 'arreglo':
        desc = request.POST.get('descripcion', '').strip()
        p_precio = request.POST.get('precio', '0').strip()
        p_cantidad = request.POST.get('cantidad', '1').strip()
        p_taller_id = request.POST.get('taller_confeccion_id', '').strip()
        p_notas = request.POST.get('notas', '').strip()

        if not desc:
            messages.error(request, 'Ingresá una descripción para el arreglo.')
            if from_dashboard:
                return redirect('ventas:dashboard')
            return redirect('ventas:pedido_detail', pk=pk)

        try:
            precio = Decimal(p_precio)
            cantidad = int(p_cantidad)
        except (ValueError, InvalidOperation):
            messages.error(request, 'Precio o cantidad inválidos.')
            if from_dashboard:
                return redirect('ventas:dashboard')
            return redirect('ventas:pedido_detail', pk=pk)

        taller_conf = None
        if p_taller_id:
            try:
                taller_conf = Taller.objects.get(pk=int(p_taller_id))
            except Taller.DoesNotExist:
                messages.error(request, 'El taller seleccionado no existe.')
                if from_dashboard:
                    return redirect('ventas:dashboard')
                return redirect('ventas:pedido_detail', pk=pk)

        if taller_conf:
            estado = 'CONFECCION'
            estado_previo = 'CONFECCION'
        else:
            estado = 'PENDIENTE'
            estado_previo = 'PENDIENTE'

        mp_line, mon_line = _resolve_metodo_moneda_from_post(
            request.POST.get('metodo_pago'),
            request.POST.get('moneda_pago'),
        )

        with transaction.atomic():
            for _ in range(cantidad):
                unidad = UnidadFisica.objects.create(
                    modelo=None,
                    es_personalizada=True,
                    es_arreglo=True,
                    notas_medidas=desc,
                    notas_produccion=p_notas,
                    estado_produccion=estado,
                    taller_confeccion=taller_conf,
                    fecha_confeccion=timezone.now() if taller_conf else None,
                    pedido=pedido,
                )
                detalle = DetallePedido.objects.create(
                    pedido=pedido,
                    unidad_fisica=unidad,
                    descripcion=desc,
                    precio_final_cobrado=precio,
                    estado_previo=estado_previo,
                    tipo_item='ARREGLO',
                    metodo_pago=mp_line,
                    moneda_pago=mon_line,
                )
                audit_crear(request, unidad)
                audit_crear(request, detalle)

            if taller_conf:
                estado_prod, _ = EstadoPedido.objects.get_or_create(nombre='En Producción')
                pedido.estado_logistico = estado_prod
                pedido.save(update_fields=['estado_logistico'])
            pedido.calcular_total()

        msg_extra = ' Ahora podés seleccionar el nuevo item en el cambio.' if from_dashboard else ''
        messages.success(request, f'Se agregaron {cantidad} arreglo(s) "{desc}" al pedido.{msg_extra}')

    else:
        messages.error(request, 'Tipo de item no válido.')

    if from_dashboard:
        return redirect('ventas:dashboard')
    return redirect('ventas:pedido_detail', pk=pk)


@login_required
@permiso_required('ventas.ver')
def pedido_remito(request, pk):
    from produccion.models import ConfiguracionSistema
    pedido = get_object_or_404(Pedido.objects.select_related('canal', 'estado_logistico', 'cliente', 'metodo_pago').prefetch_related('pagos'), pk=pk)
    detalles = pedido.items.select_related('unidad_fisica__modelo', 'metodo_pago')
    remito_cobro = _remito_cobro_desde_detalles(pedido, detalles)
    config = ConfiguracionSistema.get_solo()
    # Último número de seguimiento (si hay envío)
    ultimo_seguimiento = ''
    if pedido.requiere_envio:
        mov = pedido.movimientos_envio.exclude(numero_seguimiento='').order_by('-fecha').first()
        if mov:
            ultimo_seguimiento = mov.numero_seguimiento

    # Datos para el QR en texto plano
    cliente_nombre = ''
    if pedido.cliente:
        cliente_nombre = pedido.cliente.nombre
    elif pedido.nombre_comprador:
        cliente_nombre = pedido.nombre_comprador
    items_texto = []
    for d in detalles:
        if d.unidad_fisica and d.unidad_fisica.modelo:
            m = d.unidad_fisica.modelo
            items_texto.append(f"{m.nombre} {m.talle} {m.color} ${d.precio_final_cobrado}")
        else:
            items_texto.append(f"{d.descripcion or 'Personalizada'} ${d.precio_final_cobrado}")
    fecha = pedido.fecha_creacion or timezone.now()
    year_suffix = fecha.strftime('%y')
    qr_data = f"https://koux.com.ar/pedidos/{year_suffix}{pedido.pk}"

    return render(request, 'ventas/remito.html', {
        'pedido': pedido,
        'detalles': detalles,
        'ultimo_seguimiento': ultimo_seguimiento,
        'fecha_actual': timezone.now(),
        'config': config,
        'remito_titulo': config.remito_titulo or config.nombre_app or 'Koux Flexible',
        'qr_data': qr_data,
        'items_texto': items_texto,
        'saldo_pendiente': pedido.saldo_pendiente,
        'remito_cobro': remito_cobro,
    })


@login_required
@permiso_required('ventas.editar')
def pedido_imagenes_upload(request, pk):
    pedido = get_object_or_404(Pedido, pk=pk)
    if request.method == 'POST':
        for f in request.FILES.getlist('imagenes'):
            try:
                img = Image.open(f)
                img = img.convert('RGB')
                buf = io.BytesIO()
                img.save(buf, format='WEBP', quality=82)
                buf.seek(0)
                nombre = f.name.rsplit('.', 1)[0] + '.webp'
                imagen_obj = ImagenPedido(pedido=pedido)
                imagen_obj.imagen.save(nombre, ContentFile(buf.read()), save=True)
            except Exception:
                pass
        messages.success(request, 'Imágenes subidas.')
    return redirect('ventas:pedido_detail', pk=pk)


@login_required
@permiso_required('ventas.editar')
def pedido_marcar_entregado(request, pk):
    """Marca un pedido como Finalizado (entrega sin envio o retiro en local)."""
    pedido = get_object_or_404(Pedido, pk=pk)
    if request.method != 'POST':
        return redirect('ventas:pedido_detail', pk=pedido.pk)

    nombre_actual = pedido.estado_logistico.nombre if pedido.estado_logistico else ''
    if nombre_actual in ('Finalizado', 'Cancelado'):
        messages.warning(request, f'El pedido ya está en estado "{nombre_actual}".')
        return redirect('ventas:pedido_detail', pk=pedido.pk)

    antes = snapshot(pedido)
    finalizado, _ = EstadoPedido.objects.get_or_create(
        nombre='Finalizado',
        defaults=ESTADO_DEFAULTS['Finalizado'],
    )

    saldo = pedido.saldo_pendiente
    pago_creado = False
    if saldo > 0:
        metodo_pago = pedido.metodo_pago
        if not metodo_pago:
            for item in pedido.items.filter(is_deleted=False):
                if item.metodo_pago:
                    metodo_pago = item.metodo_pago
                    break
        
        pago_obj = PagoPedido(
            pedido=pedido,
            monto=saldo,
            metodo_pago=metodo_pago,
            moneda=pedido.moneda_pago or 'ARS',
            notas='Registrado automáticamente al entregar',
            registrado_por=request.user,
        )
        pago_obj._history_user = request.user
        pago_obj.save()
        audit_crear(request, pago_obj)
        pago_creado = True

    pedido.estado_logistico = finalizado
    pedido._history_user = request.user
    pedido.save(update_fields=['estado_logistico'])
    audit_editar(request, pedido, antes)

    # Marcar las unidades en STOCK/PERSONALIZADA como VENDIDO
    for detalle in pedido.items.select_related('unidad_fisica'):
        unidad = detalle.unidad_fisica
        if unidad and unidad.estado_produccion in ('STOCK', 'PERSONALIZADA'):
            unidad.estado_produccion = 'VENDIDO'
            if not unidad.fecha_vendido:
                unidad.fecha_vendido = timezone.now()
                unidad.save(update_fields=['estado_produccion', 'fecha_vendido'])
            else:
                unidad.save(update_fields=['estado_produccion'])

    if pago_creado:
        messages.success(request, f'Pedido #{pedido.pk} marcado como Entregado y se registró el pago del saldo restante de ${saldo}.')
    else:
        messages.success(request, f'Pedido #{pedido.pk} marcado como Entregado.')
    next_url = request.POST.get('next', '').strip()
    if next_url and next_url.startswith('/'):
        return redirect(next_url)
    return redirect('ventas:pedido_detail', pk=pedido.pk)


@login_required
@permiso_required('ventas.editar')
def imagen_pedido_delete(request, pk):
    imagen = get_object_or_404(ImagenPedido, pk=pk)
    pedido_pk = imagen.pedido_id
    if request.method == 'POST':
        imagen.imagen.delete(save=False)
        imagen.delete()
        messages.success(request, 'Imagen eliminada.')
    return redirect('ventas:pedido_detail', pk=pedido_pk)


@login_required
@permiso_required('ventas.eliminar')
def pedido_delete(request, pk):
    pedido = get_object_or_404(Pedido.all_objects, pk=pk)
    if request.method == 'POST':
        # Restaurar estado de todas las unidades y soft-delete detalles
        detalles = list(pedido.items.select_related('unidad_fisica'))
        unidades_to_update = []
        for detalle in detalles:
            if detalle.unidad_fisica:
                u = detalle.unidad_fisica
                # Si es unidad creada para producción de este pedido y NO está fabricada, cancelarla.
                if (u.pedido_id == pedido.pk) and (u.estado_produccion not in ('CORTE_LISTO', 'CONFECCION', 'STOCK', 'VENDIDO')):
                    u.soft_delete(user=request.user)
                else:
                    # Restaurar a STOCK y desvincular del pedido/depósito para que
                    # la unidad vuelva a ser visible en q_stock_disponible_local()
                    u.estado_produccion = detalle.estado_previo or 'STOCK'
                    u.pedido = None
                    u.deposito = None
                    unidades_to_update.append(u)
            detalle.soft_delete(user=request.user)
        if unidades_to_update:
            UnidadFisica.objects.bulk_update(unidades_to_update, ['estado_produccion', 'pedido', 'deposito'])
        audit_eliminar(request, pedido)
        pedido.soft_delete(user=request.user)
        return _ajax_or_redirect(request, 'Pedido eliminado.', 'ventas:dashboard')
    return render(request, 'ventas/confirm_delete.html', {'objeto': pedido, 'tipo': 'Pedido'})


@login_required
@permiso_required('ventas.eliminar')
def pedido_restore(request, pk):
    """Restaura un pedido soft-deleteado, sus detalles y unidades físicas.

    Validación por ítem:
    - Unidad soft-deleteada (PENDIENTE/PERSONALIZADA): se restaura y re-vincula.
    - Unidad restaurada a STOCK (era VENDIDO): verifica que siga disponible.
      Si fue re-asignada/vendida → se omite ese ítem y se reporta.
    - Item sin unidad ("Libre"): siempre se restaura.
    """
    pedido = get_object_or_404(Pedido.all_objects, pk=pk, is_deleted=True)

    if request.method == 'POST':
        resultados = {'restaurados': 0, 'errores': []}

        detalles = DetallePedido.all_objects.filter(
            pedido=pedido, is_deleted=True
        ).select_related('unidad_fisica')

        with transaction.atomic():
            for detalle in detalles:
                unidad = detalle.unidad_fisica
                puede_restaurarse = True

                if unidad:
                    if unidad.is_deleted:
                        # Caso A: Unidad soft-deleteada (estaba en producción temprana).
                        # Verificar que ningún otro detalle activo la tenga asignada.
                        otro = DetallePedido.objects.filter(
                            unidad_fisica=unidad, is_deleted=False
                        ).exclude(pk=detalle.pk).exists()
                        if otro:
                            puede_restaurarse = False
                            resultados['errores'].append(
                                f'Unidad #{unidad.pk} ya asignada a otro pedido'
                            )
                    else:
                        # Caso B: Unidad restaurada a STOCK al eliminar el pedido.
                        # Verificar que siga disponible (no re-vendida ni re-asignada).
                        if unidad.estado_produccion != 'STOCK':
                            puede_restaurarse = False
                            resultados['errores'].append(
                                f'Unidad #{unidad.pk} ya no está disponible '
                                f'(estado: {unidad.get_estado_produccion_display()})'
                            )
                        otro = DetallePedido.objects.filter(
                            unidad_fisica=unidad, is_deleted=False
                        ).exclude(pk=detalle.pk).exists()
                        if otro:
                            puede_restaurarse = False
                            resultados['errores'].append(
                                f'Unidad #{unidad.pk} ya asignada a otro detalle'
                            )

                if puede_restaurarse:
                    if unidad:
                        antes_u = snapshot(unidad)

                        if unidad.is_deleted:
                            # Restaurar unidad soft-deleteada (mantiene estado_produccion original)
                            unidad.restore(user=request.user)
                            unidad.pedido = pedido
                            unidad.save(update_fields=['pedido'])
                        else:
                            # Unidad estaba en STOCK → volver a VENDIDO
                            unidad.estado_produccion = 'VENDIDO'
                            unidad.fecha_vendido = timezone.now()
                            unidad.pedido = pedido
                            unidad.deposito = None
                            unidad.save(update_fields=[
                                'estado_produccion', 'fecha_vendido',
                                'pedido', 'deposito',
                            ])

                        audit_editar(request, unidad, antes_u)

                    # Restaurar detalle
                    antes_d = snapshot(detalle)
                    detalle.restore(user=request.user)
                    audit_editar(request, detalle, antes_d)
                    resultados['restaurados'] += 1

            # Restaurar el pedido
            antes_p = snapshot(pedido)
            pedido.restore(user=request.user)
            audit_editar(request, pedido, antes_p)
            pedido.calcular_total()

        # Mensajes al usuario
        if resultados['restaurados']:
            msj = (
                f'Pedido #{pedido.pk} restaurado con '
                f'{resultados["restaurados"]} ítem(s).'
            )
            messages.success(request, msj)
        for err in resultados['errores']:
            messages.warning(request, err)
        if not resultados['restaurados']:
            messages.error(
                request,
                f'No se pudo restaurar ningún ítem del pedido #{pedido.pk}.',
            )

        return redirect('ventas:papelera')

    return render(request, 'ventas/confirm_restore.html', {
        'objeto': pedido,
        'tipo': 'Pedido',
    })


@login_required
@permiso_required('ventas.editar')
def detalle_delete(request, pk):
    detalle = get_object_or_404(DetallePedido.all_objects, pk=pk)
    pedido = detalle.pedido
    if request.method == 'POST':
        # Restaurar estado previo de la unidad (solo si tiene unidad física)
        if detalle.unidad_fisica:
            unidad = detalle.unidad_fisica
            unidad.estado_produccion = detalle.estado_previo or 'STOCK'
            unidad.save()
        audit_eliminar(request, detalle)
        detalle._history_user = request.user
        detalle.soft_delete(user=request.user)
        pedido._history_user = request.user
        pedido.calcular_total()
        return _ajax_or_redirect(request, 'Detalle eliminado.', ('ventas:pedido_detail', pedido.pk))
    return render(request, 'ventas/confirm_delete.html', {'objeto': detalle, 'tipo': 'Detalle de Pedido'})


@login_required
@permiso_required('ventas.editar')
@require_POST
def detalle_costos_update(request, pk):
    """Asigna costos manuales en la línea del pedido (reemplazan automáticos si la suma es > 0)."""
    detalle = get_object_or_404(DetallePedido.all_objects.select_related('pedido', 'unidad_fisica'), pk=pk)
    pedido_pk = detalle.pedido_id

    if detalle.is_deleted:
        messages.error(request, 'No se pueden editar costos de un item eliminado.')
        return redirect('ventas:pedido_detail', pk=pedido_pk)

    def _parse_money(name: str) -> Decimal:
        raw = (request.POST.get(name, '') or '').strip()
        # tolerar "1.234,56" y "1234.56"
        raw = raw.replace(' ', '')
        if raw == '':
            return Decimal('0')
        if ',' in raw and '.' in raw:
            raw = raw.replace('.', '').replace(',', '.')
        else:
            raw = raw.replace(',', '.')
        return Decimal(raw)

    try:
        costo_insumos = _parse_money('costo_insumos_manual')
        costo_corte = _parse_money('costo_corte_manual')
        costo_confeccion = _parse_money('costo_confeccion_manual')
    except (InvalidOperation, ValueError):
        messages.error(request, 'Costos inválidos. Usá números (ej: 1500 o 1500,50).')
        return redirect('ventas:pedido_detail', pk=pedido_pk)

    antes = snapshot(detalle)
    detalle.costo_insumos_manual = costo_insumos
    detalle.costo_corte_manual = costo_corte
    detalle.costo_confeccion_manual = costo_confeccion
    detalle._history_user = request.user
    detalle.save(update_fields=['costo_insumos_manual', 'costo_corte_manual', 'costo_confeccion_manual'])
    audit_editar(request, detalle, antes)
    messages.success(request, 'Costos asignados al item.')
    return redirect('ventas:pedido_detail', pk=pedido_pk)


@login_required
@permiso_required('ventas.editar')
@require_POST
def detalle_precio_update(request, pk):
    """Actualiza el precio_final_cobrado de un ítem del pedido (historizable)."""
    detalle = get_object_or_404(DetallePedido.all_objects.select_related('pedido'), pk=pk)
    pedido = detalle.pedido
    if detalle.is_deleted:
        messages.error(request, 'No se puede editar el precio de un item eliminado.')
        return redirect('ventas:pedido_detail', pk=pedido.pk)

    raw = (request.POST.get('precio_final_cobrado', '') or '').strip().replace(' ', '')
    if raw == '':
        messages.error(request, 'Ingresá un precio.')
        return redirect('ventas:pedido_detail', pk=pedido.pk)

    # tolerar "1.234,56" y "1234.56"
    try:
        if ',' in raw and '.' in raw:
            raw = raw.replace('.', '').replace(',', '.')
        else:
            raw = raw.replace(',', '.')
        nuevo_precio = Decimal(raw)
    except (InvalidOperation, ValueError):
        messages.error(request, 'Precio inválido. Usá números (ej: 1500 o 1500,50).')
        return redirect('ventas:pedido_detail', pk=pedido.pk)

    if nuevo_precio < 0:
        messages.error(request, 'El precio no puede ser negativo.')
        return redirect('ventas:pedido_detail', pk=pedido.pk)

    antes = snapshot(detalle)
    raw_metodo = (request.POST.get('metodo_pago') or '').strip()
    raw_moneda = (request.POST.get('moneda_pago') or '').strip()
    mp, mon = _resolve_metodo_moneda_from_post(raw_metodo, raw_moneda or 'ARS')
    detalle.precio_final_cobrado = nuevo_precio
    detalle.metodo_pago = mp
    detalle.moneda_pago = mon
    detalle._history_user = request.user
    detalle.save(update_fields=['precio_final_cobrado', 'metodo_pago_id', 'moneda_pago'])
    audit_editar(request, detalle, antes)
    pedido._history_user = request.user
    pedido.calcular_total()

    messages.success(request, 'Precio actualizado.')
    return redirect('ventas:pedido_detail', pk=pedido.pk)


@login_required
@permiso_required('ventas.editar')
def detalle_arreglo(request, pk):
    """Envía una unidad vendida a arreglo (confección nuevamente)."""
    from produccion.models import Taller

    detalle = get_object_or_404(
        DetallePedido.objects.select_related('pedido', 'unidad_fisica'), pk=pk
    )
    pedido = detalle.pedido
    unidad = detalle.unidad_fisica

    if request.method != 'POST':
        return redirect('ventas:pedido_detail', pk=pedido.pk)

    if not unidad:
        messages.error(request, 'Este ítem no tiene unidad física asociada.')
        return redirect('ventas:pedido_detail', pk=pedido.pk)

    if unidad.estado_produccion != 'VENDIDO':
        messages.error(request, f'La unidad está en estado "{unidad.get_estado_produccion_display()}", no puede enviarse a arreglo.')
        return redirect('ventas:pedido_detail', pk=pedido.pk)

    taller_confeccion_id = request.POST.get('taller_confeccion_id', '').strip()
    notas = request.POST.get('notas', '').strip()

    if not taller_confeccion_id:
        messages.error(request, 'Seleccioná un taller de confección.')
        return redirect('ventas:pedido_detail', pk=pedido.pk)

    try:
        taller_conf = Taller.objects.get(
            pk=int(taller_confeccion_id), tipo__in=['CONFECCION', 'AMBOS']
        )
    except (Taller.DoesNotExist, ValueError):
        messages.error(request, 'Taller de confección no válido.')
        return redirect('ventas:pedido_detail', pk=pedido.pk)

    with transaction.atomic():
        antes_unidad = snapshot(unidad)
        antes_pedido = snapshot(pedido)

        # Mover unidad directamente a CONFECCION (salta CORTE/CORTE_LISTO)
        unidad.estado_produccion = 'CONFECCION'
        unidad.taller_confeccion = taller_conf
        if taller_conf.precio_estandar_confeccion:
            unidad.costo_confeccion_real = taller_conf.precio_estandar_confeccion
        unidad.fecha_confeccion = timezone.now()
        unidad.es_arreglo = True

        if notas:
            if unidad.notas_produccion:
                unidad.notas_produccion = f"{unidad.notas_produccion}\n[ARREGLO] {notas}"
            else:
                unidad.notas_produccion = f"[ARREGLO] {notas}"

        unidad.save()
        audit_editar(request, unidad, antes_unidad)

        # Actualizar estado del pedido a "En Producción"
        estado_prod, _ = EstadoPedido.objects.get_or_create(
            nombre='En Producción',
            defaults=ESTADO_DEFAULTS['En Producción'],
        )
        pedido.estado_logistico = estado_prod
        pedido.save(update_fields=['estado_logistico'])
        audit_editar(request, pedido, antes_pedido)

    messages.success(
        request,
        f'Unidad #{unidad.pk} enviada a arreglo en {taller_conf.nombre}.'
    )
    return redirect('ventas:pedido_detail', pk=pedido.pk)


@login_required
@permiso_required('ventas.editar')
def detalle_reasignar_taller_arreglo(request, pk):
    """Reasigna taller de confección a un item arreglo y lo envía a CONFECCION."""
    from produccion.models import Taller

    detalle = get_object_or_404(
        DetallePedido.objects.select_related('pedido', 'unidad_fisica'), pk=pk
    )
    pedido = detalle.pedido
    unidad = detalle.unidad_fisica

    if request.method != 'POST':
        return redirect('ventas:pedido_detail', pk=pedido.pk)

    taller_confeccion_id = request.POST.get('taller_confeccion_id', '').strip()
    notas = request.POST.get('notas', '').strip()

    if not taller_confeccion_id:
        messages.error(request, 'Seleccioná un taller de confección.')
        return redirect('ventas:pedido_detail', pk=pedido.pk)

    try:
        taller_conf = Taller.objects.get(
            pk=int(taller_confeccion_id), tipo__in=['CONFECCION', 'AMBOS']
        )
    except (Taller.DoesNotExist, ValueError):
        messages.error(request, 'Taller de confección no válido.')
        return redirect('ventas:pedido_detail', pk=pedido.pk)

    with transaction.atomic():
        antes_d = snapshot(detalle)
        detalle.tipo_item = 'ARREGLO'

        if unidad:
            antes_u = snapshot(unidad)
            unidad.es_arreglo = True
            unidad.estado_produccion = 'CONFECCION'
            unidad.taller_confeccion = taller_conf
            if taller_conf.precio_estandar_confeccion:
                unidad.costo_confeccion_real = taller_conf.precio_estandar_confeccion
            unidad.fecha_confeccion = timezone.now()
            unidad.fecha_vendido = None

            if notas:
                if unidad.notas_produccion:
                    unidad.notas_produccion = f"{unidad.notas_produccion}\n[REASIGNACION ARREGLO] {notas}"
                else:
                    unidad.notas_produccion = f"[REASIGNACION ARREGLO] {notas}"

            unidad.save()
            audit_editar(request, unidad, antes_u)

        detalle.save(update_fields=['tipo_item'])
        audit_editar(request, detalle, antes_d)

    messages.success(
        request,
        f'Item #{detalle.pk} reasignado a taller {taller_conf.nombre}.'
    )
    return redirect('ventas:pedido_detail', pk=pedido.pk)


@login_required
@permiso_required('ventas.editar')
def pedido_convertir_arreglo(request, pk):
    """Convierte todos los items de un pedido existente a tipo arreglo.

    - DetallePedido.tipo_item → 'ARREGLO'
    - UnidadFisica.es_arreglo → True
    - UnidadFisica en VENDIDO → CONFECCION (con taller asignado)
    - Pedido estado_logistico → 'En Producción'
    """
    from produccion.models import Taller

    pedido = get_object_or_404(Pedido.objects.prefetch_related('items__unidad_fisica'), pk=pk)

    if request.method != 'POST':
        return redirect('ventas:pedido_detail', pk=pk)

    taller_confeccion_id = request.POST.get('taller_confeccion_id', '').strip()
    notas = request.POST.get('notas', '').strip()

    if not taller_confeccion_id:
        messages.error(request, 'Seleccioná un taller de confección.')
        return redirect('ventas:pedido_detail', pk=pk)

    try:
        taller_conf = Taller.objects.get(
            pk=int(taller_confeccion_id), tipo__in=['CONFECCION', 'AMBOS']
        )
    except (Taller.DoesNotExist, ValueError):
        messages.error(request, 'Taller de confección no válido.')
        return redirect('ventas:pedido_detail', pk=pk)

    detalles = list(pedido.items.filter(is_deleted=False).select_related('unidad_fisica'))

    if not detalles:
        messages.error(request, 'El pedido no tiene items para convertir.')
        return redirect('ventas:pedido_detail', pk=pk)

    with transaction.atomic():
        antes_pedido = snapshot(pedido)

        for detalle in detalles:
            antes_d = snapshot(detalle)

            # Marcar detalle como arreglo
            detalle.tipo_item = 'ARREGLO'

            if detalle.unidad_fisica:
                unidad = detalle.unidad_fisica
                antes_u = snapshot(unidad)
                unidad.es_arreglo = True

                # Arreglo: todas las unidades van directo a CONFECCION (saltan CORTE)
                if unidad.estado_produccion != 'CONFECCION':
                    unidad.estado_produccion = 'CONFECCION'
                    unidad.taller_confeccion = taller_conf
                    if taller_conf.precio_estandar_confeccion:
                        unidad.costo_confeccion_real = taller_conf.precio_estandar_confeccion
                    unidad.fecha_confeccion = timezone.now()
                    # Limpiar fecha de venta si estaba VENDIDO
                    unidad.fecha_vendido = None
                    # NO limpiar taller_corte: si se "Vuelve Atrás" desde confección,
                    # la unidad queda en CORTE_LISTO y necesita taller_corte para ser visible.

                if notas:
                    if unidad.notas_produccion:
                        unidad.notas_produccion = f"{unidad.notas_produccion}\n[CONVERSION ARREGLO] {notas}"
                    else:
                        unidad.notas_produccion = f"[CONVERSION ARREGLO] {notas}"

                unidad.save()
                audit_editar(request, unidad, antes_u)

            detalle.save(update_fields=['tipo_item'])
            audit_editar(request, detalle, antes_d)

        # Actualizar estado del pedido a "En Producción"
        estado_prod, _ = EstadoPedido.objects.get_or_create(
            nombre='En Producción',
            defaults=ESTADO_DEFAULTS['En Producción'],
        )
        pedido.estado_logistico = estado_prod
        pedido.save(update_fields=['estado_logistico'])
        audit_editar(request, pedido, antes_pedido)

    messages.success(
        request,
        f'Pedido #{pedido.pk} convertido a arreglo. '
        f'{sum(1 for d in detalles if d.unidad_fisica and d.unidad_fisica.estado_produccion == "CONFECCION")} '
        f'unidad(es) enviada(s) a {taller_conf.nombre}.'
    )
    return redirect('ventas:pedido_detail', pk=pk)


@login_required
@permiso_required('ventas.editar')
def detalle_enviar_a_corte(request, pk):
    """Envía una unidad PENDIENTE a un taller de corte desde el detalle del pedido."""
    from produccion.models import Taller

    detalle = get_object_or_404(
        DetallePedido.objects.select_related('pedido', 'unidad_fisica'), pk=pk
    )
    pedido = detalle.pedido
    unidad = detalle.unidad_fisica

    if request.method != 'POST':
        return redirect('ventas:pedido_detail', pk=pedido.pk)

    if not unidad:
        messages.error(request, 'Este ítem no tiene unidad física asociada.')
        return redirect('ventas:pedido_detail', pk=pedido.pk)

    if unidad.estado_produccion != 'PENDIENTE':
        messages.error(
            request,
            f'La unidad está en estado "{unidad.get_estado_produccion_display()}", '
            f'solo se pueden enviar a corte unidades Pendientes.'
        )
        return redirect('ventas:pedido_detail', pk=pedido.pk)

    taller_corte_id = request.POST.get('taller_corte_id', '').strip()

    if not taller_corte_id:
        messages.error(request, 'Seleccioná un taller de corte.')
        return redirect('ventas:pedido_detail', pk=pedido.pk)

    try:
        taller_corte = Taller.objects.get(
            pk=int(taller_corte_id), tipo__in=['CORTE', 'AMBOS']
        )
    except (Taller.DoesNotExist, ValueError):
        messages.error(request, 'Taller de corte no válido.')
        return redirect('ventas:pedido_detail', pk=pedido.pk)

    with transaction.atomic():
        antes_unidad = snapshot(unidad)

        # Asignar taller de corte y avanzar a CORTE
        unidad.taller_corte = taller_corte
        if taller_corte.precio_estandar_corte:
            unidad.costo_corte_real = taller_corte.precio_estandar_corte
        unidad.avanzar_estado('CORTE')
        unidad.save()
        audit_editar(request, unidad, antes_unidad)

        # Asegurar que el pedido esté en "En Producción"
        estado_nombre = pedido.estado_logistico.nombre if pedido.estado_logistico else ''
        if estado_nombre != 'En Producción':
            antes_pedido = snapshot(pedido)
            estado_prod, _ = EstadoPedido.objects.get_or_create(
                nombre='En Producción',
                defaults=ESTADO_DEFAULTS['En Producción'],
            )
            pedido.estado_logistico = estado_prod
            pedido.save(update_fields=['estado_logistico'])
            audit_editar(request, pedido, antes_pedido)

    messages.success(
        request,
        f'Unidad #{unidad.pk} enviada a corte en {taller_corte.nombre}.'
    )
    return redirect('ventas:pedido_detail', pk=pedido.pk)


@login_required
@permiso_required('ventas.ver')
def unidad_historial(request, pk):
    """Historial completo de una UnidadFisica: producción, pedidos, movimientos."""
    qs = UnidadFisica.all_objects.select_related('modelo', 'taller_corte', 'taller_confeccion', 'deposito', 'pedido')
    unidad = qs.filter(pk=pk).first()
    if unidad is None:
        messages.error(
            request,
            f'No existe la unidad #{pk} (puede haber sido borrada por completo de la base).',
        )
        return redirect('ventas:dashboard')
    if request.method == 'POST' and request.POST.get('guardar_notas_produccion'):
        if not tiene_permiso(request.user, 'ventas.editar'):
            messages.error(request, 'No tenés permisos para editar notas de producción.')
            return redirect('ventas:unidad_historial', pk=pk)
        unidad.notas_produccion = (request.POST.get('notas_produccion') or '').strip()
        unidad.save(update_fields=['notas_produccion'])
        messages.success(request, 'Notas de producción guardadas.')
        return redirect('ventas:unidad_historial', pk=pk)
    # Historial de cambios (django-simple-history)
    historial = unidad.history.all().order_by('-history_date')[:50]
    # Pedidos donde esta unidad participó (activos + soft-deleted)
    detalles_pedido = DetallePedido.all_objects.filter(
        unidad_fisica=unidad
    ).select_related('pedido__canal', 'pedido__estado_logistico', 'pedido__cliente').order_by('-pedido__fecha_creacion')
    return render(request, 'ventas/unidad_historial.html', {
        'unidad': unidad,
        'historial': historial,
        'detalles_pedido': detalles_pedido,
    })


@login_required
@permiso_required('ventas.exportar')
def pedido_export(request):
    pedidos = Pedido.objects.select_related('canal', 'estado_logistico', 'cliente').annotate(
        num_items=Count('items')
    )
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="pedidos.csv"'
    response.write('\ufeff')
    writer = csv.writer(response, delimiter=';')
    writer.writerow(['#', 'Canal', 'Estado', 'Cliente', 'Items', 'Monto Total', 'Fecha', 'Notas'])
    for p in pedidos:
        writer.writerow([
            p.pk, p.canal.nombre, p.estado_logistico.nombre,
            str(p.cliente) if p.cliente else '', p.num_items,
            p.monto_total, p.fecha_creacion.strftime('%d/%m/%Y %H:%M'), p.notas,
        ])
    return response


# ─── Papelera ventas ──────────────────────────────────────────
@login_required
@permiso_required('auditoria.ver')
def papelera(request):
    clientes = Cliente.all_objects.filter(is_deleted=True)
    canales = CanalVenta.all_objects.filter(is_deleted=True)
    estados = EstadoPedido.all_objects.filter(is_deleted=True)
    pedidos = Pedido.all_objects.filter(is_deleted=True).select_related('canal', 'estado_logistico', 'cliente')
    return render(request, 'ventas/papelera.html', {
        'clientes': clientes,
        'canales': canales,
        'estados': estados,
        'pedidos': pedidos,
    })


@login_required
@permiso_required('auditoria.ver')
def restore_item(request, modelo_nombre, pk):
    model_map = {
        'cliente': Cliente,
        'canal': CanalVenta,
        'estado': EstadoPedido,
        'pedido': Pedido,
    }
    model_class = model_map.get(modelo_nombre)
    if not model_class:
        messages.error(request, 'Tipo de objeto no válido.')
        return redirect('ventas:papelera')
    obj = get_object_or_404(model_class.all_objects, pk=pk, is_deleted=True)
    if request.method == 'POST':
        obj.restore(user=request.user)
        messages.success(request, f'{obj} restaurado correctamente.')
        return redirect('ventas:papelera')
    return render(request, 'ventas/confirm_restore.html', {'objeto': obj, 'tipo': modelo_nombre.title()})


@login_required
@permiso_required('auditoria.ver')
def object_history(request, modelo_nombre, pk):
    model_map = {
        'cliente': Cliente,
        'canal': CanalVenta,
        'estado': EstadoPedido,
        'pedido': Pedido,
        'detalle': DetallePedido,
    }
    model_class = model_map.get(modelo_nombre)
    if not model_class:
        messages.error(request, 'Tipo de objeto no válido.')
        return redirect('ventas:dashboard')
    obj = get_object_or_404(model_class.all_objects, pk=pk)
    history_records = list(obj.history.all()[:100])

    history_with_diffs = []
    prev_record = None
    for record in reversed(history_records):
        changes = []
        if prev_record:
            try:
                delta = record.diff_against(prev_record)
                changes = [
                    {'field': c.field, 'old': c.old, 'new': c.new}
                    for c in delta.changes
                ]
            except Exception:
                pass
        history_with_diffs.append({
            'record': record,
            'changes': changes,
        })
        prev_record = record
    history_with_diffs.reverse()

    return render(request, 'ventas/object_history.html', {
        'objeto': obj,
        'tipo': modelo_nombre.title(),
        'history': history_with_diffs,
    })


def _check_internet():
    """Check if there's internet connectivity by attempting to reach a reliable host."""
    hosts = [('1.1.1.1', 443), ('8.8.8.8', 53)]
    for host, port in hosts:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(2)
            s.connect((host, port))
            s.close()
            return True
        except (socket.timeout, OSError):
            continue
    return False


# ─── Venta Rápida ────────────────────────────────────────────
@login_required
@permiso_required('ventas.crear')
def venta_rapida(request, modelo_pk=None):
    """Quick-sale form. Can be triggered from stock or opened directly.
    Blocks access if there's no internet connection."""
    # Block if no internet connection
    if not _check_internet():
        messages.error(
            request,
            'Sin conexión a Internet. Necesitás estar conectado para realizar una venta.',
        )
        if modelo_pk:
            return redirect('produccion:modelo_list')
        return redirect('ventas:dashboard')

    modelo = None
    stock_count = 0
    if modelo_pk:
        modelo = get_object_or_404(Modelo, pk=modelo_pk)
        # Para el chequeo "no hay stock" alcanza con .exists() en GET; sólo contamos
        # si llegamos a un POST (donde podríamos necesitar el número exacto).
        from produccion.models import q_stock_disponible_local
        stock_qs = modelo.unidades.filter(q_stock_disponible_local())
        if request.method == 'GET':
            if not stock_qs.exists():
                messages.error(request, f'No hay stock disponible de {modelo}.')
                return redirect('produccion:modelo_list')
        else:
            stock_count = stock_qs.count()

    canales = list(CanalVenta.objects.filter(is_deleted=False))
    estados = list(EstadoPedido.objects.all())
    # Sólo necesitamos los campos usados en el <select>; evita traer notas,
    # historial, etc. que no se renderizan.
    clientes = list(
        Cliente.objects.filter(es_mayorista=True, is_deleted=False)
        .only('pk', 'nombre', 'telefono', 'email', 'direccion')
        .order_by('nombre')
    )

    # Detect "Local" canal for default selection (Python filter, no extra query)
    canal_local = next((c for c in canales if 'local' in c.nombre.lower()), None)
    
    # Get "Finalizado" estado for default when Local + no requiere_envio
    estado_finalizado = next((e for e in estados if e.nombre.lower() == 'finalizado'), None)

    # Modelos con stock disponible (para agregar items extra via JS).
    # Antes traíamos cada UnidadFisica en stock y agrupábamos en Python; ahora lo
    # resolvemos con un único GROUP BY a nivel SQL: 1 fila por modelo.
    from produccion.models import q_stock_disponible_local
    stock_rows = (
        UnidadFisica.objects.filter(q_stock_disponible_local())
        .values(
            'modelo_id',
            'modelo__nombre',
            'modelo__genero',
            'modelo__talle',
            'modelo__color',
            'modelo__precio_lista',
        )
        .annotate(stock_disponible=Count('id'))
    )
    modelos_con_stock = [
        {
            'pk': r['modelo_id'],
            'nombre': r['modelo__nombre'],
            'genero': r['modelo__genero'],
            'talle': r['modelo__talle'],
            'color': r['modelo__color'],
            'precio_lista': str(r['modelo__precio_lista']),
            'stock_disponible': r['stock_disponible'],
        }
        for r in stock_rows
    ]
    modelos_con_stock.sort(key=lambda x: (x['nombre'], Modelo.TALLES_STANDARD.index(x['talle']) if x['talle'] in Modelo.TALLES_STANDARD else 999, x['color']))

    # Todos los modelos (para "A Producir" — no requiere stock)
    # Cacheado 10 min: miles de filas, rara vez cambia.
    todos_modelos = cache.get('todos_modelos_list')
    if todos_modelos is None:
        todos_modelos = list(
            Modelo.objects.all().order_by('nombre', 'talle', 'color').values(
                'pk', 'nombre', 'talle', 'color', 'genero', 'precio_lista'
            )
        )
        for m in todos_modelos:
            m['precio_lista'] = str(m['precio_lista'])
        cache.set('todos_modelos_list', todos_modelos, 600)
    else:
        # Ensure precio_lista is always a string (cache may return Decimal)
        for m in todos_modelos:
            m['precio_lista'] = str(m['precio_lista'])

    # Build pricing matrix for JS: {canal_pk_str: {metodo_pago_pk_str: porcentaje_efectivo}}
    # Cacheado 10 min: rara vez cambia (solo al editar canales/metodos de pago).
    esquemas_cache_key = 'esquemas_precios_matriz'
    esquemas_precios = cache.get(esquemas_cache_key)
    if esquemas_precios is None:
        esquemas = EsquemaPrecioCanal.objects.filter(canal__in=canales, is_deleted=False).select_related('metodo_pago')
        esquemas_precios = {}
        for e in esquemas:
            canal_key = str(e.canal_id)
            if canal_key not in esquemas_precios:
                esquemas_precios[canal_key] = {}
            esquemas_precios[canal_key][str(e.metodo_pago_id)] = float(e.porcentaje_efectivo)
        cache.set(esquemas_cache_key, esquemas_precios, 600)

    # Build default metodo_pago map: {canal_pk_str: metodo_pago_pk_str}
    defaults_map = {}
    for c in canales:
        if c.metodo_pago_default_id:
            defaults_map[str(c.pk)] = c.metodo_pago_default_id

    # Build canal pills data for the new button-style selector
    canales_pills = []
    for c in canales:
        modo = canal_modo_cliente(c.nombre)
        pct_default = 0
        canal_esquemas = esquemas_precios.get(str(c.pk), {})
        if c.metodo_pago_default_id:
            pct_default = int(canal_esquemas.get(str(c.metodo_pago_default_id), 0))
        elif canal_esquemas:
            pct_default = int(next(iter(canal_esquemas.values()), 0))
        canales_pills.append({
            'pk': c.pk,
            'nombre': c.nombre,
            'color': c.color,
            'modo': modo,
            'porcentaje_default': pct_default,
        })

    metodos_pago = [{'pk': m.pk, 'nombre': m.nombre} for m in _metodos_pago_cached()]

    prefill_fields = {}
    prefill_canal_pk = None
    has_venta_prefill = False
    prefill_source = ''
    prefill_source_label = ''
    prefill_external_id = ''
    prefill_reference_items: list[dict] = []
    prefill_reference_items_json = '[]'

    if request.method == 'GET':
        if request.GET.get('limpiar_prefill') == '1':
            request.session.pop('venta_rapida_prefill', None)
        elif modelo_pk:
            request.session.pop('venta_rapida_prefill', None)
        else:
            # Leer sin pop para que no se pierda al recargar la página o al navegar
            raw = request.session.get('venta_rapida_prefill')
            if raw:
                from ventas.external_import_services import _resolve_canal_mercadolibre, _resolve_canal_web

                src = (raw.get('source') or '').strip()
                prefill_source = src
                cw = _resolve_canal_mercadolibre() if src == 'mercadolibre' else _resolve_canal_web()
                prefill_canal_pk = cw.pk if cw else None
                prefill_source_label = 'Mercado Libre' if src == 'mercadolibre' else 'WooCommerce'
                prefill_external_id = str(raw.get('external_id') or '')
                prefill_fields = {
                    'nombre_cliente_rapido': raw.get('nombre_cliente_rapido') or '',
                    'telefono_cliente': raw.get('telefono_cliente') or '',
                    'email_cliente': raw.get('email_cliente') or '',
                    'direccion_cliente': raw.get('direccion_cliente') or '',
                    'localidad_cliente': raw.get('localidad_cliente') or '',
                    'dni_cuit_cuil': raw.get('dni_cuit_cuil') or '',
                    'notas': raw.get('notas') or '',
                    'requiere_envio': bool(raw.get('requiere_envio')),
                }
                has_venta_prefill = True
                for it in raw.get('items') or []:
                    modelo_ref = None
                    mpk = it.get('modelo_pk')
                    if mpk:
                        modelo_ref = Modelo.objects.filter(pk=int(mpk), is_deleted=False).first()
                    sku = (it.get('sku') or '').strip() if src == 'woocommerce' else ''
                    ml_id = (it.get('ml_item_id') or '').strip() if src == 'mercadolibre' else ''
                    if modelo_ref:
                        label = f'{modelo_ref.nombre} · {modelo_ref.talle} · {modelo_ref.color}'
                    elif sku:
                        label = f'SKU {sku} (sin modelo vinculado)'
                    elif ml_id:
                        label = f'ML {ml_id} (sin mapeo)'
                    else:
                        label = '—'
                    prefill_reference_items.append({
                        'label': label,
                        'cantidad': int(it.get('cantidad') or 1),
                        'precio': str(it.get('precio') or '0'),
                        'matched': bool(modelo_ref),
                    })
                # JSON para JS: datos enriquecidos del prefill (pre-selección en cascada)
                prefill_reference_items_json = json.dumps([
                    {
                        'label': (lambda it: (
                            f'{m.nombre} · {m.talle} · {m.color}' if (mpk := it.get('modelo_pk')) and (
                                m := Modelo.objects.filter(pk=int(mpk), is_deleted=False).first()
                            ) else (it.get('sku') or it.get('ml_item_id') or '—')
                        ))(it),
                        'cantidad': int(it.get('cantidad') or 1),
                        'precio': str(it.get('precio') or '0'),
                        'matched': bool(it.get('modelo_pk')),
                        'modelo_pk': it.get('modelo_pk'),
                        'modelo_nombre': it.get('modelo_nombre'),
                        'modelo_talle': it.get('modelo_talle'),
                        'modelo_color': it.get('modelo_color'),
                        'modelo_genero': it.get('modelo_genero'),
                        'stock_disponible': int(it.get('stock_disponible') or 0),
                    }
                    for it in raw.get('items') or []
                ], cls=DjangoJSONEncoder)
                has_venta_prefill = True
                if not prefill_reference_items:
                    messages.warning(
                        request,
                        f'Importación {prefill_source_label} #{prefill_external_id} sin líneas de producto.',
                    )

    if request.method == 'POST':
        canal_id = request.POST.get('canal')
        cliente_id = request.POST.get('cliente_id')
        nombre_comprador = request.POST.get('nombre_comprador', '').strip()
        nombre_cliente_rapido = request.POST.get('nombre_cliente_rapido', '').strip()
        dni_cuit_cuil = request.POST.get('dni_cuit_cuil', '').strip()
        # Método de pago / moneda a nivel pedido: primera línea del POST (compat. reportes/remito)
        metodo_pago, moneda_pago = _resolve_metodo_moneda_from_post(
            request.POST.get('items[0][metodo_pago]', '')
            or request.POST.get('custom[0][metodo_pago]', '')
            or request.POST.get('producir[0][metodo_pago]', ''),
            request.POST.get('items[0][moneda]', '')
            or request.POST.get('custom[0][moneda]', '')
            or request.POST.get('producir[0][moneda]', '')
            or 'ARS',
        )
        notas = request.POST.get('notas', '').strip()
        requiere_envio = request.POST.get('requiere_envio') == 'on'
        # Costo de envío inicial (opcional); si viene en el form, se guarda en el
        # primer MovimientoEnvio ('ENVIAR'). El template lo usa para el total
        # estimado, pero antes no lo persistíamos.
        costo_envio_str = (request.POST.get('costo_envio') or '').strip().replace(' ', '').replace('.', '').replace(',', '.')
        try:
            costo_envio_inicial = Decimal(costo_envio_str) if costo_envio_str else Decimal('0')
        except InvalidOperation:
            costo_envio_inicial = Decimal('0')

        def _redirect_back():
            if modelo_pk:
                return redirect('ventas:venta_rapida_modelo', modelo_pk=modelo_pk)
            return redirect('ventas:venta_rapida')

        if not canal_id:
            messages.error(request, 'Seleccioná un canal de venta.')
            return _redirect_back()

        canal = get_object_or_404(CanalVenta, pk=canal_id)

        modo_canal = canal_modo_cliente(canal.nombre)

        telefono_cli = request.POST.get('telefono_cliente', '').strip()
        email_cli = request.POST.get('email_cliente', '').strip()
        direccion_cli = request.POST.get('direccion_cliente', '').strip()
        localidad_cli = request.POST.get('localidad_cliente', '').strip()
        # Envío (tel_envio / email_envio / dir_envio / localidad_envio) tiene prioridad sobre el bloque cliente.
        telefono = (
            request.POST.get('telefono_envio', '').strip()
            or request.POST.get('tel_envio', '').strip()
            or telefono_cli
        )
        email_envio = (
            request.POST.get('email_envio', '').strip()
            or email_cli
        )
        direccion = (
            request.POST.get('direccion_envio', '').strip()
            or request.POST.get('dir_envio', '').strip()
            or direccion_cli
        )
        localidad = (
            request.POST.get('localidad_envio', '').strip()
            or localidad_cli
        )

        # Estado logístico
        estado = None
        if requiere_envio:
            # Con envío → estado "Proceso de Envío"
            estado, _ = EstadoPedido.objects.get_or_create(nombre='Proceso de Envío')
        else:
            # Sin envío → estado "Finalizado"
            estado, _ = EstadoPedido.objects.get_or_create(nombre='Finalizado')
        if not estado:
            messages.error(request, 'No hay estados de pedido configurados. Creá uno primero.')
            return _redirect_back()

        # Resolver cliente según canal (Uruguay → cliente fijo; Mayorista → POST; otro → sin FK)
        cliente = None
        if modo_canal == 'uruguay':
            cliente = cliente_mayorista_uruguay()
        elif modo_canal == 'mayorista' and cliente_id:
            try:
                cliente = Cliente.objects.get(pk=cliente_id, es_mayorista=True, is_deleted=False)
            except Cliente.DoesNotExist:
                pass

        # Si no hay nombre comprador pero hay nombre rápido (compat.), usa ese nombre
        if not nombre_comprador and nombre_cliente_rapido:
            nombre_comprador = nombre_cliente_rapido

        # Recoger items del POST
        items_data = []
        i = 0
        while f'items[{i}][modelo_pk]' in request.POST:
            item_modelo_pk = request.POST.get(f'items[{i}][modelo_pk]')
            item_precio = request.POST.get(f'items[{i}][precio]', '0')
            item_cantidad = request.POST.get(f'items[{i}][cantidad]', '1')
            item_metodo = request.POST.get(f'items[{i}][metodo_pago]', '')
            item_moneda = request.POST.get(f'items[{i}][moneda]', 'ARS')
            if item_modelo_pk and item_precio:
                try:
                    items_data.append({
                        'modelo_pk': int(item_modelo_pk),
                        'precio': Decimal(item_precio),
                        'cantidad': int(item_cantidad),
                        'metodo_pago': item_metodo,
                        'moneda': item_moneda,
                    })
                except (ValueError, InvalidOperation):
                    pass
            i += 1

        # Recoger items personalizados (sin modelo)
        custom_items = []
        j = 0
        while f'custom[{j}][descripcion]' in request.POST:
            desc = request.POST.get(f'custom[{j}][descripcion]', '').strip()
            c_precio = request.POST.get(f'custom[{j}][precio]', '0')
            c_cantidad = request.POST.get(f'custom[{j}][cantidad]', '1')
            c_metodo = request.POST.get(f'custom[{j}][metodo_pago]', '')
            c_moneda = request.POST.get(f'custom[{j}][moneda]', 'ARS')
            c_notas = request.POST.get(f'custom[{j}][notas]', '').strip()
            if desc and c_precio:
                try:
                    custom_items.append({
                        'descripcion': desc,
                        'precio': Decimal(c_precio),
                        'cantidad': int(c_cantidad),
                        'metodo_pago': c_metodo,
                        'moneda': c_moneda,
                        'notas': c_notas,
                    })
                except (ValueError, InvalidOperation):
                    pass
            j += 1

        # Recoger items a producir (crear UnidadFisica nueva)
        producir_items = []
        k = 0
        while f'producir[{k}][modelo_pk]' in request.POST:
            p_modelo_pk = request.POST.get(f'producir[{k}][modelo_pk]', '').strip()
            p_ref_modelo_pk = request.POST.get(f'producir[{k}][ref_modelo_pk]', '').strip()
            p_talle_override = request.POST.get(f'producir[{k}][talle_override]', '').strip()
            p_precio = request.POST.get(f'producir[{k}][precio]', '0')
            p_cantidad = request.POST.get(f'producir[{k}][cantidad]', '1')
            p_notas = request.POST.get(f'producir[{k}][notas]', '').strip()
            p_metodo = request.POST.get(f'producir[{k}][metodo_pago]', '')
            p_moneda = request.POST.get(f'producir[{k}][moneda]', 'ARS')
            if (p_modelo_pk or p_ref_modelo_pk) and p_precio:
                try:
                    producir_items.append({
                        'modelo_pk': int(p_modelo_pk) if p_modelo_pk else None,
                        'ref_modelo_pk': int(p_ref_modelo_pk) if p_ref_modelo_pk else None,
                        'talle_override': p_talle_override or None,
                        'precio': Decimal(p_precio),
                        'cantidad': int(p_cantidad),
                        'notas': p_notas,
                        'metodo_pago': p_metodo,
                        'moneda': p_moneda,
                    })
                except (ValueError, InvalidOperation):
                    pass
            k += 1

        # Recoger items de arreglo (cliente trae, va directo a confección)
        arreglo_items = []
        a = 0
        while f'arreglo[{a}][descripcion]' in request.POST:
            a_desc = request.POST.get(f'arreglo[{a}][descripcion]', '').strip()
            a_precio = request.POST.get(f'arreglo[{a}][precio]', '0')
            a_cantidad = request.POST.get(f'arreglo[{a}][cantidad]', '1')
            a_metodo = request.POST.get(f'arreglo[{a}][metodo_pago]', '')
            a_moneda = request.POST.get(f'arreglo[{a}][moneda]', 'ARS')
            a_taller_id = request.POST.get(f'arreglo[{a}][taller_confeccion_id]', '').strip()
            a_notas = request.POST.get(f'arreglo[{a}][notas]', '').strip()
            if a_desc and a_precio:
                try:
                    arreglo_items.append({
                        'descripcion': a_desc,
                        'precio': Decimal(a_precio),
                        'cantidad': int(a_cantidad),
                        'metodo_pago': a_metodo,
                        'moneda': a_moneda,
                        'taller_confeccion_id': int(a_taller_id) if a_taller_id else None,
                        'notas': a_notas,
                    })
                except (ValueError, InvalidOperation):
                    pass
            a += 1

        # Seña
        monto_sena_str = request.POST.get('monto_sena', '').strip()
        sena_especificada = False
        if monto_sena_str:
            try:
                monto_sena = Decimal(monto_sena_str)
                sena_especificada = True
            except InvalidOperation:
                monto_sena = Decimal('0')
        else:
            monto_sena = Decimal('0')
        moneda_sena = (request.POST.get('moneda_sena', 'ARS') or 'ARS').strip().upper()
        if moneda_sena not in ('ARS', 'USD'):
            moneda_sena = 'ARS'

        if not items_data and not custom_items and not producir_items and not arreglo_items:
            messages.error(request, 'Agregá al menos un item al pedido.')
            return _redirect_back()

        # Pre-fetch all needed models in a single query
        modelo_pks = [item['modelo_pk'] for item in items_data]
        producir_modelo_pks = [item['modelo_pk'] for item in producir_items if item['modelo_pk']]
        producir_ref_pks = [item['ref_modelo_pk'] for item in producir_items if item['ref_modelo_pk']]
        all_modelo_pks = list(set(modelo_pks + producir_modelo_pks + producir_ref_pks))
        modelos_bulk = Modelo.objects.in_bulk(all_modelo_pks)

        # Batch stock check — one query for all models instead of N individual counts
        from produccion.models import q_stock_disponible_local
        stock_disponible = dict(
            UnidadFisica.objects.filter(q_stock_disponible_local())
            .filter(modelo_id__in=modelo_pks)
            .values('modelo_id')
            .annotate(cnt=Count('id'))
            .values_list('modelo_id', 'cnt')
        )

        # Pre-validate stock availability before creating anything (sumar cantidades
        # por modelo_pk: varias líneas con el mismo SKU compiten por el mismo stock)
        qty_pedida_por_modelo = {}
        for item in items_data:
            pk = item['modelo_pk']
            qty_pedida_por_modelo[pk] = qty_pedida_por_modelo.get(pk, 0) + item['cantidad']

        stock_errors = []
        for modelo_pk, need_qty in qty_pedida_por_modelo.items():
            item_modelo = modelos_bulk.get(modelo_pk)
            if not item_modelo:
                stock_errors.append(f'Modelo #{modelo_pk} no existe.')
                continue
            available = stock_disponible.get(modelo_pk, 0)
            if available < need_qty:
                stock_errors.append(
                    f'{item_modelo.nombre} · {item_modelo.talle} · {item_modelo.color}: '
                    f'en total pedís {need_qty} unidad(es) y hay {available} en stock '
                    f'(varias líneas con el mismo modelo suman cantidad).'
                )

        if stock_errors:
            messages.error(
                request,
                'No se puede confirmar la venta por falta de stock. '
                + 'Revisá los ítems marcados y las cantidades; '
                + 'Detalle: '
                + ' · '.join(stock_errors),
            )
            return _redirect_back()

        # Validate producir models exist
        for item in producir_items:
            if item['modelo_pk'] and item['modelo_pk'] not in modelos_bulk:
                messages.error(request, f'Modelo #{item["modelo_pk"]} no existe.')
                return _redirect_back()
            if item['ref_modelo_pk'] and item['ref_modelo_pk'] not in modelos_bulk:
                messages.error(request, f'Modelo de referencia #{item["ref_modelo_pk"]} no existe.')
                return _redirect_back()
            if not item['modelo_pk'] and not item['ref_modelo_pk']:
                messages.error(request, 'Seleccioná un modelo para el item a producir.')
                return _redirect_back()

        # Determinar si requiere envío
        envio_requerido = requiere_envio

        # Si hay items a producir o personalizados, el estado es "En Producción"
        tiene_produccion = len(producir_items) > 0 or len(custom_items) > 0 or len(arreglo_items) > 0
        if tiene_produccion:
            estado, _ = EstadoPedido.objects.get_or_create(nombre='En Producción')

        # Crear Pedido (atomic: si algo falla, se revierte todo)
        _stock_error = None
        with transaction.atomic():
            pedido = Pedido.objects.create(
                canal=canal,
                estado_logistico=estado,
                cliente=cliente,
                nombre_comprador=nombre_comprador,
                dni_cuit_cuil=dni_cuit_cuil,
                metodo_pago=metodo_pago,
                moneda_pago=moneda_pago,
                monto_sena=monto_sena,
                moneda_sena=moneda_sena,
                telefono_envio=telefono,
                email_envio=email_envio,
                direccion_envio=direccion,
                localidad_envio=localidad,
                notas=notas,
                requiere_envio=envio_requerido,
                estado_envio='ENVIAR' if envio_requerido and not tiene_produccion else '',
            )
            audit_crear(request, pedido)

            # Si requiere envío, crear primer movimiento; conserva el costo
            # ingresado en el formulario (campo `costo_envio`) si vino con valor.
            if envio_requerido:
                MovimientoEnvio.objects.create(
                    pedido=pedido,
                    estado='ENVIAR',
                    costo=costo_envio_inicial,
                    registrado_por=request.user,
                )

            # Crear DetallePedidos
            for item in items_data:
                if _stock_error:
                    break
                item_modelo = modelos_bulk[item['modelo_pk']]
                for _ in range(item['cantidad']):
                    unidad = item_modelo.unidades.filter(q_stock_disponible_local()).first()
                    if not unidad:
                        _stock_error = f'No hay unidades disponibles de {item_modelo.nombre} {item_modelo.talle} {item_modelo.color}'
                        transaction.set_rollback(True)
                        break
                    
                    # Hard-delete cualquier DetallePedido anterior para esta unidad
                    # (soft-delete no funciona con UNIQUE constraint en SQLite; el historial se preserva en simple_history)
                    DetallePedido.all_objects.filter(unidad_fisica=unidad).delete()
                    
                    mp_item, mon_item = _resolve_metodo_moneda_from_post(item['metodo_pago'], item['moneda'])
                    detalle = DetallePedido.objects.create(
                        pedido=pedido,
                        unidad_fisica=unidad,
                        precio_final_cobrado=item['precio'],
                        estado_previo=unidad.estado_produccion,
                        metodo_pago=mp_item,
                        moneda_pago=mon_item,
                    )
                    # Para clientes mayoristas: reservar en su depósito; no marcar VENDIDO aún
                    if pedido.cliente and pedido.cliente.es_mayorista and pedido.cliente.deposito_id:
                        deposito_mayorista = pedido.cliente.deposito
                        if unidad.deposito_id != deposito_mayorista.pk:
                            if unidad.deposito_id:
                                DepositoMovimiento.objects.create(
                                    deposito=unidad.deposito,
                                    unidad_fisica=unidad,
                                    tipo_movimiento='SALIDA',
                                    usuario=request.user,
                                    notas=f'Transferido a depósito de {pedido.cliente.nombre}',
                                )
                            unidad.deposito = deposito_mayorista
                            DepositoMovimiento.objects.create(
                                deposito=deposito_mayorista,
                                unidad_fisica=unidad,
                                tipo_movimiento='ENTRADA',
                                usuario=request.user,
                                notas=f'Reservado para Pedido #{pedido.pk}',
                            )
                        unidad.pedido = pedido
                        unidad.save()
                    else:
                        # Venta directa: marcar como vendido
                        unidad.estado_produccion = 'VENDIDO'
                        unidad.pedido = pedido
                        unidad.fecha_vendido = timezone.now()
                        if unidad.deposito_id:
                            DepositoMovimiento.objects.create(
                                deposito=unidad.deposito,
                                unidad_fisica=unidad,
                                tipo_movimiento='SALIDA',
                                usuario=request.user,
                                notas='Venta directa desde depósito',
                            )
                            unidad.deposito = None
                        unidad.save()
                    audit_crear(request, detalle)

            # Crear items personalizados (unidad física personalizada a producir)
            for citem in custom_items:
                mp_c, mon_c = _resolve_metodo_moneda_from_post(citem['metodo_pago'], citem['moneda'])
                for _ in range(citem['cantidad']):
                    unidad = UnidadFisica.objects.create(
                        modelo=None,
                        es_personalizada=True,
                        notas_medidas=citem['descripcion'],
                        notas_produccion=citem.get('notas', ''),
                        estado_produccion='PENDIENTE',
                        pedido=pedido,
                    )
                    detalle = DetallePedido.objects.create(
                        pedido=pedido,
                        unidad_fisica=unidad,
                        descripcion=citem['descripcion'],
                        precio_final_cobrado=citem['precio'],
                        estado_previo='PENDIENTE',
                        metodo_pago=mp_c,
                        moneda_pago=mon_c,
                    )
                    audit_crear(request, unidad)
                    audit_crear(request, detalle)

            # Crear items a producir (nuevas UnidadFisica en PENDIENTE)
            for pitem in producir_items:
                mp_p, mon_p = _resolve_metodo_moneda_from_post(pitem['metodo_pago'], pitem['moneda'])
                if pitem['modelo_pk']:
                    p_modelo = modelos_bulk[pitem['modelo_pk']]
                else:
                    # Talle no existía: crear el Modelo basándose en el modelo de referencia
                    ref = modelos_bulk[pitem['ref_modelo_pk']]
                    p_modelo, _ = Modelo.objects.get_or_create(
                        nombre=ref.nombre,
                        talle=pitem['talle_override'],
                        color=ref.color,
                        defaults={
                            'genero': ref.genero,
                            'precio_lista': ref.precio_lista,
                            'taller_corte': ref.taller_corte,
                            'taller_confeccion': ref.taller_confeccion,
                        }
                    )
                for _ in range(pitem['cantidad']):
                    unidad = UnidadFisica.objects.create(
                        modelo=p_modelo,
                        estado_produccion='PENDIENTE',
                        pedido=pedido,
                        notas_produccion=pitem['notas'],
                    )
                    detalle = DetallePedido.objects.create(
                        pedido=pedido,
                        unidad_fisica=unidad,
                        precio_final_cobrado=pitem['precio'],
                        estado_previo='PENDIENTE',
                        metodo_pago=mp_p,
                        moneda_pago=mon_p,
                    )
                    audit_crear(request, unidad)
                    audit_crear(request, detalle)

            # Crear items de arreglo (cliente trae, directo a CONFECCION o STOCK si no hay taller)
            taller_ids = [item['taller_confeccion_id'] for item in arreglo_items if item['taller_confeccion_id']]
            talleres_arreglo = Taller.objects.in_bulk(taller_ids)
            for aitem in arreglo_items:
                mp_a, mon_a = _resolve_metodo_moneda_from_post(aitem['metodo_pago'], aitem['moneda'])
                taller_conf = talleres_arreglo.get(aitem['taller_confeccion_id']) if aitem['taller_confeccion_id'] else None
                if taller_conf:
                    estado = 'CONFECCION'
                    estado_previo = 'CONFECCION'
                else:
                    estado = 'PENDIENTE'
                    estado_previo = 'PENDIENTE'
                for _ in range(aitem['cantidad']):
                    unidad = UnidadFisica.objects.create(
                        modelo=None,
                        es_personalizada=True,
                        es_arreglo=True,
                        notas_medidas=aitem['descripcion'],
                        notas_produccion=aitem.get('notas', ''),
                        estado_produccion=estado,
                        taller_confeccion=taller_conf,
                        fecha_confeccion=timezone.now() if taller_conf else None,
                        pedido=pedido,
                    )
                    detalle = DetallePedido.objects.create(
                        pedido=pedido,
                        unidad_fisica=unidad,
                        descripcion=aitem['descripcion'],
                        precio_final_cobrado=aitem['precio'],
                        estado_previo=estado_previo,
                        tipo_item='ARREGLO',
                        metodo_pago=mp_a,
                        moneda_pago=mon_a,
                    )
                    audit_crear(request, unidad)
                    audit_crear(request, detalle)

            pedido.calcular_total()
            sincronizar_deposito_unidades_stock_pedido(pedido, request.user)

            # Si no se especificó seña, el pago fue realizado por completo. Registramos un PagoPedido.
            if not sena_especificada:
                if pedido.monto_total > 0:
                    pago_obj = PagoPedido.objects.create(
                        pedido=pedido,
                        monto=pedido.monto_total,
                        metodo_pago=pedido.metodo_pago,
                        moneda=pedido.moneda_pago or 'ARS',
                        notas='Pago completo al realizar pedido',
                        registrado_por=request.user,
                    )
                    audit_crear(request, pago_obj)

            # Guardar imágenes adjuntas (comprimidas a WebP)
            for f in request.FILES.getlist('imagenes'):
                try:
                    img = Image.open(f)
                    img = img.convert('RGB')
                    buf = io.BytesIO()
                    img.save(buf, format='WEBP', quality=82)
                    buf.seek(0)
                    nombre = f.name.rsplit('.', 1)[0] + '.webp'
                    imagen_obj = ImagenPedido(pedido=pedido)
                    imagen_obj.imagen.save(nombre, ContentFile(buf.read()), save=True)
                except Exception:
                    pass  # Skip invalid images silently

            # Vincular a WooCommerce / Mercado Libre si la venta provino de un prefill
            post_source = (request.POST.get('prefill_source') or '').strip()
            post_ext_id = (request.POST.get('prefill_external_id') or '').strip()
            if not post_source and not post_ext_id:
                # Fallback a la sesión por si no vino en el POST
                sess_raw = request.session.get('venta_rapida_prefill') or {}
                post_source = (sess_raw.get('source') or '').strip()
                post_ext_id = str(sess_raw.get('external_id') or '').strip()

            if post_source and post_ext_id:
                PedidoExternoVinculo.objects.get_or_create(
                    source=post_source,
                    external_id=post_ext_id,
                    defaults={'pedido': pedido},
                )
                request.session.pop('venta_rapida_prefill', None)
                if post_source == 'woocommerce':
                    cache.delete('woo_pending_count')
                elif post_source == 'mercadolibre':
                    cache.delete('ml_pending_count')

        if _stock_error:
            messages.error(request, _stock_error)
            return _redirect_back()

        msg_tipo = '¡Pedido de producción creado!' if tiene_produccion else '¡Venta registrada!'
        messages.success(
            request,
            f'{msg_tipo} Pedido #{pedido.pk} por ${pedido.monto_total}'
        )
        return redirect('ventas:pedido_detail', pk=pedido.pk)

    # ── GET ──
    canal_sel_pk = prefill_canal_pk or (canal_local.pk if canal_local else None)
    canal_inicial_nombre = ''
    if canal_sel_pk is not None:
        canal_inicial_nombre = next((c.nombre for c in canales if c.pk == canal_sel_pk), '')

    cu_vr = cliente_mayorista_uruguay()

    talleres_conf = list(
        Taller.objects.filter(tipo__in=['CONFECCION', 'AMBOS']).order_by('nombre')
    )

    return render(request, 'ventas/venta_rapida.html', {
        'modelo': modelo,
        'stock_count': stock_count,
        'canales': canales,
        'estados': estados,
        'clientes': clientes,
        'canal_local_pk': canal_local.pk if canal_local else '',
        'estado_finalizado_pk': estado_finalizado.pk if estado_finalizado else '',
        'modelos_con_stock_json': json.dumps(modelos_con_stock, cls=DjangoJSONEncoder),
        'todos_modelos_json': json.dumps(todos_modelos, cls=DjangoJSONEncoder),
        'esquemas_precios_json': json.dumps(esquemas_precios, cls=DjangoJSONEncoder),
        'metodos_pago_json': json.dumps(metodos_pago, cls=DjangoJSONEncoder),
        'metodos_pago': _metodos_pago_cached(),
        'defaults_map_json': json.dumps(defaults_map, cls=DjangoJSONEncoder),
        'costo_envio_predeterminado': 0,  # Costo de envío por defecto
        'prefill_fields': prefill_fields,
        'prefill_canal_pk': prefill_canal_pk,
        'has_venta_prefill': has_venta_prefill,
        'prefill_source': prefill_source,
        'prefill_source_label': prefill_source_label,
        'prefill_external_id': prefill_external_id,
        'prefill_reference_items': prefill_reference_items,
        'prefill_reference_items_json': prefill_reference_items_json,
        'canal_modo_inicial': canal_modo_cliente(canal_inicial_nombre),
        'cliente_uruguay_pk': cu_vr.pk if cu_vr else '',
        'talleres_confeccion': talleres_conf,
        'talleres_confeccion_json': json.dumps(
            [{'pk': t.pk, 'nombre': t.nombre} for t in talleres_conf],
            cls=DjangoJSONEncoder,
        ),
        'canales_pills_json': json.dumps(canales_pills, cls=DjangoJSONEncoder),
        'canal_seleccionado_pk': canal_sel_pk,
    })


# ─── Pedidos en Producción ───────────────────────────────────
@login_required
@permiso_required('ventas.ver')
def pedidos_produccion(request):
    """Lista pedidos que tienen unidades en producción."""
    from collections import defaultdict
    from produccion.models import UnidadFisica

    estado_filter = request.GET.get('estado', 'procesando').strip()  # Default: 'procesando'
    cliente_filter = request.GET.get('cliente', '').strip()

    # 1. Agrupación rápida en memoria de todas las unidades asociadas a pedidos (valores mínimos)
    units_by_pid = defaultdict(list)
    for u in UnidadFisica.objects.filter(pedido__isnull=False, is_deleted=False).values(
        'id', 'pedido_id', 'estado_produccion', 'es_arreglo'
    ):
        units_by_pid[u['pedido_id']].append(u)

    badge_counts = {'procesando': 0, 'corte': 0, 'confeccion': 0, 'stock': 0, 'completado': 0}
    pids_by_state = {
        'procesando': set(),
        'corte': set(),
        'confeccion': set(),
        'stock': set(),
        'completado': set(),
    }

    for pid, ulist in units_by_pid.items():
        total_u = len(ulist)
        terminadas = sum(
            1 for u in ulist
            if u['estado_produccion'] == 'VENDIDO' or (u['estado_produccion'] == 'STOCK' and not u['es_arreglo'])
        )
        progreso = round(terminadas / total_u * 100) if total_u else 0
        has_corte = any(u['estado_produccion'] in ('CORTE', 'CORTE_LISTO') for u in ulist)
        has_confeccion = any(u['estado_produccion'] == 'CONFECCION' for u in ulist)
        has_stock = any(u['estado_produccion'] == 'STOCK' for u in ulist)
        is_comp = progreso == 100
        is_proc = (has_corte or has_confeccion or has_stock) and not is_comp

        if is_proc:
            badge_counts['procesando'] += 1
            pids_by_state['procesando'].add(pid)
        if has_corte:
            badge_counts['corte'] += 1
            pids_by_state['corte'].add(pid)
        if has_confeccion:
            badge_counts['confeccion'] += 1
            pids_by_state['confeccion'].add(pid)
        if has_stock:
            badge_counts['stock'] += 1
            pids_by_state['stock'].add(pid)
        if is_comp:
            badge_counts['completado'] += 1
            pids_by_state['completado'].add(pid)

    # 2. Filtrar solo los pedidos relevantes según el filtro de estado actual
    if estado_filter == 'todos':
        target_pids = set(units_by_pid.keys())
    elif estado_filter in pids_by_state:
        target_pids = pids_by_state[estado_filter]
    else:
        target_pids = pids_by_state['procesando']

    pedidos_qs = Pedido.objects.filter(id__in=target_pids)
    if cliente_filter:
        pedidos_qs = pedidos_qs.filter(cliente_id=cliente_filter)

    pedidos = list(
        pedidos_qs.select_related(
            'canal', 'estado_logistico', 'cliente', 'metodo_pago'
        ).prefetch_related(
            'unidades_produccion__modelo',
            'unidades_produccion__taller_corte',
            'unidades_produccion__taller_confeccion',
            'imagenes',
        ).order_by('-fecha_creacion')
    )

    # 3. Mapear precios cobrados por unidad directamente desde DetallePedido (evita prefetch masivo de items)
    all_u_ids = [u.pk for p in pedidos for u in p.unidades_produccion.all() if not u.is_deleted]
    precios = dict(
        DetallePedido.objects.filter(unidad_fisica_id__in=all_u_ids, is_deleted=False)
        .values_list('unidad_fisica_id', 'precio_final_cobrado')
    )

    pedidos_data = []
    for p in pedidos:
        all_units = p.unidades_produccion.all()
        unidades = [u for u in all_units if not u.is_deleted]
        for u in unidades:
            u.precio_cobrado = precios.get(u.pk)

        total_unidades = len(unidades)
        estados_count = {}
        for u in unidades:
            label = u.get_estado_produccion_display()
            estados_count[label] = estados_count.get(label, 0) + 1

        def _es_terminada(u):
            if u.estado_produccion == 'VENDIDO':
                return True
            if u.estado_produccion == 'STOCK' and not u.es_arreglo:
                return True
            return False

        terminadas = sum(1 for u in unidades if _es_terminada(u))
        progreso = round(terminadas / total_unidades * 100) if total_unidades else 0

        primera_imagen = None
        imgs = list(p.imagenes.all())
        if imgs:
            primera_imagen = imgs[0].imagen.url

        pedidos_data.append({
            'pedido': p,
            'unidades': unidades,
            'total_unidades': total_unidades,
            'estados_count': estados_count,
            'terminadas': terminadas,
            'progreso': progreso,
            'primera_imagen': primera_imagen,
        })

    # 4. Clientes mayoristas — con cache de 60s
    clientes_mayoristas = cache.get('clientes_mayoristas_produccion_summary')
    if clientes_mayoristas is None:
        _pagos_sq = PagoPedido.objects.filter(
            pedido__cliente=OuterRef('pk'),
            pedido__is_deleted=False,
        ).order_by().values('pedido__cliente').annotate(s=Sum('monto')).values('s')
        clientes_mayoristas = list(
            Cliente.objects.filter(es_mayorista=True).annotate(
                num_pedidos=Count('pedido', filter=Q(pedido__is_deleted=False)),
                num_pendientes=Count(
                    'pedido',
                    filter=Q(pedido__is_deleted=False)
                    & ~Q(pedido__estado_logistico__nombre__in=['Finalizado', 'Cancelado'])
                ),
                total_monto=Coalesce(
                    Sum('pedido__monto_total', filter=Q(pedido__is_deleted=False)),
                    Decimal('0')
                ),
                total_sena_legacy=Coalesce(
                    Sum('pedido__monto_sena', filter=Q(pedido__is_deleted=False)),
                    Decimal('0')
                ),
                total_pagos_nuevos=Coalesce(
                    Subquery(_pagos_sq, output_field=DFDecimalField(max_digits=15, decimal_places=2)),
                    Decimal('0')
                ),
            )
        )
        for _c in clientes_mayoristas:
            _c.deuda_pendiente = _c.total_monto - _c.total_sena_legacy - _c.total_pagos_nuevos
        cache.set('clientes_mayoristas_produccion_summary', clientes_mayoristas, 60)

    # Conteo de pedidos activos en producción por mayorista (solo pedidos no terminados)
    active_pids = pids_by_state['procesando'] | pids_by_state['corte'] | pids_by_state['confeccion'] | pids_by_state['stock']
    clientes_con_produccion = {}
    if active_pids:
        for p in Pedido.objects.filter(
            id__in=active_pids, cliente__es_mayorista=True, is_deleted=False
        ).values('cliente_id').annotate(total=Count('id')):
            cid = p['cliente_id']
            if cid:
                clientes_con_produccion[cid] = p['total']

    for _c in clientes_mayoristas:
        _c.num_produccion = clientes_con_produccion.get(_c.pk, 0)

    return render(request, 'ventas/pedidos_produccion.html', {
        'pedidos_data': pedidos_data,
        'estado_filter': estado_filter,
        'cliente_filter': cliente_filter,
        'badge_counts': badge_counts,
        'clientes_mayoristas': clientes_mayoristas,
    })


# ─── Configuración de Costos de Envío ────────────────────────
@login_required
@permiso_required('envios.costos')
def costos_envio(request):
    """CRUD inline para costos estándar de cada tramo."""
    from .models import TRAMO_CHOICES
    if request.method == 'POST':
        for tramo_key, tramo_label in TRAMO_CHOICES:
            costo_val = request.POST.get(f'costo_{tramo_key}', '0')
            try:
                costo_decimal = Decimal(costo_val)
            except (ValueError, InvalidOperation):
                costo_decimal = Decimal('0')
            CostoTramoEnvio.objects.update_or_create(
                tramo=tramo_key,
                defaults={'costo_estandar': costo_decimal},
            )
        messages.success(request, 'Costos de envío actualizados.')
        return redirect('ventas:costos_envio')

    tramos = []
    for tramo_key, tramo_label in TRAMO_CHOICES:
        obj, _ = CostoTramoEnvio.objects.get_or_create(tramo=tramo_key)
        tramos.append({'key': tramo_key, 'label': tramo_label, 'costo': obj.costo_estandar})

    return render(request, 'ventas/costos_envio.html', {'tramos': tramos})


# ─── Avanzar estado de envío ──────────────────────────────────
@login_required
@permiso_required('envios.gestionar')
def envio_avanzar(request, pk):
    """Avanza el estado de envío de un pedido al siguiente paso."""
    pedido = get_object_or_404(Pedido, pk=pk)

    if request.method != 'POST':
        return redirect('ventas:pedido_detail', pk=pk)

    nuevo_estado = request.POST.get('nuevo_estado', '')
    costo_override = request.POST.get('costo', '').strip()
    notas = request.POST.get('notas', '').strip()
    numero_seguimiento = request.POST.get('numero_seguimiento', '').strip()

    # Validar transición
    estado_actual = pedido.estado_envio
    transiciones = TRANSICIONES_ENVIO.get(estado_actual, [])
    allow_start_change_without_envio = (not estado_actual) and (nuevo_estado == 'CAMBIO_ENVIAR')
    if (nuevo_estado not in transiciones) and (not allow_start_change_without_envio):
        messages.error(
            request,
            f'Transición no válida: {ESTADO_ENVIO_DICT.get(estado_actual, estado_actual)} → {ESTADO_ENVIO_DICT.get(nuevo_estado, nuevo_estado)}'
        )
        return redirect('ventas:pedido_detail', pk=pk)

    # Determinar tramo y costo
    tramo = ''
    costo = Decimal('0')
    if nuevo_estado == 'EN_CAMINO':
        tramo = 'ENVIO_INICIAL'
    elif nuevo_estado == 'ENVIO_KOUX':
        tramo = 'DEVOLUCION'
    elif nuevo_estado == 'CAMBIO_EN_CAMINO':
        tramo = 'CAMBIO'

    if tramo:
        costo_std = CostoTramoEnvio.objects.filter(tramo=tramo).values_list('costo_estandar', flat=True).first() or Decimal('0')
        costo = costo_std
    if costo_override:
        try:
            costo = Decimal(costo_override)
        except (ValueError, InvalidOperation):
            pass

    # Si llega a RECIBIDO_KOUX → devolver unidades a stock y soft-deletar detalles
    if nuevo_estado == 'RECIBIDO_KOUX':
        for detalle in pedido.items.select_related('unidad_fisica').all():
            unidad = detalle.unidad_fisica
            if unidad and unidad.estado_produccion == 'VENDIDO':
                antes_u = snapshot(unidad)
                unidad.estado_produccion = 'STOCK'
                unidad.fecha_vendido = None
                unidad.pedido = None      # Desvincular para que vuelva a stock disponible
                unidad.deposito = None    # Sacar de depósito reservado
                unidad.save()
                audit_editar(request, unidad, antes_u)
            # Soft-delete el detalle para liberar la unidad (previene IntegrityError futuro)
            antes_d = snapshot(detalle)
            detalle.is_deleted = True
            detalle.save(update_fields=['is_deleted'])
            audit_editar(request, detalle, antes_d)

    # Si llega a CAMBIO_ENVIAR → seleccionar unidad(es) de reemplazo
    if nuevo_estado == 'CAMBIO_ENVIAR':
        # ── Obtener los items a procesar ──
        item_ids = request.POST.getlist('item_id')
        if not item_ids:
            messages.error(request, 'No se recibieron items del pedido para procesar.')
            return _safe_redirect(request.POST.get('next', ''), ('ventas:pedido_detail', pk))

        cambios_realizados = 0
        lineas_cambio = []
        unidades_usadas = set()  # Para detectar duplicados

        # Cache de detalles activos para evitar N queries
        detalles_activos = {
            d.pk: d for d in pedido.items.select_related('unidad_fisica__modelo').all()
        }

        for detalle_pk_str in item_ids:
            try:
                detalle_pk = int(detalle_pk_str)
            except (ValueError, TypeError):
                continue

            detalle = detalles_activos.get(detalle_pk)
            if not detalle or detalle.is_deleted:
                continue

            reemplazo_id = request.POST.get(f'reemplazo_{detalle_pk}', '').strip()
            if not reemplazo_id:
                # Este item no se reemplaza → mantenerlo intacto
                continue

            # Validar y obtener unidad de reemplazo
            try:
                unidad_cambio = UnidadFisica.objects.get(pk=reemplazo_id)
            except UnidadFisica.DoesNotExist:
                messages.warning(request, f'Unidad de reemplazo #{reemplazo_id} no encontrada (item #{detalle_pk}).')
                continue

            if unidad_cambio.estado_produccion not in ('STOCK', 'PERSONALIZADA'):
                messages.warning(
                    request,
                    f'Unidad #{unidad_cambio.pk} no está disponible en stock (item #{detalle_pk}).'
                )
                continue

            if unidad_cambio.pk in unidades_usadas:
                messages.warning(
                    request,
                    f'Unidad #{unidad_cambio.pk} ya fue seleccionada para otro reemplazo (item #{detalle_pk}).'
                )
                continue

            unidades_usadas.add(unidad_cambio.pk)

            # ── Liberar unidad original (si existe) ──
            unidad_original = detalle.unidad_fisica
            if unidad_original and unidad_original.estado_produccion == 'VENDIDO':
                antes_u = snapshot(unidad_original)
                unidad_original.estado_produccion = 'STOCK'
                unidad_original.fecha_vendido = None
                unidad_original.pedido = None
                unidad_original.deposito = None
                unidad_original.save()
                audit_editar(request, unidad_original, antes_u)

            # ── Soft-delete el detalle original (preserva historial) ──
            antes_d = snapshot(detalle)
            detalle.is_deleted = True
            if hasattr(request, 'user') and request.user.is_authenticated:
                detalle._history_user = request.user
            detalle.save(update_fields=['is_deleted'])
            audit_editar(request, detalle, antes_d)

            # Registrar info de la unidad original para las notas
            if unidad_original and unidad_original.modelo:
                m = unidad_original.modelo
                lineas_cambio.append(f'#{unidad_original.pk} {m.nombre} {m.talle} {m.color}')

            # ── Hard-delete cualquier DetallePedido existente de esta unidad de reemplazo ──
            to_delete_prev = list(DetallePedido.all_objects.filter(unidad_fisica=unidad_cambio))
            if to_delete_prev:
                audit_bulk_eliminar(request, [(obj, snapshot(obj)) for obj in to_delete_prev])
                DetallePedido.all_objects.filter(pk__in=[d.pk for d in to_delete_prev]).delete()

            # ── Crear nuevo DetallePedido con la unidad de reemplazo ──
            precio = unidad_cambio.modelo.precio_lista if unidad_cambio.modelo.precio_lista else Decimal('0')
            try:
                nuevo_detalle_cambio = DetallePedido(
                    pedido=pedido,
                    unidad_fisica=unidad_cambio,
                    precio_final_cobrado=precio,
                    estado_previo=unidad_cambio.estado_produccion,
                    metodo_pago_id=detalle.metodo_pago_id or pedido.metodo_pago_id,
                    moneda_pago=detalle.moneda_pago or pedido.moneda_pago or 'ARS',
                )
                if hasattr(request, 'user') and request.user.is_authenticated:
                    nuevo_detalle_cambio._history_user = request.user
                nuevo_detalle_cambio.save()
            except Exception as e:
                messages.error(request, f'Error al asignar unidad de cambio #{unidad_cambio.pk}: {str(e)}')
                continue

            # ── Marcar reemplazo como VENDIDO ──
            antes_uc = snapshot(unidad_cambio)
            unidad_cambio.estado_produccion = 'VENDIDO'
            unidad_cambio.fecha_vendido = timezone.now()
            unidad_cambio.save()
            audit_editar(request, unidad_cambio, antes_uc)

            cambios_realizados += 1

        if cambios_realizados == 0:
            messages.warning(request, 'No se realizó ningún cambio. Seleccioná al menos una unidad de reemplazo.')
            return _safe_redirect(request.POST.get('next', ''), ('ventas:pedido_detail', pk))

        # ── Armado de info_cambio para las notas del movimiento ──
        info_cambio = ''
        if lineas_cambio:
            info_cambio = 'Campera(s) cambiada(s): ' + ' / '.join(lineas_cambio)

        # Recalcular total del pedido
        pedido.calcular_total()

        # Agregar info de camperas cambiadas a las notas del movimiento
        if info_cambio:
            notas = f'{info_cambio}\n{notas}'.strip() if notas else info_cambio

    # Crear movimiento
    MovimientoEnvio.objects.create(
        pedido=pedido,
        estado=nuevo_estado,
        tramo=tramo,
        costo=costo,
        notas=notas,
        numero_seguimiento=numero_seguimiento,
        registrado_por=request.user,
    )

    # Actualizar estado del pedido
    pedido.estado_envio = nuevo_estado
    sincronizar_estado_logistico(pedido, nuevo_estado)
    pedido.save(update_fields=['estado_envio', 'estado_logistico'])

    msg = f'Pedido #{pedido.pk} → {ESTADO_ENVIO_DICT[nuevo_estado]}'

    # AJAX: return JSON so the dashboard can update inline without reload
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        pedido.refresh_from_db()
        # Build new transiciones for this pedido
        costos_std_cache = dict(CostoTramoEnvio.objects.values_list('tramo', 'costo_estandar'))
        nuevas_trans = []
        estado_logistico_nombre = pedido.estado_logistico.nombre if pedido.estado_logistico else ''
        for estado_key in TRANSICIONES_ENVIO.get(pedido.estado_envio, []):
            if pedido.estado_envio == 'RECIBIDO_KOUX' and estado_logistico_nombre == 'Devolución':
                continue
            tramo = ''
            costo_std = '0'
            if estado_key == 'EN_CAMINO':
                tramo = 'ENVIO_INICIAL'
            elif estado_key == 'ENVIO_KOUX':
                tramo = 'DEVOLUCION'
            elif estado_key == 'CAMBIO_EN_CAMINO':
                tramo = 'CAMBIO'
            if tramo:
                costo_std = str(costos_std_cache.get(tramo, Decimal('0')))
            nuevas_trans.append({
                'key': estado_key,
                'label': ESTADO_ENVIO_DICT[estado_key],
                'costo_std': costo_std,
                'tramo': tramo,
            })

        # Latest movimiento for stepper update
        ultimo_mov = pedido.movimientos_envio.order_by('-fecha').first()
        mov_data = None
        if ultimo_mov:
            mov_data = {
                'estado': ultimo_mov.estado,
                'estado_display': ultimo_mov.get_estado_display(),
                'fecha': ultimo_mov.fecha.strftime('%d/%m %H:%M'),
                'costo': str(ultimo_mov.costo) if ultimo_mov.costo else '0',
                'numero_seguimiento': ultimo_mov.numero_seguimiento or '',
                'notas': ultimo_mov.notas or '',
            }

        return JsonResponse({
            'ok': True,
            'msg': msg,
            'pedido_pk': pedido.pk,
            'nuevo_estado': pedido.estado_envio,
            'nuevo_estado_display': pedido.get_estado_envio_display(),
            'progreso': compute_progreso(pedido),
            'transiciones': nuevas_trans,
            'ultimo_movimiento': mov_data,
        })

    messages.success(request, msg)
    return _safe_redirect(request.POST.get('next', ''), ('ventas:pedido_detail', pk))


# ─── Refresh manual del tracking de Correo Argentino ─────────
@login_required
@permiso_required('envios.gestionar')
def movimiento_correo_refresh(request, mov_pk):
    """
    Consulta a pedido el estado del envío en Correo Argentino para un
    `MovimientoEnvio` con número de seguimiento. NO toca `pedido.estado_envio`
    ni dispara workers — es 100% manual.
    """
    if request.method != 'POST':
        return HttpResponseBadRequest('Método no permitido')

    movimiento = get_object_or_404(
        MovimientoEnvio.objects.select_related('pedido'), pk=mov_pk
    )
    pedido_pk = movimiento.pedido_id

    if not movimiento.numero_seguimiento:
        messages.error(request, 'Este movimiento no tiene número de seguimiento.')
        return _safe_redirect(
            request.POST.get('next', ''),
            ('ventas:pedido_detail', pedido_pk),
        )

    from .correo_argentino_service import consultar_estado

    resultado = consultar_estado(movimiento.numero_seguimiento)

    movimiento.correo_estado = (resultado.get('estado') or '')[:120]
    movimiento.correo_eventos_json = resultado.get('eventos') or []
    movimiento.correo_consultado_en = resultado.get('consultado_en')
    movimiento.correo_error = (resultado.get('error') or '')[:255]
    movimiento.save(update_fields=[
        'correo_estado',
        'correo_eventos_json',
        'correo_consultado_en',
        'correo_error',
    ])

    if movimiento.correo_error:
        messages.warning(
            request,
            f'No se pudo obtener el estado de Correo Argentino: {movimiento.correo_error}',
        )
    elif movimiento.correo_estado:
        messages.success(
            request,
            f'Estado actualizado: {movimiento.correo_estado}',
        )
    else:
        messages.info(request, 'Consulta realizada (sin eventos nuevos).')

    return _safe_redirect(
        request.POST.get('next', ''),
        ('ventas:pedido_detail', pedido_pk),
    )


# ─── Refresh masivo de Correo Argentino (todos los trackings del pedido) ──
@login_required
@permiso_required('envios.gestionar')
def pedido_correo_refresh_all(request, pk):
    """
    Refresca en lote todos los tracking numbers de Correo Argentino
    de un pedido. Devuelve JSON para actualización inline vía AJAX.

    NO toca `pedido.estado_envio` — es 100% consulta informativa.
    """
    if request.method != 'POST':
        return JsonResponse({'ok': False, 'error': 'Método no permitido'}, status=405)

    pedido = get_object_or_404(Pedido, pk=pk)
    movimientos = list(
        MovimientoEnvio.objects.filter(
            pedido=pedido,
            numero_seguimiento__gt='',
        )
    )

    if not movimientos:
        return JsonResponse({
            'ok': False,
            'error': 'Este pedido no tiene números de seguimiento para consultar.',
        })

    from .correo_argentino_service import consultar_estado

    resultados = []
    for mov in movimientos:
        resultado = consultar_estado(mov.numero_seguimiento)
        mov.correo_estado = (resultado.get('estado') or '')[:120]
        mov.correo_eventos_json = resultado.get('eventos') or []
        mov.correo_consultado_en = resultado.get('consultado_en')
        mov.correo_error = (resultado.get('error') or '')[:255]
        mov.save(update_fields=[
            'correo_estado',
            'correo_eventos_json',
            'correo_consultado_en',
            'correo_error',
        ])
        resultados.append({
            'movimiento_id': mov.pk,
            'estado': mov.correo_estado,
            'eventos': mov.correo_eventos_json,
            'consultado_en': mov.correo_consultado_en.isoformat() if mov.correo_consultado_en else None,
            'error': mov.correo_error,
        })

    return JsonResponse({'ok': True, 'resultados': resultados})


@login_required
@permiso_required('envios.gestionar')
def pedido_generar_etiqueta_correo(request, pk):
    """
    GET:  Devuelve datos del pedido para pre-llenar el formulario de etiqueta (JSON).
    POST: Genera una etiqueta de envío en Correo Argentino.

    Recibe los datos del formulario (peso, dimensiones, servicio, etc.),
    los combina con los datos del pedido y llama a ``generar_etiqueta()``.

    Crea un ``MovimientoEnvio`` con estado=ENVIAR y el tracking number obtenido.
    Guarda el PDF de la etiqueta y lo asocia al movimiento.
    """
    from .correo_argentino_service import generar_etiqueta
    from django.core.files.base import ContentFile
    from .models import MovimientoEnvio

    pedido = get_object_or_404(Pedido, pk=pk)

    if request.method == 'GET':
        # Devolver datos del pedido para pre-llenar el formulario
        return JsonResponse({
            'ok': True,
            'destinatario_nombre': pedido.nombre_comprador,
            'destinatario_domicilio': pedido.direccion_envio,
            'destinatario_cp': '',
            'destinatario_localidad': pedido.localidad_envio,
            'destinatario_provincia': '',
            'destinatario_telefono': pedido.telefono_envio,
            'destinatario_email': '',
            'monto_total': str(pedido.monto_total),
        })

    if request.method != 'POST':
        return JsonResponse({'ok': False, 'error': 'Método no permitido'}, status=405)

    if not pedido.requiere_envio:
        return JsonResponse({'ok': False, 'error': 'Este pedido no requiere envío.'})

    # Validar datos básicos del destinatario
    if not pedido.nombre_comprador or not pedido.direccion_envio:
        return JsonResponse({
            'ok': False,
            'error': 'El pedido no tiene datos del destinatario (nombre, dirección). '
                     'Completalos en la edición del pedido.',
        })

    # Armar datos de envío desde POST + pedido
    try:
        peso_gramos = int(request.POST.get('peso_gramos', '0'))
    except (ValueError, TypeError):
        peso_gramos = 0

    datos_envio = {
        'destinatario_nombre': pedido.nombre_comprador,
        'destinatario_domicilio': pedido.direccion_envio,
        'destinatario_cp': (request.POST.get('destinatario_cp') or '').strip(),
        'destinatario_localidad': pedido.localidad_envio,
        'destinatario_provincia': (request.POST.get('destinatario_provincia') or '').strip(),
        'destinatario_telefono': pedido.telefono_envio,
        'destinatario_email': (request.POST.get('destinatario_email') or '').strip(),
        'peso_gramos': peso_gramos,
        'alto_cm': (request.POST.get('alto_cm') or '').strip(),
        'ancho_cm': (request.POST.get('ancho_cm') or '').strip(),
        'largo_cm': (request.POST.get('largo_cm') or '').strip(),
        'servicio': (request.POST.get('servicio') or '').strip(),
        'valor_declarado': (request.POST.get('valor_declarado') or '').strip() or str(pedido.monto_total),
        'observaciones': (request.POST.get('observaciones') or '')[:500],
    }

    resultado = generar_etiqueta(datos_envio)

    if not resultado['ok']:
        return JsonResponse({'ok': False, 'error': resultado['error']})

    # Crear MovimientoEnvio con el tracking obtenido
    mov = MovimientoEnvio.objects.create(
        pedido=pedido,
        estado='ENVIAR',
        numero_seguimiento=resultado['numero_seguimiento'],
        correo_estado='Generada',
        correo_eventos_json=[{
            'fecha': resultado['consultado_en'].strftime('%d/%m/%Y %H:%M'),
            'estado': 'Etiqueta generada',
            'sucursal': 'Koux Flexible',
        }],
        correo_consultado_en=resultado['consultado_en'],
        notas=f'Etiqueta generada automáticamente. Peso: {peso_gramos}g',
        registrado_por=request.user,
    )

    # Guardar PDF si se pudo descargar
    if resultado['etiqueta_pdf_bytes']:
        pdf_name = f'correo_etiqueta_{mov.pk}.pdf'
        mov.correo_etiqueta_pdf.save(pdf_name, ContentFile(resultado['etiqueta_pdf_bytes']), save=False)
        mov.save(update_fields=['correo_etiqueta_pdf'])

    return JsonResponse({
        'ok': True,
        'movimiento_id': mov.pk,
        'numero_seguimiento': resultado['numero_seguimiento'],
        'etiqueta_pdf_url': mov.correo_etiqueta_pdf.url if mov.correo_etiqueta_pdf else '',
    })


# ─── Panel de Envíos ─────────────────────────────────────────
@login_required
@permiso_required('envios.ver')
def envio_panel(request):
    """Panel con todos los pedidos que requieren envío, agrupados por estado."""
    from .models import ESTADO_ENVIO_CHOICES
    pedidos_envio = Pedido.objects.exclude(estado_envio='').select_related('canal', 'estado_logistico', 'cliente').order_by('-fecha_creacion')

    estado_filter = request.GET.get('estado', '')
    if estado_filter:
        pedidos_envio = pedidos_envio.filter(estado_envio=estado_filter)

    # Contadores por estado (single aggregation query instead of N queries)
    estado_envio_counts = dict(
        Pedido.objects.exclude(estado_envio='').values_list('estado_envio').annotate(c=Count('id')).values_list('estado_envio', 'c')
    )
    contadores = {}
    for key, label in ESTADO_ENVIO_CHOICES:
        cnt = estado_envio_counts.get(key, 0)
        if cnt > 0:
            contadores[key] = {'label': label, 'count': cnt}

    return render(request, 'ventas/envio_panel.html', {
        'pedidos': pedidos_envio,
        'contadores': contadores,
        'estado_filter': estado_filter,
        'estado_choices': ESTADO_ENVIO_CHOICES,
    })


# ─── Cliente Detail (Cuenta Corriente) ───────────────────────
@login_required
@permiso_required('clientes.ver')
def cliente_detail(request, pk):
    cliente = get_object_or_404(Cliente, pk=pk)

    pedidos_qs = Pedido.objects.filter(cliente=cliente).select_related(
        'canal', 'estado_logistico', 'metodo_pago'
    ).prefetch_related(
        'items__unidad_fisica__modelo',
        'pagos__metodo_pago',
    ).order_by('-fecha_creacion')

    # Totales
    totales = pedidos_qs.aggregate(
        total_vendido=Sum('monto_total'),
        total_pedidos=Count('id'),
    )
    total_vendido = totales['total_vendido'] or Decimal('0')
    total_pedidos = totales['total_pedidos']

    # Total pagado (suma de PagoPedido + monto_sena legacy)
    from django.db.models import F
    total_pagos = PagoPedido.objects.filter(
        pedido__cliente=cliente, pedido__is_deleted=False
    ).aggregate(total=Sum('monto'))['total'] or Decimal('0')
    total_senas_legacy = pedidos_qs.aggregate(total=Sum('monto_sena'))['total'] or Decimal('0')
    total_pagado = total_pagos + total_senas_legacy
    saldo_pendiente = total_vendido - total_pagado
    saldo_a_favor = max(Decimal('0'), -saldo_pendiente)

    # Notas del cliente (editar inline)
    if request.method == 'POST' and 'guardar_notas' in request.POST:
        antes = snapshot(cliente)
        cliente.notas = request.POST.get('notas', '')
        cliente.save(update_fields=['notas'])
        audit_editar(request, cliente, antes)
        messages.success(request, 'Notas actualizadas.')
        return redirect('ventas:cliente_detail', pk=pk)

    # Comprobantes fiscales
    from fiscal.models import ComprobanteVenta
    pedido_pks = list(pedidos_qs.values_list('pk', flat=True))
    comprobantes_map = {}
    if pedido_pks:
        for cv in ComprobanteVenta.objects.filter(pedido_id__in=pedido_pks).select_related('jurisdiccion'):
            comprobantes_map[cv.pedido_id] = cv

    is_print = request.GET.get('print') == '1'
    if is_print:
        pedidos_list = list(pedidos_qs)
    else:
        paginator = Paginator(list(pedidos_qs), 20)
        pedidos_list = paginator.get_page(request.GET.get('page', 1))

    # Historial de pagos cronológico
    historial_pagos = PagoPedido.objects.filter(
        pedido__cliente=cliente, pedido__is_deleted=False
    ).select_related('metodo_pago', 'pedido', 'registrado_por').order_by('-fecha')

    # Remitos mayorista
    remitos = []
    if cliente.es_mayorista:
        remitos = RemitoMayorista.objects.filter(
            cliente=cliente
        ).select_related('metodo_pago').prefetch_related('items').order_by('-fecha')

    return render(request, 'ventas/cliente_detail.html', {
        'cliente': cliente,
        'pedidos': pedidos_list,
        'is_print_mode': is_print,
        'comprobantes_map': comprobantes_map,
        'total_vendido': total_vendido,
        'total_pedidos': total_pedidos,
        'total_pagado': total_pagado,
        'saldo_pendiente': saldo_pendiente,
        'saldo_a_favor': saldo_a_favor,
        'metodos_pago': _metodos_pago_cached(),
        'historial_pagos': historial_pagos,
        'remitos': remitos,
        'from_produccion': request.GET.get('from') == 'produccion',
    })


# ─── Pagos de Pedido ─────────────────────────────────────────
@login_required
@permiso_required('ventas.editar')
def pago_pedido_add(request, pedido_pk):
    pedido = get_object_or_404(Pedido, pk=pedido_pk)
    if request.method == 'POST':
        form = PagoPedidoForm(request.POST)
        if form.is_valid():
            pago = form.save(commit=False)
            pago.pedido = pedido
            pago.registrado_por = request.user
            pago._history_user = request.user
            pago.save()
            audit_crear(request, pago)
            msg = f'Pago de ${pago.monto} registrado.'
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({
                    'ok': True,
                    'msg': msg,
                    'total_pagado': str(pedido.total_pagado),
                    'saldo_pendiente': str(pedido.saldo_pendiente),
                })
            messages.success(request, msg)
            next_url = request.POST.get('next', '')
            return _safe_redirect(next_url, ('ventas:pedido_detail', pedido_pk))
    return redirect('ventas:pedido_detail', pk=pedido_pk)


@login_required
@permiso_required('ventas.editar')
def pago_pedido_delete(request, pk):
    pago = get_object_or_404(PagoPedido, pk=pk)
    pedido_pk = pago.pedido_id
    if request.method == 'POST':
        audit_eliminar(request, pago)
        pago._history_user = request.user
        pago.delete()
        messages.success(request, 'Pago eliminado.')
        next_url = request.POST.get('next', '')
        return _safe_redirect(next_url, ('ventas:pedido_detail', pedido_pk))
    return redirect('ventas:pedido_detail', pk=pedido_pk)


# ─── Remitos Mayorista ────────────────────────────────────────
@login_required
@permiso_required('ventas.editar')
def remito_mayorista_crear(request, cliente_pk):
    """Seleccionar ítems para entregar a mayorista + registrar pago + generar remito."""
    cliente = get_object_or_404(Cliente, pk=cliente_pk, es_mayorista=True)

    # Items disponibles: detalles de pedidos activos de este cliente que no fueron entregados aún
    pedidos = Pedido.objects.filter(
        cliente=cliente, is_deleted=False
    ).exclude(
        estado_logistico__nombre__in=['Cancelado']
    ).select_related('canal').prefetch_related(
        'items__unidad_fisica__modelo',
        'items__entregas_remito',
    ).order_by('-fecha_creacion')

    items_disponibles = []
    for p in pedidos:
        # Use Python filtering on prefetched items (avoid N+1 queries)
        for det in p.items.all():
            if det.is_deleted:
                continue
            ya_entregado = det.entregas_remito.exists()
            if not ya_entregado:
                u = det.unidad_fisica
                en_produccion = False
                estado_display = 'En Stock'
                puede_entregar = True
                if u and u.estado_produccion != 'STOCK':
                    en_produccion = True
                    puede_entregar = False
                    estado_display = u.get_estado_produccion_display()

                items_disponibles.append({
                    'detalle': det,
                    'pedido': p,
                    'en_produccion': en_produccion,
                    'estado_display': estado_display,
                    'puede_entregar': puede_entregar,
                })

    # Saldo a favor del cliente
    _c_pagos = PagoPedido.objects.filter(
        pedido__cliente=cliente, pedido__is_deleted=False
    ).aggregate(total=Sum('monto'))['total'] or Decimal('0')
    _c_agg = Pedido.objects.filter(
        cliente=cliente, is_deleted=False
    ).aggregate(total=Sum('monto_total'), senas=Sum('monto_sena'))
    _c_total_monto = _c_agg['total'] or Decimal('0')
    _c_total_senas = _c_agg['senas'] or Decimal('0')
    saldo_a_favor = max(Decimal('0'), _c_pagos + _c_total_senas - _c_total_monto)

    if request.method == 'POST':
        selected_ids = request.POST.getlist('items')
        monto_pago_str = request.POST.get('monto_pago', '0').strip()
        metodo_pago_id = request.POST.get('metodo_pago', '').strip()
        notas = request.POST.get('notas', '').strip()
        saldo_aplicar_str = request.POST.get('saldo_aplicar', '').strip()
        try:
            saldo_aplicar = Decimal(saldo_aplicar_str) if saldo_aplicar_str else Decimal('0')
            saldo_aplicar = max(Decimal('0'), min(saldo_aplicar, saldo_a_favor))
        except (ValueError, InvalidOperation):
            saldo_aplicar = Decimal('0')

        try:
            monto_pago = Decimal(monto_pago_str) if monto_pago_str else Decimal('0')
        except (ValueError, InvalidOperation):
            monto_pago = Decimal('0')

        if selected_ids:
            # Salvaguarda: Verificar que ninguna de las prendas seleccionadas esté aún en producción
            detalles_val = DetallePedido.objects.filter(
                pk__in=selected_ids, pedido__cliente=cliente, is_deleted=False
            ).select_related('unidad_fisica', 'unidad_fisica__modelo')

            for det in detalles_val:
                u = det.unidad_fisica
                if u and u.estado_produccion != 'STOCK':
                    modelo_nombre = u.modelo.nombre if u.modelo else (det.descripcion or 'Prenda')
                    messages.error(
                        request,
                        f'No se puede generar el remito: La prenda #{u.pk} ({modelo_nombre}) está en estado '
                        f'"{u.get_estado_produccion_display()}" y aún no ha ingresado a Stock.'
                    )
                    return redirect('ventas:remito_mayorista_crear', cliente_pk=cliente_pk)

        if not selected_ids:
            saldo_aplicar = Decimal('0')
            if monto_pago <= 0:
                messages.error(request, 'Seleccioná al menos un ítem para entregar o ingresá un pago.')
                return redirect('ventas:remito_mayorista_crear', cliente_pk=cliente_pk)
            
            # Verificar que el cliente tenga al menos un pedido para poder asociar el pago
            tiene_pedidos = Pedido.objects.filter(cliente=cliente, is_deleted=False).exists()
            if not tiene_pedidos:
                messages.error(request, 'El cliente no tiene ningún pedido registrado para poder asociar el pago.')
                return redirect('ventas:remito_mayorista_crear', cliente_pk=cliente_pk)

        with transaction.atomic():
            remito = RemitoMayorista(
                cliente=cliente,
                monto_pago=monto_pago,
                notas=notas,
                registrado_por=request.user,
            )
            if metodo_pago_id:
                remito.metodo_pago_id = int(metodo_pago_id)
            remito.save()
            audit_crear(request, remito)

            detalles = DetallePedido.objects.filter(
                pk__in=selected_ids, pedido__cliente=cliente, is_deleted=False
            ).select_related('pedido')

            for det in detalles:
                DetalleRemito.objects.create(
                    remito=remito,
                    detalle_pedido=det,
                    precio=det.precio_final_cobrado,
                )
                # Marcar la unidad como entregada (VENDIDO) y sacarla del depósito
                if det.unidad_fisica_id:
                    u = det.unidad_fisica
                    if u.deposito_id:
                        DepositoMovimiento.objects.create(
                            deposito=u.deposito,
                            unidad_fisica=u,
                            tipo_movimiento='SALIDA',
                            usuario=request.user,
                            notas=f'Entregado en Remito #{remito.pk}',
                        )
                        u.deposito = None
                    if u.estado_produccion != 'VENDIDO':
                        u.estado_produccion = 'VENDIDO'
                        u.fecha_vendido = timezone.now()
                    u.save()

            # Construir mapa de pedidos entregados para distribución de pagos
            pedidos_entregados = {}
            for det in detalles:
                pedidos_entregados.setdefault(det.pedido_id, {
                    'pedido': det.pedido,
                    'total_items': Decimal('0'),
                })
                pedidos_entregados[det.pedido_id]['total_items'] += det.precio_final_cobrado

            # Register payment as PagoPedido distributed across pedidos
            if monto_pago > 0:
                restante = monto_pago
                for pid in sorted(pedidos_entregados.keys()):
                    if restante <= 0:
                        break
                    p_data = pedidos_entregados[pid]
                    saldo = p_data['pedido'].saldo_pendiente
                    if saldo > 0:
                        asignar = min(restante, saldo)
                        if asignar > 0:
                            pago_obj = PagoPedido.objects.create(
                                pedido=p_data['pedido'],
                                monto=asignar,
                                metodo_pago_id=int(metodo_pago_id) if metodo_pago_id else None,
                                notas=f'Remito #{remito.pk}',
                                registrado_por=request.user,
                            )
                            audit_crear(request, pago_obj)
                            restante -= asignar

                # Si aún queda restante de pago, distribuirlo en otros pedidos activos con saldo pendiente
                if restante > 0:
                    otras_ordenes = Pedido.objects.filter(
                        cliente=cliente, is_deleted=False
                    ).exclude(
                        estado_logistico__nombre__in=['Cancelado']
                    ).order_by('fecha_creacion')
                    for op in otras_ordenes:
                        if restante <= 0:
                            break
                        if op.pk in pedidos_entregados:
                            continue
                        saldo = op.saldo_pendiente
                        if saldo > 0:
                            asignar = min(restante, saldo)
                            if asignar > 0:
                                pago_obj = PagoPedido.objects.create(
                                    pedido=op,
                                    monto=asignar,
                                    metodo_pago_id=int(metodo_pago_id) if metodo_pago_id else None,
                                    notas=f'Remito #{remito.pk}',
                                    registrado_por=request.user,
                                )
                                audit_crear(request, pago_obj)
                                restante -= asignar

                # Si aún queda restante de pago, asignarlo como excedente al pedido activo más nuevo (o cualquiera que no esté eliminado)
                if restante > 0:
                    pedido_excedente = Pedido.objects.filter(
                        cliente=cliente, is_deleted=False
                    ).exclude(
                        estado_logistico__nombre__in=['Cancelado']
                    ).order_by('-fecha_creacion').first()
                    
                    if not pedido_excedente:
                        pedido_excedente = Pedido.objects.filter(
                            cliente=cliente, is_deleted=False
                        ).order_by('-fecha_creacion').first()

                    if pedido_excedente:
                        pago_obj = PagoPedido.objects.create(
                            pedido=pedido_excedente,
                            monto=restante,
                            metodo_pago_id=int(metodo_pago_id) if metodo_pago_id else None,
                            notas=f'Remito #{remito.pk} (Excedente)',
                            registrado_por=request.user,
                        )
                        audit_crear(request, pago_obj)
                        restante = Decimal('0')

            # Aplicar saldo a favor: doble entrada contable
            # (débito en el pedido sobreabonado, crédito en el pedido de la entrega)
            if saldo_aplicar > 0:
                # 1) Aplicar como pago a los pedidos de esta entrega
                saldo_restante = saldo_aplicar
                for pid in sorted(pedidos_entregados.keys()):
                    if saldo_restante <= 0:
                        break
                    p_ded = pedidos_entregados[pid]['pedido']
                    saldo_ped = p_ded.saldo_pendiente  # live query: ve pagos recién creados
                    if saldo_ped > 0:
                        asignar = min(saldo_restante, saldo_ped)
                        pago_sf = PagoPedido.objects.create(
                            pedido=p_ded,
                            monto=asignar,
                            notas=f'Saldo a favor aplicado — Remito #{remito.pk}',
                            registrado_por=request.user,
                        )
                        audit_crear(request, pago_sf)
                        saldo_restante -= asignar

                # 2) Consumir el crédito de los pedidos sobreabonados (entrada negativa)
                credit_remaining = saldo_aplicar
                for op in Pedido.objects.filter(
                    cliente=cliente, is_deleted=False
                ).order_by('fecha_creacion'):
                    if credit_remaining <= 0:
                        break
                    op_saldo = op.saldo_pendiente  # live query
                    if op_saldo < 0:
                        consume = min(credit_remaining, -op_saldo)
                        ajuste = PagoPedido.objects.create(
                            pedido=op,
                            monto=-consume,
                            notas=f'Crédito consumido → Remito #{remito.pk}',
                            registrado_por=request.user,
                        )
                        audit_crear(request, ajuste)
                        credit_remaining -= consume

        messages.success(request, f'Remito #{remito.pk} generado con {detalles.count()} ítems.')
        return redirect('ventas:remito_mayorista_ver', pk=remito.pk)

    saldo_pendiente = _c_total_monto - (_c_pagos + _c_total_senas)

    return render(request, 'ventas/remito_mayorista_crear.html', {
        'cliente': cliente,
        'items_disponibles': items_disponibles,
        'metodos_pago': _metodos_pago_cached(),
        'saldo_a_favor': saldo_a_favor,
        'saldo_pendiente': saldo_pendiente,
    })


@login_required
@permiso_required('ventas.editar')
def remito_mayorista_anular(request, pk):
    """Anula un remito mayorista: revierte unidades a STOCK, restaura depósito y elimina pagos asociados."""
    remito = get_object_or_404(RemitoMayorista, pk=pk)
    cliente = remito.cliente

    if request.method != 'POST':
        return redirect('ventas:cliente_detail', pk=cliente.pk)

    with transaction.atomic():
        # 1) Eliminar PagoPedido asociados a este remito
        pagos_qs = PagoPedido.objects.filter(
            pedido__cliente=cliente,
            notas__icontains=f'Remito #{remito.pk}',
        )
        pagos = list(pagos_qs)
        if pagos:
            audit_bulk_eliminar(request, [(p, snapshot(p)) for p in pagos])
            pagos_qs.delete()

        # 2) Revertir cada unidad entregada
        pedidos_afectados = set()
        for detalle_remito in remito.items.select_related(
            'detalle_pedido__unidad_fisica',
            'detalle_pedido__pedido__cliente__deposito',
        ).all():
            det = detalle_remito.detalle_pedido
            if det and det.pedido_id:
                pedidos_afectados.add(det.pedido_id)
            if not det.unidad_fisica_id:
                continue
            u = det.unidad_fisica
            antes_u = None

            # Restaurar estado anterior desde el historial
            if u.estado_produccion == 'VENDIDO':
                antes_u = snapshot(u)
                u.fecha_vendido = None

                h_vendido = u.history.filter(estado_produccion='VENDIDO').order_by('history_date').first()
                h_before = None
                if h_vendido:
                    h_before = u.history.filter(history_date__lt=h_vendido.history_date).order_by('-history_date').first()

                if h_before:
                    u.estado_produccion = h_before.estado_produccion
                    u.deposito_id = h_before.deposito_id
                else:
                    u.estado_produccion = 'STOCK'
                    if cliente.deposito_id:
                        u.deposito = cliente.deposito

                if u.deposito_id and cliente.deposito_id and u.deposito_id == cliente.deposito_id:
                    DepositoMovimiento.objects.create(
                        deposito=cliente.deposito,
                        unidad_fisica=u,
                        tipo_movimiento='ENTRADA',
                        usuario=request.user,
                        notas=f'Revertido — Anulación Remito #{remito.pk}',
                    )
                u.save()
                audit_editar(request, u, antes_u)

        # Revertir estado_logistico del Pedido a 'En Producción' si sus unidades volvieron a estar en producción
        if pedidos_afectados:
            estado_prod = EstadoPedido.objects.filter(nombre='En Producción').first()
            if estado_prod:
                for p_id in pedidos_afectados:
                    tiene_prod = UnidadFisica.objects.filter(
                        pedido_id=p_id,
                        estado_produccion__in=['PENDIENTE', 'CORTE', 'CORTE_LISTO', 'CONFECCION', 'PERSONALIZADA']
                    ).exists()
                    if tiene_prod:
                        Pedido.objects.filter(pk=p_id).update(estado_logistico=estado_prod)

        # 3) Eliminar el remito (DetalleRemito se elimina por CASCADE)
        audit_eliminar(request, remito)
        remito.delete()

    messages.success(request, f'Remito #{pk:05d} anulado. Las unidades fueron devueltas al depósito.')
    return redirect('ventas:cliente_detail', pk=cliente.pk)


@login_required
@permiso_required('ventas.ver')
def remito_mayorista_ver(request, pk):
    """Ver/imprimir remito mayorista en formato condensado."""
    remito = get_object_or_404(
        RemitoMayorista.objects.select_related('cliente', 'metodo_pago', 'registrado_por'),
        pk=pk
    )
    items = remito.items.select_related(
        'detalle_pedido__unidad_fisica__modelo',
        'detalle_pedido__pedido',
    ).all()

    total_items = sum(i.precio for i in items)

    from produccion.models import ConfiguracionSistema
    config = ConfiguracionSistema.get_solo()
    remito_titulo = config.nombre_app if config and config.nombre_app else 'Koux Flexible'
    app_logo_url = config.logo.url if config and config.logo else ''

    # Construir QR con información detallada
    qr_lines = [
        f"REMITO #{remito.pk:05d}",
        f"FECHA: {remito.fecha:%d/%m/%Y}",
        f"CLIENTE: {remito.cliente.nombre}",
        "",
        "PRODUCTOS:"
    ]
    
    for i in items:
        if i.detalle_pedido.unidad_fisica and i.detalle_pedido.unidad_fisica.modelo:
            modelo = i.detalle_pedido.unidad_fisica.modelo
            prod_str = f"- {modelo.nombre} ({modelo.talle}) {modelo.color}: ${i.precio:.2f}"
        else:
            desc = i.detalle_pedido.descripcion or 'Personalizada'
            prod_str = f"- {desc}: ${i.precio:.2f}"
        qr_lines.append(prod_str)
    
    qr_lines.extend([
        "",
        f"TOTAL: ${total_items:.2f}",
    ])
    
    if remito.monto_pago:
        qr_lines.append(f"PAGADO: ${remito.monto_pago:.2f}")
        if remito.metodo_pago:
            qr_lines.append(f"METODO: {remito.metodo_pago.nombre}")
    
    qr_data = "\n".join(qr_lines)

    return render(request, 'ventas/remito_mayorista_ver.html', {
        'remito': remito,
        'items': items,
        'total_items': total_items,
        'config': config,
        'remito_titulo': remito_titulo,
        'app_logo_url': app_logo_url,
        'qr_data': qr_data,
    })


# ─── Reportes Mensuales ───────────────────────────────────────
@login_required
@permiso_required('ventas.ver')
def reportes_mensuales(request):
    """Reportes mensuales de ventas, ganancias, producción y devoluciones/cambios."""
    from datetime import datetime
    from django.db.models import Count, Sum, Q
    from django.db.models.functions import TruncMonth
    from decimal import Decimal
    from produccion.models import TipoCambio
    from ventas.costos_reporte import triple_costos_detalle_reporte
    
    # Filtros
    año_filter = request.GET.get('año', '')
    mes_filter = request.GET.get('mes', '')
    tipo_cliente = request.GET.get('tipo_cliente', 'todos')  # 'todos', 'minorista', 'mayorista'
    
    # Obtener años disponibles
    años_disponibles = sorted(
        set(Pedido.objects.values_list('fecha_creacion__year', flat=True).distinct()),
        reverse=True
    )
    
    # Query base de pedidos
    pedidos_qs = Pedido.objects.all()
    
    if año_filter:
        pedidos_qs = pedidos_qs.filter(fecha_creacion__year=int(año_filter))
    if mes_filter:
        pedidos_qs = pedidos_qs.filter(fecha_creacion__month=int(mes_filter))
    
    # Filtro por tipo de cliente
    if tipo_cliente == 'mayorista':
        pedidos_qs = pedidos_qs.filter(cliente__es_mayorista=True)
    elif tipo_cliente == 'minorista':
        pedidos_qs = pedidos_qs.filter(Q(cliente__es_mayorista=False) | Q(cliente__isnull=True))
    
    # Agrupación mensual
    pedidos_por_mes = pedidos_qs.annotate(
        mes_año=TruncMonth('fecha_creacion')
    ).values('mes_año').annotate(
        ventas_brutas=Sum('monto_total'),
        cantidad_pedidos=Count('pk'),
        cantidad_items=Count('items')
    ).order_by('-mes_año')
    
    # Calcular ganancias netas (ventas - costos de producción)
    # Costo estimado: sumar costos de talleres + insumos por unidad
    reporte_meses = []
    dolar = TipoCambio.dolar_actual()
    for mes_data in pedidos_por_mes:
        mes_año = mes_data['mes_año']
        
        # Pedidos del mes
        pedidos_mes = pedidos_qs.filter(
            fecha_creacion__year=mes_año.year,
            fecha_creacion__month=mes_año.month
        )
        
        detalles_mes = (
            DetallePedido.objects
            .filter(pedido__in=pedidos_mes, is_deleted=False, tipo_item='VENTA')
            .select_related('unidad_fisica__modelo')
            .prefetch_related('unidad_fisica__modelo__modelo_insumos__insumo')
        )
        cantidad_camperas = detalles_mes.filter(unidad_fisica__isnull=False).count()
        
        # Devoluciones y cambios
        movimientos_mes = MovimientoEnvio.objects.filter(
            pedido__in=pedidos_mes
        )
        
        devoluciones = movimientos_mes.filter(
            estado__in=['DEVOLUCION']
        ).values('pedido').distinct().count()
        
        cambios = movimientos_mes.filter(
            estado__in=['CAMBIO', 'CAMBIO_ENVIAR']
        ).values('pedido').distinct().count()
        
        # Artículos confeccionados por tipo (unidades creadas en el mes)
        unidades_mes = UnidadFisica.objects.filter(
            created_at__year=mes_año.year,
            created_at__month=mes_año.month
        ) if hasattr(UnidadFisica, 'created_at') else UnidadFisica.objects.filter(
            pedido__fecha_creacion__year=mes_año.year,
            pedido__fecha_creacion__month=mes_año.month
        )
        
        # Separar por tipo de cliente del pedido (excluir arreglos)
        confeccionados_mayorista = unidades_mes.filter(
            pedido__cliente__es_mayorista=True,
            es_arreglo=False,
        ).count()

        confeccionados_minorista = unidades_mes.filter(
            Q(pedido__cliente__es_mayorista=False) | Q(pedido__cliente__isnull=True),
            es_arreglo=False,
        ).count()
        
        costo_insumos = Decimal('0')
        costo_corte = Decimal('0')
        costo_confeccion = Decimal('0')
        modelo_insumo_cache = {}
        for d in detalles_mes.iterator(chunk_size=500):
            ins_i, cr_i, cf_i = triple_costos_detalle_reporte(d, dolar, modelo_insumo_cache)
            costo_insumos += ins_i
            costo_corte += cr_i
            costo_confeccion += cf_i

        costos_totales = costo_insumos + costo_corte + costo_confeccion
        ganancias_netas = (mes_data['ventas_brutas'] or Decimal('0')) - costos_totales
        
        reporte_meses.append({
            'mes_año': mes_año,
            'ventas_brutas': mes_data['ventas_brutas'] or 0,
            'ganancias_netas': ganancias_netas,
            'cantidad_pedidos': mes_data['cantidad_pedidos'],
            'cantidad_camperas': cantidad_camperas,
            'devoluciones': devoluciones,
            'cambios': cambios,
            'confeccionados_mayorista': confeccionados_mayorista,
            'confeccionados_minorista': confeccionados_minorista,
            'costo_insumos': costo_insumos,
            'costo_corte': costo_corte,
            'costo_confeccion': costo_confeccion,
            'costo_total': costos_totales,
        })
    
    # Totales generales
    totales = {
        'ventas_brutas': sum(m['ventas_brutas'] for m in reporte_meses),
        'ganancias_netas': sum(m['ganancias_netas'] for m in reporte_meses),
        'cantidad_pedidos': sum(m['cantidad_pedidos'] for m in reporte_meses),
        'cantidad_camperas': sum(m['cantidad_camperas'] for m in reporte_meses),
        'devoluciones': sum(m['devoluciones'] for m in reporte_meses),
        'cambios': sum(m['cambios'] for m in reporte_meses),
        'confeccionados_mayorista': sum(m['confeccionados_mayorista'] for m in reporte_meses),
        'confeccionados_minorista': sum(m['confeccionados_minorista'] for m in reporte_meses),
        'costo_insumos': sum(m['costo_insumos'] for m in reporte_meses),
        'costo_corte': sum(m['costo_corte'] for m in reporte_meses),
        'costo_confeccion': sum(m['costo_confeccion'] for m in reporte_meses),
        'costo_total': sum(m['costo_total'] for m in reporte_meses),
    }
    
    contexto = {
        'reporte_meses': reporte_meses,
        'totales': totales,
        'años_disponibles': años_disponibles,
        'año_filter': año_filter,
        'mes_filter': mes_filter,
        'tipo_cliente': tipo_cliente,
        'meses': [
            (1, 'Enero'), (2, 'Febrero'), (3, 'Marzo'), (4, 'Abril'),
            (5, 'Mayo'), (6, 'Junio'), (7, 'Julio'), (8, 'Agosto'),
            (9, 'Septiembre'), (10, 'Octubre'), (11, 'Noviembre'), (12, 'Diciembre')
        ],
    }
    
    return render(request, 'ventas/reportes_mensuales.html', contexto)


# ═══════════════════════════════════════════════════════════════
# Deshacer cambios de un pedido
# ═══════════════════════════════════════════════════════════════

@login_required
@permiso_required('ventas.editar')
def pedido_undo(request, pk):
    """Restaura el pedido y sus detalles al estado previo a la última edición."""
    pedido = get_object_or_404(Pedido, pk=pk)
    undo_key = f'pedido_undo_{pk}'
    data = request.session.get(undo_key)
    if not data:
        messages.warning(request, 'No hay cambios para deshacer (la sesión puede haber expirado).')
        return redirect('ventas:pedido_detail', pk=pk)

    pedido_data = data.get('pedido', {})
    detalles_data = data.get('detalles', {})

    with transaction.atomic():
        # Restaurar pedido
        pedido.canal_id = pedido_data.get('canal_id', pedido.canal_id)
        pedido.cliente_id = pedido_data.get('cliente_id')
        pedido.nombre_comprador = pedido_data.get('nombre_comprador', '')
        pedido.monto_sena = Decimal(pedido_data.get('monto_sena', '0') or '0')
        pedido.moneda_sena = (pedido_data.get('moneda_sena', 'ARS') or 'ARS').strip().upper()
        pedido.telefono_envio = pedido_data.get('telefono_envio', '')
        pedido.direccion_envio = pedido_data.get('direccion_envio', '')
        pedido.localidad_envio = pedido_data.get('localidad_envio', '')
        pedido.requiere_envio = pedido_data.get('requiere_envio', pedido.requiere_envio)
        pedido.notas = pedido_data.get('notas', '')
        pedido.save()

        # Restaurar detalles
        for d in pedido.items.filter(is_deleted=False):
            d_key = str(d.pk)
            if d_key in detalles_data:
                dd = detalles_data[d_key]
                d.precio_final_cobrado = Decimal(dd.get('precio_final_cobrado', '0') or '0')
                d.metodo_pago_id = dd.get('metodo_pago_id') or None
                d.moneda_pago = dd.get('moneda_pago', 'ARS')
                d.costo_insumos_manual = Decimal(dd.get('costo_insumos_manual', '0') or '0')
                d.costo_corte_manual = Decimal(dd.get('costo_corte_manual', '0') or '0')
                d.costo_confeccion_manual = Decimal(dd.get('costo_confeccion_manual', '0') or '0')
                d.save(update_fields=[
                    'precio_final_cobrado', 'metodo_pago_id', 'moneda_pago',
                    'costo_insumos_manual', 'costo_corte_manual', 'costo_confeccion_manual',
                ])

        pedido.calcular_total()

    # Limpiar la sesión
    del request.session[undo_key]
    request.session.modified = True

    messages.success(request, 'Cambios deshechos. El pedido volvió al estado anterior.')
    return redirect('ventas:pedido_detail', pk=pk)


# ═══════════════════════════════════════════════════════════════
# PWA API Endpoints (lightweight JSON for offline-first caching)
# ═══════════════════════════════════════════════════════════════

@login_required
def api_stock_summary(request):
    """JSON liviano: stock disponible agrupado por modelo (para cache offline SW)."""
    stock_rows = (
        UnidadFisica.objects.filter(q_stock_disponible_local())
        .values(
            'modelo_id',
            'modelo__nombre',
            'modelo__talle',
            'modelo__color',
            'modelo__precio_lista',
            'modelo__genero',
        )
        .annotate(stock_disponible=Count('id'))
    )
    data = [
        {
            'pk': r['modelo_id'],
            'nombre': r['modelo__nombre'],
            'talle': r['modelo__talle'],
            'color': r['modelo__color'],
            'genero': r['modelo__genero'],
            'precio_lista': str(r['modelo__precio_lista']),
            'stock': r['stock_disponible'],
        }
        for r in stock_rows
    ]
    data.sort(key=lambda x: (x['nombre'], x['talle'], x['color']))
    return JsonResponse({'stock': data, 'ts': timezone.now().isoformat()})


@login_required
def api_recent_orders(request):
    """JSON liviano: últimos 20 pedidos (para cache offline SW)."""
    qs = Pedido.objects.select_related('cliente', 'canal').order_by('-fecha_creacion')[:20]
    data = [
        {
            'pk': p.pk,
            'cliente': str(p.cliente) if p.cliente else (p.nombre_comprador or ''),
            'canal': str(p.canal) if p.canal else '',
            'estado_envio': p.estado_envio,
            'monto_total': str(p.monto_total),
            'fecha': p.fecha_creacion.isoformat() if p.fecha_creacion else '',
        }
        for p in qs
    ]
    return JsonResponse({'orders': data, 'ts': timezone.now().isoformat()})


@csrf_exempt
@login_required
def api_offline_sale(request):
    """
    Recibe una venta rápida en JSON desde el SW background sync.
    Crea un Pedido con los datos proporcionados.
    """
    if request.method != 'POST':
        return JsonResponse({'error': 'POST required'}, status=405)

    try:
        sale_data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)

    try:
        with transaction.atomic():
            canal_pk = sale_data.get('canal')
            canal = CanalVenta.objects.filter(pk=canal_pk).first()
            estado_pk = sale_data.get('estado_logistico')
            estado = EstadoPedido.objects.filter(pk=estado_pk).first() if estado_pk else None

            cliente_nombre = sale_data.get('nombre_cliente_rapido', '').strip()
            cliente = None
            if cliente_nombre:
                cliente, _ = Cliente.objects.get_or_create(
                    nombre=cliente_nombre,
                    defaults={'telefono': sale_data.get('telefono', '')}
                )

            pedido = Pedido(
                cliente=cliente,
                canal=canal,
                estado_logistico=estado,
                nombre_comprador=cliente_nombre or 'Venta offline',
                metodo_pago_id=sale_data.get('metodo_pago') or None,
                requiere_envio=sale_data.get('requiere_envio') == 'on' or sale_data.get('requiere_envio') == True,
                direccion_envio=sale_data.get('direccion_envio', ''),
                notas=sale_data.get('notas', ''),
                monto_total=Decimal(str(sale_data.get('monto_total', '0') or '0')),
                monto_sena=Decimal(str(sale_data.get('monto_sena', '0') or '0')),
                moneda_sena=(sale_data.get('moneda_sena', 'ARS') or 'ARS').strip().upper(),
            )
            pedido.save()

            # Registrar en auditoria
            try:
                audit_crear(request, pedido)
            except Exception:
                pass

            return JsonResponse({'ok': True, 'pk': pedido.pk}, status=201)

    except Exception as e:
        logger.exception('Error creating offline sale')
        return JsonResponse({'error': str(e)}, status=500)


@login_required
@permiso_required('envios.gestionar', 'ventas.crear')
def descargar_etiqueta_ml(request, pk):
    """
    Descarga la etiqueta de Mercado Libre consumiendo el plugin WP,
    y recorta el PDF para adaptarlo a impresoras térmicas (100x150mm).
    """
    from django.http import HttpResponse
    from integrations.mercadolibre_pull import (
        MLPullConfig,
        MLPullError,
        fetch_and_process_shipment_label,
        parse_ml_label_error,
        pull_order_detail,
    )
    from .models import PedidoExternoVinculo

    pedido = get_object_or_404(Pedido, pk=pk)
    
    # Obtener el vinculo para sacar el ml_order_id, aunque en realidad necesitamos el shipment_id.
    vinculo = PedidoExternoVinculo.objects.filter(
        pedido=pedido,
        source=PedidoExternoVinculo.SOURCE_MERCADOLIBRE
    ).first()
    
    if not vinculo:
        messages.error(request, "Este pedido no está vinculado a Mercado Libre.")
        return redirect('ventas:pedido_detail', pk=pk)
        
    try:
        cfg = MLPullConfig.from_db()
        
        order_detail = pull_order_detail(cfg, vinculo.external_id)
        if not order_detail.get('ok'):
            messages.error(request, "No se pudo obtener el detalle de ML.")
            return redirect('ventas:pedido_detail', pk=pk)
            
        shipping = order_detail.get('order', {}).get('shipping', {})
        shipment_id = shipping.get('id') if isinstance(shipping, dict) else None
        
        if not shipment_id:
            messages.error(request, "Mercado Libre no generó un ID de envío (shipment) para este pedido aún.")
            return redirect('ventas:pedido_detail', pk=pk)
            
        pdf_bytes, filename, content_type = fetch_and_process_shipment_label(cfg, shipment_id)

        response = HttpResponse(pdf_bytes, content_type=content_type)
        response['Content-Disposition'] = f'inline; filename="{filename}"'
        return response
        
    except MLPullError as e:
        messages.error(request, parse_ml_label_error(e))
        return redirect('ventas:pedido_detail', pk=pk)
    except Exception as e:
        logger.exception("Error al descargar etiqueta de ML")
        messages.error(request, "Ocurrió un error inesperado al descargar la etiqueta.")
        return redirect('ventas:pedido_detail', pk=pk)
