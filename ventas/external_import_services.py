"""Importación de pedidos desde WooCommerce / Mercado Libre hacia Pedido local."""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Any

from django.core.cache import cache
from django.db import transaction
from django.db.models import Count
from django.utils import timezone

from auditoria.utils import audit_crear
from produccion.models import Modelo, UnidadFisica, DepositoMovimiento, q_stock_disponible_local
from ventas.models import (
    Pedido,
    DetallePedido,
    CanalVenta,
    EstadoPedido,
    MetodoPago,
    PedidoExternoVinculo,
    MovimientoEnvio,
    ModeloMercadoLibre,
)
from ventas.pedido_deposito_sync import sincronizar_deposito_unidades_stock_pedido


# ── Argentina CP → Provincia matching ─────────────────────────
_CP_PROVINCE_MAP: list[tuple[int, int, str, str]] = [
    (1000, 1499, 'CABA', 'Ciudad Autónoma de Buenos Aires'),
    (1600, 1899, 'B', 'Buenos Aires'),
    (2700, 2999, 'B', 'Buenos Aires'),
    (6000, 8599, 'B', 'Buenos Aires'),
    (4700, 5399, 'K', 'Catamarca'),
    (3500, 3799, 'H', 'Chaco'),
    (9100, 9399, 'U', 'Chubut'),
    (5000, 6299, 'X', 'Córdoba'),
    (3400, 3499, 'W', 'Corrientes'),
    (2800, 3299, 'E', 'Entre Ríos'),
    (3600, 3699, 'P', 'Formosa'),
    (4600, 4699, 'Y', 'Jujuy'),
    (6300, 6599, 'L', 'La Pampa'),
    (5300, 5399, 'F', 'La Rioja'),
    (5500, 5699, 'M', 'Mendoza'),
    (3300, 3399, 'N', 'Misiones'),
    (8300, 8399, 'Q', 'Neuquén'),
    (8300, 8599, 'R', 'Río Negro'),
    (4400, 4599, 'A', 'Salta'),
    (5400, 5499, 'J', 'San Juan'),
    (5700, 5899, 'D', 'San Luis'),
    (9000, 9499, 'Z', 'Santa Cruz'),
    (2000, 3599, 'S', 'Santa Fe'),
    (4200, 4399, 'G', 'Santiago del Estero'),
    (9410, 9420, 'V', 'Tierra del Fuego'),
    (4000, 4199, 'T', 'Tucumán'),
]


def _extract_cp(raw: str) -> int | None:
    """Extrae el código postal numérico. Soportes: '1460', 'C1024CWN' → 1024."""
    if not raw:
        return None
    nums = re.findall(r'\d{3,5}', raw)
    return int(nums[0]) if nums else None


def _cp_to_province(cp: int) -> tuple[str, str] | None:
    """Retorna (letra_provincia, nombre_provincia) para un CP argentino."""
    for lo, hi, letra, nombre in _CP_PROVINCE_MAP:
        if lo <= cp <= hi:
            return letra, nombre
    return None


def _decimal(val: Any) -> Decimal:
    if val is None or val == '':
        return Decimal('0')
    try:
        return Decimal(str(val))
    except (InvalidOperation, ValueError):
        return Decimal('0')


def _build_woo_order_notes(order: dict) -> str:
    """Construye string de notas con el detalle completo del pedido original de WooCommerce."""
    oid = str(order.get('id', ''))
    lines = [f'Importado desde WooCommerce · #{oid}', '']
    line_items = order.get('line_items') or []
    if line_items:
        lines.append('Pedido original:')
        for line in line_items:
            name = (line.get('name') or '—').strip()
            qty = int(line.get('quantity') or 1)
            total = line.get('total', '0')
            try:
                price = Decimal(str(total))
                # Formato argentino: separador de miles '.' y decimal ','
                price_str = f'${price:,.2f}'
                # Convertir "1,234.56" → "1.234,56"
                parts = price_str.replace('$', '').split('.')
                int_part = parts[0].replace(',', '.')
                dec_part = parts[1] if len(parts) > 1 else '00'
                price_str = f'${int_part},{dec_part}'
            except (InvalidOperation, ValueError):
                price_str = f'${total}'
            sku = (line.get('sku') or '').strip()
            sku_part = f' [SKU: {sku}]' if sku else ''
            lines.append(f'- {name}{sku_part}  ×{qty}  {price_str}')
    else:
        lines.append('Pedido original: (sin líneas)')
    return '\n'.join(lines)


def _normalize_talle(raw: str | None) -> str | None:
    """Normaliza un string de talle para asegurar coincidencia con TALLES_STANDARD de Modelo."""
    if not raw:
        return None
    val = str(raw).strip().upper().replace(" ", "")
    # Mapeos de sinónimos habituales
    synonyms = {
        'EXTRACHICO': 'XS',
        'EXTRA-CHICO': 'XS',
        'CHICO': 'S',
        'SMALL': 'S',
        'MEDIANO': 'M',
        'MEDIUM': 'M',
        'GRANDE': 'L',
        'LARGE': 'L',
        'EXTRAGRANDE': 'XL',
        'EXTRA-GRANDE': 'XL',
        'EXTRALARGE': 'XL',
        '2XL': 'XXL',
        'XX-LARGE': 'XXL',
        '3XL': 'XXXL',
        'XXX-LARGE': 'XXXL',
        'UNICO': 'UNI',
        'ÚNICO': 'UNI',
        'ONESIZE': 'UNI',
    }
    if val in synonyms:
        return synonyms[val]
    if val in Modelo.TALLES_STANDARD or val == 'UNI':
        return val
    return val


def _extract_woo_item_talle_color(line: dict) -> tuple[str | None, str | None]:
    """Extrae talle y color de los metadatos o nombre de la variación de un line item de WooCommerce."""
    talle = None
    color = None
    for meta in line.get('meta_data') or []:
        key = str(meta.get('key') or '').strip().lower()
        val = str(meta.get('value') or '').strip()
        if not val:
            continue
        if key in (
            'talle', 'pa_talle', 'size', 'pa_size', 'tamano', 'talla',
            'attribute_pa_talle', 'attribute_talle', 'attribute_pa_size', 'attribute_size'
        ):
            talle = _normalize_talle(val)
        elif key in ('color', 'pa_color', 'attribute_pa_color', 'attribute_color'):
            color = val

    # Si no vino en meta_data, intentar extraer del nombre del producto / variación (ej: "Rockbell - XS" o "Modelo - Negro - M")
    name = str(line.get('name') or '').strip()
    if not talle and ' - ' in name:
        parts = [p.strip() for p in name.split(' - ') if p.strip()]
        for part in reversed(parts):
            norm = _normalize_talle(part)
            if norm and (norm in Modelo.TALLES_STANDARD or norm == 'UNI'):
                talle = norm
                break

    return talle, color


def _extract_ml_item_talle_color(it: dict) -> tuple[str | None, str | None]:
    """Extrae talle y color de los atributos de variación de un item de Mercado Libre."""
    talle = None
    color = None
    for attr in it.get('variation_attributes') or []:
        attr_id = str(attr.get('id') or '').upper()
        attr_name = str(attr.get('name') or '').lower()
        val = str(attr.get('value_name') or '').strip()
        if not val:
            continue
        if attr_id == 'SIZE' or 'talle' in attr_name or 'tama' in attr_name or 'size' in attr_name:
            talle = _normalize_talle(val)
        elif attr_id == 'COLOR' or 'color' in attr_name:
            color = val

    # Si no vino en variation_attributes, intentar extraer del título
    if not talle:
        title = str(it.get('title') or '').strip()
        if ' - ' in title:
            parts = [p.strip() for p in title.split(' - ') if p.strip()]
            for part in reversed(parts):
                norm = _normalize_talle(part)
                if norm and (norm in Modelo.TALLES_STANDARD or norm == 'UNI'):
                    talle = norm
                    break
    return talle, color


def _match_modelo_mercadolibre(
    item_id: str,
    variation_id: str | None = None,
    title: str = '',
    talle: str | None = None,
    color: str | None = None,
) -> int | None:
    """Resuelve el modelo_pk óptimo para un item de Mercado Libre.
    
    1. Si existe vínculo exacto por ml_item_id y ml_variation_id, usa ese.
    2. Si sólo hay vínculo por ml_item_id (a nivel publicación):
       - Si el item no especifica talle o el modelo vinculado coincide en talle, usa ese modelo.
       - Si el item ML viene con un talle diferente (ej: pedido talle XXL pero la publicación está vinculada al modelo base XXS),
         busca un Modelo hermano (mismo nombre) con el talle (y opcionalmente color) solicitado.
    3. Si no hay vínculo en ModeloMercadoLibre, intenta buscar por nombre de Modelo contenido en el título de la publicación.
    """
    # 1. Búsqueda por variation_id específico
    if variation_id:
        link_var = ModeloMercadoLibre.objects.filter(
            ml_item_id=item_id, ml_variation_id=str(variation_id)
        ).select_related('modelo').first()
        if link_var:
            return link_var.modelo_id

    # 2. Búsqueda por item_id (vínculo general de la publicación)
    link = ModeloMercadoLibre.objects.filter(
        ml_item_id=item_id, ml_variation_id__isnull=True
    ).select_related('modelo').first()
    if not link:
        link = ModeloMercadoLibre.objects.filter(
            ml_item_id=item_id
        ).select_related('modelo').first()

    if link and link.modelo:
        # Si coincide el talle o no se indicó talle específico, usar el modelo vinculado
        if not talle or link.modelo.talle == talle:
            return link.modelo_id
        
        # El pedido trae un talle específico distinto al modelo vinculado
        qs = Modelo.objects.filter(is_deleted=False, nombre__iexact=link.modelo.nombre, talle=talle)
        if color:
            m_color = qs.filter(color__iexact=color).first()
            if m_color:
                return m_color.id
        m_talle = qs.first()
        if m_talle:
            return m_talle.id
        return link.modelo_id

    # 3. Fallback: buscar por coincidencia de nombre en el título de ML
    if title:
        title_clean = title.strip()
        candidate_names = (
            Modelo.objects.filter(is_deleted=False)
            .values_list('nombre', flat=True)
            .distinct()
        )
        # Ordenar de más largo a más corto para evitar falsos positivos
        sorted_names = sorted(candidate_names, key=len, reverse=True)
        for nombre in sorted_names:
            # Buscar nombre como palabra completa en el título
            pattern = rf'\b{re.escape(nombre)}\b'
            if re.search(pattern, title_clean, re.IGNORECASE):
                qs = Modelo.objects.filter(is_deleted=False, nombre__iexact=nombre)
                if talle:
                    qs_talle = qs.filter(talle=talle)
                    if color:
                        m_c = qs_talle.filter(color__iexact=color).first()
                        if m_c:
                            return m_c.id
                    m_t = qs_talle.first()
                    if m_t:
                        return m_t.id
                m_gen = qs.first()
                if m_gen:
                    return m_gen.id
                break

    return None



def woo_order_to_prefill(order: dict) -> dict:
    """Serializa un pedido Woo (JSON API) para venta rápida (session / JSON).

    Incluye datos enriquecidos de cada ítem (nombre, talle, color, stock)
    para que el JS de Venta Rápida pueda pre-seleccionar modelos en cascada.
    """
    billing = order.get('billing') or {}
    shipping = order.get('shipping') or {}
    first = (billing.get('first_name') or '').strip()
    last = (billing.get('last_name') or '').strip()
    nombre = (first + ' ' + last).strip() or (order.get('customer_note') or '').strip() or 'Cliente Woo'
    phone = (billing.get('phone') or '').strip()
    addr_parts = [
        (shipping.get('address_1') or billing.get('address_1') or '').strip(),
        (shipping.get('city') or billing.get('city') or '').strip(),
        (shipping.get('postcode') or billing.get('postcode') or '').strip(),
    ]
    direccion = ', '.join(p for p in addr_parts if p)
    localidad = (shipping.get('state') or billing.get('state') or '').strip()

    # Look for DNI in meta_data
    dni_cuit_cuil = ''
    for meta in order.get('meta_data') or []:
        k = (meta.get('key') or '').lower()
        if k in (
            '_billing_dni', '_billing_cuit', '_billing_cuil', 'billing_dni', 'billing_cuit', 'billing_cuil',
            '_billing_documento', 'billing_documento', '_billing_cuit_dni', 'billing_cuit_dni',
            '_billing_nro_doc', 'billing_nro_doc', '_billing_nro_documento', 'billing_nro_documento',
            '_billing_doc', 'billing_doc', '_billing_rut', 'billing_rut',
            '_billing_identification', 'billing_identification', '_billing_identification_number', 'billing_identification_number',
            '_billing_document', 'billing_document'
        ):
            dni_cuit_cuil = str(meta.get('value') or '').strip()
            break
    if not dni_cuit_cuil:
        dni_cuit_cuil = (billing.get('dni') or billing.get('cuit') or billing.get('dni_cuit_cuil') or '').strip()

    # ── Primera pasada: resolver modelo_pk para cada línea ──
    items_raw = []
    matched_pks = []
    for line in order.get('line_items') or []:
        sku = (line.get('sku') or '').strip()
        qty = int(line.get('quantity') or 1)
        total_line = _decimal(line.get('total'))
        try:
            precio_unit = (total_line / qty) if qty else total_line
        except Exception:
            precio_unit = _decimal(line.get('price'))
        product_id = line.get('product_id')
        variation_id = line.get('variation_id')
        talle, color = _extract_woo_item_talle_color(line)
        modelo_pk = None

        if sku:
            m = Modelo.objects.filter(is_deleted=False, woocommerce_sku=sku).first()
            if m:
                modelo_pk = m.pk

        if modelo_pk is None and product_id:
            qs = Modelo.objects.filter(is_deleted=False, woocommerce_product_id=int(product_id))
            if talle:
                m_talle = qs.filter(talle__iexact=talle)
                if color:
                    m_color = m_talle.filter(color__iexact=color).first()
                    if m_color:
                        m_talle = [m_color]
                m_match = m_talle.first() if hasattr(m_talle, 'first') else (m_talle[0] if m_talle else None)
                if m_match:
                    modelo_pk = m_match.pk
            if modelo_pk is None:
                m = qs.first()
                if m:
                    modelo_pk = m.pk

        items_raw.append({
            'sku': sku,
            'qty': qty,
            'precio_unit': precio_unit,
            'product_id': product_id,
            'variation_id': variation_id,
            'modelo_pk': modelo_pk,
        })
        if modelo_pk:
            matched_pks.append(modelo_pk)

    # ── Batch: obtener datos de modelos matcheados ──
    modelos_bulk = {}
    if matched_pks:
        modelos_bulk = Modelo.objects.in_bulk(matched_pks)

    # ── Batch: stock disponible para modelos matcheados ──
    stock_disponible = {}
    if matched_pks:
        stock_disponible = dict(
            UnidadFisica.objects.filter(q_stock_disponible_local())
            .filter(modelo_id__in=matched_pks)
            .values('modelo_id')
            .annotate(cnt=Count('id'))
            .values_list('modelo_id', 'cnt')
        )

    # ── Armar items finales con datos enriquecidos ──
    items = []
    for raw in items_raw:
        mpk = raw['modelo_pk']
        modelo_data = modelos_bulk.get(mpk) if mpk else None
        stock_cnt = stock_disponible.get(mpk, 0) if mpk else 0
        items.append({
            'modelo_pk': mpk,
            'sku': raw['sku'],
            'product_id': raw['product_id'],
            'variation_id': raw['variation_id'],
            'cantidad': raw['qty'],
            'precio': str(raw['precio_unit'].quantize(Decimal('0.01'))),
            'modelo_nombre': modelo_data.nombre if modelo_data else None,
            'modelo_talle': modelo_data.talle if modelo_data else None,
            'modelo_color': modelo_data.color if modelo_data else None,
            'modelo_genero': modelo_data.genero if modelo_data else None,
            'stock_disponible': stock_cnt,
        })

    return {
        'source': 'woocommerce',
        'external_id': str(order.get('id', '')),
        'nombre_cliente_rapido': nombre,
        'telefono_cliente': phone,
        'direccion_cliente': direccion,
        'localidad_cliente': localidad or (
            _cp_to_province(_extract_cp(
                (order.get('shipping') or {}).get('postcode') or (order.get('billing') or {}).get('postcode') or ''
            )) or ('', '')
        )[1],
        'dni_cuit_cuil': dni_cuit_cuil,
        'notas': _build_woo_order_notes(order),
        'requiere_envio': bool(direccion),
        'items': items,
    }


def _resolve_canal_web() -> CanalVenta:
    for c in CanalVenta.objects.all():
        if 'web' in c.nombre.lower() or 'woo' in c.nombre.lower():
            return c
    return CanalVenta.objects.order_by('pk').first()


def import_woocommerce_order(
    *,
    request,
    order: dict,
    dry_run: bool = False,
) -> tuple[Pedido | None, list[str]]:
    """
    Crea un Pedido local desde un JSON de pedido WooCommerce (REST v3).
    Devuelve (pedido, warnings). Si ya estaba importado, devuelve (pedido_existente, ['ya importado']).
    """
    oid = str(order.get('id', ''))
    if not oid:
        raise ValueError('Pedido Woo sin id.')

    existing = PedidoExternoVinculo.objects.filter(
        source=PedidoExternoVinculo.SOURCE_WOOCOMMERCE,
        external_id=oid,
    ).select_related('pedido').first()
    if existing:
        return existing.pedido, ['Este pedido WooCommerce ya fue importado.']

    items_data: list[dict] = []
    warnings: list[str] = []

    for line in order.get('line_items') or []:
        sku = (line.get('sku') or '').strip()
        qty = int(line.get('quantity') or 1)
        total_line = _decimal(line.get('total'))
        try:
            precio_unit = (total_line / qty) if qty else total_line
        except Exception:
            precio_unit = _decimal(line.get('price'))
        product_id = line.get('product_id')
        talle, color = _extract_woo_item_talle_color(line)

        modelo = None
        if sku:
            modelo = Modelo.objects.filter(is_deleted=False, woocommerce_sku=sku).first()
        if modelo is None and product_id:
            qs = Modelo.objects.filter(is_deleted=False, woocommerce_product_id=int(product_id))
            if talle:
                m_talle = qs.filter(talle__iexact=talle)
                if color:
                    m_color = m_talle.filter(color__iexact=color).first()
                    if m_color:
                        m_talle = [m_color]
                modelo = m_talle.first() if hasattr(m_talle, 'first') else (m_talle[0] if m_talle else None)
            if modelo is None:
                modelo = qs.first()
        if modelo is None:
            warnings.append(f'Sin modelo local para SKU={sku or "—"} product_id={product_id} (línea omitida).')
            continue
        items_data.append({
            'modelo_pk': modelo.pk,
            'precio': precio_unit,
            'cantidad': qty,
        })

    if not items_data:
        raise ValueError('No hay líneas importables: vinculá SKU o Woo Product ID en tus modelos.')

    canal = _resolve_canal_web()
    if not canal:
        raise ValueError('No hay ningún canal de venta configurado.')

    status_w = (order.get('status') or '').lower()
    if status_w in ('completed', 'processing'):
        estado, _ = EstadoPedido.objects.get_or_create(
            nombre='Finalizado',
            defaults={'color': '#22c55e', 'icono': 'fa-check-circle'},
        )
    else:
        estado, _ = EstadoPedido.objects.get_or_create(
            nombre='En Producción',
            defaults={'color': '#6366f1', 'icono': 'fa-industry'},
        )

    billing = order.get('billing') or {}
    shipping = order.get('shipping') or {}
    first = (billing.get('first_name') or '').strip()
    last = (billing.get('last_name') or '').strip()
    nombre_comprador = (first + ' ' + last).strip() or 'Cliente Woo'
    telefono = (billing.get('phone') or '').strip()
    addr = (shipping.get('address_1') or billing.get('address_1') or '').strip()
    city = (shipping.get('city') or billing.get('city') or '').strip()
    direccion = ', '.join(x for x in [addr, city] if x)
    localidad = (shipping.get('state') or billing.get('state') or '').strip()
    requiere_envio = bool(direccion)
    
    dni_cuit_cuil = ''
    for meta in order.get('meta_data') or []:
        k = (meta.get('key') or '').lower()
        if k in (
            '_billing_dni', '_billing_cuit', '_billing_cuil', 'billing_dni', 'billing_cuit', 'billing_cuil',
            '_billing_documento', 'billing_documento', '_billing_cuit_dni', 'billing_cuit_dni',
            '_billing_nro_doc', 'billing_nro_doc', '_billing_nro_documento', 'billing_nro_documento',
            '_billing_doc', 'billing_doc', '_billing_rut', 'billing_rut',
            '_billing_identification', 'billing_identification', '_billing_identification_number', 'billing_identification_number',
            '_billing_document', 'billing_document'
        ):
            dni_cuit_cuil = str(meta.get('value') or '').strip()
            break
    if not dni_cuit_cuil:
        dni_cuit_cuil = (billing.get('dni') or billing.get('cuit') or billing.get('dni_cuit_cuil') or '').strip()

    metodo_pago = MetodoPago.objects.filter(activo=True, nombre__icontains='tarjeta').first()
    if not metodo_pago:
        metodo_pago = MetodoPago.objects.filter(activo=True).first()

    modelo_pks = [i['modelo_pk'] for i in items_data]
    modelos_bulk = Modelo.objects.in_bulk(modelo_pks)
    stock_disponible = dict(
        UnidadFisica.objects.filter(q_stock_disponible_local())
        .filter(modelo_id__in=modelo_pks)
        .values('modelo_id')
        .annotate(cnt=Count('id'))
        .values_list('modelo_id', 'cnt')
    )

    for item in items_data:
        available = stock_disponible.get(item['modelo_pk'], 0)
        if available < item['cantidad']:
            m = modelos_bulk[item['modelo_pk']]
            raise ValueError(
                f'Stock insuficiente para {m}: pedido Woo pide {item["cantidad"]}, hay {available} en depósito local.'
            )

    if dry_run:
        return None, warnings

    moneda = 'USD' if (order.get('currency') or '').upper() == 'USD' else 'ARS'

    with transaction.atomic():
        pedido = Pedido.objects.create(
            canal=canal,
            estado_logistico=estado,
            cliente=None,
            nombre_comprador=nombre_comprador,
            metodo_pago=metodo_pago,
            moneda_pago=moneda,
            monto_sena=Decimal('0'),
            moneda_sena='ARS',
            telefono_envio=telefono,
            direccion_envio=direccion,
            localidad_envio=localidad,
            dni_cuit_cuil=dni_cuit_cuil,
            notas=f'Importado WooCommerce #{oid}',
            requiere_envio=requiere_envio,
            estado_envio='ENVIAR' if requiere_envio else '',
        )
        audit_crear(request, pedido)

        if requiere_envio:
            MovimientoEnvio.objects.create(
                pedido=pedido,
                estado='ENVIAR',
                registrado_por=request.user,
            )

        for item in items_data:
            item_modelo = modelos_bulk[item['modelo_pk']]
            for _ in range(item['cantidad']):
                unidad = item_modelo.unidades.filter(q_stock_disponible_local()).first()
                if not unidad:
                    raise ValueError(f'Sin unidad disponible de {item_modelo} al confirmar import.')
                DetallePedido.all_objects.filter(unidad_fisica=unidad).delete()
                detalle = DetallePedido.objects.create(
                    pedido=pedido,
                    unidad_fisica=unidad,
                    precio_final_cobrado=item['precio'],
                    estado_previo=unidad.estado_produccion,
                    metodo_pago=metodo_pago,
                    moneda_pago=moneda,
                )
                unidad.estado_produccion = 'VENDIDO'
                unidad.pedido = pedido
                unidad.fecha_vendido = timezone.now()
                if unidad.deposito_id:
                    DepositoMovimiento.objects.create(
                        deposito=unidad.deposito,
                        unidad_fisica=unidad,
                        tipo_movimiento='SALIDA',
                        usuario=request.user,
                        notas='Import WooCommerce',
                    )
                    unidad.deposito = None
                unidad.save()
                audit_crear(request, detalle)

        pedido.calcular_total()
        sincronizar_deposito_unidades_stock_pedido(pedido, request.user)

        PedidoExternoVinculo.objects.create(
            source=PedidoExternoVinculo.SOURCE_WOOCOMMERCE,
            external_id=oid,
            pedido=pedido,
        )
        cache.delete('woo_pending_count')

    return pedido, warnings


def _resolve_canal_mercadolibre() -> CanalVenta:
    for c in CanalVenta.objects.all():
        n = c.nombre.lower()
        if 'mercado' in n or n == 'ml' or 'meli' in n:
            return c
    return _resolve_canal_web()


def mercadolibre_order_to_prefill(order: dict) -> dict:
    """Serializa pedido ML para venta rápida."""
    oid = str(order.get('id', ''))
    buyer = order.get('buyer') or {}
    nickname = (buyer.get('nickname') or '').strip()
    first_name = (buyer.get('first_name') or '').strip()
    last_name = (buyer.get('last_name') or '').strip()
    real_name = f"{first_name} {last_name}".strip()
    nombre_cliente = real_name or nickname or 'Cliente ML'

    ident = (
        buyer.get('billing_info', {}).get('doc_number') or 
        buyer.get('billing_info', {}).get('billing_info', {}).get('doc_number') or 
        order.get('billing_info', {}).get('doc_number') or 
        order.get('billing_info', {}).get('billing_info', {}).get('doc_number') or 
        buyer.get('identification', {}).get('number') or 
        order.get('buyer', {}).get('identification', {}).get('number') or 
        ''
    )

    # ── Shipping address ──
    shipping = order.get('shipping') or {}
    receiver = shipping.get('receiver_address') or {}
    if receiver:
        street = (receiver.get('street_name') or '').strip()
        number = str(receiver.get('street_number', '') or '')
        direccion_envio = f'{street} {number}'.strip()
        city = (receiver.get('city', {}).get('name') if isinstance(receiver.get('city'), dict) else '') or ''
        state = (receiver.get('state', {}).get('name') if isinstance(receiver.get('state'), dict) else '') or ''
        localidad_envio = f'{city}, {state}'.strip(', ')
        zip_code = (receiver.get('zip_code') or '').strip()
        if zip_code:
            direccion_envio = f'{direccion_envio}, CP {zip_code}'.strip(', ')
        requiere_envio = True
        telefono_envio = (receiver.get('phone') or '').strip() or (buyer.get('phone', {}).get('number') if isinstance(buyer.get('phone'), dict) else '') or ''
    else:
        direccion_envio = ''
        localidad_envio = ''
        requiere_envio = False
        telefono_envio = ''

    items_raw = []
    matched_pks = []
    notes_parts = [f'Prefill Mercado Libre pedido {oid}']
    for row in order.get('order_items') or []:
        it = row.get('item') or {}
        item_id = str(it.get('id', '') or '')
        var_id = it.get('variation_id')
        qty = int(row.get('quantity') or 1)
        unit = _decimal(row.get('unit_price'))
        title = it.get('title') or 'Item ML'
        talle, color = _extract_ml_item_talle_color(it)
        
        modelo_pk = _match_modelo_mercadolibre(
            item_id=item_id,
            variation_id=str(var_id) if var_id else None,
            title=title,
            talle=talle,
            color=color,
        )
        
        items_raw.append({
            'modelo_pk': modelo_pk,
            'ml_item_id': item_id,
            'variation_id': var_id,
            'qty': qty,
            'unit_price': unit,
        })
        if modelo_pk:
            matched_pks.append(modelo_pk)
        
        # Obtener título y atributos de variación (como talle/color) para las notas
        var_info = ""
        var_attrs = it.get('variation_attributes') or []
        if var_attrs:
            attrs_str = ", ".join([f"{a.get('name')}: {a.get('value_name')}" for a in var_attrs if a.get('name') and a.get('value_name')])
            if attrs_str:
                var_info = f" ({attrs_str})"
        notes_parts.append(f"- {title}{var_info} x{qty}")

    # ── Batch: obtener datos de modelos matcheados ──
    modelos_bulk = {}
    if matched_pks:
        modelos_bulk = Modelo.objects.in_bulk(matched_pks)

    # ── Batch: stock disponible para modelos matcheados ──
    stock_disponible = {}
    if matched_pks:
        stock_disponible = dict(
            UnidadFisica.objects.filter(q_stock_disponible_local())
            .filter(modelo_id__in=matched_pks)
            .values('modelo_id')
            .annotate(cnt=Count('id'))
            .values_list('modelo_id', 'cnt')
        )

    # ── Armar items finales con datos enriquecidos ──
    items_out = []
    for raw in items_raw:
        mpk = raw['modelo_pk']
        modelo_data = modelos_bulk.get(mpk) if mpk else None
        stock_cnt = stock_disponible.get(mpk, 0) if mpk else 0
        items_out.append({
            'modelo_pk': mpk,
            'ml_item_id': raw['ml_item_id'],
            'variation_id': raw['variation_id'],
            'cantidad': raw['qty'],
            'precio': str(raw['unit_price'].quantize(Decimal('0.01'))),
            'modelo_nombre': modelo_data.nombre if modelo_data else None,
            'modelo_talle': modelo_data.talle if modelo_data else None,
            'modelo_color': modelo_data.color if modelo_data else None,
            'modelo_genero': modelo_data.genero if modelo_data else None,
            'stock_disponible': stock_cnt,
        })

    # ── Parse Billing Address for Notes ──
    billing_street = ''
    billing_number = ''
    billing_city = ''
    billing_state = ''
    billing_zip = ''
    
    billing_data = order.get('billing_info', {})
    if 'billing_info' in billing_data:
        billing_data = billing_data['billing_info']
    
    additional = billing_data.get('additional_info') or []
    for item in additional:
        t = (item.get('type') or '').upper()
        v = (item.get('value') or '').strip()
        if t == 'STREET_NAME':
            billing_street = v
        elif t == 'STREET_NUMBER':
            billing_number = v
        elif t == 'CITY_NAME':
            billing_city = v
        elif t == 'STATE_NAME':
            billing_state = v
        elif t == 'ZIP_CODE':
            billing_zip = v

    billing_parts = []
    if billing_street:
        if billing_number:
            billing_parts.append(f"{billing_street} {billing_number}")
        else:
            billing_parts.append(billing_street)
    if billing_city:
        billing_parts.append(billing_city)
    if billing_state:
        if billing_zip:
            billing_parts.append(f"{billing_state} (CP {billing_zip})")
        else:
            billing_parts.append(billing_state)
    
    if billing_parts:
        notes_parts.append(f"Dirección de Facturación (Fiscal): {', '.join(billing_parts)}")

    return {
        'source': 'mercadolibre',
        'external_id': oid,
        'nombre_cliente_rapido': nombre_cliente,
        'telefono_cliente': telefono_envio,
        'direccion_cliente': direccion_envio,
        'localidad_cliente': localidad_envio,
        'dni_cuit_cuil': str(ident),
        'notas': "\n".join(notes_parts),
        'requiere_envio': requiere_envio,
        'items': items_out,
    }


def import_mercadolibre_order(
    *,
    request,
    order: dict,
    dry_run: bool = False,
    allow_partial: bool = False,
) -> tuple[Pedido | None, list[str]]:
    oid = str(order.get('id', ''))
    if not oid:
        raise ValueError('Pedido ML sin id.')

    existing = PedidoExternoVinculo.objects.filter(
        source=PedidoExternoVinculo.SOURCE_MERCADOLIBRE,
        external_id=oid,
    ).select_related('pedido').first()
    if existing:
        return existing.pedido, ['Este pedido de Mercado Libre ya fue importado.']

    items_data: list[dict] = []
    warnings: list[str] = []

    for row in order.get('order_items') or []:
        it = row.get('item') or {}
        item_id = str(it.get('id', '') or '')
        var_id = it.get('variation_id')
        qty = int(row.get('quantity') or 1)
        unit = _decimal(row.get('unit_price'))
        title = it.get('title') or 'Item ML'
        talle, color = _extract_ml_item_talle_color(it)
        
        modelo_pk = _match_modelo_mercadolibre(
            item_id=item_id,
            variation_id=str(var_id) if var_id else None,
            title=title,
            talle=talle,
            color=color,
        )
        if not modelo_pk:
            msg = f'Sin vínculo ModeloMercadoLibre para item_id={item_id}'
            if allow_partial:
                warnings.append(msg)
                # Save as pending item for later review
                try:
                    from ventas.models import MLPendingItem
                    MLPendingItem.objects.get_or_create(
                        ml_order_id=oid,
                        ml_item_id=item_id,
                        defaults={
                            'ml_item_title': str(it.get('title', '') or ''),
                            'quantity': qty,
                            'unit_price': unit,
                        },
                    )
                except Exception:
                    pass  # Non-critical, just logging
                continue
            else:
                raise ValueError(msg)
        items_data.append({
            'modelo_pk': modelo_pk,
            'precio': unit,
            'cantidad': qty,
        })

    if not items_data:
        if not allow_partial:
            raise ValueError('No hay líneas importables: cargá vínculos en Publicaciones Mercado Libre.')
        else:
            raise ValueError(
                'No hay líneas importables: ningún ítem tiene vínculo ModeloMercadoLibre. '
                'Revisá las publicaciones en "Publicaciones Mercado Libre".'
            )

    canal = _resolve_canal_mercadolibre()
    if not canal:
        raise ValueError('No hay ningún canal de venta configurado.')

    status_ml = (order.get('status') or '').lower()
    if status_ml in ('paid', 'confirmed'):
        estado, _ = EstadoPedido.objects.get_or_create(
            nombre='Finalizado',
            defaults={'color': '#22c55e', 'icono': 'fa-check-circle'},
        )
    else:
        estado, _ = EstadoPedido.objects.get_or_create(
            nombre='En Producción',
            defaults={'color': '#6366f1', 'icono': 'fa-industry'},
        )

    buyer = order.get('buyer') or {}
    nombre_comprador = (buyer.get('nickname') or '').strip() or 'Cliente ML'
    dni_cuit_cuil = (
        buyer.get('billing_info', {}).get('doc_number') or 
        buyer.get('billing_info', {}).get('billing_info', {}).get('doc_number') or 
        order.get('billing_info', {}).get('doc_number') or 
        order.get('billing_info', {}).get('billing_info', {}).get('doc_number') or 
        buyer.get('identification', {}).get('number') or 
        order.get('buyer', {}).get('identification', {}).get('number') or 
        ''
    )

    # ── Shipping address from ML order ──
    shipping = order.get('shipping') or {}
    receiver = shipping.get('receiver_address') or {}
    if receiver:
        street = (receiver.get('street_name') or '').strip()
        number = str(receiver.get('street_number', '') or '')
        direccion_envio = f'{street} {number}'.strip()
        city = (receiver.get('city', {}).get('name') if isinstance(receiver.get('city'), dict) else '') or ''
        state = (receiver.get('state', {}).get('name') if isinstance(receiver.get('state'), dict) else '') or ''
        localidad_envio = f'{city}, {state}'.strip(', ')
        zip_code = (receiver.get('zip_code') or '').strip()
        if zip_code:
            direccion_envio = f'{direccion_envio}, CP {zip_code}'.strip(', ')
        requiere_envio = True
        telefono_envio = (receiver.get('phone') or '').strip() or (buyer.get('phone', {}).get('number') if isinstance(buyer.get('phone'), dict) else '') or ''
    else:
        direccion_envio = ''
        localidad_envio = ''
        requiere_envio = False
        telefono_envio = ''

    metodo_pago = MetodoPago.objects.filter(activo=True).first()

    modelo_pks = [i['modelo_pk'] for i in items_data]
    modelos_bulk = Modelo.objects.in_bulk(modelo_pks)
    stock_disponible = dict(
        UnidadFisica.objects.filter(q_stock_disponible_local())
        .filter(modelo_id__in=modelo_pks)
        .values('modelo_id')
        .annotate(cnt=Count('id'))
        .values_list('modelo_id', 'cnt')
    )

    for item in items_data:
        available = stock_disponible.get(item['modelo_pk'], 0)
        if available < item['cantidad']:
            m = modelos_bulk[item['modelo_pk']]
            msg = f'Stock insuficiente para {m}: ML pide {item["cantidad"]}, hay {available}.'
            if allow_partial:
                warnings.append(msg)
            else:
                raise ValueError(msg)

    if dry_run:
        return None, warnings

    with transaction.atomic():
        pedido = Pedido.objects.create(
            canal=canal,
            estado_logistico=estado,
            cliente=None,
            nombre_comprador=nombre_comprador,
            metodo_pago=metodo_pago,
            moneda_pago='ARS',
            monto_sena=Decimal('0'),
            moneda_sena='ARS',
            telefono_envio=telefono_envio[:50] if telefono_envio else '',
            direccion_envio=direccion_envio or '',
            localidad_envio=localidad_envio or '',
            dni_cuit_cuil=str(dni_cuit_cuil),
            notas=f'Importado Mercado Libre #{oid}',
            requiere_envio=requiere_envio,
            estado_envio='ENVIAR' if requiere_envio else '',
        )
        audit_crear(request, pedido)

        for item in items_data:
            item_modelo = modelos_bulk[item['modelo_pk']]
            qty_remaining = item['cantidad']
            while qty_remaining > 0:
                unidad = item_modelo.unidades.filter(q_stock_disponible_local()).first()
                if not unidad:
                    if allow_partial:
                        warnings.append(
                            f'Solo {item["cantidad"] - qty_remaining} de {item["cantidad"]} unidades '
                            f'disponibles para {item_modelo}. Las restantes quedan pendientes.'
                        )
                        break
                    else:
                        raise ValueError(f'Sin unidad disponible de {item_modelo}.')
                DetallePedido.all_objects.filter(unidad_fisica=unidad).delete()
                detalle = DetallePedido.objects.create(
                    pedido=pedido,
                    unidad_fisica=unidad,
                    precio_final_cobrado=item['precio'],
                    estado_previo=unidad.estado_produccion,
                    metodo_pago=metodo_pago,
                    moneda_pago='ARS',
                )
                unidad.estado_produccion = 'VENDIDO'
                unidad.pedido = pedido
                unidad.fecha_vendido = timezone.now()
                if unidad.deposito_id:
                    DepositoMovimiento.objects.create(
                        deposito=unidad.deposito,
                        unidad_fisica=unidad,
                        tipo_movimiento='SALIDA',
                        usuario=request.user,
                        notas='Import Mercado Libre',
                    )
                    unidad.deposito = None
                unidad.save()
                audit_crear(request, detalle)
                qty_remaining -= 1

        pedido.calcular_total()
        sincronizar_deposito_unidades_stock_pedido(pedido, request.user)

        # Verificar que al menos un item fue asignado antes de crear el vínculo
        if not pedido.items.exists():
            # No se asignó ningún ítem; limpiar el pedido huérfano
            pedido.delete()
            raise ValueError(
                'allow_partial=True pero ningún ítem pudo asignarse. '
                'Revisá stock disponible y vínculos ModeloMercadoLibre.'
            )

        PedidoExternoVinculo.objects.create(
            source=PedidoExternoVinculo.SOURCE_MERCADOLIBRE,
            external_id=oid,
            pedido=pedido,
        )

    return pedido, warnings
