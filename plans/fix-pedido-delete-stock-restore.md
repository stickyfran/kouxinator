# Fix: Eliminación de Pedido no restaura stock correctamente

## Bug Report

Al eliminar el Pedido #114 desde `https://localhost:8000/auditoria/3439/`, el stock de la campera no se recuperó. La unidad quedó en estado STOCK pero invisible para las consultas de stock disponible.

## Causa Raíz

### Archivo: [`ventas/views.py`](ventas/views.py:1792) — función `pedido_delete`

```python
# Líneas 1798-1809
for detalle in detalles:
    if detalle.unidad_fisica:
        u = detalle.unidad_fisica
        if (u.pedido_id == pedido.pk) and (u.estado_produccion not in ('CORTE_LISTO', 'CONFECCION', 'STOCK', 'VENDIDO')):
            u.soft_delete(user=request.user)
        else:
            u.estado_produccion = detalle.estado_previo or 'STOCK'
            unidades_to_update.append(u)
    detalle.soft_delete(user=request.user)
if unidades_to_update:
    UnidadFisica.objects.bulk_update(unidades_to_update, ['estado_produccion'])
```

Para una unidad en STOCK vinculada al pedido:
1. `u.pedido_id == pedido.pk` → True
2. `'STOCK' in ('CORTE_LISTO', 'CONFECCION', 'STOCK', 'VENDIDO')` → True → condición general es **False**
3. Entra al `else`: solo restaura `estado_produccion` a STOCK
4. `bulk_update` solo actualiza `['estado_produccion']`

**Falta limpiar:**
- `u.pedido` → sigue apuntando al pedido soft-deleted
- `u.deposito` → sigue en "Pedidos" o depósito del mayorista

### Por qué la unidad se vuelve invisible

[`q_stock_disponible_local()`](produccion/models.py:15) exige TODAS estas condiciones:

| Campo | Requerido | ¿Cumple? |
|---|---|---|
| `estado_produccion = 'STOCK'` | Sí | ✅ |
| `is_deleted = False` | Sí | ✅ |
| `deposito IS NULL` | Sí | ❌ |
| `pedido IS NULL` | Sí | ❌ |
| Sin DetallePedido activo | Sí | ✅ |

Al fallar `pedido__isnull` y `deposito__isnull`, la unidad es invisible.

### Posible impacto en otros flujos

- [`RECIBIDO_KOUX`](ventas/views.py:2983): restaura VENDIDO→STOCK pero no limpia pedido/deposito. El pedido sigue existiendo, así que podría ser intencional.
- [`CAMBIO_ENVIAR`](ventas/views.py:3003): ídem.
- Ambos usan `.save()` (full save) en vez de `bulk_update`, pero igual no setean `pedido=None` ni `deposito=None`.

---

## Plan de Acción

### Paso 1: Diagnóstico — Management Command `diagnosticar_stock_huerfano`

Crear un comando que reporte (solo lectura):

```sql
-- Unidades en STOCK, activas, con pedido soft-deleted
SELECT uf.*, m.nombre, m.color, m.talle, p.id as pedido_id
FROM produccion_unidadfisica uf
JOIN produccion_modelo m ON uf.modelo_id = m.id
JOIN ventas_pedido p ON uf.pedido_id = p.id
WHERE uf.estado_produccion = 'STOCK'
  AND uf.is_deleted = False
  AND uf.pedido_id IS NOT NULL
  AND p.is_deleted = True;

-- Unidades en STOCK, activas, con depósito (sin pedido borrado)
SELECT uf.*, m.nombre, m.color, m.talle, d.nombre as deposito
FROM produccion_unidadfisica uf
JOIN produccion_modelo m ON uf.modelo_id = m.id
LEFT JOIN produccion_deposito d ON uf.deposito_id = d.id
WHERE uf.estado_produccion = 'STOCK'
  AND uf.is_deleted = False
  AND uf.deposito_id IS NOT NULL
  AND uf.pedido_id IS NULL;
```

Agrupar por modelo para responder: "¿cuántas camperas se perdieron?"

#### Formato del reporte de diagnóstico

El comando debe producir dos tablas:

**Tabla A — Unidades con pedido borrado (agrupadas por Modelo/Color/Talle):**

| Modelo | Color | Talle | Cantidad | Pedidos origen |
|---|---|---|---|---|
| Campera Polar | Negro | M | 3 | #114, #156, #203 |
| Campera Rompevientos | Azul | L | 1 | #114 |

**Tabla B — Unidades con depósito pero sin pedido borrado:**

| Modelo | Color | Talle | Cantidad | Depósito |
|---|---|---|---|---|
| Campera Polar | Rojo | S | 2 | Pedidos |

> **Nota:** Solo las unidades de la Tabla A son claramente "huérfanas por bug de eliminación". Las de la Tabla B pueden ser legítimas (mayorista con depósito asignado) o también huérfanas. El comando debe distinguir ambos casos.

### ⚠️ Estado actual de las unidades: NO están perdidas definitivamente

Las unidades afectadas:
- Siguen con `estado_produccion = 'STOCK'`
- **NO** están soft-deleted (`is_deleted = False`)
- Su `DetallePedido` ya fue soft-deleteado

Están **ocultas** (invisibles para `q_stock_disponible_local`) solo por los FK `pedido` y `deposito`. **Al ejecutar la reparación, las unidades se reincorporan automáticamente al stock visible.** No se requiere ninguna otra acción — el stock "vuelve" instantáneamente.

### Paso 2: Reparación — Extender `reconciliar_stock.py`

Agregar flag `--fix-deleted-pedidos` que para cada unidad huérfana:
1. `unidad.pedido = None`
2. `unidad.deposito = None`
3. `unidad.save(update_fields=['pedido', 'deposito'])`
4. Loggear cada reparación con formato: `[FIX] Unidad #X (Modelo Color Talle) ← Pedido #Y`

### Paso 3: Corregir [`pedido_delete`](ventas/views.py:1792)

Modificar el `else` y el `bulk_update`:

```python
else:
    u.estado_produccion = detalle.estado_previo or 'STOCK'
    u.pedido = None       # ← NUEVO: desvincular del pedido
    u.deposito = None     # ← NUEVO: sacar del depósito
    unidades_to_update.append(u)

# ...
if unidades_to_update:
    UnidadFisica.objects.bulk_update(unidades_to_update, ['estado_produccion', 'pedido', 'deposito'])
```

### Paso 4: Revisar `RECIBIDO_KOUX` y `CAMBIO_ENVIAR`

Determinar si también deben limpiar `pedido`/`deposito` cuando devuelven unidades a STOCK. Si la unidad debe quedar disponible para otros pedidos, sí hay que limpiarlos.

### Paso 5: Estrategia de deploy en producción

1. Ejecutar diagnóstico (solo lectura) → medir impacto
2. Backup de base de datos
3. Ejecutar reparación con `--apply`
4. Deploy del fix en [`pedido_delete`](ventas/views.py:1792)
5. Probar: crear pedido con ítem de stock → eliminar pedido → verificar que stock se recupera
