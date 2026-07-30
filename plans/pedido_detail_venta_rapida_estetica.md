# Plan: Importar estética de venta_rapida a pedido_detail

## Objetivo

Alinear el diseño visual de [`pedido_detail.html`](../templates/ventas/pedido_detail.html) con el nuevo lenguaje visual implementado en [`venta_rapida.html`](../templates/ventas/venta_rapida.html). Cambio **estético/CSS + JS mínimo**: se actualiza la apariencia y se agregan método de pago chips visuales y animaciones.

## Diferencias visuales identificadas

| Aspecto | pedido_detail (actual) | venta_rapida (nuevo diseño) |
|---------|----------------------|---------------------------|
| **Prefijo CSS** | `pd-` | `vr-` |
| **CSS Variables** | Básicas (colores tipo, touch targets, radius, transitions) | Mismas vars + organización mejorada, comentarios por sección |
| **Cards (items)** | `pd-item-row`, `pd-card-header`, `pd-card-body`, `pd-card-footer` | `item-row`, `card-header`, `card-body`, `card-footer` — mismos estilos visuales |
| **Header de cards** | Mismos colores de fondo por tipo | Igual + `letter-spacing: 0.03em` + borde bottom más sutil |
| **Add buttons row** | 3 botones (Stock, Libre, Producir) — grid 2 cols → 3 cols | 4 botones (incluye Arreglo) — grid 2 cols → 4 cols |
| **Panels (accordion)** | Toggle con `display:block/none` (sin animación) | Toggle con `max-height` transition suave (`0.35s cubic-bezier`) |
| **Bottom bar** | Simple, gradient verde | Mismo gradient + seña/restante, item count, pop animation en total |
| **Inputs/Selects** | `pd-input`, `pd-select` | `vr-input`, `vr-select` — mismos estilos, pero con `-webkit-appearance: none` y `appearance: none` |
| **Buttons** | `pd-btn`, `pd-action-btn`, `pd-bar-btn` | `vr-btn`, `vr-confirm-btn` — mismos estilos base + `user-select: none`, `-webkit-tap-highlight-color: transparent`, `touch-action: manipulation`, disabled state |
| **Modals** | `pd-modal-content/header/body/footer` | No aplica (venta_rapida no tiene modales iguales) |
| **Empty state** | `pd-empty-state` | `vr-empty-state` con icono más grande, subtexto estilizado |
| **Chips/Pills** | `pd-chip`, `pd-pill` | `vr-chip`, `canal-pill` — mismos estilos |
| **Método de pago** | Select nativo (solo dropdown) | Chips visuales clickeables (vr-metodo-chip) + select oculto |
| **Dark mode** | Extenso pero desorganizado | Organizado por secciones, más completo |
| **Transitions** | `--t-fast: .15s ease` | Misma + `--t-slow: .35s cubic-bezier(0.4, 0, 0.2, 1)` |
| **Safe areas** | No maneja | `env(safe-area-inset-bottom)` en bottom bar y bottom sheet |
| **Animaciones** | Ninguna | `itemAppear` keyframe, `shake` keyframe, `removing` class, pop total |
| **Focus rings** | `box-shadow: 0 0 0 3px rgba(...)` | Mismo + type-specific focus rings en dark mode |

## Principios del diseño a importar

1. **Mantener prefijo `pd-`** — No renombrar a `vr-` para evitar conflictos. Simplemente alinear los valores visuales (mismos colores, border-radius, sombras, transiciones).
2. **Mantener funcionalidad existente** — No se rompe nada. Los cambios son CSS + JS aditivos.
3. **Método chips: mismos colores y comportamiento que VR** pero simplificado (sin binding a canal).

## Plan de trabajo

### Paso 1: Reorganizar y mejorar las CSS Variables

**Archivo:** [`templates/ventas/pedido_detail.html`](../templates/ventas/pedido_detail.html) — bloque `<style>` (líneas 6-273)

**Cambios:**
- Agregar `--t-slow: 0.35s cubic-bezier(0.4, 0, 0.2, 1)` variable de transición lenta
- Agregar `--pd-panel-border: #e2e8f0` variable para consistencia
- Organizar las variables con comentarios por sección (como en vr)
- Los valores existentes son casi idénticos a vr, solo falta estructura

### Paso 2: Mejorar estilos de inputs y botones

**Selectores a modificar (dentro del bloque `<style>`):**
- `.pd-input` — agregar `-webkit-appearance: none; appearance: none;`
- `.pd-select` — agregar `-webkit-appearance: none; appearance: none;` (ya tiene el SVG background)
- `.pd-btn` — agregar `user-select: none; -webkit-tap-highlight-color: transparent; touch-action: manipulation; white-space: nowrap;`
- `.pd-btn:disabled` — agregar estado disabled: `opacity: 0.5; pointer-events: none;`
- `.pd-action-btn` — agregar mismas propiedades touch
- `.pd-add-btn` — agregar `user-select: none; -webkit-tap-highlight-color: transparent; touch-action: manipulation; white-space: nowrap;`
- Agregar `::placeholder` color para `.pd-input`

### Paso 3: Mejorar estilos de header de cards

**Selectores a modificar:**
- `.pd-item-row .pd-card-header` — agregar `letter-spacing: 0.03em;`
- Los colores de fondo y texto ya son correctos

### Paso 4: Mejorar transiciones de panels (accordion)

**Cambios:**
- Mantener `display: none / block` para compatibilidad JS
- Agregar `opacity: 0; transition: opacity var(--t-normal), max-height var(--t-normal); max-height: 0;`
- `.pd-panel-body.open` → `opacity: 1; max-height: 2000px; display: block;`
- Modificar `togglePanel()` JS para manejar correctamente

### Paso 5: Mejorar bottom bar

**Selectores a modificar:**
- `.pd-bottom-bar` — agregar `padding-bottom: max(0.75rem, env(safe-area-inset-bottom, 0.75rem));`
- Agregar animación pop en `.pd-bar-amount` (similar a `vr-total-amount.pop`)
- Mejorar responsive breakpoint (alinear con vr)

### Paso 6: Mejorar estilos de modales

**Selectores a modificar:**
- `.pd-modal-close` — agregar `background: transparent;` (falta)
- `.pd-modal-header h3` — agregar `line-height: 1.3;`
- Fondos y bordes ya son correctos

### Paso 7: Mejorar empty state

**Selectores a modificar:**
- `.pd-empty-state i` — aumentar tamaño a `2.5rem`, agregar `opacity: 0.5;`
- `.pd-empty-state p` — aumentar font-size a `0.9375rem`
- Agregar `.pd-empty-sub` class para el subtexto

### Paso 8: Mejorar dark mode

**Cambios en `html.dark` bloque:**
- Reorganizar por secciones (Inputs, Cards, Panels, Chips, Bottom bar, Modals, etc.) como en vr
- Agregar variables `--pd-input-bg`, `--pd-input-border`, `--pd-input-text`, `--pd-input-placeholder`, `--pd-surface`, `--pd-divider`
- Type-specific focus rings para dark mode (stock→indigo, custom→amber, producir→purple, arreglo→rose)
- Dark mode styles para los nuevos `.pd-metodo-chip`
- Asegurar que todos los selectores tengan su contraparte dark

### Paso 9: Agregar animaciones visuales

**Nuevos estilos a agregar:**
- `@keyframes pdItemAppear` — fadeIn + slideDown para items
- `@keyframes pdShake` — shake en errores de validación
- `.pd-item-row.removing` — animación de salida (opacity 0, translateX, max-height collapse)
- `.pd-item-row.shake-error` — aplicar shake animation
- `.pd-btn:active` — ya tiene `scale(.97)`, verificar que `.pd-action-btn:active` tenga `scale(.96)` (ya existe)
- `.pd-add-btn:active` — agregar `scale(.96)` si no existe

### Paso 10: Agregar "Arreglo" button a la fila de add buttons

**Cambio HTML:** Agregar el cuarto botón "Arreglo" en la fila de add buttons (actual línea ~307):
```html
<button type="button" class="pd-add-btn pd-add-btn-arreglo" onclick="openAgregarItemModal('arreglo')">
  <i class="fas fa-tools"></i> Arreglo
</button>
```
Actualizar el grid de 3-columnas a 4-columnas en el responsive breakpoint:
```css
@media(min-width:480px){.pd-add-row{grid-template-columns:repeat(4,1fr)}}
```
**Nota:** Verificar si `initAgregarItemCascada('arreglo')` está soportado.

### Paso 11: Agregar método de pago chips visuales

**CSS nuevo (estilo vr-metodo-chip pero con prefijo pd-):**
```css
.pd-metodo-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 0.375rem;
}
.pd-metodo-chip {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 0.25rem;
  min-width: 2.5rem;
  min-height: 2rem;
  padding: 0.25rem 0.625rem;
  border-radius: 0.5rem;
  border: 1.5px solid #cbd5e1;
  background: #fff;
  color: #475569;
  font-size: 0.75rem;
  font-weight: 700;
  cursor: pointer;
  transition: all var(--t-fast);
  -webkit-tap-highlight-color: transparent;
  touch-action: manipulation;
  user-select: none;
  line-height: 1;
  white-space: nowrap;
}
.pd-metodo-chip:hover { border-color: #6366f1; background: #eef2ff; }
.pd-metodo-chip:active { transform: scale(0.95); }
.pd-metodo-chip.active {
  border-color: #4f46e5;
  background: #4f46e5;
  color: #fff;
  box-shadow: 0 2px 8px rgba(79,70,229,0.25);
}
```

**JS nuevo:**
- Agregar función `initMetodoChips()` que itera cada item-row, encuentra el select `.item-metodo` (o `select[name^="detalle_"]`) y crea chips clickeables que sincronizan con el select oculto.
- Llamar `initMetodoChips()` al final del bloque script existente.
- Usar colores deterministas basados en el nombre del método (misma técnica que `getMetodoColor()` en VR).

**Dark mode (html.dark):**
```css
html.dark .pd-metodo-chip {
  background: #1e293b;
  border-color: #475569;
  color: #94a3b8;
}
html.dark .pd-metodo-chip:hover {
  border-color: #6366f1;
  background: #1e1b4b;
}
html.dark .pd-metodo-chip.active {
  border-color: #6366f1;
  background: #4f46e5;
  color: #fff;
}
```

## Resumen de cambios por archivo

| Archivo | Tipo de cambio |
|---------|---------------|
| `templates/ventas/pedido_detail.html` | Modificar bloque `<style>` (CSS vars, selectores, dark mode, animaciones, metodo chips) |
| `templates/ventas/pedido_detail.html` | Agregar botón "Arreglo" en add buttons row |
| `templates/ventas/pedido_detail.html` | Agregar JS para método de pago chips (`initMetodoChips()`) |
| `templates/ventas/pedido_detail.html` | Modificar `togglePanel()` JS para animación suave |
| `static/css/styles.css` | Sin cambios (solo Tailwind utility classes) |
| `ventas/views.py` (pedido_detail view) | Sin cambios |

## Lo que NO se importa

- Autocompletado de modelos con dropdown (específico de venta_rapida)
- Cascading color+talle chips (específico de venta_rapida)
- Quantity steppers con control de stock (específico de venta_rapida)
- Currency toggle clickeable $/U$S (específico de venta_rapida)
- Bottom sheet para mobile (específico de venta_rapida)
- Image preview con cámara/galería (específico de venta_rapida)
- Error banner/toast de validación (venta_rapida tiene su propio sistema)
- Canal pills horizontales (específico de venta_rapida)
- Seña/restante en bottom bar (específico de lógica VR)

## Riesgos y consideraciones

1. **Compatibilidad con JS existente:** Los cambios en `togglePanel()` para animación suave podrían romper la funcionalidad actual. Probar exhaustivamente.
2. **Dark mode:** Asegurarse de que todos los elementos nuevos (metodo chips, animaciones) tengan su contraparte dark.
3. **Safe areas:** Agregar `env(safe-area-inset-bottom)` es seguro (fallback automático).
4. **Touch target sizes:** Ya están correctos en pd, solo falta agregar propiedades `-webkit-tap-highlight-color` y `touch-action`.
5. **Metodo chips:** Los selects de método de pago en pedido_detail usan `name="detalle_{{ d.pk }}_metodo_pago"`. El JS debe mapear correctamente estos nombres a chips.
