# Plan: Field Limits & Client-Side Validation

## 1. Model Field Constraint Audit & Fixes

### 1.1 `ventas/models.py`

| Field | Current | Proposed | Reason |
|---|---|---|---|
| `DetallePedido.costo_insumos_manual` | `max_digits=12` | `max_digits=15` | Match recently fixed `monto_total` |
| `DetallePedido.costo_corte_manual` | `max_digits=12` | `max_digits=15` | Same |
| `DetallePedido.costo_confeccion_manual` | `max_digits=12` | `max_digits=15` | Same |
| `PagoPedido.monto` | `max_digits=12` | `max_digits=15` | Consistency |
| `CostoTramoEnvio.costo_estandar` | `max_digits=10` | `max_digits=12` | Conservative |

- **Migration**: `ventas/migrations/0033_increase_cost_digits.py`

### 1.2 `produccion/models.py`

| Field | Current | Proposed | Reason |
|---|---|---|---|
| `Modelo.precio_lista` | `max_digits=10` | `max_digits=14` | Prices can exceed 99M ARS |
| `Modelo.costo_corte` | `max_digits=10` | `max_digits=12` | |
| `Modelo.costo_confeccion` | `max_digits=10` | `max_digits=12` | |
| `UnidadFisica.costo_corte_real` | `max_digits=10` | `max_digits=12` | |
| `UnidadFisica.costo_confeccion_real` | `max_digits=10` | `max_digits=12` | |
| `Taller.precio_estandar_corte` | `max_digits=10` | `max_digits=12` | |
| `Taller.precio_estandar_confeccion` | `max_digits=10` | `max_digits=12` | |
| `Insumo.costo_unitario` | `max_digits=10` | `max_digits=12` | |
| `CompraProveedor.tipo_cambio` | `max_digits=10` | `max_digits=12` | |
| `DetalleCompra.precio_unitario` | `max_digits=10` | `max_digits=12` | |
| `PagoProveedor.monto` | `max_digits=12` | `max_digits=15` | Consistency |
| `PagoTaller.monto_total` | `max_digits=12` | `max_digits=15` | Consistency |

- **Migration**: `produccion/migrations/0041_increase_digits.py`

### 1.3 `fiscal/models.py` (optional - less critical)
All fiscal models use `max_digits=12` which is sufficient for ARS amounts under 10B. No changes needed unless transactions exceed this.

---

## 2. Client-Side Validation Strategy

### 2.1 Problem
Current state uses `PrecioFormatter` (in `base.html`) which only formats thousands separators — it does **not** validate max length, max value, or prevent bad input.

### 2.2 Solution: Enhanced `PrecioFormatter`

Extend the existing `PrecioFormatter` in `templates/base.html` to add:

```javascript
// New: max length validation for [data-pf] fields
// New: visual error feedback (red border + error message above input)
// New: prevent form submission when validation errors exist

PrecioFormatter = {
  // existing: parse, set, attach
  MAX_DIGITS: 13,       // max digits before decimal
  MAX_DECIMALS: 2,      // decimal places allowed
  
  validate(input) {
    const raw = input.value.replace(/[^0-9,.]/g, '');
    const parsed = this.parse(raw);
    if (parsed > 9999999999999) { // 13 digits max
      return { valid: false, msg: 'El valor excede el máximo permitido' };
    }
    return { valid: true };
  },
  
  showError(input, msg) {
    input.classList.add('border-red-500', 'ring-red-200');
    let err = input.parentNode.querySelector('.pf-error');
    if (!err) {
      err = document.createElement('p');
      err.className = 'pf-error text-xs text-red-600 font-semibold mt-1';
      input.parentNode.insertBefore(err, input);
    }
    err.textContent = msg;
  },
  
  clearError(input) {
    input.classList.remove('border-red-500', 'ring-red-200');
    const err = input.parentNode.querySelector('.pf-error');
    if (err) err.remove();
  }
};
```

### 2.3 Input-Level `maxlength` and `inputmode` Attributes

Add to all money/price inputs in templates:

| Template | Input | Add |
|---|---|---|
| `pedido_detail.html` | `detalle_*_precio_final_cobrado` | `maxlength="16"` |
| `pedido_detail.html` | `detalle_*_costo_*_manual` | `maxlength="14"` |
| `pedido_detail.html` | `monto_sena` | `maxlength="14"` |
| `pedido_form.html` | All money inputs | `maxlength="16"` |
| `venta_rapida.html` | precio, seña | `maxlength="16"` |
| `produccion/modelo_form.html` | precio_lista, costos | `maxlength="14"` |
| `produccion/taller_form.html` | precios estándar | `maxlength="14"` |
| `produccion/insumo_form.html` | costo_unitario | `maxlength="14"` |
| `produccion/unidad_form.html` | costos reales | `maxlength="14"` |
| `produccion/compra_proveedor_form.html` | precios, tipo_cambio | `maxlength="14"` |
| `produccion/pago_comprobante.html` | monto | `maxlength="16"` |
| `fiscal/facturar_manual.html` | montos | `maxlength="16"` |

### 2.4 Form-Level Validation on Submit

Add a global submit handler that validates all `[data-pf]` fields before form submission:

```javascript
document.addEventListener('submit', function(e) {
  const form = e.target;
  let hasErrors = false;
  form.querySelectorAll('[data-pf]').forEach(function(inp) {
    if (!PrecioFormatter.validate(inp).valid) {
      PrecioFormatter.showError(inp, PrecioFormatter.validate(inp).msg);
      hasErrors = true;
    } else {
      PrecioFormatter.clearError(inp);
    }
  });
  if (hasErrors) {
    e.preventDefault();
    e.stopPropagation();
  }
}, true); // capture phase to run before other handlers
```

---

## 3. Template Changes for Error Display

### 3.1 CSS for Error State (add to `base.html` `<style>` block)

```css
/* ── Validation Error State ── */
input.pf-error-state,
select.pf-error-state {
    border-color: #ef4444 !important;
    box-shadow: 0 0 0 2px rgba(239,68,68,0.15) !important;
}
.pf-error-msg {
    display: block;
    margin-top: 0.25rem;
    font-size: 0.75rem;
    font-weight: 600;
    color: #ef4444;
}
```

### 3.2 Input Wrapper Pattern

For each money input in templates, ensure it's wrapped in a container that allows the error message to appear above the input:

```html
<!-- Current (in pedido_detail.html) -->
<input form="pedidoEditForm" name="detalle_{{ d.pk }}_precio_final_cobrado" ...>

<!-- Proposed -->
<div class="relative">
  <p class="pf-error-msg hidden"></p>
  <input form="pedidoEditForm" name="detalle_{{ d.pk }}_precio_final_cobrado" ...>
</div>
```

However, wrapping ALL money inputs across ALL templates is invasive. **Better approach**: Use JS to dynamically insert error messages **above** the invalid input (via `insertBefore`), without requiring HTML wrapper changes.

---

## 4. Backend Validation (Django Forms)

### 4.1 Add `max_value` validators to Django Form DecimalFields

In `ventas/forms.py` `PedidoForm`:
```python
monto_sena = forms.DecimalField(
    required=False,
    min_value=Decimal('0'),
    max_value=Decimal('9999999999999'),  # 13 digits max
    ...
)
```

In all forms with DecimalFields, add appropriate `max_value` validators.

---

## 5. Implementation Order

### Phase 1: Backend (Model + Form constraints)
1. Increase `max_digits` on all affected model fields in `ventas`, `produccion`
2. Create and apply migrations
3. Add `max_value` to Django Form DecimalFields

### Phase 2: Client-Side (PrecioFormatter enhancement)
4. Extend `PrecioFormatter` with `validate`, `showError`, `clearError` functions
5. Add global submit validation handler
6. Add CSS for error states

### Phase 3: Template (input attributes)
7. Add `maxlength` to all money inputs
8. Test each form page

### Phase 4: Verification
9. Test with large values that exceed limits
10. Verify error messages appear above inputs in red
11. Verify form submission is blocked when errors exist
