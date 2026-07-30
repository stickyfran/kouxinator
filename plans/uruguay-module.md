# Plan: Módulo Uruguay — Gestión local de camperas (Mobile-First + PWA)

## Resumen

Página 100% mobile-first en `koux.com.ar/uruguay` para gestionar un inventario local de camperas con ventas y cambios. Totalmente aislado del sistema Django — usa sus propias tablas MySQL dentro de la base WordPress. Protegido por PIN (`2003`) cacheado en cookie. Diseñado como PWA para funcionar como app nativa en el celular (instalable, offline-capable).

---

## Principios de diseño mobile-first

- **Touch targets**: mínimo 48×48px en todo elemento interactivo
- **Card layout**: sin tablas horizontales — todo en cards apiladas verticalmente
- **Bottom sheet**: formularios y selectores como bottom sheets que se deslizan desde abajo
- **FAB**: botón de acción flotante para "Agregar modelo"
- **No horizontal scroll**: todo overflowing se maneja con truncado o wrap
- **Fuentes legibles**: 16px mínimo en body, 20px+ en números de stock
- **Feedback táctil**: animaciones sutiles en taps, transiciones de 200ms
- **Dark theme**: fondo oscuro nativo, sin flash blanco al cargar

---

## Arquitectura PWA

```mermaid
flowchart TD
    A[Usuario visita /uruguay] --> B{Cookie koux_uruguay_pin?}
    B -->|No o inválido| C[PIN Gate - Fullscreen]
    C --> D[Teclado numérico táctil]
    D -->|PIN 2003| E[Set cookie 30d + Cache]
    D -->|Mal| F[Shake animation + error]
    F --> D
    B -->|Válido| G[App Shell cargada]
    E --> G
    G --> H[Card List: Modelos con stock]
    G --> I[FAB + Agregar]
    G --> J[Timeline: Historial]
    H -->|Tap Vender| K[Confirma → AJAX venta]
    J -->|Tap Cambiar| L[Bottom Sheet: elegir reemplazo]
    L -->|Confirma| M[AJAX cambio]
    I -->|Tap FAB| N[Bottom Sheet: nuevo modelo]
    N -->|Guarda| O[AJAX crear + incorporación]
```

### Capa PWA

| Elemento | Implementación |
|----------|---------------|
| `manifest.json` | Servido dinámicamente por el plugin en `/wp-json/koux-sync/v1/uruguay-manifest` |
| Service Worker | Registrado inline, cachea shell + fuentes, sirve offline la UI (datos requieren red) |
| `apple-mobile-web-app-*` | Meta tags para standalone mode en iOS (sin barra de navegación) |
| `theme-color` | `#0f0f0f` — evita flash blanco |
| `viewport` | `width=device-width, initial-scale=1.0, viewport-fit=cover` |
| Splash screen | iOS: `apple-touch-startup-image` con fondo #0f0f0f |
| Icono | SVG inline como `apple-touch-icon` (180×180) — letra "U" estilizada |

---

## Tablas MySQL (WordPress)

### `wp_koux_uruguay_modelos`

| Columna | Tipo | Descripción |
|---------|------|-------------|
| id | INT UNSIGNED AUTO_INCREMENT PK | |
| nombre | VARCHAR(100) NOT NULL | Nombre del modelo (ej: "Biker Pro") |
| talle | VARCHAR(10) NOT NULL | Talle (ej: "M", "XL", "UNI") |
| cantidad | INT UNSIGNED NOT NULL DEFAULT 0 | Stock disponible |
| created_at | DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP | |
| updated_at | DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE | |

**UNIQUE KEY**: `(nombre, talle)`

### `wp_koux_uruguay_movimientos`

| Columna | Tipo | Descripción |
|---------|------|-------------|
| id | INT UNSIGNED AUTO_INCREMENT PK | |
| modelo_id | INT UNSIGNED NOT NULL | FK a modelos |
| tipo | ENUM('INCORPORACION','VENTA','CAMBIO') NOT NULL | |
| cantidad | INT UNSIGNED NOT NULL DEFAULT 1 | |
| modelo_relacionado_id | INT UNSIGNED NULL | Para CAMBIO: modelo que vuelve a stock |
| fecha | DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP | |
| notas | TEXT NULL | |

**INDEX**: `(modelo_id, fecha)`, `(tipo, fecha)`

---

## UI Layout (mobile, ~375px width)

```
┌──────────────────────────────────┐
│  🔐 PIN GATE (si no autorizado)  │
│                                  │
│       🧥 Koux Uruguay            │
│                                  │
│    ┌───┐ ┌───┐ ┌───┐            │
│    │ 1 │ │ 2 │ │ 3 │            │
│    └───┘ └───┘ └───┘            │
│    ┌───┐ ┌───┐ ┌───┐            │
│    │ 4 │ │ 5 │ │ 6 │            │
│    └───┘ └───┘ └───┘            │
│    ┌───┐ ┌───┐ ┌───┐            │
│    │ 7 │ │ 8 │ │ 9 │            │
│    └───┘ └───┘ └───┘            │
│         ┌───┐ ┌───┐             │
│         │ 0 │ │ ⌫ │             │
│         └───┘ └───┘             │
│      [  Ingresar  ]             │
└──────────────────────────────────┘

┌──────────────────────────────────┐
│  APP (autenticado)               │
│                                  │
│  🧥 Uruguay            [3 mod.] │
│  ─────────────────────────────── │
│                                  │
│  ┌──────────────────────────┐    │
│  │ Biker Pro                │    │
│  │ Talle M                  │    │
│  │                   ╔════╗ │    │
│  │                   ║ 5  ║ │    │
│  │                   ╚════╝ │    │
│  │ [Editar]      [VENDER]   │    │
│  └──────────────────────────┘    │
│                                  │
│  ┌──────────────────────────┐    │
│  │ Biker Pro                │    │
│  │ Talle L                  │    │
│  │                   ╔════╗ │    │
│  │                   ║ 3  ║ │    │
│  │                   ╚════╝ │    │
│  │ [Editar]      [VENDER]   │    │
│  └──────────────────────────┘    │
│                                  │
│  ─── Historial ───               │
│                                  │
│  ● INCORPORACIÓN                 │
│    Biker Pro M — +2              │
│    15/06/26                      │
│                                  │
│  ▼ VENTA                         │
│    Biker Pro M — -1              │
│    16/06/26     [CAMBIAR]        │
│                                  │
│  ↺ CAMBIO                        │
│    Biker Pro L → Biker Pro M     │
│    17/06/26                      │
│                                  │
│           ┌──────┐               │
│           │  +   │ FAB           │
│           └──────┘               │
└──────────────────────────────────┘
```

### Bottom Sheet (Agregar/Editar modelo)
```
┌──────────────────────────────────┐
│  🧥 Uruguay                      │
│  ─────────────────────────────── │
│  (fondo oscurecido)              │
│                                  │
│  ┌──────────────────────────┐    │
│  │  Nuevo Modelo        ✕   │    │
│  │  ─────────────────────── │    │
│  │                          │    │
│  │  Nombre                  │    │
│  │  ┌──────────────────────┐│    │
│  │  │ Biker Pro            ││    │
│  │  └──────────────────────┘│    │
│  │                          │    │
│  │  Talle                   │    │
│  │  ┌──┐┌──┐┌──┐┌──┐┌───┐ │    │
│  │  │XS││S ││M ││L ││XL │ │    │
│  │  └──┘└──┘└──┘└──┘└───┘ │    │
│  │  ┌───┐┌───┐┌───┐       │    │
│  │  │XXL││3XL││UNI│       │    │
│  │  └───┘└───┘└───┘       │    │
│  │                          │    │
│  │  Cantidad inicial        │    │
│  │  [ - ]  5  [ + ]        │    │
│  │                          │    │
│  │  [      GUARDAR      ]  │    │
│  └──────────────────────────┘    │
└──────────────────────────────────┘
```

---

## Interacciones táctiles

### Venta (flujo simplificado)
1. Usuario toca botón **VENDER** en una card
2. Confirmación: toast "¿Vender 1 Biker Pro M?" con botones [Cancelar] [Confirmar]
3. Al confirmar: AJAX → decrementa stock → si llega a 0, la card se atenúa y muestra "Sin stock"
4. Toast verde "✓ Vendido" + aparece en historial automáticamente
5. La card se actualiza con el nuevo número de stock (animación de scale)

### Cambio (flujo)
1. Usuario va al Historial, toca **CAMBIAR** en una venta
2. Bottom sheet: "Seleccioná el modelo de reemplazo" — lista de modelos con stock > 0
3. Toca el modelo de reemplazo → confirmación
4. AJAX: devuelve stock al original, descuenta del reemplazo, registra CAMBIO
5. Toast: "↺ Cambio realizado: Biker Pro L → Biker Pro M"
6. Cards se actualizan, timeline muestra nueva entrada

### Agregar modelo
1. FAB "+" → bottom sheet con formulario
2. Nombre: input text con autocomplete (sugiere nombres existentes)
3. Talle: chips táctiles (selección única, el seleccionado se ilumina)
4. Cantidad: stepper [ - ] [ N ] [ + ] con botones grandes
5. Guardar → AJAX → cierra sheet → card aparece con animación slide-in
6. Registra automáticamente movimiento INCORPORACION

### Editar modelo
1. Tap en card (o botón Editar) → mismo bottom sheet que Agregar
2. Campos pre-rellenados
3. Solo permite cambiar nombre y talle; la cantidad se maneja con incorporaciones/ventas
4. Guardar → actualiza sin crear movimiento (solo cambia metadata)

---

## Endpoints AJAX

Todos bajo `admin-ajax.php?action=koux_uruguay_*`. Registrados con `wp_ajax_nopriv_*` (público con PIN).

| Action | Método | Body | Respuesta |
|--------|--------|------|-----------|
| `check_pin` | POST | `{pin}` | `{ok: bool}` |
| `get_modelos` | GET | — | `[{id, nombre, talle, cantidad}]` |
| `save_modelo` | POST | `{id?, nombre, talle, cantidad}` | `{ok, id}` — nuevo: registra INCORPORACION |
| `vender` | POST | `{modelo_id}` | `{ok, nueva_cantidad, movimiento_id}` |
| `cambiar` | POST | `{venta_movimiento_id, modelo_reemplazo_id}` | `{ok}` |
| `get_historial` | GET | `{page?, per_page?}` | `[{id, tipo, modelo_nombre, modelo_talle, cantidad, fecha, modelo_rel_nombre, modelo_rel_talle}]` |
| `delete_modelo` | POST | `{modelo_id}` | `{ok}` |
| `get_nombres` | GET | — | `["Biker Pro","Urban",...]` — para autocomplete |

### Seguridad
- **PIN check**: `Koux_Uruguay::verify_pin()` llamado al inicio de cada endpoint
- **nonce**: `wp_create_nonce('koux_uruguay')` embebido en el template, enviado en cada request
- **Validación**: stock ≥ 1 para ventas, modelo existe, cantidades positivas
- **Sanitización**: `sanitize_text_field()`, `intval()`, `absint()`

---

## PWA: Service Worker

Registrado inline en el template (sin archivo separado, como blob). Estrategia:

```javascript
// Cache-first para shell (HTML/CSS/JS inline ya están en el DOM)
// Network-first para datos (AJAX)
// Al estar offline: mostrar UI cached + badge "Sin conexión"
```

- Precachea el manifest y los meta tags
- Intercepta fetch a `admin-ajax.php`: si falla, muestra toast "Sin conexión"
- No cachea respuestas AJAX (datos siempre frescos)
- `theme-color` dinámico: `#0f0f0f`

### Manifest dinámico

Endpoint REST: `GET /wp-json/koux-sync/v1/uruguay-manifest`

```json
{
  "name": "Koux Uruguay",
  "short_name": "Uruguay",
  "start_url": "/uruguay/",
  "display": "standalone",
  "background_color": "#0f0f0f",
  "theme_color": "#0f0f0f",
  "icons": [{ "src": "/wp-json/koux-sync/v1/uruguay-icon", "sizes": "192x192", "type": "image/svg+xml" }]
}
```

---

## Estilos CSS (mobile-first)

```css
/* Variables de diseño */
:root {
  --bg: #0f0f0f;
  --card: #1a1a1a;
  --card-active: #1e1e2e;
  --border: #2d2d2d;
  --text: #e0e0e0;
  --muted: #888;
  --green: #10b981;
  --red: #ef4444;
  --orange: #f59e0b;
  --blue: #3b82f6;
  --radius: 12px;
  --touch-min: 48px;
}

/* Solo mobile: max-width 480px centrado */
/* En desktop: contenedor angosto centrado, no se expande */
body { max-width: 480px; margin: 0 auto; }
```

---

## Archivos

| Archivo | Tipo | Propósito |
|---------|------|-----------|
| `includes/class-uruguay.php` | **Crear** | Lógica: endpoints AJAX, validación PIN, queries SQL |
| `templates/uruguay.php` | **Crear** | Template completo: HTML + CSS inline + JS + SW |
| `koux-flexible-woocommerce-price-sync.php` | **Modificar** | require include, hooks parse_request/template_include, create tables, REST manifest endpoint |

---

## Instalación

1. Actualizar archivos del plugin en el servidor
2. Desactivar y reactivar el plugin → crea tablas automáticamente
3. Visitar `koux.com.ar/uruguay` → ingresar PIN `2003`
4. En iOS: "Compartir" → "Agregar a inicio" → se instala como app standalone
5. En Android: Chrome → "Agregar a pantalla principal"
