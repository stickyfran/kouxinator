from django.contrib import admin
from .models import (
    CanalVenta,
    EstadoPedido,
    Pedido,
    DetallePedido,
    Cliente,
    MetodoPago,
    EsquemaPrecioCanal,
    PagoPedido,
    RemitoMayorista,
    DetalleRemito,
    PedidoExternoVinculo,
    ModeloMercadoLibre,
    MercadoLibreToken,
)


@admin.register(Cliente)
class ClienteAdmin(admin.ModelAdmin):
    list_display = ['nombre', 'telefono', 'email', 'fecha_creacion']
    search_fields = ['nombre', 'telefono', 'email']


@admin.register(MetodoPago)
class MetodoPagoAdmin(admin.ModelAdmin):
    list_display = ['nombre', 'activo']
    list_filter = ['activo']


@admin.register(CanalVenta)
class CanalVentaAdmin(admin.ModelAdmin):
    list_display = ['nombre']


class EsquemaPrecioCanalInline(admin.TabularInline):
    model = EsquemaPrecioCanal
    extra = 1


@admin.register(EstadoPedido)
class EstadoPedidoAdmin(admin.ModelAdmin):
    list_display = ['nombre']


class DetallePedidoInline(admin.TabularInline):
    model = DetallePedido
    extra = 1


@admin.register(Pedido)
class PedidoAdmin(admin.ModelAdmin):
    list_display = ['id', 'canal', 'estado_logistico', 'cliente', 'monto_total', 'fecha_creacion']
    list_select_related = ['canal', 'estado_logistico', 'cliente']
    list_filter = ['canal', 'estado_logistico']
    search_fields = ['notas', 'cliente__nombre']
    inlines = [DetallePedidoInline]


@admin.register(DetallePedido)
class DetallePedidoAdmin(admin.ModelAdmin):
    list_display = ['pedido', 'unidad_fisica', 'precio_final_cobrado', 'estado_previo']


class DetalleRemitoInline(admin.TabularInline):
    model = DetalleRemito
    extra = 0


@admin.register(RemitoMayorista)
class RemitoMayoristaAdmin(admin.ModelAdmin):
    list_display = ['pk', 'cliente', 'fecha', 'monto_pago', 'metodo_pago']
    list_filter = ['cliente']
    inlines = [DetalleRemitoInline]


@admin.register(PedidoExternoVinculo)
class PedidoExternoVinculoAdmin(admin.ModelAdmin):
    list_display = ['source', 'external_id', 'pedido', 'created_at']
    list_filter = ['source']
    search_fields = ['external_id', 'pedido__pk']


@admin.register(ModeloMercadoLibre)
class ModeloMercadoLibreAdmin(admin.ModelAdmin):
    list_display = ['ml_item_id', 'modelo', 'notas']
    search_fields = ['ml_item_id', 'modelo__nombre']
    autocomplete_fields = ['modelo']


@admin.register(MercadoLibreToken)
class MercadoLibreTokenAdmin(admin.ModelAdmin):
    list_display = ['pk', 'seller_id', 'expires_at', 'updated_at']
    readonly_fields = ['updated_at']
