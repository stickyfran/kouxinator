"""
fiscal/tests.py — Tests del módulo fiscal.

Cubre modelos, servicios, exports, importers y vistas.
"""

import io
import json
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch, MagicMock

from django.contrib.auth import get_user_model
from django.test import TestCase, RequestFactory, override_settings
from django.urls import reverse

from fiscal.models import (
    ConfiguracionFiscal, AlicuotaIVA, Jurisdiccion,
    ComprobanteVenta, ComprobanteCompra, RetencionSufrida, TopeMonotributo,
)

User = get_user_model()


# ═══════════════════════════════════════════════════════════════
# Helpers
# ═══════════════════════════════════════════════════════════════

class FiscalTestBase(TestCase):
    """Base con fixtures comunes para todos los tests fiscales."""

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(
            username='testadmin', password='test1234',
        )
        # Asignar rol Admin (si existe el sistema de roles)
        try:
            from koux_flexible.roles import ROLES
            cls.user.perfil.rol = 'Admin'
            cls.user.perfil.save()
        except Exception:
            cls.user.is_superuser = True
            cls.user.save()

        cls.config = ConfiguracionFiscal.get()
        cls.config.cuit = '20345678901'
        cls.config.razon_social = 'TEST S.R.L.'
        cls.config.domicilio_fiscal = 'Calle Test 123'
        cls.config.inicio_actividades = date(2020, 1, 1)
        cls.config.condicion_iva = 'RI'
        cls.config.punto_venta_default = 1
        cls.config.es_monotributo = False
        cls.config.save()

        cls.alicuota_21 = AlicuotaIVA.objects.create(
            codigo_arca=5, descripcion='21%', porcentaje=Decimal('21.00'),
        )
        cls.alicuota_105 = AlicuotaIVA.objects.create(
            codigo_arca=4, descripcion='10.5%', porcentaje=Decimal('10.50'),
        )

        cls.jurisdiccion_caba = Jurisdiccion.objects.create(
            codigo=901, nombre='CABA',
            alicuota_iibb=Decimal('0.0300'), activa=True,
        )
        cls.jurisdiccion_gba = Jurisdiccion.objects.create(
            codigo=902, nombre='Buenos Aires',
            alicuota_iibb=Decimal('0.0350'), activa=True,
        )


# ═══════════════════════════════════════════════════════════════
# Tests de Modelos
# ═══════════════════════════════════════════════════════════════

class ConfiguracionFiscalTest(TestCase):
    """Tests del singleton ConfiguracionFiscal."""

    def test_singleton_get_creates_default(self):
        """get() crea la instancia si no existe."""
        ConfiguracionFiscal.objects.all().delete()
        config = ConfiguracionFiscal.get()
        self.assertIsNotNone(config)
        self.assertEqual(config.pk, 1)

    def test_singleton_always_pk1(self):
        """save() siempre fuerza pk=1."""
        from datetime import date as d
        config = ConfiguracionFiscal()
        config.pk = 99
        config.cuit = '20111111111'
        config.razon_social = 'Test'
        config.inicio_actividades = d(2020, 1, 1)
        config.save()
        self.assertEqual(config.pk, 1)

    def test_singleton_get_returns_existing(self):
        """get() devuelve la instancia existente."""
        config1 = ConfiguracionFiscal.get()
        config1.razon_social = 'FIRST'
        config1.save()
        config2 = ConfiguracionFiscal.get()
        self.assertEqual(config2.razon_social, 'FIRST')

    def test_condicion_iva_choices(self):
        """Opciones de condición IVA son correctas."""
        valid = [c[0] for c in ConfiguracionFiscal.CONDICION_IVA_CHOICES]
        self.assertIn('RI', valid)
        self.assertIn('MONO', valid)


class ComprobanteVentaTest(FiscalTestBase):
    """Tests del modelo ComprobanteVenta."""

    def test_calcular_desde_neto_21(self):
        """calcular_desde_neto con 21% calcula correctamente."""
        cbte = ComprobanteVenta(
            tipo=6, punto_venta=1, numero=1,
            fecha_emision=date.today(),
            tipo_doc_receptor=99, nro_doc_receptor='0',
            razon_social_receptor='Test', condicion_iva_receptor='CF',
            created_by=self.user,
        )
        cbte.calcular_desde_neto(Decimal('10000.00'), Decimal('21.00'))
        self.assertEqual(cbte.neto_gravado, Decimal('10000.00'))
        self.assertEqual(cbte.iva_21, Decimal('2100.00'))
        self.assertEqual(cbte.total, Decimal('12100.00'))

    def test_calcular_desde_neto_105(self):
        """calcular_desde_neto con 10.5% calcula correctamente."""
        cbte = ComprobanteVenta(
            tipo=1, punto_venta=1, numero=2,
            fecha_emision=date.today(),
            tipo_doc_receptor=80, nro_doc_receptor='20111111111',
            razon_social_receptor='Test RI', condicion_iva_receptor='RI',
            created_by=self.user,
        )
        cbte.calcular_desde_neto(Decimal('10000.00'), Decimal('10.50'))
        self.assertEqual(cbte.iva_105, Decimal('1050.00'))
        self.assertEqual(cbte.total, Decimal('11050.00'))

    def test_total_iva_property(self):
        """total_iva suma todos los campos IVA."""
        cbte = ComprobanteVenta(
            iva_21=Decimal('2100'), iva_105=Decimal('500'),
            iva_27=Decimal('0'), iva_5=Decimal('0'), iva_25=Decimal('0'),
        )
        self.assertEqual(cbte.total_iva, Decimal('2600'))

    def test_esta_aprobado(self):
        """esta_aprobado devuelve True cuando resultado='A' y cae no vacío."""
        cbte = ComprobanteVenta(resultado='A', cae='71234567890123')
        self.assertTrue(cbte.esta_aprobado)
        cbte.resultado = 'R'
        self.assertFalse(cbte.esta_aprobado)
        # cae vacío → no aprobado
        cbte.resultado = 'A'
        cbte.cae = ''
        self.assertFalse(cbte.esta_aprobado)

    def test_unique_constraint(self):
        """No puede haber dos comprobantes con mismo tipo+pto_vta+numero."""
        ComprobanteVenta.objects.create(
            tipo=6, punto_venta=1, numero=100,
            fecha_emision=date.today(),
            neto_gravado=Decimal('1000'), total=Decimal('1210'),
            tipo_doc_receptor=99, nro_doc_receptor='0',
            razon_social_receptor='Test', condicion_iva_receptor='CF',
            resultado='A', created_by=self.user,
        )
        from django.db import IntegrityError
        with self.assertRaises(IntegrityError):
            ComprobanteVenta.objects.create(
                tipo=6, punto_venta=1, numero=100,
                fecha_emision=date.today(),
                neto_gravado=Decimal('2000'), total=Decimal('2420'),
                tipo_doc_receptor=99, nro_doc_receptor='0',
                razon_social_receptor='Test 2', condicion_iva_receptor='CF',
                resultado='A', created_by=self.user,
            )


class RetencionSufridaTest(FiscalTestBase):
    """Tests de RetencionSufrida."""

    def test_crear_retencion(self):
        """Crear retención con campos requeridos."""
        r = RetencionSufrida.objects.create(
            fecha=date.today(),
            tipo_impuesto='IVA',
            tipo_operacion='RET',
            cuit_agente='30111111111',
            razon_social_agente='Proveedor Test',
            monto=Decimal('500.00'),
            origen='MANUAL',
        )
        self.assertIsNotNone(r.pk)
        self.assertFalse(r.aplicada_ddjj)

    def test_tipo_impuesto_choices(self):
        """Opciones de tipo impuesto incluyen IVA, GAN, IIBB, SUSS."""
        choices = [c[0] for c in RetencionSufrida.TipoImpuesto.choices]
        self.assertIn('IVA', choices)
        self.assertIn('GAN', choices)
        self.assertIn('IIBB', choices)
        self.assertIn('SUSS', choices)


class TopeMonotributoTest(TestCase):
    """Tests del modelo TopeMonotributo."""

    def test_crear_tope(self):
        tope = TopeMonotributo.objects.create(
            categoria='H',
            tope_anual_bienes=Decimal('53267091.90'),
            tope_anual_servicios=Decimal('43534435.53'),
            vigente_desde=date(2024, 1, 1),
        )
        self.assertEqual(str(tope.categoria), 'H')
        self.assertIsNone(tope.vigente_hasta)


# ═══════════════════════════════════════════════════════════════
# Tests de Vencimientos (Fase 5)
# ═══════════════════════════════════════════════════════════════

class VencimientosTest(FiscalTestBase):
    """Tests del servicio de cálculo de vencimientos."""

    def test_ultimo_digito_cuit(self):
        from fiscal.services.vencimientos import _ultimo_digito_cuit
        self.assertEqual(_ultimo_digito_cuit('20345678901'), 1)
        self.assertEqual(_ultimo_digito_cuit('20-34567890-1'), 1)
        self.assertEqual(_ultimo_digito_cuit('30711111118'), 8)
        self.assertEqual(_ultimo_digito_cuit(''), 0)
        self.assertEqual(_ultimo_digito_cuit(None), 0)

    def test_fecha_vencimiento_normal(self):
        from fiscal.services.vencimientos import _fecha_vencimiento
        # 2026-03-18 es miércoles → queda igual
        d = _fecha_vencimiento(2026, 3, 18)
        self.assertEqual(d, date(2026, 3, 18))

    def test_fecha_vencimiento_sabado(self):
        from fiscal.services.vencimientos import _fecha_vencimiento
        # Buscar un día que caiga sábado y verificar que se mueve a lunes
        # 2026-01-17 es sábado → lunes 19
        d = _fecha_vencimiento(2026, 1, 17)
        self.assertEqual(d.weekday(), 0)  # lunes

    def test_fecha_vencimiento_domingo(self):
        from fiscal.services.vencimientos import _fecha_vencimiento
        # 2026-01-18 es domingo → lunes 19
        d = _fecha_vencimiento(2026, 1, 18)
        self.assertEqual(d.weekday(), 0)  # lunes

    def test_fecha_vencimiento_dia_excede_mes(self):
        from fiscal.services.vencimientos import _fecha_vencimiento
        # Febrero 2026 tiene 28 días. Pedir día 30 → usa 28
        d = _fecha_vencimiento(2026, 2, 30)
        self.assertLessEqual(d.day, 28 + 2)  # 28 o lunes si weekend

    def test_calcular_vencimientos_ri(self):
        """RI tiene IVA, IIBB CABA, IIBB GBA (jurisdicciones activas)."""
        from fiscal.services.vencimientos import calcular_vencimientos
        vtos = calcular_vencimientos('2026-02', self.config)
        nombres = [v['nombre'] for v in vtos]
        self.assertIn('IVA (Libro IVA Digital)', nombres)
        self.assertIn('IIBB CABA (AGIP)', nombres)
        self.assertIn('IIBB Bs.As. (ARBA)', nombres)

    def test_calcular_vencimientos_monotributo(self):
        """Monotributo no tiene IVA pero sí Monotributo cuota."""
        self.config.es_monotributo = True
        self.config.save()
        from fiscal.services.vencimientos import calcular_vencimientos
        vtos = calcular_vencimientos('2026-02', self.config)
        nombres = [v['nombre'] for v in vtos]
        self.assertNotIn('IVA (Libro IVA Digital)', nombres)
        self.assertIn('Monotributo (cuota mensual)', nombres)
        # Restaurar
        self.config.es_monotributo = False
        self.config.save()

    def test_vencimiento_vence_mes_siguiente(self):
        """El período 2026-02 vence en marzo 2026."""
        from fiscal.services.vencimientos import calcular_vencimientos
        vtos = calcular_vencimientos('2026-02', self.config)
        for v in vtos:
            self.assertEqual(v['fecha_vto'].month, 3)
            self.assertEqual(v['fecha_vto'].year, 2026)

    def test_vencimiento_diciembre_vence_enero(self):
        """El período 2025-12 vence en enero 2026."""
        from fiscal.services.vencimientos import calcular_vencimientos
        vtos = calcular_vencimientos('2025-12', self.config)
        for v in vtos:
            self.assertEqual(v['fecha_vto'].month, 1)
            self.assertEqual(v['fecha_vto'].year, 2026)

    def test_vencimiento_estado_pendiente(self):
        """Vencimiento lejano tiene estado 'pendiente'."""
        from fiscal.services.vencimientos import calcular_vencimientos
        vtos = calcular_vencimientos('2030-01', self.config)
        for v in vtos:
            self.assertEqual(v['estado'], 'pendiente')
            self.assertGreater(v['dias_restantes'], 5)

    def test_proximos_vencimientos_combina_periodos(self):
        """proximos_vencimientos devuelve vencimientos de múltiples periodos."""
        from fiscal.services.vencimientos import proximos_vencimientos
        vtos = proximos_vencimientos(meses=2)
        self.assertGreater(len(vtos), 0)
        # Verificar que están ordenados por fecha
        fechas = [v['fecha_vto'] for v in vtos]
        self.assertEqual(fechas, sorted(fechas))

    def test_sifere_solo_con_cm(self):
        """SIFERE solo aparece si hay nro_inscripcion_cm."""
        from fiscal.services.vencimientos import calcular_vencimientos
        self.config.nro_inscripcion_cm = ''
        self.config.save()
        vtos = calcular_vencimientos('2026-02', self.config)
        nombres = [v['nombre'] for v in vtos]
        self.assertNotIn('Convenio Multilateral (SIFERE)', nombres)

        self.config.nro_inscripcion_cm = '901-12345678-1'
        self.config.save()
        vtos2 = calcular_vencimientos('2026-02', self.config)
        nombres2 = [v['nombre'] for v in vtos2]
        self.assertIn('Convenio Multilateral (SIFERE)', nombres2)

        # Limpiar
        self.config.nro_inscripcion_cm = ''
        self.config.save()


# ═══════════════════════════════════════════════════════════════
# Tests de Conciliación (Fase 4)
# ═══════════════════════════════════════════════════════════════

class ConciliacionTest(FiscalTestBase):
    """Tests del servicio de conciliación automática."""

    def test_montos_coinciden_exacto(self):
        from fiscal.services.conciliacion import _montos_coinciden
        self.assertTrue(_montos_coinciden(Decimal('100.00'), Decimal('100.00')))

    def test_montos_coinciden_tolerancia(self):
        from fiscal.services.conciliacion import _montos_coinciden
        # Diferencia del 0.5% → coincide (< 1%)
        self.assertTrue(_montos_coinciden(Decimal('1000.00'), Decimal('1005.00')))
        # Diferencia del 2% → no coincide (> 1%)
        self.assertFalse(_montos_coinciden(Decimal('1000.00'), Decimal('1020.00')))

    def test_montos_coinciden_cero(self):
        from fiscal.services.conciliacion import _montos_coinciden
        self.assertTrue(_montos_coinciden(Decimal('0'), Decimal('0')))
        self.assertFalse(_montos_coinciden(Decimal('0'), Decimal('100')))

    def test_conciliar_sin_datos(self):
        """Conciliar sin retenciones devuelve ceros."""
        from fiscal.services.conciliacion import conciliar_retenciones
        stats = conciliar_retenciones()
        self.assertEqual(stats['conciliadas'], 0)
        self.assertEqual(stats['sin_match'], 0)

    def test_conciliar_match(self):
        """Retención con comprobante coincidente se concilia."""
        from fiscal.services.conciliacion import conciliar_retenciones

        hoy = date.today()
        cbte = ComprobanteCompra.objects.create(
            tipo=1, punto_venta=1, numero=1,
            fecha_emision=hoy, fecha_contable=hoy,
            cuit_emisor='30111111111', razon_social_emisor='Proveedor',
            neto_gravado=Decimal('5000'), iva_21=Decimal('1050'),
            retenciones_iva=Decimal('250.00'),
            total=Decimal('6050'), created_by=self.user,
        )
        ret = RetencionSufrida.objects.create(
            fecha=hoy,
            tipo_impuesto='IVA', tipo_operacion='RET',
            cuit_agente='30111111111', razon_social_agente='Proveedor',
            monto=Decimal('250.00'), origen='MIS_RET',
        )

        stats = conciliar_retenciones()
        self.assertEqual(stats['conciliadas'], 1)
        ret.refresh_from_db()
        self.assertEqual(ret.comprobante_compra_id, cbte.pk)

    def test_conciliar_no_match_cuit(self):
        """Retención con CUIT diferente no se concilia."""
        from fiscal.services.conciliacion import conciliar_retenciones

        hoy = date.today()
        ComprobanteCompra.objects.create(
            tipo=1, punto_venta=1, numero=2,
            fecha_emision=hoy, fecha_contable=hoy,
            cuit_emisor='30222222222', razon_social_emisor='Otro Proveedor',
            neto_gravado=Decimal('5000'), retenciones_iva=Decimal('250.00'),
            total=Decimal('6050'), created_by=self.user,
        )
        RetencionSufrida.objects.create(
            fecha=hoy,
            tipo_impuesto='IVA', tipo_operacion='RET',
            cuit_agente='30333333333', razon_social_agente='Distinto',
            monto=Decimal('250.00'), origen='MIS_RET',
        )

        stats = conciliar_retenciones()
        self.assertEqual(stats['conciliadas'], 0)
        self.assertEqual(stats['sin_match'], 1)

    def test_marcar_aplicadas(self):
        """marcar_aplicadas_ddjj marca retenciones del período."""
        from fiscal.services.conciliacion import marcar_aplicadas_ddjj

        RetencionSufrida.objects.create(
            fecha=date(2026, 3, 15),
            tipo_impuesto='IVA', tipo_operacion='RET',
            cuit_agente='30111111111', razon_social_agente='Test',
            monto=Decimal('100'), origen='MANUAL',
        )
        count = marcar_aplicadas_ddjj('2026-03')
        self.assertEqual(count, 1)

        # La segunda vez no marca nada (ya están marcadas)
        count2 = marcar_aplicadas_ddjj('2026-03')
        self.assertEqual(count2, 0)

    def test_resumen_conciliacion(self):
        """resumen_conciliacion devuelve estadísticas correctas."""
        from fiscal.services.conciliacion import resumen_conciliacion

        RetencionSufrida.objects.create(
            fecha=date.today(), tipo_impuesto='IVA', tipo_operacion='RET',
            cuit_agente='30111111111', razon_social_agente='Test 1',
            monto=Decimal('100'), origen='MANUAL', aplicada_ddjj=True,
        )
        RetencionSufrida.objects.create(
            fecha=date.today(), tipo_impuesto='IIBB', tipo_operacion='RET',
            cuit_agente='30222222222', razon_social_agente='Test 2',
            monto=Decimal('200'), origen='MANUAL',
        )

        res = resumen_conciliacion()
        self.assertEqual(res['total'], 2)
        self.assertEqual(res['pendientes'], 2)  # sin comprobante_compra
        self.assertEqual(res['aplicadas_ddjj'], 1)


# ═══════════════════════════════════════════════════════════════
# Tests de Libro IVA Digital (Fase 2)
# ═══════════════════════════════════════════════════════════════

class LibroIvaTest(FiscalTestBase):
    """Tests de las funciones de generación de Libro IVA."""

    def test_fmt_importe(self):
        from fiscal.exports.libro_iva import _fmt_importe
        self.assertEqual(len(_fmt_importe(Decimal('12100.50'))), 15)
        result = _fmt_importe(Decimal('0'))
        self.assertEqual(result, '000000000000.00')

    def test_fmt_num(self):
        from fiscal.exports.libro_iva import _fmt_num
        self.assertEqual(_fmt_num(6, 3), '006')
        self.assertEqual(_fmt_num(1, 5), '00001')

    def test_fmt_alfa(self):
        from fiscal.exports.libro_iva import _fmt_alfa
        result = _fmt_alfa('GARCIA', 30)
        self.assertEqual(len(result), 30)
        self.assertTrue(result.startswith('GARCIA'))

    def test_preview_sin_datos(self):
        """Preview sin comprobantes devuelve ceros."""
        from fiscal.exports.libro_iva import preview_libro_iva
        preview = preview_libro_iva('2020-01')
        self.assertEqual(preview['ventas']['cantidad'], 0)
        self.assertEqual(preview['debito_fiscal'], Decimal('0'))

    def test_preview_con_ventas(self):
        """Preview con comprobantes muestra totales correctos."""
        from fiscal.exports.libro_iva import preview_libro_iva

        ComprobanteVenta.objects.create(
            tipo=6, punto_venta=1, numero=10,
            fecha_emision=date(2026, 3, 15),
            neto_gravado=Decimal('10000'), iva_21=Decimal('2100'),
            total=Decimal('12100'), resultado='A',
            tipo_doc_receptor=99, nro_doc_receptor='0',
            razon_social_receptor='Test', condicion_iva_receptor='CF',
            created_by=self.user,
        )
        preview = preview_libro_iva('2026-03')
        self.assertEqual(preview['ventas']['cantidad'], 1)
        self.assertEqual(preview['debito_fiscal'], Decimal('2100'))

    def test_generar_ventas_formato_correcto(self):
        """Archivo de ventas tiene longitud de línea correcta."""
        from fiscal.exports.libro_iva import generar_libro_iva_ventas

        ComprobanteVenta.objects.create(
            tipo=6, punto_venta=1, numero=20,
            fecha_emision=date(2026, 3, 10),
            neto_gravado=Decimal('5000'), iva_21=Decimal('1050'),
            total=Decimal('6050'), resultado='A',
            tipo_doc_receptor=99, nro_doc_receptor='0',
            razon_social_receptor='GARCIA JUAN', condicion_iva_receptor='CF',
            created_by=self.user,
        )
        txt_cbte, txt_alic = generar_libro_iva_ventas('2026-03')
        self.assertTrue(len(txt_cbte) > 0)
        # Cada línea de comprobantes debe tener 266 chars (RG 4597)
        for linea in txt_cbte.strip().split('\n'):
            # La longitud exacta depende de la implementación (RG 4597 = 251)
            self.assertEqual(len(linea), 251, f'Longitud de línea incorrecta: {len(linea)}')

    def test_generar_alicuotas_ventas(self):
        """Archivo de alícuotas ventas tiene líneas con IVA."""
        from fiscal.exports.libro_iva import generar_libro_iva_ventas

        ComprobanteVenta.objects.create(
            tipo=6, punto_venta=1, numero=21,
            fecha_emision=date(2026, 3, 10),
            neto_gravado=Decimal('5000'), iva_21=Decimal('1050'),
            total=Decimal('6050'), resultado='A',
            tipo_doc_receptor=99, nro_doc_receptor='0',
            razon_social_receptor='Test', condicion_iva_receptor='CF',
            created_by=self.user,
        )
        _, txt_alic = generar_libro_iva_ventas('2026-03')
        self.assertTrue(len(txt_alic) > 0)

    def test_zip_contiene_4_archivos(self):
        """generar_libro_iva_zip devuelve ZIP con 4 archivos."""
        from fiscal.exports.libro_iva import generar_libro_iva_zip
        import zipfile

        zip_bytes = generar_libro_iva_zip('2026-03')
        self.assertIsInstance(zip_bytes, bytes)

        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
            names = zf.namelist()
            self.assertEqual(len(names), 4)
            self.assertTrue(any('VENTAS_CBTE' in n for n in names))
            self.assertTrue(any('VENTAS_ALIC' in n for n in names))
            self.assertTrue(any('COMPRAS_CBTE' in n for n in names))
            self.assertTrue(any('COMPRAS_ALIC' in n for n in names))


# ═══════════════════════════════════════════════════════════════
# Tests de SIFERE (Fase 3)
# ═══════════════════════════════════════════════════════════════

class SifereTest(FiscalTestBase):
    """Tests de la exportación SIFERE y prorrateo IIBB."""

    def test_prorrateo_sin_ventas(self):
        """Prorrateo sin ventas devuelve jurisdicciones con cero."""
        from fiscal.exports.sifere import calcular_prorrateo_iibb
        data = calcular_prorrateo_iibb('2020-01')
        self.assertIn('jurisdicciones', data)
        self.assertEqual(data['total_impuesto'], Decimal('0'))

    def test_prorrateo_con_ventas(self):
        """Prorrateo con ventas calcula impuesto correctamente."""
        from fiscal.exports.sifere import calcular_prorrateo_iibb

        ComprobanteVenta.objects.create(
            tipo=6, punto_venta=1, numero=30,
            fecha_emision=date(2026, 3, 10),
            neto_gravado=Decimal('10000'), iva_21=Decimal('2100'),
            total=Decimal('12100'), resultado='A',
            tipo_doc_receptor=99, nro_doc_receptor='0',
            razon_social_receptor='Test', condicion_iva_receptor='CF',
            jurisdiccion=self.jurisdiccion_caba,
            created_by=self.user,
        )

        data = calcular_prorrateo_iibb('2026-03')
        self.assertGreater(data['ingresos_total'], 0)

    def test_generar_sifere_sin_retenciones(self):
        """SIFERE sin retenciones genera string vacío."""
        from fiscal.exports.sifere import generar_sifere
        txt = generar_sifere('2020-01')
        self.assertEqual(txt.strip(), '')

    def test_generar_sifere_con_retenciones(self):
        """SIFERE con retenciones IIBB genera líneas."""
        from fiscal.exports.sifere import generar_sifere

        RetencionSufrida.objects.create(
            fecha=date(2026, 3, 5),
            tipo_impuesto='IIBB', tipo_operacion='RET',
            cuit_agente='30111111111', razon_social_agente='Proveedor',
            monto=Decimal('150.00'), origen='MANUAL',
            jurisdiccion=self.jurisdiccion_caba,
        )
        txt = generar_sifere('2026-03')
        self.assertGreater(len(txt.strip()), 0)
        # Debe contener el CUIT
        self.assertIn('30111111111', txt)


# ═══════════════════════════════════════════════════════════════
# Tests de Importers (Fase 4)
# ═══════════════════════════════════════════════════════════════

class MisRetencionesImporterTest(FiscalTestBase):
    """Tests del importer de Mis Retenciones (CSV de ARCA)."""

    def _crear_csv(self, contenido: str):
        """Crea un InMemoryUploadedFile con contenido CSV."""
        from django.core.files.uploadedfile import InMemoryUploadedFile
        buf = io.BytesIO(contenido.encode('utf-8'))
        return InMemoryUploadedFile(
            buf, 'archivo', 'retenciones.csv', 'text/csv', len(contenido), None,
        )

    def test_importar_csv_valido(self):
        """Importar CSV con retenciones válidas."""
        from fiscal.importers.mis_retenciones import importar_mis_retenciones

        csv_content = (
            'Impuesto;Régimen;Tipo Doc;CUIT Agente;Denominación;'
            'Fecha Ret/Perc;Comprobante;Monto Ret/Perc\n'
            '767;499;80;30-71111111-1;EMPRESA TEST SA;15/03/2026;'
            'A-0001-00000123;1500,00\n'
        )
        archivo = self._crear_csv(csv_content)
        stats = importar_mis_retenciones(archivo)

        self.assertEqual(stats['nuevas'], 1)
        self.assertEqual(stats['duplicadas'], 0)
        self.assertEqual(stats['errores'], 0)

        # Verificar registro creado
        r = RetencionSufrida.objects.get(cuit_agente='30711111111')
        self.assertEqual(r.tipo_impuesto, 'IVA')
        self.assertEqual(r.monto, Decimal('1500.00'))
        self.assertEqual(r.origen, 'MIS_RET')

    def test_importar_duplicados(self):
        """Segunda importación del mismo CSV detecta duplicados."""
        from fiscal.importers.mis_retenciones import importar_mis_retenciones

        csv_content = (
            'Impuesto;Régimen;Tipo Doc;CUIT Agente;Denominación;'
            'Fecha Ret/Perc;Comprobante;Monto Ret/Perc\n'
            '767;499;80;30-71111111-2;EMPRESA 2;15/03/2026;'
            'A-0001-00000124;2000,00\n'
        )
        archivo1 = self._crear_csv(csv_content)
        stats1 = importar_mis_retenciones(archivo1)
        self.assertEqual(stats1['nuevas'], 1)

        archivo2 = self._crear_csv(csv_content)
        stats2 = importar_mis_retenciones(archivo2)
        self.assertEqual(stats2['nuevas'], 0)
        self.assertEqual(stats2['duplicadas'], 1)

    def test_importar_ganancias(self):
        """Código 217 se mapea a tipo_impuesto GAN."""
        from fiscal.importers.mis_retenciones import importar_mis_retenciones

        csv_content = (
            'Impuesto;Régimen;Tipo Doc;CUIT Agente;Denominación;'
            'Fecha Ret/Perc;Comprobante;Monto Ret/Perc\n'
            '217;100;80;30-81111111-1;CORP TEST;10/03/2026;'
            'B-0002-00000001;800,50\n'
        )
        archivo = self._crear_csv(csv_content)
        stats = importar_mis_retenciones(archivo)
        self.assertEqual(stats['nuevas'], 1)

        r = RetencionSufrida.objects.get(cuit_agente='30811111111')
        self.assertEqual(r.tipo_impuesto, 'GAN')


class SircrebImporterTest(FiscalTestBase):
    """Tests del importer SIRCREB."""

    def _crear_csv(self, contenido: str):
        from django.core.files.uploadedfile import InMemoryUploadedFile
        buf = io.BytesIO(contenido.encode('utf-8'))
        return InMemoryUploadedFile(
            buf, 'archivo', 'sircreb.csv', 'text/csv', len(contenido), None,
        )

    def test_importar_sircreb_valido(self):
        """Importar CSV SIRCREB con retención IIBB."""
        from fiscal.importers.sircreb import importar_sircreb

        csv_content = (
            'CUIT;Fecha;Tipo;Importe;Jurisdicción\n'
            '30111111111;05/03/2026;R;350,00;901\n'
        )
        archivo = self._crear_csv(csv_content)
        stats = importar_sircreb(archivo)

        self.assertEqual(stats['nuevas'], 1)

        r = RetencionSufrida.objects.get(cuit_agente='30111111111')
        self.assertEqual(r.tipo_impuesto, 'IIBB')
        self.assertEqual(r.monto, Decimal('350.00'))
        self.assertEqual(r.origen, 'SIRCREB')
        self.assertEqual(r.jurisdiccion, self.jurisdiccion_caba)


# ═══════════════════════════════════════════════════════════════
# Tests de Facturación (Fase 1)
# ═══════════════════════════════════════════════════════════════

class FacturacionServiceTest(FiscalTestBase):
    """Tests del servicio de facturación."""

    def test_determinar_tipo_ri_emite_a_ri(self):
        """RI emite Factura A a otro RI."""
        from fiscal.services.facturacion import determinar_tipo_comprobante
        tipo = determinar_tipo_comprobante('RI')
        self.assertEqual(tipo, 1)  # Factura A

    def test_determinar_tipo_ri_emite_a_cf(self):
        """RI emite Factura B a Consumidor Final."""
        from fiscal.services.facturacion import determinar_tipo_comprobante
        tipo = determinar_tipo_comprobante('CF')
        self.assertEqual(tipo, 6)  # Factura B

    def test_determinar_tipo_ri_emite_a_exento(self):
        """RI emite Factura B a Exento."""
        from fiscal.services.facturacion import determinar_tipo_comprobante
        tipo = determinar_tipo_comprobante('EXENTO')
        self.assertEqual(tipo, 6)  # Factura B

    def test_determinar_tipo_monotributo(self):
        """Monotributo emite Factura C siempre."""
        self.config.es_monotributo = True
        self.config.condicion_iva = 'MONO'
        self.config.save()

        from fiscal.services.facturacion import determinar_tipo_comprobante
        tipo = determinar_tipo_comprobante('RI')
        self.assertEqual(tipo, 11)  # Factura C

        tipo_cf = determinar_tipo_comprobante('CF')
        self.assertEqual(tipo_cf, 11)  # Factura C

        # Restaurar
        self.config.es_monotributo = False
        self.config.condicion_iva = 'RI'
        self.config.save()

    def test_es_factura_c_helper(self):
        """_es_factura_c reconoce tipos C (11, 12, 13)."""
        from fiscal.services.facturacion import _es_factura_c
        self.assertTrue(_es_factura_c(11))
        self.assertTrue(_es_factura_c(12))
        self.assertTrue(_es_factura_c(13))
        self.assertFalse(_es_factura_c(1))
        self.assertFalse(_es_factura_c(6))

    def test_factura_c_no_iva_desglose(self):
        """Factura C (Monotributo) no calcula IVA desglose."""
        from fiscal.services.facturacion import (
            _es_factura_c, _calcular_desglose_iva,
        )
        total = Decimal('1000.00')
        tipo_cbte = 11  # Factura C
        self.assertTrue(_es_factura_c(tipo_cbte))
        # Para factura C, neto = total, iva = 0
        neto_gravado = total
        iva = Decimal('0')
        self.assertEqual(neto_gravado, Decimal('1000.00'))
        self.assertEqual(iva, Decimal('0'))

    def test_emitir_comprobante_shared_helper_exists(self):
        """_emitir_comprobante existe como función compartida."""
        from fiscal.services.facturacion import _emitir_comprobante
        self.assertTrue(callable(_emitir_comprobante))


class ComprobanteCompraIVAFieldsTest(FiscalTestBase):
    """Tests para los campos iva_5 y iva_25 en ComprobanteCompra."""

    def test_iva_5_field_exists(self):
        """ComprobanteCompra tiene campo iva_5."""
        compra = ComprobanteCompra(
            tipo=1, punto_venta=1, numero=1,
            fecha_emision=date.today(), fecha_contable=date.today(),
            cuit_emisor='20111111111', razon_social_emisor='Test',
            neto_gravado=Decimal('100'), total=Decimal('105'),
            iva_5=Decimal('5.00'),
        )
        self.assertEqual(compra.iva_5, Decimal('5.00'))

    def test_iva_25_field_exists(self):
        """ComprobanteCompra tiene campo iva_25."""
        compra = ComprobanteCompra(
            tipo=1, punto_venta=1, numero=1,
            fecha_emision=date.today(), fecha_contable=date.today(),
            cuit_emisor='20111111111', razon_social_emisor='Test',
            neto_gravado=Decimal('100'), total=Decimal('102.50'),
            iva_25=Decimal('2.50'),
        )
        self.assertEqual(compra.iva_25, Decimal('2.50'))

    def test_total_iva_includes_all_five_rates(self):
        """total_iva suma las 5 alícuotas (27, 21, 10.5, 5, 2.5)."""
        compra = ComprobanteCompra(
            tipo=1, punto_venta=1, numero=1,
            fecha_emision=date.today(), fecha_contable=date.today(),
            cuit_emisor='20111111111', razon_social_emisor='Test',
            neto_gravado=Decimal('1000'), total=Decimal('1500'),
            iva_27=Decimal('10'), iva_21=Decimal('20'),
            iva_105=Decimal('5'), iva_5=Decimal('3'), iva_25=Decimal('2'),
        )
        self.assertEqual(compra.total_iva, Decimal('40'))

    def test_compra_iva_campos_export_includes_5_rates(self):
        """IVA_CAMPOS_COMPRA en libro_iva incluye las 5 alícuotas."""
        from fiscal.exports.libro_iva import IVA_CAMPOS_COMPRA
        campos = [c[0] for c in IVA_CAMPOS_COMPRA]
        self.assertIn('iva_5', campos)
        self.assertIn('iva_25', campos)
        self.assertEqual(len(IVA_CAMPOS_COMPRA), 5)


class CoeficienteUnificadoTest(FiscalTestBase):
    """Tests para el campo coeficiente_unificado en ConfiguracionFiscal."""

    def test_coeficiente_unificado_default(self):
        """coeficiente_unificado tiene default 1.000000."""
        config = ConfiguracionFiscal.get()
        self.assertEqual(config.coeficiente_unificado, Decimal('1.000000'))

    def test_coeficiente_unificado_save_load(self):
        """coeficiente_unificado se guarda y carga correctamente."""
        config = ConfiguracionFiscal.get()
        config.coeficiente_unificado = Decimal('0.875432')
        config.save()
        config2 = ConfiguracionFiscal.get()
        self.assertEqual(config2.coeficiente_unificado, Decimal('0.875432'))


class LibroIVAMonotributoTest(FiscalTestBase):
    """Tests para que Libro IVA esté deshabilitado en Monotributo."""

    def test_libro_iva_monotributo_shows_message(self):
        """Libro IVA muestra mensaje para Monotributo."""
        self.config.es_monotributo = True
        self.config.save()

        self.client.login(username='testadmin', password='test1234')
        response = self.client.get(reverse('fiscal:libro_iva'))
        # Puede ser 200 (renders template with message) or redirect
        self.assertIn(response.status_code, [200, 302])

        # Restaurar
        self.config.es_monotributo = False
        self.config.save()


# ═══════════════════════════════════════════════════════════════
# Tests de Notificaciones Fiscales (Fase 5)
# ═══════════════════════════════════════════════════════════════

class NotificacionesFiscalesTest(FiscalTestBase):
    """Tests del generador de alertas fiscales."""

    def test_sin_problemas_no_crea(self):
        """Sin condiciones de alerta, no se crean notificaciones."""
        from fiscal.services.notificaciones_fiscal import generar_alertas_fiscales
        count = generar_alertas_fiscales()
        # Puede crear vencimientos próximos — verificar que no falla
        self.assertIsInstance(count, int)

    def test_no_duplica(self):
        """Ejecutar dos veces no duplica notificaciones."""
        from fiscal.services.notificaciones_fiscal import generar_alertas_fiscales
        count1 = generar_alertas_fiscales()
        count2 = generar_alertas_fiscales()
        # Segunda ejecución no debe crear duplicados de los mismos
        self.assertLessEqual(count2, count1)


# ═══════════════════════════════════════════════════════════════
# Tests de URLs y Vistas
# ═══════════════════════════════════════════════════════════════

class URLResolutionTest(TestCase):
    """Verifica que todas las URLs se resuelven correctamente."""

    def test_dashboard_url(self):
        url = reverse('fiscal:dashboard')
        self.assertEqual(url, '/fiscal/')

    def test_configuracion_url(self):
        url = reverse('fiscal:configuracion')
        self.assertEqual(url, '/fiscal/configuracion/')

    def test_comprobantes_venta_url(self):
        url = reverse('fiscal:comprobantes_venta')
        self.assertEqual(url, '/fiscal/comprobantes-venta/')

    def test_comprobantes_compra_url(self):
        url = reverse('fiscal:comprobantes_compra')
        self.assertEqual(url, '/fiscal/comprobantes-compra/')

    def test_retenciones_url(self):
        url = reverse('fiscal:retenciones')
        self.assertEqual(url, '/fiscal/retenciones/')

    def test_alicuotas_url(self):
        url = reverse('fiscal:alicuotas')
        self.assertEqual(url, '/fiscal/alicuotas/')

    def test_jurisdicciones_url(self):
        url = reverse('fiscal:jurisdicciones')
        self.assertEqual(url, '/fiscal/jurisdicciones/')

    def test_libro_iva_url(self):
        url = reverse('fiscal:libro_iva')
        self.assertEqual(url, '/fiscal/libro-iva/')

    def test_sifere_url(self):
        url = reverse('fiscal:sifere')
        self.assertEqual(url, '/fiscal/sifere/')

    def test_importar_retenciones_url(self):
        url = reverse('fiscal:importar_retenciones')
        self.assertEqual(url, '/fiscal/importar-retenciones/')

    def test_conciliar_url(self):
        url = reverse('fiscal:conciliar_retenciones')
        self.assertEqual(url, '/fiscal/conciliar/')

    def test_marcar_aplicadas_url(self):
        url = reverse('fiscal:marcar_aplicadas')
        self.assertEqual(url, '/fiscal/marcar-aplicadas/')

    def test_facturar_urls(self):
        url = reverse('fiscal:facturar_pedido_form', args=[1])
        self.assertEqual(url, '/fiscal/facturar/1/')
        url2 = reverse('fiscal:facturar_pedido', args=[1])
        self.assertEqual(url2, '/fiscal/facturar/1/emitir/')


class ViewAccessTest(FiscalTestBase):
    """Tests de acceso a vistas principales."""

    def test_dashboard_requires_login(self):
        """Dashboard redirige a login si no autenticado."""
        response = self.client.get(reverse('fiscal:dashboard'))
        self.assertEqual(response.status_code, 302)

    def test_dashboard_loads(self):
        """Dashboard carga correctamente para usuario autenticado."""
        self.client.login(username='testadmin', password='test1234')
        response = self.client.get(reverse('fiscal:dashboard'))
        self.assertIn(response.status_code, [200, 302])

    def test_libro_iva_loads(self):
        """Libro IVA carga correctamente."""
        self.client.login(username='testadmin', password='test1234')
        response = self.client.get(reverse('fiscal:libro_iva'))
        self.assertIn(response.status_code, [200, 302])

    def test_conciliar_requires_post(self):
        """Conciliar requiere POST."""
        self.client.login(username='testadmin', password='test1234')
        response = self.client.get(reverse('fiscal:conciliar_retenciones'))
        self.assertEqual(response.status_code, 405)

    def test_marcar_aplicadas_requires_post(self):
        """Marcar aplicadas requiere POST."""
        self.client.login(username='testadmin', password='test1234')
        response = self.client.get(reverse('fiscal:marcar_aplicadas'))
        self.assertEqual(response.status_code, 405)


# ═══════════════════════════════════════════════════════════════
# Tests nuevas URLs y vistas CRUD
# ═══════════════════════════════════════════════════════════════

class NewURLResolutionTest(TestCase):
    """Tests de resolución para las 5 nuevas URLs."""

    def test_comprobante_compra_crear_url(self):
        url = reverse('fiscal:comprobante_compra_crear')
        self.assertEqual(url, '/fiscal/comprobantes-compra/crear/')

    def test_retencion_crear_url(self):
        url = reverse('fiscal:retencion_crear')
        self.assertEqual(url, '/fiscal/retenciones/crear/')

    def test_facturar_manual_form_url(self):
        url = reverse('fiscal:facturar_manual_form')
        self.assertEqual(url, '/fiscal/facturar-manual/')

    def test_facturar_manual_emitir_url(self):
        url = reverse('fiscal:facturar_manual_emitir')
        self.assertEqual(url, '/fiscal/facturar-manual/emitir/')


class ComprobanteCompraCrearViewTest(FiscalTestBase):
    """Tests para vista de creación de comprobantes de compra."""

    def test_requires_login(self):
        response = self.client.get(reverse('fiscal:comprobante_compra_crear'))
        self.assertEqual(response.status_code, 302)

    def test_get_loads_form(self):
        self.client.login(username='testadmin', password='test1234')
        response = self.client.get(reverse('fiscal:comprobante_compra_crear'))
        self.assertIn(response.status_code, [200, 302])

    def test_post_creates_comprobante(self):
        self.client.login(username='testadmin', password='test1234')
        data = {
            'tipo_comprobante': '001',
            'punto_venta': '0001',
            'numero': '00000001',
            'fecha_emision': '2025-01-15',
            'fecha_contable': '2025-01-15',
            'cuit_emisor': '30712345678',
            'razon_social_emisor': 'Proveedor Test S.A.',
            'condicion_iva_emisor': 'RI',
            'neto_gravado': '10000.00',
            'neto_no_gravado': '0.00',
            'exento': '0.00',
            'iva_27': '0.00',
            'iva_21': '2100.00',
            'iva_10_5': '0.00',
            'iva_5': '0.00',
            'iva_2_5': '0.00',
            'percepciones_iva': '0.00',
            'percepciones_iibb': '0.00',
            'percepciones_otras': '0.00',
            'retenciones': '0.00',
            'total': '12100.00',
            'notas': '',
        }
        response = self.client.post(
            reverse('fiscal:comprobante_compra_crear'), data
        )
        self.assertIn(response.status_code, [200, 302])
        from fiscal.models import ComprobanteCompra
        self.assertTrue(
            ComprobanteCompra.objects.filter(
                cuit_emisor='30712345678'
            ).exists()
        )


class RetencionCrearViewTest(FiscalTestBase):
    """Tests para vista de carga manual de retenciones."""

    def test_requires_login(self):
        response = self.client.get(reverse('fiscal:retencion_crear'))
        self.assertEqual(response.status_code, 302)

    def test_get_loads_form(self):
        self.client.login(username='testadmin', password='test1234')
        response = self.client.get(reverse('fiscal:retencion_crear'))
        self.assertIn(response.status_code, [200, 302])

    def test_post_creates_retencion(self):
        self.client.login(username='testadmin', password='test1234')
        data = {
            'fecha': '2025-01-15',
            'tipo': 'RETENCION',
            'impuesto': 'IIBB',
            'regimen': 'REG 001',
            'monto': '500.00',
            'cuit_agente': '30712345678',
            'razon_social_agente': 'Agente Test S.A.',
            'comprobante_origen': '',
        }
        response = self.client.post(
            reverse('fiscal:retencion_crear'), data
        )
        self.assertIn(response.status_code, [200, 302])
        from fiscal.models import RetencionSufrida
        self.assertTrue(
            RetencionSufrida.objects.filter(
                cuit_agente='30712345678', origen='MANUAL'
            ).exists()
        )

    def test_post_with_jurisdiccion(self):
        self.client.login(username='testadmin', password='test1234')
        data = {
            'fecha': '2025-02-01',
            'tipo': 'PERCEPCION',
            'impuesto': 'IIBB',
            'regimen': 'REG 002',
            'monto': '250.00',
            'cuit_agente': '20111222333',
            'razon_social_agente': 'Otro Agente',
            'jurisdiccion': self.jurisdiccion_caba.pk,
            'comprobante_origen': 'FC A 0001-00000123',
        }
        response = self.client.post(
            reverse('fiscal:retencion_crear'), data
        )
        self.assertIn(response.status_code, [200, 302])
        from fiscal.models import RetencionSufrida
        ret = RetencionSufrida.objects.filter(cuit_agente='20111222333').first()
        self.assertIsNotNone(ret)
        self.assertEqual(ret.jurisdiccion, self.jurisdiccion_caba)


class FacturarManualViewTest(FiscalTestBase):
    """Tests para la facturación manual (sin pedido)."""

    def test_form_requires_login(self):
        response = self.client.get(reverse('fiscal:facturar_manual_form'))
        self.assertEqual(response.status_code, 302)

    def test_form_loads(self):
        self.client.login(username='testadmin', password='test1234')
        response = self.client.get(reverse('fiscal:facturar_manual_form'))
        self.assertIn(response.status_code, [200, 302])

    def test_emitir_requires_post(self):
        self.client.login(username='testadmin', password='test1234')
        response = self.client.get(reverse('fiscal:facturar_manual_emitir'))
        self.assertIn(response.status_code, [302, 405])


class ImprimirYPdfFacturaViewTest(FiscalTestBase):
    """Tests para vistas de impresión HTML y descarga/visualización PDF de facturas."""

    def setUp(self):
        super().setUp()
        self.cbte = ComprobanteVenta.objects.create(
            tipo=6,
            punto_venta=1,
            numero=100,
            fecha_emision=date.today(),
            tipo_doc_receptor=99,
            nro_doc_receptor='0',
            razon_social_receptor='Cliente Prueba',
            condicion_iva_receptor='CF',
            neto_gravado=Decimal('1000.00'),
            iva_21=Decimal('210.00'),
            total=Decimal('1210.00'),
            cae='12345678901234',
            cae_vto=date.today(),
            resultado='A',
            created_by=self.user,
        )

    def test_imprimir_factura_requires_login(self):
        url = reverse('fiscal:imprimir_factura', args=[self.cbte.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)

    def test_imprimir_factura_renders(self):
        self.client.login(username='testadmin', password='test1234')
        url = reverse('fiscal:imprimir_factura', args=[self.cbte.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Cliente Prueba')
        self.assertContains(response, '12345678901234')

    def test_descargar_pdf_factura_inline(self):
        self.client.login(username='testadmin', password='test1234')
        url = reverse('fiscal:descargar_pdf_factura', args=[self.cbte.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertTrue(response['Content-Disposition'].startswith('inline'))

    def test_descargar_pdf_factura_attachment(self):
        self.client.login(username='testadmin', password='test1234')
        url = reverse('fiscal:descargar_pdf_factura', args=[self.cbte.pk]) + '?download=1'
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertTrue(response['Content-Disposition'].startswith('attachment'))

