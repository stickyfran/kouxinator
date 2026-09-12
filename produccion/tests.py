from django.test import TestCase, Client
from django.contrib.auth.models import User
from django.urls import reverse
from produccion.models import Taller, Modelo, UnidadFisica, RemitoTaller, PagoTaller


class ProduccionOptimizationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='admin_test', email='admin@test.com', password='password123'
        )
        self.client = Client()
        self.client.force_login(self.user)

        self.taller = Taller.objects.create(
            nombre='Taller Central', tipo='AMBOS', precio_estandar_corte=100, precio_estandar_confeccion=200
        )
        self.modelo = Modelo.objects.create(
            nombre='Campera Alpha', talle='M', color='Negro', genero='M', precio_lista=15000
        )
        self.unidad = UnidadFisica.objects.create(
            modelo=self.modelo,
            estado_produccion='CORTE',
            taller_corte=self.taller,
            costo_corte_real=100,
        )
        self.remito = RemitoTaller.objects.create(
            taller=self.taller, tipo='CORTE'
        )
        self.remito.unidades.add(self.unidad)

    def test_taller_list_status_and_context(self):
        url = reverse('produccion:taller_list')
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertIn('total_en_proceso', response.context)
        self.assertIn('sugerencias', response.context)

    def test_taller_detail_status_and_context(self):
        url = reverse('produccion:taller_detail', args=[self.taller.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertIn('remitos_por_mes', response.context)
        self.assertIn('en_corte', response.context)

    def test_taller_remito_snippet_endpoint(self):
        url = reverse('produccion:taller_remito_snippet', args=[self.remito.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Campera Alpha')

    def test_modelo_list_status_and_context(self):
        url = reverse('produccion:modelo_list')
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertIn('grupos', response.context)
        self.assertIn('personalizadas', response.context)
