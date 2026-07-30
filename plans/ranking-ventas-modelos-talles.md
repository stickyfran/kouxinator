# Ranking de Ventas por Modelo con Desglose por Talle

## Objetivo

En la página [`/reportes/`](https://localhost:8000/reportes/), agregar debajo del cuadro "Rentabilidad por Modelo" una nueva sección con:

1. **Ranking de modelos** (agrupados por `nombre`) ordenados de mayor a menor cantidad de unidades vendidas
2. **Desglose por talle** al expandir un modelo: muestra cuántas unidades se vendieron de cada talle (XXS, XS, S, M, L, XL, XXL, XXXL, etc.)

---

## Arquitectura actual

- **Modelo** (`produccion/models.py:565`): cada registro es único por `nombre` + `talle` + `color`
- **UnidadFisica**: tiene FK a `Modelo`, campo `estado_produccion` (VENDIDO = vendida)
- **Ventas**: `DetallePedido` → `UnidadFisica` → `Modelo`
- **View actual**: [`reports_dashboard`](ventas/report_views.py:544) ya computa `modelo_stats` (rentabilidad por Modelo completo)
- **Template**: [`reportes.html`](templates/ventas/reportes.html) ya tiene la tabla "Rentabilidad por Modelo" (líneas 271-322)
- **URLs**: [`ventas/report_urls.py`](ventas/report_urls.py) define las rutas bajo `/reportes/`

---

## Diseño de la solución

### Estrategia: Ranking agregado + AJAX drill-down por talle

**¿Por qué AJAX y no precomputar todo?**
- La página ya es pesada con múltiples queries grandes
- El usuario no siempre expande todos los modelos
- El patrón AJAX ya existe en la página (drill-down mensual en `report_mes_detalle`)
- Escalable: si hay 200+ variantes de modelo, no cargamos todos los desgloses de una

### Flujo de interacción

```mermaid
flowchart TD
    A[Usuario ve /reportes/] --> B[Sección Ranking de Ventas por Modelo]
    B --> C[Tabla con filas colapsadas: nombre + total vendidas + barra visual]
    C --> D{Click en nombre del modelo}
    D --> E[fetch AJAX a /reportes/modelo-talles/?nombre=Biker Pro]
    E --> F[Respuesta JSON: lista de talles con vendidas]
    F --> G[Se expande accordion mostrando subtabla de talles]
    G --> H{Talle también clickeable?}
    H -->|Opcional futuro| I[Desglose por color dentro del talle]
```

### 1. Backend: Nueva query en `reports_dashboard`

En [`ventas/report_views.py`](ventas/report_views.py:544), función `reports_dashboard`, agregar después de `modelo_stats` (línea ~677):

```python
# ─── Ranking de ventas por nombre de modelo (agregado) ───
ranking_modelos = (
    Modelo.objects
    .filter(
        unidades__estado_produccion='VENDIDO',
        unidades__is_deleted=False,
        unidades__es_arreglo=False,
    )
    .values('nombre')
    .annotate(
        total_vendidas=Count('unidades'),
        en_stock=Count('unidades', filter=Q(
            unidades__estado_produccion='STOCK',
            unidades__is_deleted=False,
            unidades__deposito__isnull=True,
            unidades__pedido__isnull=True,
        )),
    )
    .order_by('-total_vendidas')
)
```

Esto produce una lista de dicts: `{'nombre': 'Biker Pro', 'total_vendidas': 142, 'en_stock': 8}`

### 2. Backend: Nuevo endpoint AJAX para desglose por talle

Nueva función en [`ventas/report_views.py`](ventas/report_views.py):

```python
@login_required
@permiso_required('reportes.ver')
def report_modelo_talles(request):
    """Devuelve desglose de ventas por talle para un modelo (nombre)."""
    nombre = request.GET.get('nombre', '').strip()
    if not nombre:
        return JsonResponse({'error': 'Falta parámetro nombre'}, status=400)

    talles = (
        Modelo.objects
        .filter(nombre=nombre)
        .values('talle')
        .annotate(
            vendidas=Count('unidades', filter=Q(
                unidades__estado_produccion='VENDIDO',
                unidades__is_deleted=False,
                unidades__es_arreglo=False,
            )),
            en_stock=Count('unidades', filter=Q(
                unidades__estado_produccion='STOCK',
                unidades__is_deleted=False,
                unidades__deposito__isnull=True,
                unidades__pedido__isnull=True,
            )),
        )
        .order_by('-vendidas')
    )

    # Ordenar por talle de forma natural (XXS < XS < S < M < L < XL < XXL < XXXL)
    from produccion.models import Modelo
    talle_order = {t: i for i, t in enumerate(Modelo.TALLES_STANDARD)}
    talles_list = list(talles)
    talles_list.sort(key=lambda x: talle_order.get(x['talle'], 999))

    return JsonResponse({
        'nombre': nombre,
        'talles': [
            {'talle': t['talle'], 'vendidas': t['vendidas'], 'en_stock': t['en_stock']}
            for t in talles_list
        ],
    })
```

### 3. Nueva URL

En [`ventas/report_urls.py`](ventas/report_urls.py:4):

```python
path('modelo-talles/', report_views.report_modelo_talles, name='report_modelo_talles'),
```

### 4. Frontend: Nueva sección en el template

En [`templates/ventas/reportes.html`](templates/ventas/reportes.html), después de la sección "Rentabilidad por Modelo" (línea 322), agregar:

```html
<!-- Ranking de Ventas por Modelo (con desglose por talle) -->
<div class="bg-white rounded-2xl shadow-sm border border-slate-200 mb-6 sm:mb-8 overflow-hidden">
    <div class="px-4 sm:px-6 py-4 border-b border-slate-200">
        <h2 class="text-base sm:text-lg font-bold text-slate-800">
            <i class="fas fa-trophy text-amber-500 mr-2"></i>Ranking de Ventas por Modelo
        </h2>
        <p class="text-xs text-slate-500 mt-1">Click en un modelo para ver desglose por talle</p>
    </div>
    {% if ranking_modelos %}
    <div class="overflow-x-auto">
        <table class="w-full text-sm">
            <thead class="bg-slate-50 text-xs text-slate-500 uppercase border-b border-slate-200">
                <tr>
                    <th class="px-4 sm:px-6 py-3 text-left w-10">#</th>
                    <th class="px-4 sm:px-6 py-3 text-left">Modelo</th>
                    <th class="px-4 sm:px-6 py-3 text-right">Vendidas</th>
                    <th class="px-4 sm:px-6 py-3 text-right hidden sm:table-cell">En Stock</th>
                    <th class="px-4 sm:px-6 py-3 hidden sm:table-cell" style="width:30%">Volumen</th>
                    <th class="px-4 sm:px-6 py-3 w-8"></th>
                </tr>
            </thead>
            <tbody class="divide-y divide-slate-100" id="rankingTbody">
                {% for rm in ranking_modelos %}
                <tr class="ranking-row hover:bg-slate-50 transition cursor-pointer"
                    data-nombre="{{ rm.nombre|escapejs }}"
                    data-loaded="false">
                    <td class="px-4 sm:px-6 py-3 font-bold text-slate-400 tabular-nums">
                        {% if forloop.counter == 1 %}🥇
                        {% elif forloop.counter == 2 %}🥈
                        {% elif forloop.counter == 3 %}🥉
                        {% else %}{{ forloop.counter }}{% endif %}
                    </td>
                    <td class="px-4 sm:px-6 py-3 font-semibold text-slate-800">
                        <span class="ranking-model-name">{{ rm.nombre }}</span>
                        <i class="fas fa-chevron-right ml-2 text-slate-300 transition-transform text-[10px] ranking-chevron"></i>
                    </td>
                    <td class="px-4 sm:px-6 py-3 text-right font-bold text-indigo-600 tabular-nums">{{ rm.total_vendidas }}</td>
                    <td class="px-4 sm:px-6 py-3 text-right text-slate-500 tabular-nums hidden sm:table-cell">{{ rm.en_stock }}</td>
                    <td class="px-4 sm:px-6 py-3 hidden sm:table-cell">
                        <div class="w-full bg-slate-100 rounded-full h-2.5 overflow-hidden">
                            <div class="bg-indigo-500 h-2.5 rounded-full transition-all"
                                 style="width: {% widthratio rm.total_vendidas max_vendidas 100 %}%"></div>
                        </div>
                    </td>
                    <td class="px-2 py-3 text-center">
                        <i class="fas fa-chevron-down text-slate-300 text-[10px] ranking-toggle-icon"></i>
                    </td>
                </tr>
                <!-- Sub-fila de desglose por talle (oculta por defecto) -->
                <tr class="ranking-detail-row hidden bg-slate-50/50" data-nombre="{{ rm.nombre|escapejs }}">
                    <td colspan="6" class="px-4 sm:px-10 py-3">
                        <div class="ranking-detail-content text-xs text-slate-500 italic">
                            Cargando talles...
                        </div>
                    </td>
                </tr>
                {% endfor %}
            </tbody>
        </table>
    </div>
    {% else %}
    <p class="p-6 text-sm text-slate-500">No hay datos de ventas aún.</p>
    {% endif %}
</div>
```

### 5. JavaScript para expandir/colapsar y cargar talles

Agregar al bloque `extra_js` del template, antes del cierre del `{% endblock %}`:

```javascript
// ── Ranking de ventas: expandir para ver talles ──
(function() {
    const tbody = document.getElementById('rankingTbody');
    if (!tbody) return;

    // Caché de datos ya cargados: { nombre: [talles] }
    const cache = {};

    tbody.addEventListener('click', function(e) {
        const row = e.target.closest('.ranking-row');
        if (!row) return;

        const nombre = row.dataset.nombre;
        const detailRow = tbody.querySelector('.ranking-detail-row[data-nombre="' + CSS.escape(nombre) + '"]');
        if (!detailRow) return;

        const isOpen = !detailRow.classList.contains('hidden');
        const detailContent = detailRow.querySelector('.ranking-detail-content');
        const chevron = row.querySelector('.ranking-chevron');
        const toggleIcon = row.querySelector('.ranking-toggle-icon');

        if (isOpen) {
            // Colapsar
            detailRow.classList.add('hidden');
            if (chevron) chevron.classList.remove('rotate-90');
            if (toggleIcon) {
                toggleIcon.classList.remove('fa-chevron-up');
                toggleIcon.classList.add('fa-chevron-down');
            }
            row.classList.remove('bg-indigo-50/50');
            return;
        }

        // Expandir
        detailRow.classList.remove('hidden');
        if (chevron) chevron.classList.add('rotate-90');
        if (toggleIcon) {
            toggleIcon.classList.remove('fa-chevron-down');
            toggleIcon.classList.add('fa-chevron-up');
        }
        row.classList.add('bg-indigo-50/50');

        // Si ya tenemos los datos en caché, no volver a fetchear
        if (cache[nombre]) {
            renderTalles(detailContent, cache[nombre]);
            return;
        }

        // Fetch AJAX
        detailContent.innerHTML = '<span class="text-slate-400"><i class="fas fa-spinner fa-spin mr-1"></i>Cargando talles...</span>';

        const url = "{% url 'report_modelo_talles' %}" + "?nombre=" + encodeURIComponent(nombre);
        fetch(url, { headers: { 'X-Requested-With': 'XMLHttpRequest' } })
            .then(r => {
                if (!r.ok) throw new Error('HTTP ' + r.status);
                return r.json();
            })
            .then(data => {
                cache[nombre] = data.talles || [];
                renderTalles(detailContent, cache[nombre], data.nombre);
            })
            .catch(err => {
                detailContent.innerHTML = '<span class="text-red-500">Error al cargar talles: ' + (err.message || 'desconocido') + '</span>';
            });
    });

    function renderTalles(container, talles, nombre) {
        if (!talles || !talles.length) {
            container.innerHTML = '<span class="text-slate-400">Sin datos de ventas por talle.</span>';
            return;
        }
        const maxVendidas = Math.max(...talles.map(t => t.vendidas));
        let html = '<div class="space-y-1.5">';
        html += '<p class="text-[11px] font-semibold text-slate-600 mb-2">Desglose por talle:</p>';
        talles.forEach(t => {
            const pct = maxVendidas > 0 ? (t.vendidas / maxVendidas * 100) : 0;
            html += '<div class="flex items-center gap-3">';
            html += '<span class="w-10 text-right text-xs font-bold text-slate-700 tabular-nums">' + t.talle + '</span>';
            html += '<span class="text-xs font-semibold text-indigo-600 tabular-nums w-8 text-right">' + t.vendidas + '</span>';
            html += '<div class="flex-1 bg-slate-100 rounded-full h-2 overflow-hidden max-w-[200px]">';
            html += '<div class="bg-indigo-400 h-2 rounded-full" style="width:' + pct + '%"></div>';
            html += '</div>';
            if (t.en_stock > 0) {
                html += '<span class="text-[10px] text-slate-400 tabular-nums">' + t.en_stock + ' en stock</span>';
            }
            html += '</div>';
        });
        html += '</div>';
        container.innerHTML = html;
    }
})();
```

---

## Resumen de archivos a modificar

| Archivo | Cambio |
|---------|--------|
| [`ventas/report_views.py`](ventas/report_views.py) | Agregar query `ranking_modelos` en `reports_dashboard` (~línea 677) + nueva función `report_modelo_talles` |
| [`ventas/report_urls.py`](ventas/report_urls.py) | Agregar ruta `modelo-talles/` |
| [`templates/ventas/reportes.html`](templates/ventas/reportes.html) | Nueva sección HTML después de "Rentabilidad por Modelo" + bloque JS en `extra_js` |

---

## Consideraciones

1. **Rendimiento**: la query de ranking usa `values('nombre')` + `annotate(Count)`, lo cual es una query agregada eficiente sin N+1
2. **Caché en frontend**: los datos de talles se cachean en JS para no re-fetchear si el usuario colapsa y re-expande
3. **Talle ordering**: se usa `Modelo.TALLES_STANDARD` para orden natural (XXS → XXXL). Talles custom (numéricos, UNI) van al final
4. **Accesorios**: los accesorios tienen talle `UNI`, aparecerán con una sola fila de talle
5. **Barra de volumen**: se escala relativo al modelo con más ventas (`max_vendidas`), pasada como variable de template
6. **Medallas**: top 3 tienen emoji de medalla (oro, plata, bronce)
7. **Compatibilidad**: no rompe nada existente. La sección "Rentabilidad por Modelo" sigue igual arriba

---

## Posibles mejoras futuras

- Desglose por **color** dentro de cada talle (segundo nivel de drill-down)
- Filtro por **período** (año/mes) para el ranking
- Exportación del ranking a CSV/Excel
- Gráfico de barras horizontales interactivo como alternativa visual
