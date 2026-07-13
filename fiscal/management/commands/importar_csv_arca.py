import csv
import datetime
from decimal import Decimal
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from fiscal.models import ComprobanteVenta

class Command(BaseCommand):
    help = 'Importa comprobantes de venta emitidos desde un CSV de "Mis Comprobantes" de ARCA'

    def add_arguments(self, parser):
        parser.add_argument('csv_file', type=str, help='Ruta al archivo CSV de ARCA')

    def handle(self, *args, **options):
        csv_file_path = options['csv_file']

        self.stdout.write(self.style.NOTICE(f'Iniciando importación desde: {csv_file_path}'))

        try:
            # Intentar abrir con utf-8-sig (para manejar BOM si existe) o latin-1
            try:
                with open(csv_file_path, mode='r', encoding='utf-8-sig') as f:
                    content = f.read()
            except UnicodeDecodeError:
                with open(csv_file_path, mode='r', encoding='latin-1') as f:
                    content = f.read()

            # Separar por líneas y detectar si usa ';' o ','
            lines = content.splitlines()
            if not lines:
                raise CommandError('El archivo CSV está vacío')

            delimiter = ';' if ';' in lines[0] else ','
            reader = csv.DictReader(lines, delimiter=delimiter)

            imported_count = 0
            skipped_count = 0

            def parse_decimal(val):
                if not val or val.strip() == '':
                    return Decimal('0.00')
                # ARCA usa ',' como decimal. Quitamos puntos de miles y cambiamos coma por punto
                val_clean = val.strip().replace('.', '').replace(',', '.')
                try:
                    return Decimal(val_clean)
                except Exception:
                    return Decimal('0.00')

            with transaction.atomic():
                for row in reader:
                    # Saltar si no tiene campos clave
                    if 'Fecha de Emisión' not in row or 'Tipo de Comprobante' not in row:
                        self.stdout.write(self.style.WARNING(f'Fila sin cabecera correcta o vacía: {row}'))
                        continue

                    fecha_str = row['Fecha de Emisión'].strip()
                    tipo_str = row['Tipo de Comprobante'].strip()
                    pv_str = row['Punto de Venta'].strip()
                    nro_str = row['Número Desde'].strip()

                    if not fecha_str or not tipo_str or not pv_str or not nro_str:
                        continue

                    # Parsear campos clave
                    try:
                        fecha_emision = datetime.date.fromisoformat(fecha_str)
                    except ValueError:
                        try:
                            fecha_emision = datetime.datetime.strptime(fecha_str, '%d/%m/%Y').date()
                        except ValueError:
                            self.stdout.write(self.style.ERROR(f'Fecha inválida: {fecha_str}'))
                            continue

                    tipo = int(tipo_str)
                    punto_venta = int(pv_str)
                    numero = int(nro_str)
                    cae = row.get('Cód. Autorización', '').strip()

                    # Verificar duplicado
                    if ComprobanteVenta.objects.filter(tipo=tipo, punto_venta=punto_venta, numero=numero).exists():
                        skipped_count += 1
                        continue

                    # Doc del receptor
                    tipo_doc_val = row.get('Tipo Doc. Receptor', '').strip()
                    try:
                        tipo_doc_receptor = int(tipo_doc_val) if tipo_doc_val else 99
                    except ValueError:
                        tipo_doc_receptor = 99

                    nro_doc_receptor = row.get('Nro. Doc. Receptor', '').strip() or '0'
                    razon_social_receptor = row.get('Denominación Receptor', '').strip() or 'Consumidor Final'
                    if len(razon_social_receptor) > 200:
                        razon_social_receptor = razon_social_receptor[:200]

                    # Determinar condición IVA aproximada basándose en tipo doc o tipo cbte
                    if tipo in [1, 2, 3]:
                        condicion_iva_receptor = 'RI'
                    else:
                        condicion_iva_receptor = 'CF'

                    # Importes
                    neto_gravado = parse_decimal(row.get('Imp. Neto Gravado Total'))
                    neto_no_gravado = parse_decimal(row.get('Imp. Neto No Gravado'))
                    exento = parse_decimal(row.get('Imp. Op. Exentas'))

                    # Desglosar alícuotas
                    iva_27 = parse_decimal(row.get('IVA 27%'))
                    iva_21 = parse_decimal(row.get('IVA 21%'))
                    iva_105 = parse_decimal(row.get('IVA 10,5%'))
                    iva_5 = parse_decimal(row.get('IVA 5%'))
                    iva_25 = parse_decimal(row.get('IVA 2,5%'))

                    total = parse_decimal(row.get('Imp. Total'))

                    # Crear comprobante de venta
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

            self.stdout.write(self.style.SUCCESS(
                f'Importación finalizada. Importados: {imported_count}. Omitidos (duplicados): {skipped_count}.'
            ))

        except Exception as e:
            raise CommandError(f'Error al procesar el archivo CSV: {e}')
