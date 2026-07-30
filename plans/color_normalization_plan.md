# Plan: Normalización de Colores (Modo Claro/Oscuro)

## Problemas Identificados

### 1. Colores hardcodeados inline `style="..."`
**Impacto: Alto** — NO se adaptan al modo oscuro

| Ubicación | Color hardcodeado | Propuesta |
|-----------|------------------|-----------|
| Sidebar nav links `data-hover-bg` | `rgba(37,99,235,0.2)` etc | Usar variables CSS o clases condicionales |
| Botones "Avanzar" en [`pedido_detail.html`](templates/ventas/pedido_detail.html:787-813) | `#16a34a`, `#ea580c`, `#059669`, `#a855f7`, `#b45309`, `#2563eb`, `#4f46e5` | CSS classes con dark mode overrides |
| Botones "Avanzar" en [`dashboard.html`](templates/ventas/dashboard.html:309-338) | Idem anteriores | Idem |
| Botones depósito en [`deposito_list.html`](templates/produccion/deposito_list.html:94-115) | `#16a34a`, `#4f46e5`, `#64748b`, `#d97706` | CSS classes |
| Botones transferencia [`transferir_a_deposito.html`](templates/produccion/transferir_a_deposito.html:70) | `#16a34a` | CSS class |
| Sidebar links activos | `background-color:#2563eb` en varias líneas | Usar variable CSS |
| `reportes_mensuales.html` KPI cards | `bg-gradient-to-br from-green-500 to-green-600` oscuro | Dark mode overrides para cards |
| Depósito detail buttons | `#eef2ff`, `#fff7ed` en headers | Usar clases condicionales |
| `text-slate-900` en varios forms | Hereda de Tailwind | Ya mapeado correctamente |

### 2. Texto con colores específicos que NO tienen dark mode override
**Impacto: Medio** — en modo oscuro pueden ser ilegibles

| Clase | Ejemplo de uso | Estado |
|-------|---------------|--------|
| `text-gray-100`, `text-gray-700` | [`modelo_unidades.html`](templates/produccion/modelo_unidades.html:117) | ❌ Sin override |
| `text-sky-*`, `text-cyan-*` | [`reportes.html`](templates/ventas/reportes.html:115,133) | ❌ Sin override |
| `text-violet-*`, `text-fuchsia-*`, `text-lime-*` | Varios | ❌ Sin override |
| `text-rose-*` | [`reportes.html`](templates/ventas/reportes.html:142) | ❌ Sin override |
| `text-pink-*` | Varios | ❌ Sin override |
| `text-teal-*` | Varios | ❌ Sin override |
| `text-white` sobre fondos coloreados | Badges canales/estados (OK) | ✅ Ya funciona |

### 3. Backgrounds tintados sin override para colores-200
**Impacto: Medio** — `bg-X-200` no tiene dark mode override

| Ejemplo | Ubicación |
|---------|-----------|
| `border-emerald-200`, `border-amber-200`, `border-blue-200` | Cards de sección en muchos templates |
| `border-pink-200`, `border-orange-200`, `border-sky-200` | Varios |
| `bg-amber-200` header | Formularios |

### 4. Gradientes
**Impacto: Alto** — no se adaptan al oscuro

| Ubicación | Gradiente |
|-----------|-----------|
| [`reportes_mensuales.html`](templates/ventas/reportes_mensuales.html:64-95) | `from-green-500 to-green-600`, `from-emerald-500 to-emerald-600`, `from-indigo-500 to-indigo-600`, `from-purple-500 to-purple-600` |

### 5. Bordes coloreados sin override
**Impacto: Bajo-Medio**

- `border-emerald-200`, `border-amber-200`, `border-blue-200` etc → se ven diferentes en modo oscuro
- No hay overrides para `border-X-200`

---

## Estrategia de Implementación

### Fase 1: CSS base — añadir tokens faltantes en [`base.html`](templates/base.html)

Añadir en `html.dark { ... }`:

```css
/* Texto coloreado faltante */
--color-gray-100: var(--d-surf-2);
--color-gray-700: var(--d-text);

/* Bordes tintados (200 series) — versiones oscuras a partir de los tokens */
--color-emerald-200: rgba(16,185,129,0.30);
--color-amber-200:   rgba(245,158,11,0.30);
--color-blue-200:    rgba(59,130,246,0.30);
--color-red-200:     rgba(239,68,68,0.30);
--color-purple-200:  rgba(168,85,247,0.30);
--color-pink-200:    rgba(236,72,153,0.30);
--color-orange-200:  rgba(249,115,22,0.30);
--color-sky-200:     rgba(14,165,233,0.30);
--color-teal-200:    rgba(20,184,166,0.30);
--color-green-200:   rgba(34,197,94,0.30);
--color-violet-200:  rgba(139,92,246,0.30);
--color-rose-200:    rgba(244,63,94,0.30);
--color-cyan-200:    rgba(6,182,212,0.30);
--color-fuchsia-200: rgba(217,70,239,0.30);
--color-lime-200:    rgba(132,204,22,0.30);
--color-sky-200:     rgba(14,165,233,0.30);
```

### Fase 2: Botones con inline styles → CSS classes

Crear CSS classes reutilizables para los botones de acción:

```css
/* Action buttons */
html.dark .btn-action-green { background-color: #059669 !important; }
html.dark .btn-action-orange { background-color: #d97706 !important; }
html.dark .btn-action-purple { background-color: #7c3aed !important; }
html.dark .btn-action-blue { background-color: #2563eb !important; }
html.dark .btn-action-amber { background-color: #b45309 !important; }
```

### Fase 3: Plantillas — reemplazar inline styles por clases

Buscar y reemplazar en archivos:
- `style="background-color:#16a34a"` → `class="btn-action-green"`
- `style="background-color:#ea580c"` → `class="btn-action-orange"`
- etc.

### Fase 4: Gradientes de reportes_mensuales.html

Reemplazar las KPI cards con fondos sólidos oscuros adaptados en modo oscuro.

---

## Prioridades

1. **Alta prioridad**: Inline styles de botones de acción (pedido_detail, dashboard, depósitos) — afecta la usabilidad en modo oscuro
2. **Alta prioridad**: Gradientes de `reportes_mensuales.html` — se ven mal en modo oscuro
3. **Media prioridad**: Colores de texto huecos (gray, sky, cyan, etc.)
4. **Media prioridad**: Bordes tintados 200-series
5. **Baja prioridad**: Sidebar inline hover styles

## Archivos a modificar

| Archivo | Cambios |
|---------|---------|
| [`templates/base.html`](templates/base.html) | Añadir CSS tokens faltantes + btn-action classes |
| [`templates/ventas/reportes_mensuales.html`](templates/ventas/reportes_mensuales.html) | Reemplazar gradientes |
| [`templates/ventas/pedido_detail.html`](templates/ventas/pedido_detail.html) | Reemplazar inline styles por clases |
| [`templates/ventas/dashboard.html`](templates/ventas/dashboard.html) | Reemplazar inline styles por clases |
| [`templates/produccion/deposito_list.html`](templates/produccion/deposito_list.html) | Reemplazar inline styles |
| [`templates/produccion/deposito_detail.html`](templates/produccion/deposito_detail.html) | Reemplazar inline styles |
| [`templates/produccion/transferir_a_deposito.html`](templates/produccion/transferir_a_deposito.html) | Reemplazar inline styles |
| [`templates/produccion/transferir_del_deposito.html`](templates/produccion/transferir_del_deposito.html) | Reemplazar inline styles |
| [`templates/produccion/vender_desde_deposito.html`](templates/produccion/vender_desde_deposito.html) | Reemplazar inline styles |
| [`templates/produccion/unidad_form.html`](templates/produccion/unidad_form.html) | Reemplazar inline styles (guardar botones) |
