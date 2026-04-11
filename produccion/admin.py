from django.contrib import admin
from .models import Taller, Modelo, UnidadFisica, Insumo, ModeloInsumo, TipoCambio, HistorialPrecioInsumo, PagoTaller


@admin.register(Taller)
class TallerAdmin(admin.ModelAdmin):
    list_display = ['nombre', 'tipo', 'contacto']
    list_filter = ['tipo']
    search_fields = ['nombre']


class ModeloInsumoInline(admin.TabularInline):
    model = ModeloInsumo
    extra = 1


@admin.register(Modelo)
class ModeloAdmin(admin.ModelAdmin):
    list_display = ['nombre', 'talle', 'color', 'genero', 'precio_lista']
    list_filter = ['nombre', 'talle', 'genero']
    search_fields = ['nombre', 'color']
    inlines = [ModeloInsumoInline]


@admin.register(Insumo)
class InsumoAdmin(admin.ModelAdmin):
    list_display = ['nombre', 'unidad_medida', 'moneda', 'costo_unitario', 'proveedor']
    list_filter = ['unidad_medida', 'moneda']
    search_fields = ['nombre', 'proveedor']


@admin.register(TipoCambio)
class TipoCambioAdmin(admin.ModelAdmin):
    list_display = ['fecha', 'dolar_oficial', 'dolar_blue', 'ipc_mensual', 'ipc_acumulado']
    list_filter = ['fecha']
    ordering = ['-fecha']


@admin.register(HistorialPrecioInsumo)
class HistorialPrecioInsumoAdmin(admin.ModelAdmin):
    list_display = ['insumo', 'fecha', 'moneda', 'costo_unitario', 'costo_ars', 'tipo_cambio_usado']
    list_filter = ['moneda', 'fecha']
    search_fields = ['insumo__nombre']


@admin.register(PagoTaller)
class PagoTallerAdmin(admin.ModelAdmin):
    list_display = ['id', 'taller', 'fecha', 'tipo', 'monto_total', 'registrado_por']
    list_filter = ['tipo', 'taller']
    search_fields = ['taller__nombre']
    filter_horizontal = ['unidades']


@admin.register(UnidadFisica)
class UnidadFisicaAdmin(admin.ModelAdmin):
    list_display = [
        'id', 'modelo', 'estado_produccion',
        'taller_corte', 'costo_corte_real',
        'taller_confeccion', 'costo_confeccion_real',
        'es_personalizada',
    ]
    list_select_related = ['modelo', 'taller_corte', 'taller_confeccion']
    list_filter = ['estado_produccion', 'es_personalizada']
    search_fields = ['modelo__nombre']
