# Plan: Ajustes UX en Venta Rápida

## Resumen

Tres ajustes puntuales en [`templates/ventas/venta_rapida.html`](../templates/ventas/venta_rapida.html) para mejorar la experiencia en escritorio y eliminar redundancia visual. **Cero cambios en backend.**

---

## Diagrama de la estructura actual de un item Stock

```mermaid
flowchart TD
    A[Item Row: type-stock] --> B[card-header: 'Stock' + botón quitar]
    A --> C[card-body]
    C --> C1[hidden input: modelo_pk]
    C --> C2["vr-autocomplete-wrapper: buscar modelo"]
    C --> C3["vr-cascade-row (display:none init)"]
    C3 --> C3a["vr-color-chips (stacked vertical)"]
    C3 --> C3b["vr-talle-chips (stacked vertical)"]
    C --> C4["vr-selected-chips: chips redundantes ⬅️ ELIMINAR"]
    A --> D[card-footer: cantidad + precio + método + moneda]
```

---

## Cambio 1: Colores y Talles en la misma línea (desktop ≥1024px)

### Problema actual
En escritorio, `vr-cascade-row` apila verticalmente los color chips arriba y los talle chips abajo. Hay espacio horizontal de sobra para ponerlos lado a lado.

### Archivo
[`templates/ventas/venta_rapida.html`](../templates/ventas/venta_rapida.html)

### Cambios CSS (bloque `<style>`)

Agregar media query para `vr-cascade-row` (cerca de la línea 1190, donde están los estilos de talle/color chips):

```css
/* ═══════════════════════════════════════════════════════════════════
   CASCADE ROW — desktop: colors left, talles right in same row
   ═══════════════════════════════════════════════════════════════════ */
.vr-cascade-row {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

@media (min-width: 1024px) {
  .vr-cascade-row {
    flex-direction: row;
    align-items: flex-start;
    gap: 0.75rem;
  }
  .vr-cascade-row > div:first-child {
    flex-shrink: 0;
  }
  .vr-cascade-row > div:last-child {
    flex: 1;
    min-width: 0;
  }
}
```

Esto aplica tanto al cascade de items Stock como al de items "A producir" (`.vr-producir-cascade`). Si `.vr-producir-cascade` necesita su propia regla, se agrega también:

```css
@media (min-width: 1024px) {
  .vr-producir-cascade {
    flex-direction: row;
    align-items: flex-start;
    gap: 0.75rem;
  }
}
```

### Nota
La regla `style="display:none"` inline en el HTML de `vr-cascade-row` y `vr-producir-cascade` se sigue controlando vía JS (`cascadeRow.style.display = ''`). El CSS adicional solo afecta cuando el elemento está visible.

---

## Cambio 2: Eliminar la repetición de chips debajo del cascade

### Problema actual
Al seleccionar modelo → color → talle, el JS llena `vr-selected-chips` (div con `id="vrChips{N}"`) con chips que muestran `nombre`, `color`, `talle`. Esta información ya es visible en la cascade row (color chip seleccionado resaltado + talle chip seleccionado resaltado), por lo que es redundante.

### Archivo
[`templates/ventas/venta_rapida.html`](../templates/ventas/venta_rapida.html)

### Cambios requeridos

#### 2a. Eliminar `vr-selected-chips` del HTML template de `addStockItem` (línea ~2617)

**ANTES:**
```javascript
<div class="vr-selected-chips" id="vrChips${idx}"></div>
```

**DESPUÉS:**
```javascript
<!-- chips eliminados — la cascade row ya muestra la selección -->
```

#### 2b. Eliminar las líneas que pueblan `chipsDiv` en `onModeloSelected` (líneas ~2682-2684)

**ANTES:**
```javascript
chipsDiv.innerHTML = '<span class="vr-chip">' + _selectedNombre + '</span>'
  + '<span class="vr-chip">' + _selectedColor + '</span>'
  + '<span class="vr-chip">' + talle + '</span>';
```

**DESPUÉS:**
Eliminar estas tres líneas.

#### 2c. Eliminar `chipsDiv.innerHTML = ''` de resets (líneas ~2667, ~2671)

Las líneas que hacen `chipsDiv.innerHTML = ''` al resetear la selección también se eliminan (o se dejan sin efecto si `chipsDiv` ya no existe).

#### 2d. Item pre-cargado (cuando se accede con `?modelo=X`)

El pre-cargado en líneas 1704-1710 muestra chips estáticos con `modelo.nombre`, `modelo.color`, `modelo.talle`. Este **NO debe eliminarse** porque es la única forma de ver la selección en ese caso (no hay cascade row activa). Para consistencia, se podría convertir a un display similar al cascade pero con los chips ya preseleccionados, pero eso es un cambio mayor. **Por ahora se deja como está** — el usuario no mencionó este caso específico, y el pre-cargado es un flujo de entrada único.

#### 2e. `addProducirItem` — misma eliminación (líneas ~2793, ~2870-2872)

Mismo patrón: eliminar `<div class="vr-selected-chips" id="producirChips${pidx}"></div>` del HTML y eliminar las líneas que lo pueblan.

#### 2f. `autoAddPrefillItems` (línea ~3025-3029)

Este también crea `vr-selected-chips` con chips inline. Se elimina también.

### Resumen de líneas a modificar en JS

| Ubicación | Acción |
|-----------|--------|
| `addStockItem` HTML template (~2617) | Eliminar `<div class="vr-selected-chips"...>` |
| `onModeloSelected` (~2667, 2682-2684) | Eliminar referencias a `chipsDiv` |
| `addProducirItem` HTML template (~2793) | Eliminar `<div class="vr-selected-chips"...>` |
| `onProducirModeloSelected` (~2854, 2870-2872) | Eliminar referencias a `chipsDiv` |
| `autoAddPrefillItems` (~3025-3029) | Eliminar `<div class="vr-selected-chips">...</div>` |
| `tryPrefillPreselect` (~2986-2991) | Eliminar referencias a `chipsDiv` |

---

## Cambio 3: El pill del total muestre "modelo color talle" (desktop)

### Problema actual
La bottom bar muestra `"1 item"` / `"N items"` en `#vrItemCount`. En desktop hay espacio para mostrar exactamente qué items hay.

### Comportamiento deseado
- **Desktop (≥1024px):** Mostrar el detalle de los items, ej: `"Remera · Azul · M"` para 1 item, o `"2 items: Remera Azul M, Jean Celeste L"` para múltiples.
- **Mobile (<1024px):** Mantener el comportamiento actual (`"N items"`).

### Archivo
[`templates/ventas/venta_rapida.html`](../templates/ventas/venta_rapida.html)

### Cambios en `recalcTotal()` (línea ~2008-2061)

La función debe recolectar la descripción de cada item y formatear el texto del contador según el viewport.

Para recolectar la info de cada item, se puede leer de los inputs visibles o de los estados de la cascade row. La opción más limpia es almacenar datos en atributos `data-*` del row cuando se selecciona un talle, y luego leerlos en `recalcTotal`.

#### 3a. Agregar almacenamiento de metadata en el row

En `onModeloSelected` (dentro de `addStockItem`), al seleccionar talle, guardar la info en el row:

```javascript
// Dentro del callback de updateTalleChips, después de seleccionar talle:
row.dataset.itemLabel = _selectedNombre + ' · ' + _selectedColor + ' · ' + talle;
```

En el pre-cargado (línea ~1699), agregar el atributo directamente en el HTML:

```html
<div class="item-row type-stock" data-index="0" data-item-label="{{ modelo.nombre }} · {{ modelo.color }} · {{ modelo.talle }}">
```

#### 3b. Modificar `recalcTotal()` para usar item labels en desktop

```javascript
function recalcTotal() {
  let total = 0;
  let itemCount = 0;
  const itemLabels = [];

  document.querySelectorAll('.item-row').forEach(row => {
    const precio = PrecioFormatter.parse(row.querySelector('.item-precio')?.value || '0');
    const cantidad = parseInt(row.querySelector('.item-cantidad')?.value || 1);
    if (!isNaN(precio) && !isNaN(cantidad)) {
      total += precio * cantidad;
      if (row.querySelector('.item-precio')?.value) {
        itemCount += cantidad;
        // Collect label for desktop display
        const label = row.dataset.itemLabel;
        if (label) {
          for (let i = 0; i < cantidad; i++) itemLabels.push(label);
        }
      }
    }
  });

  // ... (resto de recalcTotal igual: envío, seña, etc.) ...

  const countEl = document.getElementById('vrItemCount');
  if (countEl) {
    if (!isMobile() && itemLabels.length > 0) {
      // Desktop: show item details
      if (itemLabels.length === 1) {
        countEl.textContent = itemLabels[0];
      } else {
        countEl.textContent = itemCount + ' items: ' + itemLabels.join(', ');
      }
    } else {
      // Mobile: simple count
      countEl.textContent = itemCount + ' item' + (itemCount !== 1 ? 's' : '');
    }
  }

  // ... (resto igual) ...
}
```

#### 3c. CSS para el texto en desktop

El `vr-item-count` actual tiene:
```css
.vr-bottom-bar .vr-item-count {
  color: rgba(255,255,255,0.7);
  font-size: 0.75rem;
}
```

En desktop, necesitamos un tamaño un poco mayor y truncar con ellipsis si es muy largo:

```css
@media (min-width: 1024px) {
  .vr-bottom-bar .vr-item-count {
    font-size: 0.8125rem;
    max-width: 380px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
}
```

#### 3d. También aplicar a `addProducirItem`

En el callback de `updateTalleChips` dentro de `addProducirItem`, guardar:
```javascript
row.dataset.itemLabel = _selectedNombre + ' · ' + _selectedColor + ' · ' + talle;
```

---

## Resumen de archivos modificados

| Archivo | Cambios |
|---------|---------|
| [`templates/ventas/venta_rapida.html`](../templates/ventas/venta_rapida.html) | CSS: cascade-row horizontal en desktop + vr-item-count desktop |
| [`templates/ventas/venta_rapida.html`](../templates/ventas/venta_rapida.html) | JS: eliminar vr-selected-chips, agregar data-item-label, modificar recalcTotal |
| [`templates/ventas/venta_rapida.html`](../templates/ventas/venta_rapida.html) | HTML: eliminar divs vr-selected-chips de templates JS, agregar data-item-label al pre-cargado |

**Cero cambios en backend.** Todos los `name` de inputs se conservan idénticos.

---

## Riesgos

- **Bajo:** Los cambios son puramente cosméticos (CSS + JS de presentación). Los inputs ocultos (`modelo_pk`, `cantidad`, `precio`, etc.) y sus `name` no se tocan.
- **Atención en `addProducirItem`:** Asegurarse de que `row.dataset.itemLabel` también se setea para items "A producir" para que aparezcan en el contador del bottom bar.
- **Items custom/arreglo:** No tienen modelo/color/talle, así que `data-item-label` queda vacío y simplemente no contribuyen al texto descriptivo (solo al contador numérico en mobile).
