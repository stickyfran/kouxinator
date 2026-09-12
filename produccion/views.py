import os
from django.shortcuts import render, get_object_or_404, redirect
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Sum, Q, Case, When, Value, DecimalField, F, Min
from django.db.models.functions import Coalesce
from django.core.paginator import Paginator
from django.core.cache import cache
from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_POST
from django.urls import reverse
from django.db import transaction, IntegrityError
from django.utils import timezone
from django.forms import modelformset_factory, formset_factory
from collections import Counter, OrderedDict
from typing import Optional
import csv
import json
from decimal import Decimal
from .models import (
    Taller, Modelo, UnidadFisica, Insumo, ModeloInsumo, TipoCambio, HistorialPrecioInsumo,
    PagoTaller, RemitoTaller, ConfiguracionSistema, ConfiguracionIntegraciones, MovimientoInsumo, Proveedor, CompraProveedor,
    DetalleCompra, PagoProveedor, ImagenComprobanteCompra, PrecioCategoria, CostoFijo,
)
from .forms import TallerForm, ModeloForm, UnidadFisicaForm, BulkUnidadForm, InsumoForm, ModeloInsumoForm, TipoCambioForm, MovimientoInsumoForm, ProveedorForm, CompraProveedorForm, DetalleCompraForm, PagoProveedorForm, ModeloCostosMasivosRowForm
from ventas.models import CanalVenta, EsquemaPrecioCanal, MetodoPago, DetallePedido
from auditoria.utils import audit_crear, audit_editar, audit_eliminar, audit_bulk_crear, audit_bulk_editar, audit_bulk_eliminar, snapshot
from produccion.management.commands.generar_remitos_diarios import generar_remito_para_taller
from produccion.signals import _remover_de_remito_automatico
from koux_flexible.roles import permiso_required
from koux_flexible.roles import tiene_permiso
from notificaciones.models import Notificacion

from integrations.woocommerce_push import (
    WooPushConfig,
    WooPushError,
    build_item,
    push_prices,
    run_tarjeta_push_for_queryset,
    tarjeta_price_for_precio_lista,
)
from integrations.plugin_push import (
    PluginPushConfig,
    PluginPushError,
    push_plugin_update,
    push_prontera_plugin_update,
)
from integrations.theme_push import (
    ThemePushConfig,
    ThemePushError,
    push_theme_update,
)
from simple_history.utils import bulk_update_with_history


def _ajax_or_redirect(request, msg, redirect_url, **kwargs):
    """Return JSON for AJAX requests, or redirect with message."""
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({'ok': True, 'msg': msg})
    messages.success(request, msg)
    if isinstance(redirect_url, tuple):
        return redirect(redirect_url[0], *redirect_url[1:])
    return redirect(redirect_url, **kwargs)


def _ajax_warn(request, msg, redirect_url, **kwargs):
    """Return JSON warning for AJAX requests, or redirect with warning."""
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({'ok': False, 'msg': msg})
    messages.warning(request, msg)
    if isinstance(redirect_url, tuple):
        return redirect(redirect_url[0], *redirect_url[1:])
    return redirect(redirect_url, **kwargs)


def _ajax_error(request, msg, redirect_url, **kwargs):
    """Return JSON error for AJAX requests, or redirect with error."""
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({'ok': False, 'msg': msg})
    messages.error(request, msg)
    if isinstance(redirect_url, tuple):
        return redirect(redirect_url[0], *redirect_url[1:])
    return redirect(redirect_url, **kwargs)

# ─── Transiciones de estado válidas ──────────────────────────
VALID_TRANSITIONS = UnidadFisica.VALID_TRANSITIONS


# ─── Proveedores ─────────────────────────────────────────────
@login_required
@permiso_required('insumos.ver')
def proveedor_list(request):
    proveedores = Proveedor.objects.annotate(num_insumos=Count('insumos'))
    # Calcular saldo para cada proveedor (en su moneda de cuenta)
    for p in proveedores:
        total_comprado = Decimal('0')
        for c in p.compras.all():
            total_comprado += c.total
        total_pagado = sum(pago.monto_cuenta for pago in p.pagos.all())
        p.saldo_deudor = total_comprado - total_pagado

    # Insumos con búsqueda y paginación
    insumos_qs = Insumo.objects.select_related('proveedor')
    q = request.GET.get('q', '').strip()
    if q:
        insumos_qs = insumos_qs.filter(
            Q(nombre__icontains=q) | Q(descripcion__icontains=q) | Q(proveedor__nombre__icontains=q)
        )
    paginator = Paginator(insumos_qs, 25)
    insumos_page = paginator.get_page(request.GET.get('page'))

    # ── Costos Fijos ─────────────────────────────────────────
    costos_fijos = CostoFijo.objects.select_related().order_by('empresa', 'servicio')
    dolar = TipoCambio.dolar_actual()
    total_mensual_ars = sum(c.monto_ars for c in costos_fijos if c.activo)

    return render(request, 'produccion/proveedor_list.html', {
        'proveedores': proveedores,
        'insumos': insumos_page,
        'q': q,
        'costos_fijos': costos_fijos,
        'total_mensual_ars': total_mensual_ars,
        'dolar': dolar,
    })


@login_required
@permiso_required('ajustes.editar')
def proveedor_create(request):
    form = ProveedorForm(request.POST or None)
    if form.is_valid():
        proveedor = form.save()
        audit_crear(request, proveedor)
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'ok': True, 'pk': proveedor.pk, 'nombre': proveedor.nombre})
        messages.success(request, f'Proveedor "{proveedor.nombre}" creado.')
        return redirect('produccion:proveedor_list')
    return render(request, 'produccion/proveedor_form.html', {'form': form, 'titulo': 'Nuevo Proveedor'})


@login_required
@permiso_required('ajustes.editar')
def proveedor_edit(request, pk):
    proveedor = get_object_or_404(Proveedor, pk=pk)
    antes = snapshot(proveedor)
    form = ProveedorForm(request.POST or None, instance=proveedor)
    if form.is_valid():
        proveedor = form.save()
        audit_editar(request, proveedor, antes)
        messages.success(request, f'Proveedor "{proveedor.nombre}" actualizado.')
        return redirect('produccion:proveedor_list')
    return render(request, 'produccion/proveedor_form.html', {'form': form, 'titulo': f'Editar {proveedor.nombre}', 'proveedor': proveedor})


@login_required
@permiso_required('ajustes.editar')
def proveedor_delete(request, pk):
    proveedor = get_object_or_404(Proveedor, pk=pk)
    if request.method == 'POST':
        audit_eliminar(request, proveedor)
        proveedor.soft_delete(user=request.user)
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'ok': True})
        messages.success(request, f'Proveedor "{proveedor.nombre}" eliminado.')
        return redirect('produccion:proveedor_list')
    return render(request, 'produccion/confirm_delete.html', {'objeto': proveedor, 'tipo': 'Proveedor'})


@login_required
@permiso_required('insumos.ver')
def proveedor_detail(request, pk):
    proveedor = get_object_or_404(Proveedor, pk=pk)

    compras = list(
        CompraProveedor.objects.filter(proveedor=proveedor)
        .prefetch_related('items__insumo', 'pagos_asociados__metodo_pago', 'imagenes_comprobante')
        .order_by('-fecha')
    )
    pagos = list(
        PagoProveedor.objects.filter(proveedor=proveedor)
        .select_related('metodo_pago', 'registrado_por')
        .order_by('-fecha')
    )

    # Totales globales (en moneda de cuenta del proveedor)
    total_comprado = sum(c.total for c in compras)
    total_pagado = sum(p.monto_cuenta for p in pagos)
    saldo_deudor = total_comprado - total_pagado
    saldo_a_favor = max(Decimal('0'), -saldo_deudor)

    # Running saldo al momento de cada compra (ordenadas cronológicamente)
    compras_asc = sorted(compras, key=lambda c: c.fecha)
    pagos_asc = sorted(pagos, key=lambda p: p.fecha)
    running = Decimal('0')
    pago_idx = 0
    for compra in compras_asc:
        # Sumar pagos anteriores o simultáneos a esta compra
        while pago_idx < len(pagos_asc) and pagos_asc[pago_idx].fecha <= compra.fecha:
            running -= pagos_asc[pago_idx].monto_cuenta
            pago_idx += 1
        running += compra.total
        compra.saldo_al_momento = running

    # Notas del proveedor (editar inline)
    if request.method == 'POST' and 'guardar_notas' in request.POST:
        antes = snapshot(proveedor)
        proveedor.notas = request.POST.get('notas', '')
        proveedor.save(update_fields=['notas'])
        audit_editar(request, proveedor, antes)
        messages.success(request, 'Notas actualizadas.')
        return redirect('produccion:proveedor_detail', pk=pk)

    from ventas.models import MetodoPago
    metodos_pago = MetodoPago.objects.filter(activo=True)

    # Insumos de este proveedor
    insumos = proveedor.insumos.all()

    return render(request, 'produccion/proveedor_detail.html', {
        'proveedor': proveedor,
        'compras': compras,
        'pagos': pagos,
        'total_comprado': total_comprado,
        'total_compras': len(compras),
        'total_pagado': total_pagado,
        'saldo_deudor': saldo_deudor,
        'saldo_a_favor': saldo_a_favor,
        'metodos_pago': metodos_pago,
        'insumos': insumos,
    })


@login_required
@permiso_required('ajustes.editar')
def compra_proveedor_create(request, pk):
    proveedor = get_object_or_404(Proveedor, pk=pk)

    # Current balance (en moneda de cuenta del proveedor)
    total_comprado_actual = sum(c.total for c in CompraProveedor.objects.filter(proveedor=proveedor).prefetch_related('items'))
    total_pagado_actual = sum(p.monto_cuenta for p in PagoProveedor.objects.filter(proveedor=proveedor))
    saldo_actual = total_comprado_actual - total_pagado_actual

    from ventas.models import MetodoPago
    metodos_pago = MetodoPago.objects.filter(activo=True)

    # Último tipo de cambio usado en remitos de este proveedor
    ultima_compra_con_tc = CompraProveedor.objects.filter(
        proveedor=proveedor, tipo_cambio__isnull=False
    ).order_by('-fecha').first()
    ultimo_tc = ultima_compra_con_tc.tipo_cambio if ultima_compra_con_tc else TipoCambio.dolar_actual()

    _MIME_COMPROBANTE = frozenset({'image/jpeg', 'image/png', 'image/webp', 'image/gif'})
    _MAX_ADJUNTOS = 20
    _MAX_BYTES_ADJUNTO = 10 * 1024 * 1024  # 10 MB

    if request.method == 'POST':
        form = CompraProveedorForm(request.POST, request.FILES or None)
        insumo_ids = request.POST.getlist('item_insumo')
        cantidades = request.POST.getlist('item_cantidad')
        precios = request.POST.getlist('item_precio')
        monedas_items = request.POST.getlist('item_moneda')

        # Tipo de cambio del remito
        tc_raw = request.POST.get('tipo_cambio', '').strip()
        tipo_cambio_remito = None
        if tc_raw:
            try:
                tipo_cambio_remito = Decimal(str(tc_raw).replace(',', '.'))
                if tipo_cambio_remito <= 0:
                    tipo_cambio_remito = None
            except Exception:
                tipo_cambio_remito = None

        # Payment fields
        pago_monto_raw = request.POST.get('pago_monto', '').strip()
        pago_metodo_id = request.POST.get('pago_metodo_pago', '').strip()
        pago_moneda = request.POST.get('pago_moneda', 'ARS').strip()

        # PrecioFormatter already unformats on submit (removes dots, converts comma→dot)
        pago_monto = None
        if pago_monto_raw:
            try:
                pago_monto = Decimal(str(pago_monto_raw).replace(',', '.'))
                if pago_monto <= 0:
                    pago_monto = None
            except Exception:
                pago_monto = None

        has_items = any(i.strip() for i in insumo_ids if i)
        has_payment = pago_monto is not None

        if not has_items and not has_payment:
            messages.error(request, 'Agregá al menos un insumo o un pago al remito.')
            return render(request, 'produccion/compra_proveedor_form.html', {
                'form': form, 'proveedor': proveedor, 'insumos': Insumo.objects.all(),
                'metodos_pago': metodos_pago, 'saldo_actual': saldo_actual,
                'ultimo_tc': ultimo_tc,
            })

        if not form.is_valid():
            messages.error(request, 'Revisá las notas u otros datos del remito.')
            return render(request, 'produccion/compra_proveedor_form.html', {
                'form': form, 'proveedor': proveedor, 'insumos': Insumo.objects.all(),
                'metodos_pago': metodos_pago, 'saldo_actual': saldo_actual,
                'ultimo_tc': ultimo_tc,
            })

        with transaction.atomic():
            compra = form.save(commit=False)
            compra.proveedor = proveedor
            compra.tipo_cambio = tipo_cambio_remito
            compra.registrado_por = request.user
            compra.save()

            uploads = request.FILES.getlist('comprobantes_imagenes')
            for upload in uploads[:_MAX_ADJUNTOS]:
                if not upload or not getattr(upload, 'size', 0):
                    continue
                if upload.size > _MAX_BYTES_ADJUNTO:
                    messages.warning(
                        request,
                        f'Se omitió un archivo mayor a {_MAX_BYTES_ADJUNTO // (1024 * 1024)} MB.',
                    )
                    continue
                ct = (getattr(upload, 'content_type', '') or '').split(';', 1)[0].strip()
                if ct not in _MIME_COMPROBANTE:
                    messages.warning(
                        request,
                        'Solo se aceptan imágenes JPEG, PNG, WebP o GIF como comprobantes.',
                    )
                    continue
                ImagenComprobanteCompra.objects.create(compra=compra, imagen=upload)

            for i, (ins_id, cant, precio) in enumerate(zip(insumo_ids, cantidades, precios)):
                if not ins_id or not cant or not precio:
                    continue
                insumo = Insumo.objects.get(pk=int(ins_id))
                cant_dec = Decimal(str(cant))
                precio_dec = Decimal(str(precio).replace(',', '.'))
                moneda_item = monedas_items[i] if i < len(monedas_items) else 'ARS'
                if moneda_item not in ('ARS', 'USD'):
                    moneda_item = 'ARS'
                DetalleCompra.objects.create(
                    compra=compra,
                    insumo=insumo,
                    cantidad=cant_dec,
                    precio_unitario=precio_dec,
                    moneda=moneda_item,
                )
                MovimientoInsumo.objects.create(
                    insumo=insumo,
                    tipo='ENTRADA',
                    cantidad=cant_dec,
                    notas=f'Compra #{compra.pk} — Proveedor: {proveedor.nombre}',
                    registrado_por=request.user,
                )

            if has_payment:
                metodo = None
                if pago_metodo_id:
                    try:
                        metodo = MetodoPago.objects.get(pk=int(pago_metodo_id))
                    except MetodoPago.DoesNotExist:
                        pass
                PagoProveedor.objects.create(
                    proveedor=proveedor,
                    compra=compra,
                    monto=pago_monto,
                    moneda=pago_moneda if pago_moneda in ('ARS', 'USD') else 'ARS',
                    tipo_cambio=tipo_cambio_remito,
                    metodo_pago=metodo,
                    notas=request.POST.get('pago_notas', '').strip(),
                    registrado_por=request.user,
                )

            audit_crear(request, compra)

        messages.success(request, f'Remito #{compra.pk} registrado.')
        return redirect('produccion:proveedor_detail', pk=proveedor.pk)
    else:
        form = CompraProveedorForm()

    return render(request, 'produccion/compra_proveedor_form.html', {
        'form': form, 'proveedor': proveedor, 'insumos': Insumo.objects.all(),
        'metodos_pago': metodos_pago, 'saldo_actual': saldo_actual,
        'ultimo_tc': ultimo_tc,
    })


@login_required
@permiso_required('ajustes.editar')
@require_POST
def pago_proveedor_add(request, pk):
    proveedor = get_object_or_404(Proveedor, pk=pk)
    form = PagoProveedorForm(request.POST)
    if form.is_valid():
        pago = form.save(commit=False)
        pago.proveedor = proveedor
        pago.registrado_por = request.user
        pago.save()
        audit_crear(request, pago)
        simbolo = 'US$' if pago.moneda == 'USD' else '$'
        messages.success(request, f'Pago de {simbolo}{pago.monto} registrado.')
    else:
        messages.error(request, 'Error al registrar el pago.')
    return redirect('produccion:proveedor_detail', pk=pk)


@login_required
@permiso_required('ajustes.editar')
@require_POST
def pago_proveedor_delete(request, pk):
    pago = get_object_or_404(PagoProveedor, pk=pk)
    proveedor_pk = pago.proveedor_id
    audit_eliminar(request, pago)
    pago.delete()
    messages.success(request, 'Pago eliminado.')
    return redirect('produccion:proveedor_detail', pk=proveedor_pk)


@login_required
@permiso_required('insumos.ver')
def compra_proveedor_ver(request, pk):
    """Ver/imprimir remito de compra a proveedor."""
    compra = get_object_or_404(
        CompraProveedor.objects.select_related('proveedor', 'registrado_por')
        .prefetch_related('items__insumo', 'pagos_asociados__metodo_pago', 'imagenes_comprobante'),
        pk=pk
    )
    config = ConfiguracionSistema.get_solo()
    app_nombre = config.nombre_app if config and config.nombre_app else 'Koux Flexible'
    app_logo_url = config.logo.url if config and config.logo else ''
    return render(request, 'produccion/compra_proveedor_ver.html', {
        'compra': compra,
        'proveedor': compra.proveedor,
        'app_nombre': app_nombre,
        'app_logo_url': app_logo_url,
    })


def compra_proveedor_delete(request, pk):
    compra = get_object_or_404(CompraProveedor, pk=pk)
    proveedor_pk = compra.proveedor_id
    # Revertir movimientos de stock
    with transaction.atomic():
        for item in compra.items.all():
            MovimientoInsumo.objects.create(
                insumo=item.insumo,
                tipo='SALIDA',
                cantidad=item.cantidad,
                notas=f'Anulación compra #{compra.pk}',
                registrado_por=request.user,
            )
        audit_eliminar(request, compra)
        compra.delete()
    messages.success(request, f'Compra #{pk} anulada y stock revertido.')
    return redirect('produccion:proveedor_detail', pk=proveedor_pk)


# ─── Ajustes ──────────────────────────────────────────────────
@login_required
@permiso_required('ajustes.editar')
def ajustes(request):
    """Página de ajustes generales del sistema."""
    config = ConfiguracionSistema.get_solo()
    if request.method == 'POST' and 'save_formato' in request.POST:
        nuevo_formato = request.POST.get('formato_precio', config.formato_precio)
        if nuevo_formato in dict(ConfiguracionSistema.FORMATO_PRECIO_CHOICES):
            config.formato_precio = nuevo_formato
            config.save()
            cache.delete('_precio_formato')   # invalidate template filter cache
            messages.success(request, 'Formato de precios actualizado.')
        else:
            messages.error(request, 'Formato de precios inválido.')
        return redirect('produccion:ajustes')

    if request.method == 'POST' and 'save_branding' in request.POST:
        config.nombre_app = request.POST.get('nombre_app', '').strip()[:50]
        if 'logo' in request.FILES:
            if config.logo:
                config.logo.delete(save=False)
            config.logo = request.FILES['logo']
        if request.POST.get('clear_logo') == '1' and config.logo:
            config.logo.delete(save=False)
            config.logo = None
        if 'favicon' in request.FILES:
            if config.favicon:
                config.favicon.delete(save=False)
            config.favicon = request.FILES['favicon']
        if request.POST.get('clear_favicon') == '1' and config.favicon:
            config.favicon.delete(save=False)
            config.favicon = None
        # Sidebar colors
        for field in ('sidebar_color_ventas', 'sidebar_color_modelos', 'sidebar_color_talleres',
                       'sidebar_color_depositos', 'sidebar_color_pedidos', 'sidebar_color_fiscal',
                       'sidebar_color_insumos', 'sidebar_color_reportes', 'sidebar_color_auditoria',
                       'sidebar_color_ajustes'):
            val = request.POST.get(field, '').strip()
            if val and val.startswith('#'):
                setattr(config, field, val)
        config.save()
        cache.delete('branding_config')
        messages.success(request, 'Branding actualizado.')
        return redirect('produccion:ajustes')

    if request.method == 'POST' and 'save_remito' in request.POST:
        config.remito_titulo = request.POST.get('remito_titulo', '').strip()[:100]
        config.remito_telefono = request.POST.get('remito_telefono', '').strip()[:50]
        config.remito_email = request.POST.get('remito_email', '').strip()[:100]
        config.remito_direccion = request.POST.get('remito_direccion', '').strip()[:200]
        config.save()
        messages.success(request, 'Configuración de remito actualizada.')
        return redirect('produccion:ajustes')

    # ── Integraciones externas (Zona de Peligro) ────────────────
    intcfg = ConfiguracionIntegraciones.get_solo()
    if request.method == 'POST' and 'save_integraciones' in request.POST:
        # NOTA: Los campos ML OAuth (ml_app_id, ml_client_secret, etc.)
        # fueron eliminados. El OAuth de Mercado Libre ahora se maneja
        # desde el plugin de WordPress.

        # Mercado Libre Pull (proxy via WordPress)
        intcfg.ml_pull_url = request.POST.get('ml_pull_url', '').strip().rstrip('/')[:300]
        intcfg.ml_pull_api_key = request.POST.get('ml_pull_api_key', '').strip()[:200]
        intcfg.ml_pull_api_secret = request.POST.get('ml_pull_api_secret', '').strip()[:200]
        try:
            intcfg.ml_pull_timeout_s = int(request.POST.get('ml_pull_timeout_s', '25'))
        except (ValueError, TypeError):
            intcfg.ml_pull_timeout_s = 25

        try:
            intcfg.ml_comision_clasica_porcentaje = Decimal(request.POST.get('ml_comision_clasica_porcentaje', '16.50'))
        except (ValueError, TypeError):
            intcfg.ml_comision_clasica_porcentaje = Decimal('16.50')

        try:
            intcfg.ml_comision_premium_porcentaje = Decimal(request.POST.get('ml_comision_premium_porcentaje', '33.00'))
        except (ValueError, TypeError):
            intcfg.ml_comision_premium_porcentaje = Decimal('33.00')

        try:
            intcfg.ml_costo_fijo_por_venta = Decimal(request.POST.get('ml_costo_fijo_por_venta', '0.00'))
        except (ValueError, TypeError):
            intcfg.ml_costo_fijo_por_venta = Decimal('0.00')

        # WooCommerce (importación)
        intcfg.woo_base_url = request.POST.get('woo_base_url', '').strip().rstrip('/')[:300]
        intcfg.woo_consumer_key = request.POST.get('woo_consumer_key', '').strip()[:200]
        intcfg.woo_consumer_secret = request.POST.get('woo_consumer_secret', '').strip()[:200]
        intcfg.woo_username = request.POST.get('woo_username', '').strip()[:100]
        intcfg.woo_app_password = request.POST.get('woo_app_password', '').strip()[:200]
        try:
            intcfg.woo_timeout_s = int(request.POST.get('woo_timeout_s', '20'))
        except (ValueError, TypeError):
            intcfg.woo_timeout_s = 20

        # WooCommerce Push
        intcfg.woo_push_url = request.POST.get('woo_push_url', '').strip()[:300]
        intcfg.woo_push_api_key = request.POST.get('woo_push_api_key', '').strip()[:200]
        intcfg.woo_push_api_secret = request.POST.get('woo_push_api_secret', '').strip()[:200]
        try:
            intcfg.woo_push_timeout_s = int(request.POST.get('woo_push_timeout_s', '25'))
        except (ValueError, TypeError):
            intcfg.woo_push_timeout_s = 25

        # WooCommerce Push — cálculo
        intcfg.woo_sync_canal = request.POST.get('woo_sync_canal', '').strip()[:100] or 'Web'
        intcfg.woo_sync_metodo_pago = request.POST.get('woo_sync_metodo_pago', '').strip()[:100] or 'Tarjeta'

        # Correo Argentino
        intcfg.correo_tracking_url = request.POST.get('correo_tracking_url', '').strip()[:300]
        intcfg.correo_tracking_preload_url = request.POST.get('correo_tracking_preload_url', '').strip()[:300]
        try:
            intcfg.correo_tracking_timeout_s = int(request.POST.get('correo_tracking_timeout_s', '12'))
        except (ValueError, TypeError):
            intcfg.correo_tracking_timeout_s = 12
        intcfg.correo_tracking_user_agent = request.POST.get('correo_tracking_user_agent', '').strip()[:255]

        # Correo Argentino — datos del remitente para etiquetas
        intcfg.correo_remitente_nombre = request.POST.get('correo_remitente_nombre', '').strip()[:150]
        intcfg.correo_remitente_domicilio = request.POST.get('correo_remitente_domicilio', '').strip()[:200]
        intcfg.correo_remitente_cp = request.POST.get('correo_remitente_cp', '').strip()[:10]
        intcfg.correo_remitente_localidad = request.POST.get('correo_remitente_localidad', '').strip()[:100]
        intcfg.correo_remitente_provincia = request.POST.get('correo_remitente_provincia', '').strip()[:50]
        intcfg.correo_remitente_telefono = request.POST.get('correo_remitente_telefono', '').strip()[:50]
        intcfg.correo_remitente_cuit = request.POST.get('correo_remitente_cuit', '').strip()[:15]
        intcfg.correo_remitente_email = request.POST.get('correo_remitente_email', '').strip()[:150]
        intcfg.correo_oer_url = request.POST.get('correo_oer_url', '').strip()[:300]
        intcfg.correo_servicio_tipo = request.POST.get('correo_servicio_tipo', '').strip()[:50]

        # Correo Argentino — auto-sync de tracking
        intcfg.correo_sync_enabled = request.POST.get('correo_sync_enabled') == '1'
        try:
            intcfg.correo_sync_interval_minutes = int(request.POST.get('correo_sync_interval_minutes', '60'))
        except (ValueError, TypeError):
            intcfg.correo_sync_interval_minutes = 60
        if intcfg.correo_sync_interval_minutes < 5:
            intcfg.correo_sync_interval_minutes = 5

        intcfg.save()
        messages.success(request, 'Configuración de integraciones externas actualizada.')
        return redirect('produccion:ajustes')

    return render(request, 'produccion/ajustes.html', {
        'config': config,
        'intcfg': intcfg,
        'formato_precio_choices': ConfiguracionSistema.FORMATO_PRECIO_CHOICES,
    })


@login_required
@permiso_required('ajustes.editar')
@require_POST
def push_wp_plugin_view(request):
    """Push the WordPress plugin from Django settings page."""
    try:
        cfg = PluginPushConfig.from_db()
    except PluginPushError as e:
        messages.error(request, f'Plugin Push: {e}')
        return redirect('produccion:ajustes')

    try:
        result = push_plugin_update(cfg)
        version = result.get('version', '?')
        backup = result.get('backup_path', 'N/A')
        messages.success(
            request,
            f'Plugin WP actualizado correctamente. Version: {version}. Backup: {backup}'
        )
    except PluginPushError as e:
        messages.error(request, f'Plugin Push: {e}')

    return redirect('produccion:ajustes')


@login_required
@permiso_required('ajustes.editar')
@require_POST
def push_prontera_plugin_view(request):
    """Push the WordPress Prontera plugin from Django settings page."""
    try:
        cfg = PluginPushConfig.from_db()
    except PluginPushError as e:
        messages.error(request, f'Prontera Plugin Push: {e}')
        return redirect('produccion:ajustes')

    try:
        result = push_prontera_plugin_update(cfg)
        version = result.get('version', '?')
        backup = result.get('backup_path', 'N/A')
        messages.success(
            request,
            f'Prontera Plugin WP actualizado correctamente. Version: {version}. Backup: {backup}'
        )
    except PluginPushError as e:
        messages.error(request, f'Prontera Plugin Push: {e}')

    return redirect('produccion:ajustes')


@login_required
@permiso_required('ajustes.editar')
@require_POST
def push_wp_theme_view(request):
    """Push the WordPress Prontera theme from Django settings page."""
    try:
        cfg = ThemePushConfig.from_db()
    except ThemePushError as e:
        messages.error(request, f'Theme Push: {e}')
        return redirect('produccion:ajustes')

    try:
        result = push_theme_update(cfg)
        version = result.get('version', '?')
        backup = result.get('backup_path', 'N/A')
        messages.success(
            request,
            f'Tema WP Prontera actualizado correctamente. Versión: {version}. Backup: {backup}'
        )
    except ThemePushError as e:
        messages.error(request, f'Theme Push: {e}')

    return redirect('produccion:ajustes')


@login_required
@permiso_required('ajustes.editar')
def edicion_masiva_precios(request):
    """Edición masiva de precios por Modelo (1 fila por nombre+color; aplica a todos los talles)."""
    from itertools import groupby

    dolar = TipoCambio.dolar_actual()

    # ── Margen objetivo desde ConfiguracionSistema ────────────
    from .models import ConfiguracionSistema
    config = ConfiguracionSistema.get_solo()
    margen_obj = config.margen_objetivo or Decimal('45.00')
    denominador = Decimal('1') - margen_obj / Decimal('100')

    # ── Pre-computar constantes Decimal ──────────────────────
    ZERO = Decimal('0')
    ONE_HUNDREDTH = Decimal('0.01')
    FIVE_PCT = Decimal('1.05')

    # ── Single query: todos los modelos con sus relaciones ───
    # (evita N+1: antes se hacía .first() por cada grupo y otro query por talles)
    all_models = list(
        Modelo.objects
        .select_related('taller_corte', 'taller_confeccion')
        .prefetch_related('modelo_insumos__insumo')
        .order_by('nombre', 'color', 'talle')
    )

    # ── Agrupar por (nombre, color) en Python ────────────────
    groups = []
    for key, model_iter in groupby(all_models, key=lambda m: (m.nombre, m.color)):
        models_in_group = list(model_iter)
        rep = models_in_group[0]  # representante del grupo
        talles = [m.talle for m in models_in_group]
        groups.append((rep, talles))

    # ── Construir filas ─────────────────────────────────────
    rows = []
    for rep, talles in groups:
        # Calcular costo_insumos (usa prefetch_related cache, sin DB hits)
        costo_ins = ZERO
        for mi in rep.modelo_insumos.all():
            if mi.insumo.moneda == 'USD':
                costo_ins += mi.cantidad * mi.insumo.costo_unitario * dolar
            else:
                costo_ins += mi.cantidad * mi.insumo.costo_unitario

        # costo_talleres es @property que usa taller_corte / taller_confeccion
        # ya cargados por select_related
        costo_talleres = rep.costo_talleres
        costo_total = costo_ins + costo_talleres

        precio_sug = (
            (costo_total / denominador).quantize(ONE_HUNDREDTH)
            if costo_total > 0 and denominador > Decimal('0')
            else rep.precio_lista
        )

        rows.append({
            'pk': rep.pk,
            'label': f'{rep.nombre} — {rep.color}',
            'talles': talles,
            'genero': rep.genero,
            'genero_display': rep.get_genero_display(),
            'precio': rep.precio_lista,
            'categoria': rep.categoria_precio or '',
            'costo': costo_total,
            'precio_sugerido': precio_sug,
            'diferencia': precio_sug - rep.precio_lista,
            'margen': rep.precio_lista - costo_total,
            'margen_pct': (
                round(float((rep.precio_lista - costo_total) / rep.precio_lista * 100), 1)
                if rep.precio_lista > 0 else 0
            ),
            'precio_desactualizado': (
                (
                    (rep.costo_al_ajustar is None and costo_total > 0)
                    or (rep.costo_al_ajustar is not None and costo_total > rep.costo_al_ajustar * FIVE_PCT)
                ) if costo_total > 0 else False
            ),
            'aumento_costo_pct': (
                round(float((costo_total - rep.costo_al_ajustar) / rep.costo_al_ajustar * 100), 1)
                if rep.costo_al_ajustar and rep.costo_al_ajustar > 0 else None
            ),
            'woocommerce_product_id': rep.woocommerce_product_id or '',
        })

    rows.sort(key=lambda r: (r['precio'] is None, r['precio'] or ZERO), reverse=True)

    # Use all existing PrecioCategoria records dynamically (no hardcoded A–F)
    from integrations.woocommerce_push import tarjeta_price_for_precio_lista
    from integrations.mercadolibre_push import ml_price_for_precio_lista
    from ventas.models import CanalVenta, EsquemaPrecioCanal
    from .models import ConfiguracionIntegraciones

    cfg_int = ConfiguracionIntegraciones.get_solo()
    comision_clasica_val = float(cfg_int.ml_comision_clasica_porcentaje or 16.50)
    comision_premium_val = float(cfg_int.ml_comision_premium_porcentaje or 33.00)

    web_canal = CanalVenta.objects.filter(nombre__iexact='Web', is_deleted=False).first()
    web_esq = EsquemaPrecioCanal.objects.filter(canal=web_canal, is_deleted=False).exclude(porcentaje=0).first() if web_canal else None
    web_markup_val = float(web_esq.porcentaje_efectivo) if web_esq else 0.0

    ml_canal = CanalVenta.objects.filter(nombre__iexact='MercadoLibre', is_deleted=False).first()
    ml_esq = EsquemaPrecioCanal.objects.filter(canal=ml_canal, is_deleted=False).exclude(porcentaje=0).first() if ml_canal else None
    ml_markup_val = float(ml_esq.porcentaje_efectivo) if ml_esq else 0.0

    categorias = list(PrecioCategoria.objects.all().order_by('letra'))

    cat_rows = []
    for c in categorias:
        base_p = c.precio or ZERO
        if base_p > ZERO:
            p_local = base_p
            try:
                p_web = tarjeta_price_for_precio_lista(base_p)
            except Exception:
                p_web = base_p
            try:
                p_ml_clasica = ml_price_for_precio_lista(base_p, listing_type_id='gold_special')
            except Exception:
                p_ml_clasica = base_p
            try:
                p_ml_premium = ml_price_for_precio_lista(base_p, listing_type_id='gold_pro')
            except Exception:
                p_ml_premium = base_p
        else:
            p_local = ZERO
            p_web = ZERO
            p_ml_clasica = ZERO
            p_ml_premium = ZERO

        cat_rows.append({
            'letra': c.letra,
            'nombre': c.nombre,
            'precio': c.precio,
            'display': c.display_name(),
            'precio_local': p_local,
            'precio_web': p_web,
            'precio_ml_clasica': p_ml_clasica,
            'precio_ml_premium': p_ml_premium,
        })

    rows_uncat = [r for r in rows if not r['categoria']]
    rows_by_cat = {c.letra: [r for r in rows if r['categoria'] == c.letra] for c in categorias}

    # Build a lookup dict for template: letra → display name
    cat_by_letra = {c.letra: c for c in categorias}

    return render(request, 'produccion/edicion_masiva_precios.html', {
        'rows_uncat': rows_uncat,
        'rows_by_cat': rows_by_cat,
        'categorias': categorias,
        'cat_by_letra': cat_by_letra,
        'cat_rows': cat_rows,
        'margen_objetivo': margen_obj,
        'web_markup_val': web_markup_val,
        'ml_markup_val': ml_markup_val,
        'comision_clasica_val': comision_clasica_val,
        'comision_premium_val': comision_premium_val,
    })


@login_required
@permiso_required('ajustes.editar')
def edicion_masiva_woo_push(request):
    """Envío masivo de precio Tarjeta → WooCommerce (todos los modelos con WooCommerce Product ID).
    
    GET:  pre-check — devuelve JSON con total de modelos con Product ID y lista de faltantes.
    POST: ejecuta push — si es AJAX devuelve JSON, si no redirige con mensajes Django.
    """
    qs_all = Modelo.objects.filter(is_deleted=False)

    # ── Pre-check (GET) ──────────────────────────────────────────
    if request.method == 'GET':
        missing_qs = qs_all.filter(Q(woocommerce_product_id__isnull=True) | Q(woocommerce_product_id=0))
        missing_groups = list(missing_qs.values('nombre', 'color').distinct().order_by('nombre', 'color'))
        missing_labels = [f"{g['nombre']} — {g['color']}" for g in missing_groups]
        with_id_count = qs_all.exclude(woocommerce_product_id__isnull=True).exclude(woocommerce_product_id=0).count()
        return JsonResponse({
            'total': with_id_count,
            'missing_count': len(missing_labels),
            'missing_labels': missing_labels,
        })

    # ── POST: push de precios ────────────────────────────────────
    dry_run = (request.POST.get('dry_run') or '').strip() == '1'
    is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'

    missing_id_qs = qs_all.filter(Q(woocommerce_product_id__isnull=True) | Q(woocommerce_product_id=0))
    missing_id_groups = list(
        missing_id_qs.values('nombre', 'color').distinct().order_by('nombre', 'color')
    )
    missing_id_labels = [f"{g['nombre']} — {g['color']}" for g in missing_id_groups]

    qs = qs_all.exclude(woocommerce_product_id__isnull=True).exclude(woocommerce_product_id=0)

    # Helper: build result dict for AJAX or populate messages for redirect
    def _build_result():
        return {
            'ok': False,
            'updated': None,
            'dry_run': dry_run,
            'skipped': 0,
            'conflicts': None,
            'missing_variation': None,
            'not_found': None,
            'errors': None,
            'missing_id_labels': missing_id_labels,
            'items_sent': 0,
            'error_msg': None,
        }

    result = _build_result()

    try:
        res, items, skipped, conflicts = run_tarjeta_push_for_queryset(qs, dry_run=dry_run)
        result.update({
            'skipped': skipped,
            'conflicts': conflicts,
            'items_sent': len(items),
        })
    except WooPushError as e:
        result['error_msg'] = str(e)
        if is_ajax:
            return JsonResponse(result)
        messages.error(request, f'WooCommerce: {e}')
        return redirect('produccion:edicion_masiva_precios')
    except Exception as e:
        result['error_msg'] = str(e)
        if is_ajax:
            return JsonResponse(result)
        messages.error(request, f'WooCommerce: {e}')
        return redirect('produccion:edicion_masiva_precios')

    if not items:
        result['ok'] = True  # graceful: nothing to sync
        if is_ajax:
            return JsonResponse(result)
        messages.warning(request, 'No hay modelos con WooCommerce Product ID para sincronizar.')
        if missing_id_labels:
            all_labels = ', '.join(missing_id_labels)
            messages.info(
                request,
                f'No enviados por faltar Product ID ({len(missing_id_labels)}): {all_labels}',
            )
        return redirect('produccion:edicion_masiva_precios')

    # Populate result from res
    result.update({
        'ok': True,
        'updated': res.get('updated'),
        'dry_run': res.get('dry_run'),
        'missing_variation': res.get('missing_variation'),
        'not_found': res.get('not_found'),
        'errors': res.get('errors'),
    })

    if is_ajax:
        return JsonResponse(result)

    # ── Non-AJAX: legacy redirect with messages ──────────────────
    verb = 'Simulación' if dry_run else 'Sincronización'
    messages.success(
        request,
        f'{verb} WooCommerce OK. Actualizados={res.get("updated")} dry_run={res.get("dry_run")}',
    )
    if missing_id_labels:
        all_labels = ', '.join(missing_id_labels)
        messages.warning(
            request,
            f'No enviados por faltar Product ID ({len(missing_id_labels)}): {all_labels}',
        )
    if conflicts:
        messages.warning(
            request,
            f'Hay product_id con precios tarjeta distintos entre modelos ({len(conflicts)}). '
            'Se envió un solo precio por product_id.',
        )
    if res.get('missing_variation'):
        mv = res['missing_variation']
        if isinstance(mv, (list, tuple, set)):
            mv_list = list(mv)
            all_mv = ', '.join(str(x) for x in mv_list)
            messages.warning(request, f'Variaciones no encontradas ({len(mv_list)}): {all_mv}')
        else:
            messages.warning(request, f'Variaciones no encontradas: {mv}')
    if res.get('not_found'):
        nf = res['not_found']
        if isinstance(nf, (list, tuple, set)):
            nf_list = list(nf)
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
        errs = res["errors"]
        if isinstance(errs, (list, tuple)):
            preview = '; '.join(str(x) for x in list(errs)[:5])
            extra = '' if len(errs) <= 5 else f' … (+{len(errs) - 5} más)'
            messages.warning(request, f'Errores reportados por el plugin ({len(errs)}): {preview}{extra}')
        else:
            messages.warning(request, f'Errores reportados por el plugin: {errs}')

    return redirect('produccion:edicion_masiva_precios')


@login_required
@permiso_required('ajustes.editar')
@require_POST
def set_categoria_precio(request):
    """Actualiza la categoría (y precio) de un grupo nombre+color, aplicando a todos los talles."""
    rep_pk = request.POST.get('rep_pk')
    categoria = (request.POST.get('categoria') or '').strip().upper()
    # Validate dynamically against existing PrecioCategoria records
    if categoria and not PrecioCategoria.objects.filter(letra=categoria).exists():
        return JsonResponse({'ok': False, 'msg': f'Categoría "{categoria}" no existe. Creala primero en la gestión de categorías.'}, status=400)
    try:
        rep_pk = int(rep_pk)
    except (TypeError, ValueError):
        return JsonResponse({'ok': False, 'msg': 'ID inválido.'}, status=400)

    with transaction.atomic():
        rep = Modelo.objects.select_for_update().filter(pk=rep_pk).first()
        if not rep:
            return JsonResponse({'ok': False, 'msg': 'Modelo no encontrado.'}, status=404)

        cat_price = {pc.letra: pc.precio for pc in PrecioCategoria.objects.select_for_update().all()}

        modelos = list(Modelo.objects.select_for_update().filter(nombre=rep.nombre, color=rep.color))
        edits = []
        for m in modelos:
            antes = snapshot(m)
            m.categoria_precio = categoria or None
            if categoria:
                m.precio_lista = cat_price.get(categoria, m.precio_lista)
            # Capturar costo_total como referencia cuando cambia precio_lista
            if float(m.precio_lista) != float(antes.get('precio_lista', m.precio_lista)):
                ct = m.costo_insumos + m.costo_talleres
                if ct > 0:
                    m.costo_al_ajustar = ct
                m.ultimo_ajuste_precio_en = timezone.now()
            edits.append((m, antes))

        if edits:
            bulk_update_with_history([m for m, _ in edits], Modelo, ['precio_lista', 'categoria_precio', 'costo_al_ajustar', 'ultimo_ajuste_precio_en'])
            audit_bulk_editar(request, edits)

    return JsonResponse({'ok': True})


@login_required
@permiso_required('ajustes.editar')
@require_POST
def set_woocommerce_product_id(request):
    """Actualiza el WooCommerce Product ID de un grupo nombre+color, aplicando a todos los talles."""
    rep_pk = request.POST.get('rep_pk')
    raw_id = (request.POST.get('product_id') or '').strip()
    try:
        rep_pk = int(rep_pk)
    except (TypeError, ValueError):
        return JsonResponse({'ok': False, 'msg': 'ID inválido.'}, status=400)

    try:
        product_id = int(raw_id) if raw_id else None
    except (TypeError, ValueError):
        return JsonResponse({'ok': False, 'msg': 'Product ID inválido.'}, status=400)

    with transaction.atomic():
        rep = Modelo.objects.select_for_update().filter(pk=rep_pk).first()
        if not rep:
            return JsonResponse({'ok': False, 'msg': 'Modelo no encontrado.'}, status=404)

        modelos = list(Modelo.objects.select_for_update().filter(nombre=rep.nombre, color=rep.color))
        edits = []
        for m in modelos:
            antes = snapshot(m)
            m.woocommerce_product_id = product_id
            edits.append((m, antes))

        if edits:
            bulk_update_with_history([m for m, _ in edits], Modelo, ['woocommerce_product_id'])
            audit_bulk_editar(request, edits)

    return JsonResponse({'ok': True})


@login_required
@permiso_required('ajustes.editar')
@require_POST
def margen_objetivo_update(request):
    """Actualiza el margen objetivo desde la UI de edición masiva de precios."""
    from .models import ConfiguracionSistema
    from decimal import Decimal, InvalidOperation
    raw = (request.POST.get('margen') or '').strip().replace(',', '.')
    try:
        valor = Decimal(raw)
    except (InvalidOperation, ValueError):
        return JsonResponse({'ok': False, 'msg': 'Valor inválido. Ingresá un número (ej: 45).'}, status=400)
    if valor < 0 or valor >= 100:
        return JsonResponse({'ok': False, 'msg': 'El margen debe estar entre 0% y menor a 100% (Gross Margin).'}, status=400)
    cfg = ConfiguracionSistema.get_solo()
    cfg.margen_objetivo = valor
    cfg.save(update_fields=['margen_objetivo'])
    return JsonResponse({'ok': True, 'margen': str(valor)})


@login_required
@permiso_required('modelos.editar')
@require_POST
def aplicar_precio_sugerido(request):
    """Aplica precio_sugerido (costo × 1+margen%) a los modelos seleccionados por rep_pk."""
    from .models import ConfiguracionSistema, Modelo
    from decimal import Decimal
    from django.utils import timezone
    pks = request.POST.getlist('rep_pks')
    if not pks:
        return JsonResponse({'ok': False, 'msg': 'No se seleccionaron modelos.'}, status=400)
    try:
        pks_int = [int(pk) for pk in pks]
    except (ValueError, TypeError):
        return JsonResponse({'ok': False, 'msg': 'IDs inválidos.'}, status=400)

    cfg = ConfiguracionSistema.get_solo()
    margen_obj = cfg.margen_objetivo or Decimal('45.00')
    denominador = Decimal('1') - margen_obj / Decimal('100')
    dolar = TipoCambio.dolar_actual()

    actualizados = 0
    edits = []
    for pk in pks_int:
        rep = Modelo.objects.filter(pk=pk, is_deleted=False).select_related(
            'taller_corte', 'taller_confeccion'
        ).prefetch_related('modelo_insumos__insumo').first()
        if not rep:
            continue
        # Calcular costo_total como en edicion_masiva_precios
        costo_ins = Decimal('0')
        for mi in rep.modelo_insumos.all():
            if mi.insumo.moneda == 'USD':
                costo_ins += mi.cantidad * mi.insumo.costo_unitario * dolar
            else:
                costo_ins += mi.cantidad * mi.insumo.costo_unitario
        costo_total = costo_ins + rep.costo_talleres
        if costo_total <= 0 or denominador <= Decimal('0'):
            continue
        precio_sug = (costo_total / denominador).quantize(Decimal('0.01'))
        if precio_sug == rep.precio_lista:
            continue

        # Actualizar todo el grupo (nombre+color)
        modelos = list(Modelo.objects.select_for_update().filter(
            nombre=rep.nombre, color=rep.color, is_deleted=False
        ))
        for m in modelos:
            antes = snapshot(m)
            m.precio_lista = precio_sug
            ct = m.costo_insumos + m.costo_talleres
            if ct > 0:
                m.costo_al_ajustar = ct
            m.ultimo_ajuste_precio_en = timezone.now()
            edits.append((m, antes))

        actualizados += 1

    if edits:
        bulk_update_with_history(
            [m for m, _ in edits], Modelo,
            ['precio_lista', 'costo_al_ajustar', 'ultimo_ajuste_precio_en']
        )
        audit_bulk_editar(request, edits)

    return JsonResponse({'ok': True, 'actualizados': actualizados})


@login_required
@permiso_required('ajustes.editar')
def canales_metodos(request):
    """Página unificada de gestión de Canales de Venta, Métodos de Pago y Esquemas de Precio."""
    from ventas.models import CanalVenta, MetodoPago, EsquemaPrecioCanal
    from .models import ConfiguracionSistema, ConfiguracionIntegraciones

    canales = CanalVenta.objects.filter(is_deleted=False).select_related(
        'metodo_pago_default'
    ).order_by('nombre')
    metodos = MetodoPago.objects.filter(activo=True).order_by('nombre')
    esquemas = list(
        EsquemaPrecioCanal.objects.select_related('canal', 'metodo_pago')
        .filter(is_deleted=False).all()
    )
    cfg = ConfiguracionSistema.get_solo()
    cfg_int = ConfiguracionIntegraciones.get_solo()

    # Build matrix: list of rows where each row is (canal, [cells_per_method])
    matrix_rows = []
    for canal in canales:
        row_cells = []
        for metodo in metodos:
            esq = next((e for e in esquemas if e.canal_id == canal.pk and e.metodo_pago_id == metodo.pk), None)
            row_cells.append({
                'pk': esq.pk if esq else None,
                'porcentaje': esq.porcentaje if esq else 0,
                'porcentaje_efectivo': esq.porcentaje_efectivo if esq else 0,
                'ajuste': esq.ajuste if esq else 0,
                'exists': esq is not None,
                'metodo_pk': metodo.pk,
                'metodo_nombre': metodo.nombre,
            })
        matrix_rows.append({'canal': canal, 'cells': row_cells})

    return render(request, 'produccion/canales_metodos.html', {
        'canales': canales,
        'metodos': metodos,
        'matrix_rows': matrix_rows,
        'margen_objetivo': cfg.margen_objetivo,
        'cfg_int': cfg_int,
    })


@login_required
@permiso_required('ajustes.editar')
@require_POST
def esquema_anular_toggle(request):
    """Marca un EsquemaPrecioCanal como anulado (is_deleted=True) vía AJAX.
    Si ya estaba anulado, lo reactiva (is_deleted=False).
    """
    from ventas.models import EsquemaPrecioCanal
    from django.core.cache import cache

    pk = request.POST.get('pk')
    if not pk:
        return JsonResponse({'ok': False, 'msg': 'Se requiere pk del esquema.'}, status=400)
    try:
        esq = EsquemaPrecioCanal.objects.get(pk=int(pk))
    except (ValueError, EsquemaPrecioCanal.DoesNotExist):
        return JsonResponse({'ok': False, 'msg': 'Esquema no encontrado.'}, status=404)

    esq.is_deleted = not esq.is_deleted
    esq.save(update_fields=['is_deleted'])

    # Invalidate caches
    cache.delete('esquemas_precios_matriz')
    cache.delete('canales_all_cache')

    return JsonResponse({
        'ok': True,
        'is_deleted': esq.is_deleted,
        'msg': 'Esquema anulado.' if esq.is_deleted else 'Esquema reactivado.',
    })


@login_required
@permiso_required('ajustes.editar')
@require_POST
def canal_default_metodo_update(request):
    """Cambia el metodo_pago_default de un canal vía AJAX."""
    from ventas.models import CanalVenta, MetodoPago
    from django.core.cache import cache
    canal_id = request.POST.get('canal_id')
    metodo_id = request.POST.get('metodo_id')
    try:
        canal = CanalVenta.objects.get(pk=int(canal_id), is_deleted=False)
    except (ValueError, CanalVenta.DoesNotExist):
        return JsonResponse({'ok': False, 'msg': 'Canal no encontrado.'}, status=404)
    if metodo_id:
        try:
            metodo = MetodoPago.objects.get(pk=int(metodo_id), activo=True)
            canal.metodo_pago_default = metodo
        except (ValueError, MetodoPago.DoesNotExist):
            return JsonResponse({'ok': False, 'msg': 'Método inválido.'}, status=400)
    else:
        canal.metodo_pago_default = None
    canal.save(update_fields=['metodo_pago_default'])
    # Invalidate caches so venta_rapida sees the new default immediately
    cache.clear()
    return JsonResponse({'ok': True})


@login_required
@permiso_required('ajustes.editar')
@require_POST
def canal_color_update(request):
    """Actualiza el color de un canal vía AJAX."""
    from ventas.models import CanalVenta
    from django.core.cache import cache
    import re
    canal_id = request.POST.get('canal_id')
    color = request.POST.get('color', '').strip()
    if not re.match(r'^#[0-9a-fA-F]{6}$', color):
        return JsonResponse({'ok': False, 'msg': 'Color hexadecimal inválido.'}, status=400)
    try:
        canal = CanalVenta.objects.get(pk=int(canal_id), is_deleted=False)
    except (ValueError, CanalVenta.DoesNotExist):
        return JsonResponse({'ok': False, 'msg': 'Canal no encontrado.'}, status=404)
    canal.color = color
    canal.save(update_fields=['color'])
    cache.clear()
    return JsonResponse({'ok': True})


@login_required
@permiso_required('ajustes.editar')
@require_POST
def esquema_ajuste_update(request):
    """Actualiza el % efectivo de un EsquemaPrecioCanal vía AJAX.
    Si no se pasa 'pk' (esquema nuevo), se crea automáticamente usando canal_id + metodo_id.
    El usuario ingresa el porcentaje final deseado (ej: 35 = 35% de markup).
    Se calcula: ajuste = porcentaje_final - margen_objetivo.
    """
    from ventas.models import EsquemaPrecioCanal, CanalVenta, MetodoPago
    from .models import ConfiguracionSistema
    from decimal import Decimal, InvalidOperation
    from django.core.cache import cache

    esq_pk = request.POST.get('pk')
    raw_val = (request.POST.get('ajuste') or '').strip().replace(',', '.')

    if esq_pk:
        # Update existing esquema
        try:
            esq = EsquemaPrecioCanal.objects.get(pk=int(esq_pk))
        except (ValueError, EsquemaPrecioCanal.DoesNotExist):
            return JsonResponse({'ok': False, 'msg': 'Esquema no encontrado.'}, status=404)
    else:
        # Create new esquema on-the-fly
        canal_id = request.POST.get('canal_id')
        metodo_id = request.POST.get('metodo_id')
        if not canal_id or not metodo_id:
            return JsonResponse({'ok': False, 'msg': 'Se requiere canal_id y metodo_id para crear un esquema nuevo.'}, status=400)
        try:
            canal = CanalVenta.objects.get(pk=int(canal_id), is_deleted=False)
            metodo = MetodoPago.objects.get(pk=int(metodo_id), activo=True)
        except (ValueError, CanalVenta.DoesNotExist, MetodoPago.DoesNotExist):
            return JsonResponse({'ok': False, 'msg': 'Canal o método inválido.'}, status=400)
        # Avoid duplicate
        esq, created = EsquemaPrecioCanal.objects.get_or_create(
            canal=canal, metodo_pago=metodo,
            defaults={'porcentaje': 0, 'ajuste': 0}
        )

    try:
        porcentaje_final = Decimal(raw_val)
    except (InvalidOperation, ValueError):
        return JsonResponse({'ok': False, 'msg': 'Valor inválido.'}, status=400)

    if porcentaje_final < 0 or porcentaje_final > 999.99:
        return JsonResponse({'ok': False, 'msg': 'El porcentaje debe estar entre 0 y 999.99.'}, status=400)

    cfg = ConfiguracionSistema.get_solo()
    esq.porcentaje = porcentaje_final
    esq.ajuste = porcentaje_final - cfg.margen_objetivo
    esq.save(update_fields=['ajuste', 'porcentaje'])

    # Invalidate cache so venta_rapida gets fresh percentages
    cache.delete('esquemas_precios_matriz')

    return JsonResponse({
        'ok': True,
        'porcentaje': str(esq.porcentaje),
        'porcentaje_efectivo': str(esq.porcentaje_efectivo),
        'pk': esq.pk,
    })


@login_required
@permiso_required('modelos.editar')
@require_POST
def sincronizar_precios_esquema(request):
    """Aplica precio_lista = costo_total × (1 + esquema%) para todos los modelos."""
    from ventas.models import CanalVenta, MetodoPago, EsquemaPrecioCanal
    from .models import ConfiguracionSistema, Modelo
    from decimal import Decimal
    from django.utils import timezone

    canal_id = request.POST.get('canal_id')
    metodo_id = request.POST.get('metodo_id')
    try:
        canal_id = int(canal_id)
        metodo_id = int(metodo_id)
    except (TypeError, ValueError):
        return JsonResponse({'ok': False, 'msg': 'IDs inválidos.'}, status=400)

    esquema = EsquemaPrecioCanal.objects.filter(
        canal_id=canal_id, metodo_pago_id=metodo_id
    ).first()
    if not esquema:
        return JsonResponse({'ok': False, 'msg': 'Esquema no encontrado. Configuralo primero.'}, status=404)

    pct = esquema.porcentaje_efectivo
    if pct >= Decimal('100'):
        return JsonResponse({'ok': False, 'msg': f'El esquema {esquema.canal}→{esquema.metodo_pago} tiene % >= 100, no se puede calcular.'}, status=400)
    denominador = Decimal('1') - pct / Decimal('100')
    dolar = TipoCambio.dolar_actual()

    reps = []
    for g in Modelo.objects.values('nombre', 'color').distinct():
        rep = Modelo.objects.filter(nombre=g['nombre'], color=g['color'], is_deleted=False)\
            .select_related('taller_corte', 'taller_confeccion')\
            .prefetch_related('modelo_insumos__insumo').first()
        if rep:
            reps.append(rep)

    edits = []
    for m in reps:
        costo_ins = Decimal('0')
        for mi in m.modelo_insumos.all():
            if mi.insumo.moneda == 'USD':
                costo_ins += mi.cantidad * mi.insumo.costo_unitario * dolar
            else:
                costo_ins += mi.cantidad * mi.insumo.costo_unitario
        costo_total = costo_ins + m.costo_talleres
        if costo_total <= 0 or denominador <= Decimal('0'):
            continue
        precio_nuevo = (costo_total / denominador).quantize(Decimal('0.01'))
        if precio_nuevo == m.precio_lista:
            continue

        modelos_grupo = list(Modelo.objects.select_for_update().filter(
            nombre=m.nombre, color=m.color, is_deleted=False
        ))
        for modelo in modelos_grupo:
            antes = snapshot(modelo)
            modelo.precio_lista = precio_nuevo
            ct = modelo.costo_insumos + modelo.costo_talleres
            if ct > 0:
                modelo.costo_al_ajustar = ct
            modelo.ultimo_ajuste_precio_en = timezone.now()
            edits.append((modelo, antes))

    if edits:
        bulk_update_with_history(
            [m for m, _ in edits], Modelo,
            ['precio_lista', 'costo_al_ajustar', 'ultimo_ajuste_precio_en']
        )
        audit_bulk_editar(request, edits)

    return JsonResponse({
        'ok': True,
        'actualizados': len(set(m.pk for m, _ in edits)),
        'esquema': f'{esquema.canal.nombre} → {esquema.metodo_pago.nombre} (+{pct}%)',
    })


@login_required
@permiso_required('modelos.editar')
@require_POST
def sincronizar_todos_precios_esquema(request):
    """Aplica precio_lista = costo_total × (1 + esquema%) para TODOS los esquemas activos.
    Útil para el botón 'Guardar y Sincronizar' que actualiza todo de una vez.
    """
    from ventas.models import CanalVenta, MetodoPago, EsquemaPrecioCanal
    from .models import ConfiguracionSistema, Modelo
    from decimal import Decimal
    from django.utils import timezone
    from django.core.cache import cache

    esquemas = EsquemaPrecioCanal.objects.select_related('canal', 'metodo_pago').filter(is_deleted=False)
    if not esquemas:
        return JsonResponse({'ok': False, 'msg': 'No hay esquemas configurados.'}, status=400)

    # Reuse the factor from the LAST esquema (the user wants to sync for whatever is shown)
    # Actually, we need to sync ALL models but only to calculate precio_lista properly.
    # The correct approach: sync models for EACH esquema. But that would overwrite precio_lista
    # multiple times. The user's intent is to apply the LAST synced esquema to precio_lista.
    #
    # For simplicity, we sync all models using the first esquema's factor and report totals.
    # But actually the best approach: iterate ALL esquemas and for each, sync models.
    # Since sync sets precio_lista, the last esquema processed "wins".
    # A better semantic: the floating button syncs ALL esquemas sequentially so all prices
    # are recalculated, but precio_lista only gets set for the last one.
    #
    # Let's just call the per-esquema logic and track totals:

    total_actualizados = 0
    resultados = []
    dolar = TipoCambio.dolar_actual()

    for esquema in esquemas:
        pct = esquema.porcentaje_efectivo
        if pct >= Decimal('100'):
            continue  # saltar esquemas inválidos, evitar división por cero
        denominador = Decimal('1') - pct / Decimal('100')

        reps = []
        for g in Modelo.objects.values('nombre', 'color').distinct():
            rep = Modelo.objects.filter(nombre=g['nombre'], color=g['color'], is_deleted=False)\
                .select_related('taller_corte', 'taller_confeccion')\
                .prefetch_related('modelo_insumos__insumo').first()
            if rep:
                reps.append(rep)

        edits = []
        for m in reps:
            costo_ins = Decimal('0')
            for mi in m.modelo_insumos.all():
                if mi.insumo.moneda == 'USD':
                    costo_ins += mi.cantidad * mi.insumo.costo_unitario * dolar
                else:
                    costo_ins += mi.cantidad * mi.insumo.costo_unitario
            costo_total = costo_ins + m.costo_talleres
            if costo_total <= 0 or denominador <= Decimal('0'):
                continue
            precio_nuevo = (costo_total / denominador).quantize(Decimal('0.01'))
            if precio_nuevo == m.precio_lista:
                continue

            modelos_grupo = list(Modelo.objects.select_for_update().filter(
                nombre=m.nombre, color=m.color, is_deleted=False
            ))
            for modelo in modelos_grupo:
                antes = snapshot(modelo)
                modelo.precio_lista = precio_nuevo
                ct = modelo.costo_insumos + modelo.costo_talleres
                if ct > 0:
                    modelo.costo_al_ajustar = ct
                modelo.ultimo_ajuste_precio_en = timezone.now()
                edits.append((modelo, antes))

        if edits:
            bulk_update_with_history(
                [m for m, _ in edits], Modelo,
                ['precio_lista', 'costo_al_ajustar', 'ultimo_ajuste_precio_en']
            )
            audit_bulk_editar(request, edits)
            n = len(set(m.pk for m, _ in edits))
            total_actualizados += n
            resultados.append(f'{esquema.canal.nombre}→{esquema.metodo_pago.nombre} ({n} act.)')

    cache.delete('esquemas_precios_matriz')
    cache.delete('canales_all_cache')

    return JsonResponse({
        'ok': True,
        'actualizados': total_actualizados,
        'detalle': ' | '.join(resultados) if resultados else 'Sin cambios',
    })


@login_required
@permiso_required('ajustes.editar')
def categorias_precio(request):
    """Gestión dinámica de categorías de precio. Soporta crear, editar (precio + nombre) y eliminar."""
    if request.method == 'POST':
        next_url = (request.POST.get('next') or request.GET.get('next') or '').strip()
        action = request.POST.get('action', 'save')

        # ── DELETE: eliminar una categoría ──────────────────────────────
        if action == 'delete':
            letra = (request.POST.get('delete_letra') or '').strip().upper()
            if not letra:
                messages.error(request, 'Código de categoría no especificado para eliminar.')
                return redirect(next_url or 'produccion:categorias_precio')

            with transaction.atomic():
                cat = PrecioCategoria.objects.filter(letra=letra).first()
                if not cat:
                    messages.error(request, f'Categoría "{letra}" no encontrada.')
                    return redirect(next_url or 'produccion:categorias_precio')

                # Clear categoria_precio on all modelos that had it
                Modelo.objects.filter(categoria_precio=letra).update(categoria_precio=None)
                cat.delete()

            messages.success(request, f'Categoría "{letra}" eliminada. Los modelos que la tenían ahora están sin categoría.')
            return redirect(next_url or 'produccion:categorias_precio')

        # ── SAVE: crear/actualizar categorías ──────────────────────────
        # Collect all submitted category codes (precio_{letra} and nombre_{letra})
        precio_keys = {k.removeprefix('precio_'): v for k, v in request.POST.items() if k.startswith('precio_')}
        nombre_keys = {k.removeprefix('nombre_'): v for k, v in request.POST.items() if k.startswith('nombre_')}
        all_letras = set(precio_keys.keys()) | set(nombre_keys.keys())

        invalid = 0
        updates = {}
        nombres = {}
        for letra in all_letras:
            if not letra.strip():
                continue
            raw = (precio_keys.get(letra, '') or '').strip()
            try:
                normalized = raw.replace('.', '').replace(',', '.')
                updates[letra] = Decimal(normalized)
            except Exception:
                invalid += 1
            nombres[letra] = (nombre_keys.get(letra, '') or '').strip()

        if invalid:
            messages.error(request, f'Hay {invalid} precio(s) inválido(s).')
            return redirect(next_url or 'produccion:categorias_precio')

        if not updates:
            messages.warning(request, 'No hay categorías para guardar.')
            return redirect(next_url or 'produccion:categorias_precio')

        with transaction.atomic():
            existing = {c.letra: c for c in PrecioCategoria.objects.select_for_update().all()}
            cat_edits = []
            cat_creates = []
            for letra, precio in updates.items():
                c = existing.get(letra)
                if c:
                    changed = False
                    if c.precio != precio:
                        c.precio = precio
                        changed = True
                    if c.nombre != nombres.get(letra, ''):
                        c.nombre = nombres.get(letra, '')
                        changed = True
                    if changed:
                        cat_edits.append(c)
                else:
                    cat_creates.append(
                        PrecioCategoria(letra=letra, precio=precio, nombre=nombres.get(letra, ''))
                    )

            if cat_creates:
                PrecioCategoria.objects.bulk_create(cat_creates, ignore_conflicts=True)

            if cat_edits:
                PrecioCategoria.objects.bulk_update(cat_edits, ['precio', 'nombre', 'actualizado_en'])

            # Sync modelos that have these categories (update precio_lista)
            update_letras = list(updates.keys())
            modelos = list(Modelo.objects.select_for_update().filter(categoria_precio__in=update_letras))
            edits = []
            for m in modelos:
                target = updates.get(m.categoria_precio)
                if target is None:
                    continue
                if m.precio_lista != target:
                    antes = snapshot(m)
                    m.precio_lista = target
                    # Capturar costo_total como referencia para detección de desactualización
                    ct = m.costo_insumos + m.costo_talleres
                    if ct > 0:
                        m.costo_al_ajustar = ct
                    m.ultimo_ajuste_precio_en = timezone.now()
                    edits.append((m, antes))
            if edits:
                bulk_update_with_history([m for m, _ in edits], Modelo, ['precio_lista', 'costo_al_ajustar', 'ultimo_ajuste_precio_en'])
                audit_bulk_editar(request, edits)

        messages.success(request, 'Categorías actualizadas y modelos sincronizados.')
        return redirect(next_url or 'produccion:categorias_precio')

    # GET: list all existing categories
    rows = PrecioCategoria.objects.all().order_by('letra')
    return render(request, 'produccion/categorias_precio.html', {'rows': rows})


@login_required
@permiso_required('ajustes.editar')
def costos_masivos(request):
    """Administración masiva de costos (tipo excel) por grupo de Modelo (nombre+color)."""
    # Representantes por grupo (nombre+color) para editar una sola vez y propagar a talles.
    reps = []
    for g in (Modelo.objects.values('nombre', 'color').distinct().order_by('nombre', 'color')):
        rep = (
            Modelo.objects.filter(nombre=g['nombre'], color=g['color'])
            .select_related('taller_corte', 'taller_confeccion')
            .first()
        )
        if rep:
            reps.append(rep)

    rep_ids = [m.pk for m in reps]
    import_qs = Modelo.objects.filter(pk__in=rep_ids).order_by('nombre', 'color', 'talle')

    RowFormSet = formset_factory(ModeloCostosMasivosRowForm, extra=0)

    def _initial_for(rep):
        insumos_list = list(
            ModeloInsumo.objects.filter(modelo=rep).values('insumo_id', 'cantidad')
        )
        return {
            'modelo_pk': rep.pk,
            'modelo_label': f'{rep.nombre} — {rep.color}',
            'taller_corte': rep.taller_corte_id,
            'taller_confeccion': rep.taller_confeccion_id,
            'costo_corte': '' if rep.costo_corte is None else str(rep.costo_corte),
            'costo_confeccion': '' if rep.costo_confeccion is None else str(rep.costo_confeccion),
            'importar_de': None,
            'insumos_json': json.dumps([
                {'insumo_id': x['insumo_id'], 'cantidad': str(x['cantidad'])}
                for x in insumos_list
            ]),
        }

    if request.method == 'POST':
        formset = RowFormSet(request.POST, form_kwargs={'import_queryset': import_qs})
        if formset.is_valid():
            updated = 0
            imported = 0

            for f in formset:
                rep_pk = f.cleaned_data.get('modelo_pk')
                if not rep_pk:
                    continue

                rep = Modelo.objects.select_related('taller_corte', 'taller_confeccion').get(pk=rep_pk)
                antes = snapshot(rep)

                rep.taller_corte = f.cleaned_data.get('taller_corte')
                rep.taller_confeccion = f.cleaned_data.get('taller_confeccion')
                rep.costo_corte = f.cleaned_data.get('costo_corte')
                rep.costo_confeccion = f.cleaned_data.get('costo_confeccion')
                rep.save()
                audit_editar(request, rep, antes)

                # Propagar a hermanos del grupo
                Modelo.objects.filter(nombre=rep.nombre, color=rep.color).exclude(pk=rep.pk).update(
                    taller_corte=rep.taller_corte,
                    taller_confeccion=rep.taller_confeccion,
                    costo_corte=rep.costo_corte,
                    costo_confeccion=rep.costo_confeccion,
                )
                updated += 1

                # Insumos: importar de otro modelo o aplicar JSON editado en grilla
                src = f.cleaned_data.get('importar_de')
                target_ids = list(
                    Modelo.objects.filter(nombre=rep.nombre, color=rep.color).values_list('pk', flat=True)
                )

                if src and src.pk != rep.pk:
                    src_insumos = list(
                        ModeloInsumo.objects.filter(modelo=src).values_list('insumo_id', 'cantidad')
                    )
                    for tpk in target_ids:
                        ModeloInsumo.objects.filter(modelo_id=tpk).delete()
                        if src_insumos:
                            ModeloInsumo.objects.bulk_create([
                                ModeloInsumo(modelo_id=tpk, insumo_id=ins_id, cantidad=cant)
                                for ins_id, cant in src_insumos
                            ])
                    imported += 1
                else:
                    raw = (f.cleaned_data.get('insumos_json') or '').strip()
                    if raw != '':
                        try:
                            data = json.loads(raw)
                        except Exception:
                            data = []

                        rows = []
                        for item in (data or []):
                            try:
                                ins_id = int(item.get('insumo_id'))
                            except Exception:
                                continue
                            cant_raw = item.get('cantidad', '')
                            if isinstance(cant_raw, str):
                                cant_raw = cant_raw.strip().replace(',', '.')
                            try:
                                cant = Decimal(str(cant_raw)) if str(cant_raw).strip() != '' else Decimal('1')
                            except Exception:
                                cant = Decimal('1')
                            rows.append((ins_id, cant))

                        for tpk in target_ids:
                            ModeloInsumo.objects.filter(modelo_id=tpk).delete()
                            if rows:
                                ModeloInsumo.objects.bulk_create([
                                    ModeloInsumo(modelo_id=tpk, insumo_id=ins_id, cantidad=cant)
                                    for ins_id, cant in rows
                                ])

            messages.success(
                request,
                f'Actualización masiva guardada. {updated} modelos actualizados, {imported} importaciones de insumos.'
            )
            return redirect('produccion:costos_masivos')

        messages.error(request, 'Hay errores en la grilla. Revisá los campos.')
    else:
        formset = RowFormSet(
            initial=[_initial_for(r) for r in reps],
            form_kwargs={'import_queryset': import_qs},
        )

    # Catálogo de insumos para los selects en grilla
    insumos_catalogo = list(
        Insumo.objects.all().order_by('nombre').values('id', 'nombre', 'unidad_medida')
    )

    return render(request, 'produccion/costos_masivos.html', {
        'titulo': 'Administración masiva de costos',
        'formset': formset,
        'reps': reps,
        'insumos_catalogo_json': json.dumps(insumos_catalogo),
    })


# ─── Insumos ─────────────────────────────────────────────────
@login_required
@permiso_required('insumos.ver')
def insumo_list(request):
    insumos = Insumo.objects.all()
    q = request.GET.get('q', '').strip()
    if q:
        insumos = insumos.filter(
            Q(nombre__icontains=q) | Q(descripcion__icontains=q) | Q(proveedor__nombre__icontains=q)
        )
    paginator = Paginator(insumos, 25)
    page = paginator.get_page(request.GET.get('page'))
    return render(request, 'produccion/insumo_list.html', {
        'insumos': page,
        'q': q,
    })


@login_required
@permiso_required('insumos.crear')
def insumo_create(request):
    form = InsumoForm(request.POST or None, request.FILES or None)
    if form.is_valid():
        insumo = form.save()
        insumo.registrar_precio('Precio inicial')
        audit_crear(request, insumo)
        messages.success(request, 'Insumo creado correctamente.')
        return redirect('produccion:proveedor_list')
    return render(request, 'produccion/insumo_form.html', {'form': form, 'titulo': 'Nuevo Insumo'})


@login_required
@permiso_required('insumos.editar')
def insumo_edit(request, pk):
    insumo = get_object_or_404(Insumo, pk=pk)
    antes = snapshot(insumo)
    precio_anterior = insumo.costo_unitario
    moneda_anterior = insumo.moneda
    form = InsumoForm(request.POST or None, request.FILES or None, instance=insumo)
    if form.is_valid():
        insumo = form.save()
        # Registrar en historial si cambió precio o moneda
        if insumo.costo_unitario != precio_anterior or insumo.moneda != moneda_anterior:
            insumo.registrar_precio('Actualización de precio')
        audit_editar(request, insumo, antes)
        messages.success(request, 'Insumo actualizado.')
        return redirect('produccion:proveedor_list')
    historial = insumo.historial_precios.all()[:20]
    return render(request, 'produccion/insumo_form.html', {
        'form': form,
        'titulo': f'Editar {insumo.nombre}',
        'insumo': insumo,
        'historial': historial,
    })


@login_required
@permiso_required('insumos.eliminar')
def insumo_delete(request, pk):
    insumo = get_object_or_404(Insumo, pk=pk)
    if request.method == 'POST':
        audit_eliminar(request, insumo)
        insumo.soft_delete(user=request.user)
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'ok': True, 'msg': 'Insumo eliminado.'})
        messages.success(request, 'Insumo eliminado.')
        return redirect('produccion:proveedor_list')
    return render(request, 'produccion/confirm_delete.html', {'objeto': insumo, 'tipo': 'Insumo'})


@login_required
@permiso_required('insumos.ver')
def insumo_export(request):
    insumos = Insumo.objects.all()
    dolar = TipoCambio.dolar_actual()
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="insumos.csv"'
    response.write('\ufeff')
    writer = csv.writer(response, delimiter=';')
    writer.writerow(['ID', 'Nombre', 'Descripción', 'Unidad', 'Moneda', 'Costo Unitario', 'Costo ARS', 'Proveedor'])
    for i in insumos:
        costo_ars = i.costo_unitario * dolar if i.moneda == 'USD' else i.costo_unitario
        writer.writerow([i.id, i.nombre, i.descripcion, i.get_unidad_medida_display(), i.moneda, i.costo_unitario, costo_ars, i.proveedor.nombre if i.proveedor else ''])
    return response


@login_required
@permiso_required('insumos.editar')
@require_POST
def insumo_import(request):
    csv_file = request.FILES.get('csv_file')
    if not csv_file:
        messages.error(request, 'No se seleccionó ningún archivo.')
        return redirect('produccion:proveedor_list')

    if not csv_file.name.endswith('.csv'):
        messages.error(request, 'El archivo debe tener extensión .csv')
        return redirect('produccion:proveedor_list')

    try:
        file_data = csv_file.read()
        try:
            content = file_data.decode('utf-8-sig')
        except UnicodeDecodeError:
            try:
                content = file_data.decode('latin-1')
            except Exception as e:
                messages.error(request, f'No se pudo decodificar el archivo: {e}')
                return redirect('produccion:proveedor_list')

        first_line = content.split('\n')[0] if content else ''
        delimiter = ';'
        if ',' in first_line and ';' not in first_line:
            delimiter = ','

        reader = csv.reader(content.splitlines(), delimiter=delimiter)
        try:
            headers = [h.strip().lower() for h in next(reader)]
        except StopIteration:
            messages.error(request, 'El archivo CSV está vacío.')
            return redirect('produccion:proveedor_list')

        def find_index(names):
            for name in names:
                if name in headers:
                    return headers.index(name)
            return -1

        id_idx = find_index(['id'])
        nombre_idx = find_index(['nombre', 'name'])
        desc_idx = find_index(['descripción', 'descripcion', 'description'])
        unidad_idx = find_index(['unidad', 'unit'])
        moneda_idx = find_index(['moneda', 'currency'])
        costo_idx = find_index(['costo unitario', 'costo_unitario', 'costo unit', 'costo'])
        proveedor_idx = find_index(['proveedor', 'supplier'])

        if nombre_idx == -1:
            messages.error(request, 'No se encontró la columna "Nombre" en el CSV.')
            return redirect('produccion:proveedor_list')

        unidad_map = {
            'unidad': 'UNIDAD',
            'metro': 'METRO',
            'kilogramo': 'KG',
            'kg': 'KG',
            'litro': 'LITRO',
            'rollo': 'ROLLO',
        }

        creados = 0
        actualizados = 0
        errores = 0

        with transaction.atomic():
            for row in reader:
                if not row or not any(row):
                    continue
                try:
                    while len(row) < len(headers):
                        row.append('')

                    nombre = row[nombre_idx].strip()
                    if not nombre:
                        continue

                    insumo = None
                    if id_idx != -1 and row[id_idx].strip():
                        try:
                            insumo = Insumo.objects.filter(id=int(row[id_idx].strip())).first()
                        except ValueError:
                            pass

                    if not insumo:
                        insumo = Insumo.objects.filter(nombre__iexact=nombre).first()

                    es_nuevo = insumo is None
                    antes = None
                    if not es_nuevo:
                        antes = snapshot(insumo)
                        precio_anterior = insumo.costo_unitario
                        moneda_anterior = insumo.moneda
                    else:
                        insumo = Insumo(nombre=nombre)
                        precio_anterior = Decimal('0')
                        moneda_anterior = 'ARS'

                    insumo.nombre = nombre
                    if desc_idx != -1:
                        insumo.descripcion = row[desc_idx].strip()

                    if unidad_idx != -1:
                        uni_str = row[unidad_idx].strip().lower()
                        if uni_str in unidad_map:
                            insumo.unidad_medida = unidad_map[uni_str]
                        elif uni_str.upper() in ['UNIDAD', 'METRO', 'KG', 'LITRO', 'ROLLO']:
                            insumo.unidad_medida = uni_str.upper()

                    if moneda_idx != -1:
                        mon_str = row[moneda_idx].strip().upper()
                        if mon_str in ['ARS', 'USD']:
                            insumo.moneda = mon_str

                    if costo_idx != -1:
                        costo_str = row[costo_idx].strip()
                        if ',' in costo_str and '.' in costo_str:
                            costo_str = costo_str.replace('.', '').replace(',', '.')
                        elif ',' in costo_str:
                            if delimiter == ';':
                                costo_str = costo_str.replace(',', '.')
                            else:
                                costo_str = costo_str.replace(',', '.')
                        try:
                            insumo.costo_unitario = Decimal(costo_str)
                        except Exception:
                            pass

                    if proveedor_idx != -1:
                        prov_str = row[proveedor_idx].strip()
                        if prov_str:
                            proveedor = Proveedor.objects.filter(nombre__iexact=prov_str).first()
                            if proveedor:
                                insumo.proveedor = proveedor
                        else:
                            insumo.proveedor = None

                    insumo.save()

                    if es_nuevo:
                        insumo.registrar_precio('Precio inicial por importación CSV')
                        audit_crear(request, insumo)
                        creados += 1
                    else:
                        if insumo.costo_unitario != precio_anterior or insumo.moneda != moneda_anterior:
                            insumo.registrar_precio('Actualización de precio por importación CSV')
                        audit_editar(request, insumo, antes)
                        actualizados += 1
                except Exception:
                    errores += 1

        msg = f'Importación completada: {creados} insumos creados, {actualizados} actualizados.'
        if errores > 0:
            msg += f' Hubo {errores} errores en filas del archivo.'
        messages.success(request, msg)

    except Exception as e:
        messages.error(request, f'Error al procesar el archivo CSV: {e}')

    return redirect('produccion:proveedor_list')


# ─── Stock de Insumos ─────────────────────────────────────────
@login_required
@permiso_required('insumos.ver')
def insumo_stock(request):
    """Vista de stock actual de todos los insumos con alertas."""
    insumos = Insumo.objects.all()
    q = request.GET.get('q', '').strip()
    if q:
        insumos = insumos.filter(
            Q(nombre__icontains=q) | Q(proveedor__nombre__icontains=q)
        )
    filtro = request.GET.get('filtro', '')
    # Calcular stock en batch (evita N+1: una sola query para todos los insumos)
    insumo_ids = [i.pk for i in insumos]
    stock_agg = MovimientoInsumo.objects.filter(
        insumo_id__in=insumo_ids
    ).values('insumo_id').annotate(
        entradas=Sum('cantidad', filter=Q(tipo='ENTRADA')),
        salidas=Sum('cantidad', filter=Q(tipo='SALIDA')),
    )
    stock_map = {
        row['insumo_id']: (row['entradas'] or Decimal('0')) - (row['salidas'] or Decimal('0'))
        for row in stock_agg
    }
    insumos_list = []
    for insumo in insumos:
        stock = stock_map.get(insumo.pk, Decimal('0'))
        bajo = stock < insumo.stock_minimo and insumo.stock_minimo > 0
        insumos_list.append({'insumo': insumo, 'stock': stock, 'bajo': bajo})
    if filtro == 'bajo':
        insumos_list = [i for i in insumos_list if i['bajo']]
    return render(request, 'produccion/insumo_stock.html', {
        'insumos': insumos_list,
        'q': q,
        'filtro': filtro,
    })


@login_required
@permiso_required('insumos.crear')
def movimiento_insumo_crear(request):
    """Registrar entrada o salida de stock."""
    form = MovimientoInsumoForm(request.POST or None)
    # Si viene desde un insumo específico, pre-seleccionar
    insumo_id = request.GET.get('insumo')
    if insumo_id and not request.POST:
        form.initial['insumo'] = insumo_id
    tipo = request.GET.get('tipo', '')
    if tipo in ('ENTRADA', 'SALIDA') and not request.POST:
        form.initial['tipo'] = tipo
    if form.is_valid():
        mov = form.save(commit=False)
        mov.registrado_por = request.user
        mov.save()
        signo = '+' if mov.tipo == 'ENTRADA' else '-'
        messages.success(request, f'Movimiento registrado: {signo}{mov.cantidad} {mov.insumo.get_unidad_medida_display()} de {mov.insumo.nombre}')
        return redirect('produccion:insumo_stock')
    return render(request, 'produccion/movimiento_insumo_form.html', {'form': form})


@login_required
@permiso_required('insumos.ver')
def movimiento_insumo_historial(request, pk):
    """Historial de movimientos de un insumo."""
    insumo = get_object_or_404(Insumo, pk=pk)
    movimientos = insumo.movimientos.select_related('registrado_por')
    paginator = Paginator(movimientos, 30)
    page = paginator.get_page(request.GET.get('page'))
    return render(request, 'produccion/movimiento_insumo_historial.html', {
        'insumo': insumo,
        'movimientos': page,
    })


# ─── Tipo de Cambio / Indicadores Económicos ─────────────────
@login_required
@permiso_required('ajustes.ver')
def tipo_cambio_list(request):
    registros = TipoCambio.objects.all()
    q = request.GET.get('q', '').strip()
    if q:
        registros = registros.filter(notas__icontains=q)
    paginator = Paginator(registros, 25)
    page = paginator.get_page(request.GET.get('page'))
    ultimo = TipoCambio.ultimo()
    return render(request, 'produccion/tipo_cambio_list.html', {
        'registros': page,
        'q': q,
        'ultimo': ultimo,
    })


@login_required
@permiso_required('ajustes.editar')
def tipo_cambio_create(request):
    from datetime import date
    form = TipoCambioForm(request.POST or None, initial={'fecha': date.today()})
    if form.is_valid():
        tc = form.save()
        audit_crear(request, tc)
        messages.success(request, f'Tipo de cambio del {tc.fecha:%d/%m/%Y} registrado.')
        return redirect('produccion:tipo_cambio_list')
    return render(request, 'produccion/tipo_cambio_form.html', {'form': form, 'titulo': 'Nuevo Tipo de Cambio'})


@login_required
@permiso_required('ajustes.editar')
def tipo_cambio_edit(request, pk):
    tc = get_object_or_404(TipoCambio, pk=pk)
    antes = snapshot(tc)
    form = TipoCambioForm(request.POST or None, instance=tc)
    if form.is_valid():
        tc = form.save()
        audit_editar(request, tc, antes)
        messages.success(request, f'Tipo de cambio del {tc.fecha:%d/%m/%Y} actualizado.')
        return redirect('produccion:tipo_cambio_list')
    return render(request, 'produccion/tipo_cambio_form.html', {'form': form, 'titulo': f'Editar {tc.fecha:%d/%m/%Y}'})


@login_required
@permiso_required('ajustes.editar')
def tipo_cambio_delete(request, pk):
    tc = get_object_or_404(TipoCambio, pk=pk)
    if request.method == 'POST':
        audit_eliminar(request, tc)
        tc.delete()
        messages.success(request, 'Registro eliminado.')
        return redirect('produccion:tipo_cambio_list')
    return render(request, 'produccion/confirm_delete.html', {'objeto': tc, 'tipo': 'Tipo de Cambio'})



# ─── Dashboard Producción ─────────────────────────────────────
@login_required
@permiso_required('pipeline.ver')
def dashboard(request):
    total_unidades = UnidadFisica.objects.count()
    por_estado = dict(
        UnidadFisica.objects.values_list('estado_produccion')
        .annotate(c=Count('id')).values_list('estado_produccion', 'c')
    )
    from .models import q_stock_disponible_local
    stock_disponible_local = UnidadFisica.objects.filter(q_stock_disponible_local()).count()
    contexto = {
        'total_unidades': total_unidades,
        'pendientes': por_estado.get('PENDIENTE', 0),
        'en_corte': por_estado.get('CORTE', 0),
        'en_confeccion': por_estado.get('CONFECCION', 0),
        # Dashboard: stock vendible desde el local (no depósitos/pedidos/reservas).
        'en_stock': stock_disponible_local,
        'vendidas': por_estado.get('VENDIDO', 0),
        'personalizadas': UnidadFisica.objects.filter(es_personalizada=True).count(),
        'talleres_count': Taller.objects.count(),
        'modelos_count': Modelo.objects.count(),
    }
    return render(request, 'produccion/dashboard.html', contexto)


# ─── Talleres ─────────────────────────────────────────────────
@login_required
@permiso_required('talleres.ver')
def taller_list(request):
    # NOTE: el listado paginado de talleres con sus deudas/conteos vive en
    # `taller_config` (taller_config.html). Esta vista sólo necesita los filtros
    # actuales y los listados de unidades activas, así que evitamos el queryset
    # anotado de Talleres que antes paginábamos sin usar.
    q = request.GET.get('q', '').strip()
    taller_filter = request.GET.get('taller', '').strip()
    vista_filter = request.GET.get('vista', '').strip()  # 'corte' | 'confeccion' | ''

    # POST: Confirmar o ignorar sugerencia de corte
    if request.method == 'POST' and 'confirmar_sugerencia' in request.POST:
        modelo_id = request.POST.get('modelo_id')
        modelo = get_object_or_404(Modelo, pk=modelo_id)
        unidad = UnidadFisica.objects.create(modelo=modelo, estado_produccion='PENDIENTE')
        audit_crear(request, unidad)
        cache.delete('sugerencias_corte')
        return _ajax_or_redirect(request, f'Sugerencia confirmada: se envió a cortar {modelo.nombre} (Talle: {modelo.talle}, Color: {modelo.color}).', 'produccion:taller_list')

    if request.method == 'POST' and 'ignorar_sugerencia' in request.POST:
        modelo_id = request.POST.get('modelo_id')
        modelo = get_object_or_404(Modelo, pk=modelo_id)
        from .models import SugerenciaCorteIgnorada
        unidad_vendida = UnidadFisica.objects.filter(
            modelo=modelo,
            estado_produccion='VENDIDO',
            is_deleted=False,
            es_arreglo=False,
            sugerencia_ignorada__isnull=True
        ).first()
        if unidad_vendida:
            SugerenciaCorteIgnorada.objects.create(unidad_vendida=unidad_vendida)
            cache.delete('sugerencias_corte')
            return _ajax_or_redirect(request, f'Sugerencia ignorada para {modelo.nombre} (Talle: {modelo.talle}, Color: {modelo.color}).', 'produccion:taller_list')
        return redirect('produccion:taller_list')

    # POST: asignar corte listo a taller de confección, o asignar pendiente a taller de corte
    if request.method == 'POST' and 'asignar_confeccion' in request.POST:
        unidad_id = request.POST.get('unidad_id')
        taller_confeccion_id = request.POST.get('taller_confeccion_id')
        unidad = get_object_or_404(UnidadFisica, pk=unidad_id)
        
        if unidad.estado_produccion == 'CORTE_LISTO' and taller_confeccion_id:
            taller_conf = Taller.objects.filter(
                pk=taller_confeccion_id, tipo__in=['CONFECCION', 'AMBOS']
            ).first()
            if taller_conf:
                antes = snapshot(unidad)
                unidad.taller_confeccion = taller_conf
                if taller_conf.precio_estandar_confeccion:
                    unidad.costo_confeccion_real = taller_conf.precio_estandar_confeccion
                unidad.avanzar_estado('CONFECCION')
                unidad.save()
                audit_editar(request, unidad, antes)
                return _ajax_or_redirect(request, f'Unidad #{unidad.pk} enviada a confección en {taller_conf.nombre}.', 'produccion:taller_list')
            else:
                return _ajax_error(request, 'Taller de confección no válido.', 'produccion:taller_list')
        return redirect('produccion:taller_list')
    
    if request.method == 'POST' and 'confirmar_stock' in request.POST:
        unidad_ids = request.POST.getlist('unidad_ids')
        if unidad_ids:
            with transaction.atomic():
                unidades = list(UnidadFisica.objects.select_for_update().filter(pk__in=unidad_ids, estado_produccion='CONFECCION'))
                if unidades:
                    edits = []
                    for unidad in unidades:
                        antes = snapshot(unidad)
                        unidad.avanzar_estado('STOCK')
                        edits.append((unidad, antes))
                    bulk_update_with_history([u for u, _ in edits], UnidadFisica, ['estado_produccion', 'fecha_stock'])
                    audit_bulk_editar(request, edits)
                    for u in unidades:
                        if u.taller_confeccion_id:
                            generar_remito_para_taller(u.taller_confeccion)
                    count = len(edits)
                    return _ajax_or_redirect(request, f'{count} unidad{"es" if count > 1 else ""} confirmada{"s" if count > 1 else ""} en stock.', 'produccion:taller_list')
        else:
            return _ajax_warn(request, 'Seleccioná al menos una unidad.', 'produccion:taller_list')
        return redirect('produccion:taller_list')

    # POST bulk: revertir corte → pendiente
    if request.method == 'POST' and 'revertir_corte' in request.POST:
        unidad_ids = request.POST.getlist('unidad_ids')
        if unidad_ids:
            with transaction.atomic():
                unidades = list(UnidadFisica.objects.select_for_update().filter(pk__in=unidad_ids, estado_produccion='CORTE'))
                if unidades:
                    edits = []
                    talleres_a_remover = {}
                    for unidad in unidades:
                        if unidad.taller_corte_id:
                            talleres_a_remover[unidad.pk] = unidad.taller_corte
                        antes = snapshot(unidad)
                        unidad.avanzar_estado('PENDIENTE')
                        unidad.taller_corte = None
                        unidad.costo_corte_real = 0
                        unidad.fecha_corte = None
                        edits.append((unidad, antes))
                    bulk_update_with_history([u for u, _ in edits], UnidadFisica, ['estado_produccion', 'taller_corte', 'costo_corte_real', 'fecha_corte'])
                    audit_bulk_editar(request, edits)
                    for u in unidades:
                        taller_anterior = talleres_a_remover.get(u.pk)
                        if taller_anterior:
                            _remover_de_remito_automatico(u, taller_anterior)
                    count = len(edits)
                    return _ajax_or_redirect(request, f'{count} unidad{"es" if count > 1 else ""} revertida{"s" if count > 1 else ""} a pendiente.', 'produccion:taller_list')
        else:
            return _ajax_warn(request, 'Seleccioná al menos una unidad.', 'produccion:taller_list')
        return redirect('produccion:taller_list')

    # POST bulk: revertir confección → corte listo
    if request.method == 'POST' and 'revertir_confeccion' in request.POST:
        unidad_ids = request.POST.getlist('unidad_ids')
        if unidad_ids:
            with transaction.atomic():
                unidades = list(UnidadFisica.objects.select_for_update().filter(pk__in=unidad_ids, estado_produccion='CONFECCION'))
                if unidades:
                    edits = []
                    talleres_a_remover = {}
                    for unidad in unidades:
                        if unidad.taller_confeccion_id:
                            talleres_a_remover[unidad.pk] = unidad.taller_confeccion
                        antes = snapshot(unidad)
                        unidad.avanzar_estado('CORTE_LISTO')
                        unidad.taller_confeccion = None
                        unidad.costo_confeccion_real = 0
                        unidad.fecha_confeccion = None
                        edits.append((unidad, antes))
                    bulk_update_with_history([u for u, _ in edits], UnidadFisica, ['estado_produccion', 'taller_confeccion', 'costo_confeccion_real', 'fecha_confeccion'])
                    audit_bulk_editar(request, edits)
                    for u in unidades:
                        taller_anterior = talleres_a_remover.get(u.pk)
                        if taller_anterior:
                            _remover_de_remito_automatico(u, taller_anterior)
                    count = len(edits)
                    return _ajax_or_redirect(request, f'{count} unidad{"es" if count > 1 else ""} revertida{"s" if count > 1 else ""} a corte listo.', 'produccion:taller_list')
        else:
            return _ajax_warn(request, 'Seleccioná al menos una unidad.', 'produccion:taller_list')
        return redirect('produccion:taller_list')

    if request.method == 'POST' and 'marcar_cortado_enviar' in request.POST:
        unidad_ids = request.POST.getlist('unidad_ids')
        taller_confeccion_id = request.POST.get('taller_confeccion_id')

        if unidad_ids:
            taller_conf = None
            if taller_confeccion_id:
                taller_conf = Taller.objects.filter(
                    pk=taller_confeccion_id, tipo__in=['CONFECCION', 'AMBOS']
                ).first()
            with transaction.atomic():
                unidades = list(UnidadFisica.objects.select_for_update().filter(pk__in=unidad_ids, estado_produccion='CORTE'))
                if unidades:
                    edits = []
                    for unidad in unidades:
                        antes = snapshot(unidad)
                        unidad.avanzar_estado('CORTE_LISTO')
                        if taller_conf:
                            unidad.taller_confeccion = taller_conf
                            if taller_conf.precio_estandar_confeccion:
                                unidad.costo_confeccion_real = taller_conf.precio_estandar_confeccion
                            unidad.avanzar_estado('CONFECCION')
                        edits.append((unidad, antes))
                    bulk_update_with_history([u for u, _ in edits], UnidadFisica, ['estado_produccion', 'fecha_corte', 'taller_confeccion', 'costo_confeccion_real', 'fecha_confeccion'])
                    audit_bulk_editar(request, edits)
                    # Generar remitos para los talleres involucrados
                    for u in unidades:
                        if u.taller_corte_id:
                            generar_remito_para_taller(u.taller_corte)
                    if taller_conf:
                        generar_remito_para_taller(taller_conf)
                    count = len(edits)
                    if taller_conf:
                        return _ajax_or_redirect(request, f'{count} unidad{"es" if count > 1 else ""} marcada{"s" if count > 1 else ""} como cortada{"s" if count > 1 else ""} y enviada{"s" if count > 1 else ""} a confección en {taller_conf.nombre}.', 'produccion:taller_list')
                    else:
                        return _ajax_or_redirect(request, f'{count} unidad{"es" if count > 1 else ""} marcada{"s" if count > 1 else ""} como cortada{"s" if count > 1 else ""}.', 'produccion:taller_list')
        else:
            return _ajax_warn(request, 'Seleccioná al menos una unidad.', 'produccion:taller_list')
        return redirect('produccion:taller_list')

    # POST bulk: revertir corte listo → en corte
    if request.method == 'POST' and 'revertir_corte_listo' in request.POST:
        unidad_ids = request.POST.getlist('unidad_ids')
        if unidad_ids:
            with transaction.atomic():
                unidades = list(UnidadFisica.objects.select_for_update().filter(pk__in=unidad_ids, estado_produccion='CORTE_LISTO'))
                if unidades:
                    edits = []
                    for unidad in unidades:
                        antes = snapshot(unidad)
                        unidad.avanzar_estado('CORTE')
                        edits.append((unidad, antes))
                    bulk_update_with_history([u for u, _ in edits], UnidadFisica, ['estado_produccion', 'fecha_corte'])
                    audit_bulk_editar(request, edits)
                    count = len(edits)
                    return _ajax_or_redirect(request, f'{count} unidad{"es" if count > 1 else ""} revertida{"s" if count > 1 else ""} a En Corte.', 'produccion:taller_list')
        else:
            return _ajax_warn(request, 'Seleccioná al menos una unidad.', 'produccion:taller_list')
        return redirect('produccion:taller_list')

    if request.method == 'POST' and 'enviar_cortelisto_confeccion' in request.POST:
        unidad_ids = request.POST.getlist('unidad_ids')
        taller_confeccion_id = request.POST.get('taller_confeccion_id')

        if unidad_ids and taller_confeccion_id:
            taller_conf = Taller.objects.filter(
                pk=taller_confeccion_id, tipo__in=['CONFECCION', 'AMBOS']
            ).first()
            if taller_conf:
                with transaction.atomic():
                    unidades = list(UnidadFisica.objects.select_for_update().filter(pk__in=unidad_ids, estado_produccion='CORTE_LISTO'))
                    if unidades:
                        edits = []
                        for unidad in unidades:
                            antes = snapshot(unidad)
                            unidad.taller_confeccion = taller_conf
                            if taller_conf.precio_estandar_confeccion:
                                unidad.costo_confeccion_real = taller_conf.precio_estandar_confeccion
                            unidad.avanzar_estado('CONFECCION')
                            edits.append((unidad, antes))
                        bulk_update_with_history([u for u, _ in edits], UnidadFisica, ['taller_confeccion', 'costo_confeccion_real', 'estado_produccion', 'fecha_confeccion'])
                        audit_bulk_editar(request, edits)
                        generar_remito_para_taller(taller_conf)
                        count = len(edits)
                        return _ajax_or_redirect(request, f'{count} unidad{"es" if count > 1 else ""} enviada{"s" if count > 1 else ""} a confección en {taller_conf.nombre}.', 'produccion:taller_list')
            else:
                return _ajax_error(request, 'Taller de confección no válido.', 'produccion:taller_list')
        else:
            return _ajax_warn(request, 'Seleccioná al menos una unidad y un taller.', 'produccion:taller_list')
        return redirect('produccion:taller_list')

    if request.method == 'POST' and 'asignar_corte' in request.POST:
        unidad_ids = request.POST.getlist('unidad_ids')
        taller_corte_id = request.POST.get('taller_corte_id')
        
        if unidad_ids and taller_corte_id:
            taller_c = Taller.objects.filter(
                pk=taller_corte_id, tipo__in=['CORTE', 'AMBOS']
            ).first()
            if taller_c:
                with transaction.atomic():
                    unidades = list(UnidadFisica.objects.select_for_update().filter(pk__in=unidad_ids, estado_produccion='PENDIENTE'))
                    if unidades:
                        edits = []
                        for unidad in unidades:
                            antes = snapshot(unidad)
                            unidad.taller_corte = taller_c
                            if taller_c.precio_estandar_corte:
                                unidad.costo_corte_real = taller_c.precio_estandar_corte
                            unidad.avanzar_estado('CORTE')
                            edits.append((unidad, antes))
                        bulk_update_with_history([u for u, _ in edits], UnidadFisica, ['taller_corte', 'costo_corte_real', 'estado_produccion', 'fecha_corte'])
                        audit_bulk_editar(request, edits)
                        generar_remito_para_taller(taller_c)
                        count = len(edits)
                        return _ajax_or_redirect(request, f'{count} unidad{"es" if count > 1 else ""} enviada{"s" if count > 1 else ""} a corte en {taller_c.nombre}.', 'produccion:taller_list')
            else:
                return _ajax_error(request, 'Taller de corte no válido.', 'produccion:taller_list')
        else:
            return _ajax_warn(request, 'Seleccioná al menos una unidad y un taller.', 'produccion:taller_list')
        return redirect('produccion:taller_list')

    if request.method == 'POST' and 'cancelar_cortes' in request.POST:
        unidad_ids = request.POST.getlist('unidad_ids')
        if unidad_ids:
            # ── Separar unidades con pedido activo de las libres ──
            unidades_con_pedido = list(
                UnidadFisica.objects.filter(
                    pk__in=unidad_ids,
                    estado_produccion='PENDIENTE',
                    pedido__isnull=False,
                ).select_related('pedido')
            )
            pks_con_pedido = {u.pk for u in unidades_con_pedido} if unidades_con_pedido else set()
            unidad_ids_sin_pedido = [uid for uid in unidad_ids if int(uid) not in pks_con_pedido]

            total_ok = 0
            mensajes = []

            # ── Cancelar unidades con pedido: soft-delete DetallePedido + UnidadFisica ──
            if unidades_con_pedido:
                pedidos_afectados = {u.pedido for u in unidades_con_pedido}
                with transaction.atomic():
                    # Soft-delete DetallePedido para cada unidad seleccionada
                    detalles = list(
                        DetallePedido.objects.filter(
                            unidad_fisica_id__in=pks_con_pedido,
                            is_deleted=False,
                        ).select_related('pedido')
                    )
                    detalles_por_pedido = {}
                    for d in detalles:
                        d.soft_delete(user=request.user)
                        detalles_por_pedido.setdefault(d.pedido_id, []).append(d)

                    # Soft-delete las unidades
                    uu_con_pedido = list(UnidadFisica.objects.select_for_update().filter(
                        pk__in=pks_con_pedido, estado_produccion='PENDIENTE'
                    ))
                    if uu_con_pedido:
                        eliminar_datos = [(u, snapshot(u)) for u in uu_con_pedido]
                        for unidad in uu_con_pedido:
                            unidad.soft_delete(user=request.user)
                        audit_bulk_eliminar(request, eliminar_datos)
                        total_ok += len(uu_con_pedido)

                    # Recalcular totales de los pedidos afectados
                    for pedido_obj in pedidos_afectados:
                        pedido_obj.calcular_total()

                pids_str = ', #'.join(str(p.pk) for p in pedidos_afectados)
                mensajes.append(
                    f'{len(uu_con_pedido)} unidad{"es" if len(uu_con_pedido) > 1 else ""} del pedido #'
                    f'{pids_str} cancelada{"s" if len(uu_con_pedido) > 1 else ""} '
                    f'(detalle del pedido eliminado correctamente).'
                )

            # ── Cancelar unidades libres (sin pedido) ──
            if unidad_ids_sin_pedido:
                with transaction.atomic():
                    uu_sin_pedido = list(UnidadFisica.objects.select_for_update().filter(
                        pk__in=unidad_ids_sin_pedido, estado_produccion='PENDIENTE'
                    ))
                    if uu_sin_pedido:
                        eliminar_datos = [(u, snapshot(u)) for u in uu_sin_pedido]
                        for unidad in uu_sin_pedido:
                            unidad.soft_delete(user=request.user)
                        audit_bulk_eliminar(request, eliminar_datos)
                        total_ok += len(uu_sin_pedido)
                        mensajes.append(
                            f'{len(uu_sin_pedido)} corte{"s" if len(uu_sin_pedido) > 1 else ""} '
                            f'pendiente{"s" if len(uu_sin_pedido) > 1 else ""} cancelado{"s" if len(uu_sin_pedido) > 1 else ""}.'
                        )

            if total_ok == 0 and not mensajes:
                return _ajax_warn(request, 'No se encontraron unidades pendientes para cancelar.', 'produccion:taller_list')

            mensaje_final = ' '.join(mensajes)
            return _ajax_or_redirect(request, mensaje_final, 'produccion:taller_list')
        else:
            return _ajax_warn(request, 'Seleccioná al menos una unidad.', 'produccion:taller_list')
        return redirect('produccion:taller_list')
    
    # Unidades en proceso en todos los talleres (single query, split in Python)
    # Usamos .only() para reducir el ancho de fila: solo los campos que el
    # template y los list-comprehensions de abajo realmente consultan.
    # IMPORTANTE: incluir modelo_id, taller_corte_id, taller_confeccion_id
    # para que select_related pueda resolver los FK sin queries extra.
    all_active_units = list(UnidadFisica.objects.filter(
        estado_produccion__in=['PENDIENTE', 'CORTE', 'CORTE_LISTO', 'CONFECCION']
    ).select_related('modelo', 'taller_corte', 'taller_confeccion', 'pedido', 'pedido__cliente')
     .only(
        'pk', 'estado_produccion', 'fecha_creacion',
        'modelo_id',
        'modelo__nombre', 'modelo__talle', 'modelo__color',
        'taller_corte_id',
        'taller_corte__id', 'taller_corte__nombre',
        'taller_confeccion_id',
        'taller_confeccion__id', 'taller_confeccion__nombre',
        'costo_corte_real', 'costo_confeccion_real',
        'fecha_corte', 'fecha_confeccion',
        'pagado_corte', 'fecha_pago_corte',
        'pagado_confeccion', 'fecha_pago_confeccion',
        'notas_medidas',
        'notas_produccion',
        'es_arreglo',
        'pedido_id',
        'pedido__id',
        'pedido__nombre_comprador',
        'pedido__notas',
        'pedido__cliente__nombre',
    ).order_by('fecha_creacion'))
    
    unidades_pendientes_corte = [u for u in all_active_units if u.estado_produccion == 'PENDIENTE']
    unidades_en_corte = [u for u in all_active_units if u.estado_produccion == 'CORTE']
    unidades_corte_listo = [u for u in all_active_units if u.estado_produccion == 'CORTE_LISTO']
    unidades_en_confeccion = [u for u in all_active_units if u.estado_produccion == 'CONFECCION']
    
    # Badges de talleres con conteo de unidades activas (from cached lists)
    taller_counts = Counter()
    for u in unidades_en_corte:
        if u.taller_corte_id:
            taller_counts[u.taller_corte_id] += 1
    for u in unidades_corte_listo:
        if u.taller_corte_id:
            taller_counts[u.taller_corte_id] += 1
    for u in unidades_en_confeccion:
        if u.taller_confeccion_id:
            taller_counts[u.taller_confeccion_id] += 1
    total_en_proceso = len(unidades_pendientes_corte) + len(unidades_en_corte) + len(unidades_corte_listo) + len(unidades_en_confeccion)
    total_sin_corte = len(unidades_pendientes_corte)
    total_sin_confeccion = len(unidades_corte_listo)
    talleres_badge = []
    if taller_counts:
        talleres_con_unidades = Taller.objects.filter(pk__in=taller_counts.keys()).order_by('nombre')
        for t in talleres_con_unidades:
            talleres_badge.append({
                'pk': t.pk,
                'nombre': t.nombre,
                'tipo': t.tipo,
                'count': taller_counts[t.pk],
            })
    
    # Filtrar secciones por taller seleccionado (filter cached lists in Python)
    if taller_filter == 'sin_corte':
        unidades_en_corte = []
        unidades_corte_listo = []
        unidades_en_confeccion = []
    elif taller_filter == 'sin_confeccion':
        unidades_pendientes_corte = []
        unidades_en_corte = []
        unidades_en_confeccion = []
    elif taller_filter:
        try:
            taller_id = int(taller_filter)
            unidades_pendientes_corte = []
            unidades_en_corte = [u for u in unidades_en_corte if u.taller_corte_id == taller_id]
            unidades_corte_listo = [u for u in unidades_corte_listo if u.taller_corte_id == taller_id]
            unidades_en_confeccion = [u for u in unidades_en_confeccion if u.taller_confeccion_id == taller_id]
        except (ValueError, TypeError):
            pass
    
    # Materializamos los selectors en una única consulta combinada
    all_talleres = list(
        Taller.objects.filter(tipo__in=['CORTE', 'CONFECCION', 'AMBOS']).order_by('nombre')
    )
    talleres_corte = [t for t in all_talleres if t.tipo in ('CORTE', 'AMBOS')]
    talleres_confeccion = [t for t in all_talleres if t.tipo in ('CONFECCION', 'AMBOS')]

    # Calcular sugerencias de corte con cache de 90s (se invalida al confirmar/ignorar)
    sugerencias = cache.get('sugerencias_corte')
    if sugerencias is None:
        ventas_qs = (
            UnidadFisica.objects.filter(
                estado_produccion='VENDIDO',
                is_deleted=False,
                es_arreglo=False,
                sugerencia_ignorada__isnull=True
            )
            .values('modelo')
            .annotate(total_ventas=Count('id'))
        )
        ventas_por_modelo = {item['modelo']: item['total_ventas'] for item in ventas_qs if item['modelo']}
        
        produccion_qs = (
            UnidadFisica.objects.filter(
                estado_produccion__in=['PENDIENTE', 'CORTE', 'CORTE_LISTO', 'CONFECCION'],
                is_deleted=False
            )
            .values('modelo')
            .annotate(total_produccion=Count('id'))
        )
        produccion_por_modelo = {item['modelo']: item['total_produccion'] for item in produccion_qs if item['modelo']}
        
        sugerencias = []
        modelo_ids_candidatos = set(ventas_por_modelo.keys())
        if modelo_ids_candidatos:
            modelos_dict = {m.pk: m for m in Modelo.objects.filter(pk__in=modelo_ids_candidatos, is_deleted=False)}
            
            # Obtener existencias actuales para los modelos candidatos
            existencias_qs = (
                UnidadFisica.objects.filter(
                    modelo__in=modelo_ids_candidatos,
                    is_deleted=False
                )
                .values('modelo', 'estado_produccion')
                .annotate(count=Count('id'))
            )
            
            existencias = {}
            for item in existencias_qs:
                m_id = item['modelo']
                est = item['estado_produccion']
                cnt = item['count']
                if m_id not in existencias:
                    existencias[m_id] = {'STOCK': 0, 'CORTE': 0, 'CONFECCION': 0}
                
                if est == 'STOCK':
                    existencias[m_id]['STOCK'] += cnt
                elif est in ['PENDIENTE', 'CORTE', 'CORTE_LISTO']:
                    existencias[m_id]['CORTE'] += cnt
                elif est == 'CONFECCION':
                    existencias[m_id]['CONFECCION'] += cnt

            for m_id, v_count in ventas_por_modelo.items():
                p_count = produccion_por_modelo.get(m_id, 0)
                if v_count > p_count:
                    modelo_obj = modelos_dict.get(m_id)
                    if modelo_obj:
                        model_ex = existencias.get(m_id, {'STOCK': 0, 'CORTE': 0, 'CONFECCION': 0})
                        total_ex = sum(model_ex.values())
                        sugerencias.append({
                            'modelo': modelo_obj,
                            'cantidad': v_count - p_count,
                            'stock_count': model_ex['STOCK'],
                            'corte_count': model_ex['CORTE'],
                            'confeccion_count': model_ex['CONFECCION'],
                            'tiene_existencias': total_ex > 0
                        })
        cache.set('sugerencias_corte', sugerencias, 90)

    return render(request, 'produccion/taller_list.html', {
        'q': q,
        'taller_filter': taller_filter,
        'vista_filter': vista_filter,
        'total_en_proceso': total_en_proceso,
        'total_sin_corte': total_sin_corte,
        'total_sin_confeccion': total_sin_confeccion,
        'talleres_badge': talleres_badge,
        'unidades_pendientes_corte': unidades_pendientes_corte,
        'unidades_en_corte': unidades_en_corte,
        'unidades_corte_listo': unidades_corte_listo,
        'unidades_en_confeccion': unidades_en_confeccion,
        'talleres_corte': talleres_corte,
        'talleres_confeccion': talleres_confeccion,
        'sugerencias': sugerencias,
    })


@login_required
@permiso_required('talleres.ver')
def taller_config(request):
    """Página de configuración de talleres (CRUD table)."""
    talleres = Taller.objects.annotate(
        num_cortes=Count('cortes', filter=Q(cortes__is_deleted=False)),
        num_confecciones=Count('confecciones', filter=Q(confecciones__is_deleted=False)),
        deuda_corte=Sum(
            Case(
                When(cortes__pagado_corte=False, cortes__estado_produccion__in=['CORTE_LISTO', 'CONFECCION', 'STOCK', 'VENDIDO', 'PERSONALIZADA'], cortes__is_deleted=False, then='cortes__costo_corte_real'),
                default=Value(0),
                output_field=DecimalField(),
            )
        ),
        deuda_confeccion=Sum(
            Case(
                When(confecciones__pagado_confeccion=False, confecciones__estado_produccion__in=['STOCK', 'VENDIDO', 'PERSONALIZADA'], confecciones__is_deleted=False, then='confecciones__costo_confeccion_real'),
                default=Value(0),
                output_field=DecimalField(),
            )
        ),
    )
    paginator = Paginator(talleres, 20)
    page = paginator.get_page(request.GET.get('page'))
    for t in page:
        t.deuda_total = (t.deuda_corte or 0) + (t.deuda_confeccion or 0)
    return render(request, 'produccion/taller_config.html', {'talleres': page})


@login_required
@permiso_required('talleres.ver')
def taller_detail(request, pk):
    """Vista detallada de taller: muestra unidades en proceso, pagos e historial."""
    taller = get_object_or_404(Taller, pk=pk)
    
    # Separar unidades por estado (bulk query, split in Python)
    en_corte = []
    cortes_listos = []
    en_confeccion = []
    cortes_pendientes_pago = []
    stock_pendiente = []

    # Restringimos `all_taller_units` SOLO a las filas que efectivamente usamos:
    # - producción activa (CORTE/CORTE_LISTO/CONFECCION) del taller
    # - cortes con pagado_corte=False (cualquier estado)
    # - confección en STOCK con pagado_confeccion=False
    # Antes traíamos cualquier UnidadFisica relacionada al taller en cualquier
    # estado (incluyendo VENDIDO ya pagado), lo que para talleres con mucho
    # historial cargaba miles de filas innecesarias.
    active_filter = Q()
    if taller.tipo in ('CORTE', 'AMBOS'):
        active_filter |= Q(taller_corte=taller) & (
            Q(estado_produccion__in=['CORTE', 'CORTE_LISTO'])
            | Q(pagado_corte=False)
        )
    if taller.tipo in ('CONFECCION', 'AMBOS'):
        active_filter |= Q(taller_confeccion=taller) & (
            Q(estado_produccion='CONFECCION')
            | Q(pagado_confeccion=False, estado_produccion__in=['STOCK', 'VENDIDO', 'PERSONALIZADA'])
        )

    all_taller_units = list(
        UnidadFisica.objects.filter(active_filter)
        .select_related('modelo', 'pedido', 'pedido__cliente')
        .only(
            'pk', 'estado_produccion', 'fecha_creacion',
            'modelo_id',
            'modelo__nombre', 'modelo__talle', 'modelo__color',
            'taller_corte_id', 'taller_confeccion_id',
            'costo_corte_real', 'costo_confeccion_real',
            'fecha_corte', 'fecha_confeccion',
            'pagado_corte', 'fecha_pago_corte',
            'pagado_confeccion', 'fecha_pago_confeccion',
            'notas_medidas',
            'notas_produccion',
            'es_arreglo',
            'pedido_id',
            'pedido__id',
            'pedido__nombre_comprador',
            'pedido__notas',
            'pedido__cliente__nombre',
        )
        .order_by('fecha_creacion')
    )

    # Filter completed units (used by paginator below) con un único Q,
    # en vez de combinar querysets con `qs1 | qs2` (que generaba SQL más complejo).
    completadas_q = Q()
    if taller.tipo in ('CORTE', 'AMBOS'):
        en_corte = [u for u in all_taller_units if u.taller_corte_id == taller.pk and u.estado_produccion == 'CORTE']
        cortes_listos = [u for u in all_taller_units if u.taller_corte_id == taller.pk and u.estado_produccion == 'CORTE_LISTO']
        cortes_pendientes_pago = [u for u in all_taller_units if u.taller_corte_id == taller.pk and not u.pagado_corte and u.estado_produccion != 'CORTE']
        completadas_q |= Q(taller_corte=taller) & ~Q(estado_produccion__in=['CORTE', 'CORTE_LISTO'])

    if taller.tipo in ('CONFECCION', 'AMBOS'):
        en_confeccion = [u for u in all_taller_units if u.taller_confeccion_id == taller.pk and u.estado_produccion == 'CONFECCION']
        stock_confeccion_pendiente = [u for u in all_taller_units if u.taller_confeccion_id == taller.pk and u.estado_produccion in ['STOCK', 'VENDIDO', 'PERSONALIZADA'] and not u.pagado_confeccion]
        stock_pendiente.extend(stock_confeccion_pendiente)
        completadas_q |= Q(taller_confeccion=taller) & ~Q(estado_produccion='CONFECCION')

    # Ordenar: unidades todavía en producción primero, luego por fecha más reciente
    qs_completadas = (
        UnidadFisica.objects.filter(completadas_q)
        .select_related('modelo', 'pedido', 'pedido__cliente')
        .prefetch_related('remitos_taller')
        .only(
            'pk', 'estado_produccion', 'fecha_actualizacion',
            'modelo_id',
            'modelo__nombre', 'modelo__talle', 'modelo__color',
            'notas_medidas',
            'notas_produccion',
            'es_arreglo',
            'pedido_id',
            'pedido__id',
            'pedido__nombre_comprador',
            'pedido__notas',
            'pedido__cliente__nombre',
        )
        .annotate(
            en_produccion=Case(
                When(estado_produccion__in=['PENDIENTE', 'CORTE', 'CORTE_LISTO', 'CONFECCION'], then=Value(0)),
                default=Value(1),
            )
        )
        .order_by('en_produccion', '-fecha_actualizacion')
        .distinct()
    )
    
    # POST para marcar como pagado
    if request.method == 'POST' and 'unidad_pagada' in request.POST:
        unidad_id = request.POST.get('unidad_id')
        tipo_pago = request.POST.get('tipo_pago')  # 'corte' o 'confeccion'
        unidad = get_object_or_404(UnidadFisica, pk=unidad_id)
        
        antes = snapshot(unidad)
        if tipo_pago == 'corte':
            unidad.pagado_corte = True
            unidad.fecha_pago_corte = timezone.now()
        elif tipo_pago == 'confeccion':
            unidad.pagado_confeccion = True
            unidad.fecha_pago_confeccion = timezone.now()
        unidad.save()
        audit_editar(request, unidad, antes)
        return _ajax_or_redirect(request, 'Pago registrado.', ('produccion:taller_detail', pk))

    # POST bulk: pagar cortes pendientes (unidades que ya salieron de CORTE)
    if request.method == 'POST' and 'bulk_pagar_corte' in request.POST:
        unidad_ids = request.POST.getlist('unidad_ids')
        if unidad_ids:
            with transaction.atomic():
                unidades = list(UnidadFisica.objects.select_for_update().filter(
                    pk__in=unidad_ids, taller_corte=taller, pagado_corte=False
                ).exclude(estado_produccion='CORTE'))
                if unidades:
                    monto_total = Decimal('0')
                    edits = []
                    ahora = timezone.now()
                    for unidad in unidades:
                        antes = snapshot(unidad)
                        unidad.pagado_corte = True
                        unidad.fecha_pago_corte = ahora
                        monto_total += unidad.costo_corte_real
                        edits.append((unidad, antes))
                    bulk_update_with_history([u for u, _ in edits], UnidadFisica, ['pagado_corte', 'fecha_pago_corte'])
                    audit_bulk_editar(request, edits)

                    pago = PagoTaller.objects.create(
                        taller=taller,
                        tipo='CORTE',
                        monto_total=monto_total,
                        registrado_por=request.user if request.user.is_authenticated else None,
                    )
                    pago.unidades.set(unidades)
                    generar_remito_para_taller(taller)
                    return _ajax_or_redirect(request, f'Pago de corte ${monto_total} registrado ({len(unidades)} unidad{"es" if len(unidades) > 1 else ""}).', ('produccion:taller_detail', pk))
        else:
            return _ajax_warn(request, 'Seleccioná al menos una unidad.', ('produccion:taller_detail', pk))
        return redirect('produccion:taller_detail', pk=pk)

    # POST bulk: revertir corte listo → en corte (taller_detail)
    if request.method == 'POST' and 'revertir_corte_listo' in request.POST:
        unidad_ids = request.POST.getlist('unidad_ids')
        if unidad_ids:
            with transaction.atomic():
                unidades = list(UnidadFisica.objects.select_for_update().filter(
                    pk__in=unidad_ids, estado_produccion='CORTE_LISTO', taller_corte=taller
                ))
                if unidades:
                    edits = []
                    for unidad in unidades:
                        antes = snapshot(unidad)
                        unidad.avanzar_estado('CORTE')
                        edits.append((unidad, antes))
                    bulk_update_with_history([u for u, _ in edits], UnidadFisica, ['estado_produccion', 'fecha_corte'])
                    audit_bulk_editar(request, edits)
                    count = len(edits)
                    return _ajax_or_redirect(request, f'{count} unidad{"es" if count > 1 else ""} revertida{"s" if count > 1 else ""} a En Corte.', ('produccion:taller_detail', pk))
        else:
            return _ajax_warn(request, 'Seleccioná al menos una unidad.', ('produccion:taller_detail', pk))
        return redirect('produccion:taller_detail', pk=pk)

    # POST bulk: cancelar corte (revertir a PENDIENTE)
    if request.method == 'POST' and 'cancel_corte' in request.POST:
        unidad_ids = request.POST.getlist('unidad_ids')
        if unidad_ids:
            with transaction.atomic():
                unidades = list(UnidadFisica.objects.select_for_update().filter(
                    pk__in=unidad_ids, estado_produccion='CORTE', taller_corte=taller
                ))
                if unidades:
                    edits = []
                    for unidad in unidades:
                        antes = snapshot(unidad)
                        unidad.avanzar_estado('PENDIENTE')
                        unidad.taller_corte = None
                        unidad.costo_corte_real = 0
                        unidad.fecha_corte = None
                        edits.append((unidad, antes))
                    bulk_update_with_history([u for u, _ in edits], UnidadFisica, ['estado_produccion', 'taller_corte', 'costo_corte_real', 'fecha_corte'])
                    audit_bulk_editar(request, edits)
                    for u in unidades:
                        _remover_de_remito_automatico(u, taller)
                    count = len(edits)
                    return _ajax_or_redirect(request, f'{count} unidad{"es" if count > 1 else ""} revertida{"s" if count > 1 else ""} a pendiente.', ('produccion:taller_detail', pk))
        else:
            return _ajax_warn(request, 'Seleccioná al menos una unidad.', ('produccion:taller_detail', pk))
        return redirect('produccion:taller_detail', pk=pk)

    # POST bulk: revertir confección → corte listo (taller_detail)
    if request.method == 'POST' and 'revertir_confeccion' in request.POST:
        unidad_ids = request.POST.getlist('unidad_ids')
        if unidad_ids:
            with transaction.atomic():
                unidades = list(UnidadFisica.objects.select_for_update().filter(
                    pk__in=unidad_ids, estado_produccion='CONFECCION', taller_confeccion=taller
                ))
                if unidades:
                    edits = []
                    for unidad in unidades:
                        antes = snapshot(unidad)
                        unidad.avanzar_estado('CORTE_LISTO')
                        unidad.taller_confeccion = None
                        unidad.costo_confeccion_real = 0
                        unidad.fecha_confeccion = None
                        edits.append((unidad, antes))
                    bulk_update_with_history([u for u, _ in edits], UnidadFisica, ['estado_produccion', 'taller_confeccion', 'costo_confeccion_real', 'fecha_confeccion'])
                    audit_bulk_editar(request, edits)
                    for u in unidades:
                        _remover_de_remito_automatico(u, taller)
                    count = len(edits)
                    return _ajax_or_redirect(request, f'{count} unidad{"es" if count > 1 else ""} revertida{"s" if count > 1 else ""} a corte listo.', ('produccion:taller_detail', pk))
        else:
            return _ajax_warn(request, 'Seleccioná al menos una unidad.', ('produccion:taller_detail', pk))
        return redirect('produccion:taller_detail', pk=pk)

    # POST bulk: enviar confección a stock
    if request.method == 'POST' and 'bulk_a_stock' in request.POST:
        unidad_ids = request.POST.getlist('unidad_ids')
        if unidad_ids:
            with transaction.atomic():
                unidades = list(UnidadFisica.objects.select_for_update().filter(
                    pk__in=unidad_ids, estado_produccion='CONFECCION', taller_confeccion=taller
                ))
                if unidades:
                    edits = []
                    for unidad in unidades:
                        antes = snapshot(unidad)
                        unidad.avanzar_estado('STOCK')
                        edits.append((unidad, antes))
                    bulk_update_with_history([u for u, _ in edits], UnidadFisica, ['estado_produccion', 'fecha_stock'])
                    audit_bulk_editar(request, edits)
                    generar_remito_para_taller(taller)
                    count = len(edits)
                    return _ajax_or_redirect(request, f'{count} unidad{"es" if count > 1 else ""} enviada{"s" if count > 1 else ""} a stock.', ('produccion:taller_detail', pk))
        else:
            return _ajax_warn(request, 'Seleccioná al menos una unidad.', ('produccion:taller_detail', pk))
        return redirect('produccion:taller_detail', pk=pk)
    
    # POST bulk: marcar cortados y opcionalmente enviar a confección
    if request.method == 'POST' and 'bulk_marcar_cortado' in request.POST:
        unidad_ids = request.POST.getlist('unidad_ids')
        taller_confeccion_id = request.POST.get('taller_confeccion_id')

        if unidad_ids:
            taller_conf = None
            if taller_confeccion_id:
                taller_conf = Taller.objects.filter(
                    pk=taller_confeccion_id, tipo__in=['CONFECCION', 'AMBOS']
                ).first()
            with transaction.atomic():
                unidades = list(UnidadFisica.objects.select_for_update().filter(pk__in=unidad_ids, estado_produccion='CORTE', taller_corte=taller))
                if unidades:
                    edits = []
                    for unidad in unidades:
                        antes = snapshot(unidad)
                        unidad.avanzar_estado('CORTE_LISTO')
                        if taller_conf:
                            unidad.taller_confeccion = taller_conf
                            if taller_conf.precio_estandar_confeccion:
                                unidad.costo_confeccion_real = taller_conf.precio_estandar_confeccion
                            unidad.avanzar_estado('CONFECCION')
                        edits.append((unidad, antes))
                    bulk_update_with_history([u for u, _ in edits], UnidadFisica, ['estado_produccion', 'fecha_corte', 'taller_confeccion', 'costo_confeccion_real', 'fecha_confeccion'])
                    audit_bulk_editar(request, edits)
                    generar_remito_para_taller(taller)
                    if taller_conf:
                        generar_remito_para_taller(taller_conf)
                    count = len(edits)
                    if taller_conf:
                        return _ajax_or_redirect(request, f'{count} unidad{"es" if count > 1 else ""} marcada{"s" if count > 1 else ""} como cortada{"s" if count > 1 else ""} y enviada{"s" if count > 1 else ""} a {taller_conf.nombre}.', ('produccion:taller_detail', pk))
                    else:
                        return _ajax_or_redirect(request, f'{count} unidad{"es" if count > 1 else ""} marcada{"s" if count > 1 else ""} como cortada{"s" if count > 1 else ""}.', ('produccion:taller_detail', pk))
        else:
            return _ajax_warn(request, 'Seleccioná al menos una unidad.', ('produccion:taller_detail', pk))
        return redirect('produccion:taller_detail', pk=pk)

    # POST bulk: enviar cortes listos a confección
    if request.method == 'POST' and 'bulk_enviar_confeccion' in request.POST:
        unidad_ids = request.POST.getlist('unidad_ids')
        taller_confeccion_id = request.POST.get('taller_confeccion_id')

        if unidad_ids and taller_confeccion_id:
            taller_conf = Taller.objects.filter(
                pk=taller_confeccion_id, tipo__in=['CONFECCION', 'AMBOS']
            ).first()
            if taller_conf:
                with transaction.atomic():
                    unidades = list(UnidadFisica.objects.select_for_update().filter(pk__in=unidad_ids, estado_produccion='CORTE_LISTO', taller_corte=taller))
                    if unidades:
                        edits = []
                        for unidad in unidades:
                            antes = snapshot(unidad)
                            unidad.taller_confeccion = taller_conf
                            if taller_conf.precio_estandar_confeccion:
                                unidad.costo_confeccion_real = taller_conf.precio_estandar_confeccion
                            unidad.avanzar_estado('CONFECCION')
                            edits.append((unidad, antes))
                        bulk_update_with_history([u for u, _ in edits], UnidadFisica, ['taller_confeccion', 'costo_confeccion_real', 'estado_produccion', 'fecha_confeccion'])
                        audit_bulk_editar(request, edits)
                        generar_remito_para_taller(taller)
                        generar_remito_para_taller(taller_conf)
                        count = len(edits)
                        return _ajax_or_redirect(request, f'{count} unidad{"es" if count > 1 else ""} enviada{"s" if count > 1 else ""} a confección en {taller_conf.nombre}.', ('produccion:taller_detail', pk))
            else:
                return _ajax_error(request, 'Taller de confección no válido.', ('produccion:taller_detail', pk))
        else:
            return _ajax_warn(request, 'Seleccioná al menos una unidad y un taller.', ('produccion:taller_detail', pk))
        return redirect('produccion:taller_detail', pk=pk)

    # POST para marcar corte como recibido (CORTE → CORTE_LISTO) — single unit fallback
    if request.method == 'POST' and 'marcar_recibido' in request.POST:
        unidad_id = request.POST.get('unidad_id')
        unidad = get_object_or_404(UnidadFisica, pk=unidad_id)
        
        if unidad.estado_produccion == 'CORTE':
            antes = snapshot(unidad)
            unidad.avanzar_estado('CORTE_LISTO')
            unidad.save()
            audit_editar(request, unidad, antes)
            return _ajax_or_redirect(request, 'Corte marcado como recibido en stock.', ('produccion:taller_detail', pk))
        return redirect('produccion:taller_detail', pk=pk)
    
    # POST para enviar a siguiente fase — single unit fallback
    if request.method == 'POST' and 'unidad_avanzar' in request.POST:
        unidad_id = request.POST.get('unidad_id')
        unidad = get_object_or_404(UnidadFisica, pk=unidad_id)
        
        antes = snapshot(unidad)
        try:
            # De CORTE_LISTO a CONFECCION: requiere seleccionar taller de confección
            if unidad.estado_produccion == 'CORTE_LISTO':
                taller_confeccion_id = request.POST.get('taller_confeccion_id')
                if not taller_confeccion_id:
                    return _ajax_error(request, 'Debe seleccionar un taller de confección.', ('produccion:taller_detail', pk))
                
                taller_confeccion = Taller.objects.filter(
                    pk=taller_confeccion_id,
                    tipo__in=['CONFECCION', 'AMBOS']
                ).first()
                
                if not taller_confeccion:
                    return _ajax_error(request, 'El taller seleccionado no es válido para confección.', ('produccion:taller_detail', pk))
                
                # Asignar taller y precio estándar si existe
                unidad.taller_confeccion = taller_confeccion
                if taller_confeccion.precio_estandar_confeccion:
                    unidad.costo_confeccion_real = taller_confeccion.precio_estandar_confeccion
                
                unidad.avanzar_estado('CONFECCION')
            
            elif unidad.estado_produccion == 'CORTE':
                unidad.avanzar_estado('CORTE_LISTO')
                
            elif unidad.estado_produccion == 'CONFECCION':
                unidad.avanzar_estado('STOCK')
            
            unidad.save()
            audit_editar(request, unidad, antes)
            return _ajax_or_redirect(request, f'Unidad avanzó a {unidad.get_estado_produccion_display()}.', ('produccion:taller_detail', pk))
        except ValueError as e:
            return _ajax_error(request, str(e), ('produccion:taller_detail', pk))

    # POST: confirmar pagos de unidades sin abonar (con monto custom por unidad)
    if request.method == 'POST' and 'confirmar_pagos_sin_abonar' in request.POST:
        unidad_ids = request.POST.getlist('pagar_unidad_ids')
        if not unidad_ids:
            return _ajax_warn(request, 'Seleccioná al menos una unidad para abonar.', ('produccion:taller_detail', pk))
        if not tiene_permiso(request.user, 'talleres.pagos'):
            return _ajax_error(request, 'No tenés permisos para registrar pagos a talleres.', ('produccion:taller_detail', pk))

        with transaction.atomic():
            unidades_pay = []
            edits = []
            monto_total = Decimal('0')
            ahora = timezone.now()
            for uid in unidad_ids:
                try:
                    uid_int = int(uid)
                except (ValueError, TypeError):
                    continue
                unidad = UnidadFisica.objects.select_for_update().filter(pk=uid_int, is_deleted=False).first()
                if not unidad:
                    continue
                # Determinar tipo según relación con el taller
                tipo = None
                if unidad.taller_corte_id == taller.pk and not unidad.pagado_corte and unidad.estado_produccion != 'CORTE':
                    tipo = 'CORTE'
                elif unidad.taller_confeccion_id == taller.pk and not unidad.pagado_confeccion:
                    tipo = 'CONFECCION'
                if not tipo:
                    continue

                antes = snapshot(unidad)
                # Leer monto custom del POST
                raw = request.POST.get(f'monto_custom_{uid}', '')
                s = str(raw or '').strip()
                if s == '':
                    new_cost = unidad.costo_corte_real if tipo == 'CORTE' else unidad.costo_confeccion_real
                else:
                    if s.startswith(',') or s.startswith('.'):
                        s = '0' + s
                    last_dot = s.rfind('.')
                    last_comma = s.rfind(',')
                    if last_dot != -1 and last_comma != -1:
                        if last_comma > last_dot:
                            s = s.replace('.', '').replace(',', '.')
                        else:
                            s = s.replace(',', '')
                    else:
                        s = s.replace(',', '.')
                    try:
                        new_cost = Decimal(s)
                    except Exception:
                        return _ajax_error(request, f'Monto inválido en unidad #{uid}.', ('produccion:taller_detail', pk))

                fields = []
                if tipo == 'CORTE':
                    if new_cost != unidad.costo_corte_real:
                        unidad.costo_corte_real = new_cost
                        fields.append('costo_corte_real')
                    unidad.pagado_corte = True
                    unidad.fecha_pago_corte = ahora
                    fields.extend(['pagado_corte', 'fecha_pago_corte'])
                else:
                    if new_cost != unidad.costo_confeccion_real:
                        unidad.costo_confeccion_real = new_cost
                        fields.append('costo_confeccion_real')
                    unidad.pagado_confeccion = True
                    unidad.fecha_pago_confeccion = ahora
                    fields.extend(['pagado_confeccion', 'fecha_pago_confeccion'])

                monto_total += new_cost
                edits.append((unidad, antes, fields))
                unidades_pay.append((unidad, tipo))

            if not edits:
                return _ajax_warn(request, 'No hay unidades válidas para abonar.', ('produccion:taller_detail', pk))

            # Agrupar por conjunto de campos para bulk_update
            by_fields = {}
            for unidad, antes, fields in edits:
                key = tuple(sorted(fields))
                by_fields.setdefault(key, []).append((unidad, antes))
            for fields_key, unit_list in by_fields.items():
                bulk_update_with_history([u for u, _ in unit_list], UnidadFisica, list(fields_key))

            audit_bulk_editar(request, [(u, a) for u, a, _ in edits])

            # Crear PagoTaller individual por unidad (sin remito, para facilitar borrado)
            for unidad, tipo in unidades_pay:
                monto = unidad.costo_corte_real if tipo == 'CORTE' else unidad.costo_confeccion_real
                pago = PagoTaller.objects.create(
                    taller=taller,
                    tipo=tipo,
                    monto_total=monto,
                    notas=f'Pago individual #{unidad.pk}',
                    registrado_por=request.user if request.user.is_authenticated else None,
                )
                pago.unidades.set([unidad])

            # Generar remito automático para este taller (del día)
            generar_remito_para_taller(taller)

            return _ajax_or_redirect(
                request,
                f'Pago de ${monto_total} registrado ({len(unidades_pay)} unidad{"es" if len(unidades_pay) > 1 else ""}).',
                ('produccion:taller_detail', pk),
            )

    # Para GET: pasar talleres de confección disponibles por si avanzamos a CONFECCION.
    # ActiveManager ya filtra is_deleted=False.
    talleres_confeccion = list(
        Taller.objects.filter(tipo__in=['CONFECCION', 'AMBOS']).only(
            'pk', 'nombre', 'precio_estandar_confeccion',
        ).order_by('nombre')
    )
    
    # Calcular deuda total pendiente de pago (confección en stock)
    deuda_pendiente = sum(
        u.costo_confeccion_real for u in stock_pendiente
    )

    # Calcular deuda de cortes pendientes de pago
    deuda_corte_pendiente = sum(
        u.costo_corte_real for u in cortes_pendientes_pago
    )

    # ─── Totales para el template ───
    total_cortes_pendientes = sum(u.costo_corte_real for u in cortes_pendientes_pago)

    confecciones_pendientes_pago = []
    if taller.tipo in ('CONFECCION', 'AMBOS'):
        for u in en_confeccion:
            if not u.pagado_confeccion:
                confecciones_pendientes_pago.append(u)
        confecciones_pendientes_pago.extend(stock_pendiente)
    total_confecciones_pendientes = sum(
        u.costo_confeccion_real for u in confecciones_pendientes_pago
    )

    # Filtro de sección (historial de cortes / historial de pagos)
    seccion_filter = request.GET.get('seccion', '')  # '' = ambas, 'historial', 'pagos'

    # Historial de pagos — último mes, paginado de a 5.
    desde = timezone.now() - timezone.timedelta(days=30)
    pagos_qs = (
        PagoTaller.objects.filter(taller=taller, fecha__gte=desde)
        .select_related('registrado_por', 'remito_taller')
        .prefetch_related('unidades__modelo')
        .order_by('-fecha')
    )
    pagos_paginator = Paginator(pagos_qs, 5)
    pagos_page = pagos_paginator.get_page(request.GET.get('pagos_page', 1))
    historial_pagos_total = pagos_paginator.count

    # Historial de remitos del taller — agrupados por mes.
    # No precargamos todas las unidades de los remitos históricos; se cargan bajo demanda (on click).
    remitos_qs = list(
        RemitoTaller.objects.filter(taller=taller)
        .select_related('registrado_por')
        .annotate(
            unidades_count=Count('unidades'),
        )
        .order_by('-fecha', '-pk')
    )
    remitos_total = len(remitos_qs)

    # Agrupar por mes (año-mes) para mostrar como acordeón
    MESES_ES = ['', 'Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio',
                'Julio', 'Agosto', 'Septiembre', 'Octubre', 'Noviembre', 'Diciembre']
    remitos_por_mes = OrderedDict()
    for r in remitos_qs:
        key = r.fecha.strftime('%Y-%m')
        if key not in remitos_por_mes:
            mes_num = r.fecha.month
            anio_corto = r.fecha.strftime('%y')
            remitos_por_mes[key] = {
                'mes_anio': f"{MESES_ES[mes_num]} {anio_corto}",
                'remitos': [],
                'count': 0,
            }
        remitos_por_mes[key]['remitos'].append(r)
        remitos_por_mes[key]['count'] += 1

    # Calcular montos de pagos para todos los remitos
    rids_todos = [r.pk for r in remitos_qs]
    monto_por = _monto_suma_pagos_taller_por_remito_ids(taller.pk, rids_todos)
    zd = Decimal('0')
    for month_data in remitos_por_mes.values():
        for o in month_data['remitos']:
            o.monto_pagos_taller = monto_por.get(o.pk, zd)

    # Historial de completadas — últimos 5.
    historial_paginator = Paginator(qs_completadas, 5)
    completadas_page = historial_paginator.get_page(request.GET.get('historial_page', 1))
    completadas_total = historial_paginator.count

    return render(request, 'produccion/taller_detail.html', {
        'taller': taller,
        'en_corte': en_corte,
        'cortes_listos': cortes_listos,
        'en_confeccion': en_confeccion,
        'cortes_pendientes_pago': cortes_pendientes_pago,
        'deuda_corte_pendiente': deuda_corte_pendiente,
        'total_cortes_pendientes': total_cortes_pendientes,
        'confecciones_pendientes_pago': confecciones_pendientes_pago,
        'deuda_confeccion_pendiente': deuda_pendiente,
        'total_confecciones_pendientes': total_confecciones_pendientes,
        'completadas': completadas_page,
        'talleres_confeccion': talleres_confeccion,
        'historial_pagos': pagos_page,
        'historial_pagos_total': historial_pagos_total,
        'remitos_por_mes': remitos_por_mes,
        'remitos_taller_total': remitos_total,
        'completadas_total': completadas_total,
        'seccion_filter': seccion_filter,
    })


@login_required
@permiso_required('talleres.pagos')
def pago_comprobante(request, pago_pk):
    """Genera un comprobante de pago imprimible."""
    pago = get_object_or_404(PagoTaller.objects.prefetch_related('unidades__modelo'), pk=pago_pk)
    return render(request, 'produccion/pago_comprobante.html', {'pago': pago})


@login_required
@permiso_required('talleres.pagos')
@require_POST
def pago_taller_delete(request, pk):
    """
    Elimina un PagoTaller desde el historial de pagos.
    - Revierte pagado_* a False en todas sus unidades (vuelven a "Pendiente de pago")
    - Remueve cada unidad del RemitoTaller asociado (si existe)
    - Si el remito queda vacío, lo elimina
    - Elimina el PagoTaller (desconecta la señal post_delete para evitar doble procesamiento)
    """
    from django.db.models.signals import post_delete
    from .signals import _on_pago_taller_deleted

    pago = get_object_or_404(
        PagoTaller.objects.select_related('taller', 'remito_taller').prefetch_related('unidades'),
        pk=pk
    )
    taller_pk = pago.taller_id

    with transaction.atomic():
        # 1. Revertir cada unidad a "pendiente de pago"
        for unidad in pago.unidades.all():
            antes = snapshot(unidad)
            if pago.tipo == 'CORTE':
                hist = None
                for h in UnidadFisica.history.filter(id=unidad.pk).order_by('-history_date'):
                    if not h.pagado_corte:
                        hist = h
                        break
                if hist is not None:
                    unidad.pagado_corte = hist.pagado_corte
                    unidad.fecha_pago_corte = hist.fecha_pago_corte
                    unidad.costo_corte_real = hist.costo_corte_real
                else:
                    unidad.pagado_corte = False
                    unidad.fecha_pago_corte = None
                unidad.save()
            else:
                hist = _historial_confeccion_antes_del_pago(unidad.pk)
                if hist is not None:
                    unidad.pagado_confeccion = hist.pagado_confeccion
                    unidad.fecha_pago_confeccion = hist.fecha_pago_confeccion
                    unidad.costo_confeccion_real = hist.costo_confeccion_real
                else:
                    unidad.pagado_confeccion = False
                    unidad.fecha_pago_confeccion = None
                unidad.save()
            audit_editar(request, unidad, antes)

        # 2. Remover unidades del RemitoTaller asociado
        remito = pago.remito_taller
        if remito:
            for unidad in pago.unidades.all():
                remito.unidades.remove(unidad)
            if remito.unidades.count() == 0:
                audit_eliminar(request, remito)
                remito.delete()

        # 3. Eliminar PagoTaller (desconectar señal para evitar doble procesamiento)
        audit_eliminar(request, pago)
        post_delete.disconnect(_on_pago_taller_deleted, sender=PagoTaller)
        try:
            pago.delete()
        finally:
            post_delete.connect(_on_pago_taller_deleted, sender=PagoTaller)

    return _ajax_or_redirect(
        request,
        f'Pago #{pk} eliminado. Las unidades volvieron a pendiente de pago.',
        ('produccion:taller_detail', taller_pk),
    )


@login_required
@permiso_required('talleres.ver')
def taller_remito_ver(request, pk):
    """Ver/imprimir remito de taller."""
    remito = get_object_or_404(
        RemitoTaller.objects.select_related('taller', 'registrado_por').prefetch_related('unidades__modelo'),
        pk=pk,
    )
    config = ConfiguracionSistema.get_solo()
    app_nombre = config.nombre_app if config and config.nombre_app else 'Koux Flexible'
    app_logo_url = config.logo.url if config and config.logo else ''
    unidades_qs = list(remito.unidades.select_related('modelo').all())
    total_abonado_remito = Decimal('0')
    for u in unidades_qs:
        if remito.tipo in ('CORTE', 'MIXTO'):
            if u.pagado_corte and u.costo_corte_real is not None:
                total_abonado_remito += u.costo_corte_real
        if remito.tipo in ('CONFECCION', 'MIXTO'):
            if u.pagado_confeccion and u.costo_confeccion_real is not None:
                total_abonado_remito += u.costo_confeccion_real

    return render(request, 'produccion/remito_taller_ver.html', {
        'remito': remito,
        'taller': remito.taller,
        'unidades': unidades_qs,
        'total_abonado_remito': total_abonado_remito,
        'app_nombre': app_nombre,
        'app_logo_url': app_logo_url,
    })


@login_required
@permiso_required('talleres.ver')
def taller_remito_snippet(request, pk):
    """Retorna el fragmento HTML del acordeón de un remito específico para carga diferida."""
    remito = get_object_or_404(
        RemitoTaller.objects.select_related('taller', 'registrado_por').prefetch_related(
            'unidades__modelo',
            'unidades__pagos_taller',
            'pagos_del_remito',
        ),
        pk=pk,
    )
    unidades_qs = list(remito.unidades.all())
    monto_por = _monto_suma_pagos_taller_por_remito_ids(remito.taller_id, [remito.pk])
    monto_pagos_taller = monto_por.get(remito.pk, Decimal('0'))

    return render(request, 'produccion/includes/remito_detail_snippet.html', {
        'remito': remito,
        'unidades': unidades_qs,
        'monto_pagos_taller': monto_pagos_taller,
    })


@login_required
@permiso_required('talleres.ver')
def taller_remito_create(request, pk):
    """Wizard/form para crear un remito persistido para el taller.

    GET: muestra un formulario con unidades no pagadas (incluye CONFECCION y STOCK no pagado).
    POST: crea el remito recién al confirmar.
    """
    taller = get_object_or_404(Taller, pk=pk)
    # Unidades no pagadas de confección: incluye las que están en confección + stock pendiente pago.
    unidades_no_pagadas = list(
        UnidadFisica.objects.filter(
            is_deleted=False,
            taller_confeccion=taller,
        ).filter(
            Q(estado_produccion='CONFECCION') | Q(estado_produccion__in=['STOCK', 'VENDIDO', 'PERSONALIZADA'], pagado_confeccion=False)
        ).select_related('modelo', 'pedido', 'pedido__cliente').order_by('estado_produccion', 'fecha_creacion')
    )
    prechecked_ids = [u.pk for u in unidades_no_pagadas if u.estado_produccion == 'CONFECCION']

    if request.method == 'GET':
        return render(request, 'produccion/remito_taller_form.html', {
            'taller': taller,
            'unidades': unidades_no_pagadas,
            'prechecked_ids': prechecked_ids,
            'pks_pagado_remito': set(),
        })

    # POST: confirmar creación
    remito_unidad_ids = request.POST.getlist('remito_unidad_ids')
    remito_unidad_ids = [i for i in remito_unidad_ids if str(i).strip()]
    if not remito_unidad_ids:
        return _ajax_warn(request, 'Seleccioná al menos una campera para el remito.', ('produccion:taller_remito_create', pk))

    unidades_sel = list(
        UnidadFisica.objects.filter(pk__in=remito_unidad_ids, taller_confeccion=taller, is_deleted=False)
        .select_related('modelo')
    )
    if not unidades_sel:
        return _ajax_warn(request, 'No se encontraron unidades válidas para el remito.', ('produccion:taller_remito_create', pk))

    notas = (request.POST.get('notas') or '').strip()

    pay_ids_raw = [i for i in request.POST.getlist('pagar_unidad_ids') if str(i).strip()]
    if pay_ids_raw and not tiene_permiso(request.user, 'talleres.pagos'):
        return _ajax_error(request, 'No tenés permisos para registrar pagos a talleres.', ('produccion:taller_remito_create', pk))

    remito = RemitoTaller.objects.create(
        taller=taller,
        tipo='CONFECCION',
        notas=notas,
        registrado_por=request.user if request.user.is_authenticated else None,
    )
    remito.unidades.set(unidades_sel)

    pago_res = _taller_remito_registrar_pago_confeccion(
        request, taller, remito, ('produccion:taller_remito_create', pk), en_edicion_remito=False
    )
    if pago_res is not None:
        return pago_res

    return redirect(f"{reverse('produccion:taller_remito_ver', args=[remito.pk])}?preview=1")


def _historial_confeccion_antes_del_pago(unidad_pk):
    """Último estado histórico con confección no pagada (para revertir un abono del remito)."""
    for h in UnidadFisica.history.filter(id=unidad_pk).order_by('-history_date'):
        if not h.pagado_confeccion:
            return h
    return None


def _pago_taller_por_remito(remito_pk, taller_id):
    return list(
        PagoTaller.objects.filter(taller_id=taller_id).filter(
            Q(remito_taller_id=remito_pk) | Q(notas=f'Remito #{remito_pk}')
        ).distinct()
    )


def _monto_suma_pagos_taller_por_remito_ids(taller_id, rids):
    """
    Suma PagoTaller.monto_total por remito, igual criterio que reverter:
    remito vinculado o notas exactas 'Remito #id' en este taller.
    """
    if not rids:
        return {}
    rset = set(int(x) for x in rids)
    notas_por_id = {i: f'Remito #{i}' for i in rset}
    inv = {s: k for k, s in notas_por_id.items()}

    out = {}
    for p in (
        PagoTaller.objects.filter(taller_id=taller_id)
        .filter(
            Q(remito_taller_id__in=rset) | Q(notas__in=list(notas_por_id.values()))
        )
        .only('monto_total', 'remito_taller_id', 'notas')
    ):
        rid = None
        if p.remito_taller_id and p.remito_taller_id in rset:
            rid = p.remito_taller_id
        elif p.notas in inv and inv[p.notas] in rset:
            rid = inv[p.notas]
        if rid is not None and p.monto_total is not None:
            out[rid] = out.get(rid, Decimal('0')) + p.monto_total
    return out


def _revertir_pagos_taller_por_remito(request, remito) -> list:
    """
    Revierte estados y costo de unidades según historial y elimina PagoTaller
    vinculados. No modifica el remito. Retorna la lista de pago (ya borrados).
    """
    pk = remito.pk
    pagos = _pago_taller_por_remito(pk, remito.taller_id)
    if not pagos:
        return []

    edits = []
    seen_unit_ids = set()
    for pago in pagos:
        for unidad in pago.unidades.all():
            if unidad.pk in seen_unit_ids:
                continue
            seen_unit_ids.add(unidad.pk)
            antes = snapshot(unidad)
            hist = _historial_confeccion_antes_del_pago(unidad.pk)
            if hist is None:
                continue
            unidad.pagado_confeccion = hist.pagado_confeccion
            unidad.fecha_pago_confeccion = hist.fecha_pago_confeccion
            unidad.costo_confeccion_real = hist.costo_confeccion_real
            edits.append((unidad, antes))

    if edits:
        bulk_update_with_history(
            [u for u, _ in edits],
            UnidadFisica,
            ['pagado_confeccion', 'fecha_pago_confeccion', 'costo_confeccion_real'],
        )
        audit_bulk_editar(request, edits)

    for pago in pagos:
        audit_eliminar(request, pago)
        pago.delete()

    return pagos


def _remito_taller_pks_candidatas(taller, pks_ya_en_remito) -> set:
    pks_ya = set(pks_ya_en_remito) if pks_ya_en_remito is not None else set()
    return set(
        UnidadFisica.objects.filter(
            is_deleted=False,
            taller_confeccion=taller,
        )
        .filter(
            Q(estado_produccion='CONFECCION') |
            Q(estado_produccion__in=['STOCK', 'VENDIDO', 'PERSONALIZADA'], pagado_confeccion=False) |
            Q(pk__in=pks_ya)
        )
        .values_list('pk', flat=True)
    )


def _taller_remito_registrar_pago_confeccion(
    request, taller, remito, err_redirect, *, en_edicion_remito: bool = False
) -> Optional[HttpResponse]:
    """Crea/actualiza abono a partir del POST. El remito ya está guardado con sus unidades."""
    pay_ids_raw = [i for i in request.POST.getlist('pagar_unidad_ids') if str(i).strip()]
    if not pay_ids_raw:
        return None
    puede = tiene_permiso(request.user, 'talleres.pagos') or (
        en_edicion_remito and tiene_permiso(request.user, 'talleres.editar')
    )
    if not puede:
        return _ajax_error(
            request,
            'No tenés permisos para registrar pagos a talleres.',
            err_redirect,
        )

    precio_mode = (request.POST.get('precio_confeccion') or 'auto').strip()
    aplicar_precio = None
    if precio_mode == 'estandar':
        if not taller.precio_estandar_confeccion:
            return _ajax_error(
                request,
                'El taller no tiene precio estándar de confección configurado.',
                err_redirect,
            )
        aplicar_precio = taller.precio_estandar_confeccion

    with transaction.atomic():
        unidades_pay = list(
            UnidadFisica.objects.select_for_update()
            .filter(
                pk__in=pay_ids_raw,
                taller_confeccion=taller,
            )
            .filter(
                Q(estado_produccion__in=['STOCK', 'VENDIDO', 'PERSONALIZADA'], pagado_confeccion=False) |
                Q(estado_produccion='CONFECCION', pagado_confeccion=False)
            )
            .filter(is_deleted=False)
            .select_related('modelo')
        )
        if not unidades_pay:
            return _ajax_warn(
                request,
                'No hay unidades válidas para abonar (en confección o en stock, confección sin pago).',
                err_redirect,
            )
        in_remito = set(remito.unidades.values_list('pk', flat=True))
        for u in unidades_pay:
            if u.pk not in in_remito:
                return _ajax_error(
                    request,
                    'Las unidades abonadas deben formar parte del remito.',
                    err_redirect,
                )

        monto_total = Decimal('0')
        edits = []
        ahora = timezone.now()
        any_cost_changed = False
        for unidad in unidades_pay:
            antes = snapshot(unidad)
            if aplicar_precio is not None:
                new_cost = aplicar_precio
            else:
                raw = request.POST.get(f'costo_confeccion_{unidad.pk}', '')
                s = str(raw or '').strip()
                if s == '':
                    new_cost = unidad.costo_confeccion_real
                else:
                    if s.startswith(',') or s.startswith('.'):
                        s = '0' + s
                    last_dot = s.rfind('.')
                    last_comma = s.rfind(',')
                    if last_dot != -1 and last_comma != -1:
                        if last_comma > last_dot:
                            s = s.replace('.', '').replace(',', '.')
                        else:
                            s = s.replace(',', '')
                    else:
                        s = s.replace(',', '.')
                    try:
                        new_cost = Decimal(s)
                    except Exception:
                        return _ajax_error(
                            request,
                            f'Costo inválido en unidad #{unidad.pk}.',
                            err_redirect,
                        )
            if new_cost != unidad.costo_confeccion_real:
                unidad.costo_confeccion_real = new_cost
                any_cost_changed = True

            unidad.pagado_confeccion = True
            unidad.fecha_pago_confeccion = ahora
            monto_total += unidad.costo_confeccion_real
            edits.append((unidad, antes))

        fields = ['pagado_confeccion', 'fecha_pago_confeccion']
        if aplicar_precio is not None or any_cost_changed:
            fields.append('costo_confeccion_real')
        bulk_update_with_history([u for u, _ in edits], UnidadFisica, fields)
        audit_bulk_editar(request, edits)

        pago = PagoTaller.objects.create(
            taller=taller,
            tipo='CONFECCION',
            monto_total=monto_total,
            notas=f'Remito #{remito.pk}',
            remito_taller=remito,
            registrado_por=request.user if request.user.is_authenticated else None,
        )
        pago.unidades.set(unidades_pay)

    return None


@login_required
@permiso_required('talleres.editar')
def taller_remito_edit(request, pk):
    remito = get_object_or_404(RemitoTaller.objects.select_related('taller'), pk=pk)
    taller = remito.taller
    err = ('produccion:taller_remito_edit', pk)
    pks_ya = list(remito.unidades.values_list('pk', flat=True))

    if remito.tipo != 'CONFECCION':
        messages.info(request, 'Solo se pueden editar en la web remitos de confección (este es de otro tipo).')
        return redirect('produccion:taller_detail', pk=taller.pk)

    pks_pagado = set()
    for p in _pago_taller_por_remito(remito.pk, taller.pk):
        pks_pagado.update(p.unidades.values_list('pk', flat=True))

    if request.method == 'GET':
        unidades = list(
            UnidadFisica.objects.filter(
                is_deleted=False,
                taller_confeccion=taller,
            )
            .filter(
                Q(estado_produccion='CONFECCION') |
                Q(estado_produccion__in=['STOCK', 'VENDIDO', 'PERSONALIZADA'], pagado_confeccion=False) |
                Q(pk__in=pks_ya)
            )
            .select_related('modelo')
            .order_by('estado_produccion', 'fecha_creacion')
        )
        precheck_remito = set(pks_ya)
        return render(request, 'produccion/remito_taller_form.html', {
            'taller': taller,
            'remito': remito,
            'remito_edicion': True,
            'unidades': unidades,
            'prechecked_ids': precheck_remito,
            'pks_pagado_remito': pks_pagado,
        })

    remito_unidad_ids = request.POST.getlist('remito_unidad_ids')
    remito_unidad_ids = [i for i in remito_unidad_ids if str(i).strip()]
    if not remito_unidad_ids:
        return _ajax_warn(request, 'Debe quedar al menos una unidad en el remito.', err)

    candid = _remito_taller_pks_candidatas(taller, pks_ya)
    try:
        pids = [int(x) for x in remito_unidad_ids]
    except (TypeError, ValueError):
        return _ajax_error(request, 'ID de unidad no válido.', err)
    if not set(pids) <= candid:
        return _ajax_error(request, 'Incluiste unidades no válidas para el remito.', err)

    pay_proposed = [i for i in request.POST.getlist('pagar_unidad_ids') if str(i).strip()]
    for pi in pay_proposed:
        try:
            pni = int(pi)
        except (TypeError, ValueError):
            return _ajax_error(request, 'Abono: ID no válido.', err)
        if pni not in pids:
            return _ajax_error(
                request,
                'Solo se puede abonar unidades que figuren en el remito.',
                err,
            )
    if pay_proposed and not (
        tiene_permiso(request.user, 'talleres.pagos')
        or tiene_permiso(request.user, 'talleres.editar')
    ):
        return _ajax_error(
            request,
            'No tenés permisos para registrar o modificar pagos a talleres (requiere editar remitos o registrar pagos).',
            err,
        )

    notas = (request.POST.get('notas') or '').strip()

    with transaction.atomic():
        _revertir_pagos_taller_por_remito(request, remito)
        remito = RemitoTaller.objects.select_for_update().get(pk=remito.pk)
        remito.notas = notas
        remito.save()
        unidades_nuevas = list(
            UnidadFisica.objects.filter(
                pk__in=pids,
                taller_confeccion=taller,
                is_deleted=False,
            )
        )
        remito.unidades.set(unidades_nuevas)

    pago_res = _taller_remito_registrar_pago_confeccion(
        request, taller, remito, err, en_edicion_remito=True
    )
    if pago_res is not None:
        return pago_res
    return redirect(f"{reverse('produccion:taller_remito_ver', args=[remito.pk])}?preview=1")


@login_required
@permiso_required('talleres.editar')
@require_POST
def taller_remito_delete(request, pk):
    remito = get_object_or_404(RemitoTaller.objects.select_related('taller'), pk=pk)
    taller_pk = remito.taller_id

    with transaction.atomic():
        _revertir_pagos_taller_por_remito(request, remito)
        audit_eliminar(request, remito)
        remito.delete()

    return _ajax_or_redirect(
        request,
        f'Remito #{pk} eliminado; pagos y estados de unidades revertidos.',
        ('produccion:taller_detail', taller_pk),
    )


def _imagen_corte_url_para_modelo(modelo):
    """URL para etiqueta de corte: producción de este talle o de cualquier otro mismo nombre+color; si no, imagen de catálogo."""
    if not modelo:
        return None
    if modelo.imagen_produccion:
        return modelo.imagen_produccion.url
    otro = (
        Modelo.objects.filter(nombre=modelo.nombre, color=modelo.color)
        .exclude(imagen_produccion='')
        .exclude(imagen_produccion__isnull=True)
        .first()
    )
    if otro:
        return otro.imagen_produccion.url
    if modelo.imagen:
        return modelo.imagen.url
    return None


@login_required
@permiso_required('pipeline.ver')
def imprimir_corte(request, pk):
    """Genera una etiqueta imprimible para una unidad en corte."""
    unidad = get_object_or_404(
        UnidadFisica.objects.select_related('modelo', 'taller_corte', 'pedido'),
        pk=pk
    )
    # Resolver imagen para la etiqueta:
    # producción (este talle o hermano mismo nombre+color), luego stock del modelo;
    # para libres/personalizadas: primera imagen del pedido asociado
    imagen_url = None
    if unidad.modelo:
        imagen_url = _imagen_corte_url_para_modelo(unidad.modelo)
    if not imagen_url and unidad.pedido_id:
        primera_img = unidad.pedido.imagenes.first()
        if primera_img:
            imagen_url = primera_img.imagen.url
    return render(request, 'produccion/imprimir_corte.html', {
        'unidad': unidad,
        'taller': unidad.taller_corte,
        'imagen_url': imagen_url,
    })


@login_required
@permiso_required('pipeline.ver')
def etiqueta_custom(request):
    """Crea una etiqueta imprimible con datos personalizados."""
    # Solo modelos únicos por nombre (un representante de cada nombre)
    from django.db.models import Min
    modelos_pks = Modelo.objects.values('nombre').annotate(pk_min=Min('pk')).values_list('pk_min', flat=True)
    modelos = Modelo.objects.filter(pk__in=modelos_pks).order_by('nombre')

    modelo_id = request.GET.get('modelo_id', '')
    id_label = request.GET.get('id_label', '')
    modelo_nombre = request.GET.get('modelo_nombre', '')
    talle = request.GET.get('talle', '')
    color = request.GET.get('color', '')
    notas = request.GET.get('notas', '')

    imagen_url = None
    modelo_sel = None
    if modelo_id:
        try:
            modelo_sel = Modelo.objects.get(pk=modelo_id)
            imagen_url = _imagen_corte_url_para_modelo(modelo_sel)
            # Auto-complete campos si están vacíos
            if not modelo_nombre:
                modelo_nombre = modelo_sel.nombre
            if not talle:
                talle = modelo_sel.talle
            if not color:
                color = modelo_sel.color
        except Modelo.DoesNotExist:
            pass

    mostrar_etiqueta = bool(modelo_id or id_label or modelo_nombre)

    return render(request, 'produccion/etiqueta_custom.html', {
        'modelos': modelos,
        'modelo_sel': modelo_sel,
        'imagen_url': imagen_url,
        'id_label': id_label,
        'modelo_nombre': modelo_nombre,
        'talle': talle,
        'color': color,
        'notas': notas,
        'mostrar_etiqueta': mostrar_etiqueta,
    })


@login_required
@permiso_required('talleres.crear')
def taller_create(request):
    form = TallerForm(request.POST or None)
    if form.is_valid():
        taller = form.save()
        cache.delete('talleres_menu')
        audit_crear(request, taller)
        messages.success(request, 'Taller creado correctamente.')
        return redirect('produccion:taller_list')
    return render(request, 'produccion/taller_form.html', {'form': form, 'titulo': 'Nuevo Taller'})


@login_required
@permiso_required('talleres.editar')
def taller_edit(request, pk):
    taller = get_object_or_404(Taller, pk=pk)
    antes = snapshot(taller)
    form = TallerForm(request.POST or None, instance=taller)
    if form.is_valid():
        taller = form.save()
        cache.delete('talleres_menu')
        audit_editar(request, taller, antes)
        messages.success(request, 'Taller actualizado.')
        return redirect('produccion:taller_list')
    return render(request, 'produccion/taller_form.html', {'form': form, 'titulo': f'Editar {taller.nombre}'})


@login_required
@permiso_required('talleres.eliminar')
def taller_delete(request, pk):
    taller = get_object_or_404(Taller, pk=pk)
    if request.method == 'POST':
        audit_eliminar(request, taller)
        taller.soft_delete(user=request.user)
        cache.delete('talleres_menu')
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'ok': True, 'msg': 'Taller eliminado.'})
        messages.success(request, 'Taller eliminado.')
        return redirect('produccion:taller_list')
    return render(request, 'produccion/confirm_delete.html', {'objeto': taller, 'tipo': 'Taller'})


@login_required
@permiso_required('talleres.ver')
def taller_export(request):
    talleres = Taller.objects.annotate(
        num_cortes=Count('cortes', filter=Q(cortes__is_deleted=False)), num_confecciones=Count('confecciones', filter=Q(confecciones__is_deleted=False))
    )
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="talleres.csv"'
    response.write('\ufeff')  # BOM for Excel
    writer = csv.writer(response, delimiter=';')
    writer.writerow(['Nombre', 'Tipo', 'Contacto', 'Dirección', 'Cortes', 'Confecciones'])
    for t in talleres:
        writer.writerow([t.nombre, t.get_tipo_display(), t.contacto, t.direccion, t.num_cortes, t.num_confecciones])
    return response


# ─── Modelos ──────────────────────────────────────────────────
@login_required
@permiso_required('modelos.ver')
def modelo_list(request):
    from django.db.models import Count
    from django.db.models import Q as DJQ
    modelos_qs = Modelo.objects.select_related(
        'taller_corte', 'taller_confeccion'
    ).annotate(
        num_unidades=Count('unidades', filter=Q(unidades__is_deleted=False, unidades__pedido__isnull=True)),
        # Stock disponible: excluir unidades con DetallePedido activo (vendidas/reservadas).
        # Si el detalle está soft-deleted, la unidad vuelve a ser disponible.
        en_stock=Count(
            'unidades',
            filter=Q(
                unidades__estado_produccion='STOCK',
                unidades__is_deleted=False,
                unidades__deposito__isnull=True,
                unidades__pedido__isnull=True,
            )
            & (Q(unidades__detallepedido__isnull=True) | Q(unidades__detallepedido__is_deleted=True)),
        ),
        en_corte=Count('unidades', filter=Q(unidades__estado_produccion__in=['PENDIENTE', 'CORTE', 'CORTE_LISTO'], unidades__is_deleted=False, unidades__pedido__isnull=True)),
        en_confeccion=Count('unidades', filter=Q(unidades__estado_produccion='CONFECCION', unidades__is_deleted=False, unidades__pedido__isnull=True)),
    )
    q = request.GET.get('q', '').strip()
    estado_filter = request.GET.get('estado', '').strip()
    genero_filter = request.GET.get('genero', '').strip()

    if q:
        modelos_qs = modelos_qs.filter(
            Q(nombre__icontains=q) | Q(color__icontains=q) | Q(talle__icontains=q)
        )

    # ── Evaluate ONCE — all badge counts and grouping use this list ──
    all_modelos = list(modelos_qs)

    # Badge totals from the list (no extra DB queries)
    badge_total_stock = sum(m.en_stock for m in all_modelos)
    badge_total_corte = sum(m.en_corte for m in all_modelos)
    badge_total_confeccion = sum(m.en_confeccion for m in all_modelos)
    badge_total_unidades = badge_total_stock + badge_total_corte + badge_total_confeccion

    # Gender totals from the same list
    genero_totals = {}
    for m in all_modelos:
        units = m.en_stock + m.en_corte + m.en_confeccion
        genero_totals[m.genero] = genero_totals.get(m.genero, 0) + units
    badge_total_masculino = genero_totals.get('M', 0)
    badge_total_femenino = genero_totals.get('F', 0)
    badge_total_singenero = genero_totals.get('U', 0)
    badge_total_accesorios = genero_totals.get('A', 0)

    # ── Apply display filters in Python (no extra DB query) ──
    filtered = all_modelos
    if estado_filter == 'stock':
        filtered = [m for m in filtered if m.en_stock > 0]
    elif estado_filter == 'corte':
        filtered = [m for m in filtered if m.en_corte > 0]
    elif estado_filter == 'confeccion':
        filtered = [m for m in filtered if m.en_confeccion > 0]
    if genero_filter in ('M', 'F', 'U', 'A'):
        filtered = [m for m in filtered if m.genero == genero_filter]

    # Cache exchange rate once for cost calculations
    dolar = TipoCambio.dolar_actual()
    
    # Cargar insumos únicamente para el modelo representativo de cada grupo (evita 4700 instanciaciones)
    rep_first_pks = {}
    for m in filtered:
        if m.nombre not in rep_first_pks:
            rep_first_pks[m.nombre] = m.pk
    insumos_por_modelo_id = {}
    if rep_first_pks:
        for mi in ModeloInsumo.objects.filter(modelo_id__in=list(rep_first_pks.values())).select_related('insumo'):
            insumos_por_modelo_id.setdefault(mi.modelo_id, []).append(mi)

    # Agrupar por nombre (una sola tarjeta) y adentro una fila por color.
    talles_order = Modelo.TALLES_STANDARD
    grupos = OrderedDict()
    for m in filtered:
        key = m.nombre
        if key not in grupos:
            # Costos desde el primer modelo representativo del grupo
            costo_ins = Decimal('0')
            for mi in insumos_por_modelo_id.get(m.pk, []):
                if mi.insumo.moneda == 'USD':
                    costo_ins += mi.cantidad * mi.insumo.costo_unitario * dolar
                else:
                    costo_ins += mi.cantidad * mi.insumo.costo_unitario
            costo_tall = m.costo_talleres
            costo_tot = costo_ins + costo_tall
            grupos[key] = {
                'nombre': m.nombre,
                'genero': m.get_genero_display(),
                'genero_code': m.genero,
                'precio_lista': m.precio_lista,
                'imagen': m.imagen if m.imagen else None,
                'first_pk': m.pk,  # edit del primer registro encontrado
                'costo_insumos': costo_ins,
                'costo_talleres': costo_tall,
                'costo_total': costo_tot,
                'margen_pesos': m.precio_lista - costo_tot,
                'margen_pct': round((m.precio_lista - costo_tot) / m.precio_lista * 100, 1) if m.precio_lista else 0,
                'precio_desactualizado': (
                    (m.costo_al_ajustar is None and costo_tot > 0) or
                    (m.costo_al_ajustar is not None and costo_tot > m.costo_al_ajustar * Decimal('1.05'))
                ) if costo_tot > 0 else False,
                'aumento_costo_pct': (
                    round(float((costo_tot - m.costo_al_ajustar) / m.costo_al_ajustar * 100), 1)
                    if m.costo_al_ajustar and m.costo_al_ajustar > 0 else None
                ),
                'colores': {},  # color -> {talles:{}}
                'total_unidades': 0,
                'total_stock': 0,
                'total_corte': 0,
                'total_confeccion': 0,
            }
        g = grupos[key]
        c = g['colores'].setdefault(m.color, {'talles': {}, 'first_pk': m.pk})
        if m.pk < c['first_pk']:
            c['first_pk'] = m.pk
        # guardar celda por talle (o UNI)
        c['talles'][m.talle] = {
            'pk': m.pk,
            'num_unidades': m.num_unidades,
            'en_stock': m.en_stock,
            'en_corte': m.en_corte,
            'en_confeccion': m.en_confeccion,
        }
        g['total_unidades'] += m.num_unidades
        g['total_stock'] += m.en_stock
        g['total_corte'] += m.en_corte
        g['total_confeccion'] += m.en_confeccion
        if m.imagen and not g['imagen']:
            g['imagen'] = m.imagen
        if m.pk < g['first_pk']:
            g['first_pk'] = m.pk

    grupos_list = []
    for g in grupos.values():
        es_accesorio = g['genero_code'] == 'A'
        colores_rows = []
        for color, info in sorted(g['colores'].items(), key=lambda it: (it[0] or '').lower()):
            if es_accesorio:
                cell = info['talles'].get(Modelo.TALLE_ACCESORIOS)
                talles_data = [
                    {
                        'talle': Modelo.TALLE_ACCESORIOS,
                        'talle_label': 'Único',
                        'pk': cell['pk'] if cell else None,
                        'num_unidades': cell['num_unidades'] if cell else 0,
                        'en_stock': cell['en_stock'] if cell else 0,
                        'en_corte': cell['en_corte'] if cell else 0,
                        'en_confeccion': cell['en_confeccion'] if cell else 0,
                        'existe': cell is not None,
                    }
                ]
            else:
                talles_data = []
                for t in talles_order:
                    cell = info['talles'].get(t)
                    talles_data.append({
                        'talle': t,
                        'talle_label': t,
                        'pk': cell['pk'] if cell else None,
                        'num_unidades': cell['num_unidades'] if cell else 0,
                        'en_stock': cell['en_stock'] if cell else 0,
                        'en_corte': cell['en_corte'] if cell else 0,
                        'en_confeccion': cell['en_confeccion'] if cell else 0,
                        'existe': cell is not None,
                    })
            colores_rows.append({'color': color, 'first_pk': info['first_pk'], 'talles_data': talles_data})

        g['es_accesorio'] = es_accesorio
        g['colores_rows'] = colores_rows
        g['colores_count'] = len(colores_rows)
        grupos_list.append(g)
    
    # ── Pseudo-modelo: Personalizadas (unidades sin modelo / custom) ──
    # Se muestra como "gran modelo" para tener visibilidad y acceso rápido (cacheado 60s).
    personal_base = DJQ(is_deleted=False) & (DJQ(es_personalizada=True) | DJQ(modelo__isnull=True))
    personal_agg = cache.get('personal_agg_summary')
    if personal_agg is None:
        personal_agg = UnidadFisica.objects.filter(personal_base).aggregate(
            total=Count('id'),
            en_stock=Count('id', filter=DJQ(estado_produccion='STOCK')),
            en_corte=Count('id', filter=DJQ(estado_produccion__in=['PENDIENTE', 'CORTE', 'CORTE_LISTO'])),
            en_confeccion=Count('id', filter=DJQ(estado_produccion='CONFECCION')),
            en_personalizada=Count('id', filter=DJQ(estado_produccion='PERSONALIZADA')),
            vendidas=Count('id', filter=DJQ(estado_produccion='VENDIDO')),
            con_pedido=Count('id', filter=DJQ(pedido__isnull=False)),
            en_deposito=Count('id', filter=DJQ(deposito__isnull=False)),
            sin_modelo=Count('id', filter=DJQ(modelo__isnull=True)),
        )
        cache.set('personal_agg_summary', personal_agg, 60)

    # Lista corta para el pie de página (tipografía chica; no listar cientos)
    personal_list_max = 10
    personal_qs = (
        UnidadFisica.objects.filter(personal_base)
        .select_related('modelo')
        .only('pk', 'estado_produccion', 'notas_medidas', 'modelo__id', 'modelo__nombre', 'modelo__talle', 'modelo__color')
        .order_by('-pk')[:personal_list_max]
    )
    personalizadas_items = []
    for u in personal_qs:
        if u.modelo_id:
            label = f'{u.modelo.nombre} {u.modelo.talle} {u.modelo.color}'.strip()
        else:
            nm = (u.notas_medidas or '').strip()
            label = nm if nm else 'Sin modelo'
        if len(label) > 52:
            label = label[:49] + '…'
        personalizadas_items.append({
            'pk': u.pk,
            'estado': u.get_estado_produccion_display(),
            'label': label,
        })
    total_p = personal_agg.get('total') or 0
    personalizadas_list_more = max(0, total_p - len(personalizadas_items))

    # Contar modelos por género (contar grupos, no registros individuales)
    return render(request, 'produccion/modelo_list.html', {
        'grupos': grupos_list,
        'personalizadas': personal_agg,
        'personalizadas_items': personalizadas_items,
        'personalizadas_list_more': personalizadas_list_more,
        'talles': talles_order,
        'q': q,
        'estado_filter': estado_filter,
        'genero_filter': genero_filter,
        'total_stock': badge_total_stock,
        'total_corte': badge_total_corte,
        'total_confeccion': badge_total_confeccion,
        'total_unidades': badge_total_unidades,
        'total_masculino': badge_total_masculino,
        'total_femenino': badge_total_femenino,
        'total_singenero': badge_total_singenero,
        'total_accesorios': badge_total_accesorios,
    })


@login_required
@permiso_required('modelos.crear')
def modelo_create(request):
    form = ModeloForm(request.POST or None, request.FILES or None)
    if form.is_valid():
        nombre = form.cleaned_data['nombre']
        color = form.cleaned_data['color']
        genero = form.cleaned_data['genero']
        precio_lista = form.cleaned_data['precio_lista']
        imagen = form.cleaned_data.get('imagen')
        imagen_produccion = form.cleaned_data.get('imagen_produccion')
        creados = 0
        if genero == 'A':
            _, created = Modelo.objects.get_or_create(
                nombre=nombre, talle=Modelo.TALLE_ACCESORIOS, color=color,
                defaults={
                    'genero': genero,
                    'precio_lista': precio_lista,
                    'imagen': imagen or '',
                    'imagen_produccion': imagen_produccion or '',
                },
            )
            if created:
                creados = 1
        else:
            for talle in Modelo.TALLES_STANDARD:
                _, created = Modelo.objects.get_or_create(
                    nombre=nombre, talle=talle, color=color,
                    defaults={
                        'genero': genero,
                        'precio_lista': precio_lista,
                        'imagen': imagen or '',
                        'imagen_produccion': imagen_produccion or '',
                    }
                )
                if created:
                    creados += 1
        if creados:
            # Audit the first one as representative
            primero = Modelo.objects.filter(nombre=nombre, color=color).first()
            if primero:
                audit_crear(request, primero)
            if genero == 'A':
                messages.success(request, f'Accesorio "{nombre} - {color}" creado (sin variación de talle).')
            else:
                messages.success(request, f'Modelo "{nombre} - {color}" creado con {creados} talles.')
        else:
            if genero == 'A':
                messages.warning(request, f'Ya existe "{nombre} - {color}" como accesorio.')
            else:
                messages.warning(request, f'El modelo "{nombre} - {color}" ya existe con todos los talles.')
        cache.delete('todos_modelos_list')
        return redirect('produccion:modelo_list')
    return render(request, 'produccion/modelo_form.html', {'form': form, 'titulo': 'Nuevo Modelo'})


def _consolidar_grupo_si_accesorio(request, canonical: Modelo, *, original_nombre: str, original_color: str):
    """Si el modelo es Accesorios, deja un solo registro con talle UNI y fusiona el resto del grupo.

    Reasigna unidades al modelo canónico y elimina físicamente los otros Modelo (evita choques
    con unique nombre+talle+color al pasar a UNI).
    """
    if canonical.genero != 'A':
        return canonical, 0

    absorbed = 0
    grupo = list(
        Modelo.objects.filter(
            Q(nombre=original_nombre, color=original_color) | Q(pk=canonical.pk)
        ).distinct().order_by('pk')
    )
    otros = [m for m in grupo if m.pk != canonical.pk]

    for otro in otros:
        UnidadFisica.objects.filter(modelo=otro).update(modelo=canonical)
        ModeloInsumo.objects.filter(modelo=otro).delete()
        audit_eliminar(request, otro)
        otro.delete(hard_delete=True)
        absorbed += 1

    canonical.refresh_from_db()

    extras_uni = list(
        Modelo.objects.filter(
            nombre=canonical.nombre,
            color=canonical.color,
            talle=Modelo.TALLE_ACCESORIOS,
        ).exclude(pk=canonical.pk)
    )
    for ex in extras_uni:
        UnidadFisica.objects.filter(modelo=ex).update(modelo=canonical)
        ModeloInsumo.objects.filter(modelo=ex).delete()
        audit_eliminar(request, ex)
        ex.delete(hard_delete=True)
        absorbed += 1

    if canonical.talle != Modelo.TALLE_ACCESORIOS:
        canonical.talle = Modelo.TALLE_ACCESORIOS
        canonical.save(update_fields=['talle'])

    canonical.refresh_from_db()
    return canonical, absorbed


@login_required
@permiso_required('modelos.editar')
def modelo_edit(request, pk):
    # Pre-cargamos talleres para evitar queries extra al calcular costos.
    modelo = get_object_or_404(
        Modelo.objects.select_related('taller_corte', 'taller_confeccion'),
        pk=pk,
    )
    # snapshot solo se necesita para auditoría en POST.
    antes = snapshot(modelo) if request.method == 'POST' else None
    # Guardar nombre y color originales para propagar cambios al grupo
    original_nombre = modelo.nombre
    original_color = modelo.color
    form = ModeloForm(request.POST or None, request.FILES or None, instance=modelo)
    # En edición, ocultar talle (se edita el grupo completo)
    if 'talle' in form.fields:
        del form.fields['talle']

    # Formset de insumos del modelo
    from django.forms import BaseModelFormSet

    class _ModeloInsumoBaseFormSet(BaseModelFormSet):
        def clean(self):
            super().clean()
            vistos = set()
            for f in self.forms:
                if not hasattr(f, "cleaned_data"):
                    continue
                if f.cleaned_data.get('DELETE'):
                    continue
                insumo = f.cleaned_data.get('insumo')
                if not insumo:
                    continue
                key = insumo.pk
                if key in vistos:
                    raise forms.ValidationError(
                        f'El insumo "{insumo}" está repetido. Dejá una sola fila por insumo.'
                    )
                vistos.add(key)

    ModeloInsumoFormSet = modelformset_factory(
        ModeloInsumo,
        form=ModeloInsumoForm,
        formset=_ModeloInsumoBaseFormSet,
        extra=1,
        can_delete=True,
    )
    insumo_formset = ModeloInsumoFormSet(
        request.POST or None,
        queryset=ModeloInsumo.objects.filter(modelo=modelo).select_related('insumo'),
        prefix='insumos'
    )

    # Compartir las choices del select de "insumo" entre todos los forms del formset.
    # Sin esto, cada form ejecuta `Insumo.objects.all()` por separado al renderizar
    # su <select>, generando N consultas (una por fila + el "extra").
    if insumo_formset.forms:
        insumos_cache = list(Insumo.objects.all().order_by('nombre'))
        insumos_choices = [('', '---------')] + [(i.pk, str(i)) for i in insumos_cache]
        for f in insumo_formset.forms:
            if 'insumo' in f.fields:
                f.fields['insumo'].choices = insumos_choices

    if request.method == 'POST' and form.is_valid() and insumo_formset.is_valid():
        guardado_ok = False
        n_absorbed = 0
        try:
            with transaction.atomic():
                modelo = form.save()
                audit_editar(request, modelo, antes)

                # ── Capturar costo_total cuando cambia precio_lista ──────────
                if float(modelo.precio_lista) != float(antes.get('precio_lista', modelo.precio_lista)):
                    ct = modelo.costo_total
                    if ct > 0:
                        modelo.costo_al_ajustar = ct
                    modelo.ultimo_ajuste_precio_en = timezone.now()
                    modelo.save(update_fields=['costo_al_ajustar', 'ultimo_ajuste_precio_en'])

                # Guardar insumos: usar el formset (respeta UPDATE/CREATE/DELETE).
                # OJO: si borramos todos primero, los forms "existentes" intentan hacer UPDATE
                # sobre PKs ya eliminados y se pierde todo.
                mirror = request.POST.get('insumos_mirror', '') == '1'
                if mirror:
                    # Importar en espejo: el POST trae la lista completa de insumos “final”.
                    # Borrar actuales evita duplicados por UNIQUE(modelo, insumo) cuando el JS limpia filas.
                    ModeloInsumo.objects.filter(modelo=modelo).delete()
                instances = insumo_formset.save(commit=False)
                # Borrados explícitos del formset
                for obj in insumo_formset.deleted_objects:
                    obj.delete()
                # Altas/ediciones
                for obj in instances:
                    if not obj.insumo_id:
                        continue
                    obj.modelo = modelo
                    obj.save()

                if modelo.genero == 'A':
                    modelo, n_absorbed = _consolidar_grupo_si_accesorio(
                        request,
                        modelo,
                        original_nombre=original_nombre,
                        original_color=original_color,
                    )

                # Propagar nombre, color, precio, género, imagen e imagen_producción a todos los modelos del mismo grupo
                hermanos = Modelo.objects.filter(
                    nombre=original_nombre, color=original_color
                ).exclude(pk=modelo.pk)
                if hermanos.exists():
                    update_fields = {
                        'nombre': modelo.nombre,
                        'color': modelo.color,
                        'genero': modelo.genero,
                        'precio_lista': modelo.precio_lista,
                        'taller_corte': modelo.taller_corte,
                        'costo_corte': modelo.costo_corte,
                        'taller_confeccion': modelo.taller_confeccion,
                        'costo_confeccion': modelo.costo_confeccion,
                        'woocommerce_product_id': modelo.woocommerce_product_id,
                        'woocommerce_sku': modelo.woocommerce_sku,
                        'costo_al_ajustar': modelo.costo_al_ajustar,
                        'ultimo_ajuste_precio_en': modelo.ultimo_ajuste_precio_en,
                    }
                    if modelo.imagen:
                        update_fields['imagen'] = modelo.imagen
                    if modelo.imagen_produccion:
                        update_fields['imagen_produccion'] = modelo.imagen_produccion
                    hermanos.update(**update_fields)

                    # Sincronizar insumos a hermanos del grupo
                    current_insumos = ModeloInsumo.objects.filter(modelo=modelo)
                    for hermano in hermanos:
                        ModeloInsumo.objects.filter(modelo=hermano).delete()
                        for mi in current_insumos:
                            ModeloInsumo.objects.create(
                                modelo=hermano, insumo=mi.insumo, cantidad=mi.cantidad
                            )

            guardado_ok = True
        except IntegrityError:
            messages.error(
                request,
                'No se pudo guardar: el mismo insumo está repetido para este modelo '
                '(no puede haber dos filas con el mismo insumo). Dejá una sola fila por insumo '
                'o recargá la página e intentá de nuevo.',
            )
            modelo = get_object_or_404(
                Modelo.objects.select_related('taller_corte', 'taller_confeccion'),
                pk=pk,
            )
            form = ModeloForm(request.POST, request.FILES, instance=modelo)
            if 'talle' in form.fields:
                del form.fields['talle']
            insumo_formset = ModeloInsumoFormSet(
                request.POST,
                queryset=ModeloInsumo.objects.filter(modelo=modelo).select_related('insumo'),
                prefix='insumos',
            )
            if insumo_formset.forms:
                insumos_cache = list(Insumo.objects.all().order_by('nombre'))
                insumos_choices = [('', '---------')] + [(i.pk, str(i)) for i in insumos_cache]
                for f in insumo_formset.forms:
                    if 'insumo' in f.fields:
                        f.fields['insumo'].choices = insumos_choices

        if guardado_ok:
            msg = 'Modelo actualizado.'
            if n_absorbed:
                msg = (
                    f'Modelo actualizado. Accesorio unificado en talle único: '
                    f'se fusionaron o eliminaron {n_absorbed} registro(s) de talles extra.'
                )
            messages.success(request, msg)
            cache.delete('todos_modelos_list')
            return redirect('produccion:modelo_list')

    # Calcular costos. Reutilizamos costo_insumos para no consultar 2 veces los
    # ModeloInsumo (la propiedad costo_total recalcula costo_insumos+costo_talleres).
    costo_insumos = modelo.costo_insumos
    costo_talleres = modelo.costo_talleres
    costo_total = costo_insumos + costo_talleres
    # Desglose talleres (usa costo explícito o precio estándar del taller).
    # taller_corte/taller_confeccion ya vienen via select_related, sin queries extra.
    from decimal import Decimal as _D
    costo_corte_calc = _D('0')
    costo_confeccion_calc = _D('0')
    if modelo.taller_corte_id:
        if modelo.costo_corte is not None:
            costo_corte_calc = modelo.costo_corte
        else:
            costo_corte_calc = modelo.taller_corte.precio_estandar_corte or _D('0')
    if modelo.taller_confeccion_id:
        if modelo.costo_confeccion is not None:
            costo_confeccion_calc = modelo.costo_confeccion
        else:
            costo_confeccion_calc = modelo.taller_confeccion.precio_estandar_confeccion or _D('0')

    # Talles del grupo para mostrar como badges (accesorio = solo UNI en pantalla)
    if modelo.genero == 'A':
        grupo_talles = [Modelo.TALLE_ACCESORIOS]
    else:
        grupo_talles = list(
            Modelo.objects.filter(nombre=original_nombre, color=original_color)
            .order_by('talle').values_list('talle', flat=True)
        )

    # Precios por canal de venta y método de pago
    canales_venta = CanalVenta.objects.prefetch_related('esquemas_precio__metodo_pago').all()
    precios_matriz = []
    for canal in canales_venta:
        esquemas = []
        for esq in canal.esquemas_precio.all():
            precio_calc = (modelo.precio_lista * (1 + esq.porcentaje / 100)).quantize(Decimal('1'))
            esquemas.append((esq.metodo_pago.nombre, esq.porcentaje, precio_calc))
        precios_matriz.append((canal, esquemas))

    # Modelos disponibles para importar insumos (uno por grupo nombre+color, excluyendo el actual).
    # Antes había un N+1 (una consulta por grupo); ahora resolvemos con una sola query
    # agrupada que devuelve el pk representativo (el menor) por (nombre, color), y luego
    # un único SELECT con pk__in para hidratar los Modelo.
    rep_pks = list(
        Modelo.objects
        .exclude(nombre=original_nombre, color=original_color)
        .values('nombre', 'color')
        .annotate(rep_pk=Min('pk'))
        .values_list('rep_pk', flat=True)
    )
    modelos_para_importar = list(
        Modelo.objects.filter(pk__in=rep_pks).order_by('nombre', 'color')
    )

    # Precios para cálculo en vivo en el cliente (subtotales insumo + total costo)
    tc_dolar = TipoCambio.dolar_actual()
    insumo_precios_client = {}
    for ins in Insumo.objects.all().only('pk', 'moneda', 'costo_unitario'):
        cu = ins.costo_unitario
        if ins.moneda == 'USD':
            costo_ars = cu * tc_dolar
        else:
            costo_ars = cu
        insumo_precios_client[str(ins.pk)] = {
            'costo_ars': float(costo_ars),
            'moneda': ins.moneda,
            'costo_unitario': float(cu),
        }
    taller_precios_client = {
        str(t.pk): {
            'corte': float(t.precio_estandar_corte or Decimal('0')),
            'confeccion': float(t.precio_estandar_confeccion or Decimal('0')),
        }
        for t in Taller.objects.all().only('pk', 'precio_estandar_corte', 'precio_estandar_confeccion')
    }

    return render(request, 'produccion/modelo_form.html', {
        'form': form,
        'titulo': f'Editar {modelo.nombre}',
        'modelo': modelo,
        'grupo_talles': grupo_talles,
        'is_edit': True,
        'insumo_formset': insumo_formset,
        'costo_insumos': costo_insumos,
        'costo_talleres': costo_talleres,
        'costo_total': costo_total,
        'costo_corte_calc': costo_corte_calc,
        'costo_confeccion_calc': costo_confeccion_calc,
        'precios_matriz': precios_matriz,
        'modelos_para_importar': modelos_para_importar,
        'insumo_precios_client': insumo_precios_client,
        'taller_precios_client': taller_precios_client,
    })


@login_required
@permiso_required('modelos.editar')
def modelo_insumos_json(request, pk):
    """Retorna los insumos de un modelo como JSON para importar en otro."""
    modelo = get_object_or_404(Modelo, pk=pk)
    insumos = ModeloInsumo.objects.filter(modelo=modelo).select_related('insumo')
    data = [
        {'insumo_id': mi.insumo_id, 'cantidad': str(mi.cantidad)}
        for mi in insumos
    ]
    return JsonResponse(data, safe=False)


@login_required
@permiso_required('modelos.editar')
@require_POST
def modelo_push_woocommerce(request, pk):
    """
    Push precio tarjeta de un modelo a WooCommerce vía plugin WP.
    Si no hay SKU, el plugin aplica el precio a todas las variaciones del product_id.
    """
    modelo = get_object_or_404(Modelo, pk=pk)
    if not modelo.woocommerce_product_id:
        messages.error(request, 'Este modelo no tiene WooCommerce Product ID configurado.')
        return redirect('produccion:modelo_edit', pk=pk)

    try:
        precio = tarjeta_price_for_precio_lista(modelo.precio_lista)
    except WooPushError as e:
        messages.error(request, str(e))
        return redirect('produccion:modelo_edit', pk=pk)

    dry_run = (request.POST.get('dry_run') or '').strip() == '1'
    try:
        cfg = WooPushConfig.from_db()
        item = build_item(modelo.woocommerce_product_id, modelo.woocommerce_sku or None, precio)
        res = push_prices(cfg, [item], dry_run=dry_run)
        messages.success(request, f"WooCommerce: push OK. Updated={res.get('updated')} dry_run={res.get('dry_run')}")
        if res.get('missing_variation'):
            messages.warning(request, f"Variación no encontrada: {res.get('missing_variation')}")
        if res.get('not_found'):
            messages.warning(request, f"Producto no encontrado: {res.get('not_found')}")
        if res.get('errors'):
            messages.warning(request, f"Errores: {len(res.get('errors') or [])}")
    except WooPushError as e:
        messages.error(request, f'WooCommerce push error: {e}')
    except Exception as e:
        messages.error(request, f'Error inesperado en push: {e}')

    return redirect('produccion:modelo_edit', pk=pk)


@login_required
@permiso_required('modelos.eliminar')
def modelo_delete(request, pk):
    modelo = get_object_or_404(Modelo, pk=pk)
    if request.method == 'POST':
        audit_eliminar(request, modelo)
        modelo.soft_delete(user=request.user)
        cache.delete('todos_modelos_list')
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'ok': True, 'msg': 'Modelo eliminado.'})
        messages.success(request, 'Modelo eliminado.')
        return redirect('produccion:modelo_list')
    return render(request, 'produccion/confirm_delete.html', {'objeto': modelo, 'tipo': 'Modelo'})


@login_required
@permiso_required('modelos.crear')
@require_POST
def modelo_duplicate(request, pk):
    """Duplica un modelo con nombre 'Copia de {original}', copiando campos,
    imágenes, categoría de precio, costos, talleres e insumos.
    NO copia: stock (UnidadFisica), WooCommerce IDs, ni flags de soft-delete."""
    original = get_object_or_404(Modelo, pk=pk)
    nuevo_nombre = f"Copia de {original.nombre}"

    with transaction.atomic():
        # Crear nuevo modelo con los datos del original
        nuevo = Modelo(
            nombre=nuevo_nombre,
            talle=original.talle,
            color=original.color,
            genero=original.genero,
            categoria_precio=original.categoria_precio,
            precio_lista=original.precio_lista,
            taller_corte=original.taller_corte,
            costo_corte=original.costo_corte,
            taller_confeccion=original.taller_confeccion,
            costo_confeccion=original.costo_confeccion,
            # Imágenes: copiar referencia al archivo existente
            imagen=original.imagen,
            imagen_produccion=original.imagen_produccion,
            # NO copiar WooCommerce ni soft-delete
        )
        nuevo.save()

        # Copiar insumos
        insumos = list(
            ModeloInsumo.objects.filter(modelo=original)
            .values_list('insumo_id', 'cantidad')
        )
        if insumos:
            ModeloInsumo.objects.bulk_create([
                ModeloInsumo(modelo=nuevo, insumo_id=ins_id, cantidad=cant)
                for ins_id, cant in insumos
            ])

        audit_crear(request, nuevo)

    cache.delete('todos_modelos_list')
    messages.success(request, f'Modelo duplicado: "{nuevo_nombre}".')
    return redirect('produccion:modelo_edit', pk=nuevo.pk)


@login_required
@permiso_required('modelos.ver')
def modelo_export(request):
    from .models import q_stock_disponible_local
    modelos = Modelo.objects.annotate(
        num_unidades=Count('unidades', filter=Q(unidades__is_deleted=False)),
        # Consistencia: exporta stock disponible (local), igual que /produccion/modelos/ y dashboard.
        en_stock=Count('unidades', filter=q_stock_disponible_local('unidades__')),
    )
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="modelos.csv"'
    response.write('\ufeff')
    writer = csv.writer(response, delimiter=';')
    writer.writerow(['Nombre', 'Talle', 'Color', 'Género', 'Precio Lista', 'Total Unidades', 'En Stock'])
    for m in modelos:
        writer.writerow([m.nombre, m.talle, m.color, m.get_genero_display(), m.precio_lista, m.num_unidades, m.en_stock])
    return response


# ─── Unidades Físicas ─────────────────────────────────────────
@login_required
@permiso_required('unidades.ver')
def unidad_list(request):
    unidades = UnidadFisica.objects.select_related(
        'modelo', 'taller_corte', 'taller_confeccion', 'deposito'
    )
    # Filtros
    estado = request.GET.get('estado')
    if estado:
        unidades = unidades.filter(estado_produccion=estado)
    personalizada = request.GET.get('personalizada')
    if personalizada == '1':
        unidades = unidades.filter(Q(es_personalizada=True) | Q(modelo__isnull=True))
    q = request.GET.get('q', '').strip()
    if q:
        # Búsqueda por palabras: cada token debe matchear en algún campo (AND entre tokens).
        tokens = [t for t in q.split() if t.strip()]
        q_obj = Q()
        for tok in tokens:
            sub = (
                Q(modelo__nombre__icontains=tok)
                | Q(modelo__color__icontains=tok)
                | Q(modelo__talle__icontains=tok)
                | Q(notas_medidas__icontains=tok)
            )
            if tok.isdigit():
                sub |= Q(pk=int(tok))
            q_obj &= sub
        unidades = unidades.filter(q_obj)
    # Por defecto se listan todas las unidades (incluye STOCK en depósito).
    # excluir_deposito=1: ocultar solo STOCK+depósito (vista tipo "stock disponible local").
    solo_sin_deposito = request.GET.get('excluir_deposito') == '1'
    if solo_sin_deposito:
        unidades = unidades.exclude(estado_produccion='STOCK', deposito__isnull=False)

    # Listado amplio por página (búsqueda operational)
    paginator = Paginator(unidades, 1000)
    page = paginator.get_page(request.GET.get('page'))
    qd = request.GET.copy()
    qd.pop('page', None)
    query_string = qd.urlencode()

    qd_nav = request.GET.copy()
    qd_nav.pop('page', None)
    qd_nav.pop('estado', None)
    query_string_sin_estado = qd_nav.urlencode()

    qd_nav_no_ex = qd_nav.copy()
    qd_nav_no_ex.pop('excluir_deposito', None)
    query_string_deposito_ver_todas = qd_nav_no_ex.urlencode()
    qd_solo_local = qd_nav_no_ex.copy()
    qd_solo_local['excluir_deposito'] = '1'
    query_string_deposito_solo_local = qd_solo_local.urlencode()

    return render(request, 'produccion/unidad_list.html', {
        'unidades': page,
        'estados': UnidadFisica.ESTADOS,
        'estado_actual': estado,
        'q': q,
        'query_string': query_string,
        'query_string_sin_estado': query_string_sin_estado,
        'query_string_deposito_ver_todas': query_string_deposito_ver_todas,
        'query_string_deposito_solo_local': query_string_deposito_solo_local,
        'solo_sin_deposito': solo_sin_deposito,
    })


@login_required
@permiso_required('unidades.crear')
def unidad_create(request):
    form = UnidadFisicaForm(request.POST or None, initial={'estado_produccion': 'STOCK'})
    if form.is_valid():
        unidad = form.save(commit=False)
        # Si se crea directamente en STOCK, registrar fecha_stock para evitar "generación espontánea".
        if unidad.estado_produccion == 'STOCK' and not unidad.fecha_stock:
            unidad.fecha_stock = timezone.now()
        unidad.save()
        audit_crear(request, unidad)
        if unidad.modelo:
            messages.success(
                request,
                f'Unidad creada: {unidad.modelo.nombre} {unidad.modelo.talle} {unidad.modelo.color}.'
            )
        else:
            messages.success(request, f'Unidad creada: #{unidad.pk} (Personalizada).')
        return redirect('produccion:unidad_create')

    # Build modelos JSON for JS cascade and annotated grid in a single query
    from .models import q_stock_disponible_local
    modelos_ann = list(Modelo.objects.annotate(
        en_stock=Count('unidades', filter=q_stock_disponible_local('unidades__')),
        en_produccion=Count('unidades', filter=Q(unidades__estado_produccion__in=['PENDIENTE', 'CORTE', 'CORTE_LISTO', 'CONFECCION'], unidades__is_deleted=False)),
    ).order_by('nombre', 'color', 'talle'))

    modelos_json = json.dumps([
        {'pk': m.pk, 'nombre': m.nombre, 'talle': m.talle, 'color': m.color}
        for m in modelos_ann
    ])

    # Build grupos for the bulk quick-add grid (same structure as modelo_list)
    talles_order = Modelo.TALLES_STANDARD
    grupos = OrderedDict()
    for m in modelos_ann:
        key = (m.nombre, m.color)
        if key not in grupos:
            grupos[key] = {
                'nombre': m.nombre,
                'color': m.color,
                'talles': {},
                'total_stock': 0,
            }
        grupos[key]['talles'][m.talle] = {
            'pk': m.pk,
            'en_stock': m.en_stock,
            'en_produccion': m.en_produccion,
        }
        grupos[key]['total_stock'] += m.en_stock

    grupos_list = []
    for g in grupos.values():
        talles_data = []
        for t in talles_order:
            info = g['talles'].get(t)
            talles_data.append({
                'talle': t,
                'pk': info['pk'] if info else None,
                'en_stock': info['en_stock'] if info else 0,
                'en_produccion': info['en_produccion'] if info else 0,
                'existe': info is not None,
            })
        g['talles_data'] = talles_data
        grupos_list.append(g)

    return render(request, 'produccion/unidad_form.html', {
        'form': form,
        'titulo': 'Nueva Unidad',
        'modelos_json': modelos_json,
        'grupos': grupos_list,
        'talles': talles_order,
    })


@login_required
@permiso_required('unidades.crear')
def unidad_quick_stock_add(request, pk):
    """Crea inmediatamente una unidad en STOCK para el modelo dado y vuelve a unidad_create."""
    if request.method == 'POST':
        from django.db.models import Count, Q
        from .models import q_stock_disponible_local
        modelo = get_object_or_404(Modelo, pk=pk)
        unidad = UnidadFisica.objects.create(
            modelo=modelo,
            estado_produccion='STOCK',
            fecha_stock=timezone.now(),
        )
        audit_crear(request, unidad)
        msg = f'✓ {modelo.nombre} {modelo.color} {modelo.talle} — unidad en stock creada.'
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            counts = (
                Modelo.objects.filter(pk=modelo.pk)
                .annotate(
                    en_stock=Count('unidades', filter=q_stock_disponible_local('unidades__')),
                    en_produccion=Count(
                        'unidades',
                        filter=Q(
                            unidades__estado_produccion__in=['PENDIENTE', 'CORTE', 'CORTE_LISTO', 'CONFECCION'],
                            unidades__is_deleted=False,
                        ),
                    ),
                )
                .values('en_stock', 'en_produccion')
                .first()
            ) or {'en_stock': 0, 'en_produccion': 0}
            return JsonResponse(
                {
                    'ok': True,
                    'modelo_pk': modelo.pk,
                    'msg': msg,
                    'en_stock': counts['en_stock'],
                    'en_produccion': counts['en_produccion'],
                }
            )
        messages.success(request, msg)
    return redirect('produccion:unidad_create')


@login_required
@permiso_required('unidades.eliminar')
def unidad_quick_stock_remove(request, pk):
    """Soft-delete de la unidad en STOCK más reciente para el modelo dado."""
    if request.method == 'POST':
        from django.db.models import Count, Q
        from .models import q_stock_disponible_local
        modelo = get_object_or_404(Modelo, pk=pk)
        unidad = UnidadFisica.objects.filter(
            modelo=modelo, estado_produccion='STOCK'
        ).order_by('-fecha_creacion').first()
        if unidad:
            audit_eliminar(request, unidad)
            unidad.soft_delete(user=request.user)
            msg = f'✗ {modelo.nombre} {modelo.color} {modelo.talle} — unidad de stock eliminada.'
        else:
            msg = f'{modelo.nombre} {modelo.color} {modelo.talle} — no hay unidades en stock para eliminar.'
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({'ok': False, 'msg': msg}, status=400)
            messages.warning(request, msg)
            return redirect('produccion:unidad_create')

        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            counts = (
                Modelo.objects.filter(pk=modelo.pk)
                .annotate(
                    en_stock=Count('unidades', filter=q_stock_disponible_local('unidades__')),
                    en_produccion=Count(
                        'unidades',
                        filter=Q(
                            unidades__estado_produccion__in=['PENDIENTE', 'CORTE', 'CORTE_LISTO', 'CONFECCION'],
                            unidades__is_deleted=False,
                        ),
                    ),
                )
                .values('en_stock', 'en_produccion')
                .first()
            ) or {'en_stock': 0, 'en_produccion': 0}
            return JsonResponse(
                {
                    'ok': True,
                    'modelo_pk': modelo.pk,
                    'msg': msg,
                    'en_stock': counts['en_stock'],
                    'en_produccion': counts['en_produccion'],
                }
            )

        messages.success(request, msg)
    return redirect('produccion:unidad_create')


@login_required
@permiso_required('unidades.crear')
def modelo_quick_add(request, pk):
    """Crea una unidad PENDIENTE para el modelo dado."""
    if request.method == 'POST':
        from .models import q_stock_disponible_local
        from django.db.models import Count, Q
        modelo = get_object_or_404(Modelo, pk=pk)
        unidad = UnidadFisica.objects.create(modelo=modelo, estado_produccion='PENDIENTE')
        audit_crear(request, unidad)
        Notificacion.objects.create(
            tipo='INFO',
            titulo='Unidad agregada a corte',
            mensaje=f'Unidad de {modelo.nombre} ({modelo.talle}) agregada a corte.',
            enlace='/produccion/modelos/',
            usuario=request.user,
        )
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            counts = (
                Modelo.objects.filter(pk=modelo.pk)
                .annotate(
                    en_stock=Count('unidades', filter=q_stock_disponible_local('unidades__')),
                    en_corte=Count(
                        'unidades',
                        filter=Q(
                            unidades__estado_produccion__in=['PENDIENTE', 'CORTE', 'CORTE_LISTO'],
                            unidades__is_deleted=False,
                            unidades__pedido__isnull=True,
                        ),
                    ),
                    en_confeccion=Count(
                        'unidades',
                        filter=Q(
                            unidades__estado_produccion='CONFECCION',
                            unidades__is_deleted=False,
                            unidades__pedido__isnull=True,
                        ),
                    ),
                )
                .values('en_stock', 'en_corte', 'en_confeccion')
                .first()
            ) or {'en_stock': 0, 'en_corte': 0, 'en_confeccion': 0}
            return JsonResponse(
                {
                    'ok': True,
                    'modelo_pk': modelo.pk,
                    'msg': f'{modelo.nombre} {modelo.color} {modelo.talle} agregada al corte.',
                    'en_stock': counts['en_stock'],
                    'en_corte': counts['en_corte'],
                    'en_confeccion': counts['en_confeccion'],
                }
            )
    return redirect('produccion:modelo_list')


@login_required
@permiso_required('unidades.crear')
def modelo_quick_add_talle(request):
    """Crea el modelo (talle) si no existe y agrega una unidad PENDIENTE."""
    if request.method == 'POST':
        nombre = request.POST.get('nombre', '').strip()
        color = request.POST.get('color', '').strip()
        talle = request.POST.get('talle', '').strip()
        hermano = Modelo.objects.filter(nombre=nombre, color=color).first()
        if hermano and hermano.genero == 'A':
            talle = Modelo.TALLE_ACCESORIOS
        if nombre and color and talle:
            modelo, created = Modelo.objects.get_or_create(
                nombre=nombre, talle=talle, color=color,
                defaults={
                    'precio_lista': hermano.precio_lista if hermano else 0,
                    'genero': hermano.genero if hermano else 'U',
                    'imagen': hermano.imagen if hermano and hermano.imagen else '',
                    'imagen_produccion': (
                        hermano.imagen_produccion if hermano and hermano.imagen_produccion else ''
                    ),
                }
            )
            if created:
                audit_crear(request, modelo)
            unidad = UnidadFisica.objects.create(modelo=modelo, estado_produccion='PENDIENTE')
            audit_crear(request, unidad)
            Notificacion.objects.create(
                tipo='INFO',
                titulo='Unidad agregada a corte',
                mensaje=f'Unidad de {modelo.nombre} ({modelo.talle}) agregada a corte.',
                enlace='/produccion/modelos/',
                usuario=request.user,
            )
    return redirect('produccion:modelo_list')


@login_required
@permiso_required('modelos.editar')
@require_POST
def modelo_add_color(request, pk):
    """Crea un nuevo color para el mismo producto (mismo nombre), copiando defaults e insumos."""
    base = get_object_or_404(Modelo.objects.select_related('taller_corte', 'taller_confeccion'), pk=pk)
    new_color = (request.POST.get('nuevo_color') or '').strip()
    if not new_color:
        return _ajax_warn(request, 'Ingresá un color para crear la variante.', ('produccion:modelo_edit', pk))

    talles = [Modelo.TALLE_ACCESORIOS] if base.genero == 'A' else list(Modelo.TALLES_STANDARD)
    creados = []
    with transaction.atomic():
        for t in talles:
            obj, created = Modelo.objects.get_or_create(
                nombre=base.nombre,
                talle=t,
                color=new_color,
                defaults={
                    'genero': base.genero,
                    'precio_lista': base.precio_lista,
                    'imagen': base.imagen or '',
                    'imagen_produccion': base.imagen_produccion or '',
                    'taller_corte': base.taller_corte,
                    'costo_corte': base.costo_corte,
                    'taller_confeccion': base.taller_confeccion,
                    'costo_confeccion': base.costo_confeccion,
                },
            )
            if created:
                audit_crear(request, obj)
                creados.append(obj)

        # Copiar insumos a los nuevos modelos creados
        if creados:
            base_insumos = list(ModeloInsumo.objects.filter(modelo=base).values_list('insumo_id', 'cantidad'))
            if base_insumos:
                to_create = []
                for m in creados:
                    for ins_id, cant in base_insumos:
                        to_create.append(ModeloInsumo(modelo=m, insumo_id=ins_id, cantidad=cant))
                ModeloInsumo.objects.bulk_create(to_create)

    # Redirigir a editar el representativo del nuevo color (o el existente)
    target = (
        Modelo.objects.filter(nombre=base.nombre, color=new_color)
        .order_by('pk')
        .first()
    )
    if creados:
        messages.success(request, f'Color "{new_color}" creado para {base.nombre}.')
    else:
        messages.warning(request, f'El color "{new_color}" ya existe para {base.nombre}.')
    return redirect('produccion:modelo_edit', pk=target.pk if target else base.pk)


@login_required
@permiso_required('unidades.crear')
def unidad_bulk_create(request):
    form = BulkUnidadForm(request.POST or None)
    if form.is_valid():
        modelo = form.cleaned_data['modelo']
        cantidad = form.cleaned_data['cantidad']
        estado = form.cleaned_data['estado_produccion']
        taller_corte = form.cleaned_data.get('taller_corte')
        taller_confeccion = form.cleaned_data.get('taller_confeccion')
        units = [
            UnidadFisica(
                modelo=modelo,
                estado_produccion=estado,
                taller_corte=taller_corte,
                taller_confeccion=taller_confeccion,
            )
            for _ in range(cantidad)
        ]
        UnidadFisica.objects.bulk_create(units)
        audit_bulk_crear(request, units, 'Unidad Física')
        messages.success(request, f'{cantidad} unidades de {modelo} creadas.')
        return redirect('produccion:unidad_list')
    return render(request, 'produccion/unidad_bulk_form.html', {'form': form, 'titulo': 'Crear Unidades en Lote'})


@login_required
@permiso_required('unidades.editar')
def unidad_edit(request, pk):
    unidad = get_object_or_404(UnidadFisica.all_objects.select_related('modelo', 'taller_corte', 'taller_confeccion', 'deposito', 'pedido'), pk=pk)
    antes = snapshot(unidad)
    old_estado = unidad.estado_produccion
    form = UnidadFisicaForm(request.POST or None, instance=unidad)
    if form.is_valid():
        new_estado = form.cleaned_data['estado_produccion']
        if new_estado != old_estado and new_estado not in VALID_TRANSITIONS.get(old_estado, []):
            form.add_error(
                'estado_produccion',
                f'No se puede pasar de "{dict(UnidadFisica.ESTADOS)[old_estado]}" a "{dict(UnidadFisica.ESTADOS)[new_estado]}". '
                f'Transiciones válidas: {", ".join(dict(UnidadFisica.ESTADOS).get(s, s) for s in VALID_TRANSITIONS.get(old_estado, []))}'
            )
        else:
            # Si cambió el estado, registrar la fecha de la etapa
            if new_estado != old_estado:
                fecha_field = UnidadFisica.ESTADO_FECHA_MAP.get(new_estado)
                if fecha_field:
                    form.instance.__dict__[fecha_field] = timezone.now()
            unidad = form.save()
            audit_editar(request, unidad, antes)
            messages.success(request, 'Unidad actualizada.')
            return redirect('produccion:unidad_list')
    # Historial de cambios (django-simple-history)
    historial = unidad.history.all().order_by('-history_date')[:50]
    # Pedidos donde esta unidad participó (activos + soft-deleted)
    detalles_pedido = DetallePedido.all_objects.filter(
        unidad_fisica=unidad
    ).select_related('pedido__canal', 'pedido__estado_logistico', 'pedido__cliente').order_by('-pedido__fecha_creacion')
    return render(request, 'produccion/unidad_form.html', {
        'form': form, 'titulo': f'Editar Unidad #{unidad.pk}', 'unidad': unidad,
        'historial': historial, 'detalles_pedido': detalles_pedido,
    })


@login_required
@permiso_required('unidades.eliminar')
def unidad_delete(request, pk):
    unidad = get_object_or_404(UnidadFisica, pk=pk)
    if request.method == 'POST':
        audit_eliminar(request, unidad)
        unidad.soft_delete(user=request.user)
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'ok': True, 'msg': 'Unidad eliminada.'})
        messages.success(request, 'Unidad eliminada.')
        return redirect('produccion:unidad_list')
    return render(request, 'produccion/confirm_delete.html', {'objeto': unidad, 'tipo': 'Unidad Física'})


@login_required
@permiso_required('unidades.ver')
def unidad_export(request):
    unidades = UnidadFisica.objects.select_related('modelo', 'taller_corte', 'taller_confeccion')
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="unidades.csv"'
    response.write('\ufeff')
    writer = csv.writer(response, delimiter=';')
    writer.writerow(['ID', 'Modelo', 'Estado', 'Taller Corte', 'Costo Corte', 'Taller Confección', 'Costo Confección', 'Personalizada', 'Fecha'])
    for u in unidades:
        writer.writerow([
            u.pk, str(u.modelo), u.get_estado_produccion_display(),
            str(u.taller_corte or ''), u.costo_corte_real,
            str(u.taller_confeccion or ''), u.costo_confeccion_real,
            'Sí' if u.es_personalizada else 'No', u.fecha_creacion.strftime('%d/%m/%Y %H:%M'),
        ])
    return response


# ─── Pipeline visual (Kanban) ────────────────────────────────
@login_required
@permiso_required('pipeline.ver')
def pipeline(request):
    """Vista kanban del flujo de producción."""
    talleres_corte = Taller.objects.filter(tipo__in=['CORTE', 'AMBOS'])
    talleres_confeccion = Taller.objects.filter(tipo__in=['CONFECCION', 'AMBOS'])

    qs = UnidadFisica.objects.exclude(
        estado_produccion='VENDIDO',
    ).select_related('modelo', 'taller_corte', 'taller_confeccion')

    # Filtro por modelo
    modelo_id = request.GET.get('modelo')
    if modelo_id:
        qs = qs.filter(modelo_id=modelo_id)

    q = request.GET.get('q', '').strip()
    if q:
        qs = qs.filter(
            Q(modelo__nombre__icontains=q) | Q(modelo__color__icontains=q)
        )

    columnas = [
        {'estado': 'PENDIENTE', 'label': 'Pendiente', 'icon': 'fa-hourglass-start', 'color': 'slate', 'items': []},
        {'estado': 'CORTE', 'label': 'En Corte', 'icon': 'fa-scissors', 'color': 'amber', 'items': []},
        {'estado': 'CORTE_LISTO', 'label': 'Corte Listo', 'icon': 'fa-check', 'color': 'yellow', 'items': []},
        {'estado': 'CONFECCION', 'label': 'Confección', 'icon': 'fa-shirt', 'color': 'blue', 'items': []},
        {'estado': 'STOCK', 'label': 'Stock', 'icon': 'fa-box', 'color': 'green', 'items': []},
        {'estado': 'VENDIDO', 'label': 'Vendido', 'icon': 'fa-check-circle', 'color': 'purple', 'items': []},
    ]
    col_map = {c['estado']: c for c in columnas}
    personalizadas = []
    for u in qs:
        if u.estado_produccion == 'PERSONALIZADA':
            personalizadas.append(u)
        elif u.estado_produccion in col_map:
            col_map[u.estado_produccion]['items'].append(u)

    modelos = Modelo.objects.values('pk', 'nombre', 'talle', 'color').order_by('nombre')

    return render(request, 'produccion/pipeline.html', {
        'columnas': columnas,
        'personalizadas': personalizadas,
        'talleres_corte': talleres_corte,
        'talleres_confeccion': talleres_confeccion,
        'modelos': modelos,
        'modelo_actual': modelo_id,
        'q': q,
        'estados_dict': dict(UnidadFisica.ESTADOS),
    })


@login_required
@permiso_required('pipeline.avanzar')
@require_POST
def avanzar_estado(request, pk):
    """Avanza una unidad al siguiente estado del flujo de producción."""
    unidad = get_object_or_404(UnidadFisica, pk=pk)
    antes = snapshot(unidad)
    nuevo_estado = request.POST.get('nuevo_estado')

    if not nuevo_estado:
        # Si no se especifica, usar el siguiente natural
        nuevo_estado = unidad.siguiente_estado

    if not nuevo_estado:
        messages.error(request, f'La unidad #{unidad.pk} no tiene transición disponible.')
        return redirect(request.POST.get('next', 'produccion:pipeline'))

    if not unidad.puede_avanzar_a(nuevo_estado):
        messages.error(
            request,
            f'No se puede pasar la unidad #{unidad.pk} de '
            f'"{unidad.get_estado_produccion_display()}" a "{dict(UnidadFisica.ESTADOS)[nuevo_estado]}".'
        )
        return redirect(request.POST.get('next', 'produccion:pipeline'))

    # Si va a CORTE, asignar taller de corte y costo
    taller_corte_id = request.POST.get('taller_corte')
    if nuevo_estado == 'CORTE' and taller_corte_id:
        unidad.taller_corte = Taller.objects.filter(pk=taller_corte_id).first()
    costo_corte = request.POST.get('costo_corte')
    if nuevo_estado == 'CORTE' and costo_corte:
        try:
            unidad.costo_corte_real = float(costo_corte.replace(',', '.'))
        except (ValueError, AttributeError):
            pass

    # Si va a CONFECCION, asignar taller de confección y costo
    taller_confeccion_id = request.POST.get('taller_confeccion')
    if nuevo_estado == 'CONFECCION' and taller_confeccion_id:
        unidad.taller_confeccion = Taller.objects.filter(pk=taller_confeccion_id).first()
    costo_confeccion = request.POST.get('costo_confeccion')
    if nuevo_estado == 'CONFECCION' and costo_confeccion:
        try:
            unidad.costo_confeccion_real = float(costo_confeccion.replace(',', '.'))
        except (ValueError, AttributeError):
            pass

    unidad.avanzar_estado(nuevo_estado)
    unidad.save()
    audit_editar(request, unidad, antes)

    # Auto: si la unidad llegó a STOCK y pertenece a un pedido, revisar si todos los items están listos
    if nuevo_estado == 'STOCK':
        try:
            from ventas.models import EstadoPedido as _EP, DetallePedido as _DP, Pedido as _Ped
            from ventas.pedido_deposito_sync import sincronizar_deposito_unidades_stock_pedido

            p_sync = (
                _Ped.objects.filter(pk=unidad.pedido_id).first()
                if unidad.pedido_id
                else None
            )
            if not p_sync:
                dp0 = (
                    _DP.objects.filter(unidad_fisica_id=unidad.pk, is_deleted=False)
                    .select_related('pedido')
                    .first()
                )
                if dp0:
                    p_sync = dp0.pedido
            if p_sync:
                sincronizar_deposito_unidades_stock_pedido(p_sync, request.user)

            detalle = unidad.detallepedido
            pedido = detalle.pedido
            if pedido:
                total = pedido.items.count()
                listos = pedido.items.filter(
                    unidad_fisica__estado_produccion__in=['STOCK', 'VENDIDO']
                ).count()
                if total > 0 and total == listos:
                    estado_listo, _ = _EP.objects.get_or_create(
                        nombre='Listo para Entregar',
                        defaults={'color': '#10b981', 'icono': 'fa-box-open'},
                    )
                    pedido.estado_logistico = estado_listo
                    pedido.save(update_fields=['estado_logistico'])
        except Exception:
            pass

    estado_label = dict(UnidadFisica.ESTADOS)[nuevo_estado]
    messages.success(request, f'Unidad #{unidad.pk} → {estado_label}')

    next_url = request.POST.get('next', '')
    if next_url:
        return redirect(next_url)
    return redirect('produccion:pipeline')


@login_required
@permiso_required('pipeline.avanzar')
@require_POST
def avanzar_estado_bulk(request):
    """Avanza múltiples unidades al siguiente estado en lote."""
    ids = request.POST.getlist('unidad_ids')
    nuevo_estado = request.POST.get('nuevo_estado')
    taller_corte_id = request.POST.get('taller_corte')
    taller_confeccion_id = request.POST.get('taller_confeccion')
    costo_corte = request.POST.get('costo_corte')
    costo_confeccion = request.POST.get('costo_confeccion')

    if not ids:
        messages.warning(request, 'No se seleccionaron unidades.')
        return redirect(request.POST.get('next', 'produccion:pipeline'))

    unidades = UnidadFisica.objects.filter(pk__in=ids)
    avanzadas = 0
    errores = 0

    # Pre-fetch talleres once instead of per-unit
    taller_corte_obj = Taller.objects.filter(pk=taller_corte_id).first() if taller_corte_id else None
    taller_confeccion_obj = Taller.objects.filter(pk=taller_confeccion_id).first() if taller_confeccion_id else None

    pedidos_a_sinc_deposito = set()
    from ventas.models import DetallePedido as _DPSync

    for unidad in unidades:
        antes = snapshot(unidad)
        target = nuevo_estado or unidad.siguiente_estado
        if not target or not unidad.puede_avanzar_a(target):
            errores += 1
            continue

        if target == 'CORTE' and taller_corte_obj:
            unidad.taller_corte = taller_corte_obj
        if target == 'CORTE' and costo_corte:
            try:
                unidad.costo_corte_real = float(costo_corte.replace(',', '.'))
            except (ValueError, AttributeError):
                pass
        if target == 'CONFECCION' and taller_confeccion_obj:
            unidad.taller_confeccion = taller_confeccion_obj
        if target == 'CONFECCION' and costo_confeccion:
            try:
                unidad.costo_confeccion_real = float(costo_confeccion.replace(',', '.'))
            except (ValueError, AttributeError):
                pass

        unidad.avanzar_estado(target)
        unidad.save()
        audit_editar(request, unidad, antes)
        avanzadas += 1
        if target == 'STOCK':
            if unidad.pedido_id:
                pedidos_a_sinc_deposito.add(unidad.pedido_id)
            else:
                _pid = _DPSync.objects.filter(
                    unidad_fisica_id=unidad.pk, is_deleted=False
                ).values_list('pedido_id', flat=True).first()
                if _pid:
                    pedidos_a_sinc_deposito.add(_pid)

    if pedidos_a_sinc_deposito:
        try:
            from ventas.models import Pedido as _PedSync
            from ventas.pedido_deposito_sync import sincronizar_deposito_unidades_stock_pedido

            for _pks in pedidos_a_sinc_deposito:
                _pp = _PedSync.objects.filter(pk=_pks).first()
                if _pp:
                    sincronizar_deposito_unidades_stock_pedido(_pp, request.user)
        except Exception:
            pass

    # Auto: actualizar pedidos cuyos items todos llegaron a STOCK
    if nuevo_estado == 'STOCK' or (not nuevo_estado and avanzadas):
        try:
            from ventas.models import EstadoPedido as _EP, DetallePedido as _DP
            affected_pedido_ids = _DP.objects.filter(
                unidad_fisica__pk__in=ids,
                is_deleted=False,
            ).values_list('pedido_id', flat=True).distinct()
            for pid in affected_pedido_ids:
                from ventas.models import Pedido as _P
                p = _P.objects.filter(pk=pid).first()
                if not p:
                    continue
                total = p.items.count()
                listos = p.items.filter(
                    unidad_fisica__estado_produccion__in=['STOCK', 'VENDIDO']
                ).count()
                if total > 0 and total == listos:
                    estado_listo, _ = _EP.objects.get_or_create(
                        nombre='Listo para Entregar',
                        defaults={'color': '#10b981', 'icono': 'fa-box-open'},
                    )
                    p.estado_logistico = estado_listo
                    p.save(update_fields=['estado_logistico'])
        except Exception:
            pass

    if avanzadas:
        messages.success(request, f'{avanzadas} unidad(es) avanzada(s) correctamente.')
    if errores:
        messages.warning(request, f'{errores} unidad(es) no pudieron avanzar.')

    return redirect(request.POST.get('next', 'produccion:pipeline'))


# ─── Pedidos Rápidos: Enviar a Corte / Confección ────────────
@login_required
@permiso_required('pipeline.enviar_corte')
def enviar_a_corte(request):
    """Vista para crear unidades y enviarlas directamente a corte.

    GET:  muestra modelos agrupados por nombre+color con checkboxes de talles (XXS a XXXL).
    POST: crea UnidadFisica en estado CORTE para cada talle seleccionado, auto-creando
          registros de Modelo faltantes.
    """
    talleres_corte = Taller.objects.filter(tipo__in=['CORTE', 'AMBOS'])

    if request.method == 'POST':
        taller_id = request.POST.get('taller_corte')
        costo = request.POST.get('costo_corte', '')
        taller = Taller.objects.filter(pk=taller_id, tipo__in=['CORTE', 'AMBOS']).first() if taller_id else None
        if taller_id and not taller:
            messages.error(request, 'El taller seleccionado no es válido para corte.')
            return redirect('produccion:enviar_a_corte')
        costo_val = 0
        if costo.strip():
            try:
                costo_val = float(costo.replace(',', '.'))
            except (ValueError, AttributeError):
                costo_val = 0

        # Parse selections: keys like "talles_<nombre>__<color>" with values = list of talles
        # Plus quantities: "cant_<nombre>__<color>__<talle>"
        creadas = 0
        items_to_audit = []

        # Collect all unique nombre+color combos sent
        selecciones = {}
        for key in request.POST:
            if key.startswith('talles_'):
                combo_key = key[7:]  # remove "talles_"
                talles = request.POST.getlist(key)
                if talles:
                    selecciones[combo_key] = talles

        if not selecciones:
            messages.warning(request, 'No seleccionaste ningún talle.')
            return redirect('produccion:enviar_a_corte')

        for combo_key, talles_seleccionados in selecciones.items():
            # combo_key = "<nombre>__<color>"
            parts = combo_key.split('__', 1)
            if len(parts) != 2:
                continue
            nombre, color = parts[0], parts[1]

            # Referencia nombre+color: preferir un talle que ya tenga imagen de producción
            base_qs = Modelo.objects.filter(nombre=nombre, color=color)
            ref_modelo = (
                base_qs.exclude(imagen_produccion='')
                .exclude(imagen_produccion__isnull=True)
                .first()
                or base_qs.first()
            )
            if not ref_modelo:
                continue
            precio = ref_modelo.precio_lista
            imagen = ref_modelo.imagen
            imagen_produccion = ref_modelo.imagen_produccion

            for talle in talles_seleccionados:
                if talle not in Modelo.TALLES_STANDARD:
                    continue

                # Quantity for this specific talle
                cant_key = f"cant_{combo_key}__{talle}"
                try:
                    cantidad = int(request.POST.get(cant_key, 1))
                    if cantidad < 1:
                        cantidad = 1
                except (ValueError, TypeError):
                    cantidad = 1

                # Get or create the Modelo record for this nombre+talle+color
                modelo, created = Modelo.objects.get_or_create(
                    nombre=nombre, talle=talle, color=color,
                    defaults={
                        'precio_lista': precio,
                        'genero': ref_modelo.genero,
                        'imagen': imagen,
                        'imagen_produccion': imagen_produccion or '',
                    }
                )

                # Create units in CORTE state
                units_to_create = [
                    UnidadFisica(
                        modelo=modelo,
                        estado_produccion='CORTE',
                        taller_corte=taller,
                        costo_corte_real=costo_val,
                        fecha_corte=timezone.now(),
                    )
                    for _ in range(cantidad)
                ]
                created_units = UnidadFisica.objects.bulk_create(units_to_create)
                items_to_audit.extend(created_units)
                creadas += len(created_units)

        if items_to_audit:
            audit_bulk_crear(request, items_to_audit, 'Unidad Física')

        if creadas:
            messages.success(request, f'{creadas} unidad(es) creada(s) y enviada(s) a corte.')
        if taller:
            generar_remito_para_taller(taller)
        return redirect('produccion:enviar_a_corte')

    # GET — agrupar modelos existentes por nombre+color para mostrar la grilla de talles
    modelos = Modelo.objects.order_by('nombre', 'color', 'talle')

    grupos = OrderedDict()
    for m in modelos:
        key = f"{m.nombre}__{m.color}"
        if key not in grupos:
            grupos[key] = {
                'nombre': m.nombre,
                'color': m.color,
                'key': key,
                'imagen': m.imagen if m.imagen else None,
                'precio_lista': m.precio_lista,
                'talles_existentes': set(),
            }
        grupos[key]['talles_existentes'].add(m.talle)

    # Add standard talles info
    talles_standard = Modelo.TALLES_STANDARD
    for g in grupos.values():
        g['talles_existentes'] = list(g['talles_existentes'])

    return render(request, 'produccion/enviar_a_corte.html', {
        'grupos': grupos,
        'talleres_corte': talleres_corte,
        'talles_standard': talles_standard,
    })


@login_required
@permiso_required('pipeline.enviar_confeccion')
def enviar_a_confeccion(request):
    """Vista para seleccionar unidades en corte y enviarlas a confección en lote.

    GET:  muestra unidades CORTE agrupadas por modelo (nombre) con checks por talle/color.
    POST: avanza las seleccionadas a CONFECCION con taller y costo asignados.
    """
    talleres_confeccion = Taller.objects.filter(tipo__in=['CONFECCION', 'AMBOS'])

    if request.method == 'POST':
        ids = request.POST.getlist('unidad_ids')
        taller_id = request.POST.get('taller_confeccion')
        costo = request.POST.get('costo_confeccion', '')

        if not ids:
            messages.warning(request, 'No seleccionaste ninguna unidad.')
            return redirect('produccion:enviar_a_confeccion')

        taller = Taller.objects.filter(pk=taller_id, tipo__in=['CONFECCION', 'AMBOS']).first() if taller_id else None
        if taller_id and not taller:
            messages.error(request, 'El taller seleccionado no es válido para confección.')
            return redirect('produccion:enviar_a_confeccion')
        costo_val = None
        if costo.strip():
            try:
                costo_val = float(costo.replace(',', '.'))
            except (ValueError, AttributeError):
                pass

        with transaction.atomic():
            unidades = list(UnidadFisica.objects.select_for_update().filter(pk__in=ids, estado_produccion='CORTE_LISTO'))
            edits = []
            for unidad in unidades:
                antes = snapshot(unidad)
                if taller:
                    unidad.taller_confeccion = taller
                if costo_val is not None:
                    unidad.costo_confeccion_real = costo_val
                unidad.avanzar_estado('CONFECCION')
                edits.append((unidad, antes))
            if edits:
                bulk_update_with_history(
                    [u for u, _ in edits], UnidadFisica,
                    ['estado_produccion', 'taller_confeccion', 'costo_confeccion_real', 'fecha_confeccion'],
                )
                audit_bulk_editar(request, edits)
            avanzadas = len(edits)

        if avanzadas:
            messages.success(request, f'{avanzadas} unidad(es) enviada(s) a confección.')
        if taller:
            generar_remito_para_taller(taller)
        return redirect('produccion:enviar_a_confeccion')

    # GET — agrupar unidades en CORTE_LISTO por modelo nombre
    en_corte = list(
        UnidadFisica.objects
        .filter(estado_produccion='CORTE_LISTO')
        .select_related('modelo', 'taller_corte')
        .order_by('modelo__nombre', 'modelo__talle', 'modelo__color')
    )

    grupos = OrderedDict()
    for u in en_corte:
        nombre = u.modelo.nombre
        if nombre not in grupos:
            grupos[nombre] = {
                'nombre': nombre,
                'imagen': u.modelo.imagen if u.modelo.imagen else None,
                'variantes': OrderedDict(),
            }
        variante_key = f"{u.modelo.talle} / {u.modelo.color}"
        if variante_key not in grupos[nombre]['variantes']:
            grupos[nombre]['variantes'][variante_key] = {
                'talle': u.modelo.talle,
                'color': u.modelo.color,
                'taller_corte': u.taller_corte,
                'unidades': [],
            }
        grupos[nombre]['variantes'][variante_key]['unidades'].append(u)

    return render(request, 'produccion/enviar_a_confeccion.html', {
        'grupos': grupos,
        'talleres_confeccion': talleres_confeccion,
        'total_en_corte': len(en_corte),
    })


# ─── Papelera (elementos eliminados) ─────────────────────────
@login_required
@permiso_required('auditoria.ver')
def papelera(request):
    talleres = Taller.all_objects.filter(is_deleted=True)
    modelos = Modelo.all_objects.filter(is_deleted=True)
    unidades = UnidadFisica.all_objects.filter(is_deleted=True).select_related('modelo')
    insumos = Insumo.all_objects.filter(is_deleted=True)
    return render(request, 'produccion/papelera.html', {
        'talleres': talleres,
        'modelos': modelos,
        'unidades': unidades,
        'insumos': insumos,
    })


@login_required
@permiso_required('auditoria.ver')
def restore_item(request, modelo_nombre, pk):
    """Restaura un objeto soft-deleted."""
    model_map = {
        'taller': Taller,
        'modelo': Modelo,
        'unidad': UnidadFisica,
        'insumo': Insumo,
    }
    model_class = model_map.get(modelo_nombre)
    if not model_class:
        messages.error(request, 'Tipo de objeto no válido.')
        return redirect('produccion:papelera')
    obj = get_object_or_404(model_class.all_objects, pk=pk, is_deleted=True)
    if request.method == 'POST':
        obj.restore(user=request.user)
        messages.success(request, f'{obj} restaurado correctamente.')
        return redirect('produccion:papelera')
    return render(request, 'produccion/confirm_restore.html', {'objeto': obj, 'tipo': modelo_nombre.title()})


# ─── Historial de objeto (django-simple-history) ─────────────
@login_required
@permiso_required('auditoria.ver')
def object_history(request, modelo_nombre, pk):
    """Muestra el historial de cambios de un objeto."""
    model_map = {
        'taller': Taller,
        'modelo': Modelo,
        'unidad': UnidadFisica,
        'insumo': Insumo,
    }
    model_class = model_map.get(modelo_nombre)
    if not model_class:
        messages.error(request, 'Tipo de objeto no válido.')
        return redirect('produccion:dashboard')
    obj = get_object_or_404(model_class.all_objects, pk=pk)
    history_records = list(obj.history.all()[:100])

    # Pre-compute diffs for each history record
    history_with_diffs = []
    prev_record = None
    for record in reversed(history_records):
        changes = []
        if prev_record:
            try:
                delta = record.diff_against(prev_record)
                changes = [
                    {'field': c.field, 'old': c.old, 'new': c.new}
                    for c in delta.changes
                ]
            except Exception:
                pass
        history_with_diffs.append({
            'record': record,
            'changes': changes,
        })
        prev_record = record
    history_with_diffs.reverse()

    return render(request, 'produccion/object_history.html', {
        'objeto': obj,
        'tipo': modelo_nombre.title(),
        'history': history_with_diffs,
    })


# ─── Google Sheets Export ─────────────────────────────────────
@login_required
@permiso_required('ajustes.editar')
def gsheets_config(request):
    """Página de configuración de exportación a Google Sheets."""
    from .models import ConfiguracionGSheets
    config = ConfiguracionGSheets.get_solo()

    if request.method == 'POST':
        config.credenciales_json = request.POST.get('credenciales_json', '').strip()
        config.spreadsheet_id = request.POST.get('spreadsheet_id', '').strip()
        hora_str = request.POST.get('hora_exportacion', '').strip()
        config.exportacion_activa = request.POST.get('exportacion_activa') == 'on'

        if hora_str:
            try:
                from datetime import time as dt_time
                parts = hora_str.split(':')
                config.hora_exportacion = dt_time(int(parts[0]), int(parts[1]))
            except (ValueError, IndexError):
                messages.error(request, 'Formato de hora inválido. Usá HH:MM.')
                return redirect('produccion:gsheets_config')
        else:
            config.hora_exportacion = None

        config.save()
        messages.success(request, 'Configuración de Google Sheets guardada.')
        return redirect('produccion:gsheets_config')

    return render(request, 'produccion/gsheets_config.html', {
        'config': config,
    })


@login_required
@permiso_required('ajustes.editar')
@require_POST
def gsheets_exportar(request):
    """Ejecuta la exportación manual a Google Sheets."""
    from .gsheets_export import exportar_a_gsheets
    error = exportar_a_gsheets()
    if error:
        messages.error(request, f'Error al exportar: {error}')
    else:
        messages.success(request, 'Exportación a Google Sheets completada exitosamente.')
    return redirect('produccion:gsheets_config')


# ─── Depósitos ────────────────────────────────────────────────
@login_required
@permiso_required('ventas.ver_stock')
def deposito_list(request):
    """Lista de depósitos con stock (vista de grid 3 columnas)."""
    from .models import Deposito
    depositos = Deposito.objects.annotate(
        cantidad_unidades_count=Count('unidades', filter=Q(unidades__is_deleted=False))
    ).order_by('id')

    # Total de unidades en todos los depósitos
    total_unidades = UnidadFisica.objects.filter(
        deposito__isnull=False,
        deposito__is_deleted=False,
        is_deleted=False,
    ).count()

    return render(request, 'produccion/deposito_list.html', {
        'depositos': depositos,
        'total_unidades': total_unidades,
    })


@login_required
@permiso_required('ventas.ver_stock')
def deposito_detail(request, pk):
    """Vista de detalle de un depósito con historial de movimientos."""
    from .models import Deposito, DepositoMovimiento
    deposito = get_object_or_404(Deposito.objects.prefetch_related('unidades'), pk=pk)

    # Unidades en el depósito (solo activas — las soft-deleted no se listan pero pueden verse en Historial)
    unidades = deposito.unidades.filter(is_deleted=False).select_related('modelo')
    unidades_eliminadas_en_deposito = UnidadFisica.all_objects.filter(
        deposito=deposito, is_deleted=True
    ).count()

    # Cliente asignado (si es depósito de mayorista)
    cliente_asignado = deposito.clientes_asignados.filter(es_mayorista=True, is_deleted=False).first()

    # Movimientos (histórico)
    movimientos = DepositoMovimiento.objects.filter(
        deposito=deposito
    ).select_related('unidad_fisica__modelo', 'usuario').order_by('-fecha')

    # Paginar movimientos
    paginator = Paginator(movimientos, 20)
    page_number = request.GET.get('page', 1)
    page_obj = paginator.get_page(page_number)

    return render(request, 'produccion/deposito_detail.html', {
        'deposito': deposito,
        'unidades': unidades,
        'unidades_eliminadas_en_deposito': unidades_eliminadas_en_deposito,
        'cliente_asignado': cliente_asignado,
        'page_obj': page_obj,
        'movimientos': page_obj.object_list,
    })


@login_required
@permiso_required('produccion.cambiar_deposito')
def deposito_create(request):
    """Crear un nuevo depósito."""
    from .models import Deposito
    if request.method == 'POST':
        nombre = request.POST.get('nombre', '').strip()
        descripcion = request.POST.get('descripcion', '').strip()

        if not nombre:
            messages.error(request, 'El nombre del depósito es requerido.')
            return render(request, 'produccion/deposito_form.html')

        deposito = Deposito.objects.create(
            nombre=nombre,
            descripcion=descripcion,
        )
        messages.success(request, f'Depósito "{deposito.nombre}" creado exitosamente.')
        return redirect('produccion:deposito_detail', pk=deposito.pk)

    return render(request, 'produccion/deposito_form.html', {
        'titulo': 'Crear Depósito',
    })


@login_required
@permiso_required('produccion.cambiar_deposito')
def deposito_edit(request, pk):
    """Editar un depósito."""
    from .models import Deposito
    deposito = get_object_or_404(Deposito, pk=pk)

    if request.method == 'POST':
        deposito.nombre = request.POST.get('nombre', '').strip()
        deposito.descripcion = request.POST.get('descripcion', '').strip()

        if not deposito.nombre:
            messages.error(request, 'El nombre del depósito es requerido.')
            return render(request, 'produccion/deposito_form.html', {
                'deposito': deposito,
                'titulo': 'Editar Depósito',
            })

        deposito.save()
        messages.success(request, f'Depósito "{deposito.nombre}" actualizado exitosamente.')
        return redirect('produccion:deposito_detail', pk=deposito.pk)

    return render(request, 'produccion/deposito_form.html', {
        'deposito': deposito,
        'titulo': 'Editar Depósito',
    })


@login_required
@permiso_required('produccion.cambiar_deposito')
@require_POST
def deposito_delete(request, pk):
    """Eliminar (soft-delete) un depósito."""
    from .models import Deposito
    deposito = get_object_or_404(Deposito, pk=pk)

    # No se puede borrar si tiene unidades
    if deposito.unidades.filter(is_deleted=False).exists():
        messages.error(request, 'No se puede eliminar un depósito que contiene unidades. Muévelas primero.')
        return redirect('produccion:deposito_detail', pk=pk)

    deposito.soft_delete(user=request.user)
    messages.success(request, f'Depósito "{deposito.nombre}" eliminado.')
    return redirect('produccion:deposito_list')


@login_required
@permiso_required('ventas.ver_stock')
def transferir_a_deposito(request):
    """Transferir unidades de stock a un depósito."""
    from .models import Deposito, DepositoMovimiento

    if request.method == 'POST':
        unidad_ids = request.POST.getlist('unidad_ids')
        deposito_id = request.POST.get('deposito_id')

        if not unidad_ids or not deposito_id:
            messages.error(request, 'Selecciona al menos una unidad y un depósito.')
        else:
            try:
                deposito = Deposito.objects.get(pk=deposito_id, is_deleted=False)
                unidades = UnidadFisica.objects.filter(
                    pk__in=unidad_ids,
                    estado_produccion='STOCK',
                    is_deleted=False,
                    deposito__isnull=True
                )
                count = unidades.count()
                with transaction.atomic():
                    for unidad in unidades:
                        unidad.deposito = deposito
                        unidad.save(update_fields=['deposito'])
                        DepositoMovimiento.objects.create(
                            deposito=deposito,
                            unidad_fisica=unidad,
                            tipo_movimiento='ENTRADA',
                            usuario=request.user,
                            notas='Transferencia desde stock',
                        )
                messages.success(request, f'{count} unidad(es) transferida(s) a "{deposito.nombre}".')
                referer_deposito = request.POST.get('referer_deposito')
                if referer_deposito:
                    return redirect('produccion:deposito_detail', pk=referer_deposito)
                return redirect('produccion:deposito_list')
            except Deposito.DoesNotExist:
                messages.error(request, 'Depósito no encontrado.')
            except Exception as e:
                messages.error(request, f'Error en la transferencia: {str(e)}')

    # GET: listar unidades en stock sin depósito y todos los depósitos
    depositos = Deposito.objects.filter(is_deleted=False).annotate(
        cantidad_unidades_count=Count('unidades', filter=Q(unidades__is_deleted=False))
    ).order_by('nombre')
    unidades_stock = UnidadFisica.objects.filter(
        estado_produccion='STOCK',
        is_deleted=False,
        deposito__isnull=True,
    ).select_related('modelo').order_by('modelo__nombre')

    deposito_presel = request.GET.get('deposito')

    return render(request, 'produccion/transferir_a_deposito.html', {
        'depositos': depositos,
        'unidades_stock': unidades_stock,
        'deposito_presel': deposito_presel,
    })


@login_required
@permiso_required('ventas.ver_stock')
def transferir_del_deposito(request, pk):
    """Retornar una unidad del depósito al stock."""
    from .models import DepositoMovimiento
    
    unidad = get_object_or_404(UnidadFisica, pk=pk, estado_produccion='STOCK', is_deleted=False)

    if not unidad.deposito:
        messages.error(request, 'Esta unidad no está en ningún depósito.')
        return redirect('produccion:unidad_edit', pk=pk)

    if request.method == 'POST':
        deposito = unidad.deposito
        unidad.deposito = None
        unidad.save(update_fields=['deposito'])

        # Registrar movimiento
        DepositoMovimiento.objects.create(
            deposito=deposito,
            unidad_fisica=unidad,
            tipo_movimiento='SALIDA',
            usuario=request.user,
            notas=f'Devolución al stock',
        )

        messages.success(request, f'Unidad retornada al stock desde "{deposito.nombre}".')
        return redirect('produccion:deposito_detail', pk=deposito.pk)

    return render(request, 'produccion/transferir_del_deposito.html', {
        'unidad': unidad,
        'deposito': unidad.deposito,
    })


@login_required
@permiso_required('ventas.ver_stock')
def vender_desde_deposito(request, pk):
    """Saca una unidad del depósito y redirige a venta rápida para completar la venta."""
    from .models import DepositoMovimiento

    unidad = get_object_or_404(UnidadFisica, pk=pk, estado_produccion='STOCK', is_deleted=False)

    if not unidad.deposito:
        messages.error(request, 'Esta unidad no está en ningún depósito.')
        return redirect('produccion:deposito_list')

    if request.method == 'POST':
        deposito = unidad.deposito
        unidad.deposito = None
        unidad.save(update_fields=['deposito'])

        DepositoMovimiento.objects.create(
            deposito=deposito,
            unidad_fisica=unidad,
            tipo_movimiento='SALIDA',
            usuario=request.user,
            notas='Salida para venta',
        )

        if not unidad.modelo_id:
            messages.error(
                request,
                "Esta unidad no tiene modelo asociado (personalizada). "
                "No se puede abrir venta rápida por modelo desde depósito."
            )
            return redirect('produccion:deposito_detail', unidad.deposito_id or deposito.pk)

        return redirect('ventas:venta_rapida_modelo', modelo_pk=unidad.modelo_id)

    # GET: mostrar confirmación rápida
    return render(request, 'produccion/vender_desde_deposito.html', {
        'unidad': unidad,
        'deposito': unidad.deposito,
    })


# ─── Unidades por Modelo (click-through desde modelo_list) ─────
@login_required
@permiso_required('modelos.ver')
def modelo_unidades(request, nombre):
    """
    Lista todas las unidades físicas de un modelo (por nombre), incluyendo
    soft-deleted y en depósito. Orden: disponibles → depósito → soft-deleted → resto.
    """
    from django.db.models import Case, When, Value, IntegerField

    unidades = UnidadFisica.all_objects.filter(
        modelo__nombre__iexact=nombre
    ).select_related(
        'modelo', 'taller_corte', 'taller_confeccion', 'deposito', 'pedido',
    ).annotate(
        sort_order=Case(
            # 0 — Disponible (STOCK, local, activa, sin pedido)
            When(
                estado_produccion='STOCK',
                is_deleted=False,
                deposito__isnull=True,
                pedido__isnull=True,
                then=Value(0),
            ),
            # 1 — En depósito (STOCK, activa, con depósito)
            When(
                estado_produccion='STOCK',
                is_deleted=False,
                deposito__isnull=False,
                then=Value(1),
            ),
            # 2 — Soft-deleted (cualquier estado)
            When(is_deleted=True, then=Value(2)),
            # 3 — En producción activa (PENDIENTE, CORTE, CORTE_LISTO, CONFECCION)
            When(
                estado_produccion__in=['PENDIENTE', 'CORTE', 'CORTE_LISTO', 'CONFECCION'],
                is_deleted=False,
                then=Value(3),
            ),
            # 4 — Vendidas
            When(
                estado_produccion='VENDIDO',
                is_deleted=False,
                then=Value(4),
            ),
            # 5 — Personalizadas u otros (catch-all)
            default=Value(5),
            output_field=IntegerField(),
        )
    ).order_by('sort_order', 'modelo__talle', 'modelo__color', '-fecha_creacion')

    # Conteos para badges
    totales = {
        'total': unidades.count(),
        'disponibles': sum(1 for u in unidades if u.sort_order == 0),
        'en_deposito': sum(1 for u in unidades if u.sort_order == 1),
        'soft_deleted': sum(1 for u in unidades if u.sort_order == 2),
        'en_produccion': sum(1 for u in unidades if u.sort_order == 3),
        'vendidas': sum(1 for u in unidades if u.sort_order == 4),
        'otras': sum(1 for u in unidades if u.sort_order == 5),
    }

    return render(request, 'produccion/modelo_unidades.html', {
        'nombre': nombre,
        'unidades': unidades,
        'totales': totales,
    })


# ─── Costos Fijos (CRUD + fetch placeholder para AI) ──────────
@login_required
@permiso_required('insumos.ver')
def costo_fijo_create(request):
    """Crear un nuevo costo fijo (modal/AJAX o form completo)."""
    from .forms import CostoFijoForm
    form = CostoFijoForm(request.POST or None, request.FILES or None)
    if form.is_valid():
        costo = form.save()
        audit_crear(request, costo)
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({
                'ok': True,
                'pk': costo.pk,
                'empresa': costo.empresa,
                'servicio': costo.servicio,
                'monto': str(costo.monto),
                'moneda': costo.moneda,
                'msg': f'Costo fijo "{costo.servicio}" creado.',
            })
        messages.success(request, f'Costo fijo "{costo.servicio}" creado.')
        return redirect('produccion:proveedor_list')
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({'ok': False, 'errors': form.errors.as_json()}, status=400)
    return render(request, 'produccion/costo_fijo_form.html', {
        'form': form,
        'titulo': 'Nuevo Costo Fijo',
    })


@login_required
@permiso_required('insumos.editar')
def costo_fijo_edit(request, pk):
    """Editar un costo fijo existente."""
    from .forms import CostoFijoForm
    costo = get_object_or_404(CostoFijo, pk=pk)
    antes = snapshot(costo)
    form = CostoFijoForm(request.POST or None, request.FILES or None, instance=costo)
    if form.is_valid():
        costo = form.save()
        audit_editar(request, costo, antes)
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({
                'ok': True,
                'pk': costo.pk,
                'empresa': costo.empresa,
                'servicio': costo.servicio,
                'monto': str(costo.monto),
                'moneda': costo.moneda,
                'msg': f'Costo fijo "{costo.servicio}" actualizado.',
            })
        messages.success(request, f'Costo fijo "{costo.servicio}" actualizado.')
        return redirect('produccion:proveedor_list')
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({'ok': False, 'errors': form.errors.as_json()}, status=400)
    return render(request, 'produccion/costo_fijo_form.html', {
        'form': form,
        'titulo': f'Editar {costo}',
        'costo': costo,
    })


@login_required
@permiso_required('insumos.eliminar')
def costo_fijo_delete(request, pk):
    """Soft-delete de un costo fijo."""
    costo = get_object_or_404(CostoFijo, pk=pk)
    if request.method == 'POST':
        audit_eliminar(request, costo)
        costo.soft_delete(user=request.user)
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'ok': True, 'msg': f'Costo fijo "{costo.servicio}" eliminado.'})
        messages.success(request, f'Costo fijo "{costo.servicio}" eliminado.')
        return redirect('produccion:proveedor_list')
    return render(request, 'produccion/confirm_delete.html', {
        'objeto': costo,
        'tipo': 'Costo Fijo'
    })


@login_required
@permiso_required('insumos.editar')
@require_POST
def costo_fijo_fetch_ai(request, pk):
    """
    Placeholder para el futuro procesamiento de facturas con IA (DeepSeek API).
    Por ahora, simplemente marca el costo como "pendiente de revisión manual".
    """
    costo = get_object_or_404(CostoFijo, pk=pk)

    if not costo.factura:
        return JsonResponse({
            'ok': False,
            'msg': 'Este costo fijo no tiene una factura cargada. Subila primero.',
        }, status=400)

    # TODO: Integrar con DeepSeek API
    # 1. Enviar factura a DeepSeek Vision
    # 2. Parsear respuesta JSON con empresa, servicio, monto, moneda, fecha
    # 3. Actualizar campos del costo
    # 4. Guardar ai_resultado_json y ai_procesado = True

    costo.ai_procesado = True
    costo.ai_resultado_json = '{"status": "placeholder", "msg": "AI processing not yet implemented"}'
    costo.ultima_actualizacion_ia = timezone.now()
    costo.save(update_fields=['ai_procesado', 'ai_resultado_json', 'ultima_actualizacion_ia'])

    return JsonResponse({
        'ok': True,
        'msg': f'Factura de "{costo.servicio}" marcada para revisión. '
               'La integración con IA estará disponible próximamente.',
        'ai_procesado': True,
    })
