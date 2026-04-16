"""
Management command to generate fiscal notifications.

Usage:
    python manage.py generar_alertas_fiscales

Designed to be run daily via cron, Task Scheduler, or Celery beat.
"""

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = 'Genera alertas fiscales (vencimientos, facturas sin CAE, tope Monotributo)'

    def handle(self, *args, **options):
        from fiscal.services.notificaciones_fiscal import generar_alertas_fiscales
        count = generar_alertas_fiscales()
        self.stdout.write(
            self.style.SUCCESS(f'{count} notificación(es) fiscal(es) creada(s).')
        )
