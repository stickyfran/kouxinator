# Mejoras a la Importación de WooCommerce

## Resumen

Tres mejoras al flujo de importación WooCommerce:
1. **Acciones masivas** con checkboxes en la lista de órdenes (marcar como Finalizado)
2. **Matching no vinculante** mejorado — pre-selección inteligente en cascada al agregar items
3. **Notas automáticas** con detalle del pedido original de la web

---

## 1. Bulk Actions en Lista de Importación

### 1a. Filtrar órdenes ya importadas
**Archivo:** `ventas/import_views.py` — función `woocommerce_orders_list`

- Query `PedidoExternoVinculo.objects.filter(source='woocommerce')` para obtener todos los external_id ya importados
- Excluir esos IDs del `rows` list que se envía al template
- Agregar flag `show_imported` desde query param para toggle

### 1b. Vista de acción masiva
**Archivo:** `ventas/import_views.py` — nueva función `woocommerce_bulk_action`

```python
@login_required
@permiso_required('ventas.crear')
@require_POST
def woocommerce_bulk_action(request):
    order_ids = request.POST.getlist('order_ids')
    # Por cada order_id:
    #   1. Buscar PedidoExternoVinculo (saltar si ya existe)
    #   2. GET order desde WooCommerce API
    #   3. Crear Pedido mínimo (estado=Finalizado, sin items)
    #   4. Crear PedidoExternoVinculo
    # Todo dentro de transaction.atomic()
```

El Pedido mínimo incluye:
- `canal` = resuelto vía `_resolve_canal_web()`
- `estado_logistico` = "Finalizado"
- `nombre_comprador` = del billing del order
- `notas` = "Venta previa al sistema — WooCommerce #ID"
- `metodo_pago` = primer método activo
- `moneda_pago` = ARS/USD según order
- Sin items (`DetallePedido`)

### 1c. URL route
**Archivo:** `ventas/urls.py`

```python
path('importaciones/woocommerce/bulk/',
     import_views.woocommerce_bulk_action,
     name='woocommerce_bulk_action'),
```

### 1d. Template — checkboxes + bulk action bar
**Archivo:** `templates/ventas/importaciones_woocommerce.html`

Agregar:
- Columna `<th>` con checkbox "select all"
- `<input type="checkbox" name="order_ids" value="{{ o.id }}">` por fila
- Barra flotante de acciones masivas (visible cuando hay checkboxes seleccionados):
  - Botón "Marcar como Finalizado" — submit al endpoint bulk
  - Contador de seleccionados
- JS: toggle select-all, mostrar/ocultar barra, confirmación antes de submit

### 1e. Toggle "Mostrar ya importados"
**Archivo:** `templates/ventas/importaciones_woocommerce.html`

- Checkbox o link para mostrar/ocultar órdenes ya importadas
- Por defecto: ocultas (ya están procesadas)
- Útil para auditoría o re-importación

---

## 2. Matching No Vinculante Mejorado

### 2a. Datos enriquecidos en `woo_order_to_prefill()`
**Archivo:** `ventas/external_import_services.py`

Cada item del array `items` ahora incluye:
```python
{
    'modelo_pk': modelo_pk,        # ID del Modelo si hay match
    'sku': sku,
    'product_id': product_id,
    'variation_id': variation_id,
    'cantidad': qty,
    'precio': str(precio_unit),
    # NUEVOS:
    'modelo_nombre': modelo.nombre if modelo else None,
    'modelo_talle': modelo.talle if modelo else None,
    'modelo_color': modelo.color if modelo else None,
    'modelo_genero': modelo.genero if modelo else None,
    'stock_disponible': stock_count,  # int — cuántas unidades en stock local
}
```

Para calcular `stock_disponible` se hace un batch query (una sola consulta para todos los modelos matcheados) usando `q_stock_disponible_local()`.

### 2b. Pasar datos al JS de Venta Rápida
**Archivo:** `ventas/views.py` — `venta_rapida` (GET)

En el context, además de `prefill_reference_items` (usado en template Django), pasar `prefill_reference_items_json` como JSON seguro para el JS:

```python
prefill_reference_items_json = json.dumps([
    {
        'label': ...,
        'cantidad': ...,
        'precio': ...,
        'matched': bool,
        'modelo_pk': it.get('modelo_pk'),
        'modelo_nombre': it.get('modelo_nombre'),
        'modelo_talle': it.get('modelo_talle'),
        'modelo_color': it.get('modelo_color'),
        'modelo_genero': it.get('modelo_genero'),
        'stock_disponible': it.get('stock_disponible', 0),
    }
    for it in raw.get('items') or []
])
```

### 2c. Pre-selección inteligente en cascada
**Archivo:** `templates/ventas/venta_rapida.html` — JS

Cuando el usuario hace clic en "Otro modelo" para agregar una fila:
1. La nueva fila se crea normalmente con los cascade selects vacíos
2. Se verifica si hay `prefillReferenceItems` con items matcheados que tengan stock
3. Si hay coincidencias, se pre-selecciona el primer item matcheado con stock:
   - Se setea `modeloSelect` al valor `"nombre|genero"`
   - Se dispara `updateColores(idx)` → pre-selecciona el color
   - Se dispara `updateTalles(idx)` → pre-selecciona el talle
   - Se dispara `selectTalle(idx)` → setea el modelo_pk y precio
4. Si no hay stock pero sí match, igual se pre-selecciona (el usuario puede ajustar)
5. Cada item de referencia se "consume" una vez — si el usuario agrega múltiples filas, cada una toma el siguiente item pendiente

### 2d. Columna "Vinculado" → "En catálogo"
**Archivo:** `templates/ventas/venta_rapida.html`

- Header: `Vinculado` → `En catálogo`
- `matched=True` → badge verde "Sí"
- `matched=False` → badge ámbar "No"
- Sin cambios de comportamiento

---

## 3. Notas Automáticas con Detalle del Pedido Original

### 3a. Helper para formatear líneas del pedido
**Archivo:** `ventas/external_import_services.py`

```python
def _build_woo_order_notes(order: dict) -> str:
    """Construye string de notas con detalle del pedido original."""
    oid = order.get('id', '')
    lines = []
    lines.append(f"Importado desde WooCommerce · #{oid}")
    lines.append("")
    lines.append("Pedido original:")
    
    for line in order.get('line_items') or []:
        name = line.get('name', '')  # ej: "Ramona · L · Negro"
        qty = int(line.get('quantity') or 1)
        total = line.get('total', '0')
        # Formatear precio con separador de miles
        from decimal import Decimal
        price = Decimal(str(total))
        price_str = f"${price:,.2f}".replace(',', ' ').replace('.', ',').replace(' ', '.')
        lines.append(f"- {name}  ×{qty}  {price_str}")
    
    return '\n'.join(lines)
```

### 3b. Usar helper en `woo_order_to_prefill()`
**Archivo:** `ventas/external_import_services.py` línea 87

```python
# Antes:
'notas': f"Prefill WooCommerce pedido #{order.get('id')}",

# Después:
'notas': _build_woo_order_notes(order),
```

---

## Archivos Modificados

| # | Archivo | Cambios |
|---|---------|---------|
| 1 | `ventas/import_views.py` | `woocommerce_orders_list`: filtrar importados + `woocommerce_bulk_action`: nueva vista |
| 2 | `ventas/urls.py` | Nueva ruta `woocommerce_bulk_action` |
| 3 | `templates/ventas/importaciones_woocommerce.html` | Checkboxes, select-all, bulk action bar, toggle importados |
| 4 | `ventas/external_import_services.py` | `woo_order_to_prefill()`: datos enriquecidos + notas detalladas + helper `_build_woo_order_notes()` |
| 5 | `ventas/views.py` | `venta_rapida` GET: pasar `prefill_reference_items_json` al template |
| 6 | `templates/ventas/venta_rapida.html` | JS: pre-selección inteligente + columna "En catálogo" |

**Sin migraciones necesarias** — se usan modelos existentes (`Pedido`, `PedidoExternoVinculo`).

---

## Flujo Completo

```mermaid
flowchart TD
    A[/ventas/importaciones/woocommerce/] --> B{Órdenes WooCommerce}
    B --> C[Filtrar ya importadas]
    C --> D[Lista con checkboxes]
    D --> E{¿Selección masiva?}
    E -->|Sí| F[Barra de acciones masivas]
    F --> G["Marcar como Finalizado"]
    G --> H[POST /bulk/]
    H --> I[Crear Pedido mínimo + Vinculo]
    I --> D
    E -->|No - Importar una| J["Importar a Venta rápida"]
    J --> K[woo_order_to_prefill]
    K --> L[Session: datos cliente + items enriquecidos + notas detalladas]
    L --> M[Venta Rápida]
    M --> N[Tabla referencia: En catálogo Sí/No]
    M --> O[Notas: pedido original completo]
    M --> P["Otro modelo → JS pre-selecciona match con stock"]
    P --> Q[Usuario confirma items manualmente]
    Q --> R[Confirmar Venta]
```

---

## Decisiones de Diseño

1. **Bulk "Finalizado" crea Pedido mínimo** (no modelo nuevo de ignorados). Simple, usa modelos existentes, sin migraciones.
2. **Columna "En catálogo"** reemplaza "Vinculado" — deja claro que es informativo, no vinculante.
3. **Pre-selección JS** solo sugiere, nunca fuerza. El usuario siempre elige manualmente.
4. **Notas automáticas** incluyen el pedido completo original con formato legible.
