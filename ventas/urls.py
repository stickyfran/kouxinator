from django.urls import path
from . import views, import_views, ml_publication_views

app_name = 'ventas'

urlpatterns = [
    path('', views.dashboard, name='dashboard'),

    # Clientes
    path('clientes/', views.cliente_list, name='cliente_list'),
    path('clientes/nuevo/', views.cliente_create, name='cliente_create'),
    path('clientes/<int:pk>/', views.cliente_detail, name='cliente_detail'),
    path('clientes/<int:pk>/editar/', views.cliente_edit, name='cliente_edit'),
    path('clientes/<int:pk>/eliminar/', views.cliente_delete, name='cliente_delete'),
    path('clientes/exportar/', views.cliente_export, name='cliente_export'),

    # Canales de Venta
    path('canales/', views.canal_list, name='canal_list'),
    path('canales/nuevo/', views.canal_create, name='canal_create'),
    path('canales/<int:pk>/editar/', views.canal_edit, name='canal_edit'),
    path('canales/<int:pk>/eliminar/', views.canal_delete, name='canal_delete'),

    # Métodos de Pago
    path('metodos-pago/', views.metodo_pago_list, name='metodo_pago_list'),
    path('metodos-pago/nuevo/', views.metodo_pago_create, name='metodo_pago_create'),
    path('metodos-pago/<int:pk>/editar/', views.metodo_pago_edit, name='metodo_pago_edit'),
    path('metodos-pago/<int:pk>/eliminar/', views.metodo_pago_delete, name='metodo_pago_delete'),

    # Estados de Pedido
    path('estados/', views.estado_list, name='estado_list'),
    path('estados/nuevo/', views.estado_create, name='estado_create'),
    path('estados/<int:pk>/editar/', views.estado_edit, name='estado_edit'),
    path('estados/<int:pk>/eliminar/', views.estado_delete, name='estado_delete'),

    # Pedidos
    path('pedidos/', views.pedido_list, name='pedido_list'),
    path('pedidos/nuevo/', views.pedido_create, name='pedido_create'),
    path('pedidos/<int:pk>/', views.pedido_detail, name='pedido_detail'),
    path('pedidos/<int:pk>/undo/', views.pedido_undo, name='pedido_undo'),
    path('pedidos/<int:pk>/agregar-item/', views.agregar_item_pedido, name='agregar_item_pedido'),
    path('pedidos/<int:pk>/remito/', views.pedido_remito, name='pedido_remito'),
    path('pedidos/<int:pk>/entregar/', views.pedido_marcar_entregado, name='pedido_marcar_entregado'),
    path('pedidos/<int:pk>/editar/', views.pedido_edit, name='pedido_edit'),
    path('pedidos/<int:pk>/eliminar/', views.pedido_delete, name='pedido_delete'),
    path('pedidos/<int:pk>/restaurar/', views.pedido_restore, name='pedido_restore'),
    path('pedidos/<int:pk>/imagenes/', views.pedido_imagenes_upload, name='pedido_imagenes_upload'),
    path('pedidos/<int:pk>/etiqueta-ml/', views.descargar_etiqueta_ml, name='descargar_etiqueta_ml'),
    path('imagenes/<int:pk>/eliminar/', views.imagen_pedido_delete, name='imagen_pedido_delete'),
    path('pedidos/exportar/', views.pedido_export, name='pedido_export'),

    # Detalles
    path('detalles/<int:pk>/eliminar/', views.detalle_delete, name='detalle_delete'),
    path('detalles/<int:pk>/costos/', views.detalle_costos_update, name='detalle_costos_update'),
    path('detalles/<int:pk>/precio/', views.detalle_precio_update, name='detalle_precio_update'),
    path('detalles/<int:pk>/arreglo/', views.detalle_arreglo, name='detalle_arreglo'),
    path('detalles/<int:pk>/reasignar-taller-arreglo/', views.detalle_reasignar_taller_arreglo, name='detalle_reasignar_taller_arreglo'),
    path('pedidos/<int:pk>/convertir-a-arreglo/', views.pedido_convertir_arreglo, name='pedido_convertir_arreglo'),
    path('detalles/<int:pk>/enviar-a-corte/', views.detalle_enviar_a_corte, name='detalle_enviar_a_corte'),

    # Historial de Unidad Física
    path('unidades/<int:pk>/historial/', views.unidad_historial, name='unidad_historial'),

    # Pagos de Pedido
    path('pedidos/<int:pedido_pk>/pagos/agregar/', views.pago_pedido_add, name='pago_pedido_add'),
    path('pagos/<int:pk>/eliminar/', views.pago_pedido_delete, name='pago_pedido_delete'),

    # Venta Rápida
    path('venta-rapida/', views.venta_rapida, name='venta_rapida'),
    path('venta-rapida/<int:modelo_pk>/', views.venta_rapida, name='venta_rapida_modelo'),

    # API: conteo de pedidos WooCommerce sin procesar (ligero, cacheado)
    path('api/woo-pending-count/', import_views.woo_pending_count_api, name='woo_pending_count_api'),
    # API: conteo de items pendientes / reclamos abiertos de ML (local, cacheado)
    path('api/ml-pending-count/', import_views.ml_pending_count_api, name='ml_pending_count_api'),
    # PWA API: stock summary (para cache offline SW)
    path('api/stock-summary/', views.api_stock_summary, name='api_stock_summary'),
    # PWA API: recent orders (para cache offline SW)
    path('api/recent-orders/', views.api_recent_orders, name='api_recent_orders'),
    # PWA API: offline venta rápida batch (desde background sync SW)
    path('api/offline-sale/', views.api_offline_sale, name='api_offline_sale'),

    # Importaciones (WooCommerce / Mercado Libre)
    # NOTA: solo se exponen flujos de prefill (cargar datos en Venta rápida).
    # No hay creación automática de Pedido — el usuario decide manualmente
    # stock vs. "A producir" como en cualquier otra venta.
    path('importaciones/', import_views.importaciones_hub, name='importaciones_hub'),
    path('importaciones/woocommerce/', import_views.woocommerce_orders_list, name='woocommerce_orders'),
    path('importaciones/woocommerce/bulk/', import_views.woocommerce_bulk_action, name='woocommerce_bulk_action'),
    path(
        'importaciones/woocommerce/pending-items/',
        import_views.woocommerce_pending_items,
        name='woocommerce_pending_items',
    ),
    path(
        'importaciones/woocommerce/<int:order_id>/prefill/',
        import_views.woocommerce_order_prefill,
        name='woocommerce_order_prefill',
    ),
    path(
        'importaciones/mercadolibre/<int:order_id>/prefill/',
        import_views.mercadolibre_order_prefill,
        name='mercadolibre_order_prefill',
    ),
    path(
        'importaciones/mercadolibre/<str:ml_order_id>/etiqueta/',
        import_views.mercadolibre_order_label,
        name='mercadolibre_order_label',
    ),
    path('importaciones/mercadolibre/', import_views.mercadolibre_orders_list, name='mercadolibre_orders'),
    path('importaciones/mercadolibre/bulk/', import_views.mercadolibre_bulk_action, name='mercadolibre_bulk_action'),
    path('importaciones/mercadolibre/reclamos/', import_views.mercadolibre_claims_list, name='mercadolibre_claims'),
    path(
        'importaciones/mercadolibre/pending-items/',
        import_views.mercadolibre_pending_items,
        name='mercadolibre_pending_items',
    ),
    path(
        'importaciones/mercadolibre/retry/',
        import_views.mercadolibre_retry_import,
        name='mercadolibre_retry_import',
    ),
    path(
        'importaciones/mercadolibre/reply-message/',
        import_views.mercadolibre_reply_message,
        name='mercadolibre_reply_message',
    ),
    path(
        'importaciones/mercadolibre/questions/',
        import_views.mercadolibre_questions,
        name='mercadolibre_questions',
    ),
    path(
        'importaciones/mercadolibre/questions/reply/',
        import_views.mercadolibre_reply_question,
        name='mercadolibre_reply_question',
    ),
    path(
        'importaciones/mercadolibre/messages/<str:ml_order_id>/',
        import_views.mercadolibre_order_messages,
        name='mercadolibre_order_messages',
    ),

    # ML Publicaciones (edición y gestión)
    path(
        'importaciones/mercadolibre/publicaciones/',
        ml_publication_views.ml_publications_list,
        name='ml_publications_list',
    ),
    path(
        'importaciones/mercadolibre/publicaciones/<str:ml_item_id>/editar/',
        ml_publication_views.ml_publication_edit,
        name='ml_publication_edit',
    ),
    path(
        'importaciones/mercadolibre/publicaciones/update-title/',
        ml_publication_views.ajax_ml_update_title,
        name='ajax_ml_update_title',
    ),
    path(
        'importaciones/mercadolibre/publicaciones/update-price/',
        ml_publication_views.ajax_ml_update_price,
        name='ajax_ml_update_price',
    ),
    path(
        'importaciones/mercadolibre/publicaciones/update-description/',
        ml_publication_views.ajax_ml_update_description,
        name='ajax_ml_update_description',
    ),
    path(
        'importaciones/mercadolibre/publicaciones/update-stock/',
        ml_publication_views.ajax_ml_update_stock,
        name='ajax_ml_update_stock',
    ),
    path(
        'importaciones/mercadolibre/publicaciones/update-status/',
        ml_publication_views.ajax_ml_update_status,
        name='ajax_ml_update_status',
    ),
    path(
        'importaciones/mercadolibre/publicaciones/update-images/',
        ml_publication_views.ajax_ml_update_images,
        name='ajax_ml_update_images',
    ),
    path(
        'importaciones/mercadolibre/publicaciones/upload-image/',
        ml_publication_views.ajax_ml_upload_image,
        name='ajax_ml_upload_image',
    ),
    path(
        'importaciones/mercadolibre/publicaciones/delete-image/',
        ml_publication_views.ajax_ml_delete_image,
        name='ajax_ml_delete_image',
    ),
    path(
        'importaciones/mercadolibre/publicaciones/update-variation/',
        ml_publication_views.ajax_ml_update_variation,
        name='ajax_ml_update_variation',
    ),
    path(
        'importaciones/mercadolibre/publicaciones/link-modelo/',
        ml_publication_views.ajax_ml_link_modelo,
        name='ajax_ml_link_modelo',
    ),

    # Pedidos en Producción
    path('pedidos-produccion/', views.pedidos_produccion, name='pedidos_produccion'),

    # Remitos Mayorista
    path('clientes/<int:cliente_pk>/remito/nuevo/', views.remito_mayorista_crear, name='remito_mayorista_crear'),
    path('remitos/<int:pk>/', views.remito_mayorista_ver, name='remito_mayorista_ver'),
    path('remitos/<int:pk>/anular/', views.remito_mayorista_anular, name='remito_mayorista_anular'),

    # Envíos
    path('envios/', views.envio_panel, name='envio_panel'),
    path('envios/costos/', views.costos_envio, name='costos_envio'),
    path('pedidos/<int:pk>/envio/avanzar/', views.envio_avanzar, name='envio_avanzar'),
    path(
        'envios/movimientos/<int:mov_pk>/correo-refresh/',
        views.movimiento_correo_refresh,
        name='movimiento_correo_refresh',
    ),
    path(
        'pedidos/<int:pk>/correo-refresh-all/',
        views.pedido_correo_refresh_all,
        name='pedido_correo_refresh_all',
    ),
    path(
        'pedidos/<int:pk>/correo-generar-etiqueta/',
        views.pedido_generar_etiqueta_correo,
        name='pedido_generar_etiqueta_correo',
    ),

    # Reportes
    path('reportes/', views.reportes_mensuales, name='reportes_mensuales'),

    # Papelera & Historial
    path('papelera/', views.papelera, name='papelera'),
    path('restaurar/<str:modelo_nombre>/<int:pk>/', views.restore_item, name='restore_item'),
    path('historial/<str:modelo_nombre>/<int:pk>/', views.object_history, name='object_history'),
]
