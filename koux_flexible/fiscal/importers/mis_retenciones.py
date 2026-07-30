"""
fiscal/importers/mis_retenciones.py — Importador de CSV "Mis Retenciones" de ARCA.

Formato esperado (CSV con separador punto y coma):
  Impuesto;Régimen;Tipo Operacion;CUIT Agente;Denominación;
  Fecha Ret/Perc;Comprobante;Monto Ret/Perc

Campos:
  - Impuesto: código numérico (767=IVA, 217=Ganancias, 218/219=SUSS)
  - Régimen: código numérico del régimen de retención/percepción
  - Tipo Operacion: 1=Retención, 2=Percepción
  - Monto: puede usar coma como separador decimal
"""

import csv
import io
import logging
from datetime import datetime
from decimal import Decimal, InvalidOperation

from fiscal.models import RetencionSufrida

logger = logging.getLogger(__name__)

# Mapeo de código de impuesto ARCA → tipo_impuesto del modelo
MAPEO_IMPUESTO = {
    '767': 'IVA',
    '217': 'GAN',
    '218': 'SUSS',
    '219': 'SUSS',
    # Alias comunes
    'IVA': 'IVA',
    'GANANCIAS': 'GAN',
    'SUSS': 'SUSS',
}

# Mapeo tipo operación
MAPEO_TIPO_OP = {
    '1': 'RET',
    '2': 'PER',
    'R': 'RET',
    'P': 'PER',
    'RETENCION': 'RET',
    'PERCEPCION': 'PER',
}


def _limpiar_cuit(cuit: str) -> str:
    """Limpia CUIT: quita guiones, espacios, solo deja dígitos."""
    return ''.join(c for c in (cuit or '') if c.isdigit())


def _parsear_monto(monto_str: str) -> Decimal:
    """Parsea monto que puede usar coma como decimal."""
    s = (monto_str or '0').strip()
    # Reemplazar coma por punto (formato argentino)
    s = s.replace('.', '').replace(',', '.')
    # Si hay múltiples puntos después, quedarse con el último como decimal
    parts = s.rsplit('.', 1)
    if len(parts) == 2:
        s = parts[0].replace('.', '') + '.' + parts[1]
    try:
        return Decimal(s)
    except InvalidOperation:
        return Decimal('0')


def _parsear_fecha(fecha_str: str) -> datetime | None:
    """Intenta parsear fecha en varios formatos comunes."""
    formatos = [
        '%d/%m/%Y',
        '%d-%m-%Y',
        '%Y-%m-%d',
        '%d/%m/%y',
        '%Y%m%d',
    ]
    s = (fecha_str or '').strip()
    for fmt in formatos:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def _detectar_encoding(contenido_bytes: bytes) -> str:
    """Detecta encoding del archivo CSV."""
    # Intentar UTF-8 primero, luego latin-1 (común en archivos ARCA)
    for enc in ('utf-8-sig', 'utf-8', 'latin-1', 'cp1252'):
        try:
            contenido_bytes.decode(enc)
            return enc
        except (UnicodeDecodeError, UnicodeError):
            continue
    return 'latin-1'


def _detectar_separador(primera_linea: str) -> str:
    """Detecta separador (;  ,  \\t)."""
    for sep in (';', ',', '\t'):
        if sep in primera_linea:
            return sep
    return ';'


def _normalizar_header(header: str) -> str:
    """Normaliza nombre de columna para matching flexible."""
    return (
        header.strip()
        .lower()
        .replace('á', 'a').replace('é', 'e').replace('í', 'i')
        .replace('ó', 'o').replace('ú', 'u').replace('ñ', 'n')
        .replace(' ', '_').replace('/', '_').replace('.', '')
    )


# Mapeo de headers normalizados → campo esperado
HEADER_MAP = {
    'impuesto': 'impuesto',
    'regimen': 'regimen',
    'tipo_operacion': 'tipo_operacion',
    'tipo_op': 'tipo_operacion',
    'cuit_agente': 'cuit_agente',
    'cuit': 'cuit_agente',
    'denominacion': 'denominacion',
    'razon_social': 'denominacion',
    'fecha_ret_perc': 'fecha',
    'fecha_retencion': 'fecha',
    'fecha': 'fecha',
    'comprobante': 'comprobante',
    'nro_comprobante': 'comprobante',
    'monto_ret_perc': 'monto',
    'monto_retencion': 'monto',
    'monto': 'monto',
    'importe': 'monto',
}


def importar_mis_retenciones(archivo) -> dict:
    """
    Importa CSV de 'Mis Retenciones' de ARCA.

    Args:
        archivo: file-like object (UploadedFile de Django) o bytes.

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

    # Leer contenido
    if isinstance(archivo, bytes):
        contenido_bytes = archivo
    elif hasattr(archivo, 'read'):
        contenido_bytes = archivo.read()
        if hasattr(archivo, 'seek'):
            archivo.seek(0)
    else:
        contenido_bytes = bytes(archivo)

    # Detectar encoding
    encoding = _detectar_encoding(contenido_bytes)
    contenido = contenido_bytes.decode(encoding)

    # Detectar separador
    lineas = contenido.strip().split('\n')
    if not lineas:
        return stats

    separador = _detectar_separador(lineas[0])

    # Parsear CSV
    reader = csv.DictReader(io.StringIO(contenido), delimiter=separador)

    # Mapear headers
    if reader.fieldnames:
        header_map = {}
        for h in reader.fieldnames:
            norm = _normalizar_header(h)
            if norm in HEADER_MAP:
                header_map[h] = HEADER_MAP[norm]
    else:
        stats['detalle_errores'].append('No se encontraron headers en el CSV')
        return stats

    for i, row in enumerate(reader, start=2):
        try:
            # Extraer valores mapeados
            mapped = {}
            for orig_key, mapped_key in header_map.items():
                mapped[mapped_key] = row.get(orig_key, '').strip()

            # Validar campos obligatorios
            cuit = _limpiar_cuit(mapped.get('cuit_agente', ''))
            fecha = _parsear_fecha(mapped.get('fecha', ''))
            monto = _parsear_monto(mapped.get('monto', '0'))

            if not cuit or not fecha or monto == 0:
                stats['errores'] += 1
                stats['detalle_errores'].append(
                    f'Fila {i}: datos incompletos (CUIT={cuit}, fecha={fecha}, monto={monto})'
                )
                continue

            # Tipo de impuesto
            imp_raw = mapped.get('impuesto', '').strip()
            tipo_impuesto = MAPEO_IMPUESTO.get(imp_raw, None)
            if not tipo_impuesto:
                # Intentar buscar por substring
                for key, val in MAPEO_IMPUESTO.items():
                    if key in imp_raw.upper():
                        tipo_impuesto = val
                        break
                if not tipo_impuesto:
                    tipo_impuesto = 'IVA'  # Default

            # Tipo operación
            tipo_op_raw = mapped.get('tipo_operacion', '1').strip()
            tipo_operacion = MAPEO_TIPO_OP.get(tipo_op_raw, 'RET')

            # Detección de duplicados
            existe = RetencionSufrida.objects.filter(
                cuit_agente=cuit,
                fecha=fecha,
                monto=monto,
                tipo_impuesto=tipo_impuesto,
            ).exists()

            if existe:
                stats['duplicadas'] += 1
                continue

            # Crear retención
            RetencionSufrida.objects.create(
                fecha=fecha,
                tipo_impuesto=tipo_impuesto,
                tipo_operacion=tipo_operacion,
                regimen=mapped.get('regimen', ''),
                cuit_agente=cuit,
                razon_social_agente=mapped.get('denominacion', ''),
                comprobante_nro=mapped.get('comprobante', ''),
                monto=monto,
                origen='MIS_RET',
            )
            stats['nuevas'] += 1
            stats['total_monto'] += monto

        except Exception as e:
            stats['errores'] += 1
            stats['detalle_errores'].append(f'Fila {i}: {e}')
            logger.warning(f'Error importando fila {i} de Mis Retenciones: {e}')

    return stats
