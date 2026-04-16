"""
fiscal/services/facturacion.py — Servicio de facturación electrónica.

Orquesta el flujo completo:
1. Determinar tipo de comprobante según condición IVA del receptor
2. Obtener último nro de comprobante
3. Calcular desglose de IVA
4. Solicitar CAE a ARCA
5. Guardar ComprobanteVenta con resultado

Uso:
    from fiscal.services.facturacion import facturar_pedido
    comprobante = facturar_pedido(pedido, user, condicion_iva_receptor='CF')
"""

import logging
from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction
from django.utils import timezone

from fiscal.models import ComprobanteVenta, ConfiguracionFiscal
from fiscal.arca import wsfe

logger = logging.getLogger(__name__)

# ── Tipos de comprobante según emisor/receptor ──
# Emisor RI:
#   - Receptor RI o Mono → Factura A (discrimina IVA)
#   - Receptor CF / Exento / NR → Factura B
# Emisor Monotributo:
#   - Todos → Factura C (se activa en Fase 6)

TIPO_COMPROBANTE_MAP = {
    # (condicion_iva_emisor, condicion_iva_receptor) → tipo_comprobante
    ('RI', 'RI'): ComprobanteVenta.TipoComprobante.FACTURA_A,
    ('RI', 'MONO'): ComprobanteVenta.TipoComprobante.FACTURA_A,
    ('RI', 'CF'): ComprobanteVenta.TipoComprobante.FACTURA_B,
    ('RI', 'EXENTO'): ComprobanteVenta.TipoComprobante.FACTURA_B,
    ('RI', 'NR'): ComprobanteVenta.TipoComprobante.FACTURA_B,
    # Monotributo (Fase 6)
    ('MONO', 'RI'): ComprobanteVenta.TipoComprobante.FACTURA_C,
    ('MONO', 'MONO'): ComprobanteVenta.TipoComprobante.FACTURA_C,
    ('MONO', 'CF'): ComprobanteVenta.TipoComprobante.FACTURA_C,
    ('MONO', 'EXENTO'): ComprobanteVenta.TipoComprobante.FACTURA_C,
    ('MONO', 'NR'): ComprobanteVenta.TipoComprobante.FACTURA_C,
}

# IVA por defecto (21%)
IVA_DEFAULT_CODIGO = 5
IVA_DEFAULT_PCT = Decimal('21.00')


def determinar_tipo_comprobante(condicion_iva_receptor: str) -> int:
    """
    Determina el tipo de comprobante según la condición IVA del emisor y receptor.

    Args:
        condicion_iva_receptor: 'RI', 'MONO', 'CF', 'EXENTO', 'NR'

    Returns:
        Código de tipo de comprobante ARCA (1, 6, 11, etc.)
    """
    config = ConfiguracionFiscal.get()
    emisor = 'MONO' if config.es_monotributo else 'RI'

    tipo = TIPO_COMPROBANTE_MAP.get((emisor, condicion_iva_receptor))
    if tipo is None:
        # Fallback: Factura B para RI, C para Mono
        tipo = (
            ComprobanteVenta.TipoComprobante.FACTURA_C
            if emisor == 'MONO'
            else ComprobanteVenta.TipoComprobante.FACTURA_B
        )
        logger.warning(
            f'Combinación emisor={emisor} receptor={condicion_iva_receptor} '
            f'no mapeada, usando tipo={tipo}'
        )
    return tipo


def _calcular_desglose_iva(total_con_iva: Decimal, alicuota_pct: Decimal = IVA_DEFAULT_PCT):
    """
    Calcula neto gravado e IVA a partir de un total con IVA incluido.
    Para Factura A: el total es neto + IVA.
    Para Factura B: el total ya incluye IVA (se discrimina para ARCA pero el total no cambia).

    Returns:
        tuple (neto_gravado, iva)
    """
    divisor = Decimal('1') + (alicuota_pct / Decimal('100'))
    neto = (total_con_iva / divisor).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    iva = (total_con_iva - neto).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    return neto, iva


def _es_factura_c(tipo_cbte: int) -> bool:
    """Factura C (11), Nota de Débito C (12), Nota de Crédito C (13) → Monotributo."""
    return tipo_cbte in (
        ComprobanteVenta.TipoComprobante.FACTURA_C,
        ComprobanteVenta.TipoComprobante.NOTA_DEBITO_C,
        ComprobanteVenta.TipoComprobante.NOTA_CREDITO_C,
    )


def _tipo_doc_para_condicion(condicion_iva: str, nro_doc: str) -> int:
    """Determina el tipo de documento según condición IVA y doc disponible."""
    if not nro_doc or nro_doc == '0':
        return ComprobanteVenta.TipoDocReceptor.CONSUMIDOR_FINAL  # 99
    if len(nro_doc) == 11:
        return ComprobanteVenta.TipoDocReceptor.CUIT  # 80
    if len(nro_doc) == 8:
        return ComprobanteVenta.TipoDocReceptor.DNI  # 96
    return ComprobanteVenta.TipoDocReceptor.CONSUMIDOR_FINAL


@transaction.atomic
def _emitir_comprobante(
    user,
    total: Decimal,
    tipo_cbte: int,
    condicion_iva_receptor: str = 'CF',
    nro_doc_receptor: str = '0',
    razon_social_receptor: str = 'Consumidor Final',
    alicuota_pct: Decimal = IVA_DEFAULT_PCT,
    jurisdiccion=None,
    pedido=None,
) -> ComprobanteVenta:
    """
    Lógica compartida para emitir un comprobante fiscal.
    Usado por facturar_pedido() y facturar_manual().
    """
    config = ConfiguracionFiscal.get()
    if config.cuit == '00000000000':
        raise ValueError(
            'Configuración fiscal incompleta. '
            'Ir a Ajustes → Gestión Fiscal → Datos del Contribuyente.'
        )

    if total <= 0:
        raise ValueError('El monto total debe ser mayor a 0.')

    punto_venta = config.punto_venta_default

    # Obtener siguiente número
    ultimo_nro = wsfe.ultimo_comprobante(
        tipo_cbte, punto_venta, homologacion=config.homologacion,
    )
    siguiente_nro = ultimo_nro + 1

    # Calcular desglose IVA (Factura C = Monotributo → sin IVA)
    if _es_factura_c(tipo_cbte):
        neto_gravado = total
        iva = Decimal('0')
        codigo_iva = IVA_DEFAULT_CODIGO
    else:
        neto_gravado, iva = _calcular_desglose_iva(total, alicuota_pct)
        # Mapear alícuota a código ARCA
        codigo_iva = IVA_DEFAULT_CODIGO
        for cod, pct in wsfe.ALICUOTAS_IVA.items():
            if pct == alicuota_pct:
                codigo_iva = cod
                break

    tipo_doc = _tipo_doc_para_condicion(condicion_iva_receptor, nro_doc_receptor)
    fecha_cbte = timezone.now().date()

    # Armar request para WSFE
    cbte_data = {
        'tipo_cbte': tipo_cbte,
        'punto_venta': punto_venta,
        'concepto': 1,  # Productos
        'tipo_doc': tipo_doc,
        'nro_doc': nro_doc_receptor or '0',
        'desde': siguiente_nro,
        'hasta': siguiente_nro,
        'fecha_cbte': fecha_cbte.strftime('%Y%m%d'),
        'neto_gravado': neto_gravado,
        'neto_no_gravado': Decimal('0'),
        'exento': Decimal('0'),
        'total': total,
    }
    # Factura C no lleva IVA items
    if not _es_factura_c(tipo_cbte):
        cbte_data['iva_items'] = [
            {
                'id_iva': codigo_iva,
                'base_imp': neto_gravado,
                'importe': iva,
            },
        ]
    else:
        cbte_data['iva_items'] = []

    # Solicitar CAE
    resultado = wsfe.solicitar_cae(cbte_data, homologacion=config.homologacion)

    # Asignar IVA al campo correcto
    iva_fields = {
        'iva_21': Decimal('0'),
        'iva_105': Decimal('0'),
        'iva_27': Decimal('0'),
        'iva_5': Decimal('0'),
        'iva_25': Decimal('0'),
    }
    if not _es_factura_c(tipo_cbte) and iva > 0:
        if alicuota_pct == Decimal('21.00'):
            iva_fields['iva_21'] = iva
        elif alicuota_pct == Decimal('10.50'):
            iva_fields['iva_105'] = iva
        elif alicuota_pct == Decimal('27.00'):
            iva_fields['iva_27'] = iva
        elif alicuota_pct == Decimal('5.00'):
            iva_fields['iva_5'] = iva
        elif alicuota_pct == Decimal('2.50'):
            iva_fields['iva_25'] = iva

    # Crear ComprobanteVenta
    comprobante = ComprobanteVenta(
        pedido=pedido,
        tipo=tipo_cbte,
        punto_venta=punto_venta,
        numero=siguiente_nro,
        fecha_emision=fecha_cbte,
        tipo_doc_receptor=tipo_doc,
        nro_doc_receptor=nro_doc_receptor or '0',
        razon_social_receptor=razon_social_receptor,
        condicion_iva_receptor=condicion_iva_receptor,
        neto_gravado=neto_gravado,
        total=total,
        cae=resultado.get('cae', ''),
        cae_vto=resultado.get('cae_vto'),
        resultado=resultado.get('resultado', 'R'),
        obs_arca=resultado.get('observaciones', ''),
        response_raw=resultado.get('response_raw'),
        jurisdiccion=jurisdiccion,
        created_by=user,
        **iva_fields,
    )
    comprobante.save()

    if resultado.get('resultado') != 'A':
        logger.warning(
            f'Comprobante #{comprobante.pk} RECHAZADO por ARCA: {resultado.get("observaciones")}'
        )

    return comprobante


@transaction.atomic
def facturar_pedido(
    pedido,
    user,
    condicion_iva_receptor: str = 'CF',
    nro_doc_receptor: str = '0',
    razon_social_receptor: str = 'Consumidor Final',
    alicuota_pct: Decimal = IVA_DEFAULT_PCT,
    jurisdiccion=None,
) -> ComprobanteVenta:
    """
    Flujo completo de facturación de un pedido.

    Args:
        pedido: instancia de ventas.Pedido
        user: usuario que emite
        condicion_iva_receptor: condición IVA del comprador
        nro_doc_receptor: CUIT/DNI del comprador
        razon_social_receptor: nombre del comprador
        alicuota_pct: alícuota IVA aplicable (default 21%)
        jurisdiccion: instancia de Jurisdiccion (para IIBB)

    Returns:
        ComprobanteVenta con CAE (si fue aprobado)

    Raises:
        ValueError: si el pedido ya tiene comprobante o falta configuración
        Exception: si ARCA rechaza el comprobante
    """
    if hasattr(pedido, 'comprobante_fiscal') and pedido.comprobante_fiscal is not None:
        raise ValueError(f'El pedido #{pedido.pk} ya tiene un comprobante fiscal asociado.')

    total = pedido.monto_total or Decimal('0')
    tipo_cbte = determinar_tipo_comprobante(condicion_iva_receptor)

    return _emitir_comprobante(
        user=user,
        total=total,
        tipo_cbte=tipo_cbte,
        condicion_iva_receptor=condicion_iva_receptor,
        nro_doc_receptor=nro_doc_receptor,
        razon_social_receptor=razon_social_receptor,
        alicuota_pct=alicuota_pct,
        jurisdiccion=jurisdiccion,
        pedido=pedido,
    )


def facturar_manual(
    user,
    tipo_cbte: int,
    condicion_iva_receptor: str,
    nro_doc_receptor: str,
    razon_social_receptor: str,
    total: Decimal,
    alicuota_pct: Decimal = IVA_DEFAULT_PCT,
    jurisdiccion=None,
    pedido=None,
) -> ComprobanteVenta:
    """
    Facturación sin pedido asociado (comprobante manual).
    Mismo flujo pero sin FK a Pedido.
    """
    return _emitir_comprobante(
        user=user,
        total=total,
        tipo_cbte=tipo_cbte,
        condicion_iva_receptor=condicion_iva_receptor,
        nro_doc_receptor=nro_doc_receptor,
        razon_social_receptor=razon_social_receptor,
        alicuota_pct=alicuota_pct,
        jurisdiccion=jurisdiccion,
        pedido=pedido,
    )


# ── Mapeo Factura → Nota de Crédito ──
_FACTURA_A_NC_MAP = {
    ComprobanteVenta.TipoComprobante.FACTURA_A: ComprobanteVenta.TipoComprobante.NOTA_CREDITO_A,
    ComprobanteVenta.TipoComprobante.FACTURA_B: ComprobanteVenta.TipoComprobante.NOTA_CREDITO_B,
    ComprobanteVenta.TipoComprobante.FACTURA_C: ComprobanteVenta.TipoComprobante.NOTA_CREDITO_C,
}


@transaction.atomic
def emitir_nota_credito(
    comprobante_original: ComprobanteVenta,
    user,
    monto: Decimal | None = None,
    motivo: str = '',
) -> ComprobanteVenta:
    """
    Emite una Nota de Crédito contra un comprobante existente.

    Si monto es None, emite NC por el total de la factura original (anulación total).
    Si monto tiene valor, emite NC parcial.

    Args:
        comprobante_original: ComprobanteVenta (factura a creditar)
        user: usuario que emite
        monto: importe de la NC (None = total de la factura)
        motivo: texto libre para observaciones

    Returns:
        ComprobanteVenta (Nota de Crédito) con CAE

    Raises:
        ValueError: si la factura no está aprobada, ya anulada, o tipo no soportado
    """
    if not comprobante_original.esta_aprobado:
        raise ValueError('Solo se pueden emitir NC contra comprobantes aprobados con CAE.')

    if comprobante_original.anulado:
        raise ValueError('El comprobante original ya está anulado.')

    tipo_nc = _FACTURA_A_NC_MAP.get(comprobante_original.tipo)
    if tipo_nc is None:
        raise ValueError(
            f'No se puede emitir NC para tipo de comprobante '
            f'{comprobante_original.get_tipo_display()}.'
        )

    total_nc = monto if monto is not None else comprobante_original.total
    if total_nc <= 0:
        raise ValueError('El monto de la NC debe ser mayor a 0.')
    if total_nc > comprobante_original.total:
        raise ValueError(
            f'El monto de la NC (${total_nc}) no puede superar '
            f'el total de la factura (${comprobante_original.total}).'
        )

    # Recalcular IVA proporcionalmente
    if comprobante_original.total > 0:
        ratio = total_nc / comprobante_original.total
    else:
        ratio = Decimal('1')

    # Determinar la alícuota principal usada
    alicuota_pct = IVA_DEFAULT_PCT
    for pct_val, field in [
        (Decimal('21.00'), 'iva_21'),
        (Decimal('10.50'), 'iva_105'),
        (Decimal('27.00'), 'iva_27'),
        (Decimal('5.00'), 'iva_5'),
        (Decimal('2.50'), 'iva_25'),
    ]:
        if getattr(comprobante_original, field, Decimal('0')) > 0:
            alicuota_pct = pct_val
            break

    nc = _emitir_comprobante(
        user=user,
        total=total_nc,
        tipo_cbte=tipo_nc,
        condicion_iva_receptor=comprobante_original.condicion_iva_receptor,
        nro_doc_receptor=comprobante_original.nro_doc_receptor,
        razon_social_receptor=comprobante_original.razon_social_receptor,
        alicuota_pct=alicuota_pct,
        jurisdiccion=comprobante_original.jurisdiccion,
        pedido=None,
    )

    # Si NC total → marcar original como anulado
    if total_nc >= comprobante_original.total:
        comprobante_original.anulado = True
        comprobante_original.save(update_fields=['anulado'])

    # Guardar motivo en observaciones de la NC
    if motivo:
        nc.obs_arca = f'{nc.obs_arca}\nMotivo NC: {motivo}'.strip()
        nc.save(update_fields=['obs_arca'])

    return nc
