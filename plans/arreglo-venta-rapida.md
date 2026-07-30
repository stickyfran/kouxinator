# Plan: Flujo "Arreglo" en Venta Rápida

## Resumen

Agregar un 4º flujo en [`venta_rapida.html`](templates/ventas/venta_rapida.html) para registrar **arreglos/reparaciones** que traen los clientes (items que no son de nuestro stock). Estos items van directo a un taller de confección y **no deben contarse como ventas de unidades nuevas** en ningún reporte.

---

## Contexto actual del código

| Componente | Estado |
|---|---|
| `es_arreglo` en [`UnidadFisica`](produccion/models.py:840) | ✅ Ya existe (`BooleanField`, `db_index=True`) |
| `detalle_arreglo` en [`ventas/views.py`](ventas/views.py:1931) | ✅ Ya existe (convierte VENDIDO → CONFECCION) |
| URL `detalles/<pk>/arreglo/` | ✅ Ya existe en [`ventas/urls.py`](ventas/urls.py:53) |
| `VALID_TRANSITIONS` `VENDIDO → CONFECCION` | ✅ Ya existe |
| Flujo en venta rápida para arreglos nuevos | ❌ **No existe aún** |

---

## Diagrama de flujo

```mermaid
flowchart TD
    A[Venta Rapida - pantalla principal] --> B[Usuario clickea 'Arreglo']
    B --> C[Row: Descripcion + Precio + Taller Conf + Notas]
    C --> D[POST: venta_rapida procesa items arreglo]
    D --> E[Crear UnidadFisica: CONFECCION + es_arreglo=True + taller_confeccion]
    D --> F[Crear DetallePedido: tipo_item=ARREGLO]
    D --> G[Crear Pedido: estado_logistico=En Produccion]
    G --> H[Visible en /produccion/talleres/]
    H --> I[Taller produce: CONFECCION -> STOCK]
    I --> J[Unidad visible en stock con badge 'Arreglo']
    J --> K[Usuario entrega: STOCK -> VENDIDO]
    
    L[Reportes /reportes/] -.-> M{DetallePedido.tipo_item?}
    M -->|VENTA| N[Cuenta en ventas_brutas, cantidad_camperas]
    M -->|ARREGLO| O[EXCLUIDO de metricas de venta]
```

---

## 🔒 Protección anti-stock: cómo garantizamos que un arreglo NUNCA aparezca como stock vendible

Este es el punto más importante. Un arreglo es una campera que trae el cliente — **no puede revenderse ni figurar como parte del stock**. Hay 3 capas de protección:

### Capa 1: `pedido__isnull=True` en `q_stock_disponible_local()`
[`q_stock_disponible_local()`](produccion/models.py:15-34) ya exige `pedido__isnull=True`. Como el arreglo se crea con `pedido=pedido` desde venta rápida, **automáticamente queda excluido del stock vendible**. Aunque la unidad avance a STOCK (cuando el taller termina), sigue vinculada al pedido, así que nunca aparece como "stock disponible".

### Capa 2 (NUEVA): `es_arreglo=False` en `q_stock_disponible_local()`
Como defensa en profundidad, vamos a agregar `es_arreglo=False` al filtro base de `q_stock_disponible_local()`. Esto protege contra cualquier escenario donde una unidad arreglo pudiera quedar con `pedido=None` en STOCK (ej: un bug futuro, una restauración mal hecha, o una operación manual desde admin).

### Capa 3: `estado_previo='CONFECCION'`
Cuando se crea el `DetallePedido` de arreglo, su `estado_previo` se guarda como `'CONFECCION'`. Si alguien elimina el detalle o deshace el pedido, la unidad vuelve a CONFECCION (no a STOCK).

### Capa 4 (extra): `tipo_item='ARREGLO'` en reportes
Aunque el `monto_total` del pedido incluye el arreglo (el cliente paga por la reparación), los reportes filtran `tipo_item='VENTA'` para no contar estos montos como ventas de unidades nuevas.

---

## Cambios requeridos

### 0. ⚠️ CRÍTICO: Agregar `es_arreglo=False` a [`q_stock_disponible_local()`](produccion/models.py:15)

```python
# En produccion/models.py, función q_stock_disponible_local:
# Agregar es_arreglo=False al base Q:

base = Q(**{
    f'{p}estado_produccion': 'STOCK',
    f'{p}is_deleted': False,
    f'{p}deposito__isnull': True,
    f'{p}pedido__isnull': True,
    f'{p}es_arreglo': False,          # ← NUEVO: arreglos nunca son stock vendible
})
```

Esto es lo que garantiza que **jamás** un arreglo aparezca como stock disponible para vender, ni en venta rápida, ni en el listado de modelos con stock, ni en ningún otro lado.

### 1. Modelo: Agregar `tipo_item` a [`DetallePedido`](ventas/models.py:211)

```python
# En DetallePedido, después de estado_previo (línea ~238):
tipo_item = models.CharField(
    max_length=20,
    choices=[('VENTA', 'Venta normal'), ('ARREGLO', 'Arreglo / Reparación')],
    default='VENTA',
    db_index=True,
    verbose_name="Tipo de ítem",
    help_text="ARREGLO = item traído por el cliente, no cuenta como venta de unidad nueva.",
)
```

**Migración:**
```bash
python manage.py makemigrations ventas --name add_tipo_item_detallepedido
python manage.py migrate ventas
```

### 2. Vista [`venta_rapida`](ventas/views.py:2214) — GET: pasar talleres al template

Agregar al contexto del `render()` (línea ~2815):

```python
'talleres_confeccion': list(
    Taller.objects.filter(tipo__in=['CONFECCION', 'AMBOS']).order_by('nombre')
),
'talleres_confeccion_json': json.dumps([
    {'pk': t.pk, 'nombre': t.nombre}
    for t in Taller.objects.filter(tipo__in=['CONFECCION', 'AMBOS']).order_by('nombre')
], cls=DjangoJSONEncoder),
```

### 3. Template [`venta_rapida.html`](templates/ventas/venta_rapida.html:106-119) — Botón + JS

#### 3a. Botón "Arreglo" (a la izquierda, separado)

Reemplazar el bloque de botones actual (líneas 111-119):

```django
<!-- Grupo izquierdo: Arreglo (separado) -->
<button type="button" id="btnAgregarArreglo" class="text-xs font-bold text-rose-600 hover:text-rose-800 transition whitespace-nowrap">
    <i class="fas fa-tools mr-1"></i>Arreglo
</button>

<!-- Separador -->
<span class="text-slate-300 mx-4">|</span>

<!-- Grupo derecho: los 3 existentes -->
<button type="button" id="btnAgregarItem" class="text-xs font-bold text-indigo-600 hover:text-indigo-800 transition whitespace-nowrap">
    <i class="fas fa-plus mr-1"></i>Otro modelo
</button>
<button type="button" id="btnAgregarCustom" class="text-xs font-bold text-amber-600 hover:text-amber-800 transition whitespace-nowrap">
    <i class="fas fa-plus mr-1"></i>Pedido libre
</button>
<button type="button" id="btnAgregarProducir" class="text-xs font-bold text-purple-600 hover:text-purple-800 transition whitespace-nowrap">
    <i class="fas fa-plus mr-1"></i>A producir
</button>
```

#### 3b. JavaScript: Agregar row de arreglo

Agregar variable global y handler del botón (después de `producirIndex`, línea ~298):

```javascript
let arregloIndex = 0;
```

Handler del botón (después de `btnAgregarProducir`, línea ~944):

```javascript
// ── AGREGAR ARREGLO ──────────────────────────────────
document.getElementById('btnAgregarArreglo').addEventListener('click', function() {
    const aidx = arregloIndex++;
    const metodoOpts = metodosPago.map((m, i) =>
        `<option value="${m.pk}" ${i === 0 ? 'selected' : ''}>${m.nombre}</option>`
    ).join('');
    const tallerOpts = talleresConfeccion.map(t =>
        `<option value="${t.pk}">${t.nombre}</option>`
    ).join('');

    const row = document.createElement('div');
    row.className = 'item-row arreglo-row bg-rose-50 rounded-lg p-3 border border-rose-200';
    row.innerHTML = `
        <div class="flex items-center gap-2 mb-2">
            <span class="text-[10px] font-bold text-rose-600 bg-rose-100 px-2 py-0.5 rounded-full uppercase"><i class="fas fa-tools mr-1"></i>Arreglo — Cliente trae</span>
        </div>
        <div class="flex items-center gap-2 flex-wrap">
            <input type="text" name="arreglo[${aidx}][descripcion]" placeholder="Descripción del arreglo..." required
                class="flex-1 min-w-40 border border-rose-300 rounded px-2 py-1 text-xs focus:ring-2 focus:ring-rose-500 focus:border-rose-500 outline-none placeholder-slate-400">
            <input type="number" name="arreglo[${aidx}][cantidad]" value="1" min="1" step="1"
                class="w-12 border border-slate-300 rounded px-1.5 py-1 text-xs text-center item-cantidad">
            <input type="text" inputmode="numeric" name="arreglo[${aidx}][precio]" value="" data-pf placeholder="0"
                class="w-20 border border-slate-300 rounded px-1.5 py-1 text-xs font-bold text-right item-precio">
            <select name="arreglo[${aidx}][metodo_pago]" class="item-metodo border border-slate-300 rounded px-1.5 py-1 text-xs">
                ${metodoOpts}
            </select>
            <select name="arreglo[${aidx}][moneda]" class="item-moneda border border-slate-300 rounded px-1.5 py-1 text-xs">
                <option value="ARS" selected>ARS</option>
                <option value="USD">USD</option>
            </select>
            <button type="button" class="btn-remove-item text-red-400 hover:text-red-600 text-sm transition" title="Quitar"><i class="fas fa-times"></i></button>
        </div>
        <div class="mt-2 flex flex-wrap items-end gap-x-2 gap-y-1">
            <div class="flex-1 min-w-[10rem]">
                <label class="block text-[10px] font-bold text-rose-700 uppercase tracking-wide mb-0.5">Taller de confección</label>
                <select name="arreglo[${aidx}][taller_confeccion_id]" required
                    class="w-full border border-rose-300 rounded px-2 py-1 text-xs focus:ring-2 focus:ring-rose-500 focus:border-rose-500 outline-none">
                    <option value="">— Elegir taller —</option>
                    ${tallerOpts}
                </select>
            </div>
            <div class="flex-[2] min-w-[12rem]">
                <label class="block text-[10px] font-bold text-rose-700 uppercase tracking-wide mb-0.5">Notas de producción</label>
                <input type="text" name="arreglo[${aidx}][notas]" placeholder="Detalles para el taller (opcional)..."
                    class="w-full border border-rose-200 rounded px-2 py-1 text-xs focus:ring-2 focus:ring-rose-500 focus:border-rose-500 outline-none placeholder-slate-400">
            </div>
        </div>
    `;
    document.getElementById('itemsContainer').appendChild(row);
    PrecioFormatter.init(row);

    row.querySelector('.item-precio').addEventListener('input', recalcTotal);
    row.querySelector('.item-cantidad').addEventListener('input', recalcTotal);
    row.querySelector('.btn-remove-item').addEventListener('click', function() {
        row.remove();
        recalcTotal();
        toggleSenaVisibility();
    });

    toggleSenaVisibility();
});
```

También agregar `talleresConfeccion` a las variables globales JS (línea ~293):

```javascript
const talleresConfeccion = {{ talleres_confeccion_json|safe }};
```

### 4. Vista [`venta_rapida`](ventas/views.py:2410) — POST: procesar items de arreglo

Agregar después del bloque de `producir_items` (línea ~2543):

```python
# Recoger items de arreglo (cliente trae, va directo a confección)
arreglo_items = []
a = 0
while f'arreglo[{a}][descripcion]' in request.POST:
    a_desc = request.POST.get(f'arreglo[{a}][descripcion]', '').strip()
    a_precio = request.POST.get(f'arreglo[{a}][precio]', '0')
    a_cantidad = request.POST.get(f'arreglo[{a}][cantidad]', '1')
    a_metodo = request.POST.get(f'arreglo[{a}][metodo_pago]', '')
    a_moneda = request.POST.get(f'arreglo[{a}][moneda]', 'ARS')
    a_taller_id = request.POST.get(f'arreglo[{a}][taller_confeccion_id]', '').strip()
    a_notas = request.POST.get(f'arreglo[{a}][notas]', '').strip()
    if a_desc and a_precio and a_taller_id:
        try:
            arreglo_items.append({
                'descripcion': a_desc,
                'precio': Decimal(a_precio),
                'cantidad': int(a_cantidad),
                'metodo_pago': a_metodo,
                'moneda': a_moneda,
                'taller_confeccion_id': int(a_taller_id),
                'notas': a_notas,
            })
        except (ValueError, InvalidOperation):
            pass
    a += 1
```

Actualizar la validación (línea ~2552):

```python
if not items_data and not custom_items and not producir_items and not arreglo_items:
    messages.error(request, 'Agregá al menos un item al pedido.')
    return _redirect_back()
```

Marcar `tiene_produccion` cuando hay arreglos (línea ~2620):

```python
tiene_produccion = len(producir_items) > 0 or len(custom_items) > 0 or len(arreglo_items) > 0
```

Agregar creación de items arreglo dentro del `transaction.atomic()` (después del bloque de `producir_items`, línea ~2777):

```python
# Crear items de arreglo (cliente trae, directo a CONFECCION)
from produccion.models import Taller
talleres_arreglo = Taller.objects.in_bulk(
    [item['taller_confeccion_id'] for item in arreglo_items]
)
for aitem in arreglo_items:
    mp_a, mon_a = _resolve_metodo_moneda_from_post(aitem['metodo_pago'], aitem['moneda'])
    taller_conf = talleres_arreglo.get(aitem['taller_confeccion_id'])
    if not taller_conf:
        continue
    for _ in range(aitem['cantidad']):
        unidad = UnidadFisica.objects.create(
            modelo=None,
            es_personalizada=True,
            es_arreglo=True,
            notas_medidas=aitem['descripcion'],
            notas_produccion=aitem.get('notas', ''),
            estado_produccion='CONFECCION',
            taller_confeccion=taller_conf,
            fecha_confeccion=timezone.now(),
            pedido=pedido,
        )
        detalle = DetallePedido.objects.create(
            pedido=pedido,
            unidad_fisica=unidad,
            descripcion=aitem['descripcion'],
            precio_final_cobrado=aitem['precio'],
            estado_previo='CONFECCION',
            tipo_item='ARREGLO',
            metodo_pago=mp_a,
            moneda_pago=mon_a,
        )
        audit_crear(request, unidad)
        audit_crear(request, detalle)
```

### 5. Reportes — Excluir items ARREGLO

#### 5a. [`reportes_mensuales`](ventas/views.py:3816) 

En la query de `detalles_mes` (línea 3871), agregar filtro:

```python
detalles_mes = (
    DetallePedido.objects
    .filter(pedido__in=pedidos_mes, is_deleted=False, tipo_item='VENTA')
    .select_related('unidad_fisica__modelo')
    .prefetch_related('unidad_fisica__modelo__modelo_insumos__insumo')
)
```

La query `cantidad_camperas` (línea 3877) ya usa `detalles_mes` así que hereda el filtro.

Para `confeccionados_mayorista` / `confeccionados_minorista` (líneas 3901-3908), agregar filtro `es_arreglo=False`:

```python
confeccionados_mayorista = unidades_mes.filter(
    pedido__cliente__es_mayorista=True,
    es_arreglo=False,
).count()

confeccionados_minorista = unidades_mes.filter(
    Q(pedido__cliente__es_mayorista=False) | Q(pedido__cliente__isnull=True),
    es_arreglo=False,
).count()
```

#### 5b. [`reports_dashboard`](ventas/report_views.py:544)

En las queries de `DetallePedido`:
- Línea 649-662 (`detalles_kpi`): agregar `tipo_item='VENTA'`
- Línea 574-610 (modelos annotate): las queries sobre `unidades__detallepedido` necesitan filtrar por `tipo_item='VENTA'` y `es_arreglo=False`

En [`_annual_series`](ventas/report_views.py:54):
- Línea 115-120 (`dp_qs`): agregar `.exclude(tipo_item='ARREGLO')`

#### 5c. [`pedido_detail`](ventas/views.py:960) — monto_total del pedido

El `monto_total` del pedido se calcula con `calcular_total()` que suma todos los `DetallePedido.precio_final_cobrado` activos. Para arreglos esto es correcto: el monto del arreglo es parte del pedido pero no cuenta como "venta bruta" en reportes. No se requiere cambio aquí.

### 6. (Futuro) Conversión de pedidos existentes a arreglo

Para cuando quieras convertir un pedido entero (ej: [`/ventas/pedidos/109/`](ventas/views.py:38)) a tipo arreglo:

#### Opción recomendada: Vista + botón en pedido_detail

1. Nueva URL: `path('pedidos/<int:pk>/convertir-a-arreglo/', views.pedido_convertir_arreglo, name='pedido_convertir_arreglo')`
2. Vista que actualiza todos los `DetallePedido` del pedido a `tipo_item='ARREGLO'` y sus `UnidadFisica` a `es_arreglo=True`
3. Si las unidades están en VENDIDO, las mueve a CONFECCION (reutilizando lógica de `detalle_arreglo`)
4. Botón en [`pedido_detail.html`](templates/ventas/pedido_detail.html) visible solo para pedidos ya entregados/finalizados

---

## Orden de implementación

| # | Tarea | Archivo(s) | Riesgo |
|---|---|---|---|
| 1 | Agregar `tipo_item` a `DetallePedido` + migración | [`ventas/models.py`](ventas/models.py:211), nueva migración | Bajo |
| 2 | GET: pasar `talleres_confeccion` al template | [`ventas/views.py`](ventas/views.py:2815) | Bajo |
| 3 | Botón "Arreglo" + JS para row | [`templates/ventas/venta_rapida.html`](templates/ventas/venta_rapida.html:106) | Medio |
| 4 | POST: procesar `arreglo_items` | [`ventas/views.py`](ventas/views.py:2543) | Medio |
| 5 | Excluir ARREGLO de reportes | [`ventas/views.py`](ventas/views.py:3871), [`ventas/report_views.py`](ventas/report_views.py:544) | Alto |
| 6 | Validación end-to-end | Manual | — |
| 7 | (Futuro) Conversión pedido → arreglo | [`ventas/views.py`](ventas/views.py), [`ventas/urls.py`](ventas/urls.py), [`pedido_detail.html`](templates/ventas/pedido_detail.html) | Medio |

---

## Consideraciones y sugerencias

### ¿Por qué `tipo_item` en `DetallePedido` y no solo `es_arreglo` en `UnidadFisica`?

- `es_arreglo` ya existe en `UnidadFisica` para marcar unidades físicas que pasan por reparación
- Pero para items "libres" (sin modelo) como los arreglos de venta rápida, necesitamos una marca a nivel `DetallePedido` para que los reportes puedan filtrar **incluso cuando no hay `UnidadFisica` asociada**
- `tipo_item='ARREGLO'` en `DetallePedido` + `es_arreglo=True` en `UnidadFisica` da doble protección en queries

### Color del flujo

Se eligió **rose** (rosa/rojo claro) para el botón y los rows de arreglo porque:
- Indigo = stock (existente)
- Amber = pedido libre (existente)  
- Purple = a producir (existente)
- **Rose = arreglo** (nuevo, diferenciado claramente)

### ¿El arreglo crea una `UnidadFisica`?

**Sí**, porque el arreglo debe pasar por el taller de confección y ser visible en [`/produccion/talleres/`](produccion/views.py). La unidad se crea directamente en estado `CONFECCION` con `es_arreglo=True` y `es_personalizada=True`.

### El `monto_total` del pedido incluye arreglos

Esto es correcto: el pedido sigue teniendo un monto total (lo que el cliente paga por el arreglo). Lo que cambia es que en **reportes** esos montos no se suman como `ventas_brutas` (venta de unidades nuevas).

### Badge visual en talleres

Las unidades con `es_arreglo=True` ya deberían mostrar un badge "Arreglo" en las vistas de taller si se implementó el plan anterior ([`arreglo-button-implementation.md`](plans/arreglo-button-implementation.md)). Si no, se puede agregar en este mismo paso.
