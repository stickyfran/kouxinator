"""
fiscal/models.py — Modelos del módulo de gestión fiscal.

Diseñado para Responsable Inscripto bajo Convenio Multilateral (CABA + GBA),
con soporte para alternar a Monotributo.

IMPORTANTE: No todos los pedidos generan comprobante fiscal.
El usuario decide manualmente cuáles facturar.
"""

from decimal import Decimal
from django.conf import settings
from django.db import models
from django.utils import timezone
from simple_history.models import HistoricalRecords

# Re-export TokenWSAA para que Django lo descubra en makemigrations
from fiscal.arca.wsaa import TokenWSAA  # noqa: F401


# ═══════════════════════════════════════════════════════════════
# Configuración global (Singleton)
# ═══════════════════════════════════════════════════════════════

class ConfiguracionFiscal(models.Model):
    """
    Datos del contribuyente y configuración del módulo fiscal.
    Solo existe una fila (pk=1).
    """
    cuit = models.CharField(max_length=11, verbose_name='CUIT (sin guiones)')
    razon_social = models.CharField(max_length=200, verbose_name='Razón social')
    domicilio_fiscal = models.CharField(max_length=300, blank=True, verbose_name='Domicilio fiscal')
    inicio_actividades = models.DateField(verbose_name='Inicio de actividades')

    CONDICION_IVA_CHOICES = [
        ('RI', 'Responsable Inscripto'),
        ('MONO', 'Monotributo'),
    ]
    condicion_iva = models.CharField(
        max_length=10, choices=CONDICION_IVA_CHOICES, default='RI',
        verbose_name='Condición frente al IVA',
    )

    # ── Certificados ARCA ──
    cert_pem = models.TextField(
        blank=True, verbose_name='Certificado .pem',
        help_text='Contenido del archivo .pem (tramitado en ARCA)',
    )
    key_pem = models.TextField(
        blank=True, verbose_name='Clave privada .key',
        help_text='Contenido del archivo .key generado con OpenSSL',
    )
    homologacion = models.BooleanField(
        default=True,
        verbose_name='Modo homologación',
        help_text='Activado = testing ARCA. Desactivar para producción.',
    )

    punto_venta_default = models.PositiveIntegerField(
        default=1, verbose_name='Punto de venta por defecto',
    )

    # ── Convenio Multilateral ──
    nro_inscripcion_cm = models.CharField(
        max_length=30, blank=True, verbose_name='Nro inscripción CM',
    )
    coeficiente_unificado = models.DecimalField(
        max_digits=10, decimal_places=6, default=Decimal('1.000000'),
        verbose_name='Coeficiente unificado CM',
        help_text='Coeficiente unificado del último período fijado por COMARB',
    )

    # ── Monotributo (si se alterna) ──
    es_monotributo = models.BooleanField(
        default=False,
        verbose_name='Operar como Monotributo',
        help_text='Si se activa, solo emite Factura C y se deshabilita IVA.',
    )
    categoria_monotributo = models.CharField(
        max_length=5, blank=True, verbose_name='Categoría Monotributo',
    )

    history = HistoricalRecords()

    class Meta:
        verbose_name = 'Configuración Fiscal'
        verbose_name_plural = 'Configuración Fiscal'

    def __str__(self):
        return f'{self.razon_social} ({self.cuit})'

    def save(self, *args, **kwargs):
        self.pk = 1  # Singleton
        super().save(*args, **kwargs)

    @classmethod
    def get(cls):
        """Obtener la configuración (crea una vacía si no existe)."""
        obj, _ = cls.objects.get_or_create(pk=1, defaults={
            'cuit': '00000000000',
            'razon_social': 'Sin configurar',
            'inicio_actividades': timezone.now().date(),
        })
        return obj


# ═══════════════════════════════════════════════════════════════
# Catálogos
# ═══════════════════════════════════════════════════════════════

class AlicuotaIVA(models.Model):
    """Catálogo de alícuotas IVA según codificación ARCA."""
    codigo_arca = models.IntegerField(
        unique=True, verbose_name='Código ARCA',
        help_text='3=0%, 4=10.5%, 5=21%, 6=27%, 8=5%, 9=2.5%',
    )
    descripcion = models.CharField(max_length=30, verbose_name='Descripción')
    porcentaje = models.DecimalField(
        max_digits=5, decimal_places=2, verbose_name='Porcentaje',
    )
    vigente = models.BooleanField(default=True)

    class Meta:
        verbose_name = 'Alícuota IVA'
        verbose_name_plural = 'Alícuotas IVA'
        ordering = ['porcentaje']

    def __str__(self):
        return f'{self.descripcion} ({self.porcentaje}%)'


class Jurisdiccion(models.Model):
    """
    Jurisdicciones de Convenio Multilateral según codificación COMARB.
    Solo se activan las jurisdicciones donde se opera.
    """
    codigo = models.PositiveSmallIntegerField(
        unique=True, verbose_name='Código COMARB',
        help_text='901=CABA, 902=Buenos Aires, etc.',
    )
    nombre = models.CharField(max_length=60)
    alicuota_iibb = models.DecimalField(
        max_digits=6, decimal_places=4, verbose_name='Alícuota IIBB',
        help_text='Ej: 0.0300 = 3%',
    )
    activa = models.BooleanField(
        default=False, verbose_name='Activa',
        help_text='Marcar solo las jurisdicciones donde operamos',
    )
    nro_inscripcion = models.CharField(
        max_length=30, blank=True, verbose_name='Nro inscripción IIBB',
    )
    fecha_inicio_actividad = models.DateField(
        null=True, blank=True, verbose_name='Inicio de actividad en la jurisdicción',
    )

    class Meta:
        verbose_name = 'Jurisdicción'
        verbose_name_plural = 'Jurisdicciones'
        ordering = ['codigo']

    def __str__(self):
        return f'{self.codigo} – {self.nombre}'


# ═══════════════════════════════════════════════════════════════
# Comprobantes de Venta (Facturas emitidas)
# ═══════════════════════════════════════════════════════════════

class ComprobanteVenta(models.Model):
    """
    Factura electrónica emitida y autorizada por ARCA.

    IMPORTANTE: la relación con Pedido es OPCIONAL.
    No toda venta se factura; el usuario decide manualmente.
    Un Pedido puede tener 0 o 1 comprobante.
    """

    class TipoComprobante(models.IntegerChoices):
        FACTURA_A = 1, 'Factura A'
        NOTA_DEBITO_A = 2, 'Nota de Débito A'
        NOTA_CREDITO_A = 3, 'Nota de Crédito A'
        FACTURA_B = 6, 'Factura B'
        NOTA_DEBITO_B = 7, 'Nota de Débito B'
        NOTA_CREDITO_B = 8, 'Nota de Crédito B'
        FACTURA_C = 11, 'Factura C'
        NOTA_DEBITO_C = 12, 'Nota de Débito C'
        NOTA_CREDITO_C = 13, 'Nota de Crédito C'

    class CondicionIVAReceptor(models.TextChoices):
        RI = 'RI', 'Responsable Inscripto'
        MONOTRIBUTO = 'MONO', 'Monotributo'
        EXENTO = 'EXENTO', 'IVA Exento'
        CONSUMIDOR_FINAL = 'CF', 'Consumidor Final'
        NO_RESPONSABLE = 'NR', 'No Responsable'

    class TipoDocReceptor(models.IntegerChoices):
        CUIT = 80, 'CUIT'
        CUIL = 86, 'CUIL'
        CDI = 87, 'CDI'
        DNI = 96, 'DNI'
        CONSUMIDOR_FINAL = 99, 'Consumidor Final (sin identificar)'

    class Resultado(models.TextChoices):
        APROBADO = 'A', 'Aprobado'
        RECHAZADO = 'R', 'Rechazado'
        PENDIENTE = 'P', 'Pendiente (sin enviar)'

    # ── Relación OPCIONAL con Pedido ──
    pedido = models.OneToOneField(
        'ventas.Pedido',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='comprobante_fiscal',
        verbose_name='Pedido asociado',
        help_text='Opcional. No todos los pedidos se facturan.',
    )

    # ── Datos del comprobante ──
    tipo = models.IntegerField(
        choices=TipoComprobante.choices, verbose_name='Tipo comprobante',
    )
    punto_venta = models.PositiveIntegerField(verbose_name='Punto de venta')
    numero = models.PositiveBigIntegerField(
        verbose_name='Número', help_text='Nro secuencial asignado por ARCA',
    )
    fecha_emision = models.DateField(verbose_name='Fecha de emisión')
    fecha_vto_pago = models.DateField(
        null=True, blank=True, verbose_name='Fecha vto. pago',
    )

    # ── Receptor ──
    tipo_doc_receptor = models.IntegerField(
        choices=TipoDocReceptor.choices, default=99,
        verbose_name='Tipo doc. receptor',
    )
    nro_doc_receptor = models.CharField(
        max_length=11, blank=True, default='0',
        verbose_name='Nro documento receptor',
    )
    razon_social_receptor = models.CharField(
        max_length=200, verbose_name='Razón social / Nombre receptor',
    )
    condicion_iva_receptor = models.CharField(
        max_length=10, choices=CondicionIVAReceptor.choices,
        default='CF', verbose_name='Condición IVA receptor',
    )

    # ── Importes desglosados ──
    neto_gravado = models.DecimalField(
        max_digits=12, decimal_places=2, default=0,
        verbose_name='Neto gravado',
    )
    neto_no_gravado = models.DecimalField(
        max_digits=12, decimal_places=2, default=0,
        verbose_name='Neto no gravado',
    )
    exento = models.DecimalField(
        max_digits=12, decimal_places=2, default=0,
        verbose_name='Exento',
    )
    iva_27 = models.DecimalField(
        max_digits=12, decimal_places=2, default=0, verbose_name='IVA 27%',
    )
    iva_21 = models.DecimalField(
        max_digits=12, decimal_places=2, default=0, verbose_name='IVA 21%',
    )
    iva_105 = models.DecimalField(
        max_digits=12, decimal_places=2, default=0, verbose_name='IVA 10.5%',
    )
    iva_5 = models.DecimalField(
        max_digits=12, decimal_places=2, default=0, verbose_name='IVA 5%',
    )
    iva_25 = models.DecimalField(
        max_digits=12, decimal_places=2, default=0, verbose_name='IVA 2.5%',
    )
    percepciones_iva = models.DecimalField(
        max_digits=12, decimal_places=2, default=0,
        verbose_name='Percepciones IVA',
    )
    percepciones_iibb = models.DecimalField(
        max_digits=12, decimal_places=2, default=0,
        verbose_name='Percepciones IIBB',
    )
    percepciones_municipales = models.DecimalField(
        max_digits=12, decimal_places=2, default=0,
        verbose_name='Percepciones municipales',
    )
    imp_internos = models.DecimalField(
        max_digits=12, decimal_places=2, default=0,
        verbose_name='Impuestos internos',
    )
    total = models.DecimalField(
        max_digits=12, decimal_places=2, verbose_name='Total',
    )

    # ── Respuesta ARCA ──
    cae = models.CharField(
        max_length=14, blank=True, default='',
        verbose_name='CAE',
    )
    cae_vto = models.DateField(
        null=True, blank=True, verbose_name='Vto. CAE',
    )
    resultado = models.CharField(
        max_length=1, choices=Resultado.choices,
        default='P', verbose_name='Resultado ARCA',
    )
    obs_arca = models.TextField(
        blank=True, default='', verbose_name='Observaciones ARCA',
    )
    response_raw = models.JSONField(
        null=True, blank=True,
        verbose_name='Respuesta cruda ARCA',
        help_text='JSON completo de la respuesta del WS para auditoría',
    )

    # ── Jurisdicción para IIBB / SIFERE ──
    jurisdiccion = models.ForeignKey(
        Jurisdiccion, on_delete=models.PROTECT,
        null=True, blank=True, verbose_name='Jurisdicción IIBB',
        help_text='Jurisdicción a la que se atribuye este ingreso (CM)',
    )

    # ── Control ──
    anulado = models.BooleanField(default=False, verbose_name='Anulado')
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='+',
    )

    history = HistoricalRecords()

    class Meta:
        verbose_name = 'Comprobante de Venta'
        verbose_name_plural = 'Comprobantes de Venta'
        ordering = ['-fecha_emision', '-numero']
        constraints = [
            models.UniqueConstraint(
                fields=['tipo', 'punto_venta', 'numero'],
                name='unique_comprobante_venta',
            ),
        ]
        indexes = [
            models.Index(fields=['fecha_emision']),
            models.Index(fields=['cae']),
            models.Index(fields=['nro_doc_receptor']),
            models.Index(fields=['resultado']),
        ]

    def __str__(self):
        tipo_str = self.get_tipo_display() if self.tipo else '?'
        return f'{tipo_str} {self.punto_venta:05d}-{self.numero:08d}'

    @property
    def total_iva(self):
        return self.iva_27 + self.iva_21 + self.iva_105 + self.iva_5 + self.iva_25

    @property
    def esta_aprobado(self):
        return self.resultado == 'A' and self.cae != ''

    def calcular_desde_neto(self, neto, alicuota_pct=Decimal('21.00')):
        """
        Helper para calcular IVA y total a partir de neto gravado.
        Para Factura B el IVA va incluido pero igualmente se informa.
        """
        self.neto_gravado = neto
        iva = (neto * alicuota_pct / Decimal('100')).quantize(Decimal('0.01'))
        if alicuota_pct == Decimal('21.00'):
            self.iva_21 = iva
        elif alicuota_pct == Decimal('10.50'):
            self.iva_105 = iva
        elif alicuota_pct == Decimal('27.00'):
            self.iva_27 = iva
        elif alicuota_pct == Decimal('5.00'):
            self.iva_5 = iva
        elif alicuota_pct == Decimal('2.50'):
            self.iva_25 = iva
        self.total = neto + iva + self.neto_no_gravado + self.exento
        return self


# ═══════════════════════════════════════════════════════════════
# Comprobantes de Compra (Facturas recibidas de proveedores)
# ═══════════════════════════════════════════════════════════════

class ComprobanteCompra(models.Model):
    """Factura recibida de un proveedor. Genera crédito fiscal."""

    tipo = models.IntegerField(
        verbose_name='Tipo comprobante',
        help_text='Mismos códigos que comprobante de venta',
    )
    punto_venta = models.PositiveIntegerField(verbose_name='Punto de venta')
    numero = models.PositiveBigIntegerField(verbose_name='Número')
    fecha_emision = models.DateField(verbose_name='Fecha de emisión')
    fecha_contable = models.DateField(
        verbose_name='Fecha contable',
        help_text='Período en el que se computa el crédito fiscal',
    )

    # ── Emisor (proveedor) ──
    cuit_emisor = models.CharField(max_length=11, verbose_name='CUIT emisor')
    razon_social_emisor = models.CharField(
        max_length=200, verbose_name='Razón social emisor',
    )

    CONDICION_IVA_EMISOR_CHOICES = [
        ('RI', 'Responsable Inscripto'),
        ('MONO', 'Monotributo'),
        ('EXENTO', 'Exento'),
    ]
    condicion_iva_emisor = models.CharField(
        max_length=10, choices=CONDICION_IVA_EMISOR_CHOICES,
        default='RI', verbose_name='Condición IVA emisor',
    )

    # ── Importes ──
    neto_gravado = models.DecimalField(
        max_digits=12, decimal_places=2, default=0, verbose_name='Neto gravado',
    )
    neto_no_gravado = models.DecimalField(
        max_digits=12, decimal_places=2, default=0, verbose_name='Neto no gravado',
    )
    exento = models.DecimalField(
        max_digits=12, decimal_places=2, default=0, verbose_name='Exento',
    )
    iva_27 = models.DecimalField(
        max_digits=12, decimal_places=2, default=0, verbose_name='IVA 27%',
    )
    iva_21 = models.DecimalField(
        max_digits=12, decimal_places=2, default=0, verbose_name='IVA 21%',
    )
    iva_105 = models.DecimalField(
        max_digits=12, decimal_places=2, default=0, verbose_name='IVA 10.5%',
    )
    iva_5 = models.DecimalField(
        max_digits=12, decimal_places=2, default=0, verbose_name='IVA 5%',
    )
    iva_25 = models.DecimalField(
        max_digits=12, decimal_places=2, default=0, verbose_name='IVA 2.5%',
    )
    percepciones_iva = models.DecimalField(
        max_digits=12, decimal_places=2, default=0, verbose_name='Percepciones IVA',
    )
    percepciones_iibb = models.DecimalField(
        max_digits=12, decimal_places=2, default=0, verbose_name='Percepciones IIBB',
    )
    retenciones_iva = models.DecimalField(
        max_digits=12, decimal_places=2, default=0, verbose_name='Retenciones IVA',
    )
    retenciones_iibb = models.DecimalField(
        max_digits=12, decimal_places=2, default=0, verbose_name='Retenciones IIBB',
    )
    retenciones_ganancias = models.DecimalField(
        max_digits=12, decimal_places=2, default=0, verbose_name='Retenciones Ganancias',
    )
    total = models.DecimalField(
        max_digits=12, decimal_places=2, verbose_name='Total',
    )

    credito_fiscal_computable = models.BooleanField(
        default=True, verbose_name='Crédito fiscal computable',
        help_text='Desmarcar si el gasto no genera crédito fiscal (ej: compra a Monotributista)',
    )

    notas = models.TextField(blank=True, default='', verbose_name='Notas')
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='+',
    )

    history = HistoricalRecords()

    class Meta:
        verbose_name = 'Comprobante de Compra'
        verbose_name_plural = 'Comprobantes de Compra'
        ordering = ['-fecha_emision', '-numero']
        constraints = [
            models.UniqueConstraint(
                fields=['cuit_emisor', 'tipo', 'punto_venta', 'numero'],
                name='unique_comprobante_compra',
            ),
        ]
        indexes = [
            models.Index(fields=['fecha_emision']),
            models.Index(fields=['fecha_contable']),
            models.Index(fields=['cuit_emisor']),
        ]

    def __str__(self):
        return f'{self.razon_social_emisor} – {self.tipo:03d}-{self.punto_venta:05d}-{self.numero:08d}'

    @property
    def total_iva(self):
        return self.iva_27 + self.iva_21 + self.iva_105 + self.iva_5 + self.iva_25


# ═══════════════════════════════════════════════════════════════
# Retenciones y Percepciones sufridas
# ═══════════════════════════════════════════════════════════════

class RetencionSufrida(models.Model):
    """Retención o percepción sufrida como contribuyente."""

    class TipoImpuesto(models.TextChoices):
        IVA = 'IVA', 'IVA'
        GANANCIAS = 'GAN', 'Ganancias'
        IIBB = 'IIBB', 'Ingresos Brutos'
        SUSS = 'SUSS', 'SUSS'

    class TipoOperacion(models.TextChoices):
        RETENCION = 'RET', 'Retención'
        PERCEPCION = 'PER', 'Percepción'

    class Origen(models.TextChoices):
        MANUAL = 'MANUAL', 'Carga manual'
        SIRCREB = 'SIRCREB', 'Importado SIRCREB'
        MIS_RETENCIONES = 'MIS_RET', 'Importado Mis Retenciones'

    fecha = models.DateField(verbose_name='Fecha')
    tipo_impuesto = models.CharField(
        max_length=10, choices=TipoImpuesto.choices, verbose_name='Impuesto',
    )
    tipo_operacion = models.CharField(
        max_length=3, choices=TipoOperacion.choices,
        default='RET', verbose_name='Tipo operación',
    )
    regimen = models.CharField(
        max_length=10, blank=True, default='',
        verbose_name='Régimen',
        help_text='Código de régimen ARCA (ej: 767, 217)',
    )
    jurisdiccion = models.ForeignKey(
        Jurisdiccion, on_delete=models.SET_NULL,
        null=True, blank=True, verbose_name='Jurisdicción',
        help_text='Solo para IIBB',
    )

    # ── Agente de retención/percepción ──
    cuit_agente = models.CharField(max_length=11, verbose_name='CUIT agente')
    razon_social_agente = models.CharField(
        max_length=200, blank=True, default='', verbose_name='Razón social agente',
    )

    # ── Comprobante origen ──
    comprobante_tipo = models.IntegerField(
        null=True, blank=True, verbose_name='Tipo cbte. origen',
    )
    comprobante_nro = models.CharField(
        max_length=30, blank=True, default='', verbose_name='Nro cbte. origen',
    )

    monto = models.DecimalField(
        max_digits=12, decimal_places=2, verbose_name='Monto retenido/percibido',
    )
    origen = models.CharField(
        max_length=10, choices=Origen.choices,
        default='MANUAL', verbose_name='Origen del dato',
    )

    # ── Conciliación / Aplicación ──
    comprobante_compra = models.ForeignKey(
        ComprobanteCompra, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='retenciones',
        verbose_name='Comprobante de compra asociado',
    )
    aplicada_ddjj = models.BooleanField(
        default=False, verbose_name='Aplicada en DDJJ',
    )
    periodo_aplicacion = models.CharField(
        max_length=7, blank=True, default='',
        verbose_name='Período de aplicación',
        help_text='YYYY-MM (ej: 2026-03)',
    )

    created_at = models.DateTimeField(auto_now_add=True)

    history = HistoricalRecords()

    class Meta:
        verbose_name = 'Retención Sufrida'
        verbose_name_plural = 'Retenciones Sufridas'
        ordering = ['-fecha']
        indexes = [
            models.Index(fields=['fecha']),
            models.Index(fields=['tipo_impuesto']),
            models.Index(fields=['cuit_agente']),
            models.Index(fields=['origen']),
        ]

    def __str__(self):
        return (
            f'{self.get_tipo_operacion_display()} '
            f'{self.get_tipo_impuesto_display()} '
            f'${self.monto} – {self.cuit_agente}'
        )


# ═══════════════════════════════════════════════════════════════
# Topes de Monotributo (para alertas)
# ═══════════════════════════════════════════════════════════════

class TopeMonotributo(models.Model):
    """Topes de facturación por categoría de Monotributo."""
    categoria = models.CharField(
        max_length=5, verbose_name='Categoría',
        help_text='A, B, C, ..., K',
    )
    tope_anual_bienes = models.DecimalField(
        max_digits=14, decimal_places=2,
        verbose_name='Tope anual (venta de cosas muebles)',
    )
    tope_anual_servicios = models.DecimalField(
        max_digits=14, decimal_places=2,
        verbose_name='Tope anual (servicios)',
    )
    vigente_desde = models.DateField(verbose_name='Vigente desde')
    vigente_hasta = models.DateField(
        null=True, blank=True, verbose_name='Vigente hasta',
    )
    impuesto_integrado = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal('0.00'),
        verbose_name='Impuesto integrado',
    )
    aportes_sipa = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal('0.00'),
        verbose_name='Aportes SIPA',
    )
    aportes_obra_social = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal('0.00'),
        verbose_name='Aportes Obra Social',
    )
    total_cuota_bienes = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal('0.00'),
        verbose_name='Total cuota mensual (bienes)',
    )
    total_cuota_servicios = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal('0.00'),
        verbose_name='Total cuota mensual (servicios)',
    )

    class Meta:
        verbose_name = 'Tope Monotributo'
        verbose_name_plural = 'Topes Monotributo'
        ordering = ['categoria', '-vigente_desde']

    def __str__(self):
        return f'Cat. {self.categoria} – desde {self.vigente_desde}'
