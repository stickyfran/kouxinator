from django.urls import path
from . import views

app_name = 'fiscal'

urlpatterns = [
    # Dashboard fiscal (Fase 5)
    path('', views.dashboard, name='dashboard'),
    path('calendario/', views.calendario_fiscal, name='calendario_fiscal'),
    path('manual/', views.manual_fiscal, name='manual_fiscal'),

    # Configuración
    path('configuracion/', views.configuracion, name='configuracion'),
    path('test-conexion/', views.test_conexion_arca, name='test_conexion_arca'),

    # Comprobantes de Venta
    path('comprobantes-venta/', views.comprobantes_venta, name='comprobantes_venta'),
    path('comprobantes-venta/importar/', views.importar_comprobantes_venta, name='importar_comprobantes_venta'),
    path('comprobantes-venta/<int:pk>/imprimir/', views.imprimir_factura, name='imprimir_factura'),
    path('comprobantes-venta/<int:pk>/pdf/', views.descargar_pdf_factura, name='descargar_pdf_factura'),
    path('comprobantes-venta/<int:pk>/nota-credito/', views.nota_credito_form, name='nota_credito_form'),
    path('comprobantes-venta/<int:pk>/nota-credito/emitir/', views.nota_credito_emitir, name='nota_credito_emitir'),


    # Comprobantes de Compra
    path('comprobantes-compra/', views.comprobantes_compra, name='comprobantes_compra'),
    path('comprobantes-compra/crear/', views.comprobante_compra_crear, name='comprobante_compra_crear'),
    path('comprobantes-compra/<int:pk>/editar/', views.comprobante_compra_editar, name='comprobante_compra_editar'),
    path('comprobantes-compra/<int:pk>/eliminar/', views.comprobante_compra_eliminar, name='comprobante_compra_eliminar'),

    # Retenciones Sufridas
    path('retenciones/', views.retenciones, name='retenciones'),
    path('retenciones/crear/', views.retencion_crear, name='retencion_crear'),
    path('retenciones/<int:pk>/editar/', views.retencion_editar, name='retencion_editar'),
    path('retenciones/<int:pk>/eliminar/', views.retencion_eliminar, name='retencion_eliminar'),

    # Catálogos
    path('alicuotas/', views.alicuotas, name='alicuotas'),
    path('jurisdicciones/', views.jurisdicciones, name='jurisdicciones'),

    # Facturar Pedido
    path('facturar/<int:pedido_pk>/', views.facturar_pedido_form, name='facturar_pedido_form'),
    path('facturar/<int:pedido_pk>/emitir/', views.facturar_pedido_view, name='facturar_pedido'),

    # Facturación Manual (sin pedido)
    path('facturar-manual/', views.facturar_manual_form, name='facturar_manual_form'),
    path('facturar-manual/emitir/', views.facturar_manual_emitir, name='facturar_manual_emitir'),

    # Libro IVA Digital (Fase 2)
    path('libro-iva/', views.libro_iva, name='libro_iva'),

    # SIFERE / Convenio Multilateral (Fase 3)
    path('sifere/', views.sifere, name='sifere'),

    # Importar Retenciones (Fase 4)
    path('importar-retenciones/', views.importar_retenciones, name='importar_retenciones'),

    # Escalas y Topes Monotributo
    path('topes-monotributo/', views.topes_monotributo, name='topes_monotributo'),

    # Conciliación automática (Fase 4)
    path('conciliar/', views.conciliar_retenciones_view, name='conciliar_retenciones'),
    path('marcar-aplicadas/', views.marcar_aplicadas_view, name='marcar_aplicadas'),
]
