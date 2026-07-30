from django.core.management.base import BaseCommand
from notificaciones.services import generar_alertas_fiscales


class Command(BaseCommand):
    help = 'Genera alertas de vencimientos fiscales próximos'

    def handle(self, *args, **options):
        count = generar_alertas_fiscales()
        if count:
            self.stdout.write(
                self.style.SUCCESS(f'Se generaron {count} alertas fiscales.')
            )
        else:
            self.stdout.write(
                self.style.WARNING('No hay vencimientos fiscales próximos.')
            )
