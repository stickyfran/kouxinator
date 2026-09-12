import logging
from decimal import Decimal
from PIL import Image as PILImage

from django.db import models
from django.db.models import Sum, Q, F
from django.db.models.signals import pre_delete
from django.dispatch import receiver
from django.conf import settings
from django.utils import timezone
from simple_history.models import HistoricalRecords

logger = logging.getLogger(__name__)

def q_stock_disponible_local(prefix: str = '') -> Q:
    """
    Stock disponible (local) = vendible desde el local:
    - estado STOCK
    - unidad activa (no soft-deleted)
    - NO en depósito
    - NO asociada a pedido
    - NO con DetallePedido activo (si el detalle está soft-deleted, vuelve a estar disponible)

    `prefix` permite reutilizarlo en annotate() sobre relaciones (ej. 'unidades__').
    """
    p = prefix
    base = Q(**{
        f'{p}estado_produccion': 'STOCK',
        f'{p}is_deleted': False,
        f'{p}deposito__isnull': True,
        f'{p}pedido__isnull': True,
        f'{p}es_arreglo': False,
    })
    libre = Q(**{f'{p}detallepedido__isnull': True}) | Q(**{f'{p}detallepedido__is_deleted': True})
    return base & libre


# ─── Manager que filtra soft-deleted ─────────────────────────
class ActiveManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(is_deleted=False)


class SoftDeleteMixin(models.Model):
    """Mixin para borrado lógico."""
    is_deleted = models.BooleanField(default=False, db_index=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    deleted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='+',
    )

    objects = ActiveManager()
    all_objects = models.Manager()  # incluye eliminados

    class Meta:
        abstract = True

    def soft_delete(self, user=None):
        self.is_deleted = True
        self.deleted_at = timezone.now()
        self.deleted_by = user
        self.save(update_fields=['is_deleted', 'deleted_at', 'deleted_by'])

    def delete(self, *args, **kwargs):
        """Override delete() to use soft_delete by default.
        Pass hard_delete=True if you need physical deletion."""
        if kwargs.pop('hard_delete', False):
            return super().delete(*args, **kwargs)
        self.soft_delete(user=kwargs.pop('user', None))

    def restore(self, user=None):
        self.is_deleted = False
        self.deleted_at = None
        self.deleted_by = None
        self.save(update_fields=['is_deleted', 'deleted_at', 'deleted_by'])


class Taller(SoftDeleteMixin):
    TIPO_TALLER = [
        ('CORTE', 'Corte'),
        ('CONFECCION', 'Confección'),
        ('AMBOS', 'Ambos'),
    ]
    nombre = models.CharField(max_length=100)
    tipo = models.CharField(max_length=20, choices=TIPO_TALLER)
    contacto = models.CharField(max_length=200, blank=True)
    direccion = models.CharField(max_length=200, blank=True)
    
    # Precios estándar
    precio_estandar_corte = models.DecimalField(
        max_digits=12, decimal_places=2, default=0, blank=True,
        verbose_name="Precio estándar de corte",
        help_text="Precio que se asignará automáticamente al enviar a este taller"
    )
    precio_estandar_confeccion = models.DecimalField(
        max_digits=12, decimal_places=2, default=0, blank=True,
        verbose_name="Precio estándar de confección",
        help_text="Precio que se asignará automáticamente al enviar a este taller"
    )

    history = HistoricalRecords()

    class Meta:
        verbose_name = 'Taller'
        verbose_name_plural = 'Talleres'
        ordering = ['nombre']

    def __str__(self):
        return f"{self.nombre} ({self.get_tipo_display()})"


# ─── Tipo de Cambio e Indicadores Económicos ─────────────────
class TipoCambio(models.Model):
    """Registro histórico de tipo de cambio y datos económicos.
    Diseñado para soportar ajustes por dólar e IPC a futuro."""
    fecha = models.DateField(unique=True, verbose_name="Fecha")
    dolar_oficial = models.DecimalField(
        max_digits=10, decimal_places=2,
        verbose_name="Dólar Oficial",
        help_text="Tipo de cambio ARS/USD oficial"
    )
    dolar_blue = models.DecimalField(
        max_digits=10, decimal_places=2, blank=True, null=True,
        verbose_name="Dólar Blue"
    )
    ipc_mensual = models.DecimalField(
        max_digits=6, decimal_places=2, blank=True, null=True,
        verbose_name="IPC Mensual (%)",
        help_text="Variación porcentual mensual del IPC"
    )
    ipc_acumulado = models.DecimalField(
        max_digits=12, decimal_places=4, blank=True, null=True,
        verbose_name="IPC Acumulado (índice)",
        help_text="Índice acumulado, base 100"
    )
    notas = models.TextField(blank=True, default='', verbose_name="Notas")
    created_at = models.DateTimeField(auto_now_add=True)
    history = HistoricalRecords()

    class Meta:
        ordering = ['-fecha']
        verbose_name = 'Tipo de Cambio'
        verbose_name_plural = 'Tipos de Cambio'

    def __str__(self):
        return f"{self.fecha:%d/%m/%Y} — USD {self.dolar_oficial}"

    @classmethod
    def ultimo(cls):
        """Obtiene el tipo de cambio más reciente."""
        return cls.objects.first()  # ordering is -fecha

    @classmethod
    def dolar_actual(cls):
        """Retorna el valor del dólar oficial más reciente (cached 1h)."""
        from django.core.cache import cache
        cached = cache.get('tc_dolar_actual')
        if cached is not None:
            return cached
        tc = cls.ultimo()
        valor = tc.dolar_oficial if tc else Decimal('1')
        cache.set('tc_dolar_actual', valor, 3600)
        return valor

    @classmethod
    def invalidar_cache(cls):
        """Invalida caches de TC al guardar un nuevo registro."""
        from django.core.cache import cache
        cache.delete('tc_dolar_actual')
        cache.delete('tc_ipc_actual')

    @classmethod
    def ipc_actual(cls):
        """Retorna el IPC acumulado más reciente (cached 1h)."""
        from django.core.cache import cache
        cached = cache.get('tc_ipc_actual')
        if cached is not None:
            return cached
        tc = cls.objects.filter(ipc_acumulado__isnull=False).first()
        valor = tc.ipc_acumulado if tc else None
        cache.set('tc_ipc_actual', valor, 3600)
        return valor

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        TipoCambio.invalidar_cache()


class HistorialPrecioInsumo(models.Model):
    """Registro automático de cambios de precio de un insumo."""
    MONEDA_CHOICES = [
        ('ARS', 'Pesos (ARS)'),
        ('USD', 'Dólares (USD)'),
    ]
    insumo = models.ForeignKey(
        'Insumo', on_delete=models.CASCADE, related_name='historial_precios'
    )
    fecha = models.DateTimeField(auto_now_add=True)
    costo_unitario = models.DecimalField(max_digits=12, decimal_places=2)
    moneda = models.CharField(max_length=3, choices=MONEDA_CHOICES, default='ARS')
    tipo_cambio_usado = models.DecimalField(
        max_digits=10, decimal_places=2, blank=True, null=True,
        verbose_name="Tipo de cambio al momento"
    )
    costo_ars = models.DecimalField(
        max_digits=12, decimal_places=2,
        verbose_name="Costo en ARS al momento"
    )
    ipc_al_momento = models.DecimalField(
        max_digits=12, decimal_places=4, blank=True, null=True,
        verbose_name="IPC acumulado al momento"
    )
    notas = models.TextField(blank=True, default='')

    class Meta:
        ordering = ['-fecha']
        verbose_name = 'Historial de Precio'
        verbose_name_plural = 'Historial de Precios'

    def __str__(self):
        simbolo = 'US$' if self.moneda == 'USD' else '$'
        return f"{self.insumo.nombre} — {simbolo}{self.costo_unitario} ({self.fecha:%d/%m/%Y})"


# ─── Proveedor ───────────────────────────────────────────────
class Proveedor(SoftDeleteMixin):
    """Proveedor de insumos."""
    MONEDA_CHOICES = [
        ('ARS', 'Pesos (ARS)'),
        ('USD', 'Dólares (USD)'),
    ]
    nombre = models.CharField(max_length=150, verbose_name="Nombre / Razón social")
    telefono = models.CharField(max_length=50, blank=True, verbose_name="Teléfono")
    email = models.EmailField(blank=True, verbose_name="Email")
    direccion = models.CharField(max_length=200, blank=True, verbose_name="Dirección")
    moneda_cuenta = models.CharField(
        max_length=3, choices=MONEDA_CHOICES, default='ARS',
        verbose_name="Moneda de cuenta",
        help_text="Moneda en la que se lleva el saldo de este proveedor"
    )
    notas = models.TextField(blank=True, verbose_name="Notas")

    history = HistoricalRecords()

    class Meta:
        verbose_name = 'Proveedor'
        verbose_name_plural = 'Proveedores'
        ordering = ['nombre']

    def __str__(self):
        return self.nombre

    @property
    def moneda_simbolo(self):
        return 'US$' if self.moneda_cuenta == 'USD' else '$'


class Insumo(SoftDeleteMixin):
    """Item de inventario / materia prima para calcular costos."""
    UNIDAD_CHOICES = [
        ('UNIDAD', 'Unidad'),
        ('METRO', 'Metro'),
        ('KG', 'Kilogramo'),
        ('LITRO', 'Litro'),
        ('ROLLO', 'Rollo'),
    ]
    MONEDA_CHOICES = [
        ('ARS', 'Pesos (ARS)'),
        ('USD', 'Dólares (USD)'),
    ]
    nombre = models.CharField(max_length=150, unique=True, help_text="Ej: Cierre YKK 50cm")
    descripcion = models.TextField(blank=True, verbose_name="Descripción")
    unidad_medida = models.CharField(
        max_length=10, choices=UNIDAD_CHOICES, default='UNIDAD',
        verbose_name="Unidad de medida"
    )
    moneda = models.CharField(
        max_length=3, choices=MONEDA_CHOICES, default='ARS',
        verbose_name="Moneda"
    )
    costo_unitario = models.DecimalField(
        max_digits=12, decimal_places=2, default=0,
        verbose_name="Costo unitario",
        help_text="Precio de compra por unidad de medida"
    )
    proveedor = models.ForeignKey(
        'Proveedor', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='insumos',
        verbose_name="Proveedor",
    )
    stock_minimo = models.DecimalField(
        max_digits=10, decimal_places=2, default=0,
        verbose_name="Stock mínimo",
        help_text="Cantidad mínima antes de generar alerta"
    )
    imagen = models.ImageField(
        upload_to='insumos/', blank=True, null=True,
        verbose_name="Imagen del insumo",
        help_text="Foto de vista previa del insumo o materia prima"
    )

    history = HistoricalRecords()

    class Meta:
        verbose_name = 'Insumo'
        verbose_name_plural = 'Insumos'
        ordering = ['nombre']

    def save(self, *args, **kwargs):
        if self.imagen:
            from koux_flexible.utils import process_and_convert_image
            process_and_convert_image(self.imagen)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.nombre} ({self.moneda_simbolo}{self.costo_unitario}/{self.get_unidad_medida_display()})"

    @property
    def moneda_simbolo(self):
        return 'US$' if self.moneda == 'USD' else '$'

    @property
    def costo_ars(self):
        """Costo en ARS. Si es USD, convierte con el último tipo de cambio."""
        if self.moneda == 'USD':
            return self.costo_unitario * TipoCambio.dolar_actual()
        return self.costo_unitario

    def registrar_precio(self, notas=''):
        """Crea un registro en el historial de precios."""
        tc = TipoCambio.dolar_actual()
        ipc = TipoCambio.ipc_actual()
        costo_ars = self.costo_unitario * tc if self.moneda == 'USD' else self.costo_unitario
        return HistorialPrecioInsumo.objects.create(
            insumo=self,
            costo_unitario=self.costo_unitario,
            moneda=self.moneda,
            tipo_cambio_usado=tc if self.moneda == 'USD' else None,
            costo_ars=costo_ars,
            ipc_al_momento=ipc,
            notas=notas,
        )

    @property
    def stock_actual(self):
        """Stock calculado a partir de movimientos (entradas - salidas)."""
        agg = self.movimientos.aggregate(
            entradas=Sum('cantidad', filter=Q(tipo='ENTRADA')),
            salidas=Sum('cantidad', filter=Q(tipo='SALIDA')),
        )
        return (agg['entradas'] or Decimal('0')) - (agg['salidas'] or Decimal('0'))

    @property
    def stock_bajo(self):
        """True si el stock está por debajo del mínimo configurado."""
        return self.stock_actual < self.stock_minimo


class MovimientoInsumo(models.Model):
    """Registro de entrada/salida de stock de un insumo."""
    TIPO_CHOICES = [
        ('ENTRADA', 'Entrada'),
        ('SALIDA', 'Salida'),
    ]
    insumo = models.ForeignKey(
        Insumo, on_delete=models.CASCADE, related_name='movimientos'
    )
    tipo = models.CharField(max_length=10, choices=TIPO_CHOICES)
    cantidad = models.DecimalField(max_digits=10, decimal_places=2)
    notas = models.TextField(blank=True, default='')
    fecha = models.DateTimeField(auto_now_add=True)
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True
    )

    class Meta:
        verbose_name = 'Movimiento de Insumo'
        verbose_name_plural = 'Movimientos de Insumos'
        ordering = ['-fecha']

    def __str__(self):
        signo = '+' if self.tipo == 'ENTRADA' else '-'
        return f"{signo}{self.cantidad} {self.insumo.nombre} ({self.fecha:%d/%m/%Y})"


# ─── Compras y Pagos a Proveedores ──────────────────────────
class CompraProveedor(models.Model):
    """Remito de compra de insumos a un proveedor."""
    proveedor = models.ForeignKey(
        Proveedor, on_delete=models.CASCADE, related_name='compras',
        verbose_name="Proveedor"
    )
    fecha = models.DateTimeField(auto_now_add=True, verbose_name="Fecha")
    notas = models.TextField(blank=True, verbose_name="Notas")
    tipo_cambio = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True,
        verbose_name="Tipo de cambio (ARS/USD)",
        help_text="Cotización del dólar al momento del remito"
    )
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True
    )

    class Meta:
        verbose_name = 'Compra a Proveedor'
        verbose_name_plural = 'Compras a Proveedores'
        ordering = ['-fecha']

    def __str__(self):
        return f"Compra #{self.pk} — {self.proveedor.nombre} ({self.fecha:%d/%m/%Y})"

    @property
    def total(self):
        """Total del remito en la moneda de cuenta del proveedor."""
        moneda_cuenta = self.proveedor.moneda_cuenta
        tc = self.tipo_cambio or Decimal('1')
        total = Decimal('0')
        for item in self.items.all():
            sub = item.cantidad * item.precio_unitario
            if item.moneda == moneda_cuenta:
                total += sub
            elif item.moneda == 'USD' and moneda_cuenta == 'ARS':
                total += sub * tc
            elif item.moneda == 'ARS' and moneda_cuenta == 'USD':
                total += (sub / tc) if tc > 0 else sub
        return total.quantize(Decimal('0.01'))


class ImagenComprobanteCompra(models.Model):
    """Foto u escaneo del comprobante o remito físico adjunto a una compra."""
    compra = models.ForeignKey(
        CompraProveedor, on_delete=models.CASCADE, related_name='imagenes_comprobante',
        verbose_name='Compra',
    )
    imagen = models.ImageField(
        upload_to='compras/comprobantes/%Y/%m/',
        verbose_name='Imagen del comprobante',
    )
    creado_en = models.DateTimeField(auto_now_add=True, verbose_name='Subida el')

    def save(self, *args, **kwargs):
        if self.imagen:
            from koux_flexible.utils import process_and_convert_image
            process_and_convert_image(self.imagen)
        super().save(*args, **kwargs)

    class Meta:
        verbose_name = 'Imagen de comprobante'
        verbose_name_plural = 'Imágenes de comprobantes'
        ordering = ['creado_en', 'pk']

    def __str__(self):
        return f'Comprobante compra #{self.compra_id}'


class DetalleCompra(models.Model):
    """Línea de compra: insumo + cantidad + precio unitario."""
    MONEDA_CHOICES = [
        ('ARS', 'Pesos (ARS)'),
        ('USD', 'Dólares (USD)'),
    ]
    compra = models.ForeignKey(
        CompraProveedor, on_delete=models.CASCADE, related_name='items'
    )
    insumo = models.ForeignKey(
        Insumo, on_delete=models.CASCADE, related_name='detalle_compras',
        verbose_name="Insumo"
    )
    cantidad = models.DecimalField(max_digits=10, decimal_places=2, verbose_name="Cantidad")
    precio_unitario = models.DecimalField(
        max_digits=12, decimal_places=2, verbose_name="Precio unitario"
    )
    moneda = models.CharField(
        max_length=3, choices=MONEDA_CHOICES, default='ARS',
        verbose_name="Moneda"
    )

    class Meta:
        verbose_name = 'Detalle de Compra'
        verbose_name_plural = 'Detalles de Compra'

    def __str__(self):
        simbolo = 'US$' if self.moneda == 'USD' else '$'
        return f"{self.cantidad} x {self.insumo.nombre} @ {simbolo}{self.precio_unitario}"

    @property
    def subtotal(self):
        return self.cantidad * self.precio_unitario

    @property
    def moneda_simbolo(self):
        return 'US$' if self.moneda == 'USD' else '$'


class PagoProveedor(models.Model):
    """Pago realizado a un proveedor."""
    MONEDA_CHOICES = [
        ('ARS', 'Pesos (ARS)'),
        ('USD', 'Dólares (USD)'),
    ]
    proveedor = models.ForeignKey(
        Proveedor, on_delete=models.CASCADE, related_name='pagos',
        verbose_name="Proveedor"
    )
    compra = models.ForeignKey(
        'CompraProveedor', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='pagos_asociados',
        verbose_name="Remito asociado"
    )
    monto = models.DecimalField(max_digits=15, decimal_places=2, verbose_name="Monto")
    moneda = models.CharField(
        max_length=3, choices=MONEDA_CHOICES, default='ARS',
        verbose_name="Moneda del pago"
    )
    tipo_cambio = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True,
        verbose_name="Tipo de cambio (ARS/USD)",
        help_text="Cotización del dólar al momento del pago"
    )
    metodo_pago = models.ForeignKey(
        'ventas.MetodoPago', on_delete=models.SET_NULL,
        null=True, blank=True, verbose_name="Método de pago"
    )
    fecha = models.DateTimeField(auto_now_add=True, verbose_name="Fecha")
    notas = models.CharField(max_length=255, blank=True, default='', verbose_name="Notas")
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True
    )

    class Meta:
        verbose_name = 'Pago a Proveedor'
        verbose_name_plural = 'Pagos a Proveedores'
        ordering = ['-fecha']

    def __str__(self):
        simbolo = 'US$' if self.moneda == 'USD' else '$'
        return f"Pago {simbolo}{self.monto} — {self.proveedor.nombre} ({self.fecha:%d/%m/%Y})"

    @property
    def monto_cuenta(self):
        """Monto convertido a la moneda de cuenta del proveedor."""
        moneda_cuenta = self.proveedor.moneda_cuenta
        tc = self.tipo_cambio or Decimal('1')
        if self.moneda == moneda_cuenta:
            return self.monto
        elif self.moneda == 'USD' and moneda_cuenta == 'ARS':
            return (self.monto * tc).quantize(Decimal('0.01'))
        elif self.moneda == 'ARS' and moneda_cuenta == 'USD':
            return (self.monto / tc).quantize(Decimal('0.01')) if tc > 0 else self.monto
        return self.monto

    @property
    def moneda_simbolo(self):
        return 'US$' if self.moneda == 'USD' else '$'


class Modelo(SoftDeleteMixin):
    TALLES_STANDARD = [
        'XXS', 'XS', 'S', 'M', 'L', 'XL', 'XXL', 'XXXL',
    ]

    GENERO_CHOICES = [
        ('M', 'Masculino'),
        ('F', 'Femenino'),
        ('U', 'SinGenero'),
        ('A', 'Accesorios'),
    ]

    # Un solo registro por nombre+color (bolsos, carteras, etc.); no curva de talles.
    TALLE_ACCESORIOS = 'UNI'

    nombre = models.CharField(max_length=100, help_text="Ej: Biker Pro")
    talle = models.CharField(max_length=10)
    color = models.CharField(max_length=50)
    genero = models.CharField(
        max_length=1, choices=GENERO_CHOICES, default='U',
        verbose_name="Género"
    )
    categoria_precio = models.CharField(
        max_length=10,
        null=True,
        blank=True,
        verbose_name="Categoría de precio",
        help_text="Código de categoría (A, B, CP, etc.). Se sincroniza automáticamente desde Precios por Categoría.",
    )
    precio_lista = models.DecimalField(
        max_digits=14, decimal_places=2, verbose_name="Precio de lista"
    )
    costo_al_ajustar = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True,
        verbose_name="Costo total al último ajuste de precio",
        help_text="Snapshot de costo_total cuando se ajustó precio_lista por última vez"
    )
    ultimo_ajuste_precio_en = models.DateTimeField(
        null=True, blank=True,
        verbose_name="Último ajuste de precio",
        help_text="Cuándo se modificó precio_lista por última vez"
    )
    woocommerce_sku = models.CharField(
        max_length=64,
        blank=True,
        default='',
        db_index=True,
        verbose_name="WooCommerce SKU",
        help_text="SKU del producto/variación en WooCommerce para sincronizar precios",
    )
    woocommerce_product_id = models.PositiveIntegerField(
        null=True,
        blank=True,
        db_index=True,
        verbose_name="WooCommerce Product ID",
        help_text="ID del producto (padre) en WooCommerce donde vive la variación con este SKU.",
    )
    imagen = models.ImageField(
        upload_to='modelos/', blank=True, null=True,
        verbose_name="Imagen del modelo",
        help_text="Foto del producto para catálogo visual"
    )
    imagen_produccion = models.ImageField(
        upload_to='modelos/produccion/', blank=True, null=True,
        verbose_name="Imagen de producción",
        help_text="Foto con instrucciones/detalles para corte y confección"
    )

    # ─── Talleres de corte y confección ───────────────────────
    taller_corte = models.ForeignKey(
        'Taller', related_name='modelos_corte', on_delete=models.SET_NULL,
        null=True, blank=True, verbose_name="Taller de corte"
    )
    costo_corte = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True,
        verbose_name="Costo de corte por prenda",
        help_text="Dejar vacío para usar el precio estándar del taller"
    )
    taller_confeccion = models.ForeignKey(
        'Taller', related_name='modelos_confeccion', on_delete=models.SET_NULL,
        null=True, blank=True, verbose_name="Taller de confección"
    )
    costo_confeccion = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True,
        verbose_name="Costo de confección por prenda",
        help_text="Dejar vacío para usar el precio estándar del taller"
    )

    history = HistoricalRecords()

    class Meta:
        verbose_name = 'Modelo'
        verbose_name_plural = 'Modelos'
        ordering = ['nombre', 'talle', 'color']
        unique_together = [['nombre', 'talle', 'color']]

    def save(self, *args, **kwargs):
        if self.imagen:
            from koux_flexible.utils import process_and_convert_image
            process_and_convert_image(self.imagen)
        if self.imagen_produccion:
            from koux_flexible.utils import process_and_convert_image
            process_and_convert_image(self.imagen_produccion)
        super().save(*args, **kwargs)

    def __str__(self):
        t = 'Único' if self.talle == self.TALLE_ACCESORIOS else self.talle
        return f"{self.nombre} - {t} - {self.color}"

    @property
    def costo_insumos(self):
        """Costo total de insumos para este modelo (en ARS)."""
        total = Decimal('0')
        for mi in self.modelo_insumos.select_related('insumo'):
            total += mi.cantidad * mi.insumo.costo_ars
        return total

    @property
    def costo_talleres(self):
        """Costo de corte + confección estimado por prenda."""
        corte = Decimal('0')
        confeccion = Decimal('0')
        if self.taller_corte_id:
            if self.costo_corte is not None:
                corte = self.costo_corte
            else:
                corte = self.taller_corte.precio_estandar_corte or Decimal('0')
        if self.taller_confeccion_id:
            if self.costo_confeccion is not None:
                confeccion = self.costo_confeccion
            else:
                confeccion = self.taller_confeccion.precio_estandar_confeccion or Decimal('0')
        return corte + confeccion

    @property
    def costo_total(self):
        """Costo total del modelo: insumos + talleres."""
        return self.costo_insumos + self.costo_talleres

    @property
    def insumos(self):
        return self.modelo_insumos.select_related('insumo')

    @property
    def precio_desactualizado(self) -> bool:
        """
        True cuando el costo total ha subido >5% desde el último ajuste de precio.
        También True si nunca se ajustó precio (costo_al_ajustar is None) y hay costo >0.
        False si el costo total es 0 (sin insumos ni talleres configurados).
        """
        costo = self.costo_total
        if costo <= 0:
            return False
        if self.costo_al_ajustar is None:
            return True  # nunca se ajustó → se considera desactualizado
        return costo > self.costo_al_ajustar * Decimal('1.05')

    @property
    def aumento_costo_pct(self) -> float | None:
        """
        Porcentaje de aumento del costo desde el último ajuste.
        Returns None si no hay referencia (costo_al_ajustar es None o 0).
        """
        if self.costo_al_ajustar and self.costo_al_ajustar > 0:
            diff = self.costo_total - self.costo_al_ajustar
            return round(float(diff / self.costo_al_ajustar * 100), 1)
        return None

    @property
    def precio_sugerido(self) -> dict:
        """
        Precios sugeridos por EsquemaPrecioCanal.
        Retorna dict: { canal_nombre: { metodo_pago_nombre: precio } }
        Calculado como costo_total / (1 - margen/100)  (Gross Margin).
        """
        from ventas.models import EsquemaPrecioCanal
        costo = self.costo_total
        if costo <= 0:
            return {}
        esquemas = EsquemaPrecioCanal.objects.select_related('canal', 'metodo_pago').all()
        result = {}
        for esq in esquemas:
            pct = esq.porcentaje_efectivo if hasattr(esq, 'porcentaje_efectivo') else esq.porcentaje
            if pct >= Decimal('100'):
                continue  # evitar división por cero
            precio = (costo / (Decimal('1') - pct / Decimal('100'))).quantize(Decimal('0.01'))
            result.setdefault(esq.canal.nombre, []).append({
                'metodo': esq.metodo_pago.nombre,
                'porcentaje': esq.porcentaje,
                'precio': precio,
            })
        return result


class ModeloInsumo(models.Model):
    """Relación entre Modelo y sus insumos con cantidad requerida."""
    modelo = models.ForeignKey(
        Modelo, on_delete=models.CASCADE, related_name='modelo_insumos'
    )
    insumo = models.ForeignKey(
        Insumo, on_delete=models.CASCADE, related_name='modelo_insumos'
    )
    cantidad = models.DecimalField(
        max_digits=10, decimal_places=3, default=1,
        verbose_name="Cantidad",
        help_text="Unidades o metros necesarios por prenda"
    )

    class Meta:
        verbose_name = 'Insumo del Modelo'
        verbose_name_plural = 'Insumos del Modelo'
        unique_together = [['modelo', 'insumo']]
        ordering = ['insumo__nombre']

    def __str__(self):
        return f"{self.insumo.nombre} × {self.cantidad}"

    @property
    def subtotal(self):
        """Subtotal en ARS (convierte si el insumo está en USD)."""
        return self.cantidad * self.insumo.costo_ars

    @property
    def subtotal_original(self):
        """Subtotal en la moneda original del insumo."""
        return self.cantidad * self.insumo.costo_unitario


class PrecioCategoria(models.Model):
    """Tabla de precios por categoría. Cada categoría tiene un código corto (letra), nombre y precio."""

    letra = models.CharField(
        max_length=10, unique=True,
        verbose_name="Código",
        help_text="Código corto único (ej. A, B, CP, H). Se usa como identificador interno.",
    )
    nombre = models.CharField(
        max_length=100, blank=True, default='',
        verbose_name="Nombre",
        help_text="Nombre descriptivo para mostrar (ej. 'Camperas masculinas'). Opcional.",
    )
    precio = models.DecimalField(max_digits=10, decimal_places=2, default=0, verbose_name="Precio")
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Precio por Categoría'
        verbose_name_plural = 'Precios por Categoría'
        ordering = ['letra']

    def __str__(self):
        if self.nombre:
            return f'{self.letra}: {self.nombre} — ${self.precio}'
        return f'Categoría {self.letra} — ${self.precio}'

    def display_name(self):
        """Nombre para mostrar en listas: 'A: Camperas masculinas' o solo 'A' si no tiene nombre."""
        if self.nombre:
            return f'{self.letra}: {self.nombre}'
        return self.letra


class UnidadFisica(SoftDeleteMixin):
    ESTADOS = [
        ('PENDIENTE', 'Pendiente de Inicio'),
        ('CORTE', 'En Taller de Corte'),
        ('CORTE_LISTO', 'Corte Listo en Stock'),
        ('CONFECCION', 'En Confección'),
        ('STOCK', 'En Stock Local'),
        ('VENDIDO', 'Vendido'),
        ('PERSONALIZADA', 'Personalizada/Pendiente'),
    ]

    modelo = models.ForeignKey(
        Modelo, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='unidades'
    )
    pedido = models.ForeignKey(
        'ventas.Pedido', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='unidades_produccion', verbose_name="Pedido asociado",
        help_text="Pedido para el cual se produce esta unidad"
    )
    estado_produccion = models.CharField(
        max_length=20, choices=ESTADOS, default='PENDIENTE',
        db_index=True, verbose_name="Estado de producción"
    )

    # Corte
    taller_corte = models.ForeignKey(
        Taller, related_name='cortes', on_delete=models.SET_NULL,
        null=True, blank=True, verbose_name="Taller de corte"
    )
    costo_corte_real = models.DecimalField(
        max_digits=12, decimal_places=2, default=0,
        verbose_name="Costo real de corte"
    )

    # Confección
    taller_confeccion = models.ForeignKey(
        Taller, related_name='confecciones', on_delete=models.SET_NULL,
        null=True, blank=True, verbose_name="Taller de confección"
    )
    costo_confeccion_real = models.DecimalField(
        max_digits=12, decimal_places=2, default=0,
        verbose_name="Costo real de confección"
    )

    # Pagos
    pagado_corte = models.BooleanField(default=False, verbose_name="¿Pago de corte realizado?")
    fecha_pago_corte = models.DateTimeField(
        null=True, blank=True, verbose_name="Fecha de pago de corte"
    )
    pagado_confeccion = models.BooleanField(default=False, verbose_name="¿Pago de confección realizado?")
    fecha_pago_confeccion = models.DateTimeField(
        null=True, blank=True, verbose_name="Fecha de pago de confección"
    )

    # Personalización
    es_personalizada = models.BooleanField(default=False, verbose_name="¿Es personalizada?")
    notas_medidas = models.TextField(
        blank=True, null=True, verbose_name="Notas de personalización / medidas"
    )
    notas_produccion = models.TextField(
        blank=True,
        default='',
        verbose_name="Notas de producción",
        help_text="Observaciones del artículo para taller (venta rápida / a producir).",
    )
    es_arreglo = models.BooleanField(
        default=False,
        db_index=True,
        verbose_name="Es arreglo/reparación",
        help_text="Indica si la unidad fue enviada a arreglo desde un pedido ya entregado.",
    )

    # Fechas de cada etapa de producción
    fecha_corte = models.DateTimeField(
        null=True, blank=True, verbose_name="Fecha de ingreso a corte"
    )
    fecha_confeccion = models.DateTimeField(
        null=True, blank=True, verbose_name="Fecha de ingreso a confección"
    )
    fecha_stock = models.DateTimeField(
        null=True, blank=True, verbose_name="Fecha de ingreso a stock"
    )
    fecha_vendido = models.DateTimeField(
        null=True, blank=True, verbose_name="Fecha de venta"
    )

    # Depositos
    deposito = models.ForeignKey(
        'Deposito', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='unidades', verbose_name="Depósito"
    )

    fecha_creacion = models.DateTimeField(auto_now_add=True)
    fecha_actualizacion = models.DateTimeField(auto_now=True)

    history = HistoricalRecords()

    class Meta:
        verbose_name = 'Unidad Física'
        verbose_name_plural = 'Unidades Físicas'
        ordering = ['-fecha_creacion']
        indexes = [
            models.Index(fields=['is_deleted', 'estado_produccion', 'modelo'], name='idx_uf_del_est_mod'),
            models.Index(fields=['is_deleted', 'estado_produccion', 'taller_corte'], name='idx_uf_del_est_tcorte'),
            models.Index(fields=['is_deleted', 'estado_produccion', 'taller_confeccion'], name='idx_uf_del_est_tconf'),
            models.Index(fields=['is_deleted', 'pedido', 'estado_produccion'], name='idx_uf_del_ped_est'),
        ]

    def __str__(self):
        modelo_str = str(self.modelo) if self.modelo else (self.notas_medidas or 'Personalizada')
        return f"#{self.pk} - {modelo_str} [{self.get_estado_produccion_display()}]"

    @property
    def costo_total(self):
        return self.costo_corte_real + self.costo_confeccion_real

    def clean(self):
        from django.core.exceptions import ValidationError
        errors = {}
        if self.taller_corte and self.taller_corte.tipo not in ('CORTE', 'AMBOS'):
            errors['taller_corte'] = (
                f'El taller "{self.taller_corte.nombre}" es de tipo '
                f'{self.taller_corte.get_tipo_display()} y no puede usarse para corte.'
            )
        if self.taller_confeccion and self.taller_confeccion.tipo not in ('CONFECCION', 'AMBOS'):
            errors['taller_confeccion'] = (
                f'El taller "{self.taller_confeccion.nombre}" es de tipo '
                f'{self.taller_confeccion.get_tipo_display()} y no puede usarse para confección.'
            )
        if errors:
            raise ValidationError(errors)

    # ─── Flujo de producción ──────────────────────────────────
    VALID_TRANSITIONS = {
        'PENDIENTE': ['CORTE', 'PERSONALIZADA'],
        'CORTE': ['CORTE_LISTO', 'PENDIENTE'],
        'CORTE_LISTO': ['CONFECCION', 'CORTE', 'PENDIENTE'],
        'CONFECCION': ['STOCK', 'CORTE_LISTO'],
        'STOCK': ['VENDIDO'],
        'VENDIDO': ['CONFECCION'],   # Arreglo: re-envío a confección
        'PERSONALIZADA': ['STOCK', 'PENDIENTE'],
    }

    # El "siguiente paso natural" en el flujo principal
    NEXT_STATE = {
        'PENDIENTE': 'CORTE',
        'CORTE': 'CORTE_LISTO',
        'CORTE_LISTO': 'CONFECCION',
        'CONFECCION': 'STOCK',
        'STOCK': 'VENDIDO',
        'PERSONALIZADA': 'STOCK',
    }

    # Mapa estado → campo fecha
    ESTADO_FECHA_MAP = {
        'CORTE': 'fecha_corte',
        'CORTE_LISTO': 'fecha_corte',
        'CONFECCION': 'fecha_confeccion',
        'STOCK': 'fecha_stock',
        'VENDIDO': 'fecha_vendido',
    }

    @property
    def siguiente_estado(self):
        """Retorna el siguiente estado natural, o None si ya terminó."""
        return self.NEXT_STATE.get(self.estado_produccion)

    @property
    def transiciones_validas(self):
        """Lista de estados a los que puede avanzar/retroceder."""
        return self.VALID_TRANSITIONS.get(self.estado_produccion, [])

    def puede_avanzar_a(self, nuevo_estado):
        return nuevo_estado in self.transiciones_validas

    def avanzar_estado(self, nuevo_estado):
        """Cambia el estado y registra la fecha correspondiente."""
        if not self.puede_avanzar_a(nuevo_estado):
            raise ValueError(
                f'No se puede pasar de "{self.get_estado_produccion_display()}" '
                f'a "{dict(self.ESTADOS)[nuevo_estado]}".'
            )
        self.estado_produccion = nuevo_estado
        # Registrar fecha de la etapa
        fecha_field = self.ESTADO_FECHA_MAP.get(nuevo_estado)
        if fecha_field:
            setattr(self, fecha_field, timezone.now())
        # Auto-asignar depósito si la unidad pertenece a un pedido
        if nuevo_estado == 'STOCK' and self.pedido_id:
            # Si el pedido pertenece a un mayorista con depósito, usar ese
            pedido = self.pedido
            if (pedido and pedido.cliente_id
                    and pedido.cliente.es_mayorista
                    and pedido.cliente.deposito_id):
                self.deposito = pedido.cliente.deposito
            else:
                deposito_pedidos, _ = Deposito.objects.get_or_create(
                    nombre='Pedidos',
                    defaults={'descripcion': 'Depósito automático para unidades de pedidos de producción'}
                )
                self.deposito = deposito_pedidos

    @property
    def dias_en_estado(self):
        """Cuántos días lleva la unidad en el estado actual."""
        fecha_field = self.ESTADO_FECHA_MAP.get(self.estado_produccion)
        if fecha_field:
            fecha = getattr(self, fecha_field)
            if fecha:
                return (timezone.now() - fecha).days
        return (timezone.now() - self.fecha_creacion).days


class Deposito(SoftDeleteMixin):
    """Depósito para almacenamiento de unidades de stock."""
    nombre = models.CharField(max_length=100, verbose_name="Nombre del depósito")
    descripcion = models.TextField(blank=True, verbose_name="Descripción")
    
    fecha_creacion = models.DateTimeField(auto_now_add=True)
    fecha_actualizacion = models.DateTimeField(auto_now=True)
    
    history = HistoricalRecords()

    class Meta:
        verbose_name = 'Depósito'
        verbose_name_plural = 'Depósitos'
        ordering = ['nombre']

    def __str__(self):
        return self.nombre

    @property
    def cantidad_unidades(self):
        """Cantidad de unidades en este depósito."""
        return self.unidades.filter(is_deleted=False).count()


class DepositoMovimiento(models.Model):
    """Registro histórico de movimientos de unidades entre stock y depósitos."""
    TIPO_MOVIMIENTO = [
        ('ENTRADA', 'Entrada al depósito'),
        ('SALIDA', 'Salida del depósito'),
    ]

    deposito = models.ForeignKey(
        Deposito, on_delete=models.CASCADE, related_name='movimientos',
        verbose_name="Depósito"
    )
    unidad_fisica = models.ForeignKey(
        UnidadFisica, on_delete=models.CASCADE, related_name='movimientos_deposito',
        verbose_name="Unidad física"
    )
    tipo_movimiento = models.CharField(
        max_length=10, choices=TIPO_MOVIMIENTO, verbose_name="Tipo de movimiento"
    )
    fecha = models.DateTimeField(auto_now_add=True, verbose_name="Fecha")
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, verbose_name="Usuario que realizó el movimiento"
    )
    notas = models.TextField(blank=True, verbose_name="Notas")

    class Meta:
        verbose_name = 'Movimiento de Depósito'
        verbose_name_plural = 'Movimientos de Depósito'
        ordering = ['-fecha']

    def __str__(self):
        return f"{self.get_tipo_movimiento_display()} - {self.unidad_fisica} a {self.deposito}"


class PagoTaller(models.Model):
    """Registro de cada pago realizado a un taller (bulk o individual)."""
    TIPO_PAGO = [
        ('CORTE', 'Corte'),
        ('CONFECCION', 'Confección'),
        ('MIXTO', 'Mixto'),
    ]

    taller = models.ForeignKey(
        Taller, on_delete=models.CASCADE, related_name='pagos',
        verbose_name="Taller"
    )
    fecha = models.DateTimeField(auto_now_add=True, verbose_name="Fecha de pago")
    tipo = models.CharField(max_length=20, choices=TIPO_PAGO, verbose_name="Tipo de pago")
    monto_total = models.DecimalField(
        max_digits=15, decimal_places=2, default=0,
        verbose_name="Monto total pagado"
    )
    unidades = models.ManyToManyField(
        UnidadFisica, related_name='pagos_taller', blank=True,
        verbose_name="Unidades incluidas"
    )
    notas = models.TextField(blank=True, verbose_name="Notas / observaciones")
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, verbose_name="Registrado por"
    )
    remito_taller = models.ForeignKey(
        'RemitoTaller',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='pagos_del_remito',
        verbose_name='Remito asociado',
    )

    class Meta:
        verbose_name = 'Pago a Taller'
        verbose_name_plural = 'Pagos a Talleres'
        ordering = ['-fecha']

    def __str__(self):
        return f"Pago #{self.pk} — {self.taller.nombre} — ${self.monto_total}"


class RemitoTaller(models.Model):
    """Remito de taller: registro de unidades enviadas/gestionadas en confección/corte."""

    TIPO_REMITO = [
        ('CONFECCION', 'Confección'),
        ('CORTE', 'Corte'),
        ('MIXTO', 'Mixto'),
    ]

    taller = models.ForeignKey(
        Taller, on_delete=models.CASCADE, related_name='remitos',
        verbose_name="Taller",
    )
    fecha = models.DateTimeField(auto_now_add=True, verbose_name="Fecha")
    tipo = models.CharField(
        max_length=20, choices=TIPO_REMITO, default='CONFECCION',
        verbose_name="Tipo",
    )
    notas = models.TextField(blank=True, default='', verbose_name="Notas")
    unidades = models.ManyToManyField(
        UnidadFisica, related_name='remitos_taller', blank=True,
        verbose_name="Unidades incluidas",
    )
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, verbose_name="Registrado por",
    )
    fecha_cierre = models.DateField(
        null=True, blank=True,
        verbose_name="Fecha de cierre",
        help_text="Día hábil que cubre este remito automático",
    )
    es_automatico = models.BooleanField(
        default=False,
        verbose_name="Generado automáticamente",
        help_text="True si fue creado por el proceso diario automático",
    )

    class Meta:
        verbose_name = 'Remito de Taller'
        verbose_name_plural = 'Remitos de Taller'
        ordering = ['-fecha', '-pk']
        indexes = [
            models.Index(
                fields=['taller', 'fecha_cierre', 'es_automatico'],
                name='idx_remito_taller_fecha_auto',
            ),
            models.Index(
                fields=['taller', 'fecha'],
                name='idx_remito_taller_fecha',
            ),
        ]

    def __str__(self):
        return f"Remito #{self.pk} — {self.taller.nombre} ({self.get_tipo_display()})"


# ─── Configuración del Sistema (singleton) ───────────────────
class ConfiguracionSistema(models.Model):
    """
    Singleton de configuración global de la aplicación.
    Se accede siempre con ConfiguracionSistema.get_solo().
    """

    FORMATO_PRECIO_CHOICES = [
        ('DOT_MIL',      'Punto miles, sin decimales  →  1.000'),
        ('COMMA_MIL',    'Coma miles, sin decimales   →  1,000'),
        ('DOT_MIL_DEC',  'Punto miles, coma decimal   →  1.000,50'),
        ('SIN_SEP',      'Sin separador               →  1000'),
    ]

    formato_precio = models.CharField(
        max_length=20,
        choices=FORMATO_PRECIO_CHOICES,
        default='DOT_MIL',
        verbose_name='Formato de precios',
        help_text='Cómo se muestran los precios en toda la aplicación',
    )
    margen_objetivo = models.DecimalField(
        max_digits=5, decimal_places=2, default=45.00,
        verbose_name='Margen objetivo (%)',
        help_text='Porcentaje de margen de ganancia deseado sobre el precio de venta final (Gross Margin). '
                  'Usado para calcular precio sugerido = costo / (1 - margen/100)',
    )

    # Branding
    nombre_app = models.CharField(
        max_length=50, blank=True, default='',
        verbose_name='Nombre de la aplicación',
        help_text='Se muestra en el sidebar y en la pestaña del navegador',
    )
    logo = models.ImageField(
        upload_to='branding/', blank=True, null=True,
        verbose_name='Logo',
        help_text='Logo para el sidebar (recomendado: cuadrado, mínimo 128×128px)',
    )
    favicon = models.ImageField(
        upload_to='branding/', blank=True, null=True,
        verbose_name='Favicon',
        help_text='Ícono de pestaña y PWA (recomendado: PNG cuadrado, mínimo 512×512px)',
    )

    # Sidebar colors (custom branding per menu item)
    sidebar_color_ventas = models.CharField(max_length=7, default='#2563eb', verbose_name='Color Ventas')
    sidebar_color_modelos = models.CharField(max_length=7, default='#059669', verbose_name='Color Modelos')
    sidebar_color_talleres = models.CharField(max_length=7, default='#881337', verbose_name='Color Talleres')
    sidebar_color_depositos = models.CharField(max_length=7, default='#ca8a04', verbose_name='Color Depósitos')
    sidebar_color_pedidos = models.CharField(max_length=7, default='#7c3aed', verbose_name='Color Pedidos')
    sidebar_color_fiscal = models.CharField(max_length=7, default='#7c3aed', verbose_name='Color Fiscal')
    sidebar_color_insumos = models.CharField(max_length=7, default='#d97706', verbose_name='Color Insumos')
    sidebar_color_reportes = models.CharField(max_length=7, default='#6366f1', verbose_name='Color Reportes')
    sidebar_color_auditoria = models.CharField(max_length=7, default='#d97706', verbose_name='Color Auditoría')
    sidebar_color_ajustes = models.CharField(max_length=7, default='#dc2626', verbose_name='Color Ajustes')

    # Remito
    remito_titulo = models.CharField(
        max_length=100, blank=True, default='',
        verbose_name='Título del remito',
        help_text='Nombre de la empresa en el remito. Si está vacío usa el nombre de la app.',
    )
    remito_telefono = models.CharField(
        max_length=50, blank=True, default='',
        verbose_name='Teléfono de contacto',
        help_text='Se muestra en el pie del remito para consultas del cliente.',
    )
    remito_email = models.CharField(
        max_length=100, blank=True, default='',
        verbose_name='Email de contacto',
        help_text='Se muestra en el pie del remito.',
    )
    remito_direccion = models.CharField(
        max_length=200, blank=True, default='',
        verbose_name='Dirección del local',
        help_text='Dirección física que se muestra en el encabezado del remito.',
    )

    class Meta:
        verbose_name = 'Configuración del Sistema'
        verbose_name_plural = 'Configuración del Sistema'

    def __str__(self):
        return 'Configuración del Sistema'

    def save(self, *args, **kwargs):
        # Asegura que solo exista un registro
        self.pk = 1
        if self.logo:
            from koux_flexible.utils import process_and_convert_image
            process_and_convert_image(self.logo)
        super().save(*args, **kwargs)

    @classmethod
    def get_solo(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


# ─── Configuración de integraciones externas (DB en lugar de .env) ───
class ConfiguracionIntegraciones(models.Model):
    """
    Singleton con credenciales de APIs externas (ML, WooCommerce).
    Reemplaza las variables de entorno; se edita desde /produccion/ajustes/.
    """

    # ── WooCommerce (importación de pedidos) ───────────────────
    woo_base_url = models.CharField(
        max_length=300, blank=True, default='',
        verbose_name='Woo Base URL',
        help_text='URL base de la tienda WooCommerce (ej. https://www.koux.com.ar).',
    )
    woo_consumer_key = models.CharField(
        max_length=200, blank=True, default='',
        verbose_name='Woo Consumer Key',
        help_text='Consumer Key (CK_) del API REST de WooCommerce.',
    )
    woo_consumer_secret = models.CharField(
        max_length=200, blank=True, default='',
        verbose_name='Woo Consumer Secret',
        help_text='Consumer Secret (CS_) del API REST de WooCommerce.',
    )
    woo_username = models.CharField(
        max_length=100, blank=True, default='',
        verbose_name='Woo Username (Basic Auth)',
        help_text='Usuario WP con rol administrativo (alternativa a Consumer Key).',
    )
    woo_app_password = models.CharField(
        max_length=200, blank=True, default='',
        verbose_name='Woo App Password',
        help_text='Application Password generada desde WP Admin → Usuarios.',
    )
    woo_timeout_s = models.PositiveSmallIntegerField(
        default=20,
        verbose_name='Woo Timeout (s)',
        help_text='Timeout en segundos para llamadas a la API REST de WooCommerce.',
    )

    # ── WooCommerce Push (sincronización de precios) ───────────
    woo_push_url = models.CharField(
        max_length=300, blank=True, default='',
        verbose_name='Woo Push URL',
        help_text='URL del plugin WP de sincro (ej. https://www.koux.com.ar/wp-json/koux-sync/v1/prices).',
    )
    woo_push_api_key = models.CharField(
        max_length=200, blank=True, default='',
        verbose_name='Woo Push API Key',
        help_text='API Key del plugin Koux Sync (generada en WP).',
    )
    woo_push_api_secret = models.CharField(
        max_length=200, blank=True, default='',
        verbose_name='Woo Push API Secret',
        help_text='API Secret del plugin Koux Sync (generada en WP).',
    )
    woo_push_timeout_s = models.PositiveSmallIntegerField(
        default=25,
        verbose_name='Woo Push Timeout (s)',
        help_text='Timeout en segundos para llamadas al plugin de sincro.',
    )

    # ── WooCommerce Push — cálculo de precios ──────────────────
    # NOTA: Los campos ml_app_id, ml_client_secret, ml_redirect_uri,
    # ml_site_id y ml_timeout_s fueron eliminados porque el OAuth de
    # Mercado Libre ahora se maneja desde el plugin de WordPress.
    woo_sync_canal = models.CharField(
        max_length=100, blank=True, default='Web',
        verbose_name='Woo Sync Canal',
        help_text='Nombre del canal de venta para calcular precio tarjeta.',
    )
    woo_sync_metodo_pago = models.CharField(
        max_length=100, blank=True, default='Tarjeta',
        verbose_name='Woo Sync Método de Pago',
        help_text='Nombre del método de pago para calcular precio tarjeta.',
    )

    # ── Mercado Libre Pull (proxy via WordPress) ────────────────
    ml_pull_url = models.CharField(
        max_length=300, blank=True, default='',
        verbose_name='ML Pull URL',
        help_text='URL del plugin WP para pull de órdenes ML (ej. https://www.koux.com.ar/wp-json/koux-sync/v1/ml).',
    )
    ml_pull_api_key = models.CharField(
        max_length=200, blank=True, default='',
        verbose_name='ML Pull API Key',
        help_text='API Key del plugin Koux Sync para pull de ML (mismas creds que Woo Push).',
    )
    ml_pull_api_secret = models.CharField(
        max_length=200, blank=True, default='',
        verbose_name='ML Pull API Secret',
        help_text='API Secret del plugin Koux Sync para pull de ML.',
    )
    ml_pull_timeout_s = models.PositiveSmallIntegerField(
        default=25,
        verbose_name='ML Pull Timeout (s)',
        help_text='Timeout en segundos para consultas al plugin WP para ML pull.',
    )

    # ── Mercado Libre Push — cálculo de precios ──────────────────
    ml_sync_canal = models.CharField(
        max_length=100, blank=True, default='MercadoLibre',
        verbose_name='ML Sync Canal',
        help_text='Nombre del canal de venta para calcular precio ML.',
    )
    ml_sync_metodo_pago = models.CharField(
        max_length=100, blank=True, default='Transferencia',
        verbose_name='ML Sync Método de Pago',
        help_text='Nombre del método de pago para calcular precio ML.',
    )
    ml_comision_porcentaje = models.DecimalField(
        max_digits=6, decimal_places=2, default=Decimal('13.00'),
        verbose_name='Comisión ML Genérica (%)',
        help_text='Porcentaje de comisión legacy/fallback de MercadoLibre.',
    )
    ml_comision_clasica_porcentaje = models.DecimalField(
        max_digits=6, decimal_places=2, default=Decimal('16.50'),
        verbose_name='Comisión ML Clásica (%)',
        help_text='Porcentaje de comisión para publicaciones Clásicas (gold_special). Default: 16.50%',
    )
    ml_comision_premium_porcentaje = models.DecimalField(
        max_digits=6, decimal_places=2, default=Decimal('33.00'),
        verbose_name='Comisión ML Premium (%)',
        help_text='Porcentaje de comisión para publicaciones Premium con cuotas (gold_pro). Default: 33.00%',
    )
    ml_costo_fijo_por_venta = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal('0.00'),
        verbose_name='Costo Fijo ML por Venta ($)',
        help_text='Costo fijo o de envío asignado por venta en MercadoLibre.',
    )

    # ── Correo Argentino (consulta de tracking) ─────────────────
    correo_tracking_url = models.CharField(
        max_length=300, blank=True, default='',
        verbose_name='URL de consulta de tracking',
        help_text='URL del endpoint de consulta de Correo Argentino (default: https://www.correoargentino.com.ar/formularios/ondnc)',
    )
    correo_tracking_preload_url = models.CharField(
        max_length=300, blank=True, default='',
        verbose_name='URL de precarga',
        help_text='URL para precarga/cookies del formulario de Correo Argentino (default: https://www.correoargentino.com.ar/formularios/oer)',
    )
    correo_tracking_timeout_s = models.PositiveSmallIntegerField(
        default=12,
        verbose_name='Timeout de consulta (s)',
        help_text='Timeout en segundos para la consulta a Correo Argentino.',
    )
    correo_tracking_user_agent = models.CharField(
        max_length=255, blank=True, default='',
        verbose_name='User-Agent',
        help_text='User-Agent para la consulta a Correo Argentino (default: Chrome/Koux Flexible)',
    )

    # ── Correo Argentino (datos del remitente para etiquetas) ───
    correo_remitente_nombre = models.CharField(
        max_length=150, blank=True, default='',
        verbose_name='Nombre del remitente',
        help_text='Nombre o razón social que aparece como remitente en la etiqueta.',
    )
    correo_remitente_domicilio = models.CharField(
        max_length=200, blank=True, default='',
        verbose_name='Domicilio del remitente',
        help_text='Dirección completa del remitente (calle, nro, piso).',
    )
    correo_remitente_cp = models.CharField(
        max_length=10, blank=True, default='',
        verbose_name='Código Postal del remitente',
    )
    correo_remitente_localidad = models.CharField(
        max_length=100, blank=True, default='',
        verbose_name='Localidad del remitente',
    )
    correo_remitente_provincia = models.CharField(
        max_length=50, blank=True, default='',
        verbose_name='Provincia del remitente',
    )
    correo_remitente_telefono = models.CharField(
        max_length=50, blank=True, default='',
        verbose_name='Teléfono del remitente',
    )
    correo_remitente_cuit = models.CharField(
        max_length=15, blank=True, default='',
        verbose_name='CUIT del remitente',
        help_text='CUIT sin guiones (11 dígitos).',
    )
    correo_remitente_email = models.CharField(
        max_length=150, blank=True, default='',
        verbose_name='Email del remitente',
        help_text='Para notificaciones de Correo Argentino.',
    )
    correo_oer_url = models.CharField(
        max_length=300, blank=True, default='',
        verbose_name='URL del formulario OER',
        help_text='URL del endpoint de generación de envíos (default: https://www.correoargentino.com.ar/formularios/oer)',
    )
    correo_servicio_tipo = models.CharField(
        max_length=50, blank=True, default='',
        verbose_name='Tipo de servicio por defecto',
        help_text='Ej: Paquete Postal, Encomienda Clásica, etc.',
    )

    # ── Correo Argentino (auto-sync de tracking) ─────────────────
    correo_sync_enabled = models.BooleanField(
        default=False,
        verbose_name='Sincronización automática habilitada',
        help_text='Actualiza automáticamente el tracking de Correo Argentino para todos los movimientos con número de seguimiento.',
    )
    correo_sync_interval_minutes = models.PositiveSmallIntegerField(
        default=60,
        verbose_name='Intervalo de sincronización (minutos)',
        help_text='Cada cuántos minutos se consulta Correo Argentino. Default: 60 (1 hora). Se usa desde el management command sync_correo_tracking.',
    )

    class Meta:
        verbose_name = 'Configuración de Integraciones'
        verbose_name_plural = 'Configuración de Integraciones'

    def __str__(self):
        return 'Configuración de Integraciones'

    def save(self, *args, **kwargs):
        self.pk = 1  # singleton
        super().save(*args, **kwargs)

    @classmethod
    def get_solo(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


# ─── Configuración de exportación a Google Sheets ────────────
class ConfiguracionGSheets(models.Model):
    credenciales_json = models.TextField(
        blank=True, default='',
        verbose_name='Credenciales JSON (Service Account)',
        help_text='Pegá aquí el contenido completo del archivo JSON de la cuenta de servicio de Google.'
    )
    spreadsheet_id = models.CharField(
        max_length=200, blank=True, default='',
        verbose_name='ID del Spreadsheet',
        help_text='ID que aparece en la URL del Google Sheet (entre /d/ y /edit).'
    )
    hora_exportacion = models.TimeField(
        null=True, blank=True,
        verbose_name='Hora de exportación automática',
        help_text='Hora del día para la exportación programada (formato 24h).'
    )
    exportacion_activa = models.BooleanField(
        default=False,
        verbose_name='Exportación automática activa'
    )
    ultimo_export = models.DateTimeField(
        null=True, blank=True,
        verbose_name='Última exportación exitosa'
    )
    ultimo_error = models.TextField(
        blank=True, default='',
        verbose_name='Último error'
    )

    class Meta:
        verbose_name = 'Configuración Google Sheets'
        verbose_name_plural = 'Configuración Google Sheets'

    def __str__(self):
        return 'Configuración Google Sheets'

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def get_solo(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


# ─── Costos Fijos ────────────────────────────────────────────
class CostoFijo(SoftDeleteMixin):
    """Costos fijos mensuales: servicios, suscripciones, alquileres, etc."""

    PERIODICIDAD_CHOICES = [
        ('MENSUAL', 'Mensual'),
        ('BIMESTRAL', 'Bimestral'),
        ('TRIMESTRAL', 'Trimestral'),
        ('SEMESTRAL', 'Semestral'),
        ('ANUAL', 'Anual'),
    ]

    MONEDA_CHOICES = [
        ('ARS', 'Pesos (ARS)'),
        ('USD', 'Dólares (USD)'),
    ]

    empresa = models.CharField(max_length=150, verbose_name="Empresa / Proveedor")
    servicio = models.CharField(max_length=200, verbose_name="Servicio / Concepto")
    monto = models.DecimalField(
        max_digits=12, decimal_places=2, verbose_name="Monto",
        help_text="Monto por período (mensual por defecto)"
    )
    moneda = models.CharField(
        max_length=3, choices=MONEDA_CHOICES, default='ARS',
        verbose_name="Moneda"
    )
    periodicidad = models.CharField(
        max_length=15, choices=PERIODICIDAD_CHOICES, default='MENSUAL',
        verbose_name="Periodicidad"
    )
    fecha_inicio = models.DateField(
        null=True, blank=True, verbose_name="Fecha de inicio",
        help_text="Desde cuándo aplica este costo"
    )
    fecha_fin = models.DateField(
        null=True, blank=True, verbose_name="Fecha de fin",
        help_text="Dejar vacío si está vigente"
    )
    activo = models.BooleanField(default=True, verbose_name="Activo")

    # ─── Factura y AI parsing ──────────────────────────────────
    factura = models.FileField(
        upload_to='costos_fijos/facturas/%Y/%m/', blank=True, null=True,
        verbose_name="Factura / Comprobante",
        help_text="PDF o imagen de la factura para procesamiento automático"
    )
    fecha_factura = models.DateField(
        null=True, blank=True, verbose_name="Fecha de la factura"
    )
    ai_procesado = models.BooleanField(
        default=False, verbose_name="Procesado por IA",
        help_text="Indica si la factura fue analizada por IA (DeepSeek)"
    )
    ai_resultado_json = models.TextField(
        blank=True, default='',
        verbose_name="Resultado IA (JSON)",
        help_text="Respuesta cruda del modelo para auditoría"
    )
    ultima_actualizacion_ia = models.DateTimeField(
        null=True, blank=True, verbose_name="Última actualización IA"
    )

    notas = models.TextField(blank=True, default='', verbose_name="Notas")
    fecha_creacion = models.DateTimeField(auto_now_add=True)
    fecha_actualizacion = models.DateTimeField(auto_now=True)

    history = HistoricalRecords()

    class Meta:
        verbose_name = 'Costo Fijo'
        verbose_name_plural = 'Costos Fijos'
        ordering = ['empresa', 'servicio']

    def __str__(self):
        simbolo = 'US$' if self.moneda == 'USD' else '$'
        vigencia = '' if self.activo else ' (INACTIVO)'
        return f"{self.empresa} — {self.servicio} {simbolo}{self.monto}{vigencia}"

    @property
    def monto_mensual(self):
        """Convierte el monto a su equivalente mensual."""
        if self.periodicidad == 'MENSUAL':
            return self.monto
        elif self.periodicidad == 'BIMESTRAL':
            return self.monto / 2
        elif self.periodicidad == 'TRIMESTRAL':
            return self.monto / 3
        elif self.periodicidad == 'SEMESTRAL':
            return self.monto / 6
        elif self.periodicidad == 'ANUAL':
            return self.monto / 12
        return self.monto

    @property
    def monto_ars(self):
        """Monto mensual en ARS (convierte USD si corresponde)."""
        if self.moneda == 'USD':
            return self.monto_mensual * TipoCambio.dolar_actual()
        return self.monto_mensual

    @property
    def moneda_simbolo(self):
        return 'US$' if self.moneda == 'USD' else '$'


@receiver(pre_delete, sender=CompraProveedor)
def _borrar_archivos_imagenes_comprobante(sender, instance, **kwargs):
    """Al anular un remito, eliminar los archivos de comprobantes del disco (CASCADE no llama delete() por fila)."""
    for ic in instance.imagenes_comprobante.all():
        if ic.imagen:
            ic.imagen.delete(save=False)


class SugerenciaCorteIgnorada(models.Model):
    unidad_vendida = models.OneToOneField(
        'UnidadFisica',
        on_delete=models.CASCADE,
        related_name='sugerencia_ignorada'
    )
    fecha_ignorado = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Sugerencia de Corte Ignorada'
        verbose_name_plural = 'Sugerencias de Corte Ignoradas'

