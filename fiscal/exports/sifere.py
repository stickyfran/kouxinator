"""
fiscal/exports/sifere.py — Generador de archivo de importación SIFERE.

SIFERE Web permite importar retenciones y percepciones de IIBB
sufridas durante el período, para computarlas como pago a cuenta
en la DDJJ de Convenio Multilateral (CM03).

También genera el resumen de prorrateo de IIBB por jurisdicción.
"""

from decimal import Decimal

from django.db.models import Sum, Q

from fiscal.models import (
    ConfiguracionFiscal, ComprobanteVenta,
    RetencionSufrida, Jurisdiccion,
)


# ═══════════════════════════════════════════════════════════════
# Formato SIFERE (importación de retenciones/percepciones)
# ═══════════════════════════════════════════════════════════════

def generar_sifere(periodo: str) -> str:
    """
    Genera archivo de importación SIFERE para el período YYYY-MM.

    Formato por línea (campos separados por posición fija):
      CUIT agente (11) | Fecha (10 dd/mm/yyyy) | Nro sucursal (4) |
      Nro constancia (16) | Tipo cbte (1) | Letra cbte (1) |
      Nro comprobante (20) | Importe (11 con 2 dec) | Jurisdicción (3) |
      Tipo ret/perc (1)
    """
    anio = int(periodo[:4])
    mes = int(periodo[5:])

    retenciones = RetencionSufrida.objects.filter(
        tipo_impuesto='IIBB',
        fecha__year=anio,
        fecha__month=mes,
    ).select_related('jurisdiccion').order_by('fecha')

    lineas = []
    for r in retenciones:
        cuit = (r.cuit_agente or '').replace('-', '').ljust(11)[:11]
        fecha = r.fecha.strftime('%d/%m/%Y')
        sucursal = '0001'
        constancia = (r.comprobante_nro or '').ljust(16)[:16]
        tipo_cbte = 'F'  # F=Factura por defecto
        letra_cbte = 'A'

        nro_cbte = (r.comprobante_nro or '').ljust(20)[:20]
        importe = f'{abs(r.monto):011.2f}'

        juris = '000'
        if r.jurisdiccion:
            juris = f'{r.jurisdiccion.codigo:03d}'

        tipo_rp = 'R' if r.tipo_operacion == 'RET' else 'P'

        lineas.append(
            f'{cuit}{fecha}{sucursal}{constancia}{tipo_cbte}'
            f'{letra_cbte}{nro_cbte}{importe}{juris}{tipo_rp}'
        )

    return '\r\n'.join(lineas)


# ═══════════════════════════════════════════════════════════════
# Prorrateo de IIBB por jurisdicción (Convenio Multilateral)
# ═══════════════════════════════════════════════════════════════

def calcular_prorrateo_iibb(periodo: str) -> dict:
    """
    Calcula el prorrateo de IIBB entre jurisdicciones activas.

    Algoritmo simplificado (Art. 2 CM):
      - Ingresos_j = ventas del período atribuidas a jurisdicción j
      - Coef_j = Ingresos_j / Ingresos_total
      - Base_imponible_j = Ingresos_total × Coef_j
      - Impuesto_j = Base_imponible_j × Alicuota_j
      - Pago_a_cuenta_j = Retenciones_IIBB_j + Percepciones_IIBB_j
      - Saldo_j = Impuesto_j - Pago_a_cuenta_j

    Args:
        periodo: 'YYYY-MM'

    Returns:
        dict con 'jurisdicciones' (lista de detalles), 'totales', etc.
    """
    anio = int(periodo[:4])
    mes = int(periodo[5:])

    config = ConfiguracionFiscal.get()
    jurisdicciones_activas = Jurisdiccion.objects.filter(activa=True)

    # Ingresos totales del período (solo comprobantes aprobados, no anulados)
    ventas_qs = ComprobanteVenta.objects.filter(
        fecha_emision__year=anio,
        fecha_emision__month=mes,
        resultado='A',
        anulado=False,
    )

    # Agrupar ingresos por jurisdicción
    ingresos_por_juris = {}
    ingresos_total = Decimal('0')

    for j in jurisdicciones_activas:
        total_j = ventas_qs.filter(jurisdiccion=j).aggregate(
            total=Sum('total')
        )['total'] or Decimal('0')
        ingresos_por_juris[j.pk] = total_j
        ingresos_total += total_j

    # Ventas sin jurisdicción asignada
    sin_juris = ventas_qs.filter(jurisdiccion__isnull=True).aggregate(
        total=Sum('total')
    )['total'] or Decimal('0')
    ingresos_total += sin_juris

    # Retenciones y percepciones IIBB del período por jurisdicción
    retenciones_qs = RetencionSufrida.objects.filter(
        tipo_impuesto='IIBB',
        fecha__year=anio,
        fecha__month=mes,
    )

    retenciones_por_juris = {}
    for j in jurisdicciones_activas:
        total_ret = retenciones_qs.filter(jurisdiccion=j).aggregate(
            total=Sum('monto')
        )['total'] or Decimal('0')
        retenciones_por_juris[j.pk] = total_ret

    # Calcular prorrateo
    resultado = []
    total_impuesto = Decimal('0')
    total_pagos_cuenta = Decimal('0')
    total_saldo = Decimal('0')

    for j in jurisdicciones_activas:
        ingresos_j = ingresos_por_juris.get(j.pk, Decimal('0'))

        # Coeficiente de ingresos
        if ingresos_total > 0:
            coef = (ingresos_j / ingresos_total).quantize(Decimal('0.0001'))
        else:
            coef = Decimal('0')

        # Base imponible = ingresos atribuidos
        base_imponible = ingresos_j

        # Impuesto = base × alícuota
        impuesto = (base_imponible * j.alicuota_iibb).quantize(Decimal('0.01'))

        # Pagos a cuenta (retenciones + percepciones IIBB)
        pagos_cuenta = retenciones_por_juris.get(j.pk, Decimal('0'))

        # Saldo
        saldo = impuesto - pagos_cuenta

        resultado.append({
            'jurisdiccion': j,
            'ingresos': ingresos_j,
            'coeficiente': coef,
            'base_imponible': base_imponible,
            'alicuota': j.alicuota_iibb,
            'impuesto': impuesto,
            'pagos_cuenta': pagos_cuenta,
            'saldo': saldo,
        })

        total_impuesto += impuesto
        total_pagos_cuenta += pagos_cuenta
        total_saldo += saldo

    return {
        'periodo': periodo,
        'jurisdicciones': resultado,
        'ingresos_total': ingresos_total,
        'sin_jurisdiccion': sin_juris,
        'total_impuesto': total_impuesto,
        'total_pagos_cuenta': total_pagos_cuenta,
        'total_saldo': total_saldo,
        'nro_inscripcion_cm': config.nro_inscripcion_cm,
    }
