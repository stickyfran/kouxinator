# Correo Argentino FAB — Tracking Bulk Refresh desde Pedido Detail

## Objetivo

Agregar un botón flotante (FAB) en la página de detalle de pedido que permita refrescar **todos** los números de seguimiento de Correo Argentino del pedido de una sola vez, actualizando los resultados inline sin recargar la página.

## Alcance

- Solo **Correo Argentino** (Paq.ar queda para futuro)
- Solo en **`pedido_detail.html`**
- Refresca **todos** los `MovimientoEnvio` con `numero_seguimiento` del pedido
- Actualización **inline vía AJAX** (sin recarga de página)
- Botón estilo **FAB flotante** (mismo patrón que "Guardar pedido")

---

## Arquitectura Actual (lo que ya existe)

```
┌─────────────────────────────────────────────────┐
│  pedido_detail.html                             │
│  ┌───────────────────────────────────────────┐  │
│  │ Sección Correo Argentino (línea ~584)     │  │
│  │ Por cada MovimientoEnvio con tracking:    │  │
│  │  - N° seguimiento                         │  │
│  │  - Botón "Refrescar estado" (POST form)   │  │
│  │  - Última consulta                        │  │
│  │  - Estado cacheado                        │  │
│  │  - Tabla de eventos                       │  │
│  │  - Mensaje de error                       │  │
│  └───────────────────────────────────────────┘  │
│  ┌───────────────────────────────────────────┐  │
│  │ floating_buttons block (línea ~993)       │  │
│  │  - Botón "Guardar pedido" (FAB)           │  │
│  └───────────────────────────────────────────┘  │
└─────────────────────────────────────────────────┘

POST /ventas/envios/movimientos/<mov_pk>/correo-refresh/
      │
      ▼
movimiento_correo_refresh(request, mov_pk)     ← YA EXISTE
      │
      ▼
correo_argentino_service.consultar_estado()
      │
      ▼
Actualiza MovimientoEnvio.correo_*
      │
      ▼
Redirect a pedido_detail (recarga la página)
```

---

## Arquitectura Propuesta

```
┌─────────────────────────────────────────────────┐
│  pedido_detail.html                             │
│  ┌───────────────────────────────────────────┐  │
│  │ Sección Correo Argentino                  │  │
│  │ Cada card con data-movimiento-id="X"      │  │
│  │ (elementos actualizables vía JS)          │  │
│  └───────────────────────────────────────────┘  │
│  ┌───────────────────────────────────────────┐  │
│  │ floating_buttons block                    │  │
│  │  - Botón "Guardar pedido" (existente)     │  │
│  │  - Botón "Refrescar Correo Argentino" 🆕  │  │
│  │    (FAB, solo visible si hay trackings)   │  │
│  └───────────────────────────────────────────┘  │
└─────────────────────────────────────────────────┘

JS: click en FAB → fetch POST → actualizar DOM inline
      │
      ▼
POST /ventas/pedidos/<pk>/correo-refresh-all/  🆕
      │
      ▼
pedido_correo_refresh_all(request, pk)           🆕
      │
      ├── Itera MovimientoEnvio con numero_seguimiento
      ├── Llama consultar_estado() por cada uno
      ├── Actualiza cache en cada MovimientoEnvio
      └── Devuelve JSON con resultados
```

---

## Plan de Implementación

### 1. Nuevo Endpoint AJAX: `pedido_correo_refresh_all`

**Archivo:** [`ventas/views.py`](ventas/views.py)

Agregar después del existente [`movimiento_correo_refresh`](ventas/views.py:3165):

```python
@login_required
@permiso_required('envios.gestionar')
def pedido_correo_refresh_all(request, pk):
    """
    Refresca en lote todos los tracking numbers de Correo Argentino
    de un pedido. Devuelve JSON para actualización inline.
    """
    if request.method != 'POST':
        return JsonResponse({'ok': False, 'error': 'Método no permitido'}, status=405)

    pedido = get_object_or_404(Pedido, pk=pk)
    movimientos = MovimientoEnvio.objects.filter(
        pedido=pedido,
        numero_seguimiento__gt='',  # solo los que tienen tracking
    )

    if not movimientos.exists():
        return JsonResponse({
            'ok': False,
            'error': 'Este pedido no tiene números de seguimiento para consultar.',
        })

    from .correo_argentino_service import consultar_estado

    resultados = []
    for mov in movimientos:
        resultado = consultar_estado(mov.numero_seguimiento)
        mov.correo_estado = (resultado.get('estado') or '')[:120]
        mov.correo_eventos_json = resultado.get('eventos') or []
        mov.correo_consultado_en = resultado.get('consultado_en')
        mov.correo_error = (resultado.get('error') or '')[:255]
        mov.save(update_fields=[
            'correo_estado', 'correo_eventos_json',
            'correo_consultado_en', 'correo_error',
        ])
        resultados.append({
            'movimiento_id': mov.pk,
            'estado': mov.correo_estado,
            'eventos': mov.correo_eventos_json,
            'consultado_en': mov.correo_consultado_en.isoformat() if mov.correo_consultado_en else None,
            'error': mov.correo_error,
        })

    return JsonResponse({'ok': True, 'resultados': resultados})
```

### 2. Nueva URL

**Archivo:** [`ventas/urls.py`](ventas/urls.py)

Agregar después de la línea del `movimiento_correo_refresh`:

```python
path(
    'pedidos/<int:pk>/correo-refresh-all/',
    views.pedido_correo_refresh_all,
    name='pedido_correo_refresh_all',
),
```

### 3. Template: FAB Flotante

**Archivo:** [`templates/ventas/pedido_detail.html`](templates/ventas/pedido_detail.html)

En el bloque `floating_buttons` (línea ~993), agregar el nuevo FAB **después** del "Guardar pedido" existente. Solo visible si hay movimientos con tracking:

```django
{% if movimientos_con_seguimiento %}
<div id="correo-fab">
    <button type="button" id="correo-refresh-all-btn" onclick="refreshAllCorreo()"
            style="display:flex; align-items:center; gap:0.5rem; padding:0.875rem 1.75rem;
                   font-weight:700; font-size:0.875rem; border-radius:0.75rem; border:none;
                   cursor:pointer; background:linear-gradient(135deg,#d97706,#b45309);
                   color:#fff; box-shadow:0 4px 14px rgba(217,119,6,0.35);">
        <i class="fas fa-sync-alt" id="correo-fab-icon"></i>
        <span>Refrescar Correo Argentino</span>
    </button>
</div>
{% endif %}
```

Y los estilos CSS correspondientes (dentro del `<style>` del bloque):

```css
#correo-fab button {
    position: fixed !important;
    bottom: 24px !important;
    right: 24px !important;
    z-index: 9998 !important;
}
/* Mover hacia arriba si ya existe el botón de Guardar */
{% if 'ventas.editar' in user_permisos %}
#correo-fab button {
    bottom: 100px !important;
}
{% endif %}
#correo-fab button:hover {
    filter: brightness(1.05);
}
#correo-fab button.refreshing {
    pointer-events: none;
    opacity: 0.8;
}
@media (max-width: 768px) {
    #correo-fab button {
        bottom: 16px !important;
        right: 16px !important;
        padding: 0.75rem 1.25rem;
        font-size: 0.75rem;
    }
    {% if 'ventas.editar' in user_permisos %}
    #correo-fab button {
        bottom: 80px !important;
    }
    {% endif %}
}
```

### 4. Template: Hacer la sección Correo Argentino actualizable vía JS

Agregar `id` y `data-*` attributes a cada card de movimiento para que JS pueda encontrarlas y actualizarlas inline.

Cada card (línea ~593) pasa de:
```html
<div class="rounded-xl border border-slate-200 bg-slate-50/40 p-4">
```
a:
```html
<div class="rounded-xl border border-slate-200 bg-slate-50/40 p-4 correo-movimiento-card" data-movimiento-id="{{ m.pk }}">
```

Y los elementos internos que cambian necesitan wrappers con clases identificables:
- Estado: `<div class="correo-estado-display">...</div>`
- Última consulta: `<p class="correo-consulta-display">...</p>`
- Error: `<div class="correo-error-display">...</div>`
- Eventos: `<details class="correo-eventos-display">...</details>`

### 5. JavaScript: lógica de refresh inline

Agregar al final del template (antes del cierre del bloque `floating_buttons`):

```javascript
<script>
async function refreshAllCorreo() {
    const btn = document.getElementById('correo-refresh-all-btn');
    const icon = document.getElementById('correo-fab-icon');
    if (!btn) return;

    // Spinner state
    btn.classList.add('refreshing');
    icon.className = 'fas fa-spinner fa-spin';

    try {
        const resp = await fetch('{% url "ventas:pedido_correo_refresh_all" pedido.pk %}', {
            method: 'POST',
            headers: {
                'X-Requested-With': 'XMLHttpRequest',
                'X-CSRFToken': '{{ csrf_token }}',
            },
        });
        const data = await resp.json();

        if (!data.ok) {
            showCorreoToast(data.error || 'Error al consultar Correo Argentino.', 'error');
            return;
        }

        // Update each movimiento card inline
        for (const r of data.resultados) {
            const card = document.querySelector(`.correo-movimiento-card[data-movimiento-id="${r.movimiento_id}"]`);
            if (!card) continue;

            // Update estado
            const estadoEl = card.querySelector('.correo-estado-display');
            if (estadoEl) {
                if (r.estado) {
                    estadoEl.innerHTML = `
                        <div class="text-[10px] font-semibold text-emerald-600 uppercase tracking-wide">Último estado</div>
                        <div class="text-sm font-bold text-emerald-700 max-w-[16rem]">${escapeHtml(r.estado)}</div>`;
                } else {
                    estadoEl.innerHTML = '';
                }
            }

            // Update última consulta
            const consultaEl = card.querySelector('.correo-consulta-display');
            if (consultaEl && r.consultado_en) {
                const d = new Date(r.consultado_en);
                const formatted = d.toLocaleDateString('es-AR', {day:'2-digit',month:'2-digit',year:'numeric'})
                    + ' ' + d.toLocaleTimeString('es-AR', {hour:'2-digit',minute:'2-digit'});
                consultaEl.innerHTML = `Última consulta: <span class="font-semibold text-slate-700">${formatted}</span>`;
            }

            // Update error
            const errorEl = card.querySelector('.correo-error-display');
            if (errorEl) {
                if (r.error) {
                    errorEl.innerHTML = `<div class="mt-3 text-xs text-rose-700 bg-rose-50 border border-rose-200 rounded-lg px-3 py-2">
                        <i class="fas fa-exclamation-triangle mr-1"></i> ${escapeHtml(r.error)}</div>`;
                } else {
                    errorEl.innerHTML = '';
                }
            }

            // Update eventos
            const eventosEl = card.querySelector('.correo-eventos-display');
            if (eventosEl && r.eventos && r.eventos.length > 0) {
                let rows = '';
                for (const ev of r.eventos) {
                    rows += `<tr>
                        <td class="px-3 py-1.5 text-slate-600 whitespace-nowrap">${escapeHtml(ev.fecha || '—')}</td>
                        <td class="px-3 py-1.5 text-slate-800 font-semibold">${escapeHtml(ev.estado || '—')}</td>
                        <td class="px-3 py-1.5 text-slate-500">${escapeHtml(ev.sucursal || '—')}</td>
                    </tr>`;
                }
                eventosEl.innerHTML = `
                    <summary class="cursor-pointer text-xs font-bold text-slate-600 hover:text-slate-800">
                        <i class="fas fa-list-ul mr-1"></i> Ver eventos (${r.eventos.length})
                    </summary>
                    <div class="mt-2 overflow-hidden rounded-lg border border-slate-200">
                        <table class="w-full text-xs">
                            <thead class="bg-slate-100 text-[10px] uppercase text-slate-500">
                                <tr>
                                    <th class="px-3 py-2 text-left">Fecha</th>
                                    <th class="px-3 py-2 text-left">Estado</th>
                                    <th class="px-3 py-2 text-left">Sucursal / Ubicación</th>
                                </tr>
                            </thead>
                            <tbody class="divide-y divide-slate-100 bg-white">${rows}</tbody>
                        </table>
                    </div>`;
            }
        }

        showCorreoToast('Estados de Correo Argentino actualizados.', 'success');
    } catch(e) {
        showCorreoToast('Error de red al consultar Correo Argentino.', 'error');
    } finally {
        btn.classList.remove('refreshing');
        icon.className = 'fas fa-sync-alt';
    }
}

function escapeHtml(str) {
    const div = document.createElement('div');
    div.textContent = str;
    return div.innerHTML;
}

function showCorreoToast(msg, type) {
    // Crear toast temporal en la esquina inferior
    const toast = document.createElement('div');
    const bg = type === 'error' ? 'bg-rose-600' : 'bg-emerald-600';
    toast.className = `${bg} text-white text-sm font-bold px-5 py-3 rounded-xl shadow-lg`;
    toast.textContent = msg;
    toast.style.cssText = 'position:fixed; bottom:180px; right:24px; z-index:10000; animation:fadeInUp 0.3s ease-out;';
    document.body.appendChild(toast);
    setTimeout(() => {
        toast.style.opacity = '0';
        toast.style.transition = 'opacity 0.3s';
        setTimeout(() => toast.remove(), 300);
    }, 3000);
}
</script>
```

### 6. Consideraciones

- **Permisos**: El FAB solo debe ser visible si el usuario tiene permiso `envios.gestionar` (mismo que el endpoint existente).
- **CSRF**: El fetch incluye el token CSRF del template.
- **Visual**: El FAB se posiciona arriba del botón "Guardar pedido" si ambos están presentes.
- **Manejo de errores**: Si la API de Correo Argentino falla para algún tracking, se muestra el error en esa card específica; los demás se actualizan normalmente.
- **Sin recarga**: Todo es AJAX, la página no se recarga.

---

## Diagrama de Flujo

```mermaid
sequenceDiagram
    actor U as Usuario
    participant FAB as Botón FAB
    participant JS as JavaScript
    participant Django as Django View
    participant CA as Correo Argentino API
    participant DOM as DOM (cards)

    U->>FAB: Click "Refrescar Correo Argentino"
    FAB->>JS: onclick → refreshAllCorreo()
    JS->>JS: Mostrar spinner en FAB
    JS->>Django: POST /pedidos/<pk>/correo-refresh-all/
    Django->>Django: Buscar MovimientoEnvio con numero_seguimiento
    loop Por cada tracking
        Django->>CA: consultar_estado(numero)
        CA-->>Django: {estado, eventos, error}
        Django->>Django: Guardar cache en MovimientoEnvio
    end
    Django-->>JS: JSON {ok, resultados: [...]}
    loop Por cada resultado
        JS->>DOM: Actualizar card con data-movimiento-id
        DOM-->>JS: Card actualizada (estado, eventos, error)
    end
    JS->>JS: Quitar spinner, mostrar toast
    JS-->>U: "Estados actualizados" (toast verde)
```
