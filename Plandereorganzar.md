# Roadmap: Reorganización de Ajustes — Separación SPA+Theme vs Koux Flexible

## Contexto

Actualmente, **toda la configuración del sistema vive en un solo template** ([ajustes.html](file:///home/kes/Documentos/Programando/kouxflexible/kouxinator/templates/produccion/ajustes.html), ~950 líneas) y una sola view ([views.py:463](file:///home/kes/Documentos/Programando/kouxflexible/kouxinator/produccion/views.py#L460-L608)). Los ajustes están mezclados: branding/apariencia, fiscal, integraciones, remito, formato de precios, usuarios/roles, notificaciones, Google Sheets, y producción. Además, el modelo `ConfiguracionSistema` con campos de **theme/branding** (logo, favicon, colores sidebar, nombre app) está acoplado en [produccion/models.py](file:///home/kes/Documentos/Programando/kouxflexible/kouxinator/produccion/models.py#L1180-L1284) junto con modelos de negocio.

### Problema clave

A futuro, el **SPA + Theme** (base.html, sidebar, dark mode, branding, colores, PWA, View Transitions) se va a reutilizar como theme para otras páginas. Necesita estar **completamente desacoplado** de la lógica de negocio de Koux (producción, ventas, fiscal, integraciones).

---

## Diagnóstico: Estado actual

### Archivos involucrados

```mermaid
graph TD
    A["produccion/views.py<br>ajustes() — 1 sola view"] --> B["templates/produccion/ajustes.html<br>~950 líneas, todo mezclado"]
    A --> C["produccion/models.py<br>ConfiguracionSistema<br>ConfiguracionIntegraciones<br>ConfiguracionGSheets"]
    D["koux_flexible/context_processors.py"] --> E["branding_context()<br>user_role_context()<br>talleres_context()<br>nav_badges_context()<br>vapid_context()"]
    F["koux_flexible/middleware.py"] --> G["HtmlMinifyMiddleware"]
    H["templates/base.html<br>~1455 líneas<br>SPA shell completo"]
```

### Secciones actuales en ajustes.html (todas en una sola página)

| Sección | Líneas | Categoría |
|---|---|---|
| Gestión Fiscal | 10-117 | 🏢 Koux Business |
| Economía / Indicadores (Dólar) | 118-136 | 🏢 Koux Business |
| Ventas (canales, estados, envíos) | 137-194 | 🏢 Koux Business |
| Producción (talleres, modelos, insumos) | 195-270 | 🏢 Koux Business |
| Google Sheets | 272-289 | 🔌 Integración |
| Notificaciones | 290-305 | 🏢 Koux Business |
| Usuarios y Roles | 306-355 | 👤 Sistema |
| **Branding / Apariencia** | 356-445 | 🎨 **SPA + Theme** |
| Remito | 446-494 | 🏢 Koux Business |
| Formato de Precios | 495-539 | 🏢 Koux Business |
| Zona de Peligro (Integraciones) | 540-946 | 🔌 Integración |

---

## Propuesta: Arquitectura nueva

### Principio: 2 mundos separados

```mermaid
graph LR
    subgraph "🎨 SPA + Theme<br>(reutilizable para otros proyectos)"
        T1["Branding<br>Logo, favicon, nombre app"]
        T2["Colores del Sidebar<br>10 color pickers"]
        T3["Dark Mode / Light Mode"]
        T4["PWA Config<br>Manifest, SW, icons"]
        T5["Layout<br>Sidebar collapse, responsive"]
    end

    subgraph "🏢 Koux Flexible<br>(lógica de negocio)"
        K1["Fiscal"]
        K2["Ventas"]
        K3["Producción"]
        K4["Integraciones"]
        K5["Usuarios/Roles"]
        K6["Notificaciones"]
        K7["Formato/Economía"]
        K8["Remito"]
        K9["Google Sheets"]
    end
```

---

## Proposed Changes

### Fase 1: Refactor de Models — Extraer Theme a su propio modelo

#### [MODIFY] [models.py](file:///home/kes/Documentos/Programando/kouxflexible/kouxinator/produccion/models.py)

**Crear un nuevo modelo `ConfiguracionTheme`** (singleton) con todos los campos de branding/apariencia que hoy están en `ConfiguracionSistema`:

- `nombre_app` → mover a `ConfiguracionTheme`
- `logo` → mover a `ConfiguracionTheme`
- `favicon` → mover a `ConfiguracionTheme`
- `sidebar_color_*` (10 campos) → mover a `ConfiguracionTheme`

`ConfiguracionSistema` queda solo con campos de **negocio**:
- `formato_precio`
- `margen_objetivo`
- `remito_titulo`, `remito_telefono`, `remito_email`, `remito_direccion`

> [!IMPORTANT]
> Se necesita una **migración de datos** que copie los valores actuales de `ConfiguracionSistema` a `ConfiguracionTheme` antes de eliminar los campos del modelo original. Esto se hará en 2 migraciones: (1) crear modelo nuevo + copiar datos, (2) eliminar campos viejos.

---

### Fase 2: Nueva interfaz de navegación — Settings Hub con tabs/subrutas

#### [NEW] Estructura de URLs para Ajustes

En lugar de una sola URL `/produccion/ajustes/`, crear un **hub de ajustes con subrutas**:

```
/ajustes/                         → Hub principal (índice visual)
/ajustes/apariencia/              → 🎨 SPA+Theme (branding, colores, PWA)
/ajustes/fiscal/                  → 🏢 Fiscal (links a config fiscal)
/ajustes/ventas/                  → 🏢 Ventas (canales, estados, envíos)
/ajustes/produccion/              → 🏢 Producción (talleres, modelos, insumos)
/ajustes/economia/                → 💰 Economía (dólar, formato precios, margen)
/ajustes/remito/                  → 📄 Remito (datos del remito)
/ajustes/notificaciones/          → 🔔 Notificaciones
/ajustes/usuarios/                → 👤 Usuarios y Roles
/ajustes/integraciones/           → 🔌 Integraciones (WooCommerce, ML, Correo)
/ajustes/exportaciones/           → 📊 Google Sheets + Exportaciones
```

> [!NOTE]
> Las URLs actuales (`/produccion/ajustes/`) seguirán funcionando vía redirect para no romper bookmarks.

---

### Fase 3: Templates — Diseño visual con navegación lateral

#### [NEW] `templates/ajustes/base_ajustes.html`

Template base para todas las sub-páginas de ajustes, con:

- **Sidebar de navegación izquierda** (en desktop) con las categorías como items
- **Breadcrumb** contextual: `Ajustes > Apariencia`
- **Indicador visual** de la sección activa (highlight en el sidebar)
- **Header compacto** con título + descripción de la sección
- En mobile: navegación como tabs horizontales scrolleables o dropdown

```
┌─────────────────────────────────────────────────────┐
│ ⚙️ Ajustes                                          │
├──────────────┬──────────────────────────────────────│
│              │                                      │
│ 🎨 Apariencia│  ┌────────────────────────────────┐  │
│ 🏢 Fiscal    │  │  🎨 Apariencia                 │  │
│ 📦 Ventas    │  │                                │  │
│ 🏭 Producción│  │  Logo, Favicon, Nombre App     │  │
│ 💰 Economía  │  │  ┌──────┐  ┌──────┐           │  │
│ 📄 Remito    │  │  │ logo │  │favicon│           │  │
│ 🔔 Notific.  │  │  └──────┘  └──────┘           │  │
│ 👤 Usuarios  │  │                                │  │
│ 🔌 Integr.   │  │  Colores del Sidebar           │  │
│ 📊 Export.   │  │  🟦🟩🟪🟫🟡🟠🟣               │  │
│              │  │                                │  │
│              │  │  [ Guardar ]                   │  │
│              │  └────────────────────────────────┘  │
└──────────────┴──────────────────────────────────────┘
```

#### [NEW] Templates individuales por sección

| Template | Contenido |
|---|---|
| `ajustes/hub.html` | Índice visual con cards (como el actual pero organizado) |
| `ajustes/apariencia.html` | Logo, favicon, nombre app, colores sidebar |
| `ajustes/fiscal.html` | Links a configuración fiscal (refactored desde actual) |
| `ajustes/ventas.html` | Canales, estados, costos envío |
| `ajustes/produccion.html` | Talleres, modelos, insumos, pipeline |
| `ajustes/economia.html` | Tipo cambio, formato precios, margen objetivo |
| `ajustes/remito.html` | Datos del remito |
| `ajustes/notificaciones.html` | Configuración de alertas |
| `ajustes/usuarios.html` | Gestión de usuarios y roles |
| `ajustes/integraciones.html` | WooCommerce, MercadoLibre, Correo Argentino |
| `ajustes/exportaciones.html` | Google Sheets |

---

### Fase 4: Views — Split de la view monolítica

#### [NEW] `koux_flexible/ajustes_views.py`

Archivo nuevo dedicado a views de ajustes:

```python
# Views desacopladas por sección
def ajustes_hub(request)         # Índice visual
def ajustes_apariencia(request)  # 🎨 SPA+Theme
def ajustes_economia(request)    # 💰 Formato + Dólar + Margen
def ajustes_remito(request)      # 📄 Datos del remito
def ajustes_integraciones(request)  # 🔌 APIs externas
```

> Las secciones que son solo **links** (Fiscal, Ventas, Producción, Usuarios, Notificaciones) no necesitan views propias — sus cards redirigen a las URLs existentes.

#### [MODIFY] [produccion/views.py](file:///home/kes/Documentos/Programando/kouxflexible/kouxinator/produccion/views.py)

- Eliminar la función `ajustes()` monolítica (líneas 460-608)
- Mover lógica de integraciones, branding, remito, formato a `ajustes_views.py`
- Mantener `push_wp_plugin_view` y `push_wp_theme_view` en produccion o mover a integraciones

---

### Fase 5: Context Processors — Desacoplar Theme

#### [MODIFY] [context_processors.py](file:///home/kes/Documentos/Programando/kouxflexible/kouxinator/koux_flexible/context_processors.py)

- `branding_context()` pasa a leer de `ConfiguracionTheme` en vez de `ConfiguracionSistema`
- Los context processors de **negocio** (`talleres_context`, `nav_badges_context`) quedan como están
- `vapid_context()` queda en SPA+Theme (es parte de PWA)

---

### Fase 6: URLs — Reorganización

#### [MODIFY] [urls.py](file:///home/kes/Documentos/Programando/kouxflexible/kouxinator/koux_flexible/urls.py)

```python
# Nuevo bloque de ajustes
path('ajustes/', include('koux_flexible.ajustes_urls')),

# Redirect de compatibilidad
path('produccion/ajustes/', RedirectView.as_view(url='/ajustes/', permanent=True)),
```

#### [NEW] `koux_flexible/ajustes_urls.py`

Todas las sub-rutas de ajustes centralizadas.

---

## Resumen Visual: Antes vs Después

```mermaid
graph TB
    subgraph "ANTES"
        A1["1 URL: /produccion/ajustes/"]
        A2["1 View: ajustes() — 150 líneas"]
        A3["1 Template: ajustes.html — 950 líneas"]
        A4["Todo mezclado en<br>ConfiguracionSistema"]
        A1 --> A2 --> A3
    end

    subgraph "DESPUÉS"
        B1["Hub: /ajustes/"]
        B2["/ajustes/apariencia/ 🎨"]
        B3["/ajustes/fiscal/ 🏢"]
        B4["/ajustes/ventas/ 📦"]
        B5["/ajustes/produccion/ 🏭"]
        B6["/ajustes/economia/ 💰"]
        B7["/ajustes/remito/ 📄"]
        B8["/ajustes/integraciones/ 🔌"]
        B9["/ajustes/exportaciones/ 📊"]
        B10["/ajustes/notificaciones/ 🔔"]
        B11["/ajustes/usuarios/ 👤"]
        B1 --> B2
        B1 --> B3
        B1 --> B4
        B1 --> B5
        B1 --> B6
        B1 --> B7
        B1 --> B8
        B1 --> B9
        B1 --> B10
        B1 --> B11
    end
```

---

## Open Questions

> [!IMPORTANT]
> **¿Crear una Django app nueva para el Theme?**
> Hay dos opciones:
> 1. **Crear `kouxtheme/`** como app Django separada con su propio `models.py` (`ConfiguracionTheme`), templates, static, context processors. Esto lo hace 100% portátil para reutilizar en otros proyectos.
> 2. **Mantener en `koux_flexible/`** pero con archivos claramente separados (`theme_models.py`, `theme_views.py`). Más simple pero menos portátil.
>
> **Recomendación**: Opción 1 si la prioridad es reutilizar el theme. Opción 2 si querés algo más rápido.

> [!IMPORTANT]
> **¿El hub de ajustes usa sidebar lateral o tabs horizontales?**
> - **Sidebar lateral** (como en la mockup): más elegante en desktop, necesita adaptarse en mobile
> - **Tabs horizontales scrolleables**: más simple, funciona igual en mobile and desktop
> - **Cards en el hub + páginas separadas**: el hub es un índice con cards, y cada sección es una página completa (como iOS Settings)
>
> **Recomendación**: Cards en el hub + sidebar lateral en las sub-páginas (combina lo mejor de ambos).

> [!IMPORTANT]
> **¿Las secciones que son solo links (Fiscal, Producción, Ventas) deben tener su propia sub-página de ajustes, o simplemente linkeamos directo a las páginas existentes?**
> Hoy el template ya tiene cards que linkean a `/fiscal/configuracion/`, `/produccion/modelos/`, etc. ¿Mantener como cards dentro del hub, o crear sub-páginas intermedias?

> [!WARNING]
> **Estructura duplicada detectada**: Existe `koux_flexible/koux_flexible/` (nested) con versiones **más viejas** de `settings.py`, `context_processors.py`, `urls.py`, etc. Estos archivos parecen ser una versión anterior del proyecto y deberían limpiarse. ¿Los elimino como parte de este refactor?

---

## Verification Plan

### Automated Tests
```bash
# Verificar que el servidor arranca sin errores
python manage.py check --deploy

# Verificar migraciones
python manage.py makemigrations --check --dry-run

# Correr migrations de datos
python manage.py migrate

# Verificar que todas las URLs resuelven
python manage.py show_urls | grep ajustes
```

### Manual Verification
- Verificar que la data de branding existente migró correctamente al nuevo modelo
- Navegar por cada sección del hub de ajustes
- Verificar que cambios en apariencia se reflejan en el sidebar/header
- Probar en mobile que la navegación funciona correctamente
- Verificar que `/produccion/ajustes/` redirige a `/ajustes/`
