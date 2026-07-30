# 🎨 Koux Flexible Design System — Componentes y Patrones CSS

> Guía de referencia para mantener consistencia visual en todos los templates y evitar problemas de modo oscuro a futuro.

---

## 📐 Section Cards (con borde de color por categoría)

**Nombre recomendado:** `section-card` / `section-card-{color}`

### Patrón base:
```html
<div class="bg-white rounded-2xl shadow-sm border border-{color}-200 overflow-hidden">
    <div class="px-6 py-3 border-b border-{color}-200 bg-{color}-50 flex items-center gap-2">
        <i class="fas fa-{icon} text-{color}-600 text-sm"></i>
        <h2 class="text-xs font-bold text-{color}-800 uppercase tracking-wide">{Título}</h2>
    </div>
    <div class="p-6">{Contenido}</div>
</div>
```

### Colores asignados por módulo:
| Módulo | Color | `border-{color}-200` | `bg-{color}-50` | Icono |
|--------|-------|----------------------|-----------------|-------|
| Ventas | indigo | `border-indigo-200` | `bg-indigo-50` | `fa-store` |
| Gestión Fiscal | violet | `border-violet-200` | `bg-violet-50` | `fa-file-invoice-dollar` |
| Producción | amber | `border-amber-200` | `bg-amber-50` | `fa-scissors` |
| Economía | emerald | `border-emerald-200` | `bg-emerald-50` | `fa-coins` |
| Usuarios y Roles | sky | `border-sky-200` | `bg-sky-50` | `fa-users-cog` |
| Google Sheets | teal | `border-teal-200` | `bg-teal-50` | `fa-cloud` |
| Alertas | sky | `border-sky-200` | `bg-sky-50` | `fa-bell` |
| DANGER ZONE | red | `border-red-200` | `bg-red-50` | `fa-triangle-exclamation` |

---

## 🔗 Navigation Link Cards (dentro de Section Cards)

**Nombre:** `nav-card`

### Patrón (coherente con Ventas):
```html
<a href="{% url '...' %}" 
   class="flex items-center gap-3 p-3 rounded-xl border border-{color}-100 
          hover:border-{color}-300 hover:bg-{color}-50 transition group">
    <div class="h-9 w-9 rounded-lg bg-{subcolor}-100 group-hover:bg-{subcolor}-200 
                flex items-center justify-center transition">
        <i class="fas fa-{icon} text-{subcolor}-600 text-sm"></i>
    </div>
    <div>
        <span class="text-sm font-bold text-slate-800">{Título}</span>
        <p class="text-xs text-slate-500">{Subtítulo}</p>
    </div>
</a>
```

### Propiedades CSS clave:
- **Borde por defecto:** `border-{color}-100` — sutil pero visible (NO usar `border-slate-200` genérico)
- **Borde hover:** `hover:border-{color}-300` — más fuerte pero no agresivo
- **Fondo hover:** `hover:bg-{color}-50` — sólido (NO usar `/50` o semitransparente)
- **Icono contenedor:** color independiente (`{subcolor}`) para distinguir cada tarjeta
- **Icono contenedor hover:** `group-hover:bg-{subcolor}-200` para feedback visual

### ⚠️ Dark mode:
- Requiere que `--color-{color}-50` esté definido como variable CSS en `base.html`
- Todas las variables de la serie 50 DEBEN estar mapeadas en `html.dark { ... }`

---

## 🏷️ Filter Badges (Canal / Estado)

**Nombre:** `filter-badge`

### Patrón para badges con color dinámico del DB:
```html
<!-- ACTIVO (seleccionado): fondo sólido -->
<a href="?canal={{ c.id }}" 
   class="rounded-full px-2 py-0.5 text-xs font-semibold border transition text-white"
   style="background-color:{{ c.color }};border-color:{{ c.color }};">
    {{ c.nombre }}
</a>

<!-- INACTIVO (no seleccionado): texto coloreado + badge-tint -->
<a href="?canal={{ c.id }}" 
   class="badge-tint rounded-full px-2 py-0.5 text-xs font-semibold border transition"
   style="color:{{ c.color }};border-color:{{ c.color }};">
    {{ c.nombre }}
</a>
```

### Reglas:
1. **Siempre** agregar `border-color` inline = mismo color que texto/fondo
2. **Nunca** usar `border-transparent` o `border-slate-200` en badges coloreados
3. **Inactivo** debe tener clase `badge-tint` (fondo sutil al 10% via pseudo-elemento)
4. `badge-tint` usa `currentColor` — compatible con cualquier color dinámico del DB

### ⚠️ Dark mode:
- `text-white` debe ser blanco puro (`#fff`) en dark — ya corregido en base.html
- `badge-tint::before` usa `currentColor` + `opacity: 0.10` — automáticamente compatible

---

## 🔘 Action Buttons (Avanzar, Guardar, Eliminar...)

**Nombre:** `btn-action-{variant}`

### Clases disponibles:
```css
.btn-action-green   /* #059669 — Confirma, Completa, Éxito */
.btn-action-emerald /* #047857 — Entregar, Stock, Vender */
.btn-action-orange  /* #ea580c — Procesar, Cambio, Revertir */
.btn-action-purple  /* #7c3aed — Avanzar alternativo */
.btn-action-blue    /* #2563eb — Navegación, Ver */
.btn-action-amber   /* #b45309 — Advertencia, Personalizar */
.btn-action-red     /* #dc2626 — Eliminar, Destruir */
.btn-action-slate   /* #64748b — Editar, Config */
```

### Uso:
```html
<button class="btn-action-emerald flex items-center gap-1.5 text-sm font-bold px-4 py-1.5 rounded-lg transition shadow-sm">
    <i class="fas fa-check-circle"></i> Avanzar
</button>
```

### Reglas:
1. **NUNCA** usar `style="background-color:#..."` ni `onmouseover/onmouseout` — usar clases
2. Hover automático vía CSS `.btn-action-X:hover`
3. Incluir `transition shadow-sm` para feedback visual
4. Todas las clases usan `!important` para sobrescribir cualquier conflicto

---

## 🎯 Dark Mode — Estrategia completa

### Método de 3 capas:

1. **Variables CSS** (`--color-{name}-{weight}`): Mapeo primario para Tailwind v4
2. **Clases CSS** (`html.dark .bg-{name}-{weight}`): Mapeo secundario para clases directas
3. **Reglas específicas** (`html.dark aside#sidebar`): Overrides para componentes especiales

### Variables CSS que DEBEN existir en `html.dark { }`:

| Categoría | Variables requeridas |
|-----------|---------------------|
| Slate (superficies) | `--color-slate-50` → `--color-slate-900` |
| Tintados 50 | TODOS los colores (indigo, emerald, amber, red, blue, green, teal, purple, orange, rose, yellow, pink, violet, sky, cyan, fuchsia, lime) |
| Blanco | `--color-white: var(--d-surf-2)` para bg, NO usar para texto |
| Texto | `text-white` → `#fff !important` (regla separada) |

### ⚠️ Anti-patrones en dark mode:
- ❌ `style="background-color:#..."` sin clase CSS → **NO visible en dark**
- ❌ `border-transparent` en badges activos → borde invisible
- ❌ `border-slate-200` en badges inactivos → no usa el color del badge
- ❌ `hover:bg-{color}-50` sin `--color-{color}-50` → hover usa color claro (blanco)
- ❌ `text-white` sin override en base.html → hereda `--d-surf-2` (texto negro)

### Sidebar Dark Mode:
```css
/* Inactivo: más claro */
html.dark aside#sidebar .text-slate-400 { color: #a8b1cc !important; }
/* Activo: blanco puro con sombra */
html.dark aside#sidebar a.text-white { color: #fff !important; text-shadow: 0 1px 3px rgba(0,0,0,0.4) !important; }
```

---

## 🧩 Sidebar Pattern

**Nombre:** `sidebar-nav`

```html
<aside id="sidebar" class="fixed inset-y-0 left-0 z-40 w-64 bg-slate-900 text-white ...">
    <nav>
        <!-- Toggle colapso (desktop) -->
        <button id="sidebar-collapse-btn" onclick="toggleSidebarCollapse()" 
                class="hidden md:flex ...">
            <i class="fas fa-chevron-left" id="sidebar-collapse-icon"></i>
        </button>
        
        <!-- Secciones -->
        <p class="text-xs font-semibold text-slate-500 uppercase tracking-wider">{Sección}</p>
        
        <!-- Enlace inactivo -->
        <a href="..." class="flex items-center space-x-3 p-3 rounded-lg text-slate-400 transition" 
           data-hover-bg="rgba(X,X,X,0.2)" data-hover-text="#XXXXXX">
            <i class="fas fa-{icon} w-5 text-center"></i>
            <span>{Label}</span>
        </a>
        
        <!-- Enlace activo -->
        <a href="..." class="flex items-center space-x-3 p-3 rounded-lg text-white transition"
           style="background-color: #XXXXXX;">
            <i class="fas fa-{icon} w-5 text-center"></i>
            <span>{Label}</span>
        </a>
    </nav>
    
    <!-- Footer: avatar + acciones -->
    <div class="px-3 py-3 border-t border-slate-800 shrink-0">
        <!-- Avatar sin borde -->
        <img class="h-8 w-8 rounded-full object-cover shrink-0" ...>
        <!-- o fallback sin borde -->
        <div class="h-8 w-8 rounded-full bg-indigo-100 ... shrink-0">...</div>
    </div>
</aside>
```

### ⚠️ NO usar:
- `border border-indigo-300` en avatar — borde visible en ambos modos
- `border border-indigo-200` en fallback — mismo problema
- Colores inline para hover — usar `data-hover-bg` / `data-hover-text`

---

## 📋 Quick Reference — Qué clase usar

| Situación | Clase correcta | NO usar |
|-----------|---------------|---------|
| Botón éxito / completar | `btn-action-emerald` | `style="background:#16a34a"` |
| Botón peligro / eliminar | `btn-action-red` | `style="background:#ef4444"` |
| Botón avance genérico | `btn-action-blue` | `style="background:#4f46e5"` |
| Badge activo (seleccionado) | `class="text-white" style="background:{{color}};border-color:{{color}}"` | `border-transparent` |
| Badge inactivo | `class="badge-tint" style="color:{{color}};border-color:{{color}}"` | `border-slate-200` |
| Nav card en sección | `border-{color}-100 hover:border-{color}-300 hover:bg-{color}-50` | `border-slate-200 hover:border-slate-300` |
| Sección/panel | `bg-white rounded-2xl shadow-sm border border-slate-200` | (consistente) |

---

*Documento generado para referencia futura. Cualquier nuevo template debe seguir estos patrones para mantener consistencia visual en ambos modos claro/oscuro.*
