# Plan: Botón "Arreglo" en Items de Pedido

## Resumen

Agregar un botón "Arreglo" en cada ítem del detalle de un pedido (`/ventas/pedidos/<pk>/`) que permita enviar una unidad ya vendida (`VENDIDO`) nuevamente a un taller de confección para corrección/reparación. La unidad seguirá el flujo de producción normal (CONFECCION → STOCK → VENDIDO) y será visible en las pantallas de talleres.

---

## Diagrama de Flujo

```mermaid
flowchart TD
    A[Pedido con items VENDIDO] --> B[Usuario clickea 'Arreglo']
    B --> C[Modal: seleccionar Taller Confección + Notas]
    C --> D[UnidadFisica: VENDIDO → CONFECCION]
    D --> E[Pedido estado_logistico: → En Producción]
    E --> F[Visible en /produccion/talleres/]
    E --> G[Visible en /produccion/talleres/<id>/]
    D --> H[Taller recibe y produce]
    H --> I[UnidadFisica: CONFECCION → STOCK]
    I --> J[Pedido: auto-detecta STOCK → Listo para Entregar]
    J --> K[Usuario clickea 'Marcar como entregado']
    K --> L[UnidadFisica: STOCK → VENDIDO]
    L --> M[Pedido estado_logistico: → Finalizado]
```

---

## Cambios Requeridos

### 1. Modelo [`produccion/models.py`](produccion/models.py)

#### 1a. Agregar transición `VENDIDO → CONFECCION`

Modificar `UnidadFisica.VALID_TRANSITIONS`:

```python
# Antes:
'VENDIDO': [],

# Después:
'VENDIDO': ['CONFECCION'],
```

#### 1b. Agregar campo `es_arreglo` a `UnidadFisica`

```python
es_arreglo = models.BooleanField(
    default=False,
    db_index=True,
    verbose_name="Es arreglo/reparación",
    help_text="Indica si la unidad fue enviada a arreglo desde un pedido ya entregado."
)
```

#### 1c. Crear migración

```bash
python manage.py makemigrations produccion --name add_arreglo_field_and_transition
```

---

### 2. URL [`ventas/urls.py`](ventas/urls.py)

Agregar nueva ruta:

```python
path('detalles/<int:pk>/arreglo/', views.detalle_arreglo, name='detalle_arreglo'),
```

---

### 3. Vista [`ventas/views.py`](ventas/views.py)

#### 3a. Nueva vista `detalle_arreglo`

```python
@permiso_required('ventas.editar')
def detalle_arreglo(request, pk):
    """Envía una unidad vendida a arreglo (confección nuevamente)."""
    detalle = get_object_or_404(
        DetallePedido.objects.select_related('pedido', 'unidad_fisica'), pk=pk
    )
    pedido = detalle.pedido
    unidad = detalle.unidad_fisica

    if not unidad:
        messages.error(request, 'Este ítem no tiene unidad física asociada.')
        return redirect('ventas:pedido_detail', pk=pedido.pk)

    if request.method != 'POST':
        return redirect('ventas:pedido_detail', pk=pedido.pk)

    taller_confeccion_id = request.POST.get('taller_confeccion_id', '').strip()
    notas = request.POST.get('notas', '').strip()

    if not taller_confeccion_id:
        messages.error(request, 'Seleccioná un taller de confección.')
        return redirect('ventas:pedido_detail', pk=pedido.pk)

    taller_conf = get_object_or_404(
        Taller, pk=int(taller_confeccion_id), tipo__in=['CONFECCION', 'AMBOS']
    )

    with transaction.atomic():
        antes_unidad = snapshot(unidad)
        antes_pedido = snapshot(pedido)

        # Mover unidad a CONFECCION
        unidad.estado_produccion = 'CONFECCION'
        unidad.taller_confeccion = taller_conf
        if taller_conf.precio_estandar_confeccion:
            unidad.costo_confeccion_real = taller_conf.precio_estandar_confeccion
        unidad.fecha_confeccion = timezone.now()
        unidad.es_arreglo = True

        if notas:
            # Append or set notas_produccion
            if unidad.notas_produccion:
                unidad.notas_produccion = f"{unidad.notas_produccion}\n[ARREGLO] {notas}"
            else:
                unidad.notas_produccion = f"[ARREGLO] {notas}"

        unidad.save()
        audit_editar(request, unidad, antes_unidad)

        # Actualizar estado del pedido a "En Producción"
        estado_prod, _ = EstadoPedido.objects.get_or_create(
            nombre='En Producción',
            defaults={'color': '#f59e0b', 'icono': 'fa-industry'},
        )
        pedido.estado_logistico = estado_prod
        pedido.save(update_fields=['estado_logistico'])
        audit_editar(request, pedido, antes_pedido)

    messages.success(
        request,
        f'Unidad #{unidad.pk} enviada a arreglo en {taller_conf.nombre}.'
    )
    return redirect('ventas:pedido_detail', pk=pedido.pk)
```

#### 3b. Modificar `pedido_detail` para pasar `talleres_confeccion`

Agregar al contexto de `pedido_detail`:

```python
'talleres_confeccion': list(
    Taller.objects.filter(tipo__in=['CONFECCION', 'AMBOS']).order_by('nombre')
),
```

#### 3c. (Opcional) Modificar `pedido_marcar_entregado`

No requiere cambios. Las unidades arreglo pasan por CONFECCION → STOCK, y la lógica existente ya marca STOCK → VENDIDO.

---

### 4. Template [`templates/ventas/pedido_detail.html`](templates/ventas/pedido_detail.html)

#### 4a. Agregar botón "Arreglo" en la columna de acciones

En la fila de cada detalle (columna "Acciones"), agregar al lado del botón "Quitar":

```django
{% if d.unidad_fisica and d.unidad_fisica.estado_produccion == 'VENDIDO' %}
<button type="button"
        onclick="openArregloModal({{ d.pk }}, {{ d.unidad_fisica.pk }})"
        class="text-amber-600 hover:text-amber-800 font-semibold ml-2">
    <i class="fas fa-tools mr-1"></i>Arreglo
</button>
{% endif %}
```

#### 4b. Agregar badge visual para items en arreglo

En la columna "Producción", mostrar un badge cuando `unidad.es_arreglo` es True:

```django
{% if d.unidad_fisica and d.unidad_fisica.es_arreglo %}
<span class="inline-flex items-center gap-0.5 rounded-full px-2 py-0.5 text-[10px] font-bold bg-amber-100 text-amber-700" title="En arreglo">
    <i class="fas fa-tools text-[8px]"></i> Arreglo
</span>
{% endif %}
```

#### 4c. Agregar modal para iniciar arreglo

Similar al modal de "Agregar Item", con:
- Selector de taller de confección
- Campo de notas de producción
- Botón "Enviar a Arreglo"

#### 4d. Agregar JavaScript para el modal

Funciones `openArregloModal(detallePk, unidadPk)` y `closeArregloModal()`.

---

### 5. Template [`templates/produccion/taller_list.html`](templates/produccion/taller_list.html)

#### 5a. Agregar badge "Arreglo" en unidades en CONFECCION

En la fila de cada unidad en confección, verificar si `unidad.es_arreglo` y mostrar badge:

```django
{% if unidad.es_arreglo %}
<span class="inline-flex items-center gap-0.5 rounded-full px-2 py-0.5 text-[10px] font-bold bg-amber-100 text-amber-700 ml-1">
    <i class="fas fa-tools"></i> Arreglo
</span>
{% endif %}
```

---

### 6. Template [`templates/produccion/taller_detail.html`](templates/produccion/taller_detail.html)

> Nota: este template no fue revisado en detalle pero probablemente necesite cambios similares para mostrar el badge de arreglo.

---

### 7. Verificaciones de integridad

- [ ] **Señales de remitos automáticos**: [`produccion/signals.py`](produccion/signals.py) ya maneja `CONFECCION` con `taller_confeccion` asignado. El `post_save` de `UnidadFisica` generará el remito automático al detectar `taller_confeccion_id` y `fecha_confeccion`.
- [ ] **Impresión de etiquetas**: La vista [`imprimir_corte`](produccion/views.py:2631) funciona con cualquier `UnidadFisica`, incluyendo las que están en CONFECCION. Las notas de producción se muestran en la etiqueta.
- [ ] **Auto-corrección de estado del pedido**: [`pedido_detail`](ventas/views.py:970-983) ya verifica si todos los items están en STOCK/VENDIDO para cambiar de "En Producción" a "Listo para Entregar". Funciona correctamente con items en arreglo.
- [ ] **Eliminación de pedido**: [`pedido_delete`](ventas/views.py:1782) restaura unidades a su `estado_previo`. Para unidades arreglo, `estado_previo` sería `VENDIDO`, lo cual es correcto.

---

## Orden de implementación

1. Agregar campo `es_arreglo` y transición `VENDIDO → CONFECCION` en [`produccion/models.py`](produccion/models.py)
2. Crear y aplicar migración
3. Agregar URL en [`ventas/urls.py`](ventas/urls.py)
4. Crear vista `detalle_arreglo` en [`ventas/views.py`](ventas/views.py)
5. Modificar `pedido_detail` para pasar `talleres_confeccion` al template
6. Modificar template [`pedido_detail.html`](templates/ventas/pedido_detail.html): botón, badge, modal
7. Modificar template [`taller_list.html`](templates/produccion/taller_list.html): badge de arreglo
8. Modificar template [`taller_detail.html`](templates/produccion/taller_detail.html): badge de arreglo
9. Verificar funcionamiento end-to-end
