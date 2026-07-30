# Roadmap: Venta Rápida — Experiencia Mobile Nativa

## Objetivo

Transformar [`templates/ventas/venta_rapida.html`](../templates/ventas/venta_rapida.html) en una interfaz que se sienta como una app nativa de teléfono para el flujo de venta rápida, manteniendo **cero cambios en el backend** (mismos `name` de inputs, misma semántica de POST).

---

## Diagnóstico Actual

### Lo que ya existe (no romper)

| Funcionalidad | Estado |
|---|---|
| Canal pills con color/porcentaje | ✅ Implementado |
| 4 tipos de items (Stock, Libre, A producir, Arreglo) | ✅ Implementado |
| Autocomplete de modelos con stock en tiempo real | ✅ Implementado |
| Cliente con modos Uruguay/Mayorista/Otro | ✅ Implementado |
| Envío con toggle + costo | ✅ Implementado |
| Seña condicional | ✅ Implementado |
| Imágenes con preview | ✅ Implementado |
| Notas | ✅ Implementado |
| Total estimado en tiempo real | ✅ Implementado |
| Validación JS al submit | ✅ Implementado |
| Prefill MercadoLibre / WooCommerce | ✅ Implementado |
| PrecioFormatter | ✅ Implementado |
| PWA manifest + service worker | ✅ Configurado |
| Bottom nav mobile | ✅ Implementado en `base.html` |
| Sidebar off-canvas mobile | ✅ Implementado en `base.html` |

### Lo que falta para experiencia mobile nativa

| # | Problema | Severidad | Ubicación |
|---|----------|-----------|-----------|
| 1 | **CSS responsive casi inexistente** — solo 2 media queries mínimas (768px, 1023px) | 🔴 Crítico | Líneas 28-30, 371-390 |
| 2 | **Touch targets diminutos** — inputs h-9 (36px), botones compactos, selects pequeños | 🔴 Crítico | Todo el template |
| 3 | **Cards de items no adaptadas** — footer horizontal con 5 controles apiñados que desbordan en pantallas ≤400px | 🔴 Crítico | Líneas 517-535, 1055-1066 |
| 4 | **Panel derecho colapsa debajo** — en mobile, cliente/imágenes/notas quedan como scroll infinito debajo de los items; el usuario pierde contexto | 🟠 Alto | Líneas 550-627 |
| 5 | **Autocomplete no mobile-friendly** — dropdown absoluto posicionado puede quedar fuera de viewport o tapado por el teclado virtual | 🟠 Alto | Líneas 139, 940-1030 |
| 6 | **Bottom bar (Confirmar) compite con bottom nav** — dos barras fijas abajo; la de confirmar se superpone con la navegación móvil | 🟠 Alto | Líneas 631-642, `base.html` 718-751 |
| 7 | **Sin safe-area-inset** en el contenedor principal — el contenido puede quedar debajo del notch/isla dinámica | 🟠 Alto | Layout general |
| 8 | **Canal pills sin scroll horizontal** — en pantallas angostas las pills se apilan o cortan; deberían tener scroll lateral con indicadores | 🟡 Medio | Líneas 477-482 |
| 9 | **Botones "Agregar" muy juntos** — los 4 botones de tipo de item compiten en una fila; en móvil deberían ser más grandes y visibles | 🟡 Medio | Líneas 485-498 |
| 10 | **Dropzone drag & drop no usable en touch** — arrastrar archivos no funciona en mobile; falta botón explícito de cámara/galería | 🟡 Medio | Líneas 606-613 |
| 11 | **Sin feedback háptico ni animaciones** — los items aparecen/desaparecen sin transición; no hay confirmación táctil | 🟡 Medio | JS del template |
| 12 | **Validación de stock poco visible en mobile** — el banner de error está arriba y puede no verse si el usuario scrolleó hacia abajo | 🟡 Medio | Líneas 416-423 |
| 13 | **Sin estado "vacío" claro** — cuando no hay items, el contenedor es solo espacio en blanco | 🟢 Bajo | Línea 501 |
| 14 | **Sin atajos rápidos** — no hay scan de código de barras, ni acceso a cámara, ni búsqueda por voz | 🟢 Bajo | Feature nuevo |
| 15 | **Teclado numérico no optimizado** — los inputs de precio/cantidad no siempre muestran el teclado numérico correcto en todos los dispositivos | 🟢 Bajo | Varios inputs |

---

## Arquitectura Mobile Propuesta

```mermaid
flowchart TB
    subgraph MOBILE["📱 Mobile Layout - Single Column"]
        direction TB
        HEADER["Canal Pills · Scroll horizontal con indicador"]
        ADD["➕ Row de botones: Stock | Libre | Producir | Arreglo"]
        ITEMS["📋 Lista de items (cards full-width apiladas)"]
        ITEM1["Card Item 1: tipo · modelo · chips · cantidad ± · precio · método · 🗑"]
        ITEM2["Card Item 2: ..."]
        SECCIONES["▼ Secciones colapsables"]
        CLIENTE["👤 Cliente · expandible"]
        ENVIO["🚚 Envío · expandible"]
        IMAGENES["🖼 Imágenes · expandible"]
        NOTAS["📝 Notas · expandible"]
        TOTAL["💰 Total + Seña · siempre visible en sticky footer"]
        CONFIRM["✅ Confirmar Venta · botón full-width sticky"]
    end

    MOBILE --> HEADER
    HEADER --> ADD
    ADD --> ITEMS
    ITEMS --> ITEM1
    ITEMS --> ITEM2
    ITEMS --> SECCIONES
    SECCIONES --> CLIENTE
    SECCIONES --> ENVIO
    SECCIONES --> IMAGENES
    SECCIONES --> NOTAS
    SECCIONES --> TOTAL
    TOTAL --> CONFIRM
```

### Diferencias clave desktop vs mobile

| Aspecto | Desktop (≥1024px) | Mobile (<1024px) |
|---|---|---|
| Layout | 2 columnas (items 60% / panel 40%) | 1 columna full-width |
| Panel derecho | Siempre visible | Secciones colapsables tipo acordeón |
| Items | Cards compactas con footer horizontal | Cards full-width con controles verticales |
| Búsqueda modelo | Dropdown overlay | Bottom sheet / modal full-screen |
| Imágenes | Drag & drop zone | Botón "Cámara o Galería" |
| Bottom bar | Sticky bar verde | Sticky bar con safe-area, encima del bottom nav |
| Canal pills | Fila con wrap | Scroll horizontal con fade indicador |
| Navegación | Sidebar izquierdo | Bottom nav (ya implementado) |

---

## Plan de Implementación

### Fase 1: CSS Mobile-First y Touch Targets

#### 1.1 — Sistema de breakpoints y variables mobile
**Archivo:** [`templates/ventas/venta_rapida.html`](../templates/ventas/venta_rapida.html) — bloque `<style>`

- Agregar variables CSS para tamaños de touch target mínimo: `--touch-target: 48px`, `--touch-target-sm: 44px`
- Definir breakpoints consistentes: `640px` (mobile), `768px` (tablet), `1024px` (desktop)
- Agregar `viewport` meta adicional para prevenir zoom en iOS: `maximum-scale=1.0, user-scalable=no` solo en este template (o evaluar impacto)
- Agregar `padding-bottom` y `padding-top` con `env(safe-area-inset-*)`

#### 1.2 — Agrandar todos los touch targets
**Cada input, select, button debe tener mínimo 44px de altura en mobile.**

- Inputs de texto: de `h-9` (36px) → `h-11` (44px) o `h-12` (48px) en mobile
- Selects: mismo aumento
- Botones "Agregar": de `py-2` → `py-3`, texto de `text-xs` → `text-sm`
- Botón × (quitar item): agrandar área de toque con padding fantasma
- Checkbox "Requiere envío": agrandar con label asociado de al menos 44px

#### 1.3 — Ajustar espaciado y tipografía para mobile
- Textos base: mínimo `text-sm` (0.875rem ≈ 14px) para legibilidad
- Espaciado entre items: mantener `space-y-3` pero cards con más padding interno
- Márgenes laterales consistentes con los del sistema (16px estándar mobile)

---

### Fase 2: Layout Mobile — Single Column

#### 2.1 — Convertir `.vr-grid` a single column responsivo
- Mobile: una sola columna, panel derecho se convierte en secciones colapsables debajo de los items
- Tablet (768-1023px): opción de mantener 2 columnas o single column según preferencia
- Desktop (≥1024px): mantener 2 columnas actual

#### 2.2 — Panel derecho → Secciones colapsables (acordeón)
- Cada `vr-panel` (Cliente, Imágenes, Notas) se convierte en un `<details>` o acordeón JS con:
  - Header clickeable con ícono, título, y chevron animado
  - Body colapsable con animación de altura
  - Estado "completado": badge que indica si ya tiene datos (cliente lleno, imágenes cargadas, notas escritas)
- Orden mobile: Cliente → Envío → Imágenes → Notas

#### 2.3 — Sticky footer con total + confirmar
- Barra fija abajo que muestra: Total | Seña (si aplica) | [Confirmar Venta]
- Debe quedar **encima** del bottom-nav (z-index más alto durante la venta)
- Al hacer scroll, la barra se mantiene visible
- En mobile, considerar ocultar temporalmente el bottom-nav durante el flujo de venta rápida para dar más espacio

---

### Fase 3: Rediseño de Item Cards para Mobile

#### 3.1 — Card layout vertical en mobile
Cada item card en mobile:
```
┌─────────────────────────────────┐
│ 🔵 STOCK                    ✕  │  ← Header: tipo + botón quitar
├─────────────────────────────────┤
│ Modelo seleccionado             │
│ [Nike Air] [Negro] [L]         │  ← Chips del modelo
├─────────────────────────────────┤
│ Cantidad:  [–]  2  [+]         │  ← Stepper en vez de input numérico
│ Precio:     $[  8.000  ]       │  ← Input grande
│ Pago:  [Efectivo ▼]  ARS/USD   │  ← Selects en fila
└─────────────────────────────────┘
```

#### 3.2 — Quantity stepper en vez de input numérico
- Reemplazar `<input type="number">` por botones `–` / `+` con el número en el medio
- Los botones deben tener mínimo 44×44px de área táctil
- Rápido: mantener presionado para incremento rápido
- El input hidden de cantidad se actualiza automáticamente

#### 3.3 — Swipe to delete
- En mobile, permitir deslizar la card hacia la izquierda para revelar botón "Eliminar"
- Usar `touch-action: pan-y` y detectar swipe horizontal
- Animación de salida con slide + fade
- Mantener el botón × visible también como alternativa

#### 3.4 — Estado vacío y placeholder
- Cuando no hay items: mostrar estado vacío con ilustración/ícono y texto "Agregá productos usando los botones de arriba"
- Cada card nueva aparece con animación `slideDown` + `fadeIn`

---

### Fase 4: Búsqueda de Modelos Mobile-Native

#### 4.1 — Bottom Sheet para selección de modelo
- En mobile, al hacer focus en el input de búsqueda, abrir un **bottom sheet** (panel que desliza desde abajo) que ocupa ~70% de la pantalla
- El bottom sheet contiene:
  - Input de búsqueda con autofocus
  - Lista de resultados con scroll
  - Cada resultado: fila grande (≥48px) con nombre · color · talle · stock · género
- Al seleccionar, el sheet se cierra con animación y se completa la card
- backdrop semitransparente detrás del sheet

#### 4.2 — Teclado y viewport handling
- Al abrir el bottom sheet, el teclado empuja el sheet hacia arriba
- Usar `visualViewport` API para ajustar la posición
- Prevenir que el focus del input haga scroll no deseado
- Cerrar el sheet al hacer tap en el backdrop o al presionar Escape/Back

#### 4.3 — Mantener autocomplete desktop actual
- En desktop/tablet (≥768px), mantener el dropdown actual (ya funciona bien)
- La lógica de `createAutocomplete()` se bifurca según viewport:
  - Mobile: abre bottom sheet
  - Desktop: usa dropdown absoluto

---

### Fase 5: Canal Pills Mobile

#### 5.1 — Scroll horizontal con indicadores
- Las pills de canal en un contenedor con `overflow-x: auto` y `scroll-snap-type: x mandatory`
- Ocultar scrollbar con CSS pero mantener funcionalidad
- Indicador visual de que hay más pills (fade gradient en los bordes, dots)
- La pill activa hace `scrollIntoView` si está fuera de vista

#### 5.2 — Alternativa: dropdown en pantallas muy chicas
- Si el ancho es < 360px y hay muchos canales, usar un `<select>` estilizado en vez de pills
- El select debe mantener el color del canal seleccionado

---

### Fase 6: Imágenes — Mobile Camera/Gallery

#### 6.1 — Reemplazar dropzone por botones nativos en mobile
- En mobile: dos botones grandes
  - 📷 **Cámara** — abre cámara nativa (`capture="environment"`)
  - 🖼 **Galería** — abre selector de imágenes
- Usar `<input type="file" accept="image/*" capture="environment">` para cámara
- En desktop: mantener dropzone con drag & drop

#### 6.2 — Preview optimizado para mobile
- Grid de 2 columnas en vez de 3 (miniaturas más grandes)
- Cada thumbnail con botón × para quitar (touch target ≥44px)
- Contador visible: "3 imágenes"

---

### Fase 7: Cliente Mobile

#### 7.1 — Panel colapsable con indicador de estado
- Header: "👤 Cliente" + badge si está completo (ej: "✓ Completo")
- Expandido por defecto si el canal requiere cliente (Mayorista)
- Colapsado por defecto si es venta rápida local

#### 7.2 — Autocompletar cliente mayorista
- Select con búsqueda inline (tipo search en el select)
- Al seleccionar, animar los campos que se autocompletan

#### 7.3 — Campos simplificados
- En mobile, formulario vertical (no grid de 2 columnas)
- Placeholder más descriptivos
- `autocomplete` attributes correctos para que el browser sugiera datos

---

### Fase 8: Validación y Errores Mobile

#### 8.1 — Toast en vez de banner superior
- En mobile, los errores de validación deberían mostrarse como **toast** (snackbar) abajo, cerca del botón confirmar
- El toast desaparece después de unos segundos o al hacer tap
- Alternativa: banner sticky arriba que sigue al hacer scroll (ya existe pero hay que hacerlo sticky)

#### 8.2 — Highlight + shake en cards con error
- Las cards con error hacen animación shake
- Borde rojo pulsante
- El mensaje de error específico aparece inline en la card (ya implementado, mantener)

#### 8.3 — Scroll al primer error
- Al hacer submit con errores, scrollear automáticamente al primer item con error
- Si es error de stock, scrollear al banner (ahora sticky)

---

### Fase 9: Animaciones y Micro-interacciones

#### 9.1 — Transiciones de items
- Agregar item: slideDown + fadeIn (300ms ease-out)
- Quitar item: slideUp + fadeOut (200ms ease-in), luego remover del DOM
- Cambiar cantidad: pulse suave en el total

#### 9.2 — Feedback de total
- El total hace un "pop" suave (scale 1.05 → 1.0) cuando cambia
- Color del total cambia momentáneamente (flash verde si sube, flash neutro si baja)

#### 9.3 — Secciones colapsables
- Transición de altura con `max-height` animado
- Chevron rota 180° al expandir

#### 9.4 — Bottom sheet
- Slide up desde abajo con spring animation (cubic-bezier)
- Backdrop fade in/out

---

### Fase 10: PWA y Offline

#### 10.1 — Cacheo de datos para venta rápida
- El endpoint `api_stock_summary` ya devuelve stock para cache offline
- Service worker debe cachear este endpoint para uso offline
- Al estar offline, mostrar indicador sutil "Modo offline — stock puede variar"

#### 10.2 — Ícono de instalación
- La app ya tiene manifest y es instalable
- Agregar prompt "Instalar app" si no está instalada (beforeinstallprompt)
- La venta rápida es el caso de uso principal para la PWA

#### 10.3 — Skeleton loading
- Mientras cargan los datos de modelos/stock, mostrar skeleton cards
- Evitar layout shift (usar tamaños fijos para skeletons)

---

### Fase 11: Atajos y Productividad Mobile (Opcional)

#### 11.1 — Acceso rápido desde pantalla principal
- Atajo en el bottom-nav: botón central "+" flotante para "Nueva Venta"
- Deep link: `koux://venta-rapida` (si se implementa URL scheme)

#### 11.2 — NFC / QR scan para cliente mayorista
- Si el dispositivo soporta NFC, leer tag de cliente
- Escanear QR de orden física

#### 11.3 — Voice input para notas
- Botón de micrófono en el campo notas para dictado por voz
- Usar Web Speech API cuando esté disponible

---

## Resumen de Fases y Dependencias

```mermaid
flowchart LR
    F1["Fase 1\nCSS Mobile-First\n+ Touch Targets"] --> F2["Fase 2\nLayout Single Column"]
    F1 --> F3["Fase 3\nItem Cards Mobile"]
    F2 --> F4["Fase 4\nBottom Sheet\nBúsqueda"]
    F2 --> F5["Fase 5\nCanal Pills\nMobile"]
    F2 --> F6["Fase 6\nImágenes\nMobile"]
    F2 --> F7["Fase 7\nCliente\nMobile"]
    F2 --> F8["Fase 8\nValidación\nMobile"]
    F3 --> F4
    F9["Fase 9\nAnimaciones"] --> F3
    F9 --> F4
    F9 --> F8
    F10["Fase 10\nPWA Offline"]
    F11["Fase 11\nAtajos\nOpcional"]
```

- **Fases 1-3**: Críticas, habilitan el resto. Sin touch targets y layout mobile, nada funciona.
- **Fases 4-8**: Independientes entre sí una vez completadas F1-F3. Pueden implementarse en paralelo.
- **Fase 9**: Depende de F3, F4, F8 (anima lo que ya existe).
- **Fase 10**: Independiente. Mejora incremental PWA.
- **Fase 11**: Opcional, último priority.

---

## Verificación por Dispositivo

Al finalizar cada fase, probar en:

| Dispositivo | Ancho | SO |
|---|---|---|
| iPhone SE | 375px | iOS Safari |
| iPhone 14 Pro | 393px | iOS Safari (notch dinámico) |
| Samsung Galaxy S23 | 360px | Android Chrome |
| iPad Mini | 768px | iPadOS Safari |
| Desktop | 1440px | Chrome/Firefox |

---

## Reglas de Oro (No Negociables)

1. **Cero cambios en el backend** — los `name` de los inputs del POST no se tocan
2. **Misma semántica de datos** — el servidor recibe exactamente lo mismo que hoy
3. **Progressive Enhancement** — el formulario debe ser funcional incluso sin JS (degradación elegante)
4. **Touch target ≥ 44px** — todo elemento interactivo en mobile
5. **Safe areas respetadas** — `env(safe-area-inset-*)` en todos los elementos fijos
6. **No scroll horizontal** — excepto en pills de canal (que es intencional con indicadores)
7. **Dark mode compatible** — probar todos los cambios en tema oscuro
