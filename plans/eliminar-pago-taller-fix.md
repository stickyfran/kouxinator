# Plan: Corregir "Eliminar pago" en vista de talleres

## Resumen

Mover el botón "Eliminar pago" desde "Cortes/Confecciones pendiente de pago" hacia "Historial de Pagos", y corregir la lógica backend para que al eliminar un pago se reviertan correctamente las unidades y su relación con el remito.

---

## Archivos a modificar

| Archivo | Tipo de cambio |
|---------|----------------|
| [`templates/produccion/taller_detail.html`](../templates/produccion/taller_detail.html) | Template: UI |
| [`produccion/urls.py`](../produccion/urls.py) | Nueva ruta |
| [`produccion/views.py`](../produccion/views.py) | Nueva vista + limpieza |
| [`produccion/signals.py`](../produccion/signals.py) | Sin cambios (solo verificación) |

---

## Cambio 1: Template — Remover "Borrar pago" de secciones incorrectas

### 1a. "Cortes Pendientes de Pago" (línea ~337)

- **Línea 375:** Eliminar `<th class="px-3 py-2 text-center">Borrar pago</th>`
- **Líneas 410-416:** Eliminar el `<td>` que contiene el `<button name="borrar_pago_individual">`

### 1b. "Confecciones Pendientes de Pago" (línea ~460)

- **Línea 498:** Eliminar `<th class="px-3 py-2 text-center">Borrar pago</th>`
- **Líneas 533-539:** Eliminar el `<td>` que contiene el `<button name="borrar_pago_individual">`

---

## Cambio 2: Template — Agregar "Eliminar pago" en Historial de Pagos

En la tabla "Historial de Pagos" (línea ~898):

- Agregar `<th class="px-3 py-2 text-center">Acción</th>` en el `<thead>` (después de "Comp.")
- En cada fila `{% for pago in historial_pagos %}`, agregar:

```html
<td class="px-3 py-2 text-center">
    <form method="post" action="{% url 'produccion:pago_taller_delete' pago.pk %}" style="display:inline;">
        {% csrf_token %}
        <button type="submit"
                onclick="return confirm('¿Eliminar el pago #{{ pago.pk }} de ${{ pago.monto_total }}? Las unidades volverán a pendiente de pago.');"
                class="inline-flex items-center gap-1 text-xs font-semibold text-red-600 hover:text-red-800 transition"
                title="Eliminar pago">
            <i class="fas fa-trash"></i>
        </button>
    </form>
</td>
```

---

## Cambio 3: URLs — Nueva ruta

En [`produccion/urls.py`](../produccion/urls.py), agregar después de las rutas de taller:

```python
path('talleres/pago/<int:pk>/eliminar/', views.pago_taller_delete, name='pago_taller_delete'),
```

---

## Cambio 4: Views — Nueva vista `pago_taller_delete`

Nueva función en [`produccion/views.py`](../produccion/views.py), después de `pago_comprobante` (~línea 2113):

```python
@login_required
@permiso_required('talleres.pagos')
@require_POST
def pago_taller_delete(request, pk):
    """
    Elimina un PagoTaller desde el historial de pagos:
    - Revierte pagado_* a False en todas sus unidades (vuelven a "Pendiente de pago")
    - Remueve cada unidad del RemitoTaller asociado (si existe)
    - Si el remito queda vacío, lo elimina
    - Elimina el PagoTaller
    """
    from django.db.models.signals import post_delete
    from .signals import _on_pago_taller_deleted
    
    pago = get_object_or_404(
        PagoTaller.objects.select_related('taller', 'remito_taller').prefetch_related('unidades'),
        pk=pk
    )
    taller_pk = pago.taller_id

    with transaction.atomic():
        # 1. Revertir cada unidad a "pendiente de pago"
        for unidad in pago.unidades.all():
            antes = snapshot(unidad)
            if pago.tipo == 'CORTE':
                hist = None
                for h in UnidadFisica.history.filter(id=unidad.pk).order_by('-history_date'):
                    if not h.pagado_corte:
                        hist = h
                        break
                if hist is not None:
                    unidad.pagado_corte = hist.pagado_corte
                    unidad.fecha_pago_corte = hist.fecha_pago_corte
                    unidad.costo_corte_real = hist.costo_corte_real
                else:
                    unidad.pagado_corte = False
                    unidad.fecha_pago_corte = None
                unidad.save()
            else:
                hist = _historial_confeccion_antes_del_pago(unidad.pk)
                if hist is not None:
                    unidad.pagado_confeccion = hist.pagado_confeccion
                    unidad.fecha_pago_confeccion = hist.fecha_pago_confeccion
                    unidad.costo_confeccion_real = hist.costo_confeccion_real
                else:
                    unidad.pagado_confeccion = False
                    unidad.fecha_pago_confeccion = None
                unidad.save()
            audit_editar(request, unidad, antes)

        # 2. Remover unidades del RemitoTaller asociado
        remito = pago.remito_taller
        if remito:
            for unidad in pago.unidades.all():
                remito.unidades.remove(unidad)
            if remito.unidades.count() == 0:
                audit_eliminar(request, remito)
                remito.delete()

        # 3. Eliminar PagoTaller (desconectar señal para evitar doble procesamiento)
        audit_eliminar(request, pago)
        post_delete.disconnect(_on_pago_taller_deleted, sender=PagoTaller)
        try:
            pago.delete()
        finally:
            post_delete.connect(_on_pago_taller_deleted, sender=PagoTaller)

    return _ajax_or_redirect(
        request,
        f'Pago #{pk} eliminado. Las unidades volvieron a pendiente de pago.',
        ('produccion:taller_detail', taller_pk),
    )
```

---

## Cambio 5: Views — Limpiar código obsoleto `borrar_pago_individual`

En [`produccion/views.py`](../produccion/views.py), eliminar el bloque de líneas 1963-2022 (todo el handler de `borrar_pago_individual` dentro de `taller_detail`), que ya no será necesario.

---

## Cambio 6: Signals — Sin modificaciones

El archivo [`produccion/signals.py`](../produccion/signals.py) no necesita cambios. La nueva vista desconecta temporalmente `_on_pago_taller_deleted` durante el `pago.delete()` para evitar que intente remover unidades de remitos automáticos del día (lo cual ya manejamos explícitamente en la vista).

---

## Flujo completo

```mermaid
flowchart TD
    A[Usuario en Historial de Pagos] --> B[Click en botón trash]
    B --> C[Confirm JS]
    C --> D[POST a /talleres/pago/N/eliminar/]
    D --> E[transaction.atomic]
    E --> F[Por cada unidad del pago:]
    F --> G[Buscar estado histórico sin pago]
    G --> H[Restaurar pagado_*=False]
    H --> I[audit_editar]
    I --> J[¿Pago tiene remito_taller?]
    J -->|Sí| K[Remover unidad de remito.unidades M2M]
    K --> L[¿Remito quedó vacío?]
    L -->|Sí| M[Eliminar RemitoTaller]
    L -->|No| N[Continuar]
    J -->|No| N
    N --> O[Desconectar señal post_delete]
    O --> P[pago.delete]
    P --> Q[Reconectar señal]
    Q --> R[Redirigir a taller_detail con mensaje]
```
