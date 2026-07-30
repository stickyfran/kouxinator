# Plan: Mejora de resolución FK e ítems de pedido en auditoría

## Problemas detectados

1. **FK sin resolver en tabla de cambios**: `estado_logistico_id` muestra `3` en vez de `3 (Web)`
2. **Pedido creado/eliminado no muestra sus ítems**: no se ven los DetallePedido con modelo, talle, color, precio
3. **Falta enriquecer todos los tipos de auditoría**

## Cambios

### 1. `auditoria/models.py` — FK resolution en `cambios_lista`

Agregar método `_enriquecer_valor_fk(campo, cambios)`:
- Si `campo` termina en `_id`, buscar el campo sin `_id` en el mismo dict `cambios`
- Extraer el valor legible (non-None entre old/new)
- Formatear como `"3 (Web)"` si se encontró label, o `"3"` si no

Aplicar en `cambios_lista` a `anterior` y `nuevo` para campos `_id`.

### 2. `auditoria/models.py` — `_ctx_pedido` con ítems

Cuando `obj` es un Pedido:
- Query: `DetallePedido.all_objects.filter(pedido_id=obj.pk).select_related('unidad_fisica__modelo')`
- Para cada item, extraer:
  - `modelo_nombre`: `unidad_fisica.modelo.nombre` si existe, sino `descripcion`
  - `modelo_color`: `unidad_fisica.modelo.color` si existe
  - `talle`: `unidad_fisica.modelo.talle` si existe
  - `precio`: `precio_final_cobrado`
  - `unidad_id`: `unidad_fisica_id`
- Agregar `items` key al contexto dict

### 3. `auditoria/models.py` — `_ctx_unidad_fisica` mejorado

- Agregar talle y color desde `unidad.modelo`
- Agregar link al pedido si tiene
- Agregar `genero` desde modelo

### 4. `auditoria/models.py` — `_ctx_cliente` mejorado

- Agregar `es_mayorista`, `direccion`, cantidad de pedidos

### 5. `templates/auditoria/auditoria_detail.html` — Renderizar items

Agregar sección después de info_cards o dentro del contexto que muestre tabla de ítems si `contexto.items` existe:

```
┌─────────────────────────────────────────────────────────┐
│ 📦 Ítems del Pedido (3)                                 │
│ Modelo          Talle   Color    Precio                 │
│ Atlas           M       Negro    $15,000.00             │
│ Beckham         L       Azul     $12,500.00             │
│ Personalizada   —       —        $8,000.00              │
└─────────────────────────────────────────────────────────┘
```
