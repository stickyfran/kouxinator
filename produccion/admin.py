from django.contrib import admin
from django.contrib import messages
from .models import Taller, Modelo, UnidadFisica, Insumo, ModeloInsumo, TipoCambio, HistorialPrecioInsumo, PagoTaller
from integrations.woocommerce_push import WooPushError, run_tarjeta_push_for_queryset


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
    list_display = ['nombre', 'talle', 'color', 'genero', 'precio_lista', 'woocommerce_product_id', 'woocommerce_sku']
    list_filter = ['nombre', 'talle', 'genero']
    search_fields = ['nombre', 'color']
    inlines = [ModeloInsumoInline]
    actions = ['push_woocommerce_tarjeta_price', 'push_woocommerce_tarjeta_price_dry_run', 'push_woocommerce_tarjeta_price_all']

    def _push_queryset(self, request, queryset, *, dry_run: bool = False):
        try:
            res, items, skipped, conflicts = run_tarjeta_push_for_queryset(queryset, dry_run=dry_run)
        except WooPushError as e:
            messages.error(request, f'Error push WooCommerce: {e}')
            return
        except Exception as e:
            messages.error(request, f'Error push WooCommerce: {e}')
            return

        if not items:
            messages.warning(request, 'No hay modelos con WooCommerce Product ID para pushear.')
            return

        messages.success(request, f'Push enviado. Updated={res.get("updated")} dry_run={res.get("dry_run")}')
        if skipped:
            messages.info(request, f'Omitidos sin Woo Product ID: {skipped}.')
        if conflicts:
            messages.warning(
                request,
                f'Advertencia: hay product_id con precios tarjeta distintos entre modelos ({len(conflicts)}). '
                f'Se aplicó 1 precio por product_id.',
            )
        if res.get('missing_variation'):
            missing = res["missing_variation"]
            if isinstance(missing, (list, tuple, set)):
                missing_list = list(missing)
                all_missing = ', '.join(str(x) for x in missing_list)
                messages.warning(request, f'Variaciones no encontradas ({len(missing_list)}): {all_missing}')
            else:
                messages.warning(request, f'Variaciones no encontradas: {missing}')
        if res.get('not_found'):
            nf = res["not_found"]
            if isinstance(nf, (list, tuple, set)):
                nf_list = list(nf)
                # Resolve product IDs to model names/colors
                from .models import Modelo
                nf_models = list(
                    Modelo.objects.filter(
                        woocommerce_product_id__in=nf_list, is_deleted=False
                    ).values('nombre', 'color', 'woocommerce_product_id').distinct()
                )
                if nf_models:
                    pid_to_models: dict[int, list[str]] = {}
                    for m in nf_models:
                        pid = m['woocommerce_product_id']
                        pid_to_models.setdefault(pid, []).append(f"{m['nombre']} — {m['color']}")
                    nf_labels = [f"ID:{pid} ({', '.join(models)})" for pid, models in pid_to_models.items()]
                    matched_pids = set(m['woocommerce_product_id'] for m in nf_models)
                    unmatched = [str(pid) for pid in nf_list if pid not in matched_pids]
                    if unmatched:
                        nf_labels.append(f"IDs sin modelo asociado: {', '.join(unmatched)}")
                    all_nf = '; '.join(nf_labels)
                else:
                    all_nf = ', '.join(str(x) for x in nf_list)
                messages.warning(request, f'Productos no encontrados ({len(nf_list)}): {all_nf}')
            else:
                messages.warning(request, f'Productos no encontrados: {nf}')
        if res.get('errors'):
            messages.warning(request, f'Errores: {len(res["errors"])}')

    @admin.action(description='Push precio Tarjeta → WooCommerce (seleccionados)')
    def push_woocommerce_tarjeta_price(self, request, queryset):
        self._push_queryset(request, queryset, dry_run=False)

    @admin.action(description='Dry-run: Push precio Tarjeta → WooCommerce (seleccionados)')
    def push_woocommerce_tarjeta_price_dry_run(self, request, queryset):
        self._push_queryset(request, queryset, dry_run=True)

    @admin.action(description='Push precio Tarjeta → WooCommerce (todos con Woo ID)')
    def push_woocommerce_tarjeta_price_all(self, request, queryset):
        qs = Modelo.objects.filter(is_deleted=False).exclude(woocommerce_product_id__isnull=True).exclude(woocommerce_product_id=0)
        self._push_queryset(request, qs, dry_run=False)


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
