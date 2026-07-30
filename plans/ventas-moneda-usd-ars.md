# Plan: Moneda USD/ARS en Listado y Detalle de Pedidos

## Problema

En `https://localhost:8000/ventas/` (listado y detalle de pedidos), los montos se muestran siempre con prefijo `$` sin distinguir si el pago es en ARS o USD. En cambio, `venta-rapida` y `reportes` ya manejan correctamente la distinción y conversión de moneda.

## Estado Actual

| Feature | venta-rapida | reportes | /ventas/ list | /ventas/ detail |
|---------|-------------|----------|---------------|-----------------|
| Moneda por ítem (ARS/USD) | ✅ Select + toggle | ❌ N/A | ❌ | ⚠️ Solo en edit mode |
| Prefijo $ vs U$S | ✅ | ✅ Chart toggle | ❌ Siempre $ | ❌ Siempre $ |
| ARS equivalent para USD | ❌ | ✅ Con tipo_cambio | ❌ | ❌ |
| Moneda en pagos (PagoPedido) | N/A | N/A | ❌ | ❌ Sin campo moneda |
| Moneda en seña | ✅ | N/A | ❌ | ✅ Funciona |
| `tipo_cambio` en template | N/A | ✅ | ❌ | ❌ |

## Arquitectura de Cambios

```mermaid
flowchart TD
    A["PagoPedido Model"] -->|Add moneda field| B["Migration 0049"]
    B --> C["PagoPedidoForm"]
    C --> D["pago_pedido_add view"]
    
    E["pedido_list view"] -->|Pass tipo_cambio| F["pedido_list.html"]
    F -->|U$S prefix + ARS badge| G["List UI"]
    
    H["pedido_detail view"] -->|Pass tipo_cambio| I["pedido_detail.html"]
    I -->|Fix price prefix| J["Item prices"]
    I -->|Add moneda select| K["Add pago form"]
    I -->|Show currency| L["Pagos list"]
    I -->|ARS equivalent| M["All USD amounts"]
    
    style A fill:#4f46e5,color:#fff
    style B fill:#4f46e5,color:#fff
    style E fill:#059669,color:#fff
    style H fill:#059669,color:#fff
```

## Cambios Detallados

### 1. Modelo: `PagoPedido.moneda`

`ventas/models.py` — Agregar campo `moneda` al modelo `PagoPedido`:

```python
moneda = models.CharField(
    max_length=3, choices=Pedido.MONEDA_CHOICES, default='ARS', blank=True,
    verbose_name="Moneda del pago",
)
```

### 2. Migración

Generar `ventas/migrations/0049_pagopedido_moneda.py` tras modificar el modelo.

### 3. Form: `PagoPedidoForm`

`ventas/forms.py` — Agregar campo `moneda`:

```python
class PagoPedidoForm(forms.ModelForm):
    class Meta:
        model = PagoPedido
        fields = ['monto', 'metodo_pago', 'moneda', 'notas']
```

### 4. View: `pedido_list`

`ventas/views.py` línea 976 — Agregar `tipo_cambio` al contexto:

```python
from produccion.models import TipoCambio
# ...
'tipo_cambio': TipoCambio.dolar_actual(),
```

### 5. Template: `pedido_list.html`

- Línea 148: Cambiar `${{ p.monto_total }}` por lógica que use `p.moneda_pago` para mostrar `U$S` o `$`
- Si algún ítem del pedido está en USD, mostrar badge `U$S` + ARS equivalente entre paréntesis
- Agregar helper tag o inline logic: `{% if p.moneda_pago == 'USD' %}U$S{% else %}${% endif %}`

### 6. View: `pedido_detail`

`ventas/views.py` línea 1481 — Agregar `tipo_cambio` al contexto:

```python
'tipo_cambio': TipoCambio.dolar_actual(),
```

### 7. Template: `pedido_detail.html` — Precios de ítems

- Línea 192: `${{ d.precio_final_cobrado|pesos }}` → usar `d.moneda_pago` para prefijo
- Mostrar equivalente ARS en tooltip/badge si `d.moneda_pago == 'USD'`

### 8. Template: `pedido_detail.html` — Header montos

- Línea 35: `Pagado: ${{ tp|pesos }}` → agregar indicador de moneda mixta o breakdown
- Línea 39: `Restante: ${{ sp|pesos }}` → ídem

### 9. Template: `pedido_detail.html` — Form Agregar Pago

- Líneas 395-419: Agregar select `moneda` junto a `metodo_pago` y `notas`

### 10. View: `pago_pedido_add`

`ventas/views.py` línea 3992 — Ya usa `PagoPedidoForm`; el form incluirá `moneda` automáticamente si se actualiza el form.

### 11. Template: `pedido_detail.html` — Pagos listados

- Línea 374: `${{ pago.monto|pesos }}` → usar `pago.moneda` para prefijo

### 12. Template: Equivalentes ARS

Donde se muestren montos USD, agregar badge pequeño con equivalente ARS usando `tipo_cambio`:

```django
{% if moneda == 'USD' and tipo_cambio %}
  <span class="text-[10px] text-slate-400">(~${{ monto|multiply:tipo_cambio|pesos }} ARS)</span>
{% endif %}
```

Nota: Se requiere un template tag `multiply` o usar `widthratio` + ajuste.

### 13. Verificación de consistencia

- `venta_rapida.html` ya maneja moneda correctamente (toggle `$`/`U$S`, select ARS/USD)
- `reportes.html` ya tiene toggle ARS/USD con `TipoCambio.dolar_actual()`
- `pedido_detail.html` add-item modals (stock, producir, libre) ya incluyen select `moneda_pago` (líneas 1708, 1786, 1841) ✅

## Archivos a Modificar

| Archivo | Cambio |
|---------|--------|
| `ventas/models.py` | Agregar `PagoPedido.moneda` |
| `ventas/forms.py` | Actualizar `PagoPedidoForm.Meta.fields` |
| `ventas/views.py` | `pedido_list`: agregar `tipo_cambio` al contexto |
| `ventas/views.py` | `pedido_detail`: agregar `tipo_cambio` al contexto |
| `templates/ventas/pedido_list.html` | Prefijo moneda + ARS badge en columna Monto |
| `templates/ventas/pedido_detail.html` | Prefijo moneda en precios ítems, pagos, header |
| `templates/ventas/pedido_detail.html` | Agregar select moneda en form Agregar Pago |
| `templates/ventas/pedido_detail.html` | ARS equivalent para montos USD |
| `ventas/templatetags/ventas_tags.py` | (Opcional) Agregar `multiply` filter |

## Migración requerida

```bash
python manage.py makemigrations ventas
```
