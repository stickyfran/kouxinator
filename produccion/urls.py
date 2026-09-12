from django.urls import path
from . import views
from ventas import ml_publication_views

app_name = 'produccion'

urlpatterns = [
    path('', views.dashboard, name='dashboard'),

    # Talleres
    path('talleres/', views.taller_list, name='taller_list'),
    path('talleres/configuracion/', views.taller_config, name='taller_config'),
    path('talleres/<int:pk>/', views.taller_detail, name='taller_detail'),
    path('talleres/nuevo/', views.taller_create, name='taller_create'),
    path('talleres/<int:pk>/editar/', views.taller_edit, name='taller_edit'),
    path('talleres/<int:pk>/eliminar/', views.taller_delete, name='taller_delete'),
    path('talleres/exportar/', views.taller_export, name='taller_export'),
    path('pagos/<int:pago_pk>/comprobante/', views.pago_comprobante, name='pago_comprobante'),
    path('talleres/pago/<int:pk>/eliminar/', views.pago_taller_delete, name='pago_taller_delete'),
    path('talleres/<int:pk>/remitos/nuevo/', views.taller_remito_create, name='taller_remito_create'),
    path('talleres/remitos/<int:pk>/ver/', views.taller_remito_ver, name='taller_remito_ver'),
    path('talleres/remitos/<int:pk>/snippet/', views.taller_remito_snippet, name='taller_remito_snippet'),
    path('talleres/remitos/<int:pk>/editar/', views.taller_remito_edit, name='taller_remito_edit'),
    path('talleres/remitos/<int:pk>/eliminar/', views.taller_remito_delete, name='taller_remito_delete'),
    path('unidades/<int:pk>/imprimir-corte/', views.imprimir_corte, name='imprimir_corte'),
    path('etiqueta-custom/', views.etiqueta_custom, name='etiqueta_custom'),

    # Depósitos
    path('depositos/', views.deposito_list, name='deposito_list'),
    path('depositos/nuevo/', views.deposito_create, name='deposito_create'),
    path('depositos/<int:pk>/', views.deposito_detail, name='deposito_detail'),
    path('depositos/<int:pk>/editar/', views.deposito_edit, name='deposito_edit'),
    path('depositos/<int:pk>/eliminar/', views.deposito_delete, name='deposito_delete'),
    path('transferencias/a-deposito/', views.transferir_a_deposito, name='transferir_a_deposito'),
    path('transferencias/<int:pk>/del-deposito/', views.transferir_del_deposito, name='transferir_del_deposito'),
    path('transferencias/<int:pk>/vender-desde-deposito/', views.vender_desde_deposito, name='vender_desde_deposito'),

    # Modelos
    path('modelos/', views.modelo_list, name='modelo_list'),
    path('modelos/nuevo/', views.modelo_create, name='modelo_create'),
    path('modelos/<str:nombre>/unidades/', views.modelo_unidades, name='modelo_unidades'),
    path('modelos/<int:pk>/editar/', views.modelo_edit, name='modelo_edit'),
    path('modelos/<int:pk>/agregar-color/', views.modelo_add_color, name='modelo_add_color'),
    path('modelos/<int:pk>/duplicar/', views.modelo_duplicate, name='modelo_duplicate'),
    path('modelos/<int:pk>/eliminar/', views.modelo_delete, name='modelo_delete'),
    path('modelos/<int:pk>/quick-add/', views.modelo_quick_add, name='modelo_quick_add'),
    path('modelos/quick-add-talle/', views.modelo_quick_add_talle, name='modelo_quick_add_talle'),
    path('modelos/<int:pk>/insumos-json/', views.modelo_insumos_json, name='modelo_insumos_json'),
    path('modelos/<int:pk>/woocommerce/push/', views.modelo_push_woocommerce, name='modelo_push_woocommerce'),
    path('modelos/<int:pk>/mercadolibre/push/', ml_publication_views.modelo_push_mercadolibre, name='modelo_push_mercadolibre'),
    path('modelos/exportar/', views.modelo_export, name='modelo_export'),

    # Insumos
    path('insumos/', views.insumo_list, name='insumo_list'),
    path('insumos/nuevo/', views.insumo_create, name='insumo_create'),
    path('insumos/<int:pk>/editar/', views.insumo_edit, name='insumo_edit'),
    path('insumos/<int:pk>/eliminar/', views.insumo_delete, name='insumo_delete'),
    path('insumos/exportar/', views.insumo_export, name='insumo_export'),
    path('insumos/importar/', views.insumo_import, name='insumo_import'),

    # Stock de Insumos
    path('insumos/stock/', views.insumo_stock, name='insumo_stock'),
    path('insumos/stock/movimiento/', views.movimiento_insumo_crear, name='movimiento_insumo_crear'),
    path('insumos/<int:pk>/movimientos/', views.movimiento_insumo_historial, name='movimiento_insumo_historial'),

    # Tipo de Cambio / Indicadores
    path('tipo-cambio/', views.tipo_cambio_list, name='tipo_cambio_list'),
    path('tipo-cambio/nuevo/', views.tipo_cambio_create, name='tipo_cambio_create'),
    path('tipo-cambio/<int:pk>/editar/', views.tipo_cambio_edit, name='tipo_cambio_edit'),
    path('tipo-cambio/<int:pk>/eliminar/', views.tipo_cambio_delete, name='tipo_cambio_delete'),

    # Unidades Físicas
    path('unidades/', views.unidad_list, name='unidad_list'),
    path('unidades/nueva/', views.unidad_create, name='unidad_create'),
    path('unidades/lote/', views.unidad_bulk_create, name='unidad_bulk_create'),
    path('unidades/<int:pk>/quick-stock/', views.unidad_quick_stock_add, name='unidad_quick_stock_add'),
    path('unidades/<int:pk>/quick-stock-remove/', views.unidad_quick_stock_remove, name='unidad_quick_stock_remove'),
    path('unidades/<int:pk>/editar/', views.unidad_edit, name='unidad_edit'),
    path('unidades/<int:pk>/eliminar/', views.unidad_delete, name='unidad_delete'),
    path('unidades/exportar/', views.unidad_export, name='unidad_export'),

    # Pipeline y flujo de producción
    path('pipeline/', views.pipeline, name='pipeline'),
    path('unidades/<int:pk>/avanzar/', views.avanzar_estado, name='avanzar_estado'),
    path('unidades/avanzar-lote/', views.avanzar_estado_bulk, name='avanzar_estado_bulk'),

    # Pedidos rápidos
    path('enviar-a-corte/', views.enviar_a_corte, name='enviar_a_corte'),
    path('enviar-a-confeccion/', views.enviar_a_confeccion, name='enviar_a_confeccion'),

    # Papelera & Historial
    path('papelera/', views.papelera, name='papelera'),
    path('restaurar/<str:modelo_nombre>/<int:pk>/', views.restore_item, name='restore_item'),
    path('historial/<str:modelo_nombre>/<int:pk>/', views.object_history, name='object_history'),

    # Proveedores
    path('proveedores/', views.proveedor_list, name='proveedor_list'),
    path('proveedores/nuevo/', views.proveedor_create, name='proveedor_create'),
    path('proveedores/<int:pk>/', views.proveedor_detail, name='proveedor_detail'),
    path('proveedores/<int:pk>/editar/', views.proveedor_edit, name='proveedor_edit'),
    path('proveedores/<int:pk>/eliminar/', views.proveedor_delete, name='proveedor_delete'),
    path('proveedores/<int:pk>/compra/', views.compra_proveedor_create, name='compra_proveedor_create'),
    path('proveedores/<int:pk>/pago/', views.pago_proveedor_add, name='pago_proveedor_add'),
    path('proveedores/pago/<int:pk>/eliminar/', views.pago_proveedor_delete, name='pago_proveedor_delete'),
    path('proveedores/compra/<int:pk>/anular/', views.compra_proveedor_delete, name='compra_proveedor_delete'),
    path('proveedores/compra/<int:pk>/ver/', views.compra_proveedor_ver, name='compra_proveedor_ver'),

    # Costos Fijos
    path('costos-fijos/nuevo/', views.costo_fijo_create, name='costo_fijo_create'),
    path('costos-fijos/<int:pk>/editar/', views.costo_fijo_edit, name='costo_fijo_edit'),
    path('costos-fijos/<int:pk>/eliminar/', views.costo_fijo_delete, name='costo_fijo_delete'),
    path('costos-fijos/<int:pk>/fetch-ai/', views.costo_fijo_fetch_ai, name='costo_fijo_fetch_ai'),

    # Ajustes
    path('ajustes/', views.ajustes, name='ajustes'),
    path('ajustes/push-wp-plugin/', views.push_wp_plugin_view, name='push_wp_plugin'),
    path('ajustes/push-prontera-plugin/', views.push_prontera_plugin_view, name='push_prontera_plugin'),
    path('ajustes/push-wp-theme/', views.push_wp_theme_view, name='push_wp_theme'),
    path('ajustes/costos-masivos/', views.costos_masivos, name='costos_masivos'),
    path('ajustes/edicion-masiva-precios/', views.edicion_masiva_precios, name='edicion_masiva_precios'),
    path('ajustes/edicion-masiva-precios/woo-push/', views.edicion_masiva_woo_push, name='edicion_masiva_woo_push'),
    path('ajustes/edicion-masiva-precios/ml-push/', ml_publication_views.edicion_masiva_ml_push, name='edicion_masiva_ml_push'),
    path('ajustes/edicion-masiva-precios/set-categoria/', views.set_categoria_precio, name='set_categoria_precio'),
    path('ajustes/edicion-masiva-precios/set-woocommerce-product-id/', views.set_woocommerce_product_id, name='set_woocommerce_product_id'),
    path('ajustes/edicion-masiva-precios/margen-objetivo/', views.margen_objetivo_update, name='margen_objetivo_update'),
    path('ajustes/edicion-masiva-precios/aplicar-precio-sugerido/', views.aplicar_precio_sugerido, name='aplicar_precio_sugerido'),
    path('ajustes/canales-metodos/', views.canales_metodos, name='canales_metodos'),
    path('ajustes/canales-metodos/esquema-ajuste/', views.esquema_ajuste_update, name='esquema_ajuste_update'),
    path('ajustes/canales-metodos/sincronizar-precios/', views.sincronizar_precios_esquema, name='sincronizar_precios_esquema'),
    path('ajustes/canales-metodos/sincronizar-todos/', views.sincronizar_todos_precios_esquema, name='sincronizar_todos_precios_esquema'),
    path('ajustes/canales-metodos/default-metodo/', views.canal_default_metodo_update, name='canal_default_metodo_update'),
    path('ajustes/canales-metodos/canal-color/', views.canal_color_update, name='canal_color_update'),
    path('ajustes/canales-metodos/anular/', views.esquema_anular_toggle, name='esquema_anular_toggle'),
    path('ajustes/categorias-precio/', views.categorias_precio, name='categorias_precio'),

    # Google Sheets Export
    path('gsheets/configurar/', views.gsheets_config, name='gsheets_config'),
    path('gsheets/exportar/', views.gsheets_exportar, name='gsheets_exportar'),
]
