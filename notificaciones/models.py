from django.db import models
from django.conf import settings


class Notificacion(models.Model):
    TIPOS = [
        ('STOCK_BAJO', 'Stock bajo'),
        ('RETRASO_PRODUCCION', 'Retraso en producción'),
        ('INFO', 'Información'),
        ('ALERTA', 'Alerta'),
        ('NUEVO_PEDIDO_ML', 'Nuevo pedido Mercado Libre'),
        ('NUEVO_PEDIDO_WOO', 'Nuevo pedido WooCommerce'),
        ('VENCIMIENTO_FISCAL', 'Vencimiento fiscal'),
        ('NUEVO_RECLAMO_ML', 'Nuevo reclamo Mercado Libre'),
        ('NUEVO_MENSAJE_ML', 'Nuevo mensaje Mercado Libre'),
    ]

    tipo = models.CharField(max_length=20, choices=TIPOS, default='INFO')
    titulo = models.CharField(max_length=200)
    mensaje = models.TextField()
    enlace = models.CharField(max_length=255, blank=True, help_text="URL relativa para ir al detalle")
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name='notificaciones', null=True, blank=True,
        help_text="Null = notificación global para todos"
    )
    leida = models.BooleanField(default=False, db_index=True)
    fecha = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-fecha']
        verbose_name = 'Notificación'
        verbose_name_plural = 'Notificaciones'

    def __str__(self):
        return f"[{self.get_tipo_display()}] {self.titulo}"

    @property
    def icono(self):
        return {
            'STOCK_BAJO': 'fa-box-open text-amber-500',
            'RETRASO_PRODUCCION': 'fa-clock text-red-500',
            'INFO': 'fa-info-circle text-blue-500',
            'ALERTA': 'fa-exclamation-triangle text-orange-500',
            'NUEVO_PEDIDO_ML': 'fa-store text-yellow-500',
            'NUEVO_PEDIDO_WOO': 'fa-shopping-cart text-purple-500',
            'VENCIMIENTO_FISCAL': 'fa-calendar-exclamation text-red-500',
            'NUEVO_RECLAMO_ML': 'fa-exclamation-circle text-red-600',
            'NUEVO_MENSAJE_ML': 'fa-comments text-blue-500',
        }.get(self.tipo, 'fa-bell text-slate-400')

    @property
    def badge_color(self):
        return {
            'STOCK_BAJO': 'bg-amber-100 text-amber-800',
            'RETRASO_PRODUCCION': 'bg-red-100 text-red-800',
            'INFO': 'bg-blue-100 text-blue-800',
            'ALERTA': 'bg-orange-100 text-orange-800',
            'NUEVO_PEDIDO_ML': 'bg-yellow-100 text-yellow-800',
            'NUEVO_PEDIDO_WOO': 'bg-purple-100 text-purple-800',
            'VENCIMIENTO_FISCAL': 'bg-red-100 text-red-800',
            'NUEVO_RECLAMO_ML': 'bg-red-100 text-red-800',
            'NUEVO_MENSAJE_ML': 'bg-blue-100 text-blue-800',
        }.get(self.tipo, 'bg-slate-100 text-slate-800')


class ConfiguracionAlerta(models.Model):
    """Umbrales para generación automática de alertas."""
    stock_minimo_por_modelo = models.PositiveIntegerField(
        default=3, verbose_name="Stock mínimo por modelo",
        help_text="Alerta cuando un modelo tiene menos unidades en STOCK que este valor"
    )
    dias_retraso_produccion = models.PositiveIntegerField(
        default=7, verbose_name="Días máximo en producción",
        help_text="Alerta cuando una unidad lleva más de estos días en CORTE o CONFECCIÓN"
    )

    class Meta:
        verbose_name = 'Configuración de alertas'
        verbose_name_plural = 'Configuración de alertas'

    def __str__(self):
        return f"Config: stock mín={self.stock_minimo_por_modelo}, retraso={self.dias_retraso_produccion}d"

    def save(self, *args, **kwargs):
        # Singleton pattern
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class PushSubscription(models.Model):
    """Browser push notification subscription for Web Push Protocol."""
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name='push_subscriptions'
    )
    endpoint = models.URLField(max_length=500)
    p256dh = models.TextField()
    auth = models.TextField()
    user_agent = models.CharField(max_length=255, blank=True, default='')
    creado = models.DateTimeField(auto_now_add=True)
    activo = models.BooleanField(default=True)

    class Meta:
        verbose_name = 'Suscripción Push'
        verbose_name_plural = 'Suscripciones Push'
        unique_together = ['usuario', 'endpoint']

    def __str__(self):
        return f"Push[{self.usuario}] {'activo' if self.activo else 'inactivo'}"
