# Correo Argentino — Generador de Etiquetas + Tracking Mejorado en WP

## Objetivo

1. **Generador de etiquetas de envío**: Crear envíos de Correo Argentino desde Django sin necesidad de entrar manualmente a la web de Correo Argentino. El sistema auto-completa el formulario OER, obtiene el tracking number y la etiqueta PDF.
2. **Tracking mejorado en WP**: El plugin de WordPress en `koux.com.ar/pedidos/{nro}` muestra el historial completo de eventos de Correo Argentino (no solo el último estado).

---

## Arquitectura Actual (lo que ya existe)

```
┌──────────────────────────────────────────────────────────────────┐
│  DJANGO (Koux Flexible)                                              │
│                                                                    │
│  correo_argentino_service.py                                       │
│  └── consultar_estado(numero) → {estado, eventos[], consultado_en, │
│      error}                                                        │
│      └── POST a formularios/ondnc (web scraping HTML/JSON)         │
│                                                                    │
│  MovimientoEnvio (modelo)                                          │
│  ├── numero_seguimiento                                            │
│  ├── correo_estado          ← cacheado por consultar_estado()      │
│  ├── correo_eventos_json    ← [{fecha, estado, sucursal}]          │
│  ├── correo_consultado_en   ← datetime última consulta             │
│  └── correo_error           ← mensaje si falló                     │
│                                                                    │
│  ConfiguracionIntegraciones (singleton)                             │
│  ├── correo_tracking_url          (ondnc)                          │
│  ├── correo_tracking_preload_url  (oer)                            │
│  ├── correo_tracking_timeout_s    (default: 12)                    │
│  └── correo_tracking_user_agent                                    │
│                                                                    │
│  Vistas:                                                           │
│  ├── movimiento_correo_refresh      (individual, POST→redirect)     │
│  └── pedido_correo_refresh_all      (bulk, AJAX JSON)              │
│                                                                    │
│  Templates:                                                        │
│  └── pedido_detail.html → sección "Seguimiento Correo Argentino"    │
│      con cards por MovimientoEnvio, FAB "Refrescar Correo Arg"     │
└──────────────────────────────────────────────────────────────────┘

┌──────────────────────────────────────────────────────────────────┐
│  WORDPRESS (koux.com.ar)                                           │
│                                                                    │
│  Plugin: koux-flexible-woocommerce-price-sync                         │
│  ├── resolve_order_by_pedido_direct($pedido_id)                    │
│  │   └── Lee ventas_movimientoenvio (correo_estado,                │
│  │       correo_eventos_json, correo_consultado_en)                │
│  │                                                                 │
│  └── order-tracking.php                                            │
│      ├── Muestra timeline con estado, fecha, nº seguimiento        │
│      ├── Muestra correo_estado (texto plano)                       │
│      └── NO muestra correo_eventos_json (historial completo)       │
└──────────────────────────────────────────────────────────────────┘
```

---

## Arquitectura Propuesta

```mermaid
flowchart TB
    subgraph DJANGO["DJANGO - Koux Flexible"]
        CONFIG["ConfiguracionIntegraciones\n+ campos remitente nuevos"]
        SERVICE["correo_argentino_service.py\n+ generar_etiqueta(datos_envio)\n+ descargar_etiqueta_pdf(url)"]
        VIEW["ventas/views.py\n+ pedido_generar_etiqueta_correo(pk)"]
        TEMPLATE["pedido_detail.html\n+ boton Generar Etiqueta\n+ modal con formulario pre-llenado"]
        PDF_STORE["media/correo_etiquetas/{pedido_id}/"]
        MOVIMIENTO["MovimientoEnvio\n+ correo_etiqueta_pdf (nuevo campo)"]
    end

    subgraph CA["Correo Argentino"]
        OER["formularios/oer\nPOST → HTML con tracking + link PDF"]
    end

    subgraph WP["WordPress - koux.com.ar"]
        PLUGIN["Plugin PHP\nresolve_order_by_pedido_direct()"]
        TEMPLATE_WP["order-tracking.php\n+ historial eventos (collapsible)\n+ link clickable a tracking"]
        DB_READ["MySQL directo → Django DB"]
    end

    CLIENTE["Cliente"] -->|GET /pedidos/26108/| WP
    USUARIO["Usuario Django"] -->|Click Generar Etiqueta| TEMPLATE
    TEMPLATE -->|POST AJAX| VIEW
    VIEW -->|POST form data| SERVICE
    SERVICE -->|HTTP POST| OER
    OER -->|HTML respuesta| SERVICE
    SERVICE -->|extrae tracking + PDF URL| VIEW
    VIEW -->|crea/actualiza| MOVIMIENTO
    VIEW -->|descarga PDF| PDF_STORE
    DB_READ --> PLUGIN
    PLUGIN --> TEMPLATE_WP
```

---

## Plan de Implementación

### 1. Configuración de datos del remitente

**Objetivo**: Agregar a `ConfiguracionIntegraciones` los campos necesarios para llenar el formulario OER como remitente.

**Archivo**: [`produccion/models.py`](produccion/models.py) (modelo `ConfiguracionIntegraciones`)

Nuevos campos en `ConfiguracionIntegraciones`:
```python
# ── Correo Argentino (datos del remitente para etiquetas) ──
correo_remitente_nombre = models.CharField(
    max_length=150, blank=True, default='',
    verbose_name='Nombre del remitente',
    help_text='Nombre o razón social que aparece como remitente en la etiqueta.',
)
correo_remitente_domicilio = models.CharField(
    max_length=200, blank=True, default='',
    verbose_name='Domicilio del remitente',
    help_text='Dirección completa del remitente (calle, nro, piso).',
)
correo_remitente_cp = models.CharField(
    max_length=10, blank=True, default='',
    verbose_name='Código Postal del remitente',
)
correo_remitente_localidad = models.CharField(
    max_length=100, blank=True, default='',
    verbose_name='Localidad del remitente',
)
correo_remitente_provincia = models.CharField(
    max_length=50, blank=True, default='',
    verbose_name='Provincia del remitente',
)
correo_remitente_telefono = models.CharField(
    max_length=50, blank=True, default='',
    verbose_name='Teléfono del remitente',
)
correo_remitente_cuit = models.CharField(
    max_length=15, blank=True, default='',
    verbose_name='CUIT del remitente',
    help_text='CUIT sin guiones (11 dígitos).',
)
correo_remitente_email = models.CharField(
    max_length=150, blank=True, default='',
    verbose_name='Email del remitente',
    help_text='Para notificaciones de Correo Argentino.',
)
correo_oer_url = models.CharField(
    max_length=300, blank=True, default='',
    verbose_name='URL del formulario OER',
    help_text='URL del endpoint de generación de envíos (default: https://www.correoargentino.com.ar/formularios/oer)',
)
correo_servicio_tipo = models.CharField(
    max_length=50, blank=True, default='',
    verbose_name='Tipo de servicio por defecto',
    help_text='Ej: Paquete Postal, Encomienda Clásica, etc.',
)
```

**Archivo**: [`produccion/migrations/XXXX_correo_remitente_config.py`](produccion/migrations/) (nueva migración)

**Archivo**: [`templates/produccion/ajustes.html`](templates/produccion/ajustes.html) — Agregar sección "Datos del Remitente (Correo Argentino)" en la pestaña de Integraciones, debajo de la sección existente de Correo Argentino.

---

### 2. Servicio generador de etiquetas

**Objetivo**: Extender [`ventas/correo_argentino_service.py`](ventas/correo_argentino_service.py) con un nuevo método `generar_etiqueta()` que haga web scraping del formulario OER de Correo Argentino.

**Nuevo método**:
```python
def generar_etiqueta(datos_envio: dict) -> dict:
    """
    Genera una etiqueta de envío en Correo Argentino vía formulario OER.

    Args:
        datos_envio: {
            'destinatario_nombre': str,
            'destinatario_domicilio': str,
            'destinatario_cp': str,
            'destinatario_localidad': str,
            'destinatario_provincia': str,
            'destinatario_telefono': str,
            'destinatario_email': str,       # opcional
            'peso_gramos': int,              # peso del paquete en gramos
            'alto_cm': float,                # opcional
            'ancho_cm': float,               # opcional
            'largo_cm': float,               # opcional
            'servicio': str,                 # tipo de servicio (usa default si vacío)
            'valor_declarado': float,        # opcional
            'observaciones': str,            # opcional
        }

    Returns:
        {
            'ok': bool,
            'numero_seguimiento': str,
            'etiqueta_pdf_url': str,        # URL para descargar el PDF
            'etiqueta_pdf_bytes': bytes,    # PDF descargado (si ok=True)
            'consultado_en': datetime,
            'error': str,
        }
    """
```

**Estrategia de web scraping**:

El formulario OER de Correo Argentino (`https://www.correoargentino.com.ar/formularios/oer`) es un formulario web multi-paso. El scraping debe:

1. **GET al OER**: Obtener cookies de sesión y el token CSRF del formulario.
2. **POST paso 1**: Datos del destinatario + paquete.
3. **POST paso 2**: Confirmación / datos adicionales (si el flujo lo requiere).
4. **Parsear respuesta HTML**: Extraer:
   - Número de seguimiento (tracking number)
   - URL del PDF de la etiqueta (generalmente un link a `/formularios/etiqueta/...` o similar)
5. **GET al PDF**: Descargar el PDF de la etiqueta.

**Nota importante**: El formulario OER de Correo Argentino puede cambiar su estructura. El parser debe ser tolerante y usar la misma estrategia de `_CorreoTablaParser` y `_parse_html_eventos` que ya existe para tracking.

**Parser de respuesta OER** — nuevo `_CorreoOerParser(HTMLParser)`:
```python
class _CorreoOerParser(HTMLParser):
    """
    Extrae número de seguimiento y URL del PDF de etiqueta desde la
    respuesta HTML del formulario OER.
    """
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tracking_number: str = ''
        self.pdf_url: str = ''
        # ... buscar patrones como:
        # - "N° de seguimiento: XX123456789AR"
        # - href="...etiqueta..." o href="...pdf..."
```

---

### 3. Vista Django para generación de etiqueta

**Objetivo**: Nueva vista en [`ventas/views.py`](ventas/views.py) que recibe un POST desde `pedido_detail` con los datos del envío y dispara la generación de etiqueta.

```python
@login_required
@permiso_required('envios.gestionar')
def pedido_generar_etiqueta_correo(request, pk):
    """
    POST: Genera una etiqueta de envío en Correo Argentino para este pedido.

    Recibe datos del formulario (peso, dimensiones, servicio, etc.),
    los combina con los datos del pedido (dirección, nombre, etc.) y
    llama al servicio generar_etiqueta().

    Crea un MovimientoEnvio con estado=ENVIAR y el tracking number obtenido.
    Guarda el PDF de la etiqueta y lo asocia al movimiento.

    GET: Devuelve el HTML del modal con el formulario pre-llenado.
    """
```

**Flujo**:

```
POST /ventas/pedidos/<pk>/correo-generar-etiqueta/
    │
    ├── 1. Validar que el pedido requiere envío y tiene dirección
    ├── 2. Armar datos_envio desde el POST + datos del pedido
    ├── 3. Llamar a correo_argentino_service.generar_etiqueta(datos_envio)
    ├── 4. Si ok:
    │   ├── Crear MovimientoEnvio:
    │   │   ├── pedido = pedido
    │   │   ├── estado = 'ENVIAR'
    │   │   ├── numero_seguimiento = tracking obtenido
    │   │   └── correo_etiqueta_pdf = PDF guardado (ver paso 5)
    │   ├── Guardar PDF en media/correo_etiquetas/{pedido_id}/{movimiento_id}.pdf
    │   └── Devolver JSON {ok: true, movimiento_id, tracking, pdf_url}
    └── 5. Si error:
        └── Devolver JSON {ok: false, error: '...'}
```

**Nueva URL** en [`ventas/urls.py`](ventas/urls.py):
```python
path(
    'pedidos/<int:pk>/correo-generar-etiqueta/',
    views.pedido_generar_etiqueta_correo,
    name='pedido_generar_etiqueta_correo',
),
```

---

### 4. Template: sección/botón de generación de etiqueta

**Objetivo**: Agregar en [`templates/ventas/pedido_detail.html`](templates/ventas/pedido_detail.html) un botón "Generar etiqueta Correo Argentino" dentro de la sección de envío (donde ya están los movimientos de envío).

**Ubicación**: En el bloque `floating_buttons`, debajo del botón "Refrescar Correo Argentino" existente, o dentro de la sección de envío como acción contextual.

**Comportamiento**:
1. Click en el botón → abre un modal con formulario pre-llenado.
2. El formulario muestra:
   - Destinatario (pre-llenado desde `pedido.nombre_comprador`, `pedido.direccion_envio`, `pedido.localidad_envio`, `pedido.telefono_envio`)
   - Peso del paquete (input manual, en gramos)
   - Dimensiones: alto, ancho, largo (inputs manuales, en cm) — opcionales
   - Tipo de servicio (dropdown, default desde configuración)
   - Valor declarado (opcional, default = monto_total)
   - Observaciones (opcional)
3. Submit → AJAX POST a `/ventas/pedidos/<pk>/correo-generar-etiqueta/`
4. Respuesta exitosa:
   - Muestra número de seguimiento obtenido
   - Link para descargar/imprimir la etiqueta PDF
   - Cierra el modal
   - Refresca la sección de movimientos de envío para mostrar el nuevo movimiento

**Modal HTML** (a agregar en pedido_detail.html):
```html
<!-- Modal Generar Etiqueta Correo Argentino -->
<div id="correo-etiqueta-modal" class="... hidden ...">
    <form id="correo-etiqueta-form">
        {% csrf_token %}
        <!-- Destinatario (readonly, del pedido) -->
        <!-- Peso, dimensiones (inputs) -->
        <!-- Tipo servicio (select) -->
        <!-- Submit + Cancel -->
    </form>
    <!-- Resultado (tracking, link PDF) -->
    <div id="correo-etiqueta-resultado" class="hidden">...</div>
</div>
```

**Estilos y JS**:
- Estilo consistente con el resto de modales del sistema (Tailwind).
- JS vanilla para abrir/cerrar modal, enviar formulario vía fetch, y mostrar resultado.

---

### 5. Almacenar etiqueta PDF y vincular con MovimientoEnvio

**Objetivo**: Guardar el PDF de la etiqueta generada y permitir su descarga desde Django.

**Nuevo campo en `MovimientoEnvio`** ([`ventas/models.py`](ventas/models.py)):
```python
correo_etiqueta_pdf = models.FileField(
    upload_to='correo_etiquetas/%Y/%m/',
    blank=True, null=True,
    verbose_name='Etiqueta PDF de Correo Argentino',
    help_text='PDF de la etiqueta de envío generada.',
)
```

**Migración**: [`ventas/migrations/XXXX_movimientoenvio_correo_etiqueta_pdf.py`](ventas/migrations/)

**Almacenamiento**:
- Ruta: `media/correo_etiquetas/{año}/{mes}/{movimiento_id}.pdf`
- El PDF se guarda usando Django's `FileSystemStorage`.
- Se muestra un link de descarga en la card del movimiento de envío en `pedido_detail.html`.

**Card del movimiento** (ya existente, se agrega):
```html
{% if m.correo_etiqueta_pdf %}
<a href="{{ m.correo_etiqueta_pdf.url }}" target="_blank"
   class="inline-flex items-center gap-1 text-xs font-bold text-indigo-700 ...">
    <i class="fas fa-download"></i> Descargar etiqueta PDF
</a>
{% endif %}
```

---

### 6. WP Plugin: historial completo de eventos en order-tracking.php

**Objetivo**: Mostrar el historial completo de eventos de Correo Argentino (`correo_eventos_json`) en la página pública de seguimiento.

**Estado actual**: El template ya muestra `correo_estado` como texto plano y `numero_seguimiento`. Los datos de `correo_eventos_json` ya son leídos por `resolve_order_by_pedido_direct()` y pasados en el array `$d['tracking']`.

**Cambio en** [`wp_plugins/koux-flexible-woocommerce-price-sync/templates/order-tracking.php`](wp_plugins/koux-flexible-woocommerce-price-sync/templates/order-tracking.php):

En la sección de tracking (línea ~238-283), dentro de cada `koux-tl-item`, cuando hay `correo_eventos_json`:

```php
<?php if (!empty($t['correo_eventos_json'])): ?>
<?php
    // Decodificar eventos JSON
    $eventos = json_decode($t['correo_eventos_json'], true);
    if (is_array($eventos) && count($eventos) > 0):
?>
<div class="koux-tl-extra" style="margin-top:8px;">
    <details>
        <summary style="cursor:pointer;font-weight:600;font-size:0.82rem;color:var(--koux-primary);">
            📋 Historial de Correo Argentino (<?php echo count($eventos); ?> eventos)
        </summary>
        <div style="margin-top:8px;overflow-x:auto;">
            <table style="width:100%;font-size:0.78rem;border-collapse:collapse;">
                <thead>
                    <tr style="background:var(--koux-bg);text-align:left;">
                        <th style="padding:6px 8px;border-bottom:1px solid var(--koux-border);">Fecha</th>
                        <th style="padding:6px 8px;border-bottom:1px solid var(--koux-border);">Estado</th>
                        <th style="padding:6px 8px;border-bottom:1px solid var(--koux-border);">Sucursal</th>
                    </tr>
                </thead>
                <tbody>
                    <?php foreach ($eventos as $ev): ?>
                    <tr>
                        <td style="padding:4px 8px;border-bottom:1px solid var(--koux-border);white-space:nowrap;">
                            <?php echo esc_html($ev['fecha'] ?? '—'); ?>
                        </td>
                        <td style="padding:4px 8px;border-bottom:1px solid var(--koux-border);font-weight:600;">
                            <?php echo esc_html($ev['estado'] ?? '—'); ?>
                        </td>
                        <td style="padding:4px 8px;border-bottom:1px solid var(--koux-border);color:var(--koux-muted);">
                            <?php echo esc_html($ev['sucursal'] ?? '—'); ?>
                        </td>
                    </tr>
                    <?php endforeach; ?>
                </tbody>
            </table>
        </div>
    </details>
</div>
<?php endif; ?>
<?php endif; ?>
```

**Nota**: `correo_eventos_json` actualmente se almacena como JSON string en MySQL (vía `ventas_movimientoenvio.correo_eventos_json` que es un JSONField de Django). Al leerlo desde PHP con `mysqli`, viene como string JSON. Hay que usar `json_decode()`.

---

### 7. WP Plugin: link clickable al tracking de Correo Argentino

**Objetivo**: Hacer que el número de seguimiento en `order-tracking.php` sea un link a la página de tracking público de Correo Argentino.

**URL de tracking público de Correo Argentino**:
```
https://www.correoargentino.com.ar/formularios/ondnc?numero=XXXXXXXXXXX
```

**Cambio en** [`wp_plugins/koux-flexible-woocommerce-price-sync/templates/order-tracking.php`](wp_plugins/koux-flexible-woocommerce-price-sync/templates/order-tracking.php):

Línea ~258-262, cambiar:
```php
<?php if (!empty($t['numero_seguimiento'])): ?>
<div class="koux-tl-extra">
    📮 Tracking: <strong><?php echo esc_html($t['numero_seguimiento']); ?></strong>
    <?php if (!empty($t['correo_estado'])): ?> · <?php echo esc_html($t['correo_estado']); ?><?php endif; ?>
</div>
<?php endif; ?>
```

Por:
```php
<?php if (!empty($t['numero_seguimiento'])): ?>
<div class="koux-tl-extra">
    📮 Tracking:
    <a href="https://www.correoargentino.com.ar/formularios/ondnc?numero=<?php echo urlencode($t['numero_seguimiento']); ?>"
       target="_blank" rel="noopener noreferrer"
       style="font-weight:700;color:var(--koux-primary);text-decoration:underline;">
        <?php echo esc_html($t['numero_seguimiento']); ?>
    </a>
    <?php if (!empty($t['correo_estado'])): ?>
    · <span style="font-weight:600;"><?php echo esc_html($t['correo_estado']); ?></span>
    <?php endif; ?>
</div>
<?php endif; ?>
```

---

## Diagrama de Flujo — Generación de Etiqueta

```mermaid
sequenceDiagram
    actor U as Usuario Django
    participant MODAL as Modal en pedido_detail
    participant VIEW as pedido_generar_etiqueta_correo
    participant SERVICE as correo_argentino_service.generar_etiqueta()
    participant CA as Correo Argentino OER
    participant DB as Django DB
    participant FS as FileSystem (media/)

    U->>MODAL: Click "Generar Etiqueta Correo Argentino"
    MODAL->>U: Mostrar formulario pre-llenado
    U->>MODAL: Completar peso/dimensiones → Submit
    MODAL->>VIEW: POST AJAX /pedidos/<pk>/correo-generar-etiqueta/
    VIEW->>VIEW: Validar datos del pedido + formulario
    VIEW->>SERVICE: generar_etiqueta(datos_envio)
    SERVICE->>CA: GET /formularios/oer (cookies)
    CA-->>SERVICE: HTML + cookies sesión
    SERVICE->>CA: POST datos del envío
    CA-->>SERVICE: HTML con tracking + link PDF
    SERVICE->>SERVICE: Parsear tracking + URL PDF
    SERVICE->>CA: GET URL del PDF
    CA-->>SERVICE: PDF bytes
    SERVICE-->>VIEW: {ok, tracking, pdf_bytes, pdf_url}
    VIEW->>DB: Crear MovimientoEnvio (ENVIAR, tracking)
    VIEW->>FS: Guardar PDF → media/correo_etiquetas/.../...pdf
    VIEW->>DB: Actualizar MovimientoEnvio.correo_etiqueta_pdf
    VIEW-->>MODAL: JSON {ok: true, movimiento_id, tracking, pdf_url}
    MODAL->>U: Mostrar tracking + link descarga PDF
    MODAL->>MODAL: Refrescar sección envío (nuevo movimiento)
```

---

## Consideraciones

### Sobre el web scraping de OER
- El formulario OER de Correo Argentino **no tiene una API pública documentada**. Se usa web scraping porque es la misma estrategia que ya funciona para tracking (`ondnc`).
- Si Correo Argentino cambia su HTML, el parser puede romperse. Como mitigación:
  - El parser usa heurísticas tolerantes (buscar patrones de tracking number con regex `[A-Z]{2}\d{9}AR`, buscar links a PDF).
  - Si no se puede parsear, se devuelve error claro con el HTML recibido para debug.
  - Alternativa futura: integrar con **Paq.ar API** si está disponible.

### Sobre permisos
- La generación de etiqueta requiere permiso `envios.gestionar` (mismo que los endpoints de tracking existentes).

### Sobre el PDF
- El PDF se almacena en el filesystem local de Django (`media/correo_etiquetas/`).
- En producción, si se usa S3 u otro storage, Django lo maneja vía `DEFAULT_FILE_STORAGE`.
- El PDF puede ser grande (~100KB-500KB), no se almacena en DB.

### Sobre el WP Plugin
- Los cambios en `order-tracking.php` son **solo de presentación** — no requieren cambios en `resolve_order_by_pedido_direct()` porque los datos ya se están leyendo.
- `correo_eventos_json` se lee como string JSON desde MySQL; el template debe decodificarlo con `json_decode()`.

---

## Orden de Implementación Recomendado

1. **Configuración del remitente** (migración + modelo + UI) — es prerequisito para todo lo demás.
2. **Servicio generador de etiquetas** (correo_argentino_service.py) — el núcleo.
3. **Vista + Template + Almacenamiento PDF** (ítems 3, 4, 5) — se implementan juntos porque son interdependientes.
4. **WP Plugin mejoras** (ítems 6, 7) — independientes de lo anterior, se pueden hacer en paralelo.

Los ítems 6 y 7 (WP Plugin) son independientes del generador de etiquetas y pueden implementarse en cualquier momento, incluso antes.
