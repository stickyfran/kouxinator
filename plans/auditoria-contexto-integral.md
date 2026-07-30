# Plan: Vista Integral de Auditoría con Contexto Enriquecido

## Problema

En vistas como `/auditoria/3439/` donde se registró la eliminación de un `DetallePedido` (ítem de venta), el usuario solo ve:

- **Modelo**: `"Detalle De Pedido"`
- **objeto_repr**: `"ModeloX - $15000.00"` (truncado a 255 chars)
- **Tabla de cambios**: campos crudos como `pedido_id: 53`, `precio_final_cobrado: 15000`, etc.

No puede identificar fácilmente:
- A qué **pedido** pertenecía ese ítem
- Qué **cliente** estaba asociado
- Qué **modelo/producto** era (más allá del string repr)
- Navegar al pedido o cliente para ver más contexto

## Solución: Opción B

Contexto inteligente + mejor visualización de cambios + historial de auditoría relacionado del pedido.

---

## Arquitectura de la Solución

```mermaid
flowchart TD
    A[RegistroAuditoria] --> B{modelo_label → Model Class}
    B --> C[all_objects.get pk=objeto_id]
    C --> D{¿Qué tipo de modelo?}
    
    D -->|DetallePedido| E1[obj.pedido → Pedido]
    E1 --> F1[pedido.cliente → Cliente]
    E1 --> G1[obj.unidad_fisica → UnidadFisica → Modelo]
    
    D -->|Pedido| E2[obj.cliente → Cliente]
    E2 --> F2[obj.canal → CanalVenta]
    
    D -->|UnidadFisica| E3[obj.modelo → Modelo]
    E3 --> F3[obj.pedido → Pedido]
    
    D -->|Cliente| E4[obj → datos directos]
    
    D -->|Genérico| E5[solo datos del snapshot]
    
    F1 --> H[Contexto dict con: resumen, links, info_cards]
    F2 --> H
    F3 --> H
    E4 --> H
    E5 --> H
    
    H --> I[Template: Panel de Contexto]
    
    A --> J[Query: registros_relacionados]
    J --> K[Template: Timeline de Auditoría Relacionada]
    
    A --> L[cambios_lista mejorado]
    L --> M[Template: Tabla de Cambios con FK resueltos]
```

---

## Cambios a Realizar

### 1. `auditoria/models.py` — Nuevos métodos en `RegistroAuditoria`

#### 1a. `_MODEL_LABEL_MAP` (cache a nivel módulo)

Mapeo inverso de `verbose_name.title()` → clase del modelo Django. Se construye una sola vez iterando `apps.get_models()`:

```python
_MODEL_LABEL_MAP = None

def _build_model_label_map():
    """Construye {verbose_name.title(): model_class} para todos los modelos."""
    from django.apps import apps
    m = {}
    for model in apps.get_models():
        key = model._meta.verbose_name.title()
        if key not in m:
            m[key] = model
    return m
```

#### 1b. `resolve_model_class()` — property

Devuelve la clase del modelo Django correspondiente al string `self.modelo`, o `None`.

#### 1c. `contexto` — property

Devuelve un dict con toda la información de contexto resuelta:

```python
{
    'resuelto': True/False,
    'tipo': 'detalle_pedido' | 'pedido' | 'unidad_fisica' | 'cliente' | 'pago' | 'generico',
    'obj': instancia o None,        # el objeto si se encontró (puede estar soft-deleted)
    'obj_existe': bool,             # si el objeto aún existe (no fue hard-deleted)
    'resumen': str,                 # resumen legible del evento
    'links': [                      # enlaces de navegación
        {'label': 'Ver Pedido #53', 'url': '/ventas/pedidos/53/', 'icono': 'fa-receipt'},
        ...
    ],
    'info_cards': [                 # tarjetas informativas para el panel
        {'label': 'Pedido', 'valor': '#53', 'subtitulo': 'Juan Pérez', 'url': '...', 'icono': 'fa-receipt'},
        {'label': 'Cliente', 'valor': 'Juan Pérez', 'url': '...', 'icono': 'fa-user'},
        {'label': 'Modelo', 'valor': 'Atlas', 'subtitulo': 'Negro', 'url': '...', 'icono': 'fa-tshirt'},
        {'label': 'Precio', 'valor': '$15,000.00', 'icono': 'fa-dollar-sign'},
    ],
}
```

**Lógica de resolución por tipo de modelo:**

| Modelo almacenado | Se resuelve a | Contexto extra |
|---|---|---|
| `"Detalle De Pedido"` | `DetallePedido` | → `.pedido` → `.cliente`, `.canal`; `.unidad_fisica` → `.modelo` |
| `"Pedido"` | `Pedido` | → `.cliente`, `.canal`, `.estado_logistico` |
| `"Unidad Física"` | `UnidadFisica` | → `.modelo`, `.pedido` (si tiene) |
| `"Cliente"` | `Cliente` | → datos del mismo cliente |
| `"Pago De Pedido"` | `PagoPedido` | → `.pedido` → `.cliente` |
| Otro | Genérico | Solo datos del snapshot (cambios) |

#### 1d. `parent_key` — property auxiliar

Identifica la "clave padre" para buscar registros relacionados. Para `DetallePedido`, extrae el `pedido_id` de los cambios. Para `Pedido`, usa su propio `objeto_id`. Retorna `(modelo_label, objeto_id)` o `None`.

#### 1e. `registros_relacionados()` — method

Devuelve un queryset de `RegistroAuditoria` relacionados al mismo "objeto padre", ordenados por fecha descendente, excluyendo el registro actual. Útil para mostrar la historia completa del pedido.

```python
def registros_relacionados(self, limite=20):
    parent = self.parent_key
    if not parent:
        return RegistroAuditoria.objects.none()
    parent_modelo, parent_id = parent
    return (RegistroAuditoria.objects
            .filter(modelo=parent_modelo, objeto_id=parent_id)
            .exclude(pk=self.pk)
            .select_related('usuario')
            .order_by('-fecha')[:limite])
```

**Ampliación:** También buscar registros cuyo `cambios` contengan el `pedido_id` para capturar auditoría de ítems (DetallePedido) del mismo pedido.

#### 1f. `cambios_lista` mejorado

El property actual ya funciona. Se mejora para:
- Detectar campos que son FK (`_id` suffix) y resolver el valor numérico a un nombre legible usando los datos ya presentes en el mismo snapshot (los campos sin `_id` que tienen el `str()` del objeto relacionado)
- Agrupar campos en categorías: _Identidad_, _Montos_, _Relaciones_, _Metadata_

---

### 2. `auditoria/views.py` — `auditoria_detail` mejorado

```python
def auditoria_detail(request, pk):
    registro = get_object_or_404(
        RegistroAuditoria.objects.select_related('usuario'), pk=pk
    )
    contexto = registro.contexto
    relacionados = registro.registros_relacionados()
    
    return render(request, 'auditoria/auditoria_detail.html', {
        'registro': registro,
        'contexto': contexto,
        'relacionados': relacionados,
    })
```

---

### 3. `templates/auditoria/auditoria_detail.html` — Rediseño completo

El template se reorganiza en 4 secciones:

#### 3a. Context Header (nuevo — reemplaza el header actual)

Muestra el resumen rico del evento. Ejemplo para eliminación de DetallePedido:

```
┌─────────────────────────────────────────────────────────────┐
│ 🗑️ ELIMINADO  Detalle De Pedido                            │
│                                                             │
│ Ítem del Pedido #53 — Modelo Atlas Negro — $15,000.00      │
│                                                             │
│ [Ver Pedido #53] [Ver Cliente: Juan Pérez] [Ver Modelo]    │
└─────────────────────────────────────────────────────────────┘
```

#### 3b. Info Cards Grid (nuevo)

Muestra las tarjetas del `contexto.info_cards` en un grid de 2-4 columnas, cada una con ícono, label, valor principal y subtítulo opcional. Cada card es cliqueable si tiene URL.

#### 3c. Metadata + Cambios (existente, mejorado)

- Las 4 cards de metadata (usuario, fecha, IP, ID objeto) se mantienen pero compactas
- La tabla de cambios ahora:
  - Muestra campos agrupados con headers de sección
  - Resuelve FK IDs: en vez de `pedido_id: 53` muestra `Pedido: #53 — Canal Web — $45,000`
  - Colorea filas según tipo de cambio (old→new)

#### 3d. Timeline de Auditoría Relacionada (nuevo)

```
┌─────────────────────────────────────────────────────────────┐
│ 📋 Historial del Pedido #53                                 │
│                                                             │
│ ● 15/06/2026 14:32 — ✏️ EDITAR Pedido — Cambió estado a... │
│ ● 15/06/2026 14:30 — 🗑️ ELIMINAR Detalle — Item ModeloY   │
│ ● 14/06/2026 10:15 — ✏️ EDITAR Pedido — Cambió monto...   │
│ ● 14/06/2026 09:00 — ➕ CREAR Detalle — Item ModeloX       │
│ ● 13/06/2026 16:00 — ➕ CREAR Pedido — Pedido #53          │
│                                                             │
│ [Ver todos los registros del pedido]                        │
└─────────────────────────────────────────────────────────────┘
```

Cada ítem es cliqueable y navega a su propio `auditoria_detail`. Se usa el mismo estilo de badges (colores por acción) que la lista.

---

## Resumen de Archivos Modificados

| Archivo | Tipo de cambio |
|---|---|
| `auditoria/models.py` | Agregar: `_MODEL_LABEL_MAP`, `resolve_model_class`, `contexto`, `parent_key`, `registros_relacionados()`, mejorar `cambios_lista` |
| `auditoria/views.py` | Modificar `auditoria_detail`: usar `select_related`, pasar `contexto` y `relacionados` |
| `templates/auditoria/auditoria_detail.html` | Rediseño completo: context header, info cards, cambios mejorados, timeline relacionado |

**No se requieren migraciones** — todos los cambios son a nivel de properties/métodos Python y templates.

---

## Diagrama de Navegación

```mermaid
flowchart LR
    A[auditoria_list] -->|click en row| B[auditoria_detail]
    B --> C[Context Header\nresumen + pills]
    B --> D[Info Cards\npedido, cliente, modelo, precio]
    B --> E[Cambios Table\ncampos agrupados, FK resueltos]
    B --> F[Related Timeline\notros eventos del mismo pedido]
    
    C -->|click Ver Pedido| G[pedido_detail]
    C -->|click Ver Cliente| H[cliente_detail]
    D -->|click card| G
    F -->|click evento| B2[otro auditoria_detail]
```
