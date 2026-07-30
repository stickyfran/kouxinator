from django.core.management.base import BaseCommand
from notificaciones.integracion_alerts import (
    generar_alerta_nuevos_ml,
    generar_alerta_nuevos_woo,
)


class Command(BaseCommand):
    help = 'Genera alertas por nuevos pedidos de Mercado Libre y WooCommerce sin importar'

    def handle(self, *args, **options):
        ml_count = generar_alerta_nuevos_ml()
        woo_count = generar_alerta_nuevos_woo()
        total = ml_count + woo_count
        if total:
            self.stdout.write(
                self.style.SUCCESS(
                    f'Se generaron {total} alertas de integración '
                    f'(ML: {ml_count}, Woo: {woo_count}).'
                )
            )
        else:
            self.stdout.write(self.style.WARNING('No hay nuevos pedidos externos.'))
