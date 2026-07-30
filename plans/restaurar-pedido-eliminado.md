# Plan: Restaurar Pedido Eliminado (con validación de unidades)

## Contexto

Actualmente cuando se elimina un pedido ([`pedido_delete`](ventas/views.py:1942)):

1. **DetallePedido** → cada detalle se soft-deletea (`is_deleted=True`)
2. **UnidadFisica** → dos caminos:
   - Si la unidad está en estado temprano de producción (`PENDIENTE`, `PERSONALIZADA`) y vinculada a este pedido → se soft-deletea la unidad
   - Si la unidad estaba `VENDIDO` o en estado avanzado (`CORTE_LISTO`, `CONFECCION`, `STOCK`) → se restaura a `detalle.estado_previo` (generalmente `STOCK`), se desvincula `pedido=None`, `deposito=None`
3. **Pedido** → se soft-deletea

La restauración actual ([`restore_item`](ventas/views.py:2450)) para pedidos solo hace `obj.restore()` (marca `is_deleted=False`), **sin restaurar detalles ni unidades**. Esto deja el sistema inconsistente.

## Objetivo

Crear una nueva vista `pedido_restore` que:
1. Valide si es posible restaurar cada ítem del pedido
2. Restaure el pedido, sus detalles y las unidades físicas asociadas
3. Reporte qué se pudo restaurar y qué no

Esto **reemplazará** el botón genérico "Restaurar" de la Papelera para pedidos.

---

## Flujo de Restauración

```mermaid
flowchart TD
    A[Usuario hace clic en Restaurar en Papelera] --> B[GET /ventas/pedidos/<pk>/restaurar/]
    B --> C{Confirmar restauración?}
    C -->|No| D[Redirigir a Papelera]
    C -->|Sí - POST| E[Iniciar transacción]
    E --> F[Obtener pedido soft-deleteado]
    F --> G[Iterar sobre DetallePedido.all_objects\nis_deleted=True de este pedido]
    G --> H{Tiene UnidadFisica?}
    H -->|No| I[Restaurar detalle directamente]
    H -->|Sí| J{UnidadFisica\nis_deleted=?}
    J -->|True - fue soft-deleteada| K[Validar: Unidad existe?\nOK → restaurar unidad + detalle]
    J -->|False - fue vuelta a STOCK| L[Validar: Unidad sigue en STOCK?\nOK → restaurar a VENDIDO + detalle]
    K --> M{Validación pasa?}
    L --> M
    M -->|Sí| N[Restaurar y registrar]
    M -->|No| O[Registrar error y continuar]
    N --> P[Siguiente detalle]
    O --> P
    P --> Q[Restaurar Pedido + recalcular total]
    Q --> R[Mostrar resultados al usuario]
```

## Validaciones por Ítem

Para cada [`DetallePedido`](ventas/models.py:273) con `is_deleted=True` de este pedido:

### Caso A: Unidad fue soft-deleteada (`UnidadFisica.is_deleted == True`)
- **Unidad existe?** → Sí (soft-deleteada pero el registro existe)
- **Hay otro DetallePedido activo apuntando a esta unidad?** → No debería (OneToOne constraint impide tener dos detalles para la misma unidad, salvo que se haya hard-deleteado el detalle original)
- **Acción**: Restaurar unidad (set `is_deleted=False`), mantener su `estado_produccion` original, re-vincular `pedido=pedido_restaurado`

### Caso B: Unidad fue restaurada a STOCK (`UnidadFisica.is_deleted == False`)
- **Unidad sigue en STOCK?** → Si `estado_produccion != 'STOCK'`, la unidad fue re-asignada (vendida a otro pedido, enviada a producción, etc.) → **No se puede restaurar este ítem**
- **Hay otro DetallePedido activo apuntando a esta unidad?** → Si existe, la unidad fue re-asignada hard-deleteando el detalle original → **No se puede restaurar este ítem**
- **Acción**: Set `estado_produccion = 'VENDIDO'`, `fecha_vendido = now()`, re-vincular al pedido

### Caso C: Unidad no existe (hard-deleteada)
- **Acción**: No se puede restaurar este ítem

### Caso D: Sin UnidadFisica (item "Libre")
- **Acción**: Siempre se puede restaurar

## Especificación Técnica

### 1. Nueva Vista: [`pedido_restore`](ventas/views.py:~insertar-despues-de-pedido_delete~)

```python
@login_required
@permiso_required('ventas.eliminar')
def pedido_restore(request, pk):
    pedido = get_object_or_404(Pedido.all_objects, pk=pk, is_deleted=True)

    if request.method == 'POST':
        resultados = {'restaurados': 0, 'errores': []}
        # Obtener detalles soft-deleteados (incluye items_cambiados, 
        # pero la validación de unidad filtrará los no-restaurables)
        detalles = DetallePedido.all_objects.filter(
            pedido=pedido, is_deleted=True
        ).select_related('unidad_fisica')

        with transaction.atomic():
            for detalle in detalles:
                unidad = detalle.unidad_fisica
                puede_restaurarse = True

                if unidad:
                    if unidad.is_deleted:
                        # Caso A: Unidad soft-deleteada.
                        # Verificar que ningún otro detalle activo 
                        # tenga esta unidad (OneToOne check)
                        otro = DetallePedido.objects.filter(
                            unidad_fisica=unidad, is_deleted=False
                        ).exclude(pk=detalle.pk).exists()
                        if otro:
                            puede_restaurarse = False
                            resultados['errores'].append(
                                f'Unidad #{unidad.pk} ya asignada a otro pedido'
                            )
                    else:
                        # Caso B: Unidad restaurada a STOCK.
                        # Verificar que sigue disponible
                        if unidad.estado_produccion != 'STOCK':
                            puede_restaurarse = False
                            resultados['errores'].append(
                                f'Unidad #{unidad.pk} ya no está disponible '
                                f'(estado: {unidad.get_estado_produccion_display()})'
                            )
                        otro = DetallePedido.objects.filter(
                            unidad_fisica=unidad, is_deleted=False
                        ).exclude(pk=detalle.pk).exists()
                        if otro:
                            puede_restaurarse = False
                            resultados['errores'].append(
                                f'Unidad #{unidad.pk} ya asignada a otro detalle'
                            )

                if puede_restaurarse:
                    if unidad:
                        # Snapshot antes de modificar
                        antes_u = snapshot(unidad)
                        
                        if unidad.is_deleted:
                            # Restaurar unidad soft-deleteada
                            unidad.restore(user=request.user)
                            # Mantener su estado_produccion original
                            # (PENDIENTE, PERSONALIZADA, etc.)
                            unidad.pedido = pedido
                            unidad.save(update_fields=['pedido'])
                        else:
                            # Unidad estaba en STOCK, volver a VENDIDO
                            unidad.estado_produccion = 'VENDIDO'
                            unidad.fecha_vendido = timezone.now()
                            unidad.pedido = pedido
                            unidad.deposito = None
                            unidad.save(update_fields=[
                                'estado_produccion', 'fecha_vendido', 
                                'pedido', 'deposito'
                            ])
                        
                        audit_editar(request, unidad, antes_u)

                    # Restaurar detalle
                    antes_d = snapshot(detalle)
                    detalle.restore(user=request.user)
                    audit_editar(request, detalle, antes_d)
                    resultados['restaurados'] += 1

            # Restaurar pedido
            antes_p = snapshot(pedido)
            pedido.restore(user=request.user)
            audit_editar(request, pedido, antes_p)
            pedido.calcular_total()

        # Mensajes al usuario
        if resultados['restaurados']:
            msj = f'Pedido #{pedido.pk} restaurado con {resultados["restaurados"]} ítem(s).'
            messages.success(request, msj)
        for err in resultados['errores']:
            messages.warning(request, err)
        if not resultados['restaurados']:
            messages.error(request, f'No se pudo restaurar ningún ítem del pedido #{pedido.pk}.')

        return redirect('ventas:papelera')

    # GET: mostrar confirmación
    return render(request, 'ventas/confirm_restore.html', {
        'objeto': pedido,
        'tipo': 'Pedido',
    })
```

**Permiso**: `ventas.eliminar` (el mismo que delete, para asegurar que quien elimina también puede restaurar).

### 2. URL Pattern

Agregar en [`ventas/urls.py`](ventas/urls.py:44) después de `pedido_delete`:

```python
path('pedidos/<int:pk>/restaurar/', views.pedido_restore, name='pedido_restore'),
```

### 3. Template: Papelera

En [`templates/ventas/papelera.html:109`](templates/ventas/papelera.html:109), cambiar la acción del formulario de pedidos:

**Actual**:
```html
<form method="post" action="{% url 'ventas:restore_item' 'pedido' p.pk %}" class="inline">
```

**Nuevo**:
```html
<form method="post" action="{% url 'ventas:pedido_restore' p.pk %}" class="inline">
```

### 4. Archivos a Modificar

| Archivo | Cambio |
|---------|--------|
| [`ventas/views.py`](ventas/views.py) | Agregar `pedido_restore` view (después de `pedido_delete` ~linea 1967) |
| [`ventas/urls.py`](ventas/urls.py) | Agregar URL pattern (después de `pedido_delete` ~linea 44) |
| [`templates/ventas/papelera.html`](templates/ventas/papelera.html) | Cambiar action del form de pedidos (linea 109) |

## Diagrama de Secuencia

```mermaid
sequenceDiagram
    actor User as Usuario
    participant Browser as Navegador
    participant Papelera as Papelera View
    participant Restore as pedido_restore View
    participant DB as Base de Datos

    User->>Browser: Abre Papelera
    Browser->>Papelera: GET /ventas/papelera/
    Papelera->>DB: Query all_objects is_deleted=True
    DB-->>Papelera: Lista de pedidos eliminados
    Papelera-->>Browser: Render con botón Restaurar

    User->>Browser: Click "Restaurar" en un pedido
    Browser->>Restore: POST /ventas/pedidos/123/restaurar/
    
    Restore->>DB: SELECT Pedido WHERE pk=123 AND is_deleted=True
    DB-->>Restore: Pedido soft-deleteado
    
    Restore->>DB: SELECT DetallePedido WHERE pedido=123 AND is_deleted=True
    DB-->>Restore: Lista de detalles
    
    loop Por cada detalle
        Restore->>DB: Validar estado de UnidadFisica
        DB-->>Restore: Resultado validación
        alt Puede restaurarse
            Restore->>DB: UPDATE UnidadFisica (restaurar o set VENDIDO)
            Restore->>DB: UPDATE DetallePedido (is_deleted=False)
            Restore->>DB: INSERT auditoría (editar)
        end
    end
    
    Restore->>DB: UPDATE Pedido (is_deleted=False)
    Restore->>DB: Recalcular total
    DB-->>Restore: OK
    
    Restore-->>Browser: Redirect a Papelera con mensajes
    Browser->>Papelera: GET /ventas/papelera/ (pedido ya no aparece)
    Papelera-->>Browser: Papelera sin ese pedido + mensajes flash
```

## Consideraciones

1. **Transacción atómica**: Toda la operación dentro de `transaction.atomic()` para evitar estado inconsistente.
2. **Auditoría**: Se usa `audit_editar` para registrar cada detalle/unidad restaurado (snapshot antes/después).
3. **Items "cambiados"**: Los ítems que fueron soft-deleteados por un cambio (cambio de talle/color en envío) también aparecerán en la lista. Sus unidades probablemente ya no estén disponibles (vendidas a otro pedido o re-asignadas), por lo que la validación los excluirá naturalmente.
4. **Items sin unidad**: Items "Libre" (solo descripción + precio) siempre se restauran sin validación.
5. **Recálculo de total**: `pedido.calcular_total()` se llama al final para que el monto refleje solo los items restaurados.
