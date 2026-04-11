"""Management command para generar alertas automáticamente.
Uso: python manage.py generar_alertas
Se puede ejecutar con cron/scheduler."""
from django.core.management.base import BaseCommand
from notificaciones.services import generar_alertas


class Command(BaseCommand):
    help = 'Genera alertas de stock bajo y retrasos en producción'

    def handle(self, *args, **options):
        count = generar_alertas()
        self.stdout.write(
            self.style.SUCCESS(f'Se generaron {count} alertas nuevas.')
            if count else
            self.style.WARNING('No se detectaron situaciones que requieran alerta.')
        )
