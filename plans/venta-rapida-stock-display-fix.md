# Plan: Corrección integral del display de stock en "+Otro modelo" de Venta Rápida

## Diagnóstico

En [`venta_rapida.html`](templates/ventas/venta_rapida.html), el botón **"+Otro modelo"** agrega una fila con selects en cascada (Modelo → Color → Talle) que muestran el stock disponible entre paréntesis, ej: `Campera (5)`.

### Problema raíz

Los contadores de stock en los dropdowns son **estáticos**: se calculan una sola vez desde `modelosStock` (el JSON del stock global) al inicializar cada fila, y **nunca descuentan las cantidades ya comprometidas en otras filas del mismo formulario**.

Esto genera una experiencia imprecisa:
- Si agregás 2 unidades de "Campera M Rojo" en una fila y luego abrís otro "+Otro modelo", el dropdown sigue mostrando `Campera (5)` en vez de `Campera (3)`.
- Si ya consumiste todo el stock de un modelo en filas existentes, igual aparece en el dropdown como disponible.
- La validación recién ocurre al hacer Submit (mediante [`validateAggregatedStock()`](templates/ventas/venta_rapida.html:1371)), que es demasiado tarde para una buena UX.

### Archivos involucrados

| Archivo | Rol |
|---|---|
| [`templates/ventas/venta_rapida.html`](templates/ventas/venta_rapida.html) | Template con toda la lógica JS del formulario |
| [`ventas/views.py`](ventas/views.py:2505) | Vista `venta_rapida` que arma `modelos_con_stock_json` |
| [`produccion/models.py`](produccion/models.py:15) | `q_stock_disponible_local()` — filtro de stock (ya correcto) |

### Lo que NO está roto

- `q_stock_disponible_local()` ya excluye arreglos (`es_arreglo=False`), unidades con pedido, y unidades en depósito. El stock que llega al frontend es correcto.
- La validación server-side en el POST (línea ~2914-2943 de `views.py`) chequea correctamente el stock real contra las cantidades pedidas.
- `validateAggregatedStock()` en el frontend (línea ~1371-1400 del template) también hace el chequeo correcto, pero solo en el evento `submit`.

---

## Plan de acción

### Paso 1: Crear helper JS `getEffectiveStock(modelo_pk)`

Agregar una función que calcule el stock **efectivo** = stock global − cantidades ya comprometidas en otras filas del formulario:

```javascript
function getCommittedQtyByModeloPk() {
    const committed = new Map();
    document.querySelectorAll('#itemsContainer > .item-row').forEach(row => {
        const pkInput = row.querySelector('.item-modelo-pk-input');
        if (!pkInput || !String(pkInput.value || '').trim()) return;
        const pk = String(pkInput.value).trim();
        const qty = parseInt(row.querySelector('.item-cantidad')?.value || '1', 10);
        if (!Number.isFinite(qty) || qty < 1) return;
        committed.set(pk, (committed.get(pk) || 0) + qty);
    });
    return committed;
}

function getEffectiveStockForModeloPk(modeloPkStr) {
    const m = modelosStock.find(x => String(x.pk) === modeloPkStr);
    if (!m) return 0;
    const committed = getCommittedQtyByModeloPk();
    const used = committed.get(modeloPkStr) || 0;
    return Math.max(0, m.stock_disponible - used);
}
```

### Paso 2: Modificar `initModeloSelect(index)` — stock efectivo por nombre+genero

**Archivo:** [`templates/ventas/venta_rapida.html`](templates/ventas/venta_rapida.html:452-478)

La línea 460-461 actual:
```javascript
const stock = modelosStock.filter(x => x.nombre === m.nombre && x.genero === m.genero)
    .reduce((sum, x) => sum + x.stock_disponible, 0);
```

Debe cambiar a usar stock **efectivo** (restando committed). Además, si el stock efectivo agregado llega a 0, la opción se oculta directamente (o se muestra con stock=0 en gris):

```javascript
const committed = getCommittedQtyByModeloPk();
const totalStock = modelosStock.filter(x => x.nombre === m.nombre && x.genero === m.genero)
    .reduce((sum, x) => sum + x.stock_disponible, 0);
const used = modelosStock.filter(x => x.nombre === m.nombre && x.genero === m.genero)
    .reduce((sum, x) => sum + (committed.get(String(x.pk)) || 0), 0);
const effective = Math.max(0, totalStock - used);
// Si effective === 0, skip (no mostrar en el dropdown)
if (effective === 0) return; // continue en el forEach
opt.textContent = `${data.nombre} (${effective})`;
```

### Paso 3: Modificar `updateColores(index)` — stock efectivo por color

**Archivo:** [`templates/ventas/venta_rapida.html`](templates/ventas/venta_rapida.html:510-550)

La línea 531 actual:
```javascript
const stock = filtered.filter(m => m.color === c).reduce((sum, m) => sum + m.stock_disponible, 0);
```

Debe cambiar a:
```javascript
const committed = getCommittedQtyByModeloPk();
const stockTotal = filtered.filter(m => m.color === c).reduce((sum, m) => sum + m.stock_disponible, 0);
const stockUsed = filtered.filter(m => m.color === c).reduce((sum, m) => sum + (committed.get(String(m.pk)) || 0), 0);
const effective = Math.max(0, stockTotal - stockUsed);
if (effective === 0) continue; // skip this color
opt.textContent = `${c} (${effective})`;
```

### Paso 4: Modificar `updateTalles(index)` — stock efectivo por talle

**Archivo:** [`templates/ventas/venta_rapida.html`](templates/ventas/venta_rapida.html:553-598)

La línea 588 actual:
```javascript
const stock = filtered.filter(m => m.talle === t).reduce((sum, m) => sum + m.stock_disponible, 0);
```

Debe cambiar a:
```javascript
const committed = getCommittedQtyByModeloPk();
const stockTotal = filtered.filter(m => m.talle === t).reduce((sum, m) => sum + m.stock_disponible, 0);
const stockUsed = filtered.filter(m => m.talle === t).reduce((sum, m) => sum + (committed.get(String(m.pk)) || 0), 0);
const effective = Math.max(0, stockTotal - stockUsed);
if (effective === 0) continue; // skip this talle
opt.textContent = `${t} (${effective})`;
```

### Paso 5: Refrescar TODOS los dropdowns de "+Otro modelo" cuando se modifica cualquier fila

Actualmente, al agregar/quitar una fila o cambiar cantidad/modelo, no se recalculan los dropdowns de las demás filas. Hay que disparar un refresh de todos los selects cuando:
- Se agrega una nueva fila de "+Otro modelo"
- Se quita una fila
- Cambia la cantidad de una fila
- Cambia el modelo/color/talle de una fila (cuando se completa la cascada)

Esto se puede lograr con una función `refreshAllStockDropdowns()` que itere sobre todas las `.item-row` con `.item-modelo-select` y reconstruya sus opciones.

```javascript
function refreshAllStockDropdowns() {
    document.querySelectorAll('.item-modelo-select').forEach(select => {
        // Guardar el valor seleccionado actual
        const currentVal = select.value;
        // Reconstruir opciones del modelo
        rebuildModeloOptions(select);
        // Restaurar selección si sigue siendo válida
        if (currentVal && Array.from(select.options).some(o => o.value === currentVal)) {
            select.value = currentVal;
        }
        // También refrescar color/talle de esa fila
        const idx = select.id.replace('modeloSelect', '');
        if (select.value) {
            updateColores(parseInt(idx));
        }
    });
}
```

Llamar `refreshAllStockDropdowns()` desde:
- El handler de `btnAgregarItem` (después de agregar la fila)
- El handler de `btn-remove-item` de cada fila stock
- El evento `input` de `.item-cantidad` en filas stock
- El evento `change` de `.item-modelo-select` (después de `selectTalle`)

### Paso 6: (Opcional) No mostrar opciones con stock 0

En los pasos 2-4 ya se propone `if (effective === 0) continue/return`. Esto elimina del dropdown cualquier modelo/color/talle cuyo stock efectivo sea 0. Si se prefiere mostrarlos pero deshabilitados, se puede usar `opt.disabled = true` y mostrar `(0)`.

---

## Diagrama de flujo del fix

```mermaid
flowchart TD
    A[Usuario interactúa con venta rápida] --> B{Evento}
    B -->|Agrega fila stock| C[Crear row con cascade selects]
    B -->|Cambia cantidad| D[Recalcular total + refrescar dropdowns]
    B -->|Selecciona modelo/color/talle| E[Completar cascade + set PK]
    B -->|Quita fila| F[Remover row + refrescar dropdowns]
    B -->|Submit| G[validateAggregatedStock - ya existente]
    
    C --> H[refreshAllStockDropdowns]
    D --> H
    E --> H
    F --> H
    
    H --> I[Para cada item-modelo-select]
    I --> J[getCommittedQtyByModeloPk]
    J --> K[Calcular effective stock = global - committed]
    K --> L{effective > 0?}
    L -->|Sí| M[Mostrar opción con stock efectivo]
    L -->|No| N[Ocultar opción del dropdown]
```

---

## Resumen de cambios

| # | Archivo | Qué cambia | Riesgo |
|---|---|---|---|
| 1 | [`templates/ventas/venta_rapida.html`](templates/ventas/venta_rapida.html:323) | Nueva función `getCommittedQtyByModeloPk()` | Bajo |
| 2 | [`templates/ventas/venta_rapida.html`](templates/ventas/venta_rapida.html:452) | `initModeloSelect()` usa stock efectivo | Bajo |
| 3 | [`templates/ventas/venta_rapida.html`](templates/ventas/venta_rapida.html:510) | `updateColores()` usa stock efectivo | Bajo |
| 4 | [`templates/ventas/venta_rapida.html`](templates/ventas/venta_rapida.html:553) | `updateTalles()` usa stock efectivo | Bajo |
| 5 | [`templates/ventas/venta_rapida.html`](templates/ventas/venta_rapida.html:884) | Disparar `refreshAllStockDropdowns()` en handlers | Medio |
| 6 | [`templates/ventas/venta_rapida.html`](templates/ventas/venta_rapida.html:323) | Nueva función `refreshAllStockDropdowns()` | Medio |

**Nota:** Todos los cambios son en el mismo archivo (template HTML/JS). No se toca backend porque la lógica de stock del servidor ya es correcta.
