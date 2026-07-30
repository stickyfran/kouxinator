# Optimización: `edicion_masiva_precios` — Reducción de N+1 queries

## Diagnóstico

La vista [`produccion/views.py:567`](produccion/views.py:567) (`edicion_masiva_precios`) ejecuta un patrón **N+1 queries** que escala mal con la cantidad de modelos. Para una base con ~200 grupos distintos de `(nombre, color)`, se ejecutan fácilmente **400+ queries** solo en los dos loops principales.

### Métricas actuales (estimadas para 200 grupos)

| Operación | Queries | Línea |
|---|---|---|
| Obtener grupos `(nombre, color)` distintos | 1 | 573 |
| `.first()` por grupo (con `select_related` + `prefetch_related`) | N (200) | 574-579 |
| `.values_list('talle')` por grupo | N (200) | 600-604 |
| `TipoCambio.dolar_actual()` | 1 (cacheable) | 569 |
| `ConfiguracionSistema.get_solo()` | 1 | 585 |
| `PrecioCategoria.objects.all()` | 1 | 632 |
| **Total** | **~404** | |

> Además, el template llama `|pesos` que en su primer uso dispara otra `ConfiguracionSistema.get_solo()` — pero esto está cacheado 60 s, así que solo impacta la primera carga.

---

## Plan de optimización

### 1. Refactorizar el núcleo de la vista (reducción principal: ~400 → ~4 queries)

**Archivo:** [`produccion/views.py:565-647`](produccion/views.py:565)

**Estrategia: Single-query + agrupación en Python**

En lugar de iterar grupos y hacer una query por grupo, se obtienen **todos** los modelos en una sola query, se convierten a lista, y se agrupan con `itertools.groupby` (que no necesita memoria extra porque opera sobre iterables ordenados).

#### Código propuesto para reemplazar líneas 568-647:

```python
@login_required
@permiso_required('ajustes.editar')
def edicion_masiva_precios(request):
    """Edición masiva de precios por Modelo (1 fila por nombre+color; aplica a todos los talles)."""
    dolar = TipoCambio.dolar_actual()

    # ── Margen objetivo desde ConfiguracionSistema ────────────
    from .models import ConfiguracionSistema
    config = ConfiguracionSistema.get_solo()
    margen_obj = config.margen_objetivo or Decimal('45.00')
    factor = Decimal('1') + margen_obj / Decimal('100')

    # ── Pre-computar constantes Decimal ──────────────────────
    ZERO = Decimal('0')
    ONE_HUNDREDTH = Decimal('0.01')
    FIVE_PCT = Decimal('1.05')

    # ── Single query: todos los modelos con sus relaciones ───
    all_models = list(
        Modelo.objects
        .select_related('taller_corte', 'taller_confeccion')
        .prefetch_related('modelo_insumos__insumo')
        .order_by('nombre', 'color', 'talle')
    )

    # ── Agrupar por (nombre, color) ──────────────────────────
    from itertools import groupby
    groups = []
    for key, model_iter in groupby(all_models, key=lambda m: (m.nombre, m.color)):
        models_in_group = list(model_iter)
        rep = models_in_group[0]  # primer modelo del grupo como representante
        talles = [m.talle for m in models_in_group]
        groups.append((rep, talles))

    # ── Construir filas ─────────────────────────────────────
    rows = []
    for rep, talles in groups:
        # Calcular costo_insumos (usa prefetch_related cache)
        costo_ins = ZERO
        for mi in rep.modelo_insumos.all():
            if mi.insumo.moneda == 'USD':
                costo_ins += mi.cantidad * mi.insumo.costo_unitario * dolar
            else:
                costo_ins += mi.cantidad * mi.insumo.costo_unitario

        # costo_talleres es @property (usa taller_corte / taller_confeccion ya en cache por select_related)
        costo_talleres = rep.costo_talleres
        costo_total = costo_ins + costo_talleres

        precio_sug = (
            (costo_total * factor).quantize(ONE_HUNDREDTH)
            if costo_total > 0
            else rep.precio_lista
        )

        rows.append({
            'pk': rep.pk,
            'label': f'{rep.nombre} — {rep.color}',
            'talles': talles,
            'genero': rep.genero,
            'genero_display': rep.get_genero_display(),
            'precio': rep.precio_lista,
            'categoria': rep.categoria_precio or '',
            'costo': costo_total,
            'precio_sugerido': precio_sug,
            'diferencia': precio_sug - rep.precio_lista,
            'margen': rep.precio_lista - costo_total,
            'margen_pct': (
                round(float((rep.precio_lista - costo_total) / rep.precio_lista * 100), 1)
                if rep.precio_lista > 0 else 0
            ),
            'precio_desactualizado': (
                (
                    (rep.costo_al_ajustar is None and costo_total > 0)
                    or (rep.costo_al_ajustar is not None and costo_total > rep.costo_al_ajustar * FIVE_PCT)
                ) if costo_total > 0 else False
            ),
            'aumento_costo_pct': (
                round(float((costo_total - rep.costo_al_ajustar) / rep.costo_al_ajustar * 100), 1)
                if rep.costo_al_ajustar and rep.costo_al_ajustar > 0 else None
            ),
            'woocommerce_product_id': rep.woocommerce_product_id or '',
        })

    rows.sort(key=lambda r: (r['precio'] is None, r['precio'] or ZERO), reverse=True)

    # ── Categorías (sin cambios) ────────────────────────────
    categorias = list(PrecioCategoria.objects.all().order_by('letra'))
    rows_uncat = [r for r in rows if not r['categoria']]
    rows_by_cat = {
        c.letra: [r for r in rows if r['categoria'] == c.letra]
        for c in categorias
    }
    cat_by_letra = {c.letra: c for c in categorias}

    return render(request, 'produccion/edicion_masiva_precios.html', {
        'rows_uncat': rows_uncat,
        'rows_by_cat': rows_by_cat,
        'categorias': categorias,
        'cat_by_letra': cat_by_letra,
        'cat_rows': [
            {
                'letra': c.letra,
                'nombre': c.nombre,
                'precio': c.precio,
                'display': c.display_name(),
            }
            for c in categorias
        ],
        'margen_objetivo': margen_obj,
    })
```

### 2. Agregar filtro `is_deleted=False` (opcional pero recomendado)

El modelo [`Modelo`](produccion/models.py:655) usa soft-delete vía `deleted_at`. La vista actual **no** filtra por `deleted_at__isnull=True`, lo que significa que modelos eliminados también se listan. Si esto es intencional, no modificar. Si no, agregar a la query principal:

```python
.filter(deleted_at__isnull=True)
```

### 3. Resultados esperados

| Métrica | Antes | Después |
|---|---|---|
| Queries totales (200 grupos) | ~404 | ~5 |
| Tiempo de DB (estimado) | 2-4 s | ~100-200 ms |
| Complejidad de código | Alta (N+1) | Baja (single query + groupby) |
| Memoria adicional | Mínima | ~N modelos en lista (ya se traían todos en chunks) |

### 4. Verificación

Probar con:
```python
from django.db import connection
print(len(connection.queries))  # debería ser 5-6 en lugar de 400+
```

O usar django-debug-toolbar si está instalado.

---

## Notas

- El template [`_row_modelo_categoria.html`](templates/produccion/partials/_row_modelo_categoria.html) no tiene queries ocultos — solo usa datos del diccionario `r`.
- El filtro `|pesos` en [`ventas_tags.py:29`](ventas/templatetags/ventas_tags.py:29) usa `ConfiguracionSistema.get_solo()` cacheado 60 s; no es un cuello de botella.
- `costo_talleres` ([`models.py:691`](produccion/models.py:691)) es un `@property` que accede a `self.taller_corte` y `self.taller_confeccion` — ambos ya poblados por `select_related`, así que no genera queries extra.
- La vista `edicion_masiva_woo_push` (línea 652+) usa AJAX y no se ejecuta en la carga de página, así que no contribuye a la lentitud inicial.
