import csv
import datetime
from decimal import Decimal
from django.db import transaction
from fiscal.models import ComprobanteVenta

def procesar_csv_arca_ventas(content_or_file):
    """
    Parsea e importa un archivo CSV de 'Mis Comprobantes Emitidos' de ARCA/AFIP.
    Retorna un diccionario: {'importados': int, 'omitidos': int, 'errores': list[str]}
    """
    if isinstance(content_or_file, bytes):
        try:
            content = content_or_file.decode('utf-8-sig')
        except UnicodeDecodeError:
            content = content_or_file.decode('latin-1')
    elif isinstance(content_or_file, str):
        content = content_or_file
    else:
        # File object de Django UploadedFile u open()
        raw = content_or_file.read()
        if isinstance(raw, bytes):
            try:
                content = raw.decode('utf-8-sig')
            except UnicodeDecodeError:
                content = raw.decode('latin-1')
        else:
            content = str(raw)

    lines = content.splitlines()
    if not lines:
        return {'importados': 0, 'omitidos': 0, 'errores': ['El archivo está vacío.']}

    delimiter = ';' if ';' in lines[0] else ','
    reader = csv.DictReader(lines, delimiter=delimiter)

    imported_count = 0
    skipped_count = 0
    errores = []

    def parse_decimal(val):
        if not val or val.strip() == '':
            return Decimal('0.00')
        val_clean = val.strip().replace('.', '').replace(',', '.')
        try:
            return Decimal(val_clean)
        except Exception:
            return Decimal('0.00')

    with transaction.atomic():
        for row_idx, row in enumerate(reader, start=2):
            if 'Fecha de Emisión' not in row or 'Tipo de Comprobante' not in row:
                continue

            fecha_str = row.get('Fecha de Emisión', '').strip()
            tipo_str = row.get('Tipo de Comprobante', '').strip()
            pv_str = row.get('Punto de Venta', '').strip()
            nro_str = row.get('Número Desde', '').strip()

            if not fecha_str or not tipo_str or not pv_str or not nro_str:
                continue

            try:
                try:
                    fecha_emision = datetime.date.fromisoformat(fecha_str)
                except ValueError:
                    fecha_emision = datetime.datetime.strptime(fecha_str, '%d/%m/%Y').date()

                tipo = int(tipo_str)
                punto_venta = int(pv_str)
                numero = int(nro_str)
                cae = row.get('Cód. Autorización', '').strip()

                if ComprobanteVenta.objects.filter(tipo=tipo, punto_venta=punto_venta, numero=numero).exists():
                    skipped_count += 1
                    continue

                tipo_doc_val = row.get('Tipo Doc. Receptor', '').strip()
                try:
                    tipo_doc_receptor = int(tipo_doc_val) if tipo_doc_val else 99
                except ValueError:
                    tipo_doc_receptor = 99

                nro_doc_receptor = row.get('Nro. Doc. Receptor', '').strip() or '0'
                razon_social_receptor = row.get('Denominación Receptor', '').strip() or 'Consumidor Final'
                if len(razon_social_receptor) > 200:
                    razon_social_receptor = razon_social_receptor[:200]

                if tipo in [1, 2, 3]:
                    condicion_iva_receptor = 'RI'
                else:
                    condicion_iva_receptor = 'CF'

                neto_gravado = parse_decimal(row.get('Imp. Neto Gravado Total'))
                neto_no_gravado = parse_decimal(row.get('Imp. Neto No Gravado'))
                exento = parse_decimal(row.get('Imp. Op. Exentas'))

                iva_27 = parse_decimal(row.get('IVA 27%'))
                iva_21 = parse_decimal(row.get('IVA 21%'))
                iva_105 = parse_decimal(row.get('IVA 10,5%'))
                iva_5 = parse_decimal(row.get('IVA 5%'))
                iva_25 = parse_decimal(row.get('IVA 2,5%'))

                total = parse_decimal(row.get('Imp. Total'))

                ComprobanteVenta.objects.create(
                    tipo=tipo,
                    punto_venta=punto_venta,
                    numero=numero,
                    fecha_emision=fecha_emision,
                    tipo_doc_receptor=tipo_doc_receptor,
                    nro_doc_receptor=nro_doc_receptor,
                    razon_social_receptor=razon_social_receptor,
                    condicion_iva_receptor=condicion_iva_receptor,
                    neto_gravado=neto_gravado,
                    neto_no_gravado=neto_no_gravado,
                    exento=exento,
                    iva_27=iva_27,
                    iva_21=iva_21,
                    iva_105=iva_105,
                    iva_5=iva_5,
                    iva_25=iva_25,
                    total=total,
                    cae=cae,
                    resultado='A',
                )
                imported_count += 1
            except Exception as e:
                errores.append(f'Fila {row_idx}: {str(e)}')

    return {
        'importados': imported_count,
        'omitidos': skipped_count,
        'errores': errores,
    }
