# Plan de Optimización: `/produccion/talleres/` y `/produccion/talleres/<id>/`

## Resumen del Flujo Actual

```mermaid
flowchart TD
    A[GET /produccion/talleres/] --> B[taller_list view]
    B --> C["1 query: UnidadFisica.filter(estado__in=[PENDIENTE,CORTE,CORTE_LISTO,CONFECCION]).select_related(modelo,taller_corte,taller_confeccion).order_by(fecha_creacion)"]
    C --> D["list() → materializa TODAS las unidades activas en memoria"]
    D --> E["Python split: 4 list comprehensions por estado"]
    D --> F["Python loop: Counter de badges por taller"]
    F --> G["2da query: Taller.objects.filter(pk__in=taller_counts.keys())"]
    B --> H["3ra query: Taller.objects.filter(tipo__in=[CORTE,AMBOS], is_deleted=False)"]
    B --> I["4ta query: Taller.objects.filter(tipo__in=[CONFECCION,AMBOS], is_deleted=False)"]
    E --> J["Template: render 4 tablas con |slice:':30' cada una"]
    F --> J
    G --> J
    H --> J
    I --> J
```

## Hallazgos

### 1. Índices compuestos eliminados (ALTO IMPACTO)

La migración [`0015`](produccion/migrations/0015_movimientoinsumo_remove_taller_idx_taller_tipo_and_more.py:31) eliminó **todos** los índices compuestos que había creado la migración [`0014`](produccion/migrations/0014_add_performance_indexes.py:1):

| Índice eliminado | Columnas | Uso en vistas |
|---|---|---|
| `idx_unidad_estado_corte` | `(estado_produccion, taller_corte)` | `taller_list`, `taller_detail` |
| `idx_unidad_estado_confeccion` | `(estado_produccion, taller_confeccion)` | `taller_list`, `taller_detail` |
| `idx_unidad_estado_deleted` | `(estado_produccion, is_deleted)` | Query principal + ActiveManager |
| `idx_unidad_pagado_corte` | `(pagado_corte)` | `taller_detail` filter `pagado_corte=False` |
| `idx_unidad_pagado_conf` | `(pagado_confeccion)` | `taller_detail` filter `pagado_confeccion=False` |
| `idx_taller_tipo` | `(tipo)` | Queries de `talleres_corte` / `talleres_confeccion` |

Solo quedó `db_index=True` en `estado_produccion` (single-column), gracias a la migración [`0017`](produccion/migrations/0017_add_performance_indexes.py:22).

### 2. SELECT * innecesario (IMPACTO MEDIO)

La query principal en [`taller_list`](produccion/views.py:1407) hace `select_related` pero sin `.only()` ni `.defer()`, por lo que trae **todas** las columnas de `UnidadFisica` (~25 columnas incluyendo `history`). El template solo usa ~12 campos.

Además, `select_related('taller_corte', 'taller_confeccion')` trae **todas** las columnas de `Taller` (incluyendo `HistoricalRecords`), cuando el template solo accede a `.pk` y `.nombre`.

### 3. Sin índice en `fecha_creacion` para ORDER BY (IMPACTO MEDIO)

La query ordena por [`fecha_creacion`](produccion/views.py:1409) (campo `auto_now_add=True` sin índice explícito). Con miles de unidades activas, el sort puede ser costoso.

### 4. Consultas redundantes de Taller con `is_deleted=False` (IMPACTO BAJO)

En líneas [1462](produccion/views.py:1462) y [1465](produccion/views.py:1465) se filtra explícitamente `is_deleted=False`, pero el `ActiveManager` ya lo hace automáticamente. Es redundante pero inofensivo.

### 5. POST handlers también acceden a taller sin filtrar `is_deleted` (IMPACTO BAJO)

En líneas [1166](produccion/views.py:1166), [1271](produccion/views.py:1271), [1329](produccion/views.py:1329), [1360](produccion/views.py:1360): las queries de taller no filtran `is_deleted=False` explícitamente. El `ActiveManager` lo cubre, pero si alguien usara `Taller.all_objects` no estaría cubierto.

---

## Plan de Optimización (ordenado por impacto)

### Fase 1: Re-crear índices compuestos (DB)

Crear una nueva migración que restaure los índices eliminados, más algunos adicionales:

```python
# New migration
operations = [
    # Para la query principal: WHERE is_deleted=False AND estado IN (...)
    migrations.AddIndex(
        model_name="unidadfisica",
        index=models.Index(
            fields=["is_deleted", "estado_produccion", "fecha_creacion"],
            name="idx_unidad_del_estado_fecha",
        ),
    ),
    # Para taller_detail: WHERE taller_corte_id=X AND estado IN (...)
    migrations.AddIndex(
        model_name="unidadfisica",
        index=models.Index(
            fields=["taller_corte", "estado_produccion"],
            name="idx_unidad_corte_estado",
        ),
    ),
    # Para taller_detail: WHERE taller_confeccion_id=X AND estado IN (...)
    migrations.AddIndex(
        model_name="unidadfisica",
        index=models.Index(
            fields=["taller_confeccion", "estado_produccion"],
            name="idx_unidad_conf_estado",
        ),
    ),
    # Para taller_detail: WHERE taller_corte_id=X AND pagado_corte=False
    migrations.AddIndex(
        model_name="unidadfisica",
        index=models.Index(
            fields=["taller_corte", "pagado_corte"],
            name="idx_unidad_corte_pagado",
        ),
    ),
    # Para taller_detail: WHERE taller_confeccion_id=X AND pagado_confeccion=False
    migrations.AddIndex(
        model_name="unidadfisica",
        index=models.Index(
            fields=["taller_confeccion", "pagado_confeccion"],
            name="idx_unidad_conf_pagado",
        ),
    ),
    # Para queries de talleres por tipo
    migrations.AddIndex(
        model_name="taller",
        index=models.Index(
            fields=["tipo", "is_deleted"],
            name="idx_taller_tipo_del",
        ),
    ),
]
```

### Fase 2: Optimizar la query principal en `taller_list` (Python)

```python
# OPTIMIZADO: usa .only() + select_related con campos específicos
all_active_units = list(UnidadFisica.objects.filter(
    estado_produccion__in=['PENDIENTE', 'CORTE', 'CORTE_LISTO', 'CONFECCION']
).select_related('modelo', 'taller_corte', 'taller_confeccion')
 .only(
    'pk', 'estado_produccion', 'fecha_creacion',
    'modelo__nombre', 'modelo__talle', 'modelo__color',
    'taller_corte__nombre', 'taller_corte__pk',
    'taller_confeccion__nombre', 'taller_confeccion__pk',
    'costo_corte_real', 'costo_confeccion_real',
    'fecha_corte', 'fecha_confeccion',
    'pagado_corte', 'fecha_pago_corte',
    'pagado_confeccion', 'fecha_pago_confeccion',
    'notas_medidas',
 ).order_by('fecha_creacion'))
```

### Fase 3: Optimizar `taller_detail` con `.only()` (Python)

Aplicar la misma técnica de `.only()` en [`taller_detail`](produccion/views.py:1546):

```python
all_taller_units = list(
    UnidadFisica.objects.filter(active_filter)
    .select_related('modelo')
    .only(
        'pk', 'estado_produccion', 'fecha_creacion',
        'taller_corte_id', 'taller_confeccion_id',
        'modelo__nombre', 'modelo__talle', 'modelo__color',
        'costo_corte_real', 'costo_confeccion_real',
        'fecha_corte', 'fecha_confeccion',
        'pagado_corte', 'fecha_pago_corte',
        'pagado_confeccion', 'fecha_pago_confeccion',
        'notas_medidas',
    )
    .order_by('fecha_creacion')
)
```

### Fase 4: Limpiar filtros redundantes (Python)

```python
# Líneas 1462, 1465: eliminar is_deleted=False (ya lo hace ActiveManager)
talleres_corte = list(
    Taller.objects.filter(tipo__in=['CORTE', 'AMBOS']).order_by('nombre')
)
talleres_confeccion = list(
    Taller.objects.filter(tipo__in=['CONFECCION', 'AMBOS']).order_by('nombre')
)
```

### Fase 5 (opcional): Agregar `prefetch_related` para badges

Si los badges muestran datos adicionales del taller (contacto, dirección), usar `prefetch_related` en lugar de queries separadas. Actualmente la query de badges (línea 1432) ya es eficiente al filtrar solo los PK necesarios.

---

## Archivos a modificar

| Archivo | Cambio |
|---|---|
| [`produccion/views.py:1411`](produccion/views.py:1411) | `.only()` en query principal de `taller_list` |
| [`produccion/views.py:1565`](produccion/views.py:1565) | `.only()` en query de `taller_detail` (active units) |
| [`produccion/views.py:1476`](produccion/views.py:1476) | Remover `is_deleted=False` redundante en `taller_list` |
| [`produccion/views.py:1598`](produccion/views.py:1598) | `.only()` en `qs_completadas` de `taller_detail` (historial) |
| [`produccion/views.py:2001`](produccion/views.py:2001) | `.only()` + remover `is_deleted=False` en `talleres_confeccion` de `taller_detail` |
| [`produccion/views.py:2046`](produccion/views.py:2046) | `prefetch_related('unidades__pagos_taller')` + `annotate(_unidades_count, _pagos_count)` en remitos |
| [`templates/produccion/taller_detail.html:651`](templates/produccion/taller_detail.html:651) | `r.unidades.count` → `r._unidades_count` |
| [`templates/produccion/taller_detail.html:684`](templates/produccion/taller_detail.html:684) | `r.pagos_del_remito.count` → `r._pagos_count` |
| [`produccion/migrations/0040_restore_performance_indexes.py`](produccion/migrations/0040_restore_performance_indexes.py) | 6 índices compuestos |

---

## Métricas esperadas de mejora

- **DB queries en `taller_list`**: Se mantienen en 4 (no aumenta).
- **DB queries en `taller_detail`**: Reducción de 2×N+1 en accordion de remitos (`.count()` + `pagos_taller.all`).
- **Data transfer**: Reducción ~60% en bytes transferidos de DB → Django con `.only()` en las 4 queries principales.
- **Query execution time**: El índice `(is_deleted, estado_produccion, fecha_creacion)` permite resolver WHERE + ORDER BY desde el índice sin tocar la tabla.
- **taller_detail**: Los índices `(taller_corte, estado_produccion)` y `(taller_corte, pagado_corte)` evitan sequential scan. El `prefetch_related('unidades__pagos_taller')` elimina N+1 queries en el accordion expandido.
