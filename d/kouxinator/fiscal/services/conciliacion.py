"""
fiscal/services/conciliacion.py — Conciliación automática de retenciones.

Vincula retenciones sufridas (RetencionSufrida) con comprobantes
de compra (ComprobanteCompra) por coincidencia de CUIT + fecha + monto.

También permite marcar retenciones como aplicadas en DDJJ.
"""

import logging
from decimal import Decimal

from django.db.models import Q, Sum

from fiscal.models import RetencionSufrida, ComprobanteCompra

logger = logging.getLogger(__name__)


def conciliar_retenciones(periodo: str = None) -> dict:
    """
    Busca retenciones sin conciliar y las vincula con comprobantes de compra.

    Criterios de match:
      1. CUIT agente == CUIT emisor
      2. Fecha retención dentro del rango ±15 días de fecha_emision del cbte
      3. Tipo impuesto coincide con campo de retención del cbte

    Args:
        periodo: 'YYYY-MM' (si None, concilia todas las pendientes)

    Returns:
        dict con estadísticas: conciliadas, sin_match, errores
    """
    stats = {
        'conciliadas': 0,
        'sin_match': 0,
        'ya_conciliadas': 0,
        'errores': 0,
    }

    qs = RetencionSufrida.objects.filter(
        comprobante_compra__isnull=True,
    )

    if periodo:
        anio = int(periodo[:4])
        mes = int(periodo[5:])
        qs = qs.filter(fecha__year=anio, fecha__month=mes)

    retenciones = qs.select_related('jurisdiccion')

    for r in retenciones:
        try:
            if r.comprobante_compra is not None:
                stats['ya_conciliadas'] += 1
                continue

            # Buscar comprobante candidato
            from datetime import timedelta
            fecha_desde = r.fecha - timedelta(days=15)
            fecha_hasta = r.fecha + timedelta(days=15)

            candidatos = ComprobanteCompra.objects.filter(
                cuit_emisor=r.cuit_agente,
                fecha_emision__gte=fecha_desde,
                fecha_emision__lte=fecha_hasta,
            )

            # Filtrar por tipo de impuesto → campo de retención en cbte
            match = None
            for cbte in candidatos:
                if r.tipo_impuesto == 'IVA' and cbte.retenciones_iva > 0:
                    # Verificar monto similar (tolerancia 1%)
                    if _montos_coinciden(r.monto, cbte.retenciones_iva):
                        match = cbte
                        break
                elif r.tipo_impuesto == 'IIBB' and cbte.retenciones_iibb > 0:
                    if _montos_coinciden(r.monto, cbte.retenciones_iibb):
                        match = cbte
                        break
                elif r.tipo_impuesto == 'GAN' and cbte.retenciones_ganancias > 0:
                    if _montos_coinciden(r.monto, cbte.retenciones_ganancias):
                        match = cbte
                        break

            if match:
                r.comprobante_compra = match
                r.save(update_fields=['comprobante_compra'])
                stats['conciliadas'] += 1
                logger.info(
                    f'Conciliada retención #{r.pk} ({r.tipo_impuesto} ${r.monto}) '
                    f'con cbte compra #{match.pk} ({match.razon_social_emisor})'
                )
            else:
                stats['sin_match'] += 1

        except Exception as e:
            stats['errores'] += 1
            logger.warning(f'Error conciliando retención #{r.pk}: {e}')

    return stats


def _montos_coinciden(monto_a: Decimal, monto_b: Decimal, tolerancia: Decimal = Decimal('0.01')) -> bool:
    """Verifica si dos montos coinciden con tolerancia relativa del 1%."""
    if monto_a == 0 or monto_b == 0:
        return monto_a == monto_b
    diff = abs(monto_a - monto_b)
    base = max(abs(monto_a), abs(monto_b))
    return diff / base <= tolerancia


def marcar_aplicadas_ddjj(periodo: str, tipo_impuesto: str = None) -> int:
    """
    Marca retenciones del período como aplicadas en DDJJ.

    Args:
        periodo: 'YYYY-MM'
        tipo_impuesto: 'IVA', 'IIBB', 'GAN', etc. (None = todas)

    Returns:
        Cantidad de retenciones marcadas.
    """
    anio = int(periodo[:4])
    mes = int(periodo[5:])

    qs = RetencionSufrida.objects.filter(
        fecha__year=anio,
        fecha__month=mes,
        aplicada_ddjj=False,
    )

    if tipo_impuesto:
        qs = qs.filter(tipo_impuesto=tipo_impuesto)

    count = qs.update(aplicada_ddjj=True, periodo_aplicacion=periodo)
    logger.info(f'Marcadas {count} retenciones como aplicadas en DDJJ {periodo}')
    return count


def resumen_conciliacion() -> dict:
    """
    Resumen general del estado de conciliación.

    Returns:
        dict con totales: total, conciliadas, pendientes, por_tipo
    """
    total = RetencionSufrida.objects.count()
    conciliadas = RetencionSufrida.objects.filter(
        comprobante_compra__isnull=False,
    ).count()
    pendientes = total - conciliadas

    aplicadas = RetencionSufrida.objects.filter(aplicada_ddjj=True).count()
    sin_aplicar = total - aplicadas

    # Por tipo de impuesto
    from django.db.models import Count
    por_tipo = RetencionSufrida.objects.filter(
        comprobante_compra__isnull=True,
    ).values('tipo_impuesto').annotate(
        cantidad=Count('id'),
        total=Sum('monto'),
    ).order_by('tipo_impuesto')

    return {
        'total': total,
        'conciliadas': conciliadas,
        'pendientes': pendientes,
        'aplicadas_ddjj': aplicadas,
        'sin_aplicar': sin_aplicar,
        'pendientes_por_tipo': list(por_tipo),
    }
