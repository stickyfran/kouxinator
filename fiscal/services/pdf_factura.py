"""
fiscal/services/pdf_factura.py — Generación de PDF de facturas electrónicas.

Genera un PDF A4 con:
- Datos del emisor y receptor
- Detalle del comprobante con desglose IVA
- CAE, vencimiento y código QR de ARCA

Uso:
    from fiscal.services.pdf_factura import generar_pdf_factura
    pdf_bytes = generar_pdf_factura(comprobante)
"""

import base64
import io
import json
import logging
from decimal import Decimal

import qrcode
from django.template.loader import render_to_string
from xhtml2pdf import pisa

from fiscal.models import ConfiguracionFiscal

logger = logging.getLogger(__name__)


def _generar_qr_arca(comprobante) -> str:
    """
    Genera el QR de ARCA según RG 4291/2018.
    Retorna la imagen como data URI base64 para incrustar en HTML.
    """
    config = ConfiguracionFiscal.get()

    qr_data = {
        "ver": 1,
        "fecha": comprobante.fecha_emision.strftime("%Y-%m-%d"),
        "cuit": int(config.cuit),
        "ptoVta": comprobante.punto_venta,
        "tipoCmp": comprobante.tipo,
        "nroCmp": comprobante.numero,
        "importe": float(comprobante.total),
        "moneda": "PES",
        "ctz": 1,
        "tipoDocRec": comprobante.tipo_doc_receptor,
        "nroDocRec": int(comprobante.nro_doc_receptor) if comprobante.nro_doc_receptor.isdigit() else 0,
        "tipoCodAut": "E",
        "codAut": int(comprobante.cae) if comprobante.cae.isdigit() else 0,
    }

    payload = base64.b64encode(json.dumps(qr_data).encode()).decode()
    url = f"https://www.afip.gob.ar/fe/qr/?p={payload}"

    qr_img = qrcode.make(url, box_size=4, border=2)
    buffer = io.BytesIO()
    qr_img.save(buffer, format='PNG')
    b64 = base64.b64encode(buffer.getvalue()).decode()
    return f"data:image/png;base64,{b64}"


def _formato_cuit(cuit: str) -> str:
    """Formatea CUIT: 20-12345678-9"""
    if len(cuit) == 11:
        return f"{cuit[:2]}-{cuit[2:10]}-{cuit[10]}"
    return cuit


def _tipo_comprobante_letra(tipo: int) -> str:
    """Retorna la letra del comprobante (A, B, C)."""
    letras = {1: 'A', 2: 'A', 3: 'A', 6: 'B', 7: 'B', 8: 'B', 11: 'C', 12: 'C', 13: 'C'}
    return letras.get(tipo, '')


def obtener_contexto_factura(comprobante) -> dict:
    """
    Construye el diccionario de contexto unificado para renderizar la factura.

    Args:
        comprobante: instancia de ComprobanteVenta

    Returns:
        dict de contexto
    """
    config = ConfiguracionFiscal.get()

    # QR solo si tiene CAE
    qr_data_uri = ''
    if comprobante.cae:
        qr_data_uri = _generar_qr_arca(comprobante)

    # Obtenemos items si está vinculado a un pedido
    items = []
    if comprobante.pedido:
        items = comprobante.pedido.items.select_related(
            'unidad_fisica', 'unidad_fisica__modelo', 'metodo_pago'
        ).all()

    return {
        'c': comprobante,
        'config': config,
        'items': items,
        'qr_data_uri': qr_data_uri,
        'cuit_formateado': _formato_cuit(config.cuit),
        'cuit_receptor_formateado': _formato_cuit(comprobante.nro_doc_receptor),
        'letra': _tipo_comprobante_letra(comprobante.tipo),
        'total_iva': comprobante.total_iva,
        'total_percepciones': (
            comprobante.percepciones_iva
            + comprobante.percepciones_iibb
            + comprobante.percepciones_municipales
        ),
    }


def generar_pdf_factura(comprobante) -> bytes:
    """
    Genera PDF de una factura/comprobante de venta.

    Args:
        comprobante: instancia de ComprobanteVenta

    Returns:
        bytes del PDF generado
    """
    context = obtener_contexto_factura(comprobante)
    html = render_to_string('fiscal/factura_pdf.html', context)

    buffer = io.BytesIO()
    pisa_status = pisa.CreatePDF(io.StringIO(html), dest=buffer, encoding='utf-8')

    if pisa_status.err:
        logger.error(f'Error generando PDF para comprobante #{comprobante.pk}: {pisa_status.err}')

    return buffer.getvalue()

