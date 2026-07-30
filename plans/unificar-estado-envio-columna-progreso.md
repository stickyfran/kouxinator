# Plan: Unificar Estado + Envío en columna "Progreso" con fase + detalle

## Objetivo

Reemplazar las dos columnas actuales del listado de ventas — **Estado** (`estado_logistico`) y **Envío** (`estado_envio`) — por una única columna **"Progreso"** que muestre:

- Un **badge de fase** con color distintivo (PRODUCCIÓN, ENVÍO, CAMBIO, DEVOLUCIÓN, FINALIZADO, CANCELADO)
- Un **texto de detalle** fino debajo (incluyendo progreso de producción de ítems cuando corresponda)
- El **número de tracking** si existe

**NO se modifica el modelo de datos.** Los campos [`estado_envio`](ventas/models.py:171) y [`estado_logistico`](ventas/models.py:128) se mantienen intactos. El cambio es puramente en la capa de presentación (vista + template).

---

## Arquitectura actual (referencia)

### Campo `estado_envio` (CharField, 10 opciones fijas)

Definido en [`ESTADO_ENVIO_CHOICES`](ventas/models.py:322):

| Key | Display |
|-----|---------|
| `ENVIAR` | Empaquetar |
| `EN_CAMINO` | En Camino |
| `ENTREGADO` | Entregado |
| `DEVOLUCION` | Devolución |
| `CAMBIO` | Cambio |
| `ENVIO_KOUX` | Envío hacia Koux |
| `RECIBIDO_KOUX` | Recibido en Koux |
| `CAMBIO_ENVIAR` | Enviar Cambio |
| `CAMBIO_EN_CAMINO` | Cambio en Camino |
| `CAMBIO_ENTREGADO` | Cambio Entregado |

### Campo `estado_logistico` (FK a `EstadoPedido`, dinámico)

Registros creados dinámicamente via `get_or_create`. Los nombres usados actualmente:

| Nombre | Color | Ícono | Se crea en |
|--------|-------|-------|------------|
| `En Producción` | `#f59e0b` | `fa-industry` | [`ventas/views.py:1991`](ventas/views.py:1991) |
| `Listo para Entregar` | `#10b981` | `fa-box-open` | [`ventas/views.py:973`](ventas/views.py:973) |
| `Proceso de Envío` | — | — | [`ENVIO_A_LOGISTICO` mapping](ventas/models.py:340) |
| `Finalizado` | `#374151` | `fa-flag-checkered` | [`ventas/views.py:1757`](ventas/views.py:1757) |
| `Devolución` | — | — | [`ENVIO_A_LOGISTICO` mapping](ventas/models.py:343) |
| `Cambio` | — | — | [`ENVIO_A_LOGISTICO` mapping](ventas/models.py:344) |
| `Enviado` | — | — | [`sync_ml_statuses.py:41`](ventas/management/commands/sync_ml_statuses.py:41) |
| `Entregado` | — | — | [`sync_ml_statuses.py:42`](ventas/management/commands/sync_ml_statuses.py:42) |
| `Cancelado` | — | — | [`sync_ml_statuses.py:43`](ventas/management/commands/sync_ml_statuses.py:43) |
| `Pendiente de Pago` | — | — | [`sync_ml_statuses.py:44`](ventas/management/commands/sync_ml_statuses.py:44) |
| `Listo para Enviar` | — | — | [`sync_ml_statuses.py:40`](ventas/management/commands/sync_ml_statuses.py:40) |

### Estados de producción de `UnidadFisica`

Definidos en [`produccion/models.py`](produccion/models.py:795) como `ESTADOS`:

| Key | Display |
|-----|---------|
| `PENDIENTE` | Pendiente de Inicio |
| `CORTE` | En Taller de Corte |
| `CORTE_LISTO` | Corte Listo en Stock |
| `CONFECCION` | En Confección |
| `STOCK` | En Stock Local |
| `VENDIDO` | Vendido |
| `PERSONALIZADA` | Personalizada/Pendiente |

---

## Diseño de la nueva columna "Progreso"

### 6 Fases (badge principal)

Cada fase tiene un color y un ícono fijo. La fase se determina combinando `estado_logistico.nombre` y `estado_envio`.

| Fase | Color badge | Ícono | Se activa cuando... |
|------|-------------|-------|---------------------|
| **PRODUCCIÓN** | `#f59e0b` (naranja) | `fa-industry` | `estado_logistico` es `En Producción`, `Listo para Entregar`, `Pendiente de Pago`, o `Listo para Enviar` |
| **ENVÍO** | `#3b82f6` (azul) | `fa-truck` | `estado_envio` es `ENVIAR`, `EN_CAMINO`, `ENTREGADO`; o `estado_logistico` es `Proceso de Envío`, `Enviado`, `Entregado` |
| **CAMBIO** | `#f97316` (naranja oscuro) | `fa-exchange-alt` | `estado_envio` es `CAMBIO`, `CAMBIO_ENVIAR`, `CAMBIO_EN_CAMINO`, `CAMBIO_ENTREGADO`; o `estado_logistico` es `Cambio` |
| **DEVOLUCIÓN** | `#8b5cf6` (violeta) | `fa-undo` | `estado_envio` es `DEVOLUCION`, `ENVIO_KOUX`, `RECIBIDO_KOUX`; o `estado_logistico` es `Devolución` |
| **FINALIZADO** | `#374151` (gris oscuro) | `fa-flag-checkered` | `estado_logistico` es `Finalizado` |
| **CANCELADO** | `#ef4444` (rojo) | `fa-ban` | `estado_logistico` es `Cancelado` |

### Detalle fino (texto debajo del badge)

El detalle se determina según la fase y el estado concreto:

#### Fase PRODUCCIÓN

| Condición | Detalle |
|-----------|---------|
| `estado_logistico.nombre == 'Pendiente de Pago'` | `"Esperando confirmación de pago"` |
| `estado_logistico.nombre == 'En Producción'` | Resumen de ítems: `"2 listos · 1 en corte · 1 en confección"` (ver algoritmo abajo) |
| `estado_logistico.nombre == 'Listo para Entregar'` | `"Todos los ítems listos"` |
| `estado_logistico.nombre == 'Listo para Enviar'` | `"Listo para despachar"` |
| Sin `estado_logistico` ni `estado_envio` (local, nuevo) | `"Pendiente de inicio"` |

**Algoritmo de resumen de producción:**

Para pedidos en fase PRODUCCIÓN con `estado_logistico.nombre == 'En Producción'`:
1. Iterar sobre `pedido.items.all()` (ya prefetcheados con `unidad_fisica`)
2. Para cada `DetallePedido` con `unidad_fisica` no nula, leer `unidad_fisica.estado_produccion`
3. Agrupar por estado usando labels abreviados:

| `estado_produccion` | Label corto |
|---------------------|-------------|
| `PENDIENTE` | `pendiente` |
| `CORTE` | `en corte` |
| `CORTE_LISTO` | `corte listo` |
| `CONFECCION` | `en confección` |
| `STOCK` | `listo` |
| `VENDIDO` | `listo` |
| `PERSONALIZADA` | `pendiente` |

4. Formatear: `"{count} {label}"` para cada grupo que tenga count > 0, unidos por ` · `
5. Ejemplo: `"2 listos · 1 en corte · 1 pendiente"`
6. Si no hay ítems con unidad_fisica: `"Sin ítems asignados"`
7. Si todos los ítems están en STOCK o VENDIDO: no se llega a esta rama (ya sería `Listo para Entregar`)

#### Fase ENVÍO

| Condición | Detalle |
|-----------|---------|
| `estado_envio == 'ENVIAR'` | `"Empaquetar"` |
| `estado_envio == 'EN_CAMINO'` | `"En camino"` |
| `estado_envio == 'ENTREGADO'` | `"Entregado"` |
| `estado_logistico.nombre == 'Proceso de Envío'` y sin `estado_envio` | `"Pendiente de envío"` |
| `estado_logistico.nombre == 'Enviado'` | `"Despachado"` |
| `estado_logistico.nombre == 'Entregado'` | `"Entregado"` |

#### Fase CAMBIO

| Condición | Detalle |
|-----------|---------|
| `estado_envio == 'CAMBIO'` | `"Cambio solicitado"` |
| `estado_envio == 'CAMBIO_ENVIAR'` | `"Preparando envío de cambio"` |
| `estado_envio == 'CAMBIO_EN_CAMINO'` | `"Cambio en camino"` |
| `estado_envio == 'CAMBIO_ENTREGADO'` | `"Cambio entregado"` |
| `estado_logistico.nombre == 'Cambio'` y sin `estado_envio` | `"Cambio solicitado"` |

#### Fase DEVOLUCIÓN

| Condición | Detalle |
|-----------|---------|
| `estado_envio == 'DEVOLUCION'` | `"Devolución solicitada"` |
| `estado_envio == 'ENVIO_KOUX'` | `"En camino a Koux"` |
| `estado_envio == 'RECIBIDO_KOUX'` | `"Recibido en Koux"` |
| `estado_logistico.nombre == 'Devolución'` y sin `estado_envio` | `"Devolución en proceso"` |

#### Fase FINALIZADO

| Condición | Detalle |
|-----------|---------|
| Pedido con `requiere_envio == False` | `"Entrega en local"` |
| Pedido con `requiere_envio == True` | `"Pedido completado"` |
| Default | `"Completado"` |

#### Fase CANCELADO

| Condición | Detalle |
|-----------|---------|
| Siempre | `"Pedido cancelado"` |

### Tracking number

Si el último [`MovimientoEnvio`](ventas/models.py:437) tiene `numero_seguimiento`, se muestra debajo del detalle con formato:
```
📦 AB123456789AR
```

---

## Cambios en la vista [`pedido_list`](ventas/views.py:301)

### 1. Nueva función helper: `compute_progreso(pedido)`

```python
def compute_progreso(pedido):
    """
    Retorna un dict con la info de progreso para la columna unificada.
    {
        'fase': 'PRODUCCION'|'ENVIO'|'CAMBIO'|'DEVOLUCION'|'FINALIZADO'|'CANCELADO',
        'fase_label': 'Producción'|'Envío'|'Cambio'|'Devolución'|'Finalizado'|'Cancelado',
        'fase_color': '#f59e0b',
        'fase_icono': 'fa-industry',
        'detalle': '2 listos · 1 en corte',
        'tracking': 'AB123456789AR' o None,
    }
    """
```

**Algoritmo de determinación de fase (en orden de prioridad):**

1. Si `estado_logistico.nombre == 'Cancelado'` → CANCELADO
2. Si `estado_logistico.nombre == 'Finalizado'` → FINALIZADO
3. Si `estado_envio` en `['CAMBIO', 'CAMBIO_ENVIAR', 'CAMBIO_EN_CAMINO', 'CAMBIO_ENTREGADO']` o `estado_logistico.nombre == 'Cambio'` → CAMBIO
4. Si `estado_envio` en `['DEVOLUCION', 'ENVIO_KOUX', 'RECIBIDO_KOUX']` o `estado_logistico.nombre == 'Devolución'` → DEVOLUCIÓN
5. Si `estado_envio` en `['ENVIAR', 'EN_CAMINO', 'ENTREGADO']` o `estado_logistico.nombre` en `['Proceso de Envío', 'Enviado', 'Entregado']` → ENVÍO
6. Si `estado_logistico.nombre` en `['En Producción', 'Listo para Entregar', 'Pendiente de Pago', 'Listo para Enviar']` → PRODUCCIÓN
7. Default (sin estado) → PRODUCCIÓN (con detalle "Pendiente de inicio")

**Algoritmo de detalle de producción:**

```python
def _compute_produccion_detalle(pedido):
    """Calcula el resumen de producción para un pedido en fase PRODUCCIÓN."""
    items = list(pedido.items.all())  # ya prefetcheados
    if not items:
        return "Sin ítems"
    
    PROD_LABELS = {
        'PENDIENTE': 'pendiente',
        'CORTE': 'en corte',
        'CORTE_LISTO': 'corte listo',
        'CONFECCION': 'en confección',
        'STOCK': 'listo',
        'VENDIDO': 'listo',
        'PERSONALIZADA': 'pendiente',
    }
    
    conteo = {}
    sin_unidad = 0
    
    for item in items:
        u = item.unidad_fisica
        if not u:
            sin_unidad += 1
            continue
        label = PROD_LABELS.get(u.estado_produccion, u.estado_produccion.lower())
        conteo[label] = conteo.get(label, 0) + 1
    
    partes = []
    # Orden fijo para consistencia visual
    for label in ['listo', 'en confección', 'corte listo', 'en corte', 'pendiente']:
        if conteo.get(label, 0) > 0:
            partes.append(f"{conteo[label]} {label}")
    
    if sin_unidad > 0:
        partes.append(f"{sin_unidad} sin asignar")
    
    return " · ".join(partes) if partes else "Sin ítems asignados"
```

### 2. Modificaciones en `pedido_list()`

- Después del prefetch actual (línea ~409), agregar el prefetch de `items__unidad_fisica` (ya existe)
- En el loop `for p in page_pedidos` (línea ~439), llamar a `compute_progreso(p)` y adjuntarlo al objeto: `p._progreso = compute_progreso(p)`
- Agregar al contexto los colores e íconos de fase para usarlos en el template

### 3. Reorganización de los filtros (badges superiores)

Los badges de filtro actualmente muestran `EstadoPedido` individuales. Se reemplazan por badges de fase:

```
[Todos] [Producción (N)] [Envío (N)] [Cambio (N)] [Devolución (N)] [Finalizados (N)] [Cancelados (N)]
```

Cada badge de fase filtra por la combinación correspondiente de `estado_logistico` + `estado_envio` usando la misma lógica que `compute_progreso()` pero aplicada como filtro de queryset.

Ejemplo para el filtro "Producción":
```python
Q(estado_logistico__nombre__in=['En Producción', 'Listo para Entregar', 'Pendiente de Pago', 'Listo para Enviar'])
```

El parámetro de URL cambia de `?estado=X` a `?fase=produccion|envio|cambio|devolucion|finalizados|cancelados`.

---

## Cambios en el template [`pedido_list.html`](templates/ventas/pedido_list.html)

### 1. Header de la tabla (líneas 59 y 61)

**Antes:**
```html
<th>Estado</th>
...
<th>Envío</th>
```

**Después:**
```html
<th>Progreso</th>
```
(se elimina la columna Estado y la columna Envío, se agrega una sola Progreso)

### 2. Celdas de datos (líneas 82-125)

**Antes** (dos celdas separadas):
```html
<td><!-- badge de estado_logistico --></td>
...
<td><!-- badge de estado_envio + tracking --></td>
```

**Después** (una sola celda unificada):
```html
<td class="px-3 py-4 text-sm">
    <div class="flex flex-col items-start gap-1">
        <!-- Badge de fase -->
        <span class="inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-semibold text-white whitespace-nowrap"
              style="background-color: {{ p._progreso.fase_color }};">
            <i class="fas {{ p._progreso.fase_icono }} mr-1 text-[10px]"></i>
            {{ p._progreso.fase_label }}
        </span>
        <!-- Detalle fino -->
        <span class="text-[11px] text-slate-500 leading-tight">
            {{ p._progreso.detalle }}
        </span>
        <!-- Tracking (si existe) -->
        {% if p._progreso.tracking %}
        <span class="text-[10px] font-mono text-indigo-500 truncate max-w-28"
              title="{{ p._progreso.tracking }}">
            📦 {{ p._progreso.tracking }}
        </span>
        {% endif %}
    </div>
</td>
```

### 3. Fila expandible (envio-detail-row)

Se mantiene exactamente igual. El historial de envío detallado sigue expandiéndose al hacer clic en la fila. El `colspan` se ajusta de 9 a 8 (una columna menos).

### 4. Badges de filtro superiores (líneas 22-46)

**Antes:** Badges de `EstadoPedido` individuales con `?estado=X`.

**Después:** Badges de fase:
```html
<div class="flex items-center gap-1.5 flex-wrap">
    <a href="?{% if canal_actual %}canal={{ canal_actual }}{% endif %}"
       class="... {% if not fase_actual %}text-white{% else %}...{% endif %}">Todos</a>
    
    <a href="?fase=produccion{% if canal_actual %}&canal={{ canal_actual }}{% endif %}"
       class="..."
       style="{% if fase_actual == 'produccion' %}background-color: #f59e0b;{% else %}color: #f59e0b;{% endif %}">
        {{ produccion_count }} 🏭 Producción
    </a>
    
    <a href="?fase=envio{% if canal_actual %}&canal={{ canal_actual }}{% endif %}"
       class="..."
       style="{% if fase_actual == 'envio' %}background-color: #3b82f6;{% else %}color: #3b82f6;{% endif %}">
        {{ envio_count }} 🚚 Envío
    </a>
    
    <!-- ... etc para cada fase ... -->
</div>
```

---

## Cambios en [`pedido_detail.html`](templates/ventas/pedido_detail.html)

El detalle del pedido NO se modifica en este plan. El detail ya muestra ambos `estado_logistico` y `estado_envio` con sus respectivas secciones (incluyendo el timeline de envío), y eso sigue siendo útil en la vista de detalle.

---

## Archivos a modificar (checklist de implementación)

### Sin cambios en modelo (no se necesita migración)

- [ ] **`ventas/views.py`** — función `pedido_list()`
  - Agregar `compute_progreso()` como helper (puede ser función suelta en el módulo)
  - Agregar `_compute_produccion_detalle()` como helper
  - En el loop de `page_pedidos`, computar `_progreso` para cada pedido
  - Reemplazar la lógica de badges de `estado` por badges de `fase`
  - Cambiar el parámetro de filtro de `estado` a `fase`
  - Actualizar `procesando_states` y queries relacionadas para usar la lógica de fase
  - Agregar conteos por fase al contexto (`produccion_count`, `envio_count`, `cambio_count`, `devolucion_count`, `finalizados_count`, `cancelados_count`)

- [ ] **`templates/ventas/pedido_list.html`**
  - Eliminar `<th>Estado</th>` y `<th>Envío</th>`, agregar `<th>Progreso</th>`
  - Reemplazar las dos celdas (estado + envío) por la celda unificada de progreso
  - Reemplazar los badges de filtro de estado por badges de fase
  - Ajustar `colspan` de la fila expandible de 9 a 8
  - Actualizar los `onclick` y JavaScript si es necesario (no debería)

- [ ] **`ventas/views.py`** — función `pedido_list()` — actualizar `PEDIDO_FIELD_LABELS` si se usa en export/CSV (verificar)

---

## Consideraciones y edge cases

### Pedidos sin ítems
Si un pedido no tiene `DetallePedido`, el detalle de producción muestra `"Sin ítems"`. La fase se determina solo por `estado_logistico` y `estado_envio`.

### Pedidos locales (sin envío)
`requiere_envio=False`, `estado_envio=''`. Si `estado_logistico` es `Finalizado`, fase = FINALIZADO, detalle = `"Entrega en local"`.

### Pedidos con ítems sin `unidad_fisica`
Ítems de tipo ARREGLO o personalizados sin unidad asociada. Se cuentan como `"sin asignar"` en el resumen de producción.

### Pedidos MercadoLibre con reclamos
El `MLOrderClaim` no afecta la columna Progreso directamente. Si hay un reclamo abierto, el `estado_logistico` sigue siendo el que esté seteado. Se podría agregar un indicador visual de reclamo en el futuro como enhancement.

### Filtro de búsqueda por texto
La búsqueda con `?q=` sigue funcionando igual. No se modifica.

### Export CSV
Verificar que el export no dependa de las columnas eliminadas. El CSV puede seguir exportando ambos campos por separado si se desea.

### Color del badge "Procesando" cacheado
Actualmente hay un color `procesando_color` cacheado que se obtiene del `EstadoPedido` "En Cambio" (línea ~893). Con el nuevo sistema de fases, cada fase tiene su color fijo, por lo que esta lógica de caché ya no es necesaria para los badges. Se puede eliminar o simplificar.

---

## Diagrama de flujo: determinación de fase

```mermaid
flowchart TD
    START[Pedido] --> C1{estado_logistico.nombre\n== Cancelado?}
    C1 -->|Sí| CANCELADO[CANCELADO\nbadge rojo]
    C1 -->|No| C2{estado_logistico.nombre\n== Finalizado?}
    C2 -->|Sí| FINALIZADO[FINALIZADO\nbadge gris]
    C2 -->|No| C3{estado_envio en\nCAMBIO, CAMBIO_ENVIAR,\nCAMBIO_EN_CAMINO,\nCAMBIO_ENTREGADO?\no estado_logistico\n== Cambio?}
    C3 -->|Sí| CAMBIO[CAMBIO\nbadge naranja oscuro]
    C3 -->|No| C4{estado_envio en\nDEVOLUCION, ENVIO_KOUX,\nRECIBIDO_KOUX?\no estado_logistico\n== Devolucion?}
    C4 -->|Sí| DEVOLUCION[DEVOLUCION\nbadge violeta]
    C4 -->|No| C5{estado_envio en\nENVIAR, EN_CAMINO,\nENTREGADO?\no estado_logistico en\nProceso de Envio,\nEnviado, Entregado?}
    C5 -->|Sí| ENVIO[ENVIO\nbadge azul]
    C5 -->|No| PRODUCCION[PRODUCCION\nbadge naranja]
```

---

## Rollout

1. **No requiere migración de base de datos** — solo cambios en vista y template
2. Los filtros en URLs guardadas/bookmarks que usen `?estado=X` dejarán de funcionar; se puede agregar un redirect de compatibilidad si se desea
3. El cambio es puramente visual en el listado. El `pedido_detail` y el resto de la app no se ven afectados
4. Si se quiere revertir, basta con restaurar las versiones anteriores de `views.py` y `pedido_list.html`
