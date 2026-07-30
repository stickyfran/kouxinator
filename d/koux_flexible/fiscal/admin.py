from django.contrib import admin
from simple_history.admin import SimpleHistoryAdmin

from .models import (
    ConfiguracionFiscal,
    AlicuotaIVA,
    Jurisdiccion,
    ComprobanteVenta,
    ComprobanteCompra,
    RetencionSufrida,
    TopeMonotributo,
)


# ═══════════════════════════════════════════════════════════════
# Configuración Fiscal (Singleton)
# ═══════════════════════════════════════════════════════════════

@admin.register(ConfiguracionFiscal)
class ConfiguracionFiscalAdmin(SimpleHistoryAdmin):
    list_display = ('razon_social', 'cuit', 'condicion_iva', 'es_monotributo', 'homologacion')
    fieldsets = (
        ('Datos del contribuyente', {
            'fields': ('cuit', 'razon_social', 'domicilio_fiscal', 'inicio_actividades', 'condicion_iva'),
        }),
        ('Certificados ARCA', {
            'fields': ('cert_pem', 'key_pem', 'homologacion', 'punto_venta_default'),
            'classes': ('collapse',),
        }),
        ('Convenio Multilateral', {
            'fields': ('nro_inscripcion_cm', 'coeficiente_unificado'),
            'classes': ('collapse',),
        }),
        ('Monotributo', {
            'fields': ('es_monotributo', 'categoria_monotributo'),
            'classes': ('collapse',),
        }),
    )

    def has_add_permission(self, request):
        # Solo permitir una fila (singleton)
        return not ConfiguracionFiscal.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


# ═══════════════════════════════════════════════════════════════
# Catálogos
# ═══════════════════════════════════════════════════════════════

@admin.register(AlicuotaIVA)
class AlicuotaIVAAdmin(admin.ModelAdmin):
    list_display = ('descripcion', 'codigo_arca', 'porcentaje', 'vigente')
    list_filter = ('vigente',)
    ordering = ('porcentaje',)


@admin.register(Jurisdiccion)
class JurisdiccionAdmin(admin.ModelAdmin):
    list_display = ('codigo', 'nombre', 'alicuota_iibb', 'activa', 'nro_inscripcion')
    list_filter = ('activa',)
    list_editable = ('activa', 'alicuota_iibb', 'nro_inscripcion')
    ordering = ('codigo',)
    search_fields = ('nombre',)


# ═══════════════════════════════════════════════════════════════
# Comprobantes de Venta
# ═══════════════════════════════════════════════════════════════

@admin.register(ComprobanteVenta)
class ComprobanteVentaAdmin(SimpleHistoryAdmin):
    list_display = (
        '__str__', 'fecha_emision', 'razon_social_receptor',
        'total', 'resultado', 'cae', 'anulado',
    )
    list_filter = ('tipo', 'resultado', 'anulado', 'fecha_emision')
    search_fields = ('nro_doc_receptor', 'razon_social_receptor', 'cae')
    date_hierarchy = 'fecha_emision'
    readonly_fields = ('cae', 'cae_vto', 'resultado', 'obs_arca', 'response_raw', 'created_at', 'created_by')
    raw_id_fields = ('pedido',)
    fieldsets = (
        ('Comprobante', {
            'fields': ('tipo', 'punto_venta', 'numero', 'fecha_emision', 'fecha_vto_pago', 'pedido'),
        }),
        ('Receptor', {
            'fields': ('tipo_doc_receptor', 'nro_doc_receptor', 'razon_social_receptor', 'condicion_iva_receptor'),
        }),
        ('Importes', {
            'fields': (
                'neto_gravado', 'neto_no_gravado', 'exento',
                'iva_27', 'iva_21', 'iva_105', 'iva_5', 'iva_25',
                'percepciones_iva', 'percepciones_iibb', 'percepciones_municipales',
                'imp_internos', 'total',
            ),
        }),
        ('ARCA', {
            'fields': ('cae', 'cae_vto', 'resultado', 'obs_arca', 'response_raw'),
            'classes': ('collapse',),
        }),
        ('Control', {
            'fields': ('jurisdiccion', 'anulado', 'created_at', 'created_by'),
        }),
    )


# ═══════════════════════════════════════════════════════════════
# Comprobantes de Compra
# ═══════════════════════════════════════════════════════════════

@admin.register(ComprobanteCompra)
class ComprobanteCompraAdmin(SimpleHistoryAdmin):
    list_display = (
        '__str__', 'fecha_emision', 'cuit_emisor',
        'total', 'credito_fiscal_computable',
    )
    list_filter = ('condicion_iva_emisor', 'credito_fiscal_computable', 'fecha_emision')
    search_fields = ('cuit_emisor', 'razon_social_emisor')
    date_hierarchy = 'fecha_emision'
    readonly_fields = ('created_at', 'created_by')
    fieldsets = (
        ('Comprobante', {
            'fields': ('tipo', 'punto_venta', 'numero', 'fecha_emision', 'fecha_contable'),
        }),
        ('Emisor (proveedor)', {
            'fields': ('cuit_emisor', 'razon_social_emisor', 'condicion_iva_emisor'),
        }),
        ('Importes', {
            'fields': (
                'neto_gravado', 'neto_no_gravado', 'exento',
                'iva_27', 'iva_21', 'iva_105', 'iva_5', 'iva_25',
                'percepciones_iva', 'percepciones_iibb',
                'retenciones_iva', 'retenciones_iibb', 'retenciones_ganancias',
                'total',
            ),
        }),
        ('Fiscal', {
            'fields': ('credito_fiscal_computable', 'notas'),
        }),
        ('Control', {
            'fields': ('created_at', 'created_by'),
        }),
    )


# ═══════════════════════════════════════════════════════════════
# Retenciones Sufridas
# ═══════════════════════════════════════════════════════════════

@admin.register(RetencionSufrida)
class RetencionSufridaAdmin(SimpleHistoryAdmin):
    list_display = (
        'fecha', 'tipo_operacion', 'tipo_impuesto',
        'cuit_agente', 'monto', 'origen', 'aplicada_ddjj',
    )
    list_filter = ('tipo_impuesto', 'tipo_operacion', 'origen', 'aplicada_ddjj')
    search_fields = ('cuit_agente', 'razon_social_agente')
    date_hierarchy = 'fecha'
    readonly_fields = ('created_at',)
    raw_id_fields = ('comprobante_compra',)


# ═══════════════════════════════════════════════════════════════
# Topes Monotributo
# ═══════════════════════════════════════════════════════════════

@admin.register(TopeMonotributo)
class TopeMonotributoAdmin(admin.ModelAdmin):
    list_display = ('categoria', 'tope_anual_bienes', 'tope_anual_servicios', 'vigente_desde', 'vigente_hasta')
    list_filter = ('vigente_desde',)
    ordering = ('categoria', '-vigente_desde')
