from django.test import TestCase, Client
from django.contrib.auth.models import User
from django.urls import reverse
from ventas.models import Pedido, Cliente, CanalVenta, EstadoPedido, DetallePedido
from produccion.models import Modelo, UnidadFisica, Taller


class VentasOptimizationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='admin_ventas', email='ventas@test.com', password='password123'
        )
        self.client = Client()
        self.client.force_login(self.user)

        self.canal = CanalVenta.objects.create(nombre='Local', color='#4f46e5')
        self.estado_log = EstadoPedido.objects.create(nombre='En Producción', color='#ea580c')
        self.cliente = Cliente.objects.create(nombre='Cliente Mayorista Test', es_mayorista=True)

        self.taller = Taller.objects.create(nombre='Taller Confeccion', tipo='CONFECCION')
        self.modelo = Modelo.objects.create(nombre='Campera Beta', talle='L', color='Azul', genero='M', precio_lista=25000)

        self.pedido = Pedido.objects.create(
            canal=self.canal,
            estado_logistico=self.estado_log,
            cliente=self.cliente,
            monto_total=50000,
        )
        self.unidad = UnidadFisica.objects.create(
            modelo=self.modelo,
            pedido=self.pedido,
            estado_produccion='CONFECCION',
            taller_confeccion=self.taller,
        )
        self.detalle = DetallePedido.objects.create(
            pedido=self.pedido,
            unidad_fisica=self.unidad,
            precio_final_cobrado=50000,
        )

    def test_pedidos_produccion_status_and_filtering(self):
        url = reverse('ventas:pedidos_produccion')
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertIn('pedidos_data', response.context)
        self.assertIn('badge_counts', response.context)
        self.assertIn('clientes_mayoristas', response.context)

        # Check unit price mapping
        pedidos_data = response.context['pedidos_data']
        self.assertTrue(len(pedidos_data) >= 1)
        first_unit = pedidos_data[0]['unidades'][0]
        self.assertEqual(first_unit.precio_cobrado, 50000)

    def test_pedidos_produccion_filter_todos(self):
        url = reverse('ventas:pedidos_produccion') + '?estado=todos'
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['estado_filter'], 'todos')
