# Plan: Rediseño de `pedido_detail` con el sistema de diseño de `venta_rapida`

## Objetivo

Reimplementar el template [`templates/ventas/pedido_detail.html`](../templates/ventas/pedido_detail.html) (2757 líneas) aplicando el mismo sistema de diseño visual usado en [`templates/ventas/venta_rapida.html`](../templates/ventas/venta_rapida.html) (3807 líneas). El view [`ventas/views.py:pedido_detail`](../ventas/views.py:1105) **no requiere cambios** — ya provee todos los datos de contexto necesarios.

## Arquitectura de diseño: `venta_rapida` como referencia

El sistema de diseño de `venta_rapida` se basa en:

1. **CSS Custom Properties** (`:root { --vr-* }`) — tokens de diseño consistentes
2. **Grid 2-columnas** (`.vr-grid`) — contenido principal a la izquierda, sidebar a la derecha
3. **Cards de items** (`.item-row`) — reemplazan tablas, con header/body/footer tipificados por color
4. **Paneles colapsables** (`.vr-panel`) — secciones con toggle
5. **Touch targets** — mínimo 44px para todo elemento interactivo
6. **Barra inferior fija** (`.vr-bottom-bar`) — acciones siempre visibles
7. **Dark mode** — overrides completos con `html.dark`
8. **Mobile-first** — responsive con breakpoints en 480px, 640px, 768px, 1024px

## Layout objetivo

```mermaid
graph TD
    subgraph "pedido_detail NEW layout"
        HEADER["HEADER CARD - full width<br/>#Pedido, Canal pill, Estado pill, Cliente badge<br/>Montos: Pagado / Restante / Moneda<br/>Botones: Entregado, Cambio, Remito, Eliminar"]
        GRID["vr-grid: 2 columnas"]
        LEFT["COLUMNA IZQUIERDA"]
        RIGHT["COLUMNA DERECHA - sidebar"]
        ITEMS["Item Cards<br/>(.item-row type-stock/producir/arreglo)<br/>+ Add buttons row"]
        TOTAL["Total + Sena row"]
        CAMBIOS["Cambio Section<br/>+ Camperas cambiadas"]
        ENVIO["Flujo de Envio<br/>Timeline + Correo + Next Steps"]
        DATOS["Datos del Pedido panel<br/>Canal, Cliente, Contacto, Envio"]
        PAGOS["Pagos panel<br/>Lista + Form agregar"]
        IMAGENES["Imagenes panel"]
        NOTAS_PANEL["Notas panel"]
        FISCAL["FISCAL panel - full width"]
        HISTORIAL["HISTORIAL panel - full width"]
        ML_CLAIMS["ML CLAIMS panel - full width"]
        BOTTOM["BOTTOM BAR fixed<br/>Guardar pedido / Refrescar Correo / Etiqueta"]
    end

    HEADER --> GRID
    GRID --> LEFT
    GRID --> RIGHT
    LEFT --> ITEMS
    LEFT --> TOTAL
    LEFT --> CAMBIOS
    LEFT --> ENVIO
    RIGHT --> DATOS
    RIGHT --> PAGOS
    RIGHT --> IMAGENES
    RIGHT --> NOTAS_PANEL
    GRID --> FISCAL
    FISCAL --> HISTORIAL
    HISTORIAL --> ML_CLAIMS
    ML_CLAIMS --> BOTTOM
```

## Plan de trabajo paso a paso

### Paso 1: Reimplementar el bloque CSS

Migrar de Tailwind inline a sistema de custom properties como en `venta_rapida.html:8-1761`.

**Archivo:** [`templates/ventas/pedido_detail.html`](../templates/ventas/pedido_detail.html) — bloque `<style>` existente

- Definir variables `:root { --vr-* }`:
  - `--vr-type-stock` / `--vr-type-stock-bg` (indigo)
  - `--vr-type-custom` / `--vr-type-custom-bg` (amber)
  - `--vr-type-producir` / `--vr-type-producir-bg` (purple)
  - `--vr-type-arreglo` / `--vr-type-arreglo-bg` (rose)
  - `--touch-sm: 44px`, `--touch-md: 48px`, `--touch-lg: 56px`
  - `--r-card: 0.875rem`, `--r-btn: 0.625rem`, `--r-input: 0.625rem`
  - `--t-fast: 0.15s ease`, `--t-normal: 0.25s ease`, `--t-slow: 0.35s cubic-bezier(0.4, 0, 0.2, 1)`
- Fix `body #app-main > section` para `contain: layout style` y `content-visibility: visible` (necesario para position:fixed en bottom bar)
- Clases base: `.vr-input`, `.vr-select`, `.vr-btn`
- Clases de cards: `.item-row`, `.card-header`, `.card-body`, `.card-footer`
- Clases de paneles: `.vr-panel`, `.vr-panel-header`, `.vr-panel-body`, `.vr-panel-body-inner`
- Grid: `.vr-page`, `.vr-grid`
- Add buttons: `.vr-add-row`, `.vr-add-btn`, variantes de color
- Bottom bar: `.vr-bottom-bar` con `.vr-total-section`, `.vr-confirm-btn`
- Dark mode: `html.dark` overrides completos
- Animaciones: `itemAppear`, `shake`, `pop` para el total

### Paso 2: Rediseñar el Header del pedido

**Ubicación actual:** [`pedido_detail.html:8-94`](../templates/ventas/pedido_detail.html:8)

Cambios:
- Mantener wrapper `bg-white rounded-2xl shadow-sm border border-slate-200 p-6 mb-6` (consistente con vr-panels)
- Los badges de canal, estado, cliente → usar mismo estilo de `.canal-pill` con `border-radius: 9999px`, padding 8px 16px
- Montos (Pagado / Restante / Pagado completo) → badges con iconos, mismo formato
- Moneda breakdown → mantener como está (info sutil)
- Botones de acción (Marcar como entregado, Cambio, Remito, Eliminar) → estilo `.vr-btn` con `min-height: var(--touch-md)` y `border-radius: var(--r-btn)`

### Paso 3: Convertir tabla de items a sistema de cards

**Ubicación actual:** [`pedido_detail.html:96-294`](../templates/ventas/pedido_detail.html:96)

La tabla actual (lines 110-265) se reemplaza completamente por cards `.item-row`:

Cada item se renderiza como:
```html
<div class="item-row type-stock|type-producir|type-arreglo">
  <div class="card-header">
    <i class="fas fa-box|fa-industry|fa-tools"></i> Stock|A Producir|Arreglo
    <!-- badge de producción: fechas de corte/confección/stock/vendido -->
    <button class="btn-remove-item"><i class="fas fa-times"></i></button>
  </div>
  <div class="card-body">
    <!-- Modelo: nombre, talle, color como vr-chip -->
    <!-- Unidad #, link a historial -->
    <!-- Notas de producción (si existen) -->
    <!-- Costos manuales (collapsible dentro de la card) -->
  </div>
  <div class="card-footer">
    <!-- Precio final cobrado (editable si tiene permiso) -->
    <!-- Método de pago / Moneda (selects inline) -->
    <!-- Acciones: Arreglo, Enviar a Corte, Reasignar Taller, Quitar -->
  </div>
</div>
```

- **type-stock**: borde `#c7d2fe`, header fondo `#eef2ff` (indigo) — items normales con unidad en stock
- **type-producir**: borde `#d8b4fe`, header fondo `#faf5ff` (purple) — items pendientes o en producción
- **type-arreglo**: borde `#fecdd3`, header fondo `#fff1f2` (rose) — items de tipo arreglo
- Los chips de producción (Cortada, Confeccionada, Stock, Vendida) se mueven al card-header como badges inline

Total + Seña: mantener al pie de los items, adaptado al estilo de la barra inferior de venta_rapida

### Paso 4: Implementar layout grid de 2 columnas

**Nuevo:** wrapper `.vr-page` + `.vr-grid`

```
<div class="vr-page">
  <!-- Header (full width, fuera del grid) -->
  <div class="vr-grid">
    <!-- LEFT COLUMN -->
    <div class="space-y-3">
      <!-- Add buttons row (.vr-add-row) -->
      <!-- Items container -->
      <!-- Total + Seña -->
      <!-- Cambio section -->
      <!-- Flujo de Envío -->
    </div>
    <!-- RIGHT COLUMN (sidebar, 360px en desktop) -->
    <div class="space-y-3">
      <!-- Paneles colapsables -->
    </div>
  </div>
  <!-- Secciones full-width debajo del grid -->
</div>
```

### Paso 5: Paneles colapsables para el sidebar derecho

Usar el patrón `.vr-panel` de venta_rapida (lines 1947-2040):

#### Panel: Datos del Pedido
- **Cliente:** Select de canal + cliente mayorista (con toggle Uruguay). Mismo JS de `venta_rapida` para mostrar/ocultar según el canal.
- **Contacto:** Nombre comprador, teléfono, dirección, localidad (inputs con clase `.vr-client-field`)
- **Envío:** Checkbox "Requiere envío" + campo costo de envío
- **Estado logístico:** Select o badge del estado actual
- Todo esto se mantiene dentro del `<form id="pedidoEditForm">` existente

#### Panel: Pagos
- Lista de pagos existentes como cards compactas
- Formulario para agregar pago (monto, método, moneda, nota) — adaptado a `.vr-input` y `.vr-select`

#### Panel: Imágenes
- Migrar el contenido actual del include `pedido_imagenes_notas_grid.html` aquí
- Grid de thumbnails con hover para eliminar
- Upload (dropzone o botón)

#### Panel: Notas
- Textarea con las notas del pedido
- Si tiene permisos de edición, editable dentro del form

**Nota:** El include [`pedido_imagenes_notas_grid.html`](../templates/ventas/includes/pedido_imagenes_notas_grid.html) actualmente es un grid de 2 columnas (notas | imágenes). Con el nuevo diseño, cada uno va en su propio panel colapsable dentro del sidebar. Este include se puede eliminar o simplificar.

### Paso 6: Rediseñar sección de Cambio y Camperas cambiadas

**Ubicación actual:** [`pedido_detail.html:448-526`](../templates/ventas/pedido_detail.html:448)

- **Camperas cambiadas:** Convertir la tabla en una lista de cards pequeñas (estilo item-row compacto, tipo "cambio" con color amber/orange)
- **Formulario de Cambio:** Mantener el select de unidad de reemplazo + notas + botón. Adaptar a `.vr-input`, `.vr-select`, `.vr-btn`.

### Paso 7: Rediseñar Flujo de Envío

**Ubicación actual:** [`pedido_detail.html:528-872`](../templates/ventas/pedido_detail.html:528)

Esta es la sección más compleja. Componentes:

1. **Header del envío:** Mantener el gradiente condicional según estado, pero con padding reducido y estilo vr-panel
2. **Timeline horizontal:** Los steps actuales (`.flex items-start gap-0`) funcionan bien visualmente. Adaptar los círculos e iconos a los tokens de color de vr.
3. **Seguimiento Correo Argentino:** Convertir cada `.correo-movimiento-card` en una card `.item-row` con header que muestre el nro de seguimiento y estado. Los eventos colapsables se mantienen.
4. **Siguientes pasos:** Los forms de transición actuales (`.rounded-xl border-2 p-4`) ya tienen un estilo card-like. Ajustar a `.vr-btn` y espaciado consistente.

### Paso 8: Rediseñar secciones inferiores (full-width)

Estas secciones van **debajo del grid**, ocupando ancho completo:

- **Comprobante Fiscal** (lines 874-923): Convertir a `.vr-panel` con header "Comprobante Fiscal". Los datos (CAE, vencimiento, estado, total) se muestran como pares label/valor.
- **Historial del pedido** (lines 925-1010): Convertir a `.vr-panel`. La lista de cambios con diffs (old → new) ya tiene formato de cards; adaptar espaciado y tipografía.
- **Historial de precios** (lines 980-1008): La tabla actual → lista de items compacta o mantener tabla con estilo vr.
- **ML Claims** (lines 1012-1044): Convertir a `.vr-panel` con borde amber.

### Paso 9: Barra inferior fija

**Reemplaza** el bloque `floating_buttons` actual (lines 1048-1220).

```html
<div class="vr-bottom-bar" id="vrBottomBar">
  <div class="vr-total-section">
    <div class="vr-total-label">Pedido #{{ pedido.pk }}</div>
    <div class="vr-total-amount">${{ pedido.monto_total|pesos }}</div>
    <div class="vr-item-count">{{ detalles|length }} items</div>
  </div>
  <!-- Botones de acción contextuales -->
  <div class="flex items-center gap-2">
    {% if 'ventas.editar' in user_permisos %}
    <button type="submit" form="pedidoEditForm" class="vr-confirm-btn">
      <i class="fas fa-save"></i> Guardar pedido
    </button>
    {% endif %}
    <!-- Refrescar Correo, Generar etiqueta, etc. -->
  </div>
</div>
```

**Importante:** La barra debe usar `position: fixed` con `left: calc(var(--sidebar-offset) + 1rem)` para respetar el sidebar de la app. Los FABs individuales actuales se consolidan en esta barra.

### Paso 10: Rediseñar modales

Los modales actuales (lines 1422-2757) mantienen su funcionalidad pero se ajustan estéticamente:

- **arreglo-modal** (line 1425): Select taller + textarea notas. Ajustar inputs a `.vr-input`, `.vr-select`.
- **convertir-arreglo-modal** (line 1469): Similar, adaptar a vr classes.
- **reasignar-taller-modal** (line 1518): Adaptar.
- **enviar-corte-modal** (line 1565): Adaptar.
- **delete-modal** (line 1606): Adaptar.
- **agregar-item-modal** (line 1654): Este es el más complejo. Mantiene la funcionalidad de cascada (modelo → talle → color) pero con los inputs/selects de venta_rapida. Ya existe una implementación similar en el JS de venta_rapida (bottom sheet).
- **correo-etiqueta-modal** (line 2512): Adaptar.

### Paso 11: Migrar JavaScript

El JS actual (lines 1222-1420) maneja:
- `refreshAllCorreo()` — consultar Correo Argentino para todos los tracking numbers
- `sugerirAccionTracking()` — sugerir acción según el estado del tracking
- `getCookie()` — helper para CSRF
- `escapeHtml()` — helper
- `showCorreoToast()` — toast notifications

Este JS debe **mantenerse funcional** pero adaptarse a los nuevos selectores de clase si cambian (ej: `.correo-movimiento-card` → nuevos selectores).

Adicionalmente, el JS del modal `agregar-item-modal` (que está más abajo en el archivo, ~line 1654+) debe revisarse para compatibilidad con las nuevas clases.

### Paso 12: Include `pedido_imagenes_notas_grid.html`

**Archivo:** [`templates/ventas/includes/pedido_imagenes_notas_grid.html`](../templates/ventas/includes/pedido_imagenes_notas_grid.html)

Con el nuevo diseño, las imágenes y notas van en paneles separados en el sidebar derecho. Este include se puede:
- Opción A: Eliminar y mover su contenido inline al template principal
- Opción B: Refactorizarlo en dos includes separados (`pedido_imagenes_panel.html`, `pedido_notas_panel.html`)
- Opción C: Mantenerlo pero adaptado al estilo vr-panel

**Recomendación:** Opción A — inline en el template principal simplifica el mantenimiento.

### Paso 13: Verificar URLs, formularios y acciones

**No se requieren cambios en:**
- [`ventas/urls.py`](../ventas/urls.py) — las rutas existentes se mantienen
- [`ventas/views.py`](../ventas/views.py) — `pedido_detail` ya provee todo el contexto
- Los handlers POST (enviar a arreglo, cambiar precio, eliminar item, etc.) — redirigen a `pedido_detail` que sigue siendo la misma vista

**Verificar:**
- Todos los `{% url 'ventas:...' %}` sigan apuntando correctamente
- Los `name="..."` de los inputs en forms coincidan con lo que esperan los views POST
- Los IDs usados en JS (`pedidoEditForm`, etc.) se mantengan

### Paso 14: Responsive design

| Breakpoint | Comportamiento |
|---|---|
| < 480px | Grid → 1 columna. Sidebar debajo del contenido. Cards de items full-width. Bottom bar compacta. |
| 480-640px | Add buttons en 4 columnas. Cards con footer horizontal. |
| 640-768px | Sidebar en 2 columnas. |
| 768-1024px | Layout similar a tablet. |
| ≥ 1024px | Grid 2 columnas (1fr + 360px). Sidebar sticky. Bottom bar con padding amplio. |

### Paso 15: Dark mode

Asegurar que todas las nuevas clases tengan overrides en `html.dark`:
- `.item-row.type-stock|type-custom|type-producir|type-arreglo` → fondos oscuros
- `.vr-panel` → `background: var(--vr-panel-bg)`, `border-color: var(--vr-panel-border)`
- `.vr-input`, `.vr-select` → fondos y bordes oscuros, texto claro
- `.vr-bottom-bar` → mantener el gradiente verde (es un elemento de marca)
- `.card-header` → bordes inferiores con color de divider oscuro
- `.vr-chip` → `background: #334155`, `color: #cbd5e1`

## Archivos a modificar

| Archivo | Tipo de cambio |
|---|---|
| [`templates/ventas/pedido_detail.html`](../templates/ventas/pedido_detail.html) | **Reescritura completa** (~2757 → ~2500 líneas estimadas) |
| [`templates/ventas/includes/pedido_imagenes_notas_grid.html`](../templates/ventas/includes/pedido_imagenes_notas_grid.html) | **Inline en el template principal** o refactorizado |

## Archivos que NO se modifican

- [`ventas/views.py`](../ventas/views.py) — sin cambios requeridos
- [`ventas/urls.py`](../ventas/urls.py) — sin cambios requeridos
- [`ventas/models.py`](../ventas/models.py) — sin cambios requeridos
- [`ventas/forms.py`](../ventas/forms.py) — sin cambios requeridos

## Riesgos y consideraciones

1. **Tamaño del template**: `pedido_detail.html` tiene 2757 líneas. La reescritura es un cambio grande; se recomienda hacer commits frecuentes.
2. **JS existente**: Hay ~200 líneas de JavaScript inline que dependen de selectores DOM específicos. Cualquier cambio en clases/IDs requiere actualizar el JS.
3. **Formularios anidados**: El `pedidoEditForm` abarca múltiples secciones. Con el layout grid, hay que asegurar que todos los inputs con `form="pedidoEditForm"` estén correctamente asociados.
4. **Modales**: Los 7 modales actuales deben preservar su funcionalidad. Si se mueven fuera del `{% block content %}` (como en venta_rapida), verificar que el `contain: paint` no los afecte.
5. **Permisos**: Las condiciones `{% if 'ventas.editar' in user_permisos %}` y similares deben mantenerse.
6. **Compatibilidad mobile**: El timeline horizontal de envío puede ser problemático en pantallas pequeñas; considerar una versión vertical en mobile.
