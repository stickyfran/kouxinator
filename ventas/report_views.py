from django.shortcuts import render
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Sum, Avg, F, Q, DecimalField, Case, When, Value, BooleanField, Prefetch, Exists, OuterRef
from django.db.models.functions import ExtractYear, ExtractMonth, Coalesce
from django.http import HttpResponse, JsonResponse
from django.urls import reverse
from django.utils import timezone
from collections import defaultdict, Counter
import calendar
import csv, json
from datetime import date, datetime, timedelta
from decimal import Decimal
from produccion.models import Modelo, UnidadFisica, Taller, TipoCambio, CostoFijo
from ventas.models import Pedido, DetallePedido, CanalVenta, EstadoPedido, MovimientoEnvio
from ventas.costos_reporte import triple_costos_detalle_reporte
from koux_flexible.roles import permiso_required
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

MONTH_NAMES = ['', 'Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun', 'Jul', 'Ago', 'Sep', 'Oct', 'Nov', 'Dic']
MONTH_NAMES_FULL = ['', 'Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio', 'Julio', 'Agosto', 'Septiembre', 'Octubre', 'Noviembre', 'Diciembre']


def _metodo_pago_display_pedido(pedido):
    """Prioriza método cobro por ítem; fallback al pedido legacy."""
    nombres = []
    seen = set()
    for it in pedido.items.all():
        if getattr(it, 'is_deleted', False):
            continue
        if getattr(it, 'metodo_pago_id', None):
            nm = it.metodo_pago.nombre
            if nm not in seen:
                seen.add(nm)
                nombres.append(nm)
    if len(nombres) == 1:
        return nombres[0]
    if len(nombres) > 1:
        return 'Varios'
    if getattr(pedido, 'metodo_pago_id', None):
        return pedido.metodo_pago.nombre
    return ''


def _zeros12():
    return [0 for _ in range(12)]


def _dec_zeros12():
    return [Decimal('0') for _ in range(12)]


def _annual_series(year):
    """Compute 12-month series for the selected year.

    Returns dict with:
      * labels: ['Ene' .. 'Dic']
      * series: dict[key] -> list[12] of numbers
      * totals: dict[key] -> aggregated total over the year
    All money values are Decimal; unit counts are ints.

    ``unidades_stock_local`` es inventario al último instante de cada mes (aprox.), coherente con
    stock local vendible; ``totals.unidades_stock_local`` es el valor a cierre de diciembre (no suma mensual).
    """
    def _is_mayo_annot():
        return Case(
            When(cliente__es_mayorista=True, then=Value(True)),
            default=Value(False),
            output_field=BooleanField(),
        )

    tz = timezone.get_current_timezone()
    start_local = datetime(year, 1, 1, 0, 0, 0, tzinfo=tz)
    end_local = datetime(year + 1, 1, 1, 0, 0, 0, tzinfo=tz)

    # Nota: en MySQL con USE_TZ=True pero sin tablas TZ, las extracciones por mes/año
    # pueden quedar corridas. Agrupamos en Python usando hora local.
    def _local_month_idx(dt):
        if not dt:
            return None
        if getattr(dt, 'tzinfo', None) is not None:
            dt = dt.astimezone(tz)
        # Filtrar estrictamente por año local
        if dt.year != year:
            return None
        return dt.month - 1

    # --- Pedidos montos (total / minorista / mayorista) ---
    ventas_total_monto = _dec_zeros12()
    ventas_minor_monto = _dec_zeros12()
    ventas_mayor_monto = _dec_zeros12()

    pedidos_qs = (
        Pedido.objects
        .filter(fecha_creacion__gte=start_local, fecha_creacion__lt=end_local)
        .select_related('cliente')
        .only('fecha_creacion', 'monto_total', 'cliente__es_mayorista')
    )
    for p in pedidos_qs.iterator():
        idx = _local_month_idx(p.fecha_creacion)
        if idx is None:
            continue
        monto = p.monto_total or Decimal('0')
        ventas_total_monto[idx] += monto
        if p.cliente_id and getattr(p.cliente, 'es_mayorista', False):
            ventas_mayor_monto[idx] += monto
        else:
            ventas_minor_monto[idx] += monto

    # --- Unidades vendidas (DetallePedido con unidad o descripcion) ---
    ventas_total_units = _zeros12()
    ventas_minor_units = _zeros12()
    ventas_mayor_units = _zeros12()

    dp_qs = (
        DetallePedido.objects
        .filter(pedido__fecha_creacion__gte=start_local, pedido__fecha_creacion__lt=end_local, tipo_item='VENTA')
        .select_related('pedido__cliente')
        .only('id', 'pedido__fecha_creacion', 'pedido__cliente__es_mayorista')
    )
    for d in dp_qs.iterator():
        idx = _local_month_idx(d.pedido.fecha_creacion)
        if idx is None:
            continue
        ventas_total_units[idx] += 1
        if d.pedido.cliente_id and getattr(d.pedido.cliente, 'es_mayorista', False):
            ventas_mayor_units[idx] += 1
        else:
            ventas_minor_units[idx] += 1

    # --- Costos por mes del pedido (insumos + corte + confección) ---
    dolar = TipoCambio.dolar_actual()
    modelo_insumo_cache: dict = {}
    costos_total = _dec_zeros12()
    costos_qs = (
        DetallePedido.objects
        .filter(
            pedido__fecha_creacion__gte=start_local,
            pedido__fecha_creacion__lt=end_local,
            is_deleted=False,
        )
        .select_related('pedido', 'unidad_fisica__modelo')
        .prefetch_related('unidad_fisica__modelo__modelo_insumos__insumo')
    )
    for d in costos_qs.iterator(chunk_size=500):
        idx = _local_month_idx(d.pedido.fecha_creacion)
        if idx is None:
            continue
        ins, cr, cf = triple_costos_detalle_reporte(d, dolar, modelo_insumo_cache)
        costos_total[idx] += ins + cr + cf

    # --- Costos Fijos (piso mensual, se deduce de la ganancia) ---
    costos_fijos_mensual_ars = Decimal('0')
    for cf in CostoFijo.objects.filter(activo=True, is_deleted=False).iterator():
        costos_fijos_mensual_ars += cf.monto_ars

    # Distribuir costos fijos por mes (asumimos que aplican todos los meses)
    costos_fijos_total = [costos_fijos_mensual_ars for _ in range(12)]

    # Ganancias = ventas - costos variables - costos fijos
    ganancias_total = [
        ventas_total_monto[i] - costos_total[i] - costos_fijos_total[i]
        for i in range(12)
    ]

    # Costes totales (variables + fijos)
    costes_total_con_fijos = [
        costos_total[i] + costos_fijos_total[i] for i in range(12)
    ]

    # --- Cortes / Confecciones (por fecha de etapa, agrupado en hora local) ---
    cortes_count = _zeros12()
    cortes_qs = UnidadFisica.objects.filter(fecha_corte__gte=start_local, fecha_corte__lt=end_local).only('fecha_corte')
    for u in cortes_qs.iterator():
        idx = _local_month_idx(u.fecha_corte)
        if idx is None:
            continue
        cortes_count[idx] += 1

    confecciones_count = _zeros12()
    confecciones_qs = UnidadFisica.objects.filter(fecha_confeccion__gte=start_local, fecha_confeccion__lt=end_local).only('fecha_confeccion')
    for u in confecciones_qs.iterator():
        idx = _local_month_idx(u.fecha_confeccion)
        if idx is None:
            continue
        confecciones_count[idx] += 1

    # --- Devoluciones / Cambios (pedidos distintos con al menos un movimiento) ---
    devoluciones_count = _zeros12()
    cambios_count = _zeros12()
    for (mes, estado), pedidos in _movimientos_por_mes(year, start_local, end_local).items():
        idx = mes - 1
        if estado == 'DEVOLUCION':
            devoluciones_count[idx] = len(pedidos)
        elif estado == 'CAMBIO':
            cambios_count[idx] = len(pedidos)

    # --- Unidades en stock local (fin de cada mes, aprox.) ---
    # Single query + sweep-line in Python: evita 12 COUNTs con subquery EXISTS sobre la red.
    unidades_stock_local = _zeros12()
    tz_stock = timezone.get_current_timezone()
    detalle_activo_en_unidad = DetallePedido.objects.filter(
        unidad_fisica_id=OuterRef('pk'),
        is_deleted=False,
    )
    stock_rows = (
        UnidadFisica.objects.filter(
            is_deleted=False,
            fecha_stock__isnull=False,
            fecha_stock__lt=end_local,
            deposito__isnull=True,
            pedido__isnull=True,
        )
        .filter(Q(fecha_vendido__isnull=True) | Q(fecha_vendido__gte=start_local))
        .annotate(_det_activo=Exists(detalle_activo_en_unidad))
        .filter(_det_activo=False)
        .values_list('fecha_stock', 'fecha_vendido')
    )
    events = []  # (timestamp, delta)  delta=+1 for enter, -1 for exit
    for fs, fv in stock_rows:
        if fs.tzinfo is not None:
            fs = fs.astimezone(tz_stock)
        else:
            fs = timezone.make_aware(fs, tz_stock)
        events.append((fs, +1))
        if fv:
            if fv.tzinfo is not None:
                fv = fv.astimezone(tz_stock)
            else:
                fv = timezone.make_aware(fv, tz_stock)
            events.append((fv, -1))
    events.sort(key=lambda x: x[0])

    active = 0
    ei = 0
    for month in range(1, 13):
        last_day = calendar.monthrange(year, month)[1]
        end_month_ts = datetime(year, month, last_day, 23, 59, 59, 999999, tzinfo=tz_stock)
        while ei < len(events) and events[ei][0] <= end_month_ts:
            active += events[ei][1]
            ei += 1
        unidades_stock_local[month - 1] = active

    series = {
        'ventas_total_monto': [float(v) for v in ventas_total_monto],
        'ventas_minor_monto': [float(v) for v in ventas_minor_monto],
        'ventas_mayor_monto': [float(v) for v in ventas_mayor_monto],
        'ventas_total_units': ventas_total_units,
        'ventas_minor_units': ventas_minor_units,
        'ventas_mayor_units': ventas_mayor_units,
        'ganancias': [float(v) for v in ganancias_total],
        'costes': [float(v) for v in costes_total_con_fijos],
        'costes_variables': [float(v) for v in costos_total],
        'costos_fijos': [float(v) for v in costos_fijos_total],
        'cortes': cortes_count,
        'confecciones': confecciones_count,
        'devoluciones': devoluciones_count,
        'cambios': cambios_count,
        'unidades_stock_local': unidades_stock_local,
    }

    totals = {
        'ventas_total_monto': sum(ventas_total_monto),
        'ventas_minor_monto': sum(ventas_minor_monto),
        'ventas_mayor_monto': sum(ventas_mayor_monto),
        'ventas_total_units': sum(ventas_total_units),
        'ventas_minor_units': sum(ventas_minor_units),
        'ventas_mayor_units': sum(ventas_mayor_units),
        'ganancias': sum(ganancias_total),
        'costes': sum(costes_total_con_fijos),
        'costes_variables': sum(costos_total),
        'costos_fijos': sum(costos_fijos_total),
        'cortes': sum(cortes_count),
        'confecciones': sum(confecciones_count),
        'devoluciones': sum(devoluciones_count),
        'cambios': sum(cambios_count),
        # Inventario puntual: unidades en stock local al cierre de diciembre (no suma de meses).
        'unidades_stock_local': unidades_stock_local[11],
    }

    return {
        'labels': MONTH_NAMES[1:],
        'labels_full': MONTH_NAMES_FULL[1:],
        'series': series,
        'totals': totals,
    }


def _weekly_chart_series(year):
    """Un punto por semana para el gráfico principal.

    Semanas = bloques de 7 días desde el 1 de enero (la última puede tener menos de 7 días).
    Métricas de flujo: suman lo ocurrido en esos días.
    ``unidades_stock_local``: inventario al cierre del último día del bloque (aprox.).
    """
    tz = timezone.get_current_timezone()
    start_local = datetime(year, 1, 1, 0, 0, 0, tzinfo=tz)
    end_local = datetime(year + 1, 1, 1, 0, 0, 0, tzinfo=tz)
    ndays = (date(year + 1, 1, 1) - date(year, 1, 1)).days
    nweeks = (ndays + 6) // 7

    labels_short = []
    labels_iso = []
    for w in range(nweeks):
        d_start = date(year, 1, 1) + timedelta(days=w * 7)
        d_end = min(d_start + timedelta(days=6), date(year, 12, 31))
        labels_iso.append(d_start.isoformat())
        if d_start.month == d_end.month:
            labels_short.append(f'{d_start.day}–{d_end.day} {MONTH_NAMES[d_end.month]}')
        else:
            labels_short.append(
                f'{d_start.day} {MONTH_NAMES[d_start.month]}–{d_end.day} {MONTH_NAMES[d_end.month]}'
            )

    def _day_idx(dt):
        if not dt:
            return None
        if getattr(dt, 'tzinfo', None) is not None:
            dt = dt.astimezone(tz)
        else:
            dt = timezone.make_aware(dt, tz)
        if dt.year != year:
            return None
        idx = (dt.date() - date(year, 1, 1)).days
        if idx < 0 or idx >= ndays:
            return None
        return idx

    def _zeros_nw():
        return [0 for _ in range(nweeks)]

    def _dec_zeros_nw():
        return [Decimal('0') for _ in range(nweeks)]

    ventas_total_monto = _dec_zeros_nw()
    ventas_minor_monto = _dec_zeros_nw()
    ventas_mayor_monto = _dec_zeros_nw()
    ventas_total_units = _zeros_nw()
    ventas_minor_units = _zeros_nw()
    ventas_mayor_units = _zeros_nw()
    costos_total = _dec_zeros_nw()
    cortes_count = _zeros_nw()
    confecciones_count = _zeros_nw()
    devoluciones_count = _zeros_nw()
    cambios_count = _zeros_nw()

    pedidos_qs = (
        Pedido.objects
        .filter(fecha_creacion__gte=start_local, fecha_creacion__lt=end_local)
        .select_related('cliente')
        .only('fecha_creacion', 'monto_total', 'cliente__es_mayorista')
    )
    for p in pedidos_qs.iterator():
        idx = _day_idx(p.fecha_creacion)
        if idx is None:
            continue
        wk = idx // 7
        monto = p.monto_total or Decimal('0')
        ventas_total_monto[wk] += monto
        if p.cliente_id and getattr(p.cliente, 'es_mayorista', False):
            ventas_mayor_monto[wk] += monto
        else:
            ventas_minor_monto[wk] += monto

    dp_qs = (
        DetallePedido.objects
        .filter(pedido__fecha_creacion__gte=start_local, pedido__fecha_creacion__lt=end_local)
        .select_related('pedido__cliente')
        .only('id', 'pedido__fecha_creacion', 'pedido__cliente__es_mayorista')
    )
    for d in dp_qs.iterator():
        idx = _day_idx(d.pedido.fecha_creacion)
        if idx is None:
            continue
        wk = idx // 7
        ventas_total_units[wk] += 1
        if d.pedido.cliente_id and getattr(d.pedido.cliente, 'es_mayorista', False):
            ventas_mayor_units[wk] += 1
        else:
            ventas_minor_units[wk] += 1

    dolar = TipoCambio.dolar_actual()
    modelo_insumo_cache: dict = {}
    costos_qs = (
        DetallePedido.objects
        .filter(
            pedido__fecha_creacion__gte=start_local,
            pedido__fecha_creacion__lt=end_local,
            is_deleted=False,
        )
        .select_related('pedido', 'unidad_fisica__modelo')
        .prefetch_related('unidad_fisica__modelo__modelo_insumos__insumo')
    )
    for d in costos_qs.iterator(chunk_size=500):
        idx = _day_idx(d.pedido.fecha_creacion)
        if idx is None:
            continue
        wk = idx // 7
        ins, cr, cf = triple_costos_detalle_reporte(d, dolar, modelo_insumo_cache)
        costos_total[wk] += ins + cr + cf

    ganancias_total = [
        ventas_total_monto[i] - costos_total[i] for i in range(nweeks)
    ]

    cortes_qs = UnidadFisica.objects.filter(fecha_corte__gte=start_local, fecha_corte__lt=end_local).only('fecha_corte')
    for u in cortes_qs.iterator():
        idx = _day_idx(u.fecha_corte)
        if idx is None:
            continue
        cortes_count[idx // 7] += 1

    confecciones_qs = UnidadFisica.objects.filter(fecha_confeccion__gte=start_local, fecha_confeccion__lt=end_local).only('fecha_confeccion')
    for u in confecciones_qs.iterator():
        idx = _day_idx(u.fecha_confeccion)
        if idx is None:
            continue
        confecciones_count[idx // 7] += 1

    mov_week = defaultdict(set)
    mov_qs = (
        MovimientoEnvio.objects
        .filter(
            pedido__fecha_creacion__gte=start_local,
            pedido__fecha_creacion__lt=end_local,
            estado__in=['DEVOLUCION', 'CAMBIO', 'CAMBIO_ENVIAR', 'CAMBIO_EN_CAMINO', 'CAMBIO_ENTREGADO'],
        )
        .select_related('pedido')
        .only('pedido__fecha_creacion', 'pedido_id', 'estado')
    )
    for m in mov_qs.iterator():
        idx = _day_idx(m.pedido.fecha_creacion)
        if idx is None:
            continue
        wk = idx // 7
        estado = 'DEVOLUCION' if m.estado == 'DEVOLUCION' else 'CAMBIO'
        mov_week[(wk, estado)].add(m.pedido_id)

    for (wk, estado), pids in mov_week.items():
        if estado == 'DEVOLUCION':
            devoluciones_count[wk] = len(pids)
        elif estado == 'CAMBIO':
            cambios_count[wk] = len(pids)

    def _aware_local(dt):
        if not dt:
            return None
        if timezone.is_naive(dt):
            return timezone.make_aware(dt, tz)
        return dt.astimezone(tz)

    detalle_activo_en_unidad = DetallePedido.objects.filter(
        unidad_fisica_id=OuterRef('pk'),
        is_deleted=False,
    )
    stock_rows = (
        UnidadFisica.objects.filter(is_deleted=False, fecha_stock__isnull=False, fecha_stock__lt=end_local)
        .filter(Q(fecha_vendido__isnull=True) | Q(fecha_vendido__gte=start_local))
        .filter(deposito__isnull=True, pedido__isnull=True)
        .annotate(_det_activo=Exists(detalle_activo_en_unidad))
        .filter(_det_activo=False)
        .values_list('fecha_stock', 'fecha_vendido')
    )
    # Sweep-line: O(n log n + m) instead of O(n*m)
    events = []  # (timestamp, delta)
    for fs, fv in stock_rows:
        fs_l = _aware_local(fs)
        if fs_l is None:
            continue
        events.append((fs_l, +1))
        if fv:
            fv_l = _aware_local(fv)
            if fv_l is not None:
                events.append((fv_l, -1))
    events.sort(key=lambda x: x[0])

    unidades_stock_local = _zeros_nw()
    active = 0
    ei = 0
    for w in range(nweeks):
        last_day_idx = min((w + 1) * 7 - 1, ndays - 1)
        d0 = date(year, 1, 1) + timedelta(days=last_day_idx)
        end_d = datetime(d0.year, d0.month, d0.day, 23, 59, 59, 999999, tzinfo=tz)
        while ei < len(events) and events[ei][0] <= end_d:
            active += events[ei][1]
            ei += 1
        unidades_stock_local[w] = active

    series = {
        'ventas_total_monto': [float(v) for v in ventas_total_monto],
        'ventas_minor_monto': [float(v) for v in ventas_minor_monto],
        'ventas_mayor_monto': [float(v) for v in ventas_mayor_monto],
        'ventas_total_units': ventas_total_units,
        'ventas_minor_units': ventas_minor_units,
        'ventas_mayor_units': ventas_mayor_units,
        'ganancias': [float(v) for v in ganancias_total],
        'costes': [float(v) for v in costos_total],
        'cortes': cortes_count,
        'confecciones': confecciones_count,
        'devoluciones': devoluciones_count,
        'cambios': cambios_count,
        'unidades_stock_local': unidades_stock_local,
    }

    return {
        'labels_short': labels_short,
        'labels_iso': labels_iso,
        'series': series,
        'nweeks': nweeks,
    }


def _movimientos_por_mes(year, start_local, end_local):
    """Devuelve { (mes, estado_agrupado): set(pedido_ids) } para el año.

    Agrupa CAMBIO*/DEVOLUCION en las dos categorías que usa el reporte.
    """
    result = defaultdict(set)
    qs = (
        MovimientoEnvio.objects
        .filter(
            pedido__fecha_creacion__gte=start_local,
            pedido__fecha_creacion__lt=end_local,
            estado__in=['DEVOLUCION', 'CAMBIO', 'CAMBIO_ENVIAR', 'CAMBIO_EN_CAMINO', 'CAMBIO_ENTREGADO'],
        )
        .select_related('pedido')
        .only('pedido__fecha_creacion', 'pedido_id', 'estado')
    )
    tz = timezone.get_current_timezone()
    for m in qs.iterator():
        dt = m.pedido.fecha_creacion
        if getattr(dt, 'tzinfo', None) is not None:
            dt = dt.astimezone(tz)
        if not dt or dt.year != year:
            continue
        mes = dt.month
        estado = 'DEVOLUCION' if m.estado == 'DEVOLUCION' else 'CAMBIO'
        result[(mes, estado)].add(m.pedido_id)
    return result


@login_required
@permiso_required('reportes.ver')
def reports_dashboard(request):
    """Main reports page with profit margins, sales trends, taller performance."""

    now = timezone.now()
    try:
        year = int(request.GET.get('year', now.year))
    except (TypeError, ValueError):
        year = now.year

    # Años disponibles según datos de pedidos + corte + confección
    years_set = set()
    for qs in (
        Pedido.objects.dates('fecha_creacion', 'year'),
        UnidadFisica.objects.filter(fecha_corte__isnull=False).dates('fecha_corte', 'year'),
        UnidadFisica.objects.filter(fecha_confeccion__isnull=False).dates('fecha_confeccion', 'year'),
    ):
        # `dates()` puede incluir `None` si hay registros con fecha NULL.
        for d in qs:
            if d:
                years_set.add(d.year)
    years_set.add(now.year)
    years_set.add(year)
    available_years = sorted(years_set, reverse=True)

    annual = _annual_series(year)
    weekly_chart = _weekly_chart_series(year)

    # ─── Profit per model ───
    modelos = list(
        Modelo.objects.annotate(
            total_unidades=Count('unidades', filter=Q(unidades__is_deleted=False)),
            unidades_vendidas=Count('unidades', filter=Q(unidades__estado_produccion='VENDIDO', unidades__is_deleted=False, unidades__es_arreglo=False)),
            costo_promedio=Avg(
                F('unidades__costo_corte_real') + F('unidades__costo_confeccion_real'),
                filter=Q(unidades__is_deleted=False),
                output_field=DecimalField()
            ),
            ingreso_total=Coalesce(
                Sum('unidades__detallepedido__precio_final_cobrado',
                    filter=Q(
                        unidades__is_deleted=False,
                        unidades__detallepedido__is_deleted=False,
                        unidades__detallepedido__tipo_item='VENTA',
                    )),
                0, output_field=DecimalField()
            ),
            costo_talleres_vendidos=Coalesce(
                Sum(
                    F('unidades__costo_corte_real') + F('unidades__costo_confeccion_real'),
                    filter=Q(unidades__estado_produccion='VENDIDO', unidades__is_deleted=False, unidades__es_arreglo=False),
                    output_field=DecimalField()
                ),
                0, output_field=DecimalField()
            ),
            costo_corte_vendido=Coalesce(
                Sum(
                    'unidades__costo_corte_real',
                    filter=Q(unidades__estado_produccion='VENDIDO', unidades__is_deleted=False, unidades__es_arreglo=False),
                    output_field=DecimalField(),
                ),
                0, output_field=DecimalField(),
            ),
            costo_confeccion_vendido=Coalesce(
                Sum(
                    'unidades__costo_confeccion_real',
                    filter=Q(unidades__estado_produccion='VENDIDO', unidades__is_deleted=False, unidades__es_arreglo=False),
                    output_field=DecimalField(),
                ),
                0, output_field=DecimalField(),
            ),
        ).select_related('taller_corte', 'taller_confeccion').prefetch_related('modelo_insumos__insumo')
    )
    modelos_por_pk = {m.pk: m for m in modelos}

    # Cache dolar once — avoids N queries via insumo.costo_ars
    dolar = TipoCambio.dolar_actual()

    def _costo_insumos(m):
        """Inline calc using prefetch cache + cached dolar."""
        total = Decimal('0')
        for mi in m.modelo_insumos.all():  # hits prefetch cache
            c = mi.insumo.costo_unitario * dolar if mi.insumo.moneda == 'USD' else mi.insumo.costo_unitario
            total += mi.cantidad * c
        return total

    # Calculate margin for each model (including insumos cost)
    modelo_stats = []

    for m in modelos:
        # Costo total: insumos + talleres (corte + confección)
        costo_insumos_total = _costo_insumos(m) * m.unidades_vendidas if m.unidades_vendidas > 0 else Decimal('0')
        costo_total = costo_insumos_total + m.costo_talleres_vendidos
        ganancia = m.ingreso_total - costo_total
        margen = (ganancia / m.ingreso_total * 100) if m.ingreso_total else 0
        modelo_stats.append({
            'modelo': m,
            'ingreso': m.ingreso_total,
            'costo': costo_total,
            'costo_insumos': costo_insumos_total,
            'costo_corte': m.costo_corte_vendido,
            'costo_confeccion': m.costo_confeccion_vendido,
            'ganancia': ganancia,
            'margen': round(margen, 1),
        })

    # KPI agregados: sumar por líneas vendidas (+ manuales sin unidad si aplica)
    total_costos = Decimal('0')
    total_costos_insumos = Decimal('0')
    total_costos_corte = Decimal('0')
    total_costos_confeccion = Decimal('0')
    detalles_kpi = (
        DetallePedido.objects
        .filter(
            is_deleted=False,
            tipo_item='VENTA',
        )
        .filter(
            Q(unidad_fisica__estado_produccion='VENDIDO', unidad_fisica__is_deleted=False)
            | Q(costo_insumos_manual__gt=0)
            | Q(costo_corte_manual__gt=0)
            | Q(costo_confeccion_manual__gt=0)
        )
        .select_related('unidad_fisica__modelo')
        .prefetch_related('unidad_fisica__modelo__modelo_insumos__insumo')
    )
    modelo_insumo_cache_kpi: dict = {}
    for d in detalles_kpi:
        ins, cr, cf = triple_costos_detalle_reporte(d, dolar, modelo_insumo_cache_kpi)
        total_costos_insumos += ins
        total_costos_corte += cr
        total_costos_confeccion += cf
        total_costos += ins + cr + cf

    modelo_stats.sort(key=lambda x: x['ganancia'], reverse=True)

    # ─── Sales by month (last 6 months) ───
    # Usar Python para agrupar (evita problemas con TruncMonth en MySQL sin timezone support)
    six_months_ago = timezone.now() - timezone.timedelta(days=180)
    pedidos_mes = Pedido.objects.filter(
        fecha_creacion__gte=six_months_ago,
        is_deleted=False
    ).select_related().values('fecha_creacion', 'monto_total')
    
    # Agrupar por mes en Python
    ventas_por_mes = defaultdict(lambda: {'total_pedidos': 0, 'total_monto': Decimal('0')})
    for p in pedidos_mes:
        # Convertir a hora local si es timezone-aware
        fecha = p['fecha_creacion']
        if fecha.tzinfo is not None:
            fecha = fecha.astimezone(timezone.get_current_timezone())
        mes_key = fecha.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        ventas_por_mes[mes_key]['total_pedidos'] += 1
        ventas_por_mes[mes_key]['total_monto'] += p['monto_total'] or Decimal('0')
    
    # Convertir a lista ordenada
    ventas_mensuales = sorted([
        {'mes': mes, **data} 
        for mes, data in ventas_por_mes.items()
    ], key=lambda x: x['mes'])

    # ─── Taller performance ───
    taller_stats = Taller.objects.annotate(
        total_cortes=Count('cortes', filter=Q(cortes__is_deleted=False)),
        total_confecciones=Count('confecciones', filter=Q(confecciones__is_deleted=False)),
        costo_cortes_total=Coalesce(Sum('cortes__costo_corte_real', filter=Q(cortes__is_deleted=False)), 0, output_field=DecimalField()),
        costo_confecciones_total=Coalesce(Sum('confecciones__costo_confeccion_real', filter=Q(confecciones__is_deleted=False)), 0, output_field=DecimalField()),
    )

    # ─── Stock turnover (stock disponible local) ───
    from produccion.models import q_stock_disponible_local
    stock_modelo_ids = list(
        UnidadFisica.objects.filter(q_stock_disponible_local())
        .values_list('modelo_id', flat=True)
    )
    total_stock = len(stock_modelo_ids)
    stock_conteo = Counter(stock_modelo_ids)
    total_vendidas = UnidadFisica.objects.filter(estado_produccion='VENDIDO', es_arreglo=False).count()

    # ─── Sales by canal ───
    canal_stats = CanalVenta.objects.annotate(
        num_pedidos=Count('pedido', filter=Q(pedido__is_deleted=False)),
        total_ventas=Coalesce(Sum('pedido__monto_total', filter=Q(pedido__is_deleted=False)), 0, output_field=DecimalField()),
    )

    # ─── Totals ───
    total_ingresos = Pedido.objects.aggregate(
        total=Coalesce(Sum('monto_total'), 0, output_field=DecimalField())
    )['total']
    
    # total_costos se calcula ya en la iteración anterior sobre modelos_stats
    ganancia_total = total_ingresos - total_costos

    # ─── Valor del stock actual (reuse modelos already fetched) ───
    valor_venta_stock = Decimal('0')
    valor_costo_stock = Decimal('0')
    for pk, qty in stock_conteo.items():
        m = modelos_por_pk.get(pk)
        if m:
            valor_venta_stock += m.precio_lista * qty
            valor_costo_stock += (_costo_insumos(m) + m.costo_talleres) * qty

    # ─── Ranking de ventas por nombre de modelo (agregado por talle) ───
    ranking_qs = (
        Modelo.objects
        .filter(
            unidades__estado_produccion='VENDIDO',
            unidades__is_deleted=False,
            unidades__es_arreglo=False,
        )
        .values('nombre')
        .annotate(
            total_vendidas=Count('unidades'),
            en_stock=Count('unidades', filter=Q(
                unidades__estado_produccion='STOCK',
                unidades__is_deleted=False,
                unidades__deposito__isnull=True,
                unidades__pedido__isnull=True,
            )),
        )
        .order_by('-total_vendidas')
    )
    ranking_modelos = list(ranking_qs)
    max_vendidas = ranking_modelos[0]['total_vendidas'] if ranking_modelos else 0

    initial_currency = 'usd' if str(request.GET.get('cur', '')).lower() == 'usd' else 'ars'
    try:
        tc_f = float(dolar)
    except (TypeError, ValueError):
        tc_f = 1.0

    return render(request, 'ventas/reportes.html', {
        'modelo_stats': modelo_stats,
        'ventas_mensuales': ventas_mensuales,
        'taller_stats': taller_stats,
        'canal_stats': canal_stats,
        'total_stock': total_stock,
        'total_vendidas': total_vendidas,
        'total_ingresos': total_ingresos,
        'total_costos': total_costos,
        'total_costos_insumos': total_costos_insumos,
        'total_costos_corte': total_costos_corte,
        'total_costos_confeccion': total_costos_confeccion,
        'ganancia_total': ganancia_total,
        'valor_venta_stock': valor_venta_stock,
        'valor_costo_stock': valor_costo_stock,
        # Nuevos: gráfico anual y selector
        'selected_year': year,
        'available_years': available_years,
        'annual_totals': annual['totals'],
        'chart_labels_short_json': json.dumps(weekly_chart['labels_short']),
        'chart_labels_iso_json': json.dumps(weekly_chart['labels_iso']),
        'chart_series_json': json.dumps(weekly_chart['series']),
        'tipo_cambio_ars_por_usd': tc_f,
        'reportes_initial_currency': initial_currency,
        'reportes_money_init': {'tc': tc_f, 'cur': initial_currency},
        # Ranking de ventas por modelo
        'ranking_modelos': ranking_modelos,
        'max_vendidas_ranking': max_vendidas,
    })


@login_required
@permiso_required('reportes.ver')
def report_mes_detalle(request):
    """Devuelve detalle de ventas y costos por mes (para drill-down en /reportes/)."""
    now = timezone.now()
    try:
        year = int(request.GET.get('year', now.year))
    except (TypeError, ValueError):
        year = now.year
    try:
        month = int(request.GET.get('month', now.month))
    except (TypeError, ValueError):
        month = now.month
    month = max(1, min(12, month))

    tz = timezone.get_current_timezone()
    start_local = datetime(year, month, 1, 0, 0, 0, tzinfo=tz)
    if month == 12:
        end_local = datetime(year + 1, 1, 1, 0, 0, 0, tzinfo=tz)
    else:
        end_local = datetime(year, month + 1, 1, 0, 0, 0, tzinfo=tz)

    dolar = TipoCambio.dolar_actual()

    pedidos = (
        Pedido.objects
        .filter(fecha_creacion__gte=start_local, fecha_creacion__lt=end_local, is_deleted=False)
        .select_related('cliente', 'canal', 'metodo_pago')
        .prefetch_related(
            Prefetch(
                'items',
                queryset=DetallePedido.objects.filter(is_deleted=False).select_related(
                    'metodo_pago', 'unidad_fisica__modelo',
                ).prefetch_related('unidad_fisica__modelo__modelo_insumos__insumo'),
            ),
        )
        .order_by('fecha_creacion', 'id')
    )

    rows = []
    totals = {
        'ingresos': Decimal('0'),
        'insumos': Decimal('0'),
        'corte': Decimal('0'),
        'confeccion': Decimal('0'),
        'costos': Decimal('0'),
        'ganancia': Decimal('0'),
        'pedidos': 0,
        'unidades': 0,
    }

    for p in pedidos:
        ingreso = p.monto_total or Decimal('0')
        costo_corte = Decimal('0')
        costo_confeccion = Decimal('0')
        costo_insumos = Decimal('0')
        unidades = 0

        modelo_insumo_cache = {}
        for it in p.items.all():
            if getattr(it, 'is_deleted', False):
                continue
            if getattr(it, 'unidad_fisica_id', None):
                unidades += 1
            ins_i, cr_i, cf_i = triple_costos_detalle_reporte(it, dolar, modelo_insumo_cache)
            costo_insumos += ins_i
            costo_corte += cr_i
            costo_confeccion += cf_i

        costo_total = costo_insumos + costo_corte + costo_confeccion
        ganancia = ingreso - costo_total

        totals['ingresos'] += ingreso
        totals['insumos'] += costo_insumos
        totals['corte'] += costo_corte
        totals['confeccion'] += costo_confeccion
        totals['costos'] += costo_total
        totals['ganancia'] += ganancia
        totals['pedidos'] += 1
        totals['unidades'] += unidades

        rows.append({
            'pedido_id': p.id,
            'fecha': p.fecha_creacion.astimezone(tz).strftime('%d/%m/%Y %H:%M') if p.fecha_creacion else '',
            'cliente': (p.cliente.nombre if getattr(p, 'cliente_id', None) else ''),
            'mayorista': bool(getattr(getattr(p, 'cliente', None), 'es_mayorista', False)),
            'canal': (p.canal.nombre if getattr(p, 'canal_id', None) else ''),
            'metodo_pago': _metodo_pago_display_pedido(p),
            'ingreso': float(ingreso),
            'costo_insumos': float(costo_insumos),
            'costo_corte': float(costo_corte),
            'costo_confeccion': float(costo_confeccion),
            'costo_total': float(costo_total),
            'ganancia': float(ganancia),
            'unidades': unidades,
            'url': reverse('ventas:pedido_detail', kwargs={'pk': p.id}),
        })

    # Decimals -> floats for JSON
    payload = {
        'year': year,
        'month': month,
        'label': f'{MONTH_NAMES_FULL[month]} {year}',
        'totals': {
            'ingresos': float(totals['ingresos']),
            'insumos': float(totals['insumos']),
            'corte': float(totals['corte']),
            'confeccion': float(totals['confeccion']),
            'costos': float(totals['costos']),
            'ganancia': float(totals['ganancia']),
            'pedidos': totals['pedidos'],
            'unidades': totals['unidades'],
        },
        'rows': rows,
    }
    return JsonResponse(payload)


@login_required
@permiso_required('reportes.exportar')
def report_export(request):
    """Export full report as CSV."""
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="reporte_completo.csv"'
    response.write('\ufeff')
    writer = csv.writer(response, delimiter=';')

    # Rentabilidad por modelo
    writer.writerow(['=== RENTABILIDAD POR MODELO ==='])
    writer.writerow(['Modelo', 'Talle', 'Color', 'Precio Lista', 'Unidades Vendidas', 'Ingreso Total', 'Costo Total', 'Ganancia', 'Margen %'])
    modelos = Modelo.objects.annotate(
        unidades_vendidas=Count('unidades', filter=Q(unidades__estado_produccion='VENDIDO', unidades__is_deleted=False)),
        ingreso_total=Coalesce(Sum('unidades__detallepedido__precio_final_cobrado', filter=Q(unidades__is_deleted=False, unidades__detallepedido__is_deleted=False)), 0, output_field=DecimalField()),
        costo_total=Coalesce(
            Sum(F('unidades__costo_corte_real') + F('unidades__costo_confeccion_real'),
                filter=Q(unidades__estado_produccion='VENDIDO', unidades__is_deleted=False), output_field=DecimalField()),
            0, output_field=DecimalField()
        ),
    )
    for m in modelos.iterator():
        ganancia = m.ingreso_total - m.costo_total
        margen = (ganancia / m.ingreso_total * 100) if m.ingreso_total else 0
        writer.writerow([m.nombre, m.talle, m.color, m.precio_lista, m.unidades_vendidas, m.ingreso_total, m.costo_total, ganancia, f'{margen:.1f}%'])

    writer.writerow([])
    writer.writerow(['=== VENTAS POR CANAL ==='])
    writer.writerow(['Canal', 'Pedidos', 'Monto Total'])
    for c in CanalVenta.objects.annotate(num_pedidos=Count('pedido'), total=Coalesce(Sum('pedido__monto_total'), 0, output_field=DecimalField())):
        writer.writerow([c.nombre, c.num_pedidos, c.total])

    return response


@login_required
@permiso_required('reportes.ver')
def report_comparacion(request):
    """Sales comparison between years and months with interactive charts."""
    now = timezone.now()
    
    # ── Parse filter params ──
    year_a = int(request.GET.get('year_a', now.year))
    year_b = int(request.GET.get('year_b', now.year - 1))
    
    # Get available years from data
    years_qs = Pedido.objects.dates('fecha_creacion', 'year', order='DESC')
    available_years = sorted(set([d.year for d in years_qs] + [now.year]), reverse=True)
    if not available_years:
        available_years = [now.year, now.year - 1]
    
    # ── Monthly sales aggregation for both years ──
    monthly_data = (
        Pedido.objects
        .filter(fecha_creacion__year__in=[year_a, year_b])
        .annotate(
            year=ExtractYear('fecha_creacion'),
            month=ExtractMonth('fecha_creacion'),
        )
        .values('year', 'month')
        .annotate(
            total_pedidos=Count('id'),
            total_monto=Coalesce(Sum('monto_total'), Decimal('0'), output_field=DecimalField()),
        )
        .order_by('year', 'month')
    )
    
    # Build lookup: {year: {month: {pedidos, monto}}}
    data_by_year = defaultdict(lambda: defaultdict(lambda: {'pedidos': 0, 'monto': Decimal('0')}))
    for row in monthly_data:
        data_by_year[row['year']][row['month']] = {
            'pedidos': row['total_pedidos'],
            'monto': row['total_monto'],
        }
    
    # Build comparison table (12 months)
    meses_comparacion = []
    for m in range(1, 13):
        a = data_by_year[year_a].get(m, {'pedidos': 0, 'monto': Decimal('0')})
        b = data_by_year[year_b].get(m, {'pedidos': 0, 'monto': Decimal('0')})
        diff_monto = a['monto'] - b['monto']
        diff_pct = ((diff_monto / b['monto']) * 100) if b['monto'] else None
        meses_comparacion.append({
            'mes': MONTH_NAMES[m],
            'mes_num': m,
            'year_a_pedidos': a['pedidos'],
            'year_a_monto': a['monto'],
            'year_b_pedidos': b['pedidos'],
            'year_b_monto': b['monto'],
            'diff_monto': diff_monto,
            'diff_pct': round(float(diff_pct), 1) if diff_pct is not None else None,
        })
    
    # Totals
    total_a = sum(m['year_a_monto'] for m in meses_comparacion)
    total_b = sum(m['year_b_monto'] for m in meses_comparacion)
    total_diff = total_a - total_b
    total_diff_pct = ((total_diff / total_b) * 100) if total_b else None
    
    pedidos_a = sum(m['year_a_pedidos'] for m in meses_comparacion)
    pedidos_b = sum(m['year_b_pedidos'] for m in meses_comparacion)
    
    # ── Chart data (JSON for inline chart) ──
    chart_labels = [m['mes'] for m in meses_comparacion]
    chart_year_a = [float(m['year_a_monto']) for m in meses_comparacion]
    chart_year_b = [float(m['year_b_monto']) for m in meses_comparacion]
    
    # ── Per-canal comparison for selected years ──
    canal_data = (
        Pedido.objects
        .filter(fecha_creacion__year__in=[year_a, year_b])
        .annotate(year=ExtractYear('fecha_creacion'))
        .values('year', 'canal__nombre', 'canal__color')
        .annotate(
            total_pedidos=Count('id'),
            total_monto=Coalesce(Sum('monto_total'), Decimal('0'), output_field=DecimalField()),
        )
        .order_by('canal__nombre', 'year')
    )
    
    canal_comparison = defaultdict(lambda: {'color': '#6366f1', 'year_a': {'pedidos': 0, 'monto': Decimal('0')}, 'year_b': {'pedidos': 0, 'monto': Decimal('0')}})
    for row in canal_data:
        key = row['canal__nombre']
        canal_comparison[key]['color'] = row['canal__color']
        year_key = 'year_a' if row['year'] == year_a else 'year_b'
        canal_comparison[key][year_key] = {
            'pedidos': row['total_pedidos'],
            'monto': row['total_monto'],
        }
    
    canales_comparacion = []
    for nombre, data in sorted(canal_comparison.items()):
        diff = data['year_a']['monto'] - data['year_b']['monto']
        canales_comparacion.append({
            'nombre': nombre,
            'color': data['color'],
            'year_a_pedidos': data['year_a']['pedidos'],
            'year_a_monto': data['year_a']['monto'],
            'year_b_pedidos': data['year_b']['pedidos'],
            'year_b_monto': data['year_b']['monto'],
            'diff': diff,
        })
    
    # ── Month-over-month for current year ──
    mom_data = []
    for i in range(1, 13):
        curr = data_by_year[year_a].get(i, {'pedidos': 0, 'monto': Decimal('0')})
        prev = data_by_year[year_a].get(i - 1, {'pedidos': 0, 'monto': Decimal('0')}) if i > 1 else {'pedidos': 0, 'monto': Decimal('0')}
        diff = curr['monto'] - prev['monto']
        pct = ((diff / prev['monto']) * 100) if prev['monto'] else None
        mom_data.append({
            'mes': MONTH_NAMES[i],
            'monto': curr['monto'],
            'pedidos': curr['pedidos'],
            'diff': diff,
            'pct': round(float(pct), 1) if pct is not None else None,
        })
    
    return render(request, 'ventas/report_comparacion.html', {
        'year_a': year_a,
        'year_b': year_b,
        'available_years': available_years,
        'meses_comparacion': meses_comparacion,
        'total_a': total_a,
        'total_b': total_b,
        'total_diff': total_diff,
        'total_diff_pct': round(float(total_diff_pct), 1) if total_diff_pct is not None else None,
        'pedidos_a': pedidos_a,
        'pedidos_b': pedidos_b,
        'chart_labels_json': json.dumps(chart_labels),
        'chart_year_a_json': json.dumps(chart_year_a),
        'chart_year_b_json': json.dumps(chart_year_b),
        'canales_comparacion': canales_comparacion,
        'mom_data': mom_data,
    })


@login_required
@permiso_required('reportes.exportar')
def report_export_excel(request):
    """Exportar reporte completo como archivo Excel (.xlsx)."""
    wb = openpyxl.Workbook()

    header_font = Font(bold=True, color='FFFFFF', size=11)
    header_fill = PatternFill(start_color='4F46E5', end_color='4F46E5', fill_type='solid')
    thin_border = Border(
        left=Side(style='thin'), right=Side(style='thin'),
        top=Side(style='thin'), bottom=Side(style='thin'),
    )

    def _add_headers(ws, headers):
        for col, h in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col, value=h)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal='center')
            cell.border = thin_border

    dolar = TipoCambio.dolar_actual()

    # ─── Hoja 1: Rentabilidad por Modelo ──────────────────────
    ws1 = wb.active
    ws1.title = 'Rentabilidad'
    headers = ['Modelo', 'Talle', 'Color', 'Precio Lista', 'Vendidas', 'Ingreso', 'Costo Talleres', 'Costo Insumos', 'Ganancia', 'Margen %']
    _add_headers(ws1, headers)

    modelos = Modelo.objects.annotate(
        unidades_vendidas=Count('unidades', filter=Q(unidades__estado_produccion='VENDIDO')),
        ingreso_total=Coalesce(Sum('unidades__detallepedido__precio_final_cobrado'), 0, output_field=DecimalField()),
        costo_talleres_total=Coalesce(
            Sum(F('unidades__costo_corte_real') + F('unidades__costo_confeccion_real'),
                filter=Q(unidades__estado_produccion='VENDIDO'), output_field=DecimalField()),
            0, output_field=DecimalField()
        ),
    ).prefetch_related('modelo_insumos__insumo')

    for row_idx, m in enumerate(modelos, 2):
        costo_insumos = Decimal('0')
        for mi in m.modelo_insumos.all():
            c = mi.insumo.costo_unitario * dolar if mi.insumo.moneda == 'USD' else mi.insumo.costo_unitario
            costo_insumos += mi.cantidad * c
        costo_insumos_vendidas = costo_insumos * m.unidades_vendidas
        costo_total = costo_insumos_vendidas + m.costo_talleres_total
        ganancia = m.ingreso_total - costo_total
        margen = float(ganancia / m.ingreso_total * 100) if m.ingreso_total else 0

        for col, val in enumerate([m.nombre, m.talle, m.color, float(m.precio_lista),
                                   m.unidades_vendidas, float(m.ingreso_total),
                                   float(m.costo_talleres_total), float(costo_insumos_vendidas),
                                   float(ganancia), round(margen, 1)], 1):
            ws1.cell(row=row_idx, column=col, value=val).border = thin_border

    for col in range(1, len(headers) + 1):
        ws1.column_dimensions[openpyxl.utils.get_column_letter(col)].width = 15

    # ─── Hoja 2: Ventas por Canal ─────────────────────────────
    ws2 = wb.create_sheet('Ventas por Canal')
    headers2 = ['Canal', 'Pedidos', 'Monto Total']
    _add_headers(ws2, headers2)
    for row_idx, c in enumerate(
        CanalVenta.objects.annotate(
            num_pedidos=Count('pedido'),
            total=Coalesce(Sum('pedido__monto_total'), 0, output_field=DecimalField())
        ), 2
    ):
        for col, val in enumerate([c.nombre, c.num_pedidos, float(c.total)], 1):
            ws2.cell(row=row_idx, column=col, value=val).border = thin_border
    for col in range(1, 4):
        ws2.column_dimensions[openpyxl.utils.get_column_letter(col)].width = 20

    # ─── Hoja 3: Stock Actual (disponible local) ──────────────
    ws3 = wb.create_sheet('Stock')
    headers3 = ['Modelo', 'Talle', 'Color', 'Estado', 'Cantidad']
    _add_headers(ws3, headers3)
    stock_qs = (
        UnidadFisica.objects
        .filter(q_stock_disponible_local())
        .values('modelo__nombre', 'modelo__talle', 'modelo__color')
        .annotate(cantidad=Count('id'))
        .order_by('modelo__nombre', 'modelo__talle', 'modelo__color')
    )
    for row_idx, s in enumerate(stock_qs, 2):
        for col, val in enumerate([s['modelo__nombre'], s['modelo__talle'], s['modelo__color'],
                                   'Stock disponible (local)', s['cantidad']], 1):
            ws3.cell(row=row_idx, column=col, value=val).border = thin_border
    for col in range(1, 6):
        ws3.column_dimensions[openpyxl.utils.get_column_letter(col)].width = 18

    # ─── Respuesta ────────────────────────────────────────────
    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = 'attachment; filename="reporte_koux_flexible.xlsx"'
    wb.save(response)
    return response


@login_required
@permiso_required('reportes.ver')
def report_modelo_talles(request):
    """Devuelve desglose de ventas por talle para un modelo (nombre).

    GET params:
        nombre (str, required): nombre del modelo (ej: "Biker Pro")

    Returns JSON:
        { "nombre": str, "talles": [ { "talle": str, "vendidas": int, "en_stock": int }, ... ] }
    """
    nombre = request.GET.get('nombre', '').strip()
    if not nombre:
        return JsonResponse({'error': 'Falta parámetro "nombre"'}, status=400)

    talles = (
        Modelo.objects
        .filter(nombre=nombre)
        .values('talle')
        .annotate(
            vendidas=Count('unidades', filter=Q(
                unidades__estado_produccion='VENDIDO',
                unidades__is_deleted=False,
                unidades__es_arreglo=False,
            )),
            en_stock=Count('unidades', filter=Q(
                unidades__estado_produccion='STOCK',
                unidades__is_deleted=False,
                unidades__deposito__isnull=True,
                unidades__pedido__isnull=True,
            )),
        )
    )

    # Ordenar por talle usando orden natural (XXS < XS < S < M < L < XL < XXL < XXXL)
    talle_order = {t: i for i, t in enumerate(Modelo.TALLES_STANDARD)}
    talles_list = list(talles)
    talles_list.sort(key=lambda x: talle_order.get(x['talle'], 999))

    return JsonResponse({
        'nombre': nombre,
        'talles': [
            {'talle': t['talle'], 'vendidas': t['vendidas'], 'en_stock': t['en_stock']}
            for t in talles_list
        ],
    })
