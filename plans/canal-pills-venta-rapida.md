# Plan: Canales de Venta como Botones (Pills) en Venta Rápida

## Resumen

Reemplazar el `<select>` desplegable de canal de venta en [`venta_rapida.html`](templates/ventas/venta_rapida.html:204-208) por **botones/pills horizontales** ubicados en la cabecera del formulario (junto al título "Venta Rápida"). Cada pill muestra el color del canal, su nombre, y el porcentaje de recargo asociado al método de pago por defecto. Elegir el canal determina el precio sugerido al seleccionar el método de pago en cada unidad.

---

## Diagrama de flujo

```mermaid
flowchart TD
    A[GET venta_rapida] --> B[Backend: construir canales_pills_json]
    B --> C[Template: renderizar pills en cabecera]
    C --> D[Usuario clickea un pill]
    D --> E[JS: actualizar hidden input id_canal]
    E --> F[JS: actualizar estado visual - pill activo]
    E --> G[JS: aplicarModoClienteVenta]
    G --> H{Modo?}
    H -->|uruguay| I[Mostrar Uruguay fijo + ocultar mayorista select]
    H -->|mayorista| J[Mostrar select mayorista + ocultar Uruguay]
    H -->|otro| K[Ocultar ambos + mostrar campos contacto libre]
    E --> L[JS: updatePricesByCanal]
    L --> M[Recalcular precio de cada item segun canal+metodo]
    M --> N[recalcTotal]
    
    O[POST venta_rapida] --> P[Leer canal del hidden input]
    P --> Q[Procesar igual que antes - sin cambios en backend POST]
```

---

## Cambios requeridos

### 1. Backend: [`ventas/views.py`](ventas/views.py:2505) — función `venta_rapida` (GET)

#### 1a. Construir `canales_pills_json` (insertar después de línea 2604, donde se construye `defaults_map`)

```python
# Build canal pills data for the new button-style selector
# Each pill needs: pk, nombre, color, modo (uruguay/mayorista/otro), porcentaje_default
canales_pills = []
for c in canales:
    modo = canal_modo_cliente(c.nombre)
    # Get default percentage from esquemas_precios
    pct_default = 0
    canal_esquemas = esquemas_precios.get(str(c.pk), {})
    if c.metodo_pago_default_id:
        pct_default = canal_esquemas.get(str(c.metodo_pago_default_id), 0)
    elif canal_esquemas:
        pct_default = next(iter(canal_esquemas.values()), 0)
    canales_pills.append({
        'pk': c.pk,
        'nombre': c.nombre,
        'color': c.color,
        'modo': modo,
        'porcentaje_default': int(pct_default),
    })
```

#### 1b. Agregar al contexto del `render()` (línea 3176)

Agregar dos nuevas claves:
```python
'canales_pills_json': json.dumps(canales_pills, cls=DjangoJSONEncoder),
'canal_seleccionado_pk': canal_sel_pk,
```

#### 1c. Pasar `canales` con un orden lógico

Agregar `order_by('nombre')` (si no lo tiene ya) o mantener el orden natural. El canal "Local" debe estar primero si existe (ya se usa como default).

---

### 2. Template HTML: [`templates/ventas/venta_rapida.html`](templates/ventas/venta_rapida.html)

#### 2a. Reemplazar el `<select id="id_canal">` (líneas 203-209)

**Ubicación actual (a eliminar visualmente):**
```django
<select id="id_canal" name="canal" ...>
    {% for canal in canales %}
    <option value="{{ canal.pk }}" ...>{{ canal.nombre }}</option>
    {% endfor %}
</select>
```

**Reemplazar por:**
```django
<input type="hidden" name="canal" id="id_canal" value="{{ canal_seleccionado_pk }}">
```

El `<select>` completo se elimina y se reemplaza con un `<input type="hidden">`. El valor inicial viene de `canal_seleccionado_pk`.

#### 2b. Agregar barra de pills en la cabecera (dentro del div de la card, después del título, línea 108-109)

Insertar después de `</h1>` (línea 108) o junto al título:

```django
<!-- Canal Pills -->
<div id="canalPillsContainer" class="flex flex-wrap items-center gap-2 mt-3 pt-3 border-t border-slate-100">
    <span class="text-[10px] font-bold uppercase text-slate-400 tracking-wide mr-1">Canal:</span>
    <!-- Los pills se renderizan via JS -->
</div>
```

#### 2c. Estilo CSS para los pills (agregar dentro del bloque `<style>` existente, línea 9-43)

```css
/* Canal Pills */
.canal-pill {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 6px 14px;
    border-radius: 9999px;
    border: 2px solid transparent;
    font-size: 0.8125rem;
    font-weight: 600;
    cursor: pointer;
    transition: all 0.15s ease;
    user-select: none;
    white-space: nowrap;
}
.canal-pill:hover {
    transform: translateY(-1px);
    box-shadow: 0 2px 8px rgba(0,0,0,0.1);
}
.canal-pill.active {
    border-color: currentColor;
    box-shadow: 0 0 0 3px rgba(99, 102, 241, 0.15);
    transform: scale(1.03);
}
.canal-pill .pill-dot {
    width: 10px;
    height: 10px;
    border-radius: 50%;
    flex-shrink: 0;
}
.canal-pill .pill-pct {
    font-size: 0.6875rem;
    opacity: 0.75;
    font-weight: 500;
}
```

---

### 3. Template JavaScript

#### 3a. Agregar variable global `canalesPills` (cerca de línea 294, junto a las otras variables globales)

```javascript
const canalesPills = {{ canales_pills_json|safe }};
```

#### 3b. Agregar `CanalPills` como objecto/lookup para reemplazar `opcionCanalTexto` (cerca de línea 294)

```javascript
const canalDataMap = {};
canalesPills.forEach(c => { canalDataMap[String(c.pk)] = c; });
```

#### 3c. Función `renderCanalPills()` (agregar en el bloque JS, por ejemplo después de las funciones helper)

```javascript
function renderCanalPills() {
    const container = document.getElementById('canalPillsContainer');
    if (!container) return;
    
    const currentPk = document.getElementById('id_canal').value;
    
    container.querySelectorAll('.canal-pill').forEach(el => el.remove());
    
    canalesPills.forEach(c => {
        const pill = document.createElement('button');
        pill.type = 'button';
        pill.className = 'canal-pill';
        pill.dataset.canalPk = c.pk;
        pill.dataset.canalModo = c.modo;
        pill.style.color = c.color;
        pill.style.backgroundColor = c.color + '15';  // 15 = ~8% opacity
        
        if (String(c.pk) === String(currentPk)) {
            pill.classList.add('active');
        }
        
        pill.innerHTML = `
            <span class="pill-dot" style="background-color:${c.color}"></span>
            <span>${c.nombre}</span>
            <span class="pill-pct">+${c.porcentaje_default}%</span>
        `;
        
        pill.addEventListener('click', function() {
            selectCanalPill(c.pk);
        });
        
        container.appendChild(pill);
    });
}
```

#### 3d. Función `selectCanalPill(pk)` 

```javascript
function selectCanalPill(pk) {
    const hiddenInput = document.getElementById('id_canal');
    if (!hiddenInput) return;
    
    hiddenInput.value = pk;
    
    // Update visual state
    document.querySelectorAll('.canal-pill').forEach(pill => {
        pill.classList.toggle('active', String(pill.dataset.canalPk) === String(pk));
    });
    
    // Trigger existing side effects
    aplicarModoClienteVenta(true);
    updatePricesByCanal();
}
```

#### 3e. Actualizar `aplicarModoClienteVenta()` (línea 638)

Reemplazar las líneas que usan `opcionCanalTexto(cSel)` con el nuevo `canalDataMap`:

```javascript
function aplicarModoClienteVenta(fromUserChange) {
    const cInput = document.getElementById('id_canal');
    const bloqueUy = document.getElementById('bloque-uruguay-venta');
    const bloqueSel = document.getElementById('bloque-select-mayorista-venta');
    const clienteSel = document.getElementById('id_cliente');
    if (!cInput || !bloqueUy || !bloqueSel || !clienteSel) return;
    
    const canalData = canalDataMap[String(cInput.value)] || {};
    const modo = canalData.modo || 'otro';
    const prev = PREV_MODO_CLIENTE_VENTA;
    
    bloqueUy.classList.toggle('hidden', modo !== 'uruguay');
    bloqueSel.classList.toggle('hidden', modo !== 'mayorista');
    
    if (modo === 'uruguay' && CLIENTE_URUGUAY_PK) {
        clienteSel.value = String(CLIENTE_URUGUAY_PK);
        if (fromUserChange) aplicarContactoDesdeClienteVenta(String(CLIENTE_URUGUAY_PK));
    } else if (modo === 'mayorista') {
        if (fromUserChange && prev === 'uruguay') {
            clienteSel.selectedIndex = 0;
            aplicarContactoDesdeClienteVenta('');
        }
    } else if (modo === 'otro') {
        clienteSel.selectedIndex = 0;
        if (fromUserChange) aplicarContactoDesdeClienteVenta('');
    }
    PREV_MODO_CLIENTE_VENTA = modo;
}
```

#### 3f. Actualizar `getDefaultMetodo()` (línea 310)

Esta función ya usa `document.getElementById('id_canal')` y lee `.value` — debería seguir funcionando sin cambios, ya que el hidden input tiene el mismo id.

#### 3g. Actualizar `getPrecio()` (línea 664)

También usa `document.getElementById('id_canal').value` — sin cambios necesarios.

#### 3h. Actualizar validación de submit (línea 1330-1339)

Reemplazar el bloque que usa `opcionCanalTexto(canalSubmit)`:

```javascript
const canalSubmit = document.getElementById('id_canal');
const clienteSubmit = document.getElementById('id_cliente');
if (canalSubmit && clienteSubmit) {
    const canalData = canalDataMap[String(canalSubmit.value)] || {};
    const modo = canalData.modo || 'otro';
    if (modo === 'uruguay' && CLIENTE_URUGUAY_PK) {
        clienteSubmit.value = String(CLIENTE_URUGUAY_PK);
    } else if (modo === 'otro') {
        clienteSubmit.selectedIndex = 0;
    }
}
```

#### 3i. Inicializar pills en `DOMContentLoaded` (línea 320)

Agregar llamada al final del bloque `DOMContentLoaded`:
```javascript
renderCanalPills();
```

#### 3j. Eliminar el listener del `<select>` canal (línea 718-723)

El bloque:
```javascript
const canalSelectEl = document.getElementById('id_canal');
if (canalSelectEl) {
    canalSelectEl.addEventListener('change', function() {
        aplicarModoClienteVenta(true);
        updatePricesByCanal();
    });
}
```

Ya no es necesario porque `selectCanalPill()` llama a ambas funciones directamente. Se puede eliminar o mantener (no hará daño ya que cambia de `<select>` a `<input type="hidden">` — el evento `change` en un hidden no se dispara por JS).

#### 3k. Eliminar funciones obsoletas (opcional, limpieza)

Las funciones `modoClientePorCanalNombre()` (línea 609) y `opcionCanalTexto()` (línea 615) ya no se usan y pueden eliminarse.

---

### 4. Backend POST: sin cambios

El POST de `venta_rapida` ya lee `canal_pk = request.POST.get('canal', '').strip()` — como el hidden input mantiene el mismo `name="canal"`, el backend no requiere ningún cambio.

---

## Orden de implementación

| # | Tarea | Archivo(s) | Riesgo |
|---|---|---|---|
| 1 | Backend: construir `canales_pills_json` + agregar al contexto | [`ventas/views.py`](ventas/views.py:2604,3176) | Bajo |
| 2 | Template HTML: reemplazar `<select>` por `<input hidden>` + agregar container de pills + CSS | [`templates/ventas/venta_rapida.html`](templates/ventas/venta_rapida.html:106,203-209) | Bajo |
| 3 | Template JS: variable `canalesPills`, `canalDataMap`, `renderCanalPills()`, `selectCanalPill()` | [`templates/ventas/venta_rapida.html`](templates/ventas/venta_rapida.html:293,342) | Medio |
| 4 | Template JS: actualizar `aplicarModoClienteVenta()` para usar `canalDataMap` | [`templates/ventas/venta_rapida.html`](templates/ventas/venta_rapida.html:638) | Medio |
| 5 | Template JS: actualizar validación de submit para usar `canalDataMap` | [`templates/ventas/venta_rapida.html`](templates/ventas/venta_rapida.html:1330) | Medio |
| 6 | Template JS: limpiar funciones obsoletas (`modoClientePorCanalNombre`, `opcionCanalTexto`) y listener viejo | [`templates/ventas/venta_rapida.html`](templates/ventas/venta_rapida.html:609,615,718) | Bajo |
| 7 | Verificar que `getDefaultMetodo()`, `getPrecio()`, `updatePricesByCanal()` siguen funcionando | [`templates/ventas/venta_rapida.html`](templates/ventas/venta_rapida.html:310,664,673) | Bajo |

---

## Consideraciones

### ¿Por qué pills en vez de otro dropdown?
- La selección de canal es una decisión de alto nivel que afecta todo el flujo (precios, visibilidad de campos de cliente). Un pill visible y prominente en la cabecera comunica mejor su importancia.
- El color del canal (ya configurado en BD) da identidad visual inmediata.
- El % de recargo mostrado le da al usuario información crítica para decidir el precio.

### ¿Qué % se muestra en el pill?
El porcentaje correspondiente al **método de pago por defecto** configurado para ese canal. Si no hay default, se muestra el primer esquema disponible o 0%.

### Compatibilidad con prefill de importaciones
Cuando se importa desde MercadoLibre o WooCommerce, `prefill_canal_pk` ya establece el canal inicial. Las pills simplemente reflejarán ese valor como seleccionado.

### Sin cambios en modelos ni migraciones
Este cambio es puramente de presentación (template + view context). No requiere migraciones de base de datos.
