import datetime
from decimal import Decimal
from django.core.management.base import BaseCommand
from fiscal.models import TopeMonotributo

class Command(BaseCommand):
    help = 'Popula la tabla TopeMonotributo con las escalas vigentes para el periodo fiscal 2026'

    def handle(self, *args, **options):
        # Escala 2026
        escalas = [
            ('A', Decimal('7813063.45'), Decimal('7813063.45')),
            ('B', Decimal('11447046.44'), Decimal('11447046.44')),
            ('C', Decimal('16050091.57'), Decimal('16050091.57')),
            ('D', Decimal('19926340.10'), Decimal('19926340.10')),
            ('E', Decimal('23439190.34'), Decimal('23439190.34')),
            ('F', Decimal('29374695.90'), Decimal('29374695.90')),
            ('G', Decimal('35128502.31'), Decimal('35128502.31')),
            ('H', Decimal('53267091.90'), Decimal('43534435.53')), # bienes, servicios
            ('I', Decimal('59657887.55'), Decimal('0.00')),
            ('J', Decimal('68318880.47'), Decimal('0.00')),
            ('K', Decimal('75286764.44'), Decimal('0.00')),
        ]

        # Limpiar existentes para la misma vigencia
        fecha_inicio = datetime.date(2026, 1, 1)
        TopeMonotributo.objects.filter(vigente_desde=fecha_inicio).delete()

        created_count = 0
        for cat, bienes, servicios in escalas:
            TopeMonotributo.objects.create(
                categoria=cat,
                tope_anual_bienes=bienes,
                tope_anual_servicios=servicios,
                vigente_desde=fecha_inicio,
            )
            created_count += 1

        self.stdout.write(self.style.SUCCESS(f'Escalas del Monotributo para 2026 creadas con éxito: {created_count} categorías.'))
