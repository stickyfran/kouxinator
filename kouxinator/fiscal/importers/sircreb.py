"""
fiscal/importers/sircreb.py — Importador de retenciones bancarias SIRCREB.

SIRCREB reporta retenciones/percepciones de IIBB realizadas por
entidades bancarias. Se descarga desde el portal SIRCREB como
CSV o Excel.

Formato esperado (flexible, detecta headers):
  CUIT;Fecha;Tipo;Importe;Jurisdicción

Las jurisdicciones vienen en código COMARB (901=CABA, 902=Bs.As., etc.)
"""

import csv
import io
import logging
from datetime import datetime
from decimal import Decimal, InvalidOperation

from fiscal.models import RetencionSufrida, Jurisdiccion

logger = logging.getLogger(__name__)

# Headers normalizados que buscamos
HEADER_MAP = {
    'cuit': 'cuit',
    'cuit_agente': 'cuit',
    'fecha': 'fecha',
    'fecha_retencion': 'fecha',
    'fecha_percepcion': 'fecha',
    'tipo': 'tipo',
    'tipo_operacion': 'tipo',
    'importe': 'importe',
    'monto': 'importe',
    'monto_retenido': 'importe',
    'jurisdiccion': 'jurisdiccion',
    'codigo_jurisdiccion': 'jurisdiccion',
    'juris': 'jurisdiccion',
    'provincia': 'jurisdiccion',
    'descripcion': 'descripcion',
    'denominacion': 'descripcion',
    'razon_social': 'descripcion',
    'concepto': 'concepto',
    'regimen': 'regimen',
}


def _limpiar_cuit(cuit: str) -> str:
    return ''.join(c for c in (cuit or '') if c.isdigit())


def _parsear_monto(monto_str: str) -> Decimal:
    s = (monto_str or '0').strip().replace('.', '').replace(',', '.')
    parts = s.rsplit('.', 1)
    if len(parts) == 2:
        s = parts[0].replace('.', '') + '.' + parts[1]
    try:
        return abs(Decimal(s))
    except InvalidOperation:
        return Decimal('0')


def _parsear_fecha(fecha_str: str):
    formatos = ['%d/%m/%Y', '%d-%m-%Y', '%Y-%m-%d', '%d/%m/%y', '%Y%m%d']
    s = (fecha_str or '').strip()
    for fmt in formatos:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def _detectar_encoding(contenido: bytes) -> str:
    for enc in ('utf-8-sig', 'utf-8', 'latin-1', 'cp1252'):
        try:
            contenido.decode(enc)
            return enc
        except (UnicodeDecodeError, UnicodeError):
            continue
    return 'latin-1'


def _normalizar_header(h: str) -> str:
    return (
        h.strip().lower()
        .replace('á', 'a').replace('é', 'e').replace('í', 'i')
        .replace('ó', 'o').replace('ú', 'u').replace('ñ', 'n')
        .replace(' ', '_').replace('/', '_').replace('.', '')
    )


def _resolver_jurisdiccion(codigo_str: str):
    """Busca la Jurisdiccion por código COMARB."""
    try:
        codigo = int(codigo_str.strip())
        return Jurisdiccion.objects.get(codigo=codigo)
    except (ValueError, Jurisdiccion.DoesNotExist):
        return None


def importar_sircreb(archivo) -> dict:
    """
    Importa archivo SIRCREB (CSV) de retenciones bancarias de IIBB.

    Args:
        archivo: file-like object o bytes.

    Returns:
        dict con estadísticas: {'nuevas', 'duplicadas', 'errores', 'detalle_errores'}
    """
    stats = {
        'nuevas': 0,
        'duplicadas': 0,
        'errores': 0,
        'total_monto': Decimal('0'),
        'detalle_errores': [],
    }

    if isinstance(archivo, bytes):
        contenido_bytes = archivo
    elif hasattr(archivo, 'read'):
        contenido_bytes = archivo.read()
        if hasattr(archivo, 'seek'):
            archivo.seek(0)
    else:
        contenido_bytes = bytes(archivo)

    encoding = _detectar_encoding(contenido_bytes)
    contenido = contenido_bytes.decode(encoding)

    lineas = contenido.strip().split('\n')
    if not lineas:
        return stats

    # Detectar separador
    for sep in (';', ',', '\t'):
        if sep in lineas[0]:
            break
    else:
        sep = ';'

    reader = csv.DictReader(io.StringIO(contenido), delimiter=sep)

    if not reader.fieldnames:
        stats['detalle_errores'].append('No se encontraron headers en el CSV')
        return stats

    # Mapear headers
    col_map = {}
    for h in reader.fieldnames:
        norm = _normalizar_header(h)
        if norm in HEADER_MAP:
            col_map[h] = HEADER_MAP[norm]

    # Cache de jurisdicciones
    juris_cache = {}

    for i, row in enumerate(reader, start=2):
        try:
            mapped = {}
            for orig_key, mapped_key in col_map.items():
                mapped[mapped_key] = row.get(orig_key, '').strip()

            cuit = _limpiar_cuit(mapped.get('cuit', ''))
            fecha = _parsear_fecha(mapped.get('fecha', ''))
            importe = _parsear_monto(mapped.get('importe', '0'))

            if not fecha or importe == 0:
                stats['errores'] += 1
                stats['detalle_errores'].append(
                    f'Fila {i}: datos incompletos (fecha={fecha}, importe={importe})'
                )
                continue

            # Jurisdicción
            juris_str = mapped.get('jurisdiccion', '')
            if juris_str not in juris_cache:
                juris_cache[juris_str] = _resolver_jurisdiccion(juris_str)
            jurisdiccion = juris_cache[juris_str]

            # Tipo operación
            tipo_raw = mapped.get('tipo', '').upper()
            if 'PER' in tipo_raw or tipo_raw == 'P' or tipo_raw == '2':
                tipo_operacion = 'PER'
            else:
                tipo_operacion = 'RET'

            # Deduplicación
            filtro_dup = {
                'fecha': fecha,
                'monto': importe,
                'tipo_impuesto': 'IIBB',
                'origen': 'SIRCREB',
            }
            if cuit:
                filtro_dup['cuit_agente'] = cuit
            if jurisdiccion:
                filtro_dup['jurisdiccion'] = jurisdiccion

            if RetencionSufrida.objects.filter(**filtro_dup).exists():
                stats['duplicadas'] += 1
                continue

            RetencionSufrida.objects.create(
                fecha=fecha,
                tipo_impuesto='IIBB',
                tipo_operacion=tipo_operacion,
                regimen=mapped.get('regimen', ''),
                jurisdiccion=jurisdiccion,
                cuit_agente=cuit or '00000000000',
                razon_social_agente=mapped.get('descripcion', 'Entidad bancaria'),
                comprobante_nro='',
                monto=importe,
                origen='SIRCREB',
            )
            stats['nuevas'] += 1
            stats['total_monto'] += importe

        except Exception as e:
            stats['errores'] += 1
            stats['detalle_errores'].append(f'Fila {i}: {e}')
            logger.warning(f'Error importando fila {i} de SIRCREB: {e}')

    return stats
