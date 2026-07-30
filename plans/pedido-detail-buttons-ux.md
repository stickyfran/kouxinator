# Plan: Mejorar UX del botón "Quitar" en Pedido Detail

## Problema

En [`pedido_detail.html`](templates/ventas/pedido_detail.html), el botón **"Quitar"** de cada ítem:
1. Está en el **card footer** (`.pd-item-actions`) → hay que scrollear dentro del card para verlo
2. Navega a una **página separada** de confirmación ([`confirm_delete.html`](templates/ventas/confirm_delete.html:1)) en vez de eliminar inline

En [`venta_rapida.html`](templates/ventas/venta_rapida.html:4044), el botón de eliminar está en el **card header** como un botón X grande, y la eliminación es **AJAX inline con animación**.

## Análisis de diferencias

| Aspecto | `pedido_detail.html` (actual) | `venta_rapida.html` (deseado) |
|---------|------------------------------|-------------------------------|
| Ubicación "Quitar" | Card footer (`.pd-item-actions`, línea 866) | Card header (`.card-header`, línea 2120) |
| Estilo | Link "Quitar" con icono trash | Botón X circular grande (`btn-remove-item`) |
| Flujo eliminación | GET a `confirm_delete.html` → POST → redirect | fetch POST → JSON → animación `.removing` |
| Animación | ❌ No | ✅ CSS `.removing` con slide-out |
| Actualización total | ❌ No (redirect) | ✅ `recalcTotal()` inline |

## Cambios a realizar

### 1. CSS: Agregar estilo `btn-remove-item`

Agregar en el bloque `<style>` de [`pedido_detail.html`](templates/ventas/pedido_detail.html) (después de línea 518, zona de animaciones):

```css
/* Remove button in card header (like venta_rapida) */
.pd-item-row .btn-remove-item {
  margin-left: auto;
  color: #f87171;
  display: flex;
  align-items: center;
  justify-content: center;
  width: var(--touch-sm);
  height: var(--touch-sm);
  border-radius: 9999px;
  background: transparent;
  border: none;
  cursor: pointer;
  font-size: 1rem;
  -webkit-tap-highlight-color: transparent;
  touch-action: manipulation;
  flex-shrink: 0;
  transition: all var(--t-fast);
}
.pd-item-row .btn-remove-item:hover { color: #dc2626; background: rgba(220,38,38,0.08); }
.pd-item-row .btn-remove-item:active { background: rgba(220,38,38,0.15); }
```

### 2. Modificar card headers: agregar botón X

**Stock items** (líneas 838-839 actuales):
```diff
- <div class="pd-card-header"><i class="fas fa-box"></i> Stock ...</div>
+ <div class="pd-card-header"><i class="fas fa-box"></i> Stock ...<button type="button" class="btn-remove-item" onclick="eliminarItem(this, {{ d.pk }})" title="Quitar ítem"><i class="fas fa-times"></i></button></div>
```

**Producir/Custom items** (línea 871 actual):
```diff
- <div class="pd-card-header"><i class="fas ..."></i> ...</div>
+ <div class="pd-card-header"><i class="fas ..."></i> ...<button type="button" class="btn-remove-item" onclick="eliminarItem(this, {{ d.pk }})" title="Quitar ítem"><i class="fas fa-times"></i></button></div>
```

**Libre items** (línea 876 actual):
```diff
- <div class="pd-card-header"><i class="fas fa-edit"></i> Libre</div>
+ <div class="pd-card-header"><i class="fas fa-edit"></i> Libre<button type="button" class="btn-remove-item" onclick="eliminarItem(this, {{ d.pk }})" title="Quitar ítem"><i class="fas fa-times"></i></button></div>
```

### 3. Remover "Quitar" del card footer

En cada `.pd-item-actions`, remover la línea:
```html
<a href="{% url 'ventas:detalle_delete' d.pk %}" class="pd-item-action-btn" style="background:#fef2f2;color:#991b1b;border-color:#fecaca;"><i class="fas fa-trash"></i> Quitar</a>
```

**Stock items**: línea 866
**Producir/Custom items**: línea 873
**Libre items**: línea 876 (no tiene Quitar actualmente)

### 4. Agregar JS inline para AJAX + animación

Agregar al final del bloque `{% block content %}` (después de línea 999, antes de `{% endblock %}`):

```javascript
<script>
/* ── Eliminar ítem inline con AJAX (como venta_rapida) ── */
function eliminarItem(btn, detallePk) {
  if (!confirm('¿Quitar este ítem del pedido?')) return;
  
  var row = btn.closest('.pd-item-row');
  if (!row) return;
  
  row.classList.add('removing');
  
  fetch('/ventas/detalles/' + detallePk + '/eliminar/', {
    method: 'POST',
    headers: {
      'X-CSRFToken': document.querySelector('[name=csrfmiddlewaretoken]')?.value || '',
      'X-Requested-With': 'XMLHttpRequest'
    }
  })
  .then(function(r) { return r.json(); })
  .then(function(data) {
    if (data.ok) {
      setTimeout(function() {
        row.remove();
        actualizarTotalPedido();
        // Mostrar empty state si no quedan items
        var container = document.getElementById('itemsContainer');
        if (container && container.querySelectorAll('.pd-item-row').length === 0) {
          var emptyState = container.nextElementSibling;
          if (emptyState && emptyState.classList.contains('pd-empty-state')) {
            emptyState.style.display = '';
          }
        }
      }, 450);
    } else {
      row.classList.remove('removing');
      alert('Error al eliminar: ' + (data.msg || 'Error desconocido'));
    }
  })
  .catch(function(err) {
    row.classList.remove('removing');
    alert('Error de conexión: ' + err.message);
  });
}

/* ── Actualizar total en bottom bar ── */
function actualizarTotalPedido() {
  // Por ahora, recargar la página para obtener el total actualizado
  // (o se puede implementar un endpoint JSON)
  location.reload();
}
</script>
```

**Nota**: Se usa `confirm()` antes de eliminar (a diferencia de venta_rapida que elimina directo), porque en pedidos existentes es más seguro pedir confirmación.

### 5. Actualización del total

Opción simple: `location.reload()` después de eliminar. Esto es consistente con el comportamiento actual donde el detalle_delete redirige a la página de detalle.

Opción avanzada: Crear un endpoint JSON `/ventas/pedidos/<pk>/total/` que devuelva `{"total": 12345}` y actualizar el DOM sin recargar.

## Archivos a modificar

| Archivo | Cambios |
|---------|---------|
| [`templates/ventas/pedido_detail.html`](templates/ventas/pedido_detail.html) | (1) CSS: agregar `.btn-remove-item`; (2) 3× card-header: agregar botón X; (3) 2× card-footer: remover "Quitar"; (4) JS: función `eliminarItem()` + `actualizarTotalPedido()` |

## Backend

Sin cambios. La vista [`detalle_delete`](ventas/views.py:1972) ya soporta AJAX vía `_ajax_or_redirect` (respuesta JSON cuando `X-Requested-With: XMLHttpRequest`).

## Riesgos y consideraciones

1. **Confirmación**: Se usa `confirm()` para evitar eliminaciones accidentales en pedidos existentes. En venta_rapida no hay confirmación porque es un flujo de creación.
2. **CSRF Token**: Se obtiene del primer `[name=csrfmiddlewaretoken]` en la página. El formulario principal (`pedidoEditForm`) tiene CSRF, así que funciona.
3. **Total**: La opción de `location.reload()` es la más simple y segura. Si el usuario quiere evitar recarga, se puede crear un endpoint posteriormente.
4. **Stock disponible**: Al eliminar un ítem, la unidad asociada vuelve a stock disponible (ya lo maneja la vista). Al recargar la página, el stock se reflejará correctamente.
