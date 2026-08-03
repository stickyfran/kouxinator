"""
fiscal/views.py — Vistas del módulo fiscal.
"""

import logging
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Sum, Q
from django.db.models.functions import Coalesce
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from koux_flexible.roles import permiso_required
from fiscal.models import (
    ConfiguracionFiscal, AlicuotaIVA, Jurisdiccion,
    ComprobanteVenta, ComprobanteCompra, RetencionSufrida,
)

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════
# Manual de Procedimientos
# ═══════════════════════════════════════════════════════════════

@login_required
@permiso_required('fiscal.ver')
def manual_fiscal(request):
    return render(request, 'fiscal/manual.html')


# ═══════════════════════════════════════════════════════════════
# Configuración Fiscal
# ═══════════════════════════════════════════════════════════════

@login_required
@permiso_required('fiscal.configurar')
def configuracion(request):
    """Vista / edición de la configuración fiscal (singleton)."""
    config = ConfiguracionFiscal.get()

    if request.method == 'POST':
        # Actualizar campos manualmente (no usamos ModelForm para mayor control)
        config.cuit = request.POST.get('cuit', config.cuit).strip()
        config.razon_social = request.POST.get('razon_social', config.razon_social).strip()
        config.domicilio_fiscal = request.POST.get('domicilio_fiscal', '').strip()
        config.condicion_iva = request.POST.get('condicion_iva', 'RI')
        config.es_monotributo = request.POST.get('es_monotributo') == 'on'
        config.categoria_monotributo = request.POST.get('categoria_monotributo', '').strip()
        config.homologacion = request.POST.get('homologacion') == 'on'
        config.nro_inscripcion_cm = request.POST.get('nro_inscripcion_cm', '').strip()

        coef = request.POST.get('coeficiente_unificado', '').strip()
        if coef:
            try:
                config.coeficiente_unificado = Decimal(coef)
            except Exception:
                pass

        inicio = request.POST.get('inicio_actividades', '')
        if inicio:
            from datetime import date
            try:
                config.inicio_actividades = date.fromisoformat(inicio)
            except ValueError:
                pass

        pto_vta = request.POST.get('punto_venta_default', '1')
        try:
            config.punto_venta_default = int(pto_vta)
        except ValueError:
            pass

        # Certificados: solo actualizar si se proporcionan
        cert = request.POST.get('cert_pem', '').strip()
        if cert:
            config.cert_pem = cert
        key = request.POST.get('key_pem', '').strip()
        if key:
            config.key_pem = key

        config.save()
        messages.success(request, 'Configuración fiscal actualizada.')
        return redirect('fiscal:configuracion')

    # Estado de la conexión ARCA
    arca_status = {
        'tiene_cert': bool(config.cert_pem),
        'tiene_key': bool(config.key_pem),
        'tiene_cuit': config.cuit != '00000000000' and bool(config.cuit),
        'modo': 'Homologación' if config.homologacion else 'Producción',
    }
    # Verificar si hay token vigente
    from fiscal.arca.wsaa import TokenWSAA
    try:
        cached = TokenWSAA.objects.get(servicio='wsfe')
        arca_status['token_vigente'] = cached.esta_vigente
        arca_status['token_expira'] = cached.expira
    except TokenWSAA.DoesNotExist:
        arca_status['token_vigente'] = False
        arca_status['token_expira'] = None

    return render(request, 'fiscal/configuracion.html', {
        'config': config,
        'arca_status': arca_status,
    })


@login_required
@permiso_required('fiscal.configurar')
@require_POST
def test_conexion_arca(request):
    """Testea la conexión WSAA con ARCA y retorna resultado como JSON."""
    import traceback
    config = ConfiguracionFiscal.get()

    if not config.cert_pem or not config.key_pem:
        return JsonResponse({
            'ok': False,
            'error': 'No se configuró certificado y/o clave privada PEM.',
        })

    try:
        from fiscal.arca.wsaa import obtener_autorizacion
        auth = obtener_autorizacion('wsfe')
        # Si llegamos acá, la autenticación fue exitosa
        return JsonResponse({
            'ok': True,
            'mensaje': f'Conexión exitosa. Token obtenido correctamente.',
            'token_preview': auth['token'][:20] + '...',
        })
    except Exception as e:
        logger.error(f'Test conexión ARCA falló: {e}', exc_info=True)
        return JsonResponse({
            'ok': False,
            'error': str(e),
            'detalle': traceback.format_exc()[-500:],
        })


# ═══════════════════════════════════════════════════════════════
# Comprobantes de Venta
# ═══════════════════════════════════════════════════════════════

@login_required
@permiso_required('fiscal.ver')
def comprobantes_venta(request):
    """Listado de comprobantes de venta (facturas emitidas)."""
    qs = ComprobanteVenta.objects.select_related('pedido', 'jurisdiccion', 'created_by')

    # Filtros
    resultado = request.GET.get('resultado', '')
    if resultado:
        qs = qs.filter(resultado=resultado)

    tipo = request.GET.get('tipo', '')
    if tipo:
        qs = qs.filter(tipo=int(tipo))

    q = request.GET.get('q', '')
    if q:
        qs = qs.filter(
            Q(razon_social_receptor__icontains=q) |
            Q(nro_doc_receptor__icontains=q) |
            Q(cae__icontains=q)
        )

    comprobantes = qs[:200]

    # Totales rápidos
    totales = qs.filter(resultado='A', anulado=False).aggregate(
        total=Coalesce(Sum('total'), Decimal('0')),
        total_iva=(
            Coalesce(Sum('iva_21'), Decimal('0'))
            + Coalesce(Sum('iva_105'), Decimal('0'))
            + Coalesce(Sum('iva_27'), Decimal('0'))
            + Coalesce(Sum('iva_5'), Decimal('0'))
            + Coalesce(Sum('iva_25'), Decimal('0'))
        ),
    )

    return render(request, 'fiscal/comprobantes_venta.html', {
        'comprobantes': comprobantes,
        'totales': totales,
        'filtro_resultado': resultado,
        'filtro_tipo': tipo,
        'filtro_q': q,
    })


@login_required
@permiso_required('fiscal.crear')
def importar_comprobantes_venta(request):
    """Importa comprobantes de venta emitidos desde un archivo CSV de ARCA."""
    if request.method == 'POST' and request.FILES.get('archivo'):
        archivo = request.FILES['archivo']
        from fiscal.importers.arca_ventas import procesar_csv_arca_ventas

        res = procesar_csv_arca_ventas(archivo)

        if res['importados'] > 0:
            msg = f"Se importaron {res['importados']} comprobante(s) exitosamente."
            if res['omitidos'] > 0:
                msg += f" (Se omitieron {res['omitidos']} por estar duplicados)."
            messages.success(request, msg)
        elif res['omitidos'] > 0:
            messages.warning(request, f"No se importó ningún comprobante nuevo. {res['omitidos']} comprobante(s) ya existían en el sistema.")
        else:
            messages.info(request, "No se encontraron comprobantes para importar en el archivo.")

        if res['errores']:
            for err in res['errores'][:5]:
                messages.error(request, err)
    else:
        messages.error(request, "Debes seleccionar un archivo CSV para importar.")

    return redirect('fiscal:comprobantes_venta')



@login_required
@permiso_required('fiscal.ver')
def imprimir_factura(request, pk):
    """Vista de impresión de la factura original (comprobante de venta)."""
    from fiscal.services.pdf_factura import obtener_contexto_factura

    comprobante = get_object_or_404(ComprobanteVenta, pk=pk)
    context = obtener_contexto_factura(comprobante)
    return render(request, 'fiscal/imprimir_factura.html', context)


@login_required
@permiso_required('fiscal.ver')
def descargar_pdf_factura(request, pk):
    """Descarga o visualiza en línea el PDF de un comprobante de venta."""
    from django.http import HttpResponse
    from fiscal.services.pdf_factura import generar_pdf_factura

    comprobante = get_object_or_404(ComprobanteVenta, pk=pk)
    pdf_bytes = generar_pdf_factura(comprobante)

    tipo_str = comprobante.get_tipo_display().replace(' ', '_')
    filename = f'{tipo_str}_{comprobante.punto_venta:05d}_{comprobante.numero:08d}.pdf'

    disposition = 'attachment' if request.GET.get('download') else 'inline'
    response = HttpResponse(pdf_bytes, content_type='application/pdf')
    response['Content-Disposition'] = f'{disposition}; filename="{filename}"'
    return response



# ═══════════════════════════════════════════════════════════════
# Comprobantes de Compra
# ═══════════════════════════════════════════════════════════════

@login_required
@permiso_required('fiscal.compras')
def comprobantes_compra(request):
    """Listado de comprobantes de compra (facturas de proveedores)."""
    qs = ComprobanteCompra.objects.select_related('created_by')

    q = request.GET.get('q', '')
    if q:
        qs = qs.filter(
            Q(razon_social_emisor__icontains=q) |
            Q(cuit_emisor__icontains=q)
        )

    comprobantes = qs[:200]
    return render(request, 'fiscal/comprobantes_compra.html', {
        'comprobantes': comprobantes,
        'filtro_q': q,
    })


@login_required
@permiso_required('fiscal.compras')
def comprobante_compra_crear(request):
    """Formulario para cargar un comprobante de compra manualmente."""
    jurisdicciones_activas = Jurisdiccion.objects.filter(activa=True)

    if request.method == 'POST':
        try:
            compra = ComprobanteCompra(
                tipo=int(request.POST.get('tipo', 1)),
                punto_venta=int(request.POST.get('punto_venta', 1)),
                numero=int(request.POST.get('numero', 0)),
                fecha_emision=request.POST.get('fecha_emision'),
                fecha_contable=request.POST.get('fecha_contable'),
                cuit_emisor=request.POST.get('cuit_emisor', '').strip(),
                razon_social_emisor=request.POST.get('razon_social_emisor', '').strip(),
                condicion_iva_emisor=request.POST.get('condicion_iva_emisor', 'RI'),
                neto_gravado=Decimal(request.POST.get('neto_gravado', '0') or '0'),
                neto_no_gravado=Decimal(request.POST.get('neto_no_gravado', '0') or '0'),
                exento=Decimal(request.POST.get('exento', '0') or '0'),
                iva_27=Decimal(request.POST.get('iva_27', '0') or '0'),
                iva_21=Decimal(request.POST.get('iva_21', '0') or '0'),
                iva_105=Decimal(request.POST.get('iva_105', '0') or '0'),
                iva_5=Decimal(request.POST.get('iva_5', '0') or '0'),
                iva_25=Decimal(request.POST.get('iva_25', '0') or '0'),
                percepciones_iva=Decimal(request.POST.get('percepciones_iva', '0') or '0'),
                percepciones_iibb=Decimal(request.POST.get('percepciones_iibb', '0') or '0'),
                retenciones_iva=Decimal(request.POST.get('retenciones_iva', '0') or '0'),
                retenciones_iibb=Decimal(request.POST.get('retenciones_iibb', '0') or '0'),
                retenciones_ganancias=Decimal(request.POST.get('retenciones_ganancias', '0') or '0'),
                total=Decimal(request.POST.get('total', '0') or '0'),
                credito_fiscal_computable=request.POST.get('credito_fiscal_computable') == 'on',
                notas=request.POST.get('notas', '').strip(),
                created_by=request.user,
            )
            compra.save()
            messages.success(request, f'Comprobante de compra {compra} cargado correctamente.')
            return redirect('fiscal:comprobantes_compra')
        except Exception as e:
            logger.exception('Error al crear comprobante de compra')
            messages.error(request, f'Error al guardar: {e}')

    return render(request, 'fiscal/comprobante_compra_crear.html', {
        'jurisdicciones': jurisdicciones_activas,
    })


@login_required
@permiso_required('fiscal.compras')
def comprobante_compra_editar(request, pk):
    """Editar un comprobante de compra existente."""
    compra = get_object_or_404(ComprobanteCompra, pk=pk)
    jurisdicciones_activas = Jurisdiccion.objects.filter(activa=True)

    if request.method == 'POST':
        try:
            compra.tipo = int(request.POST.get('tipo', compra.tipo))
            compra.punto_venta = int(request.POST.get('punto_venta', compra.punto_venta))
            compra.numero = int(request.POST.get('numero', compra.numero))
            compra.fecha_emision = request.POST.get('fecha_emision', compra.fecha_emision)
            compra.fecha_contable = request.POST.get('fecha_contable', compra.fecha_contable)
            compra.cuit_emisor = request.POST.get('cuit_emisor', compra.cuit_emisor).strip()
            compra.razon_social_emisor = request.POST.get('razon_social_emisor', compra.razon_social_emisor).strip()
            compra.condicion_iva_emisor = request.POST.get('condicion_iva_emisor', compra.condicion_iva_emisor)
            compra.neto_gravado = Decimal(request.POST.get('neto_gravado', '0') or '0')
            compra.neto_no_gravado = Decimal(request.POST.get('neto_no_gravado', '0') or '0')
            compra.exento = Decimal(request.POST.get('exento', '0') or '0')
            compra.iva_27 = Decimal(request.POST.get('iva_27', '0') or '0')
            compra.iva_21 = Decimal(request.POST.get('iva_21', '0') or '0')
            compra.iva_105 = Decimal(request.POST.get('iva_105', '0') or '0')
            compra.iva_5 = Decimal(request.POST.get('iva_5', '0') or '0')
            compra.iva_25 = Decimal(request.POST.get('iva_25', '0') or '0')
            compra.percepciones_iva = Decimal(request.POST.get('percepciones_iva', '0') or '0')
            compra.percepciones_iibb = Decimal(request.POST.get('percepciones_iibb', '0') or '0')
            compra.retenciones_iva = Decimal(request.POST.get('retenciones_iva', '0') or '0')
            compra.retenciones_iibb = Decimal(request.POST.get('retenciones_iibb', '0') or '0')
            compra.retenciones_ganancias = Decimal(request.POST.get('retenciones_ganancias', '0') or '0')
            compra.total = Decimal(request.POST.get('total', '0') or '0')
            compra.credito_fiscal_computable = request.POST.get('credito_fiscal_computable') == 'on'
            compra.notas = request.POST.get('notas', '').strip()
            compra.save()
            messages.success(request, f'Comprobante de compra {compra} actualizado.')
            return redirect('fiscal:comprobantes_compra')
        except Exception as e:
            logger.exception('Error al editar comprobante de compra')
            messages.error(request, f'Error al guardar: {e}')

    return render(request, 'fiscal/comprobante_compra_crear.html', {
        'jurisdicciones': jurisdicciones_activas,
        'compra': compra,
        'editando': True,
    })


@login_required
@permiso_required('fiscal.compras')
@require_POST
def comprobante_compra_eliminar(request, pk):
    """Eliminar un comprobante de compra."""
    compra = get_object_or_404(ComprobanteCompra, pk=pk)
    label = str(compra)
    compra.delete()
    messages.success(request, f'Comprobante de compra {label} eliminado.')
    return redirect('fiscal:comprobantes_compra')


# ═══════════════════════════════════════════════════════════════
# Retenciones Sufridas
# ═══════════════════════════════════════════════════════════════

@login_required
@permiso_required('fiscal.retenciones')
def retenciones(request):
    """Listado de retenciones/percepciones sufridas."""
    qs = RetencionSufrida.objects.select_related('jurisdiccion', 'comprobante_compra')

    tipo = request.GET.get('tipo', '')
    if tipo:
        qs = qs.filter(tipo_impuesto=tipo)

    retenciones_list = qs[:200]

    totales = qs.aggregate(total=Sum('monto'))

    return render(request, 'fiscal/retenciones.html', {
        'retenciones': retenciones_list,
        'totales': totales,
        'filtro_tipo': tipo,
    })


@login_required
@permiso_required('fiscal.retenciones')
def retencion_crear(request):
    """Formulario para cargar una retención/percepción manualmente."""
    jurisdicciones_activas = Jurisdiccion.objects.filter(activa=True)

    if request.method == 'POST':
        try:
            juris_pk = request.POST.get('jurisdiccion', '')
            jurisdiccion = None
            if juris_pk:
                try:
                    jurisdiccion = Jurisdiccion.objects.get(pk=int(juris_pk))
                except (Jurisdiccion.DoesNotExist, ValueError):
                    pass

            retencion = RetencionSufrida(
                fecha=request.POST.get('fecha'),
                tipo_impuesto=request.POST.get('tipo_impuesto', 'IVA'),
                tipo_operacion=request.POST.get('tipo_operacion', 'RET'),
                regimen=request.POST.get('regimen', '').strip(),
                jurisdiccion=jurisdiccion,
                cuit_agente=request.POST.get('cuit_agente', '').strip(),
                razon_social_agente=request.POST.get('razon_social_agente', '').strip(),
                comprobante_tipo=int(request.POST.get('comprobante_tipo', 0) or 0) or None,
                comprobante_nro=request.POST.get('comprobante_nro', '').strip(),
                monto=Decimal(request.POST.get('monto', '0') or '0'),
                origen='MANUAL',
            )
            retencion.save()
            messages.success(
                request,
                f'{retencion.get_tipo_operacion_display()} de '
                f'{retencion.get_tipo_impuesto_display()} por '
                f'${retencion.monto} cargada correctamente.'
            )
            return redirect('fiscal:retenciones')
        except Exception as e:
            logger.exception('Error al crear retención')
            messages.error(request, f'Error al guardar: {e}')

    return render(request, 'fiscal/retencion_crear.html', {
        'jurisdicciones': jurisdicciones_activas,
    })


@login_required
@permiso_required('fiscal.retenciones')
def retencion_editar(request, pk):
    """Editar una retención/percepción existente."""
    retencion = get_object_or_404(RetencionSufrida, pk=pk)
    jurisdicciones_activas = Jurisdiccion.objects.filter(activa=True)

    if request.method == 'POST':
        try:
            juris_pk = request.POST.get('jurisdiccion', '')
            jurisdiccion = None
            if juris_pk:
                try:
                    jurisdiccion = Jurisdiccion.objects.get(pk=int(juris_pk))
                except (Jurisdiccion.DoesNotExist, ValueError):
                    pass

            retencion.fecha = request.POST.get('fecha', retencion.fecha)
            retencion.tipo_impuesto = request.POST.get('tipo_impuesto', retencion.tipo_impuesto)
            retencion.tipo_operacion = request.POST.get('tipo_operacion', retencion.tipo_operacion)
            retencion.regimen = request.POST.get('regimen', '').strip()
            retencion.jurisdiccion = jurisdiccion
            retencion.cuit_agente = request.POST.get('cuit_agente', '').strip()
            retencion.razon_social_agente = request.POST.get('razon_social_agente', '').strip()
            retencion.comprobante_tipo = int(request.POST.get('comprobante_tipo', 0) or 0) or None
            retencion.comprobante_nro = request.POST.get('comprobante_nro', '').strip()
            retencion.monto = Decimal(request.POST.get('monto', '0') or '0')
            retencion.save()
            messages.success(request, f'Retención actualizada correctamente.')
            return redirect('fiscal:retenciones')
        except Exception as e:
            logger.exception('Error al editar retención')
            messages.error(request, f'Error al guardar: {e}')

    return render(request, 'fiscal/retencion_crear.html', {
        'jurisdicciones': jurisdicciones_activas,
        'retencion': retencion,
        'editando': True,
    })


@login_required
@permiso_required('fiscal.retenciones')
@require_POST
def retencion_eliminar(request, pk):
    """Eliminar una retención/percepción."""
    retencion = get_object_or_404(RetencionSufrida, pk=pk)
    retencion.delete()
    messages.success(request, 'Retención eliminada.')
    return redirect('fiscal:retenciones')


# ═══════════════════════════════════════════════════════════════
# Catálogos
# ═══════════════════════════════════════════════════════════════

@login_required
@permiso_required('fiscal.ver')
def alicuotas(request):
    """Listado de alícuotas IVA."""
    items = AlicuotaIVA.objects.all()
    return render(request, 'fiscal/alicuotas.html', {'alicuotas': items})


@login_required
@permiso_required('fiscal.ver')
def jurisdicciones(request):
    """Listado de jurisdicciones COMARB."""
    items = Jurisdiccion.objects.all()
    return render(request, 'fiscal/jurisdicciones.html', {'jurisdicciones': items})


# ═══════════════════════════════════════════════════════════════
# Facturar Pedido (acción desde pedido_detail)
# ═══════════════════════════════════════════════════════════════

@login_required
@permiso_required('fiscal.facturar')
@require_POST
def facturar_pedido_view(request, pedido_pk):
    """
    Emite un comprobante fiscal para un pedido.
    Recibe los datos del receptor por POST.
    """
    from ventas.models import Pedido
    from fiscal.services.facturacion import facturar_pedido

    pedido = get_object_or_404(Pedido, pk=pedido_pk)

    # Verificar que no tenga ya comprobante
    try:
        if pedido.comprobante_fiscal:
            messages.warning(request, f'El pedido #{pedido.pk} ya tiene comprobante fiscal.')
            return redirect('ventas:pedido_detail', pk=pedido.pk)
    except ComprobanteVenta.DoesNotExist:
        pass

    condicion_iva = request.POST.get('condicion_iva_receptor', 'CF')
    nro_doc = request.POST.get('nro_doc_receptor', '0').strip()
    razon_social = request.POST.get('razon_social_receptor', 'Consumidor Final').strip()

    # Alícuota
    alicuota_str = request.POST.get('alicuota_iva', '21.00')
    try:
        alicuota = Decimal(alicuota_str)
    except Exception:
        alicuota = Decimal('21.00')

    # Jurisdicción (opcional)
    jurisdiccion = None
    juris_pk = request.POST.get('jurisdiccion', '')
    if juris_pk:
        try:
            jurisdiccion = Jurisdiccion.objects.get(pk=int(juris_pk))
        except (Jurisdiccion.DoesNotExist, ValueError):
            pass

    try:
        comprobante = facturar_pedido(
            pedido=pedido,
            user=request.user,
            condicion_iva_receptor=condicion_iva,
            nro_doc_receptor=nro_doc,
            razon_social_receptor=razon_social,
            alicuota_pct=alicuota,
            jurisdiccion=jurisdiccion,
        )

        if comprobante.esta_aprobado:
            messages.success(
                request,
                f'Comprobante {comprobante} emitido. CAE: {comprobante.cae}'
            )
        else:
            messages.error(
                request,
                f'Comprobante {comprobante} rechazado por ARCA. '
                f'Obs: {comprobante.obs_arca}'
            )

    except ValueError as e:
        messages.error(request, str(e))
    except Exception as e:
        logger.exception(f'Error al facturar pedido #{pedido.pk}')
        messages.error(request, f'Error al comunicarse con ARCA: {e}')

    return redirect('ventas:pedido_detail', pk=pedido.pk)


@login_required
@permiso_required('fiscal.facturar')
def facturar_pedido_form(request, pedido_pk):
    """
    Muestra el formulario de facturación para un pedido.
    """
    from ventas.models import Pedido
    pedido = get_object_or_404(
        Pedido.objects.select_related('canal', 'estado_logistico', 'cliente'),
        pk=pedido_pk,
    )

    # Verificar si ya tiene comprobante
    comprobante_existente = None
    try:
        comprobante_existente = pedido.comprobante_fiscal
    except ComprobanteVenta.DoesNotExist:
        pass

    config = ConfiguracionFiscal.get()
    jurisdicciones_activas = Jurisdiccion.objects.filter(activa=True)
    alicuotas_list = AlicuotaIVA.objects.filter(vigente=True)

    # Pre-llenar datos del receptor desde el cliente
    cliente = pedido.cliente
    razon_social_default = 'Consumidor Final'
    nro_doc_default = '0'
    condicion_iva_default = 'CF'

    if cliente:
        razon_social_default = cliente.nombre or 'Consumidor Final'
        # Podríamos buscar el CUIT del cliente si existiese el campo, pero por ahora lo dejamos en 0 si no hay.
    else:
        if pedido.nombre_comprador:
            razon_social_default = pedido.nombre_comprador
            
    if pedido.dni_cuit_cuil:
        # Limpiamos todo caracter que no sea dígito
        import re
        nro_limpio = re.sub(r'\D', '', pedido.dni_cuit_cuil)
        if nro_limpio:
            nro_doc_default = nro_limpio

    from fiscal.services.monotributo import obtener_datos_monotributo
    monotributo_data = obtener_datos_monotributo()

    return render(request, 'fiscal/facturar_pedido.html', {
        'pedido': pedido,
        'comprobante_existente': comprobante_existente,
        'config': config,
        'jurisdicciones': jurisdicciones_activas,
        'alicuotas': alicuotas_list,
        'razon_social_default': razon_social_default,
        'nro_doc_default': nro_doc_default,
        'condicion_iva_default': condicion_iva_default,
        'monotributo': monotributo_data,
    })


# ═══════════════════════════════════════════════════════════════
# Facturación Manual (sin pedido)
# ═══════════════════════════════════════════════════════════════

@login_required
@permiso_required('fiscal.facturar')
def facturar_manual_form(request):
    """Formulario para emitir un comprobante sin pedido asociado."""
    config = ConfiguracionFiscal.get()
    jurisdicciones_activas = Jurisdiccion.objects.filter(activa=True)
    alicuotas_list = AlicuotaIVA.objects.filter(vigente=True)
    from fiscal.services.monotributo import obtener_datos_monotributo
    monotributo_data = obtener_datos_monotributo()

    return render(request, 'fiscal/facturar_manual.html', {
        'config': config,
        'jurisdicciones': jurisdicciones_activas,
        'alicuotas': alicuotas_list,
        'monotributo': monotributo_data,
    })


@login_required
@permiso_required('fiscal.facturar')
@require_POST
def facturar_manual_emitir(request):
    """Emite un comprobante sin pedido asociado."""
    from fiscal.services.facturacion import facturar_manual, determinar_tipo_comprobante

    condicion_iva = request.POST.get('condicion_iva_receptor', 'CF')
    nro_doc = request.POST.get('nro_doc_receptor', '0').strip()
    razon_social = request.POST.get('razon_social_receptor', 'Consumidor Final').strip()

    tipo_cbte_str = request.POST.get('tipo_cbte', '')
    if tipo_cbte_str:
        tipo_cbte = int(tipo_cbte_str)
    else:
        tipo_cbte = determinar_tipo_comprobante(condicion_iva)

    alicuota_str = request.POST.get('alicuota_iva', '21.00')
    try:
        alicuota = Decimal(alicuota_str)
    except Exception:
        alicuota = Decimal('21.00')

    total_str = request.POST.get('total', '0')
    try:
        total = Decimal(total_str)
    except Exception:
        total = Decimal('0')

    jurisdiccion = None
    juris_pk = request.POST.get('jurisdiccion', '')
    if juris_pk:
        try:
            jurisdiccion = Jurisdiccion.objects.get(pk=int(juris_pk))
        except (Jurisdiccion.DoesNotExist, ValueError):
            pass

    try:
        comprobante = facturar_manual(
            user=request.user,
            tipo_cbte=tipo_cbte,
            condicion_iva_receptor=condicion_iva,
            nro_doc_receptor=nro_doc,
            razon_social_receptor=razon_social,
            total=total,
            alicuota_pct=alicuota,
            jurisdiccion=jurisdiccion,
        )

        if comprobante.esta_aprobado:
            messages.success(
                request,
                f'Comprobante {comprobante} emitido. CAE: {comprobante.cae}'
            )
        else:
            messages.error(
                request,
                f'Comprobante {comprobante} rechazado por ARCA. '
                f'Obs: {comprobante.obs_arca}'
            )
    except ValueError as e:
        messages.error(request, str(e))
    except Exception as e:
        logger.exception('Error al facturar manualmente')
        messages.error(request, f'Error al comunicarse con ARCA: {e}')

    return redirect('fiscal:comprobantes_venta')


# ═══════════════════════════════════════════════════════════════
# Nota de Crédito
# ═══════════════════════════════════════════════════════════════

@login_required
@permiso_required('fiscal.facturar')
def nota_credito_form(request, pk):
    """Formulario para emitir NC contra un comprobante de venta."""
    comprobante = get_object_or_404(ComprobanteVenta, pk=pk)

    if not comprobante.esta_aprobado:
        messages.error(request, 'Solo se pueden emitir NC contra comprobantes aprobados.')
        return redirect('fiscal:comprobantes_venta')

    if comprobante.anulado:
        messages.error(request, 'El comprobante ya está anulado.')
        return redirect('fiscal:comprobantes_venta')

    return render(request, 'fiscal/nota_credito.html', {
        'comprobante': comprobante,
    })


@login_required
@permiso_required('fiscal.facturar')
@require_POST
def nota_credito_emitir(request, pk):
    """Emite la NC contra un comprobante de venta."""
    from fiscal.services.facturacion import emitir_nota_credito

    comprobante = get_object_or_404(ComprobanteVenta, pk=pk)

    monto_str = request.POST.get('monto', '').strip()
    es_total = request.POST.get('tipo_nc') == 'total'
    motivo = request.POST.get('motivo', '').strip()

    monto = None
    if not es_total and monto_str:
        try:
            monto = Decimal(monto_str)
        except Exception:
            messages.error(request, 'Monto inválido.')
            return redirect('fiscal:nota_credito_form', pk=pk)

    try:
        nc = emitir_nota_credito(
            comprobante_original=comprobante,
            user=request.user,
            monto=monto,
            motivo=motivo,
        )
        if nc.esta_aprobado:
            messages.success(request, f'Nota de Crédito {nc} emitida. CAE: {nc.cae}')
        else:
            messages.error(request, f'NC {nc} rechazada por ARCA. Obs: {nc.obs_arca}')
    except ValueError as e:
        messages.error(request, str(e))
    except Exception as e:
        logger.exception(f'Error al emitir NC contra comprobante #{pk}')
        messages.error(request, f'Error: {e}')

    return redirect('fiscal:comprobantes_venta')


# ═══════════════════════════════════════════════════════════════
# Libro IVA Digital (Fase 2)
# ═══════════════════════════════════════════════════════════════

@login_required
@permiso_required('fiscal.libros')
def libro_iva(request):
    """
    Vista del Libro IVA Digital — preview y descarga.
    GET: muestra preview del período seleccionado.
    GET ?download=1: descarga ZIP.
    Monotributo no genera Libro IVA.
    """
    from fiscal.exports.libro_iva import preview_libro_iva, generar_libro_iva_zip

    config = ConfiguracionFiscal.get()
    if config.es_monotributo:
        messages.info(
            request,
            'El Libro IVA Digital no aplica para Monotributo. '
            'Solo Responsables Inscriptos deben presentarlo.',
        )
        return render(request, 'fiscal/libro_iva.html', {
            'periodo': '',
            'preview': None,
            'es_monotributo': True,
        })

    # Período por defecto: mes anterior
    hoy = timezone.now().date()
    if hoy.month == 1:
        default_periodo = f'{hoy.year - 1}-12'
    else:
        default_periodo = f'{hoy.year}-{hoy.month - 1:02d}'

    periodo = request.GET.get('periodo', default_periodo)

    # Validar formato
    try:
        anio = int(periodo[:4])
        mes = int(periodo[5:])
        assert 1 <= mes <= 12 and 2020 <= anio <= 2099
    except (ValueError, IndexError, AssertionError):
        periodo = default_periodo

    # Descarga ZIP
    if request.GET.get('download') == '1':
        from django.http import HttpResponse
        zip_bytes = generar_libro_iva_zip(periodo)
        response = HttpResponse(zip_bytes, content_type='application/zip')
        response['Content-Disposition'] = (
            f'attachment; filename="libro_iva_{periodo.replace("-", "_")}.zip"'
        )
        return response

    # Preview
    preview = preview_libro_iva(periodo)

    return render(request, 'fiscal/libro_iva.html', {
        'periodo': periodo,
        'preview': preview,
    })


# ═══════════════════════════════════════════════════════════════
# SIFERE / Convenio Multilateral (Fase 3)
# ═══════════════════════════════════════════════════════════════

@login_required
@permiso_required('fiscal.libros')
def sifere(request):
    """
    Vista de prorrateo IIBB y exportación SIFERE.
    GET: muestra prorrateo del período.
    GET ?download=sifere: descarga TXT.
    """
    from fiscal.exports.sifere import calcular_prorrateo_iibb, generar_sifere

    hoy = timezone.now().date()
    if hoy.month == 1:
        default_periodo = f'{hoy.year - 1}-12'
    else:
        default_periodo = f'{hoy.year}-{hoy.month - 1:02d}'

    periodo = request.GET.get('periodo', default_periodo)

    try:
        anio = int(periodo[:4])
        mes = int(periodo[5:])
        assert 1 <= mes <= 12 and 2020 <= anio <= 2099
    except (ValueError, IndexError, AssertionError):
        periodo = default_periodo

    # Descarga SIFERE TXT
    if request.GET.get('download') == 'sifere':
        from django.http import HttpResponse
        txt = generar_sifere(periodo)
        response = HttpResponse(txt, content_type='text/plain; charset=utf-8')
        response['Content-Disposition'] = (
            f'attachment; filename="sifere_{periodo.replace("-", "_")}.txt"'
        )
        return response

    # Calcular prorrateo
    prorrateo = calcular_prorrateo_iibb(periodo)

    return render(request, 'fiscal/sifere.html', {
        'periodo': periodo,
        'prorrateo': prorrateo,
    })


# ═══════════════════════════════════════════════════════════════
# Importación de Retenciones (Fase 4)
# ═══════════════════════════════════════════════════════════════

@login_required
@permiso_required('fiscal.importar')
def importar_retenciones(request):
    """
    Vista de importación de retenciones desde CSV.
    GET: muestra formulario de upload.
    POST: procesa archivo.
    """
    resultado = None

    if request.method == 'POST':
        archivo = request.FILES.get('archivo')
        tipo = request.POST.get('tipo_archivo', 'mis_retenciones')

        if not archivo:
            messages.error(request, 'Seleccioná un archivo para importar.')
        else:
            try:
                if tipo == 'sircreb':
                    from fiscal.importers.sircreb import importar_sircreb
                    resultado = importar_sircreb(archivo)
                    origen_label = 'SIRCREB'
                else:
                    from fiscal.importers.mis_retenciones import importar_mis_retenciones
                    resultado = importar_mis_retenciones(archivo)
                    origen_label = 'Mis Retenciones'

                if resultado['nuevas'] > 0:
                    messages.success(
                        request,
                        f'{origen_label}: {resultado["nuevas"]} retenciones importadas '
                        f'(${resultado["total_monto"]:.2f}). '
                        f'{resultado["duplicadas"]} duplicadas omitidas.'
                    )
                elif resultado['duplicadas'] > 0:
                    messages.info(
                        request,
                        f'{origen_label}: todas las retenciones ya estaban cargadas '
                        f'({resultado["duplicadas"]} duplicadas).'
                    )

                if resultado['errores'] > 0:
                    messages.warning(
                        request,
                        f'{resultado["errores"]} filas con errores.'
                    )

            except Exception as e:
                logger.exception('Error al importar retenciones')
                messages.error(request, f'Error al procesar archivo: {e}')

    return render(request, 'fiscal/importar_retenciones.html', {
        'resultado': resultado,
    })


# ═══════════════════════════════════════════════════════════════
# Calendario Fiscal
# ═══════════════════════════════════════════════════════════════

@login_required
@permiso_required('fiscal.ver')
def calendario_fiscal(request):
    """Vista de calendario de vencimientos fiscales."""
    from fiscal.services.vencimientos import proximos_vencimientos, _ultimo_digito_cuit

    meses = int(request.GET.get('meses', 4))
    meses = max(2, min(meses, 12))

    config = ConfiguracionFiscal.get()
    vencimientos = proximos_vencimientos(meses=meses)

    # Agregar mes_grupo para template regroup
    MESES_NOMBRES = [
        '', 'Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio',
        'Julio', 'Agosto', 'Septiembre', 'Octubre', 'Noviembre', 'Diciembre',
    ]
    for v in vencimientos:
        f = v['fecha_vto']
        v['mes_grupo'] = f'{MESES_NOMBRES[f.month]} {f.year}'

    count_vencidos = sum(1 for v in vencimientos if v['estado'] == 'vencido')
    count_proximos = sum(1 for v in vencimientos if v['estado'] == 'proximo')
    count_pendientes = sum(1 for v in vencimientos if v['estado'] == 'pendiente')

    return render(request, 'fiscal/calendario.html', {
        'vencimientos': vencimientos,
        'config': config,
        'meses': meses,
        'meses_prev': max(2, meses - 1),
        'meses_next': min(12, meses + 1),
        'ultimo_digito': _ultimo_digito_cuit(config.cuit),
        'count_vencidos': count_vencidos,
        'count_proximos': count_proximos,
        'count_pendientes': count_pendientes,
    })


# ═══════════════════════════════════════════════════════════════
# Dashboard Fiscal (Fase 5)
# ═══════════════════════════════════════════════════════════════

@login_required
@permiso_required('fiscal.ver')
def dashboard(request):
    """
    Dashboard central de control fiscal.
    Muestra posición IVA, IIBB, retenciones pendientes y alertas.
    """
    from django.db.models import Count

    hoy = timezone.now().date()
    # Período actual (mes en curso)
    periodo_actual = f'{hoy.year}-{hoy.month:02d}'
    # Período anterior (para DDJJ)
    if hoy.month == 1:
        periodo_anterior = f'{hoy.year - 1}-12'
    else:
        periodo_anterior = f'{hoy.year}-{hoy.month - 1:02d}'

    config = ConfiguracionFiscal.get()

    # ── Posición IVA del período anterior ──
    from fiscal.exports.libro_iva import preview_libro_iva
    iva_preview = preview_libro_iva(periodo_anterior)

    # Retenciones IVA sufridas en el período
    anio_ant = int(periodo_anterior[:4])
    mes_ant = int(periodo_anterior[5:])
    retenciones_iva = RetencionSufrida.objects.filter(
        tipo_impuesto='IVA',
        fecha__year=anio_ant,
        fecha__month=mes_ant,
    ).aggregate(total=Sum('monto'))['total'] or Decimal('0')

    saldo_iva = iva_preview['saldo_iva'] - retenciones_iva

    # ── IIBB por jurisdicción ──
    from fiscal.exports.sifere import calcular_prorrateo_iibb
    iibb_data = calcular_prorrateo_iibb(periodo_anterior)

    # ── Retenciones sin conciliar ──
    retenciones_pendientes = RetencionSufrida.objects.filter(
        aplicada_ddjj=False,
    ).aggregate(
        cantidad=Count('id'),
        total=Sum('monto'),
    )

    # ── Facturación del mes actual ──
    facturacion_mes = ComprobanteVenta.objects.filter(
        fecha_emision__year=hoy.year,
        fecha_emision__month=hoy.month,
        resultado='A',
        anulado=False,
    ).aggregate(
        cantidad=Count('id'),
        total=Sum('total'),
    )

    # ── Vencimientos próximos ──
    from fiscal.services.vencimientos import proximos_vencimientos
    vencimientos = proximos_vencimientos(meses=2)

    # ── Resumen conciliación ──
    from fiscal.services.conciliacion import resumen_conciliacion
    conciliacion = resumen_conciliacion()

    # ── Alertas ──
    alertas = []

    # Factura sin CAE (más de 24hs)
    from datetime import timedelta
    facturas_sin_cae = ComprobanteVenta.objects.filter(
        Q(cae='') | Q(cae__isnull=True),
        resultado='P',
        created_at__lt=timezone.now() - timedelta(hours=24),
    ).count()
    if facturas_sin_cae > 0:
        alertas.append({
            'tipo': 'danger',
            'icono': 'fas fa-exclamation-triangle',
            'mensaje': f'{facturas_sin_cae} comprobante(s) sin CAE hace más de 24hs.',
        })

    # Retenciones sin conciliar
    cant_pend = retenciones_pendientes['cantidad'] or 0
    if cant_pend > 10:
        alertas.append({
            'tipo': 'warning',
            'icono': 'fas fa-hand-holding-dollar',
            'mensaje': f'{cant_pend} retenciones sufridas sin aplicar en DDJJ.',
        })

    # Alerta Monotributo
    if config.es_monotributo:
        from fiscal.models import TopeMonotributo
        tope = TopeMonotributo.objects.filter(
            categoria=config.categoria_monotributo,
            vigente_hasta__isnull=True,
        ).first()
        if tope:
            from datetime import date
            inicio_12m = date(hoy.year - 1, hoy.month, 1)
            facturado_12m = ComprobanteVenta.objects.filter(
                fecha_emision__gte=inicio_12m,
                resultado='A',
                anulado=False,
            ).aggregate(total=Sum('total'))['total'] or Decimal('0')
            porcentaje_tope = (
                (facturado_12m / tope.tope_anual_bienes * 100).quantize(Decimal('0.1'))
                if tope.tope_anual_bienes > 0 else Decimal('0')
            )
            if porcentaje_tope >= 80:
                alertas.append({
                    'tipo': 'danger',
                    'icono': 'fas fa-chart-line',
                    'mensaje': (
                        f'Facturación 12 meses: ${facturado_12m:,.2f} '
                        f'({porcentaje_tope}% del tope Cat. {config.categoria_monotributo}). '
                        f'¡Riesgo de exclusión!'
                    ),
                })

    # Ventas sin jurisdicción asignada
    sin_juris = ComprobanteVenta.objects.filter(
        jurisdiccion__isnull=True,
        resultado='A',
        anulado=False,
        fecha_emision__year=anio_ant,
        fecha_emision__month=mes_ant,
    ).count()
    if sin_juris > 0:
        alertas.append({
            'tipo': 'info',
            'icono': 'fas fa-map-marker-alt',
            'mensaje': f'{sin_juris} comprobante(s) del período sin jurisdicción asignada.',
        })

    # Vencimientos próximos (menos de 5 días)
    for v in vencimientos:
        if v['estado'] == 'vencido':
            alertas.insert(0, {
                'tipo': 'danger',
                'icono': 'fas fa-calendar-xmark',
                'mensaje': (
                    f'VENCIDO: {v["nombre"]} – período {v["periodo_fiscal"]} '
                    f'venció el {v["fecha_vto"].strftime("%d/%m/%Y")} '
                    f'({abs(v["dias_restantes"])} día(s) atrás).'
                ),
            })
        elif v['estado'] == 'proximo':
            alertas.append({
                'tipo': 'warning',
                'icono': 'fas fa-calendar-days',
                'mensaje': (
                    f'{v["nombre"]} – período {v["periodo_fiscal"]} '
                    f'vence el {v["fecha_vto"].strftime("%d/%m/%Y")} '
                    f'(en {v["dias_restantes"]} día(s)).'
                ),
            })

    from fiscal.services.monotributo import obtener_datos_monotributo
    monotributo = obtener_datos_monotributo()

    return render(request, 'fiscal/dashboard.html', {
        'config': config,
        'periodo_actual': periodo_actual,
        'periodo_anterior': periodo_anterior,
        'iva_preview': iva_preview,
        'retenciones_iva': retenciones_iva,
        'saldo_iva': saldo_iva,
        'iibb_data': iibb_data,
        'retenciones_pendientes': retenciones_pendientes,
        'facturacion_mes': facturacion_mes,
        'alertas': alertas,
        'vencimientos': vencimientos,
        'conciliacion': conciliacion,
        'monotributo': monotributo,
    })


# ═══════════════════════════════════════════════════════════════
# Conciliación automática (Fase 4)
# ═══════════════════════════════════════════════════════════════

@login_required
@permiso_required('fiscal.importar')
@require_POST
def conciliar_retenciones_view(request):
    """Ejecuta la conciliación automática de retenciones."""
    from fiscal.services.conciliacion import conciliar_retenciones

    periodo = request.POST.get('periodo', '')
    resultado = conciliar_retenciones(periodo or None)

    if resultado['conciliadas'] > 0:
        messages.success(
            request,
            f'Conciliación: {resultado["conciliadas"]} retenciones vinculadas '
            f'con comprobantes de compra.'
        )
    else:
        messages.info(request, 'No se encontraron nuevas coincidencias para conciliar.')

    if resultado['sin_match'] > 0:
        messages.warning(
            request,
            f'{resultado["sin_match"]} retenciones sin comprobante de compra asociado.'
        )

    return redirect('fiscal:dashboard')


@login_required
@permiso_required('fiscal.importar')
@require_POST
def marcar_aplicadas_view(request):
    """Marca retenciones de un período como aplicadas en DDJJ."""
    from fiscal.services.conciliacion import marcar_aplicadas_ddjj

    periodo = request.POST.get('periodo', '')
    tipo = request.POST.get('tipo_impuesto', '')

    if not periodo:
        messages.error(request, 'Debe especificar un período.')
        return redirect('fiscal:dashboard')

    count = marcar_aplicadas_ddjj(periodo, tipo or None)

    if count > 0:
        messages.success(request, f'{count} retenciones marcadas como aplicadas en DDJJ {periodo}.')
    else:
        messages.info(request, f'No hay retenciones pendientes para el período {periodo}.')

    return redirect('fiscal:dashboard')


# ═══════════════════════════════════════════════════════════════
# Escalas y Topes de Monotributo (Fase 6)
# ═══════════════════════════════════════════════════════════════

@login_required
@permiso_required('fiscal.ver')
def topes_monotributo(request):
    """Muestra y permite actualizar las escalas y topes vigentes del Monotributo."""
    from fiscal.models import TopeMonotributo
    from fiscal.services.monotributo import obtener_datos_monotributo

    if request.method == 'POST' and request.user.has_perm('fiscal.configurar'):
        categoria = request.POST.get('categoria', '').upper().strip()
        tope_bienes = request.POST.get('tope_anual_bienes', '0')
        tope_servicios = request.POST.get('tope_anual_servicios', '0')
        impuesto = request.POST.get('impuesto_integrado', '0')
        sipa = request.POST.get('aportes_sipa', '0')
        obra_social = request.POST.get('aportes_obra_social', '0')
        fecha_str = request.POST.get('vigente_desde', '')

        try:
            vigente_desde = parse_date(fecha_str) or timezone.now().date()
            TopeMonotributo.objects.update_or_create(
                categoria=categoria,
                vigente_desde=vigente_desde,
                defaults={
                    'tope_anual_bienes': Decimal(tope_bienes),
                    'tope_anual_servicios': Decimal(tope_servicios),
                    'impuesto_integrado': Decimal(impuesto),
                    'aportes_sipa': Decimal(sipa),
                    'aportes_obra_social': Decimal(obra_social),
                    'total_cuota_bienes': Decimal(impuesto) + Decimal(sipa) + Decimal(obra_social),
                    'total_cuota_servicios': Decimal(impuesto) + Decimal(sipa) + Decimal(obra_social),
                }
            )
            messages.success(request, f'Escala Categoría {categoria} actualizada correctamente.')
        except Exception as e:
            messages.error(request, f'Error al guardar la escala: {e}')

        return redirect('fiscal:topes_monotributo')

    topes = TopeMonotributo.objects.all().order_by('-vigente_desde', 'categoria')
    monotributo_data = obtener_datos_monotributo()

    return render(request, 'fiscal/topes_monotributo.html', {
        'topes': topes,
        'monotributo_data': monotributo_data,
    })

