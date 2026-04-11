from django.core.management.base import BaseCommand
from produccion.models import Taller, Modelo, UnidadFisica
from ventas.models import CanalVenta, EstadoPedido


class Command(BaseCommand):
    help = 'Carga datos iniciales de prueba'

    def handle(self, *args, **options):
        # Talleres
        talleres_data = [
            ('Taller Rivadavia', 'CORTE', 'Juan - 1155443322', 'Rivadavia 1234'),
            ('Taller Don Carlos', 'CONFECCION', 'Carlos - 1166554433', 'Corrientes 567'),
            ('Taller Multiuso', 'AMBOS', 'Maria - 1177665544', 'Av. Santa Fe 890'),
        ]
        for nombre, tipo, contacto, direccion in talleres_data:
            Taller.objects.get_or_create(
                nombre=nombre,
                defaults={'tipo': tipo, 'contacto': contacto, 'direccion': direccion}
            )
        self.stdout.write(self.style.SUCCESS(f'Talleres: {Taller.objects.count()}'))

        # Modelos
        modelos_data = [
            ('Biker Pro', 'M', 'Negro', 85000),
            ('Biker Pro', 'L', 'Negro', 85000),
            ('Biker Pro', 'XL', 'Negro', 90000),
            ('Biker Pro', 'M', 'Marron', 85000),
            ('Urban Classic', 'S', 'Beige', 72000),
            ('Urban Classic', 'M', 'Beige', 72000),
            ('Urban Classic', 'L', 'Negro', 75000),
            ('Racer Slim', 'M', 'Bordo', 95000),
            ('Racer Slim', 'L', 'Bordo', 95000),
            ('Oversize Street', 'L', 'Blanco', 68000),
            ('Oversize Street', 'XL', 'Blanco', 68000),
        ]
        for nombre, talle, color, precio in modelos_data:
            Modelo.objects.get_or_create(
                nombre=nombre, talle=talle, color=color,
                defaults={'precio_lista': precio}
            )
        self.stdout.write(self.style.SUCCESS(f'Modelos: {Modelo.objects.count()}'))

        # Canales de Venta
        for nombre in ['Local', 'MercadoLibre', 'Web', 'Instagram']:
            CanalVenta.objects.get_or_create(nombre=nombre)
        self.stdout.write(self.style.SUCCESS(f'Canales de venta: {CanalVenta.objects.count()}'))

        # Estados de Pedido
        for nombre in ['Etiqueta', 'Enviado', 'Entregado', 'Cambio a Koux', 'Devolucion', 'Cancelado']:
            EstadoPedido.objects.get_or_create(nombre=nombre)
        self.stdout.write(self.style.SUCCESS(f'Estados de pedido: {EstadoPedido.objects.count()}'))

        # Unidades Fisicas
        t_corte = Taller.objects.filter(tipo__in=['CORTE', 'AMBOS']).first()
        t_conf = Taller.objects.filter(tipo__in=['CONFECCION', 'AMBOS']).first()

        if UnidadFisica.objects.count() == 0:
            modelos = list(Modelo.objects.all()[:6])
            estados = ['PENDIENTE', 'CORTE', 'CONFECCION', 'STOCK', 'STOCK', 'STOCK']
            for modelo, estado in zip(modelos, estados):
                UnidadFisica.objects.create(
                    modelo=modelo,
                    estado_produccion=estado,
                    taller_corte=t_corte,
                    costo_corte_real=12000,
                    taller_confeccion=t_conf if estado in ('CONFECCION', 'STOCK') else None,
                    costo_confeccion_real=25000 if estado in ('CONFECCION', 'STOCK') else 0,
                )
            # Una personalizada
            UnidadFisica.objects.create(
                modelo=modelos[0],
                estado_produccion='PERSONALIZADA',
                taller_corte=t_corte,
                costo_corte_real=15000,
                es_personalizada=True,
                notas_medidas='Manga: 62cm, Hombro: 48cm, Largo: 65cm. Cliente pide cierre YKK dorado.',
            )
            self.stdout.write(self.style.SUCCESS(f'Unidades fisicas: {UnidadFisica.objects.count()}'))
        else:
            self.stdout.write(f'Unidades fisicas ya existen: {UnidadFisica.objects.count()}')

        self.stdout.write(self.style.SUCCESS('\nSeed completado!'))
