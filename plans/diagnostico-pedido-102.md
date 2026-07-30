# Diagnóstico y Mejora — Pedido #102

## Resumen del Diagnóstico

El **Pedido #102** fue creado el 05/06/2026 (campera Butcher, Joaquín, $370.000) con una **UnidadFísica #486** (Basic/XXL/Negro) en estado **PENDIENTE**. El 13/06/2026, la unidad fue soft-deleteada mediante la acción [`cancelar_cortes`](../produccion/views.py:1599) del pipeline de talleres, mientras que el [`DetallePedido #145`](../ventas/models.py) quedó activo y el pedido en "En Producción". Esto impidió que la unidad apareciera en el listado de talleres y el pedido quedó huérfano.

**Reparación aplicada:** Se restauró la UnidadFísica #486 (`is_deleted=False`). El pedido ahora puede avanzar normalmente.

---

## Plan de Implementación: Dos Mejoras

### 1. Mecanismo de Advertencia en `cancelar_cortes`

**Problema:** La acción [`cancelar_cortes`](../produccion/views.py:1599) soft-deletea unidades PENDIENTE sin verificar si pertenecen a un pedido activo, dejando [`DetallePedido`](../ventas/models.py) huérfanos.

**Solución:** Agregar una verificación previa en `taller_list` que detecte unidades con pedido activo y muestre un mensaje de advertencia.

**Archivo:** [`produccion/views.py`](../produccion/views.py) — dentro de `taller_list`, acción `cancelar_cortes` (línea 1599)

**Cambio requerido:**

```python
# Antes de la línea ~1603, agregar:
if request.method == 'POST' and 'cancelar_cortes' in request.POST:
    unidad_ids = request.POST.getlist('unidad_ids')
    if unidad_ids:
        # ── NUEVO: Verificar unidades con pedido activo ──
        unidades_con_pedido = list(
            UnidadFisica.objects.filter(
                pk__in=unidad_ids,
                estado_produccion='PENDIENTE',
                pedido__isnull=False,
            ).select_related('pedido')
        )
        if unidades_con_pedido:
            pks_con_pedido = {u.pk for u in unidades_con_pedido}
            # Filtrar las que tienen pedido: solo cancelar las que NO tienen pedido
            unidad_ids_sin_pedido = [uid for uid in unidad_ids if int(uid) not in pks_con_pedido]
            pedidos_afectados = sorted({u.pedido_id for u in unidades_con_pedido})
            msg = (
                f'{len(pks_con_pedido)} unidad(es) pertenecen a pedidos activos '
                f'(#{", #".join(map(str, pedidos_afectados))}) y NO fueron canceladas. '
                f'Usá "Quitar" desde la página del pedido para eliminar esos ítems.'
            )
            if unidad_ids_sin_pedido:
                # Continuar con las que no tienen pedido
                # ... (el código existente de cancelar_cortes pero con unidad_ids_sin_pedido)
                messages.warning(request, msg)
            else:
                # Todas tienen pedido, solo mostrar advertencia
                messages.error(request, msg)
                return redirect('produccion:taller_list')
```

---

### 2. Botón "Enviar a Taller de Corte" desde el Pedido

**Problema:** No hay forma de enviar una unidad PENDIENTE a un taller de corte directamente desde la página del pedido. El usuario debe ir al pipeline de talleres, buscar la unidad entre todas las pendientes, seleccionarla y enviarla manualmente.

**Solución:** Agregar un botón "Enviar a Corte" en la columna de acciones de cada ítem del pedido (junto al botón "Arreglo" existente y "Quitar"), que abra un modal para seleccionar un taller de corte.

#### Paso 2a: Nueva Vista `detalle_enviar_a_corte`

**Archivo:** [`ventas/views.py`](../ventas/views.py) — después de `detalle_arreglo` (línea ~1998)

```python
@login_required
@permiso_required('ventas.editar')
def detalle_enviar_a_corte(request, pk):
    """Envía una unidad PENDIENTE a un taller de corte desde el detalle del pedido."""
    from produccion.models import Taller

    detalle = get_object_or_404(
        DetallePedido.objects.select_related('pedido', 'unidad_fisica'), pk=pk
    )
    pedido = detalle.pedido
    unidad = detalle.unidad_fisica

    if request.method != 'POST':
        return redirect('ventas:pedido_detail', pk=pedido.pk)

    if not unidad:
        messages.error(request, 'Este ítem no tiene unidad física asociada.')
        return redirect('ventas:pedido_detail', pk=pedido.pk)

    if unidad.estado_produccion != 'PENDIENTE':
        messages.error(
            request,
            f'La unidad está en estado "{unidad.get_estado_produccion_display()}", '
            f'solo se pueden enviar a corte unidades Pendientes.'
        )
        return redirect('ventas:pedido_detail', pk=pedido.pk)

    taller_corte_id = request.POST.get('taller_corte_id', '').strip()

    if not taller_corte_id:
        messages.error(request, 'Seleccioná un taller de corte.')
        return redirect('ventas:pedido_detail', pk=pedido.pk)

    try:
        taller_corte = Taller.objects.get(
            pk=int(taller_corte_id), tipo__in=['CORTE', 'AMBOS']
        )
    except (Taller.DoesNotExist, ValueError):
        messages.error(request, 'Taller de corte no válido.')
        return redirect('ventas:pedido_detail', pk=pedido.pk)

    with transaction.atomic():
        antes_unidad = snapshot(unidad)

        # Asignar taller de corte y avanzar a CORTE
        unidad.taller_corte = taller_corte
        if taller_corte.precio_estandar_corte:
            unidad.costo_corte_real = taller_corte.precio_estandar_corte
        unidad.avanzar_estado('CORTE')
        unidad.save()
        audit_editar(request, unidad, antes_unidad)

        # Asegurar que el pedido esté en "En Producción"
        estado_nombre = pedido.estado_logistico.nombre if pedido.estado_logistico else ''
        if estado_nombre != 'En Producción':
            antes_pedido = snapshot(pedido)
            estado_prod, _ = EstadoPedido.objects.get_or_create(
                nombre='En Producción',
                defaults={'color': '#f59e0b', 'icono': 'fa-industry'},
            )
            pedido.estado_logistico = estado_prod
            pedido.save(update_fields=['estado_logistico'])
            audit_editar(request, pedido, antes_pedido)

    messages.success(
        request,
        f'Unidad #{unidad.pk} enviada a corte en {taller_corte.nombre}.'
    )
    return redirect('ventas:pedido_detail', pk=pedido.pk)
```

#### Paso 2b: Nueva URL

**Archivo:** [`ventas/urls.py`](../ventas/urls.py) — después de la línea 53 (`detalle_arreglo`)

```python
path('detalles/<int:pk>/enviar-a-corte/', views.detalle_enviar_a_corte, name='detalle_enviar_a_corte'),
```

#### Paso 2c: Pasar `talleres_corte` al contexto del template

**Archivo:** [`ventas/views.py`](../ventas/views.py) — dentro de `pedido_detail`, cerca de la línea 1367

```python
'talleres_corte': list(
    Taller.objects.filter(tipo__in=['CORTE', 'AMBOS']).only(
        'pk', 'nombre', 'precio_estandar_corte',
    ).order_by('nombre')
),
```

#### Paso 2d: Modal "Enviar a Corte" en el Template

**Archivo:** [`templates/ventas/pedido_detail.html`](../templates/ventas/pedido_detail.html)

**2d.1 — Botón en la columna de acciones (línea ~221):**

```django
{# Después del botón "Arreglo" existente (línea ~227), agregar: #}
{% if d.unidad_fisica and d.unidad_fisica.estado_produccion == 'PENDIENTE' and 'ventas.editar' in user_permisos %}
<button type="button"
        onclick="openEnviarCorteModal({{ d.pk }}, {{ d.unidad_fisica.pk }})"
        class="text-purple-600 hover:text-purple-800 font-semibold whitespace-nowrap cursor-pointer">
    <i class="fas fa-cut mr-1"></i>Enviar a Corte
</button>
{% endif %}
```

**2d.2 — Modal HTML (cerca del modal de arreglo, línea ~1296):**

```django
<!-- MODAL: Enviar a Corte -->
<div id="enviar-corte-modal" class="hidden fixed inset-0 z-50 flex items-center justify-center bg-black/50">
    <div class="bg-white rounded-2xl shadow-2xl max-w-md w-full mx-4 p-6">
        <div class="flex items-center justify-between mb-4">
            <h3 class="text-lg font-bold text-slate-800">
                <i class="fas fa-cut text-purple-600 mr-2"></i>Enviar a Taller de Corte
            </h3>
            <button type="button" onclick="closeEnviarCorteModal()"
                    class="text-slate-400 hover:text-slate-600">
                <i class="fas fa-times"></i>
            </button>
        </div>
        <p class="text-sm text-slate-500 mb-4" id="enviar-corte-unidad-info">
            Unidad #— — Modelo
        </p>
        <form id="enviar-corte-form" method="post" action="">
            {% csrf_token %}
            <div class="mb-4">
                <label class="block text-xs font-semibold text-slate-600 mb-1.5">Taller de corte</label>
                <select name="taller_corte_id" required
                        class="w-full border border-purple-300 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-purple-500 focus:border-purple-500 outline-none bg-white">
                    <option value="">— Seleccionar taller —</option>
                    {% for tc in talleres_corte %}
                    <option value="{{ tc.pk }}">{{ tc.nombre }}{% if tc.precio_estandar_corte %} (${{ tc.precio_estandar_corte }}){% endif %}</option>
                    {% endfor %}
                </select>
            </div>
            <div class="flex justify-end gap-3">
                <button type="button" onclick="closeEnviarCorteModal()"
                        class="px-4 py-2 text-sm font-semibold text-slate-600 bg-slate-100 rounded-lg hover:bg-slate-200 transition">
                    Cancelar
                </button>
                <button type="submit"
                        class="px-4 py-2 text-sm font-bold text-white bg-purple-600 rounded-lg hover:bg-purple-700 transition shadow-sm">
                    <i class="fas fa-cut mr-1.5"></i>Enviar a Corte
                </button>
            </div>
        </form>
    </div>
</div>
```

**2d.3 — JavaScript (cerca del JS del modal arreglo, línea ~2141):**

```javascript
// ─── MODAL ENVIAR A CORTE ──────────────────────────────────
window.enviarCorteDetallePk = null;

window.openEnviarCorteModal = function(detallePk, unidadPk) {
    enviarCorteDetallePk = detallePk;
    var form = document.getElementById('enviar-corte-form');
    var url = '{% url "ventas:detalle_enviar_a_corte" 0 %}'.replace('/0/', '/' + detallePk + '/');
    form.action = url;
    // Mostrar info de la unidad
    // (el template ya tiene acceso al modelo vía d.unidad_fisica.modelo)
    document.getElementById('enviar-corte-modal').classList.remove('hidden');
};

window.closeEnviarCorteModal = function() {
    document.getElementById('enviar-corte-modal').classList.add('hidden');
    var form = document.getElementById('enviar-corte-form');
    form.reset();
    enviarCorteDetallePk = null;
};

// Cerrar modal al hacer clic fuera
document.getElementById('enviar-corte-modal').addEventListener('click', function(e) {
    if (e.target === this) closeEnviarCorteModal();
});
```

---

## Resumen de Archivos a Modificar

| Archivo | Cambio |
|---------|--------|
| [`produccion/views.py`](../produccion/views.py) | Agregar verificación de pedido activo en `cancelar_cortes` (línea ~1599) |
| [`ventas/views.py`](../ventas/views.py) | Nueva vista `detalle_enviar_a_corte` + pasar `talleres_corte` en `pedido_detail` |
| [`ventas/urls.py`](../ventas/urls.py) | Nueva ruta `detalles/<int:pk>/enviar-a-corte/` |
| [`templates/ventas/pedido_detail.html`](../templates/ventas/pedido_detail.html) | Botón "Enviar a Corte" + modal + JS |

## Diagrama de Flujo

```mermaid
flowchart TD
    A["Pedido #102 - En Producción"] --> B["Unidad #486: PENDIENTE"]
    B --> C{"¿Desde dónde enviar a taller?"}
    C -->|"Pipeline de Talleres"| D["taller_list: seleccionar unidad + taller → asignar_corte"]
    C -->|"NUEVO: Desde el Pedido"| E["pedido_detail: botón 'Enviar a Corte' → modal → detalle_enviar_a_corte"]
    D --> F["Unidad #486: CORTE (taller_corte asignado)"]
    E --> F
    F --> G["CORTE_LISTO → CONFECCION → STOCK → VENDIDO"]
    
    H["cancelar_cortes en taller_list"] --> I{"¿Unidad tiene pedido activo?"}
    I -->|"Sí (NUEVO)"| J["⚠️ Advertencia: no se cancela"]
    I -->|"No"| K["Soft-delete normal"]
```

## Orden de Implementación

1. Agregar vista `detalle_enviar_a_corte` en [`ventas/views.py`](../ventas/views.py)
2. Agregar ruta en [`ventas/urls.py`](../ventas/urls.py)
3. Pasar `talleres_corte` al contexto en `pedido_detail`
4. Agregar botón, modal HTML y JS en [`pedido_detail.html`](../templates/ventas/pedido_detail.html)
5. Agregar verificación de pedido activo en `cancelar_cortes` de [`produccion/views.py`](../produccion/views.py)
