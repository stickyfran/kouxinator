# Plan: Agregar icono de impresión de corte en páginas de taller

## Resumen

Agregar el icono de impresión de etiqueta de corte (enlace a [`imprimir_corte`](/produccion/urls.py:23)) en las filas de unidades en [`taller_list.html`](/templates/produccion/taller_list.html) y [`taller_detail.html`](/templates/produccion/taller_detail.html).

**Condición**: mostrar icono solo si `{% if unidad.estado_produccion != 'STOCK' and unidad.estado_produccion != 'VENDIDO' %}`

Esto incluye:
- Arreglos (`es_arreglo=True`)
- Pedido libre (personalizadas, `modelo=None`)
- A producir (unidades en proceso: PENDIENTE, CORTE, CORTE_LISTO, CONFECCION, PERSONALIZADA)

Excluye:
- Stock (`STOCK`)
- Vendido (`VENDIDO`)

## Análisis

### URL existente — sin cambios backend

[`produccion:imprimir_corte`](/produccion/urls.py:23) funciona para cualquier [`UnidadFisica`](/produccion/models.py:775). La vista [`imprimir_corte()`](/produccion/views.py:2675) resuelve imagen y taller. **No requiere cambios en backend.**

### Icono de referencia

```html
<a href="{% url 'produccion:imprimir_corte' unidad.pk %}" target="_blank"
   class="inline-flex items-center justify-center w-8 h-8 rounded-lg text-slate-400 hover:text-amber-600 hover:bg-amber-50 transition"
   title="Imprimir etiqueta">
    <i class="fas fa-print text-sm"></i>
</a>
```

## Secciones donde aplicar

### [`taller_list.html`](/templates/produccion/taller_list.html)

| Sección | Lín. | Estados | Ya tiene |
|---------|:----:|---------|:--------:|
| Cortes por Asignar | ~83 | PENDIENTE | ✅ |
| En Corte | ~197 | CORTE | ✅ |
| **Corte en Stock** | ~280 | CORTE_LISTO | ❌ Agregar |
| **En Confección** | ~404 | CONFECCION | ❌ Agregar |

Nota: Corte en Stock muestra `CORTE_LISTO` (no es STOCK real), así que SÍ muestra icono.

### [`taller_detail.html`](/templates/produccion/taller_detail.html)

| Sección | Lín. | Estados clave | Ya tiene |
|---------|:----:|---------------|:--------:|
| En Corte | ~139 | CORTE | ✅ |
| **Corte en Stock** | ~208 | CORTE_LISTO | ❌ Agregar |
| **En Confección** | ~322 | CONFECCION | ❌ Agregar |
| **Cortes Pendientes Pago** | ~410 | varios (no CORTE) | ❌ Agregar |
| **Confecciones Pend. Pago** | ~525 | CONFECCION, **STOCK** | ❌ Agregar |
| **Historial** | ~858 | varios, incluye **STOCK** y **VENDIDO** | ❌ Agregar |

**Importante**: En las secciones "Confecciones Pendientes de Pago" y "Historial" hay unidades en estado `STOCK` y `VENDIDO` — ahí la condición `!= 'STOCK' and != 'VENDIDO'` filtrará correctamente.

## Tareas

### Tarea 1: [`taller_list.html`](/templates/produccion/taller_list.html)

**1a. Corte en Stock** (~línea 280)
- Agregar `<th>` en `<thead>` para imprimir
- En cada fila, celda con: `{% if unidad.estado_produccion != 'STOCK' and unidad.estado_produccion != 'VENDIDO' %}<a href="...">...</a>{% endif %}`

**1b. En Confección** (~línea 404) — mismo patrón.

### Tarea 2: [`taller_detail.html`](/templates/produccion/taller_detail.html)

**2a. Corte en Stock** (~línea 208)
**2b. En Confección** (~línea 322)
**2c. Cortes Pendientes de Pago** (~línea 410)
**2d. Confecciones Pendientes de Pago** (~línea 525)
**2e. Historial** (~línea 858)

Cada una: agregar columna `<th>` + celda condicional con `{% if ... %}`.

### Tarea 3: Verificar

- Icono visible en arreglos ✅
- Icono visible en personalizadas/Pedido libre ✅
- Icono visible en unidades a producir (PENDIENTE, CORTE, CORTE_LISTO, CONFECCION) ✅
- Icono NO visible en STOCK ni VENDIDO ✅
- Contadores/colspan ajustados si es necesario

## Archivos a modificar

| Archivo | Cambios |
|---------|---------|
| [`taller_list.html`](/templates/produccion/taller_list.html) | 2 secciones: agregar columna icono |
| [`taller_detail.html`](/templates/produccion/taller_detail.html) | 5 secciones: agregar columna icono |

## Sin cambios

- `produccion/views.py`, `urls.py`, `models.py` — no se tocan
