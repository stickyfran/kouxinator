from django.core.management.base import BaseCommand, CommandError
from fiscal.importers.arca_ventas import procesar_csv_arca_ventas

class Command(BaseCommand):
    help = 'Importa comprobantes de venta emitidos desde un CSV de "Mis Comprobantes" de ARCA'

    def add_arguments(self, parser):
        parser.add_argument('csv_file', type=str, help='Ruta al archivo CSV de ARCA')

    def handle(self, *args, **options):
        csv_file_path = options['csv_file']

        self.stdout.write(self.style.NOTICE(f'Iniciando importación desde: {csv_file_path}'))

        try:
            with open(csv_file_path, mode='rb') as f:
                res = procesar_csv_arca_ventas(f)

            if res['errores']:
                for err in res['errores']:
                    self.stdout.write(self.style.ERROR(err))

            self.stdout.write(self.style.SUCCESS(
                f"Importación finalizada. Importados: {res['importados']}. Omitidos (duplicados): {res['omitidos']}."
            ))

        except Exception as e:
            raise CommandError(f'Error al procesar el archivo CSV: {e}')
