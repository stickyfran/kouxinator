# Plan: Mejorar Cambio — Selección de unidades una por una

## Problema Actual

Actualmente, cuando se inicia un **Cambio** (`CAMBIO_ENVIAR`) en un pedido:

1. **TODAS** las unidades actuales del pedido se devuelven a stock (*soft-delete* de todos los `DetallePedido`)
2. Se selecciona **UNA SOLA** unidad de reemplazo en un `<select>` único
3. Esa única unidad se asigna como el nuevo (y único) ítem del pedido

**Problema**: Si un pedido tiene múltiples items (ej: 3 camperas), el cambio reemplaza todo con una sola unidad. No se puede seleccionar **qué** unidades reemplazar y **con qué** reemplazarlas individualmente.

## Objetivo

Permitir que el usuario seleccione, **por cada item del pedido**, si desea reemplazarlo y con qué unidad hacerlo — una por una.

---

## Diagrama de Flujo Propuesto

```mermaid
flowchart TD
    A[Usuario hace clic en Cambio] --> B[Carga UI con items actuales del pedido]
    B --> C{Por cada item:}
    C --> D[Mostrar item actual: #ID Modelo Talle Color Precio]
    C --> E[Selector: 'No reemplazar' | Elegir unidad de reemplazo]
    D --> F[Usuario configura reemplazos]
    E --> F
    F --> G[Usuario confirma]
    G --> H{POST a envio_avanzar}
    H --> I[Procesar cada item por separado]
    I --> J{Item marcado para reemplazo?}
    J -->|Sí| K[Soft-delete DetallePedido actual<br>Volver unidad a STOCK]
    J -->|No| L[Mantener item sin cambios]
    K --> M[Crear nuevo DetallePedido<br>con unidad de reemplazo]
    M --> N[Marcar reemplazo como VENDIDO]
    L --> O[Siguiente item]
    N --> O
    O --> P[Siguiente item o fin]
    P --> Q[Actualizar total del pedido]
    Q --> R[Registrar movimiento CAMBIO_ENVIAR]
```

---

## Cambios Requeridos

### 1. Vista `envio_avanzar` — `ventas/views.py` (~línea 3623)

**Backend**: Modificar el bloque `if nuevo_estado == 'CAMBIO_ENVIAR':`

#### Estructura actual (simplificada):

```python
if nuevo_estado == 'CAMBIO_ENVIAR':
    # Si no hay estado_envio, devolver TODAS las unidades a stock
    if not pedido.estado_envio:
        for detalle in pedido.items.all():
            # soft-delete cada detalle
            detalle.is_deleted = True
            detalle.save()
    
    # Obtener UNA unidad de reemplazo
    unidad_cambio_id = request.POST.get('unidad_cambio', '')
    unidad_cambio = UnidadFisica.objects.get(pk=unidad_cambio_id)
    
    # Hard-delete TODOS los detalles activos
    DetallePedido.objects.filter(pedido=pedido, is_deleted=False).delete()
    
    # Crear UN nuevo detalle
    DetallePedido.objects.create(pedido=pedido, unidad_fisica=unidad_cambio, ...)
    unidad_cambio.estado_produccion = 'VENDIDO'
    unidad_cambio.save()
```

#### Nueva estructura propuesta:

```python
if nuevo_estado == 'CAMBIO_ENVIAR':
    cambios_realizados = 0
    items_input = request.POST.getlist('item_id')  # IDs de DetallePedido
    reemplazos_input = request.POST.getlist('reemplazo_<detalle_pk>')
    
    for detalle_pk in items_input:
        reemplazo_id = request.POST.get(f'reemplazo_{detalle_pk}', '').strip()
        
        if not reemplazo_id:
            # El usuario decidió NO reemplazar este item → skip
            continue
        
        try:
            detalle = DetallePedido.objects.get(pk=detalle_pk, pedido=pedido)
        except DetallePedido.DoesNotExist:
            continue
        
        # Si el item tiene una unidad física actual, liberarla
        if detalle.unidad_fisica:
            antes_u = snapshot(detalle.unidad_fisica)
            unidad_original = detalle.unidad_fisica
            unidad_original.estado_produccion = 'STOCK'
            unidad_original.fecha_vendido = None
            unidad_original.pedido = None
            unidad_original.deposito = None
            unidad_original.save()
            audit_editar(request, unidad_original, antes_u)
        
        # Soft-delete el detalle original (preserva historial)
        antes_d = snapshot(detalle)
        detalle.is_deleted = True
        detalle.save(update_fields=['is_deleted'])
        audit_editar(request, detalle, antes_d)
        
        # Validar y obtener unidad de reemplazo
        try:
            unidad_cambio = UnidadFisica.objects.get(pk=reemplazo_id)
        except UnidadFisica.DoesNotExist:
            messages.error(request, f'Unidad de reemplazo #{reemplazo_id} no encontrada.')
            continue
        
        if unidad_cambio.estado_produccion not in ('STOCK', 'PERSONALIZADA'):
            messages.error(request, f'Unidad #{reemplazo_id} no disponible en stock.')
            continue
        
        # Hard-delete cualquier DetallePedido existente de esta unidad
        DetallePedido.all_objects.filter(unidad_fisica=unidad_cambio).delete()
        
        # Crear nuevo detalle con la unidad de reemplazo
        # Usar precio del modelo como referencia (o mantener precio original)
        precio = unidad_cambio.modelo.precio_lista if unidad_cambio.modelo.precio_lista else Decimal('0')
        DetallePedido.objects.create(
            pedido=pedido,
            unidad_fisica=unidad_cambio,
            precio_final_cobrado=precio,
            estado_previo=unidad_cambio.estado_produccion,
            metodo_pago_id=detalle.metodo_pago_id or pedido.metodo_pago_id,
            moneda_pago=detalle.moneda_pago or pedido.moneda_pago or 'ARS',
        )
        
        # Marcar reemplazo como VENDIDO
        antes_uc = snapshot(unidad_cambio)
        unidad_cambio.estado_produccion = 'VENDIDO'
        unidad_cambio.fecha_vendido = timezone.now()
        unidad_cambio.save()
        audit_editar(request, unidad_cambio, antes_uc)
        
        cambios_realizados += 1
    
    if cambios_realizados == 0:
        messages.warning(request, 'No se realizó ningún cambio. Seleccioná al menos una unidad de reemplazo.')
        return _safe_redirect(...)
    
    pedido.calcular_total()
```

#### Consideraciones del backend:

| Aspecto | Detalle |
|---------|---------|
| Items no seleccionados | Si un item no tiene reemplazo asignado, se mantiene intacto |
| Items personalizados sin unidad_fisica | No se pueden reemplazar con stock; se muestra como no reemplazable |
| Precio del reemplazo | Usar `precio_lista` del modelo de la unidad de reemplazo |
| Método de pago | Heredar del `DetallePedido` original o del `Pedido` |
| Auditoría | Registrar cada operación individualmente |
| Historial de cambios | Mostrar en el panel "Camperas cambiadas" los items reemplazados |

---

### 2. Vista `pedido_detail` — `ventas/views.py` (~línea 1321)

**Contexto**: Actualizar `unidades_disponibles_cambio` para que esté disponible en el template, pero mantener la lógica igual. La diferencia estará en cómo se usa en el template.

Agregar al contexto también los **items activos del pedido** para que el template pueda iterar:

```python
# En el contexto de pedido_detail, agregar:
'items_activos': Pedido.items.filter(is_deleted=False).select_related('unidad_fisica__modelo'),
```

---

### 3. Template `pedido_detail.html` — panel de Cambio (~línea 1013)

**Cambio principal**: Reemplazar el `<select>` único y formulario simple por un formulario que itere sobre cada item activo del pedido y muestre un selector de reemplazo individual.

#### Estructura nueva del formulario:

```html
<form method="post" action="{% url 'ventas:envio_avanzar' pedido.pk %}">
  {% csrf_token %}
  <input type="hidden" name="nuevo_estado" value="CAMBIO_ENVIAR">
  <input type="hidden" name="next" value="{% url 'ventas:pedido_detail' pedido.pk %}#pedido-cambio">
  
  {% for detalle in items_activos %}
  <div class="cambio-item-row">
    <input type="hidden" name="item_id" value="{{ detalle.pk }}">
    
    <div class="cambio-item-info">
      <!-- Mostrar info del item actual -->
      {% if detalle.unidad_fisica and detalle.unidad_fisica.modelo %}
        <strong>#{{ detalle.unidad_fisica.pk }}</strong>
        {{ detalle.unidad_fisica.modelo.nombre }}
        {{ detalle.unidad_fisica.modelo.talle }}
        {{ detalle.unidad_fisica.modelo.color }}
      {% else %}
        <em>{{ detalle.descripcion|default:"Item personalizado" }}</em>
      {% endif %}
      <span>${{ detalle.precio_final_cobrado|pesos }}</span>
    </div>
    
    <div class="cambio-item-select">
      <select name="reemplazo_{{ detalle.pk }}" class="pd-select">
        <option value="">— No reemplazar —</option>
        {% for u in unidades_disponibles_cambio %}
        <option value="{{ u.pk }}">
          #{{ u.pk }} — {{ u.modelo.nombre }} {{ u.modelo.talle }} {{ u.modelo.color }}
        </option>
        {% endfor %}
      </select>
    </div>
  </div>
  {% endfor %}
  
  <div class="cambio-notes">
    <label>Notas (opcional)</label>
    <input type="text" name="notas" class="pd-input" placeholder="Ej: cambio por talle">
  </div>
  
  <button type="submit" class="pd-btn" style="background:#d97706;color:#fff;">
    <i class="fas fa-exchange-alt"></i> Hacer cambios
  </button>
</form>
```

---

### 4. Template `dashboard.html` — acciones inline (~línea 288)

El dashboard es más complejo porque los items están dentro de un card por pedido. Actualmente muestra un único `<select>` y un botón "Avanzar".

#### Nueva estructura propuesta:

```html
{% if t.key == 'CAMBIO_ENVIAR' %}
  <div class="cambio-items-list">
    {% for detalle in p.items.all %}
      {% if not detalle.is_deleted %}
      <div class="cambio-item-inline">
        <input type="hidden" name="item_id" value="{{ detalle.pk }}">
        <span class="text-[10px] font-medium">
          {% if detalle.unidad_fisica and detalle.unidad_fisica.modelo %}
            #{{ detalle.unidad_fisica.pk }} {{ detalle.unidad_fisica.modelo.nombre }}
            {{ detalle.unidad_fisica.modelo.talle }} {{ detalle.unidad_fisica.modelo.color }}
          {% else %}
            {{ detalle.descripcion|default:"Personalizado" }}
          {% endif %}
        </span>
        <select name="reemplazo_{{ detalle.pk }}" class="text-[10px]">
          <option value="">— No cambiar —</option>
          {% for u in unidades_disponibles_cambio %}
          <option value="{{ u.pk }}">#{{ u.pk }} {{ u.modelo.nombre }} {{ u.modelo.talle }} {{ u.modelo.color }}</option>
          {% endfor %}
        </select>
      </div>
      {% endif %}
    {% endfor %}
  </div>
{% endif %}
```

**Nota importante**: En el dashboard, los items del pedido se renderizan dentro de un loop de `page_pedidos`, por lo que `p.items.all` ya está disponible (aunque puede requerir `prefetch_related` en la view para optimizar queries). Alternativamente, en la view del dashboard, agregar `prefetch_related('items__unidad_fisica__modelo')` al queryset de pedidos.

---

### 5. Optimización de queries

Para evitar N+1 queries, actualizar el `pedido_list`/dashboard view y `pedido_detail` view para precargar:

```python
# En dashboard view (pedido_list), agregar al queryset:
.prefetch_related(
    Prefetch(
        'items',
        queryset=DetallePedido.objects.filter(is_deleted=False).select_related('unidad_fisica__modelo'),
        to_attr='cached_active_items'
    )
)
```

---

## Resumen de archivos a modificar

| Archivo | Cambio |
|---------|--------|
| `ventas/views.py` (línea ~3623) | Refactor bloque `CAMBIO_ENVIAR` para procesar items uno por uno |
| `ventas/views.py` (línea ~1321) | Pasar `items_activos` al contexto de `pedido_detail` |
| `ventas/views.py` (línea ~451) | Mejorar prefetch de items en dashboard para mostrar en cambio inline |
| `templates/ventas/pedido_detail.html` (línea ~1013) | Reemplazar formulario simple por iteración de items con selectores |
| `templates/ventas/dashboard.html` (línea ~288) | Reemplazar select único por lista de items con selectores |

---

## Edge Cases

1. **Pedido sin items activos**: No mostrar el panel de cambio, solo mensaje.
2. **Items personalizados** (sin `unidad_fisica`): No se pueden reemplazar con stock nuevo. Mostrar como "No reemplazable" o permitir solo notas.
3. **Items de arreglo** (`u.es_arreglo`): Similar a personalizado.
4. **Partial replacement**: Algunos items se reemplazan, otros no. El pedido mantiene los no reemplazados + los nuevos.
5. **Sin reemplazos seleccionados**: Mostrar warning y no crear movimiento vacío.
6. **Misma unidad como reemplazo de múltiples items**: Validar que una unidad de reemplazo no se seleccione dos veces (usar `request.POST` para detectar duplicados).
