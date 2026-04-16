from django.contrib import admin
from .models import Notificacion, ConfiguracionAlerta


@admin.register(Notificacion)
class NotificacionAdmin(admin.ModelAdmin):
    list_display = ['tipo', 'titulo', 'usuario', 'leida', 'fecha']
    list_filter = ['tipo', 'leida', 'fecha']
    search_fields = ['titulo', 'mensaje']
    readonly_fields = ['fecha']


@admin.register(ConfiguracionAlerta)
class ConfiguracionAlertaAdmin(admin.ModelAdmin):
    list_display = ['stock_minimo_por_modelo', 'dias_retraso_produccion']
