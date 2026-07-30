# Plan: Inbox Browser en Config Tab del Plugin Koux Flexible Sync

## Objetivo
En `admin.php?page=koux-flexible-sync&tab=invoices&invoice_tab=config`, permitir:
1. Ver emails de cuentas IMAP (inbox browser)
2. Seleccionar emails con checkboxes
3. Procesar seleccionados (agregar a cola + DeepSeek)
4. Crear reglas de automatización desde emails

## Archivo a modificar
- `wp_plugins/koux-flexible-woocommerce-price-sync/includes/class-invoice-admin.php`

## Cambios detallados

### 1. Nueva sección accordion en `render_config_tab()` (entre Reglas y API Keys)
- `<details class="koux-config-section">` con summary "📬 Explorar Bandeja de Entrada"
- Selector de cuenta IMAP + límite + botón "Cargar bandeja"
- Tabla con 6 columnas: ☑ (checkbox) | De | Asunto | Fecha | Regla | Acción
- Barra de acciones batch debajo de la tabla
- Todos los IDs con prefijo `koux-config-` para evitar colisiones con Facturas tab

### 2. Checkboxes + Select All en tabla de inbox
- Header: checkbox "Select All"
- Cada fila: checkbox con data attributes (uid, from, subject, date, domain, account-id)

### 3. Botones de acción batch
- "Agregar seleccionados a cola" → AJAX `add_emails_batch_to_queue`
- "Procesar seleccionados con DeepSeek" → AJAX `process_inbox_emails`

### 4. Nuevo AJAX handler: `ajax_add_emails_batch_to_queue`
- Recibe array JSON de `{account_id, uid, from, subject, date, domain}`
- Conecta a IMAP, descarga attachments, extrae texto PDF, inserta en queue con raw_text

### 5. Nuevo AJAX handler: `ajax_process_inbox_emails`
- Igual que arriba pero además ejecuta DeepSeek → Invoice Processor → Django

### 6. Mejora de `ajax_add_email_to_queue` existente
- Agregar params opcionales `account_id` y `uid`
- Si se proveen: descargar contenido real de IMAP, extraer PDF, guardar raw_text

### 7. Flujo "Crear Regla" modificado
- Abre accordion de Reglas en Config tab
- Hace clic en "+ Añadir Regla"
- Pre-llena email_domain y rule_name
- Scrollea al formulario

### 8. Nonce de seguridad
- Usar `koux_ajax_nonce` existente, output en JS del Config tab

## Registro de nuevos hooks AJAX
```php
add_action('wp_ajax_koux_add_emails_batch_to_queue', [__CLASS__, 'ajax_add_emails_batch_to_queue']);
add_action('wp_ajax_koux_process_inbox_emails', [__CLASS__, 'ajax_process_inbox_emails']);
```

## Diagrama de flujo
```mermaid
flowchart TD
    A[Config Tab] --> D[NEW: 📬 Explorar Bandeja]
    D --> D1[Selector Cuenta IMAP + Límite]
    D1 --> D2[Cargar Bandeja]
    D2 --> D3[AJAX: browse_inbox]
    D3 --> D4[Tabla con CHECKBOXES]
    D4 --> D5a[Agregar seleccionados a cola]
    D4 --> D5b[Procesar con DeepSeek]
    D4 --> D5c[Crear Regla por fila]
    D5a --> D6a[NEW AJAX: add_emails_batch_to_queue]
    D5b --> D6b[NEW AJAX: process_inbox_emails]
    D5c --> D6c[Abre accordion Reglas en Config]
```
