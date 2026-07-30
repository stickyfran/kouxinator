# Plan: Total estimado flotante + Seña/Restante en Venta Rápida

## Resumen

Dos mejoras al bottom bar de [`venta_rapida.html`](templates/ventas/venta_rapida.html):

1. **Total estimado flotante**: Convertir el bottom bar de `position: sticky` a `position: fixed` para que siempre esté visible en pantalla, con `padding-bottom` en la página para que el último item no quede oculto al scrollear.
2. **Seña y Restante en el bar**: Cuando el usuario ingresa un monto de seña (> $0), mostrar dentro del bar flotante: "Seña: $X" y "Restante: $Y" (Total − Seña). Solo visible si hay seña.

---

## Diagrama de layout

```
┌─────────────────────────────────────────────────────────┐
│  [Canal Pills]                                          │
│  [Botones: Stock | Libre | Producir | Arreglo]          │
│                                                         │
│  ┌─────────────────────────────────────────────────┐    │
│  │ Item Card 1                        [×]          │    │
│  └─────────────────────────────────────────────────┘    │
│  ┌─────────────────────────────────────────────────┐    │
│  │ Item Card 2                        [×]          │    │
│  └─────────────────────────────────────────────────┘    │
│  ...                                                    │
│  ┌─────────────────────────────────────────────────┐    │
│  │ Item Card N (último)               [×]          │    │
│  └─────────────────────────────────────────────────┘    │
│                                                         │
│  ← padding-bottom para que el último item sea visible → │
│                                                         │
╞═════════════════════════════════════════════════════════╡
│  Total estimado    │ Seña: $5,000   │ [Confirmar Venta] │ ← fixed
│  $12,500           │ Restante: $7,500│                   │
│  3 items           │                 │                   │
└─────────────────────────────────────────────────────────┘
```

La sección "Seña / Restante" solo aparece si `montoSena > 0`.

---

## Cambios requeridos

Todos los cambios son en un solo archivo: [`templates/ventas/venta_rapida.html`](templates/ventas/venta_rapida.html)

### 1. CSS: Convertir `.vr-bottom-bar` a `position: fixed`

**Archivo**: [`templates/ventas/venta_rapida.html`](templates/ventas/venta_rapida.html:964-1049)

Reemplazar el bloque `.vr-bottom-bar` completo:

```css
/* ═══════════════════════════════════════════════════════════════════
   BOTTOM BAR — fixed floating, always visible
   ═══════════════════════════════════════════════════════════════════ */

.vr-bottom-bar {
  position: fixed;
  bottom: 0;
  left: 0;
  right: 0;
  z-index: 1000;
  background: linear-gradient(135deg, #059669 0%, #047857 100%);
  padding: 0.75rem 1.25rem;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  box-shadow: 0 -4px 20px rgba(0,0,0,0.18);
  padding-bottom: max(0.75rem, env(safe-area-inset-bottom, 0.75rem));
}
.vr-bottom-bar .vr-total-label {
  color: rgba(255,255,255,0.75);
  font-size: 0.6875rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.04em;
}
.vr-bottom-bar .vr-total-amount {
  color: #fff;
  font-size: 1.375rem;
  font-weight: 800;
  transition: transform var(--t-fast);
}
.vr-bottom-bar .vr-total-amount.pop {
  transform: scale(1.08);
}
.vr-bottom-bar .vr-item-count {
  color: rgba(255,255,255,0.7);
  font-size: 0.75rem;
}

/* ── Seña / Restante section inside bottom bar ── */
.vr-bottom-bar .vr-sena-section {
  display: none;
  border-left: 1px solid rgba(255,255,255,0.25);
  border-right: 1px solid rgba(255,255,255,0.25);
  padding: 0 1rem;
  text-align: center;
}
.vr-bottom-bar .vr-sena-section.visible {
  display: block;
}
.vr-bottom-bar .vr-sena-amount {
  color: #fbbf24;
  font-size: 0.8125rem;
  font-weight: 700;
}
.vr-bottom-bar .vr-sena-label {
  color: rgba(255,255,255,0.65);
  font-size: 0.625rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.03em;
}
.vr-bottom-bar .vr-restante-amount {
  color: #fff;
  font-size: 1rem;
  font-weight: 800;
}
.vr-bottom-bar .vr-restante-label {
  color: rgba(255,255,255,0.6);
  font-size: 0.625rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.03em;
}

.vr-bottom-bar .vr-confirm-btn {
  min-height: var(--touch-lg);
  background: rgba(255,255,255,0.2);
  color: #fff;
  border: 2px solid rgba(255,255,255,0.35);
  border-radius: var(--r-btn);
  padding: 0.625rem 1.5rem;
  font-weight: 700;
  font-size: 0.9375rem;
  cursor: pointer;
  transition: all var(--t-fast);
  display: flex;
  align-items: center;
  gap: 0.5rem;
  white-space: nowrap;
  -webkit-tap-highlight-color: transparent;
  touch-action: manipulation;
}
.vr-bottom-bar .vr-confirm-btn:active { transform: scale(0.97); background: rgba(255,255,255,0.35); }
.vr-bottom-bar .vr-confirm-btn:disabled { opacity: 0.6; cursor: wait; transform: none; }

/* Mobile: hide bottom nav when venta rápida is active */
body.vr-active #bottom-nav { display: none !important; }

/* ── Page padding to prevent content being hidden behind fixed bar ── */
.vr-page {
  padding-bottom: 6rem;  /* space for the fixed bottom bar */
}

@media (max-width: 640px) {
  .vr-bottom-bar {
    flex-direction: column;
    align-items: stretch;
    padding: 0.75rem;
    gap: 0.5rem;
    border-radius: 0;
  }
  .vr-bottom-bar .vr-total-section {
    display: flex;
    align-items: center;
    justify-content: space-between;
  }
  .vr-bottom-bar .vr-total-amount { font-size: 1.125rem; }
  .vr-bottom-bar .vr-sena-section {
    border-left: none;
    border-right: none;
    border-top: 1px solid rgba(255,255,255,0.15);
    border-bottom: 1px solid rgba(255,255,255,0.15);
    padding: 0.5rem 0;
    display: none;
    flex-direction: row;
    justify-content: space-around;
  }
  .vr-bottom-bar .vr-sena-section.visible {
    display: flex;
  }
  .vr-bottom-bar .vr-confirm-btn {
    width: 100%;
    justify-content: center;
    padding: 0.75rem 1rem;
    font-size: 1rem;
    min-height: var(--touch-lg);
  }
  .vr-page {
    padding-bottom: 8rem;  /* more space on mobile for stacked bar */
  }
}
```

También eliminar la regla actual de `@media (max-width: 640px)` que tiene `.vr-page { padding-bottom: 0; }` (línea 1046-1048), ya que ahora necesitamos padding-bottom siempre.

### 2. HTML: Agregar sección Seña/Restante al bottom bar

**Archivo**: [`templates/ventas/venta_rapida.html`](templates/ventas/venta_rapida.html:1794-1806)

Reemplazar el bloque `<!-- ═══════ BOTTOM BAR ═══════ -->`:

```django
  <!-- ═══════ BOTTOM BAR ═══════ -->
  <div class="vr-bottom-bar" id="vrBottomBar">
    <div class="vr-total-section">
      <div>
        <div class="vr-total-label">Total estimado</div>
        <div class="vr-total-amount" id="totalEstimado">{% if modelo %}${{ modelo.precio_lista|unlocalize }}{% else %}$0{% endif %}</div>
      </div>
      <div class="vr-item-count" id="vrItemCount">0 items</div>
    </div>

    <!-- Seña / Restante (only visible when seña > 0) -->
    <div class="vr-sena-section" id="vrSenaSection">
      <div>
        <div class="vr-sena-label"><i class="fas fa-hand-holding-usd mr-1"></i>Seña</div>
        <div class="vr-sena-amount" id="vrSenaAmount">$0</div>
      </div>
      <div>
        <div class="vr-restante-label">Restante</div>
        <div class="vr-restante-amount" id="vrRestanteAmount">$0</div>
      </div>
    </div>

    <button type="submit" class="vr-confirm-btn" id="btnConfirmarVentaRapida" form="ventaRapidaForm">
      <i class="fas fa-check-circle"></i> Confirmar Venta
    </button>
  </div>
```

### 3. JS: Modificar `recalcTotal()` para incluir seña/restante

**Archivo**: [`templates/ventas/venta_rapida.html`](templates/ventas/venta_rapida.html:1931-1958)

Reemplazar la función `recalcTotal()` completa:

```javascript
  // ── RECALC TOTAL ──────────────────────────────
  function recalcTotal() {
    let total = 0;
    let itemCount = 0;
    document.querySelectorAll('.item-row').forEach(row => {
      const precio = PrecioFormatter.parse(row.querySelector('.item-precio')?.value || '0');
      const cantidad = parseInt(row.querySelector('.item-cantidad')?.value || 1);
      if (!isNaN(precio) && !isNaN(cantidad)) {
        total += precio * cantidad;
        if (row.querySelector('.item-precio')?.value) itemCount += cantidad;
      }
    });

    const reqEnvChk = document.getElementById('requiereEnvio');
    let costoEnvio = 0;
    if (reqEnvChk && reqEnvChk.checked) {
      costoEnvio = PrecioFormatter.parse(document.querySelector('input[name="costo_envio"]')?.value || '0');
    }
    if (!isNaN(costoEnvio)) total += costoEnvio;

    // ── Seña / Restante ──
    const senaInput = document.getElementById('montoSena');
    const senaSection = document.getElementById('vrSenaSection');
    const senaAmount = document.getElementById('vrSenaAmount');
    const restanteAmount = document.getElementById('vrRestanteAmount');
    let sena = 0;
    if (senaInput) {
      sena = PrecioFormatter.parse(senaInput.value || '0');
    }
    if (isNaN(sena)) sena = 0;

    const restante = Math.max(0, total - sena);

    // Update seña section visibility
    if (senaSection) {
      senaSection.classList.toggle('visible', sena > 0);
    }
    if (senaAmount) {
      senaAmount.textContent = '$' + Math.round(sena).toLocaleString('es-AR');
    }
    if (restanteAmount) {
      restanteAmount.textContent = '$' + Math.round(restante).toLocaleString('es-AR');
    }

    const totalEl = document.getElementById('totalEstimado');
    const countEl = document.getElementById('vrItemCount');
    const prevTotal = totalEl ? PrecioFormatter.parse(totalEl.textContent.replace(/[^0-9]/g,'')) : 0;
    const totalStr = '$' + Math.round(total).toLocaleString('es-AR');
    if (totalEl) totalEl.textContent = totalStr;
    if (countEl) countEl.textContent = itemCount + ' item' + (itemCount !== 1 ? 's' : '');
    if (Math.round(total) !== prevTotal) popTotal();
  }
  window.recalcTotal = recalcTotal;
```

### 4. Dark mode: Agregar estilos para la sección seña/restante

**Archivo**: [`templates/ventas/venta_rapida.html`](templates/ventas/venta_rapida.html:1236)

Agregar al bloque `html.dark`:

```css
/* Bottom bar — seña section in dark mode */
html.dark .vr-bottom-bar .vr-sena-section {
  border-left-color: rgba(255,255,255,0.15);
  border-right-color: rgba(255,255,255,0.15);
}
html.dark .vr-bottom-bar .vr-sena-amount {
  color: #fbbf24;
}
html.dark .vr-bottom-bar .vr-restante-amount {
  color: #e2e8f0;
}

@media (max-width: 640px) {
  html.dark .vr-bottom-bar .vr-sena-section {
    border-top-color: rgba(255,255,255,0.1);
    border-bottom-color: rgba(255,255,255,0.1);
  }
}
```

### 5. Asegurar que el `toggleSenaVisibility()` también afecte al bar

La función existente `toggleSenaVisibility()` (línea 2121-2124) muestra/oculta el `#senaContainer` (el input de seña). También debería llamar a `recalcTotal()` para que el bar se actualice:

```javascript
  // ── SEÑA TOGGLE ───────────────────────────────
  function toggleSenaVisibility() {
    const tieneProduccion = document.querySelectorAll('.producir-row, .arreglo-row').length > 0;
    const senaContainer = document.getElementById('senaContainer');
    if (senaContainer) {
      senaContainer.style.display = tieneProduccion ? '' : 'none';
    }
    // Si se oculta la seña, limpiar el valor y actualizar el bar
    if (!tieneProduccion) {
      const senaInput = document.getElementById('montoSena');
      if (senaInput) senaInput.value = '';
    }
    recalcTotal();  // actualiza la sección seña/restante en el bar
  }
```

---

## Orden de implementación

| # | Tarea | Líneas afectadas | Riesgo |
|---|---|---|---|
| 1 | Reescribir CSS del `.vr-bottom-bar` (sticky → fixed + seña/restante styles) | Líneas 964-1049 | Bajo |
| 2 | Agregar `padding-bottom` a `.vr-page` | Línea 43-45 | Bajo |
| 3 | Agregar HTML de seña/restante en el bottom bar | Líneas 1794-1806 | Bajo |
| 4 | Reescribir `recalcTotal()` para incluir seña/restante | Líneas 1931-1958 | Medio |
| 5 | Actualizar `toggleSenaVisibility()` | Líneas 2121-2124 | Bajo |
| 6 | Agregar dark mode para seña/restante en el bar | Línea ~1468 | Bajo |
| 7 | Test visual en desktop y mobile | Manual | — |

---

## Notas de diseño

- **`position: fixed`** en vez de `sticky` asegura que el bar siempre esté pegado al viewport, sin depender del scroll del contenedor.
- **`padding-bottom: 6rem`** (desktop) y **`8rem`** (mobile) en `.vr-page` evita que el último item quede oculto detrás del bar. En mobile es más grande porque el bar se apila verticalmente.
- La sección **Seña / Restante** usa `display: none` por defecto y se activa con clase `.visible` vía JS cuando `montoSena > 0`.
- En mobile, la sección seña/restante se muestra como flex row entre la sección de total y el botón de confirmar, con bordes horizontales en vez de verticales.
- **`z-index: 1000`** asegura que el bar esté por encima de los items pero por debajo del bottom sheet (z-index: 10000).
- La función `recalcTotal()` ahora se llama también desde el input de seña (ya lo hace vía línea 3205), pero además actualiza la visibilidad de la sección seña/restante.
