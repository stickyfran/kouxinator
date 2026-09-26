from django.db import models
from django.conf import settings
from decimal import Decimal
from simple_history.models import HistoricalRecords
from produccion.models import UnidadFisica, SoftDeleteMixin


class Cliente(SoftDeleteMixin):
    nombre = models.CharField(max_length=150, verbose_name="Nombre completo")
    telefono = models.CharField(max_length=50, blank=True, verbose_name="Teléfono")
    email = models.EmailField(blank=True, verbose_name="Email")
    direccion = models.TextField(blank=True, default='', verbose_name="Dirección")
    notas = models.TextField(blank=True, verbose_name="Notas")
    es_mayorista = models.BooleanField(default=False, verbose_name="Cliente mayorista")
    deposito = models.ForeignKey(
        'produccion.Deposito', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='clientes_asignados', verbose_name="Depósito asignado"
    )
    fecha_creacion = models.DateTimeField(auto_now_add=True)

    history = HistoricalRecords()

    class Meta:
        verbose_name = 'Cliente'
        verbose_name_plural = 'Clientes'
        ordering = ['nombre']

    def __str__(self):
        return self.nombre

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.es_mayorista and not self.deposito_id:
            from produccion.models import Deposito
            deposito = Deposito.objects.create(
                nombre=f'Depósito {self.nombre}',
                descripcion=f'Depósito asignado al cliente mayorista {self.nombre}',
            )
            self.deposito = deposito
            super().save(update_fields=['deposito'])


class MetodoPago(models.Model):
    nombre = models.CharField(max_length=50, unique=True, help_text="Ej: Transferencia, Efectivo, Tarjeta")
    activo = models.BooleanField(default=True, verbose_name="Activo")

    history = HistoricalRecords()

    class Meta:
        verbose_name = 'Método de Pago'
        verbose_name_plural = 'Métodos de Pago'
        ordering = ['nombre']

    def __str__(self):
        return self.nombre


class CanalVenta(SoftDeleteMixin):
    nombre = models.CharField(max_length=50, unique=True, help_text="Ej: Local, MercadoLibre, Web")
    color = models.CharField(
        max_length=7, default='#6366f1',
        verbose_name="Color",
        help_text="Color hexádecimal para identificar el canal (ej: #3b82f6)"
    )
    metodo_pago_default = models.ForeignKey(
        'MetodoPago', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='canales_default',
        verbose_name='Método de pago por defecto',
        help_text='Método de pago que se preselecciona al hacer una venta rápida en este canal',
    )

    history = HistoricalRecords()

    class Meta:
        verbose_name = 'Canal de Venta'
        verbose_name_plural = 'Canales de Venta'
        ordering = ['nombre']

    def __str__(self):
        return self.nombre


class EsquemaPrecioCanal(models.Model):
    canal = models.ForeignKey(CanalVenta, on_delete=models.CASCADE, related_name='esquemas_precio')
    metodo_pago = models.ForeignKey(MetodoPago, on_delete=models.CASCADE, related_name='esquemas_precio')
    porcentaje = models.DecimalField(
        max_digits=6, decimal_places=2, default=0,
        verbose_name="% de aumento (efectivo)",
        help_text="Porcentaje efectivo aplicado al precio. 0 = precio lista, 20 = +20%"
    )
    ajuste = models.DecimalField(
        max_digits=6, decimal_places=2, default=0,
        verbose_name="Ajuste respecto al margen objetivo",
        help_text="Diferencia respecto a ConfiguracionSistema.margen_objetivo. "
                  "porcentaje_efectivo = margen_objetivo + ajuste. "
                  "Ej: si margen_objetivo=45 y ajuste=-10 → efectivo=35%"
    )
    is_deleted = models.BooleanField(default=False, verbose_name="Anulado",
        help_text="Indica si este esquema fue anulado para este canal de venta")

    class Meta:
        verbose_name = 'Esquema de Precio'
        verbose_name_plural = 'Esquemas de Precio'
        unique_together = [['canal', 'metodo_pago']]
        ordering = ['canal__nombre', 'metodo_pago__nombre']

    def __str__(self):
        return f"{self.canal} → {self.metodo_pago}: +{self.porcentaje}%"

    @property
    def porcentaje_efectivo(self):
        """Porcentaje efectivo aplicado al precio sobre el precio lista.
        0 = precio lista, 20 = precio lista + 20%.
        Retorna el valor de self.porcentaje que es lo que el usuario configura
        en el formulario de edición del canal."""
        return self.porcentaje


class EstadoPedido(SoftDeleteMixin):
    nombre = models.CharField(
        max_length=50, unique=True, help_text="Ej: Etiqueta, Enviado, Cambio, Devolución"
    )
    color = models.CharField(
        max_length=7, default='#f59e0b',
        verbose_name="Color",
        help_text="Color hexadecimal para el badge del estado (ej: #22c55e)"
    )
    icono = models.CharField(
        max_length=50, default='fa-tag',
        verbose_name="Ícono",
        help_text="Clase de Font Awesome sin el prefijo 'fas' (ej: fa-check-circle, fa-truck)"
    )

    history = HistoricalRecords()

    class Meta:
        verbose_name = 'Estado de Pedido'
        verbose_name_plural = 'Estados de Pedido'
        ordering = ['nombre']

    def __str__(self):
        return self.nombre


class Pedido(SoftDeleteMixin):
    MONEDA_CHOICES = [
        ('ARS', 'Pesos (ARS)'),
        ('USD', 'Dólares (USD)'),
    ]
    canal = models.ForeignKey(CanalVenta, on_delete=models.PROTECT, verbose_name="Canal de venta")
    estado_logistico = models.ForeignKey(
        EstadoPedido, on_delete=models.PROTECT, verbose_name="Estado logístico"
    )
    cliente = models.ForeignKey(
        Cliente, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="Cliente"
    )
    nombre_comprador = models.CharField(
        max_length=150, blank=True, default='',
        verbose_name="Nombre del comprador",
        help_text="Nombre para este pedido (no se guarda como cliente)"
    )
    dni_cuit_cuil = models.CharField(
        max_length=50, blank=True, default='',
        verbose_name="DNI/CUIT/CUIL",
        help_text="Documento para facturación"
    )
    metodo_pago = models.ForeignKey(
        MetodoPago, on_delete=models.SET_NULL, null=True, blank=True,
        verbose_name="Método de pago"
    )
    moneda_pago = models.CharField(
        max_length=3, choices=MONEDA_CHOICES, default='ARS', blank=True,
        verbose_name="Moneda"
    )
    fecha_creacion = models.DateTimeField(auto_now_add=True, verbose_name="Fecha de creación")
    monto_total = models.DecimalField(
        max_digits=15, decimal_places=2, default=0, verbose_name="Monto total"
    )
    monto_sena = models.DecimalField(
        max_digits=15, decimal_places=2, default=0,
        verbose_name="Seña", help_text="Monto de seña/pago parcial"
    )
    moneda_sena = models.CharField(
        max_length=3, choices=MONEDA_CHOICES, default='ARS', blank=True,
        verbose_name="Moneda de la seña",
    )
    # Datos de envío
    telefono_envio = models.CharField(
        max_length=50, blank=True, default='',
        verbose_name="Teléfono de contacto"
    )
    email_envio = models.EmailField(
        blank=True, default='',
        verbose_name="Email de contacto"
    )
    direccion_envio = models.TextField(
        blank=True, default='',
        verbose_name="Dirección de envío"
    )
    localidad_envio = models.CharField(
        max_length=150, blank=True, default='',
        verbose_name="Localidad/Partido"
    )
    notas = models.TextField(blank=True, verbose_name="Notas")
    # Flujo de envío
    requiere_envio = models.BooleanField(default=False, verbose_name="Requiere envío")
    estado_envio = models.CharField(
        max_length=25, blank=True, default='', db_index=True,
        verbose_name="Estado de envío",
        help_text="Estado actual en el flujo de envío"
    )

    history = HistoricalRecords()

    class Meta:
        verbose_name = 'Pedido'
        verbose_name_plural = 'Pedidos'
        ordering = ['-fecha_creacion']

    def __str__(self):
        return f"Pedido #{self.pk} - {self.canal} - ${self.monto_total}"

    def calcular_total(self):
        from django.db.models import Sum
        total = self.items.aggregate(total=Sum('precio_final_cobrado'))['total'] or Decimal('0')
        if Decimal(str(self.monto_total or '0')) != Decimal(str(total)):
            self.monto_total = total
            self.save(update_fields=['monto_total'])
        return total

    @property
    def total_pagado(self):
        """Suma de todos los pagos parciales + la seña legacy.
        Usa el prefetch cache si está disponible, evitando queries N+1."""
        # Si pagos fue prefetcheado, all() viene de cache — sumar en Python
        if 'pagos' in getattr(self, '_prefetched_objects_cache', {}):
            pagos = sum((p.monto for p in self.pagos.all()), Decimal('0'))
        else:
            from django.db.models import Sum
            pagos = self.pagos.aggregate(total=Sum('monto'))['total'] or Decimal('0')
        return pagos + (self.monto_sena or Decimal('0'))

    @property
    def saldo_pendiente(self):
        return self.monto_total - self.total_pagado

    @property
    def esta_abonado(self):
        if not self.monto_sena or self.monto_sena == Decimal('0'):
            return True
        return self.saldo_pendiente <= Decimal('0')

    @property
    def subtotal_ars(self):
        """Suma de precios de items activos en ARS."""
        total = Decimal('0')
        for it in self.items.all():
            if getattr(it, 'is_deleted', False):
                continue
            if (it.moneda_pago or 'ARS') == 'ARS':
                total += it.precio_final_cobrado or Decimal('0')
        return total

    @property
    def subtotal_usd(self):
        """Suma de precios de items activos en USD."""
        total = Decimal('0')
        for it in self.items.all():
            if getattr(it, 'is_deleted', False):
                continue
            if it.moneda_pago == 'USD':
                total += it.precio_final_cobrado or Decimal('0')
        return total

    @property
    def moneda_breakdown(self):
        """Returns dict: {'ARS': Decimal, 'USD': Decimal, 'mixto': bool}"""
        ars = self.subtotal_ars
        usd = self.subtotal_usd
        return {
            'ARS': ars,
            'USD': usd,
            'mixto': ars > 0 and usd > 0,
            'solo_ars': ars > 0 and usd == 0,
            'solo_usd': usd > 0 and ars == 0,
        }


class DetallePedido(SoftDeleteMixin):
    pedido = models.ForeignKey(Pedido, related_name='items', on_delete=models.CASCADE)
    unidad_fisica = models.OneToOneField(
        UnidadFisica, on_delete=models.PROTECT, verbose_name="Unidad física",
        null=True, blank=True,
    )
    descripcion = models.CharField(
        max_length=255, blank=True, default='',
        verbose_name="Descripción",
        help_text="Para items personalizados sin modelo/unidad",
    )
    precio_final_cobrado = models.DecimalField(
        max_digits=16, decimal_places=2, verbose_name="Precio final cobrado",
        help_text="Precio personalizado si se negoció"
    )
    metodo_pago = models.ForeignKey(
        MetodoPago, on_delete=models.SET_NULL, null=True, blank=True,
        verbose_name="Método de pago",
    )
    moneda_pago = models.CharField(
        max_length=3, choices=Pedido.MONEDA_CHOICES, default='ARS', blank=True,
        verbose_name="Moneda del ítem",
    )
    estado_previo = models.CharField(
        max_length=20, blank=True, default='STOCK',
        verbose_name="Estado previo de la unidad",
        help_text="Estado de la unidad antes de ser vendida, para restaurar al quitar"
    )
    tipo_item = models.CharField(
        max_length=20,
        choices=[('VENTA', 'Venta normal'), ('ARREGLO', 'Arreglo / Reparación')],
        default='VENTA',
        db_index=True,
        verbose_name="Tipo de ítem",
        help_text="ARREGLO = item traído por el cliente, no cuenta como venta de unidad nueva.",
    )

    # Costos manuales para ítems "libres / a producción" (sin unidad_fisica).
    # Se usan en reportes cuando no hay UnidadFisica para derivar costos reales.
    costo_insumos_manual = models.DecimalField(
        max_digits=15, decimal_places=2, default=Decimal('0'),
        verbose_name="Costo insumos (manual)",
        help_text="Usar si el item no tiene unidad física asociada",
    )
    costo_corte_manual = models.DecimalField(
        max_digits=15, decimal_places=2, default=Decimal('0'),
        verbose_name="Costo corte (manual)",
        help_text="Usar si el item no tiene unidad física asociada",
    )
    costo_confeccion_manual = models.DecimalField(
        max_digits=15, decimal_places=2, default=Decimal('0'),
        verbose_name="Costo confección (manual)",
        help_text="Usar si el item no tiene unidad física asociada",
    )

    history = HistoricalRecords()

    class Meta:
        verbose_name = 'Detalle de Pedido'
        verbose_name_plural = 'Detalles de Pedido'

    def __str__(self):
        if self.unidad_fisica:
            return f"{self.unidad_fisica} - ${self.precio_final_cobrado}"
        return f"{self.descripcion} - ${self.precio_final_cobrado}"


class PagoPedido(models.Model):
    """Pago parcial (seña) o total asociado a un pedido."""
    pedido = models.ForeignKey(Pedido, related_name='pagos', on_delete=models.CASCADE)
    monto = models.DecimalField(max_digits=15, decimal_places=2, verbose_name="Monto")
    metodo_pago = models.ForeignKey(
        MetodoPago, on_delete=models.SET_NULL, null=True, blank=True,
        verbose_name="Método de pago"
    )
    moneda = models.CharField(
        max_length=3, choices=Pedido.MONEDA_CHOICES, default='ARS', blank=True,
        verbose_name="Moneda del pago",
    )
    notas = models.CharField(max_length=255, blank=True, default='', verbose_name="Notas")
    fecha = models.DateTimeField(auto_now_add=True)
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True
    )

    history = HistoricalRecords()

    class Meta:
        verbose_name = 'Pago de Pedido'
        verbose_name_plural = 'Pagos de Pedido'
        ordering = ['fecha']

    def __str__(self):
        return f"Pago {self.get_moneda_display()} ${self.monto} — Pedido #{self.pedido_id}"


class ImagenPedido(models.Model):
    pedido = models.ForeignKey(Pedido, related_name='imagenes', on_delete=models.CASCADE)
    imagen = models.ImageField(upload_to='pedidos/', verbose_name="Imagen")
    descripcion = models.CharField(max_length=255, blank=True, default='', verbose_name="Descripción")
    fecha_subida = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if self.imagen:
            from koux_flexible.utils import process_and_convert_image
            process_and_convert_image(self.imagen)
        super().save(*args, **kwargs)

    class Meta:
        verbose_name = 'Imagen de Pedido'
        verbose_name_plural = 'Imágenes de Pedido'
        ordering = ['fecha_subida']

    def __str__(self):
        return f"Imagen #{self.pk} — Pedido #{self.pedido_id}"





# ─── Flujo de Envíos ──────────────────────────────────────────

ESTADO_ENVIO_CHOICES = [
    ('ENVIAR', 'Empaquetar'),
    ('EN_CAMINO', 'En Camino'),
    ('ENTREGADO', 'Entregado'),
    ('DEVOLUCION', 'Devolución'),
    ('CAMBIO', 'Cambio'),
    ('ENVIO_KOUX', 'Envío hacia Koux'),
    ('RECIBIDO_KOUX', 'Recibido en Koux'),
    ('CAMBIO_ENVIAR', 'Enviar Cambio'),
    ('CAMBIO_EN_CAMINO', 'Cambio en Camino'),
    ('CAMBIO_ENTREGADO', 'Cambio Entregado'),
]

ESTADO_ENVIO_DICT = dict(ESTADO_ENVIO_CHOICES)

# Mapeo: estado_envio → nombre de EstadoPedido para sincronización automática
# None = mantener el estado_logistico actual; 'DYNAMIC' = resolver en runtime
ENVIO_A_LOGISTICO = {
    'ENVIAR': 'Proceso de Envío',
    'EN_CAMINO': 'Proceso de Envío',
    'ENTREGADO': 'Finalizado',
    'DEVOLUCION': 'Devolución',
    'CAMBIO': 'Cambio',
    'ENVIO_KOUX': None,               # Mantiene Devolución o Cambio
    'RECIBIDO_KOUX': 'DYNAMIC',       # Finalizado si Devolución, Cambio si Cambio
    'CAMBIO_ENVIAR': 'Cambio',
    'CAMBIO_EN_CAMINO': 'Cambio',
    'CAMBIO_ENTREGADO': 'Finalizado',
}


def sincronizar_estado_logistico(pedido, estado_envio_key, save=False):
    """Sincroniza estado_logistico con el estado_envio actual.

    Busca (o crea) el EstadoPedido cuyo nombre corresponde al estado_envio
    según ENVIO_A_LOGISTICO y lo asigna al pedido.
    """
    from django.db import IntegrityError
    
    nombre = ENVIO_A_LOGISTICO.get(estado_envio_key)
    if nombre is None:
        # Mantener estado actual
        if save:
            pedido.save(update_fields=['estado_logistico'])
        return
    if nombre == 'DYNAMIC':
        # RECIBIDO_KOUX: si es Devolución → Finalizado, si es Cambio → mantener
        estado_actual = pedido.estado_logistico.nombre if pedido.estado_logistico else ''
        if estado_actual == 'Devolución':
            nombre = 'Finalizado'
        else:
            # Cambio: mantener estado actual
            if save:
                pedido.save(update_fields=['estado_logistico'])
            return
    
    # Manejo de race condition: si dos procesos intentan crear simultáneamente
    try:
        estado_obj, _ = EstadoPedido.objects.get_or_create(nombre=nombre)
    except IntegrityError:
        # Otro proceso creó el registro entre get() y create()
        # Usar all_objects para incluir registros soft-deleted
        try:
            estado_obj = EstadoPedido.all_objects.get(nombre=nombre)
        except EstadoPedido.DoesNotExist:
            # Si aún no existe, saltar la sincronización
            return
    
    pedido.estado_logistico = estado_obj
    if save:
        pedido.save(update_fields=['estado_logistico'])


# Transiciones válidas: estado_actual → [estados posibles]
TRANSICIONES_ENVIO = {
    'ENVIAR': ['EN_CAMINO'],
    'EN_CAMINO': ['ENTREGADO'],
    'ENTREGADO': ['DEVOLUCION', 'CAMBIO'],
    'DEVOLUCION': ['ENVIO_KOUX'],
    'CAMBIO': ['ENVIO_KOUX'],
    'ENVIO_KOUX': ['RECIBIDO_KOUX'],
    'RECIBIDO_KOUX': ['CAMBIO_ENVIAR'],   # Solo visible si Cambio (filtrado en view)
    'CAMBIO_ENVIAR': ['CAMBIO_EN_CAMINO'],
    'CAMBIO_EN_CAMINO': ['CAMBIO_ENTREGADO'],
    'CAMBIO_ENTREGADO': ['DEVOLUCION', 'CAMBIO'],  # Puede repetirse
}

# Tramos lógicos que tienen costo configurable
TRAMO_CHOICES = [
    ('ENVIO_INICIAL', 'Envío Inicial'),
    ('DEVOLUCION', 'Devolución al Local'),
    ('CAMBIO', 'Envío de Cambio'),
]


class CostoTramoEnvio(models.Model):
    """Costos estándar por tramo de envío (configurables globalmente)."""
    tramo = models.CharField(
        max_length=20, choices=TRAMO_CHOICES, unique=True,
        verbose_name="Tramo"
    )
    costo_estandar = models.DecimalField(
        max_digits=12, decimal_places=2, default=0,
        verbose_name="Costo estándar"
    )

    class Meta:
        verbose_name = 'Costo de Tramo de Envío'
        verbose_name_plural = 'Costos de Tramos de Envío'
        ordering = ['tramo']

    def __str__(self):
        return f"{self.get_tramo_display()} — ${self.costo_estandar}"


class MovimientoEnvio(models.Model):
    """Cada transición de estado en el flujo de envío de un pedido."""
    pedido = models.ForeignKey(
        Pedido, related_name='movimientos_envio', on_delete=models.CASCADE
    )
    estado = models.CharField(
        max_length=25, choices=ESTADO_ENVIO_CHOICES,
        verbose_name="Estado"
    )
    tramo = models.CharField(
        max_length=20, choices=TRAMO_CHOICES, blank=True, default='',
        verbose_name="Tramo de costo",
        help_text="Tramo asociado a este movimiento (si tiene costo)"
    )
    costo = models.DecimalField(
        max_digits=15, decimal_places=2, default=0, null=True, blank=True,
        verbose_name="Costo de envío",
        help_text="Costo real; pre-cargado del estándar, editable"
    )
    numero_seguimiento = models.CharField(
        max_length=100, blank=True, default='',
        verbose_name="Número de seguimiento",
        help_text="Tracking number del envío en este tramo"
    )
    notas = models.TextField(blank=True, verbose_name="Notas")
    fecha = models.DateTimeField(auto_now_add=True)
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True
    )

    # ── Tracking Correo Argentino (consulta manual a pedido) ──
    # NOTA: estos campos sólo cachean la última consulta al servicio externo.
    # NO actualizan automáticamente `pedido.estado_envio` — el control sigue
    # siendo manual a través de envio_avanzar.
    correo_estado = models.CharField(
        max_length=120, blank=True, default='',
        verbose_name="Estado en Correo Argentino",
        help_text="Última descripción reportada por la API de Correo Argentino"
    )
    correo_eventos_json = models.JSONField(
        blank=True, null=True,
        verbose_name="Eventos de seguimiento (Correo Argentino)",
        help_text="Lista de eventos crudos {fecha, estado, sucursal} cacheados"
    )
    correo_consultado_en = models.DateTimeField(
        blank=True, null=True,
        verbose_name="Última consulta a Correo Argentino"
    )
    correo_error = models.CharField(
        max_length=255, blank=True, default='',
        verbose_name="Error de la última consulta",
        help_text="Mensaje del error si la última consulta falló"
    )
    correo_etiqueta_pdf = models.FileField(
        upload_to='correo_etiquetas/%Y/%m/',
        blank=True, null=True,
        verbose_name='Etiqueta PDF de Correo Argentino',
        help_text='PDF de la etiqueta de envío generada desde OER de Correo Argentino.',
    )

    class Meta:
        verbose_name = 'Movimiento de Envío'
        verbose_name_plural = 'Movimientos de Envío'
        ordering = ['fecha']

    def __str__(self):
        return f"Pedido #{self.pedido_id} → {self.get_estado_display()}"


class RemitoMayorista(models.Model):
    """Remito de entrega parcial/total para clientes mayoristas."""
    cliente = models.ForeignKey(
        Cliente, on_delete=models.CASCADE, related_name='remitos',
        verbose_name="Cliente"
    )
    fecha = models.DateTimeField(auto_now_add=True)
    monto_pago = models.DecimalField(
        max_digits=12, decimal_places=2, default=0,
        verbose_name="Monto pagado en esta entrega"
    )
    metodo_pago = models.ForeignKey(
        MetodoPago, on_delete=models.SET_NULL, null=True, blank=True,
        verbose_name="Método de pago"
    )
    notas = models.TextField(blank=True, default='', verbose_name="Notas")
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True
    )

    class Meta:
        verbose_name = 'Remito Mayorista'
        verbose_name_plural = 'Remitos Mayorista'
        ordering = ['-fecha']

    def __str__(self):
        return f"Remito #{self.pk} — {self.cliente.nombre} — {self.fecha:%d/%m/%Y}"


class DetalleRemito(models.Model):
    """Cada ítem entregado en un remito mayorista."""
    remito = models.ForeignKey(
        RemitoMayorista, on_delete=models.CASCADE, related_name='items'
    )
    detalle_pedido = models.ForeignKey(
        DetallePedido, on_delete=models.CASCADE, related_name='entregas_remito',
        verbose_name="Detalle de pedido"
    )
    precio = models.DecimalField(
        max_digits=16, decimal_places=2,
        verbose_name="Precio al momento de entrega"
    )

    class Meta:
        verbose_name = 'Detalle de Remito'
        verbose_name_plural = 'Detalles de Remito'

    def __str__(self):
        return f"Remito #{self.remito_id} — {self.detalle_pedido}"


class PedidoExternoVinculo(models.Model):
    """Evita importar dos veces el mismo pedido WooCommerce / Mercado Libre."""
    SOURCE_WOOCOMMERCE = 'woocommerce'
    SOURCE_MERCADOLIBRE = 'mercadolibre'
    SOURCE_CHOICES = [
        (SOURCE_WOOCOMMERCE, 'WooCommerce'),
        (SOURCE_MERCADOLIBRE, 'Mercado Libre'),
    ]
    source = models.CharField(max_length=20, choices=SOURCE_CHOICES, verbose_name='Origen')
    external_id = models.CharField(max_length=64, db_index=True, verbose_name='ID externo')
    pedido = models.ForeignKey(
        Pedido, on_delete=models.CASCADE, related_name='origenes_externos', verbose_name='Pedido'
    )
    created_at = models.DateTimeField(auto_now_add=True)
    # Status sync from ML
    ml_last_status = models.CharField(
        max_length=20, blank=True, default='',
        verbose_name='Último status ML conocido',
        help_text='Último status reportado por Mercado Libre (paid, shipped, delivered, etc).',
    )
    ml_last_sync_at = models.DateTimeField(
        null=True, blank=True,
        verbose_name='Última sincronización de status ML',
        help_text='Cuándo se consultó por última vez el status desde ML.',
    )

    class Meta:
        verbose_name = 'Vínculo pedido externo'
        verbose_name_plural = 'Vínculos pedidos externos'
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(fields=['source', 'external_id'], name='uniq_pedido_externo_source_id'),
        ]

    def __str__(self):
        return f'{self.get_source_display()} #{self.external_id} → Pedido #{self.pedido_id}'


class PedidoExternoIgnorado(models.Model):
    """Órdenes externas marcadas como ignoradas/procesadas sin crear Pedido local.
    Útil para limpiar la lista de importación de ventas previas al sistema."""
    SOURCE_WOOCOMMERCE = 'woocommerce'
    SOURCE_MERCADOLIBRE = 'mercadolibre'
    SOURCE_CHOICES = [
        (SOURCE_WOOCOMMERCE, 'WooCommerce'),
        (SOURCE_MERCADOLIBRE, 'Mercado Libre'),
    ]
    source = models.CharField(max_length=20, choices=SOURCE_CHOICES, verbose_name='Origen')
    external_id = models.CharField(max_length=64, db_index=True, verbose_name='ID externo')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Pedido externo ignorado'
        verbose_name_plural = 'Pedidos externos ignorados'
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(fields=['source', 'external_id'], name='uniq_pedido_externo_ignorado_source_id'),
        ]

    def __str__(self):
        return f'{self.get_source_display()} #{self.external_id} (ignorado)'


class ModeloMercadoLibre(models.Model):
    """Mapea publicación ML (item_id) o variación (variation_id) → Modelo de producción para importar ventas."""
    modelo = models.ForeignKey(
        'produccion.Modelo', on_delete=models.CASCADE, related_name='mercadolibre_links', verbose_name='Modelo'
    )
    ml_item_id = models.CharField(max_length=32, verbose_name='ML item id', db_index=True)
    ml_variation_id = models.CharField(max_length=32, blank=True, null=True, verbose_name='ML variation id', db_index=True)
    notas = models.CharField(max_length=255, blank=True, default='')

    class Meta:
        verbose_name = 'Publicación Mercado Libre'
        verbose_name_plural = 'Publicaciones Mercado Libre'
        unique_together = (('ml_item_id', 'ml_variation_id'),)

    def __str__(self):
        if self.ml_variation_id:
            return f'{self.ml_item_id} (var {self.ml_variation_id}) → {self.modelo}'
        return f'{self.ml_item_id} → {self.modelo}'


class MLPendingItem(models.Model):
    """Items de ML que no pudieron vincularse automaticamente a un Modelo local."""
    ml_order_id = models.CharField(max_length=64, db_index=True, verbose_name='ML Order ID')
    ml_item_id = models.CharField(max_length=32, db_index=True, verbose_name='ML Item ID')
    ml_item_title = models.CharField(max_length=255, blank=True, default='', verbose_name='Titulo del item ML')
    quantity = models.PositiveIntegerField(default=1, verbose_name='Cantidad')
    unit_price = models.DecimalField(max_digits=16, decimal_places=2, default=0, verbose_name='Precio unitario')
    resolved = models.BooleanField(default=False, verbose_name='Resuelto')
    suggested_modelo = models.ForeignKey(
        'produccion.Modelo', on_delete=models.SET_NULL, null=True, blank=True,
        verbose_name='Modelo sugerido',
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Creado')

    class Meta:
        verbose_name = 'Item ML pendiente de vinculo'
        verbose_name_plural = 'Items ML pendientes de vinculo'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.ml_item_title or self.ml_item_id} x{self.quantity} — ML Order #{self.ml_order_id}'


class MLOrderClaim(models.Model):
    """Reclamo de Mercado Libre vinculado a un Pedido local."""
    pedido = models.ForeignKey(
        Pedido, on_delete=models.CASCADE, related_name='ml_claims',
        verbose_name='Pedido',
    )
    ml_claim_id = models.CharField(max_length=64, db_index=True, verbose_name='ML Claim ID')
    ml_order_id = models.CharField(max_length=64, db_index=True, verbose_name='ML Order ID')
    claim_type = models.CharField(
        max_length=30, blank=True, default='',
        verbose_name='Tipo de reclamo',
        help_text='Tipo: cancel_order, return, exchange, complain.',
    )
    status = models.CharField(
        max_length=20, blank=True, default='open',
        verbose_name='Estado',
        choices=[
            ('open', 'Abierto'),
            ('under_review', 'En revisión'),
            ('resolved', 'Resuelto'),
            ('closed', 'Cerrado'),
        ],
        help_text='Estado del reclamo.',
    )
    raw_json = models.JSONField(default=dict, blank=True, verbose_name='Datos crudos')
    date_created = models.DateTimeField(null=True, blank=True, verbose_name='Fecha de creación en ML')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Importado en')
    synced_at = models.DateTimeField(auto_now=True, verbose_name='Última sincronización')

    class Meta:
        verbose_name = 'Reclamo Mercado Libre'
        verbose_name_plural = 'Reclamos Mercado Libre'
        ordering = ['-date_created']
        unique_together = [('ml_claim_id', 'ml_order_id')]

    def __str__(self):
        return f'Claim {self.ml_claim_id} ({self.claim_type}) — Pedido #{self.pedido_id}'


class MLOrderMessage(models.Model):
    """Mensajes de post-venta de Mercado Libre."""
    pedido = models.ForeignKey(
        Pedido, on_delete=models.CASCADE, related_name='ml_messages',
        verbose_name='Pedido',
    )
    ml_message_id = models.CharField(max_length=64, db_index=True, verbose_name='ML Message ID')
    ml_order_id = models.CharField(max_length=64, db_index=True, verbose_name='ML Order ID')
    sender_role = models.CharField(max_length=20, verbose_name='Rol del Remitente')  # buyer, seller, etc.
    sender_name = models.CharField(max_length=100, blank=True, default='', verbose_name='Nombre del Remitente')
    message_text = models.TextField(verbose_name='Texto del mensaje')
    is_unread = models.BooleanField(default=True, verbose_name='No leído')
    date_created = models.DateTimeField(null=True, blank=True, verbose_name='Fecha de creación en ML')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Mensaje Mercado Libre'
        verbose_name_plural = 'Mensajes Mercado Libre'
        ordering = ['-date_created']
        unique_together = [('ml_message_id', 'ml_order_id')]

    def __str__(self):
        return f'Mensaje {self.ml_message_id} de {self.sender_name or self.sender_role} — Pedido #{self.pedido_id}'


class MLQuestion(models.Model):
    """Preguntas de pre-venta de Mercado Libre."""
    ml_question_id = models.CharField(max_length=64, unique=True, verbose_name='ML Question ID')
    ml_item_id = models.CharField(max_length=64, db_index=True, verbose_name='ML Item ID')
    ml_item_title = models.CharField(max_length=255, blank=True, default='', verbose_name='Título de publicación')
    question_text = models.TextField(verbose_name='Texto de la pregunta')
    status = models.CharField(
        max_length=20, default='unanswered',
        choices=[
            ('unanswered', 'Sin responder'),
            ('answered', 'Respondida'),
            ('deleted', 'Eliminada'),
        ],
        verbose_name='Estado'
    )
    answer_text = models.TextField(blank=True, default='', verbose_name='Texto de la respuesta')
    date_created = models.DateTimeField(null=True, blank=True, verbose_name='Fecha de creación en ML')
    answered_at = models.DateTimeField(null=True, blank=True, verbose_name='Fecha de respuesta')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Pregunta Mercado Libre'
        verbose_name_plural = 'Preguntas Mercado Libre'
        ordering = ['-date_created']

    def __str__(self):
        return f'Pregunta {self.ml_question_id} sobre {self.ml_item_id}'
