# Simplificación de Interfaz — Pestaña Facturas

> **Objetivo:** Pasar de 7 sub-tabs fragmentados a 3 tabs consolidados, con procesamiento auto/manual en un solo lugar y AJAX para feedback instantáneo.

## Diagnóstico Actual

El módulo de facturas tiene **7 sub-tabs** que fragmentan la operatoria diaria:

```
Actualmente:
┌──────────────────────────────────────────────────────────────────┐
│ [📊 Dashboard] [📧 Emails] [⚙️ Reglas] [🤖 Prompt]               │
│ [📄 Cola de Facturas] [💳 Órdenes de Pago] [🔧 Configuración]    │
└──────────────────────────────────────────────────────────────────┘
```

### Fricciones identificadas

| Problema | Causa |
|----------|-------|
| **Demasiados tabs** | 7 sub-tabs para tareas que se podrían agrupar en 3 |
| **Dashboard no-accionable** | Solo muestra stats, no permite hacer nada |
| **Flujo Prompt en 3 pasos** | Wizard select→generate→process requiere navegar entre páginas |
| **Copiar/pegar entre ventanas** | Hay que ir del WP a ChatGPT/Claude y volver |
| **Procesar auto vs manual en tabs distintos** | No se puede decidir "procesar estas facturas con DeepSeek YA" desde la cola |
| **Configuración dispersa** | Emails, Reglas, Configuración son 3 tabs que rara vez se usan |
| **Pagos es solo un link** | La tab completa es un botón que redirige a otro lado |
| **Subida manual escondida** | Solo visible cuando la cola está vacía, dentro del tab Prompt |

---

## Propuesta: Reducción a 3 Tabs

```
Propuesto:
┌──────────────────────────────────────────────────────┐
│  [📄 Facturas]  [💳 Pagos]  [⚙️ Configuración]        │
└──────────────────────────────────────────────────────┘
```

### Tab 1: 📄 Facturas (Workspace principal)

Pantalla única que unifica **Dashboard + Cola + Procesamiento (auto y manual) + Subida manual**:

```
┌─────────────────────────────────────────────────────────────┐
│  📊 Stats Cards                                              │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────────┐   │
│  │ 156      │ │ 12       │ │ 3        │ │ 5 pagos      │   │
│  │ Procesad.│ │ Pendient.│ │ Errores  │ │ vencidos     │   │
│  └──────────┘ └──────────┘ └──────────┘ └──────────────┘   │
│                                                             │
│  🔽 Filtros: [Todas] [Pendientes] [Procesadas] [Errores]   │
│                                                             │
│  ┌───┬────────────┬──────────────────┬────────┬───────────┐ │
│  │ ☐ │ remitente  │ asunto           │ estado │ fecha     │ │
│  │ ☑ │ edesur...  │ Factura 12345    │ pend.  │ 2026-06-27│ │
│  │ ☑ │ proveedor..│ Compra cuero     │ error  │ 2026-06-25│ │
│  │ ☐ │ telecent...│ Servicio Junio   │ pend.  │ 2026-06-20│ │
│  └───┴────────────┴──────────────────┴────────┴───────────┘ │
│                                                             │
│  ┌─ Acciones (sobre items seleccionados) ─────────────────┐ │
│  │                                                        │ │
│  │  [🚀 Procesar con DeepSeek]   [🤖 Generar Prompt]      │ │
│  │                                                        │ │
│  │  ── o pegá el JSON de respuesta ──                     │ │
│  │  ┌──────────────────────────────────────────────────┐  │ │
│  │  │ (textarea para pegar JSON)                       │  │ │
│  │  └──────────────────────────────────────────────────┘  │ │
│  │  [⚡ Procesar JSON pegado]                             │ │
│  └────────────────────────────────────────────────────────┘ │
│                                                             │
│  [+ Subir factura manual] (colapsable)                      │
└─────────────────────────────────────────────────────────────┘
```

**Comportamiento de los botones de acción:**

| Botón | ¿Qué hace? |
|-------|-----------|
| **🚀 Procesar con DeepSeek** | Toma los items seleccionados, envía su `raw_text` a DeepSeek API, procesa el JSON resultante automáticamente. Muestra resultado inline (sin redirect, via AJAX). |
| **🤖 Generar Prompt** | Genera el prompt combinado y lo muestra en un `<textarea readonly>` justo debajo, con botón "Copiar". El usuario lo pega en su IA y vuelve. |
| **⚡ Procesar JSON pegado** | Toma el JSON del textarea, lo valida, procesa vía `Koux_Prompt_Generator::process_batch_json()`. Muestra resultado inline. |

**El textarea de JSON y el prompt generado aparecen/desaparecen dinámicamente:**
- Al hacer clic en "Generar Prompt" → se muestra el prompt generado + textarea para pegar respuesta
- Al hacer clic en "Procesar con DeepSeek" → se muestra spinner → resultado inline
- Ambos pueden coexistir (el usuario puede generar prompt ahora, ir a la IA, volver y pegar)

### Tab 2: 💳 Pagos

Reemplaza el simple link por una vista embebida útil:

```
┌─────────────────────────────────────────────────────────────┐
│  💳 Órdenes de Pago                                         │
│                                                             │
│  Filtros: [Todas] [Pendientes] [Pagadas] [Vencidas]        │
│                                                             │
│  ┌──────────┬──────────┬──────────┬──────────┬───────────┐  │
│  │ Proveedor│ Monto    │ Vencim.  │ Estado   │ Acción    │  │
│  ├──────────┼──────────┼──────────┼──────────┼───────────┤  │
│  │ Edesur   │ $5.200   │ 15/07/26 │ Pendiente│ [✓ Pagar] │  │
│  │ Cueros SA│ $15.000  │ 01/07/26 │ Vencido  │ [✓ Pagar] │  │
│  │ Telecent.│ $3.800   │ 20/06/26 │ Pagado   │ —         │  │
│  └──────────┴──────────┴──────────┴──────────┴───────────┘  │
│                                                             │
│  [Ir a lista completa de Órdenes de Pago →]                 │
└─────────────────────────────────────────────────────────────┘
```

La vista embebida muestra las últimas 20 órdenes con un botón rápido "Marcar como Pagado". Para gestión avanzada, link a la lista CPT completa de WordPress.

### Tab 3: ⚙️ Configuración

Consolida **Emails + Reglas + API Keys + Diagnóstico** en secciones colapsables (accordion):

```
┌─────────────────────────────────────────────────────────────┐
│  ⚙️ Configuración de Facturas                                │
│                                                             │
│  ▼ 📧 Cuentas IMAP (3 configuradas)                         │
│  │  ┌──────────┬──────────┬──────────┬──────────────────┐  │
│  │  │ Nombre   │ Host     │ Usuario  │ Acciones         │  │
│  │  │ Edesur   │ imap.e...│ factur.. │ [✏️] [🗑️]        │  │
│  │  └──────────┴──────────┴──────────┴──────────────────┘  │
│  │  [+ Añadir Cuenta]                                       │
│  │───────────────────────────────────────────────────────── │
│                                                             │
│  ▼ ⚙️ Reglas de Automatización (5 reglas)                   │
│  │  ┌──────────┬──────────┬──────────┬──────────────────┐  │
│  │  │ Nombre   │ Dominio  │ Tipo     │ Acciones         │  │
│  │  │ Edesur   │ edesur.. │ service  │ [✏️] [🗑️]        │  │
│  │  └──────────┴──────────┴──────────┴──────────────────┘  │
│  │  [+ Añadir Regla]                                        │
│  │───────────────────────────────────────────────────────── │
│                                                             │
│  ▼ 🔑 API Keys & Diagnóstico                                │
│  │  DeepSeek API Key: [············]                        │
│  │  Stats Webhook URL: [https://...]                        │
│  │  PHP IMAP: ✅ | OpenSSL: ✅ | MySQL: ✅ | Cron: ✅       │
│  │  [🔄 Reprocesar facturas con error]                      │
│  │───────────────────────────────────────────────────────── │
└─────────────────────────────────────────────────────────────┘
```

Usa `<details><summary>` nativo de HTML o JavaScript simple para los acordeones, sin dependencias.

---

## Cambios en el Código

### Archivo principal: [`class-invoice-admin.php`](wp_plugins/koux-flexible-woocommerce-price-sync/includes/class-invoice-admin.php)

| Cambio | Descripción |
|--------|-------------|
| `render_inline_page()` | Nueva navegación de 3 tabs en vez de 7. El parámetro `invoice_tab` acepta: `facturas`, `pagos`, `config`. Default: `facturas`. |
| `render_facturas_tab()` | **NUEVO** — Unifica dashboard stats + queue table + barra de acciones (DeepSeek, Prompt, JSON) + subida manual colapsable. |
| `render_pagos_tab()` | **Reescrito** — Vista embebida con tabla de últimas 20 órdenes y botón rápido "Pagar". |
| `render_config_tab()` | **NUEVO** — Acordeón con 3 secciones: Cuentas IMAP, Reglas, API Keys/Diagnóstico. |
| `render_prompt_tab()` | Se ELIMINA como tab separado; su lógica se integra en `render_facturas_tab()`. |
| `render_dashboard_tab()` | Se ELIMINA como tab separado; sus stats van arriba de `render_facturas_tab()`. |
| `render_queue_tab()` | Se ELIMINA como tab separado; la tabla se integra en `render_facturas_tab()`. |
| `render_emails_tab()` | Se traslada a la sección acordeón dentro de `render_config_tab()`. |
| `render_rules_tab()` | Se traslada a la sección acordeón dentro de `render_config_tab()`. |
| `render_settings_tab()` | Se traslada a la sección acordeón dentro de `render_config_tab()`. |
| `render_page()` standalone | Se ELIMINA (posible código muerto; el main plugin usa `render_inline_page()`). |
| `handle_process_prompt()` | Se modifica para devolver resultado como JSON cuando es llamado via AJAX. |
| `enqueue_styles()` | Se actualiza para el nuevo hook y estilos de acordeón. |

### Nuevos endpoints AJAX

| Action | Propósito |
|--------|-----------|
| `wp_ajax_koux_process_deepseek` | Procesa items seleccionados con DeepSeek API directamente |
| `wp_ajax_koux_generate_prompt` | Genera prompt para items seleccionados (devuelve texto) |
| `wp_ajax_koux_process_json` | Procesa JSON pegado por el usuario |
| `wp_ajax_koux_mark_payment_paid` | Marca un pago como pagado desde la vista rápida |

### Archivos sin cambios

| Archivo | Motivo |
|---------|--------|
| `class-invoice-automation.php` | La automatización WP-Cron no cambia |
| `class-imap-email.php` | Sin cambios |
| `class-pdf-extractor.php` | Sin cambios |
| `class-deepseek-api.php` | Sin cambios |
| `class-invoice-processor.php` | Sin cambios |
| `class-payment-manager.php` | Sin cambios (solo se agrega endpoint AJAX para mark_as_paid) |
| `class-prompt-generator.php` | Sin cambios en la lógica; solo se consume desde nuevos endpoints |
| `class-stats-webhook.php` | Sin cambios |

---

## Diagrama del Nuevo Flujo

```mermaid
flowchart TD
    USER[Usuario en tab Facturas]
    
    USER --> STATS[Ve stats cards]
    USER --> TABLE[Ve tabla de cola con filtros]
    
    TABLE --> SELECT[Selecciona items con checkboxes]
    
    SELECT --> DECIDE{¿Cómo procesar?}
    
    DECIDE -->|Automático| DS_BTN[Click: Procesar con DeepSeek]
    DECIDE -->|Manual| PROMPT_BTN[Click: Generar Prompt]
    DECIDE -->|Ya tengo JSON| PASTE[JSON en textarea]
    
    DS_BTN --> DS_AJAX[AJAX → DeepSeek API]
    DS_AJAX --> DS_RESULT[Resultado inline: ✅/❌ por item]
    
    PROMPT_BTN --> SHOW_PROMPT[Muestra textarea con prompt generado]
    SHOW_PROMPT --> COPY[Usuario copia → pega en IA externa]
    COPY --> PASTE_BACK[Usuario pega JSON respuesta]
    PASTE_BACK --> JSON_BTN[Click: Procesar JSON]
    
    PASTE --> JSON_BTN
    
    JSON_BTN --> JSON_AJAX[AJAX → process_batch_json]
    JSON_AJAX --> JSON_RESULT[Resultado inline: ✅/❌ por item]
    
    DS_RESULT --> REFRESH[Tabla se actualiza]
    JSON_RESULT --> REFRESH
```

---

## Resumen de Beneficios

| Antes | Después |
|-------|---------|
| 7 tabs para navegar | 3 tabs con todo accesible |
| 3 pasos en páginas distintas para procesar | Todo en una misma pantalla |
| Dashboard solo mira, no actúa | Stats + acciones en el mismo lugar |
| Subida manual escondida | Siempre visible (colapsable) |
| Pagos = link externo | Vista rápida con acciones inline |
| Configuración en 3 tabs separados | Acordeón en 1 sola página |
| Sin AJAX, cada acción recarga la página | AJAX para procesar, resultados instantáneos |

---

## Bugs Descubiertos Durante el Análisis

Estos bugs se aprovecharán para arreglar junto con la simplificación:

| Bug | Ubicación | Descripción |
|-----|-----------|-------------|
| **CSS nunca aplicado** | `enqueue_styles()` en [`class-invoice-admin.php:48`](wp_plugins/koux-flexible-woocommerce-price-sync/includes/class-invoice-admin.php:48) | Verifica `strpos($hook, 'koux-invoices')`, pero el hook real es `koux-flexible-sync`. Los estilos nunca se cargan. |
| **Form apunta a página inexistente** | `render_prompt_step_select()` en [`class-invoice-admin.php:805`](wp_plugins/koux-flexible-woocommerce-price-sync/includes/class-invoice-admin.php:805) | Usa `page=koux-invoices` que no es un slug registrado. |
| **Código muerto: `render_page()` standalone** | [`class-invoice-admin.php:78`](wp_plugins/koux-flexible-woocommerce-price-sync/includes/class-invoice-admin.php:78) | Tiene `<h1>` y nav propios, pero nunca se llama. El main plugin usa `render_inline_page()`. |
| **Código muerto: `add_admin_menu()`** | [`class-invoice-admin.php:40`](wp_plugins/koux-flexible-woocommerce-price-sync/includes/class-invoice-admin.php:40) | Es un no-op explícito. Se puede eliminar la registración del hook. |

## Orden de Implementación

1. Crear `render_facturas_tab()` que integre todo el workspace principal
2. Agregar endpoints AJAX (`koux_process_deepseek`, `koux_generate_prompt`, `koux_process_json`, `koux_mark_payment_paid`)
3. Reescribir `render_pagos_tab()` con vista embebida
4. Crear `render_config_tab()` con acordeón de 3 secciones
5. Reescribir `render_inline_page()` con nueva navegación de 3 tabs
6. Eliminar `render_page()` standalone si no está en uso
7. Actualizar `enqueue_styles()` y agregar CSS para acordeones
8. Probar todos los flujos
