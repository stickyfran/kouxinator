"""
Management command para exportar datos a Google Sheets.
Uso manual:   python manage.py exportar_gsheets
Uso con cron: Agregar al crontab o al Programador de Tareas de Windows.

Si --check-schedule está activo, solo exporta si la hora actual
coincide con la hora configurada (±5 min). Ideal para ejecutar
cada minuto desde cron y dejar que el comando decida si exportar.
"""
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone


class Command(BaseCommand):
    help = 'Exporta ventas, stock y talleres a Google Sheets.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--check-schedule',
            action='store_true',
            help='Solo exporta si la hora actual coincide con la hora configurada (±5 min).',
        )

    def handle(self, *args, **options):
        from produccion.models import ConfiguracionGSheets
        from produccion.gsheets_export import exportar_a_gsheets

        config = ConfiguracionGSheets.get_solo()

        if options['check_schedule']:
            if not config.exportacion_activa:
                self.stdout.write('Exportación automática desactivada. Saliendo.')
                return
            if not config.hora_exportacion:
                self.stdout.write('No se configuró hora de exportación. Saliendo.')
                return

            ahora = timezone.localtime().time()
            hora_cfg = config.hora_exportacion
            # Comparar dentro de ventana de 5 minutos
            from datetime import datetime, date
            dt_ahora = datetime.combine(date.today(), ahora)
            dt_cfg = datetime.combine(date.today(), hora_cfg)
            diff = abs((dt_ahora - dt_cfg).total_seconds())
            if diff > 300:  # 5 minutos
                return  # Silenciosamente no hacer nada

            # Evitar exportar dos veces en la misma ventana
            if config.ultimo_export:
                ultimo_local = timezone.localtime(config.ultimo_export)
                if (timezone.localtime() - ultimo_local) < timedelta(minutes=10):
                    return

        self.stdout.write('Iniciando exportación a Google Sheets...')
        error = exportar_a_gsheets()

        if error:
            self.stderr.write(self.style.ERROR(f'Error: {error}'))
        else:
            self.stdout.write(self.style.SUCCESS('Exportación completada exitosamente.'))
