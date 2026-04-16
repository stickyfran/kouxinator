"""
fiscal/exports/libro_iva.py — Generador de Libro IVA Digital (RG 4597).

Genera los archivos TXT de comprobantes y alícuotas para importar
en ARCA (reemplaza el F.2002).

Formatos:
  - REGINFO_CV_VENTAS_CBTE   (comprobantes de venta)
  - REGINFO_CV_VENTAS_ALIC   (alícuotas IVA de venta)
  - REGINFO_CV_COMPRAS_CBTE  (comprobantes de compra)
  - REGINFO_CV_COMPRAS_ALIC  (alícuotas IVA de compra)

Todos los campos son posición fija, padding con ceros o espacios.
"""

import io
import zipfile
from decimal import Decimal

from fiscal.models import ComprobanteVenta, ComprobanteCompra


# ═══════════════════════════════════════════════════════════════
# Constantes
# ═══════════════════════════════════════════════════════════════

PORCENTAJES = {
    3: Decimal('0.00'),
    4: Decimal('10.50'),
    5: Decimal('21.00'),
    6: Decimal('27.00'),
    8: Decimal('5.00'),
    9: Decimal('2.50'),
}

# Mapeo inverso: porcentaje → código ARCA
CODIGO_ARCA = {v: k for k, v in PORCENTAJES.items()}

# Campos IVA en ComprobanteVenta/Compra → (atributo, codigo_arca, porcentaje)
IVA_CAMPOS_VENTA = [
    ('iva_21', 5, Decimal('21.00')),
    ('iva_105', 4, Decimal('10.50')),
    ('iva_27', 6, Decimal('27.00')),
    ('iva_5', 8, Decimal('5.00')),
    ('iva_25', 9, Decimal('2.50')),
]

IVA_CAMPOS_COMPRA = [
    ('iva_21', 5, Decimal('21.00')),
    ('iva_105', 4, Decimal('10.50')),
    ('iva_27', 6, Decimal('27.00')),
    ('iva_5', 8, Decimal('5.00')),
    ('iva_25', 9, Decimal('2.50')),
]


# ═══════════════════════════════════════════════════════════════
# Helpers de formato
# ═══════════════════════════════════════════════════════════════

def _fmt_importe(valor: Decimal, longitud: int = 15) -> str:
    """Formatea un importe como número con 2 decimales, padding con ceros."""
    if valor is None:
        valor = Decimal('0')
    # Formato: 000000012100.00 (15 chars incluyendo punto)
    # RG 4597 usa 15 posiciones con 2 decimales separados por punto
    s = f'{abs(valor):.2f}'
    return s.zfill(longitud)


def _fmt_num(valor, longitud: int) -> str:
    """Formatea un número entero con padding de ceros."""
    return str(int(valor)).zfill(longitud)


def _fmt_alfa(valor: str, longitud: int) -> str:
    """Formatea string alfanumérico con padding de espacios a la derecha."""
    return (valor or '')[:longitud].ljust(longitud)


def _fmt_fecha(fecha) -> str:
    """Formatea fecha como YYYYMMDD (8 pos). Retorna ceros si None."""
    if fecha is None:
        return '00000000'
    return fecha.strftime('%Y%m%d')


def _contar_alicuotas_venta(comp: ComprobanteVenta) -> int:
    """Cuenta cuántas alícuotas IVA distintas tiene un comprobante."""
    count = 0
    for campo, _, _ in IVA_CAMPOS_VENTA:
        if getattr(comp, campo, Decimal('0')) > 0:
            count += 1
    # Si no hay ninguna alícuota pero el comprobante es gravado, contar al menos 1
    if count == 0 and comp.neto_gravado > 0:
        count = 1
    return count


def _codigo_operacion(comp) -> str:
    """
    Código de operación (1 char):
    ' ' (espacio) = gravada, 'N' = no gravada, 'E' = exenta,
    'X' = exportación, 'Z' = varios
    """
    if comp.neto_gravado > 0:
        return ' '
    elif comp.exento > 0:
        return 'E'
    elif comp.neto_no_gravado > 0:
        return 'N'
    return ' '


# ═══════════════════════════════════════════════════════════════
# VENTAS — Comprobantes (REGINFO_CV_VENTAS_CBTE)
# ═══════════════════════════════════════════════════════════════

def _linea_ventas_cbte(c: ComprobanteVenta) -> str:
    """Genera una línea del archivo de comprobantes de venta."""
    cant_alic = _contar_alicuotas_venta(c)
    cod_op = _codigo_operacion(c)

    # Otros tributos = percepciones_iva + percepciones_iibb + percepciones_mun + imp_internos
    otros_tributos = (
        (c.percepciones_iva or Decimal('0'))
        + (c.percepciones_iibb or Decimal('0'))
        + (c.percepciones_municipales or Decimal('0'))
        + (c.imp_internos or Decimal('0'))
    )

    linea = (
        _fmt_fecha(c.fecha_emision)                          # 1-8:   Fecha comprobante
        + _fmt_num(c.tipo, 3)                                # 9-11:  Tipo comprobante
        + _fmt_num(c.punto_venta, 5)                         # 12-16: Punto de venta
        + _fmt_num(c.numero, 20)                             # 17-36: Nro comprobante desde
        + _fmt_num(c.numero, 20)                             # 37-56: Nro comprobante hasta
        + _fmt_num(c.tipo_doc_receptor, 2)                   # 57-58: Código documento receptor
        + _fmt_alfa(c.nro_doc_receptor, 20)                  # 59-78: Nro documento receptor
        + _fmt_alfa(c.razon_social_receptor, 30)             # 79-108: Razón social
        + _fmt_importe(c.total)                              # 109-123: Importe total
        + _fmt_importe(c.neto_no_gravado)                    # 124-138: Neto no gravado
        + _fmt_importe(Decimal('0'))                         # 139-153: Percepción no categ.
        + _fmt_importe(c.exento)                             # 154-168: Exento
        + _fmt_importe(c.percepciones_iibb or Decimal('0'))  # 169-183: Percepción IIBB
        + _fmt_importe(c.percepciones_municipales or Decimal('0'))  # 184-198: Percepción mun.
        + _fmt_importe(c.imp_internos or Decimal('0'))       # 199-213: Impuestos internos
        + 'PES'                                              # 214-216: Moneda
        + '0001000000'                                       # 217-226: Tipo cambio (1.000000)
        + str(cant_alic)                                     # 227: Cant alícuotas IVA
        + cod_op                                             # 228: Código operación
        + _fmt_importe(otros_tributos)                       # 229-243: Otros tributos
        + _fmt_fecha(c.fecha_vto_pago)                       # 244-251: Fecha vto pago
    )
    return linea


# ═══════════════════════════════════════════════════════════════
# VENTAS — Alícuotas (REGINFO_CV_VENTAS_ALIC)
# ═══════════════════════════════════════════════════════════════

def _lineas_ventas_alic(c: ComprobanteVenta) -> list[str]:
    """Genera las líneas de alícuotas para un comprobante de venta."""
    lineas = []
    for campo, codigo, porcentaje in IVA_CAMPOS_VENTA:
        iva_monto = getattr(c, campo, Decimal('0')) or Decimal('0')
        if iva_monto > 0:
            # Calcular neto gravado para esta alícuota
            if porcentaje > 0:
                neto = (iva_monto * Decimal('100') / porcentaje).quantize(Decimal('0.01'))
            else:
                neto = Decimal('0')
            lineas.append(
                _fmt_num(c.tipo, 3)                          # 1-3:  Tipo comprobante
                + _fmt_num(c.punto_venta, 5)                 # 4-8:  Punto de venta
                + _fmt_num(c.numero, 20)                     # 9-28: Nro comprobante
                + _fmt_importe(neto)                         # 29-43: Neto gravado
                + _fmt_num(codigo, 4)                        # 44-47: Alícuota IVA (código)
                + _fmt_importe(iva_monto)                    # 48-62: Impuesto liquidado
            )

    # Si no hay alícuotas pero hay neto gravado, generar línea con IVA 0
    if not lineas and c.neto_gravado > 0:
        lineas.append(
            _fmt_num(c.tipo, 3)
            + _fmt_num(c.punto_venta, 5)
            + _fmt_num(c.numero, 20)
            + _fmt_importe(c.neto_gravado)
            + _fmt_num(3, 4)  # Código 3 = 0%
            + _fmt_importe(Decimal('0'))
        )

    return lineas


# ═══════════════════════════════════════════════════════════════
# COMPRAS — Comprobantes (REGINFO_CV_COMPRAS_CBTE)
# ═══════════════════════════════════════════════════════════════

def _contar_alicuotas_compra(c: ComprobanteCompra) -> int:
    count = 0
    for campo, _, _ in IVA_CAMPOS_COMPRA:
        if getattr(c, campo, Decimal('0')) > 0:
            count += 1
    if count == 0 and c.neto_gravado > 0:
        count = 1
    return count


def _linea_compras_cbte(c: ComprobanteCompra) -> str:
    """Genera una línea del archivo de comprobantes de compra."""
    cant_alic = _contar_alicuotas_compra(c)
    cod_op = _codigo_operacion(c)

    otros_tributos = (
        (c.percepciones_iva or Decimal('0'))
        + (c.percepciones_iibb or Decimal('0'))
    )

    # Crédito fiscal computable
    credito = '0' if c.credito_fiscal_computable else '1'

    linea = (
        _fmt_fecha(c.fecha_emision)                          # 1-8:   Fecha comprobante
        + _fmt_num(c.tipo, 3)                                # 9-11:  Tipo comprobante
        + _fmt_num(c.punto_venta, 5)                         # 12-16: Punto de venta
        + _fmt_num(c.numero, 20)                             # 17-36: Nro comprobante desde
        + '                '                                 # 37-52: Despacho importación (16 esp)
        + _fmt_num(80, 2)                                    # 53-54: Código doc. emisor (80=CUIT)
        + _fmt_alfa(c.cuit_emisor, 20)                       # 55-74: Nro documento emisor
        + _fmt_alfa(c.razon_social_emisor, 30)               # 75-104: Razón social emisor
        + _fmt_importe(c.total)                              # 105-119: Importe total
        + _fmt_importe(c.neto_no_gravado)                    # 120-134: Neto no gravado
        + _fmt_importe(c.exento)                             # 135-149: Exento
        + _fmt_importe(c.percepciones_iva or Decimal('0'))   # 150-164: Percepción IVA
        + _fmt_importe(c.percepciones_iibb or Decimal('0'))  # 165-179: Percepción IIBB
        + _fmt_importe(Decimal('0'))                         # 180-194: Percepción municipal
        + _fmt_importe(Decimal('0'))                         # 195-209: Impuestos internos
        + 'PES'                                              # 210-212: Moneda
        + '0001000000'                                       # 213-222: Tipo cambio
        + str(cant_alic)                                     # 223: Cant alícuotas IVA
        + cod_op                                             # 224: Código operación
        + credito                                            # 225: Crédito fiscal computable
        + _fmt_importe(otros_tributos)                       # 226-240: Otros tributos
        + _fmt_num(0, 11)                                    # 241-251: CUIT emisor corredor
        + _fmt_alfa('', 30)                                  # 252-281: Denominación corredor
        + _fmt_importe(Decimal('0'))                         # 282-296: IVA comisión
    )
    return linea


# ═══════════════════════════════════════════════════════════════
# COMPRAS — Alícuotas (REGINFO_CV_COMPRAS_ALIC)
# ═══════════════════════════════════════════════════════════════

def _lineas_compras_alic(c: ComprobanteCompra) -> list[str]:
    """Genera las líneas de alícuotas para un comprobante de compra."""
    lineas = []
    for campo, codigo, porcentaje in IVA_CAMPOS_COMPRA:
        iva_monto = getattr(c, campo, Decimal('0')) or Decimal('0')
        if iva_monto > 0:
            if porcentaje > 0:
                neto = (iva_monto * Decimal('100') / porcentaje).quantize(Decimal('0.01'))
            else:
                neto = Decimal('0')
            lineas.append(
                _fmt_num(c.tipo, 3)
                + _fmt_num(c.punto_venta, 5)
                + _fmt_num(c.numero, 20)
                + _fmt_num(80, 2)                            # Código doc. emisor
                + _fmt_alfa(c.cuit_emisor, 20)               # Nro doc. emisor
                + _fmt_importe(neto)                         # Neto gravado
                + _fmt_num(codigo, 4)                        # Alícuota IVA (código)
                + _fmt_importe(iva_monto)                    # Impuesto liquidado
            )

    if not lineas and c.neto_gravado > 0:
        lineas.append(
            _fmt_num(c.tipo, 3)
            + _fmt_num(c.punto_venta, 5)
            + _fmt_num(c.numero, 20)
            + _fmt_num(80, 2)
            + _fmt_alfa(c.cuit_emisor, 20)
            + _fmt_importe(c.neto_gravado)
            + _fmt_num(3, 4)
            + _fmt_importe(Decimal('0'))
        )

    return lineas


# ═══════════════════════════════════════════════════════════════
# API pública
# ═══════════════════════════════════════════════════════════════

def generar_libro_iva_ventas(periodo: str) -> tuple[str, str]:
    """
    Genera los TXT del Libro IVA Digital – Ventas para el período dado.

    Args:
        periodo: String 'YYYY-MM' (ej: '2026-03')

    Returns:
        Tupla (txt_comprobantes, txt_alicuotas)
    """
    anio = int(periodo[:4])
    mes = int(periodo[5:])

    comprobantes = ComprobanteVenta.objects.filter(
        fecha_emision__year=anio,
        fecha_emision__month=mes,
        resultado='A',  # Solo aprobados
    ).order_by('fecha_emision', 'tipo', 'numero')

    lineas_cbte = []
    lineas_alic = []

    for c in comprobantes:
        lineas_cbte.append(_linea_ventas_cbte(c))
        lineas_alic.extend(_lineas_ventas_alic(c))

    return '\r\n'.join(lineas_cbte), '\r\n'.join(lineas_alic)


def generar_libro_iva_compras(periodo: str) -> tuple[str, str]:
    """
    Genera los TXT del Libro IVA Digital – Compras para el período dado.

    Args:
        periodo: String 'YYYY-MM' (ej: '2026-03')

    Returns:
        Tupla (txt_comprobantes, txt_alicuotas)
    """
    anio = int(periodo[:4])
    mes = int(periodo[5:])

    comprobantes = ComprobanteCompra.objects.filter(
        fecha_contable__year=anio,
        fecha_contable__month=mes,
    ).order_by('fecha_emision', 'tipo', 'numero')

    lineas_cbte = []
    lineas_alic = []

    for c in comprobantes:
        lineas_cbte.append(_linea_compras_cbte(c))
        lineas_alic.extend(_lineas_compras_alic(c))

    return '\r\n'.join(lineas_cbte), '\r\n'.join(lineas_alic)


def generar_libro_iva_zip(periodo: str) -> bytes:
    """
    Genera un ZIP con los 4 archivos del Libro IVA Digital.

    Args:
        periodo: String 'YYYY-MM'

    Returns:
        bytes del archivo ZIP
    """
    ventas_cbte, ventas_alic = generar_libro_iva_ventas(periodo)
    compras_cbte, compras_alic = generar_libro_iva_compras(periodo)

    periodo_label = periodo.replace('-', '_')

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            f'REGINFO_CV_VENTAS_CBTE_{periodo_label}.txt',
            ventas_cbte,
        )
        zf.writestr(
            f'REGINFO_CV_VENTAS_ALIC_{periodo_label}.txt',
            ventas_alic,
        )
        zf.writestr(
            f'REGINFO_CV_COMPRAS_CBTE_{periodo_label}.txt',
            compras_cbte,
        )
        zf.writestr(
            f'REGINFO_CV_COMPRAS_ALIC_{periodo_label}.txt',
            compras_alic,
        )

    return buf.getvalue()


def preview_libro_iva(periodo: str) -> dict:
    """
    Genera un preview del Libro IVA con estadísticas y sample lines.

    Returns:
        dict con totales y primeras líneas para verificación.
    """
    anio = int(periodo[:4])
    mes = int(periodo[5:])

    from django.db.models import Sum, Count

    stats_ventas = ComprobanteVenta.objects.filter(
        fecha_emision__year=anio,
        fecha_emision__month=mes,
        resultado='A',
    ).aggregate(
        cantidad=Count('id'),
        total=Sum('total'),
        total_iva_21=Sum('iva_21'),
        total_iva_105=Sum('iva_105'),
        total_iva_27=Sum('iva_27'),
        total_neto=Sum('neto_gravado'),
    )

    stats_compras = ComprobanteCompra.objects.filter(
        fecha_contable__year=anio,
        fecha_contable__month=mes,
    ).aggregate(
        cantidad=Count('id'),
        total=Sum('total'),
        total_iva_21=Sum('iva_21'),
        total_iva_105=Sum('iva_105'),
        total_iva_27=Sum('iva_27'),
        total_neto=Sum('neto_gravado'),
    )

    # Débito - Crédito
    debito = (
        (stats_ventas['total_iva_21'] or Decimal('0'))
        + (stats_ventas['total_iva_105'] or Decimal('0'))
        + (stats_ventas['total_iva_27'] or Decimal('0'))
    )
    credito = (
        (stats_compras['total_iva_21'] or Decimal('0'))
        + (stats_compras['total_iva_105'] or Decimal('0'))
        + (stats_compras['total_iva_27'] or Decimal('0'))
    )

    return {
        'periodo': periodo,
        'ventas': stats_ventas,
        'compras': stats_compras,
        'debito_fiscal': debito,
        'credito_fiscal': credito,
        'saldo_iva': debito - credito,
    }
