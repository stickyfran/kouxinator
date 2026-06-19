"""Lógica para generación automática de alertas."""
from decimal import Decimal
from django.db.models import Count, Q, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone
from datetime import timedelta


def generar_alertas():
    """Genera notificaciones para stock bajo y retrasos en producción."""
    from .models import Notificacion, ConfiguracionAlerta
    from produccion.models import Modelo, UnidadFisica, Insumo

    config = ConfiguracionAlerta.load()
    count = 0

    # ─── Stock bajo por modelo (stock disponible local) ───────
    from produccion.models import q_stock_disponible_local
    modelos_con_stock = Modelo.objects.annotate(
        en_stock=Count('unidades', filter=q_stock_disponible_local('unidades__'))
    ).filter(en_stock__lt=config.stock_minimo_por_modelo)

    # Pre-fetch existing unread STOCK_BAJO notification titles to avoid N+1
    existing_stock_titles = set(
        Notificacion.objects.filter(tipo='STOCK_BAJO', leida=False).values_list('titulo', flat=True)
    )

    for modelo in modelos_con_stock:
        titulo = f'Stock bajo: {modelo}'
        if titulo not in existing_stock_titles:
            Notificacion.objects.create(
                tipo='STOCK_BAJO',
                titulo=titulo,
                mensaje=f'El modelo {modelo} tiene solo {modelo.en_stock} unidad(es) en stock '
                        f'(mínimo configurado: {config.stock_minimo_por_modelo}).',
                enlace=f'/produccion/modelos/',
            )
            count += 1

    # ─── Stock bajo de insumos ────────────────────────────────
    existing_insumo_titles = set(
        Notificacion.objects.filter(tipo='STOCK_BAJO', leida=False).values_list('titulo', flat=True)
    )
    # Annotate stock in a single query instead of N+1 property calls
    insumos_qs = Insumo.objects.filter(stock_minimo__gt=0).annotate(
        _entradas=Coalesce(Sum('movimientos__cantidad', filter=Q(movimientos__tipo='ENTRADA')), Decimal('0')),
        _salidas=Coalesce(Sum('movimientos__cantidad', filter=Q(movimientos__tipo='SALIDA')), Decimal('0')),
    )
    for insumo in insumos_qs:
        stock = insumo._entradas - insumo._salidas
        if stock < insumo.stock_minimo:
            titulo = f'Stock bajo insumo: {insumo.nombre}'
            if titulo not in existing_insumo_titles:
                Notificacion.objects.create(
                    tipo='STOCK_BAJO',
                    titulo=titulo,
                    mensaje=f'El insumo {insumo.nombre} tiene {stock} '
                            f'{insumo.get_unidad_medida_display()} en stock '
                            f'(mínimo: {insumo.stock_minimo}).',
                    enlace='/produccion/insumos/stock/',
                )
                count += 1

    # ─── Retrasos en producción ───────────────────────────────
    fecha_limite = timezone.now() - timedelta(days=config.dias_retraso_produccion)
    unidades_retrasadas = UnidadFisica.objects.filter(
        estado_produccion__in=['CORTE', 'CONFECCION'],
        fecha_actualizacion__lt=fecha_limite,
    ).select_related('modelo', 'taller_corte', 'taller_confeccion')

    # Pre-fetch existing unread RETRASO notification titles to avoid N+1
    existing_retraso_titles = set(
        Notificacion.objects.filter(tipo='RETRASO_PRODUCCION', leida=False).values_list('titulo', flat=True)
    )

    for unidad in unidades_retrasadas:
        titulo = f'Retraso unidad #{unidad.pk}'
        if titulo not in existing_retraso_titles:
            dias = (timezone.now() - unidad.fecha_actualizacion).days
            taller = unidad.taller_corte if unidad.estado_produccion == 'CORTE' else unidad.taller_confeccion
            Notificacion.objects.create(
                tipo='RETRASO_PRODUCCION',
                titulo=titulo,
                mensaje=f'La unidad #{unidad.pk} ({unidad.modelo}) lleva {dias} días en '
                        f'{unidad.get_estado_produccion_display()}'
                        f'{f" en {taller}" if taller else ""}. '
                        f'Máximo configurado: {config.dias_retraso_produccion} días.',
                enlace=f'/produccion/unidades/{unidad.pk}/editar/',
            )
            count += 1

    return count


def generar_alertas_fiscales():
    """
    Genera notificaciones VENCIMIENTO_FISCAL para vencimientos próximos (7 días).
    Requiere que fiscal/services/vencimientos.py tenga obtener_vencimientos_proximos().
    """
    from .models import Notificacion

    count = 0
    try:
        from fiscal.services.vencimientos import proximos_vencimientos
        vencimientos = proximos_vencimientos(meses=1)
    except (ImportError, AttributeError):
        # Module exists but function may not be available yet
        return 0
    except Exception as e:
        logger = __import__('logging').getLogger('koux_flexible.notificaciones')
        logger.warning(f'Error generando alertas fiscales: {e}')
        return 0

    existing_titles = set(
        Notificacion.objects.filter(
            tipo='VENCIMIENTO_FISCAL', leida=False
        ).values_list('titulo', flat=True)
    )

    now = timezone.now().date()
    for v in vencimientos:
        fecha_vto = v.get('fecha_vto')
        if not fecha_vto:
            continue
        dias = (fecha_vto - now).days
        titulo = f'Vence {v["nombre"]}'
        if titulo in existing_titles:
            continue
        Notificacion.objects.create(
            tipo='VENCIMIENTO_FISCAL',
            titulo=titulo,
            mensaje=f'{v["nombre"]} vence el {fecha_vto.strftime("%d/%m/%Y")} '
                    f'(en {dias} día{"s" if dias != 1 else ""}).',
            enlace='/fiscal/',
        )
        count += 1

    return count
