# Invoice Automation Module — WordPress Plugin Extension

## Resumen

Extender el plugin existente [`koux-flexible-woocommerce-price-sync`](wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php) para automatizar la recepción de facturas vía IMAP, **extraer texto de PDFs localmente**, enviar solo el texto mínimo a DeepSeek AI, gestionar pagos y sincronizar estadísticas con Django.

## Cambios Clave vs. Diseño Inicial

| Aspecto | Original | Corregido |
|---------|----------|-----------|
| **Pipeline de datos** | PDF/IMG → DeepSeek | PDF → **PDF text extractor (local)** → Texto mínimo → DeepSeek |
| **Consumo de tokens** | Alto (imagen completa) | Mínimo (solo texto extraído) |
| **Cuentas de email** | 1 cuenta fija en options | **Múltiples cuentas** configurables desde admin panel |
| **Reglas de automatización** | Hardcodeadas en código | **Panel visual**: asignar tipo de servicio por dominio/proveedor |

## Arquitectura General

```mermaid
flowchart TB
    subgraph WP["WordPress (Plugin Extendido)"]
        direction TB
        ADMIN[Admin Panel<br/>Cuentas IMAP + Reglas]
        IMAP[IMAP Engine<br/>WP-Cron cada 15-30 min]
        PDFX[PDF Text Extractor<br/>Librería PHP pura]
        DS[DeepSeek API Client<br/>Solo texto enviado]
        BR[Business Rules Engine]
        PM[Payment Manager<br/>CPT + Estados]
        STAT[Stats Aggregator]
    end

    subgraph DJANGO["Django MySQL"]
        CC[fiscal_comprobantecompra]
        INS[produccion_insumo<br/>costo_unitario]
        HPI[produccion_historialprecioinsumo]
        KWH[koux_kwh_records]
        MSTAT[koux_monthly_stats]
    end

    subgraph EXT["Externo"]
        EMAILS[Múltiples cuentas IMAP<br/>facturas@, pagos@, etc.]
        API[DeepSeek API<br/>api.deepseek.com]
    end

    ADMIN ---|Configura| IMAP
    ADMIN ---|Configura| BR
    EMAILS -->|IMAP fetch| IMAP
    IMAP -->|PDF attachment| PDFX
    PDFX -->|Texto plano extraído| DS
    DS -->|JSON estructurado| BR
    BR -->|Escritura directa| CC
    BR -->|Update costo| INS
    BR -->|Insert historial| HPI
    BR -->|Insert kWh| KWH
    PM -->|Estado pagos| CC
    STAT -->|INSERT| MSTAT
    STAT -->|REST POST| DJANGO
```

## Flujo Detallado (CORREGIDO)

```mermaid
sequenceDiagram
    participant EM as Email (IMAP)
    participant WP as WordPress Plugin
    participant PDF as PDF Text Extractor
    participant DS as DeepSeek API
    participant DB as Django MySQL

    loop Cada 15-30 min (WP-Cron)
        WP->>WP: Iterar cuentas IMAP configuradas
        loop Por cada cuenta IMAP
            WP->>EM: imap_open + imap_search UNSEEN
            EM-->>WP: Lista de emails no leídos
            loop Por cada email con adjunto PDF
                WP->>WP: Download PDF a temp dir
                WP->>WP: Extraer regla de automatización<br/>por dominio del remitente
                WP->>PDF: extract_text_from_pdf(filepath)
                PDF-->>WP: Texto plano completo
                WP->>WP: Limpiar y normalizar texto
                WP->>WP: Aplicar regla pre-asignada si existe<br/>o dejar que DeepSeek clasifique
                WP->>DS: POST /v1/chat/completions<br/>con TEXTO extraído + system prompt
                DS-->>WP: JSON estructurado
                WP->>WP: koux_invoice_queue INSERT + status=processing
                WP->>WP: Clasificar y procesar
                alt Factura de Servicio
                    WP->>DB: INSERT fiscal_comprobantecompra
                    WP->>DB: INSERT koux_payment_orders
                    alt Es LUZ
                        WP->>DB: INSERT kwh record
                    end
                else Factura de Proveedor
                    WP->>WP: Match items con Insumos
                    WP->>DB: UPDATE produccion_insumo
                    WP->>DB: INSERT historialprecioinsumo
                    WP->>DB: INSERT fiscal_comprobantecompra
                end
                WP->>WP: koux_invoice_queue UPDATE status=done
                WP->>WP: imap_setflag_full Seen + mover a carpeta
                WP->>WP: Limpiar archivos temporales
            end
            WP->>EM: imap_close
        end
    end
```

## Estructura de Archivos

```
wp_plugins/koux-flexible-woocommerce-price-sync/
├── koux-flexible-woocommerce-price-sync.php   # + includes
├── README.md
├── templates/
│   └── order-tracking.php
├── includes/
│   ├── class-invoice-automation.php           # Orquestador + WP-Cron entry
│   ├── class-imap-email.php                   # IMAP multi-cuenta
│   ├── class-pdf-extractor.php                # PDF → Texto (local, sin API)
│   ├── class-deepseek-api.php                 # DeepSeek (solo texto)
│   ├── class-invoice-processor.php            # Business rules + match insumos
│   ├── class-payment-manager.php              # CPT koux_payment + estados
│   ├── class-stats-webhook.php                # Estadísticas → Django
│   └── class-invoice-admin.php                # Admin UI completo
```

---

## 1. PANEL DE ADMINISTRACIÓN — Cuentas IMAP y Reglas

### Sistema de Reglas por Remitente

El corazón del admin es un sistema de reglas que permite:

> **"Si el email viene de X dominio → tratarlo como Y tipo de servicio y opcionalmente actualizar Z"

### Modelo de datos: Tabla `koux_email_rules` (WordPress MySQL)

```sql
CREATE TABLE wp_koux_email_rules (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    rule_name VARCHAR(100) NOT NULL COMMENT 'Nombre descriptivo de la regla',
    
    -- Condiciones
    email_domain VARCHAR(200) NOT NULL COMMENT 'Dominio del remitente (ej: edesur.com)',
    subject_match VARCHAR(255) DEFAULT NULL COMMENT 'Regex opcional para asunto',
    
    -- Acción
    invoice_type VARCHAR(20) NOT NULL COMMENT 'service | supplier | auto',
    service_type VARCHAR(50) DEFAULT NULL COMMENT 'luz | internet | gas | agua | alquiler | otro',
    is_recurring TINYINT(1) NOT NULL DEFAULT 1 COMMENT 'Es gasto fijo mensual?',
    categoria_insumo_id BIGINT UNSIGNED DEFAULT NULL COMMENT 'Si es supplier, categoría default',
    
    -- Control
    is_active TINYINT(1) NOT NULL DEFAULT 1,
    priority INT NOT NULL DEFAULT 10,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);
```

### Admin UI: Pestañas del Tab "Facturas y Pagos"

```
┌─────────────────────────────────────────────────────────┐
│  [📊 Dashboard] [📄 Facturas] [💳 Pagos] [📧 Emails]    │
│  [⚙️ Reglas] [🔑 API Keys]                             │
└─────────────────────────────────────────────────────────┘
```

#### Pestaña "📧 Emails" — CRUD de cuentas IMAP

| Campo | Tipo | Descripción |
|-------|------|-------------|
| Nombre | text | "Facturas Edesur" |
| Host | text | imap.edesur.com |
| Puerto | number | 993 |
| Flags | text | /imap/ssl/novalidate-cert |
| Usuario | text | facturas@koux.com.ar |
| Contraseña | password | encriptada con AUTH_KEY |
| Carpeta | text | INBOX |
| Activo | checkbox | |
| Procesar desde | date | Ignorar emails anteriores a esta fecha |
| Última conexión | datetime | read-only |

#### Pestaña "⚙️ Reglas" — CRUD de reglas de automatización

| Campo | Tipo | Descripción |
|-------|------|-------------|
| Nombre | text | "Edesur - Factura de Luz" |
| Email / Dominio | text | edesur.com.ar |
| Coincidencia en asunto | text | *opcional* |
| Tipo de factura | select | service / supplier / auto-detect |
| Tipo de servicio | select | luz / internet / gas / agua / alquiler / otro |
| Es gasto recurrente? | checkbox | default: sí |
| Acción al procesar | select | solo registrar / registrar y marcar pagado |

### Admin UI Mockup (conceptual)

```
┌──────────────────────────────────────────────────────┐
│  📧 Emails Configuration                             │
├──────────────────────────────────────────────────────┤
│  [+ Añadir Cuenta IMAP]                              │
├──────────┬────────────┬──────────┬────────┬─────────┤
│ Nombre   │ Host       │ Usuario  │ Activo │ Acción  │
├──────────┼────────────┼──────────┼────────┼─────────┤
│ Edesur   │ imap.ed... | factur… │ ✅     │ ✏️ 🗑️   │
│ Telecentro│ imap.tel… | pagos@… │ ✅     │ ✏️ 🗑️   │
│ Proveedores│ imap.pr… | compras│ ✅     │ ✏️ 🗑️   │
└──────────┴────────────┴──────────┴────────┴─────────┘

┌──────────────────────────────────────────────────────┐
│  ⚙️ Automation Rules                                  │
├──────────────────────────────────────────────────────┤
│  [+ Añadir Regla]                                    │
├──────────┬──────────────┬────────┬──────────┬────────┤
│ Nombre   │ Dominio      │ Tipo   │ Servicio │ Acción │
├──────────┼──────────────┼────────┼──────────┼────────┤
│ Edesur   │ edesur.com…│ service │ luz      │ ✏️ 🗑️   │
│ Telecentro│ telecentr…│ service │ internet │ ✏️ 🗑️   │
│ Cuero SA │ cueros…com │ suppl… │ —        │ ✏️ 🗑️   │
└──────────┴──────────────┴────────┴──────────┴────────┘
```

---

## 2. EXTRACCIÓN DE TEXTO DE PDF (LOCAL, SIN IA)

### Clase PDF Extractor

[`includes/class-pdf-extractor.php`](wp_plugins/koux-flexible-woocommerce-price-sync/includes/class-pdf-extractor.php):

```php
class Koux_PDF_Extractor {

    /**
     * Extrae texto de un archivo PDF usando una librería PHP pura.
     * NO envía a ninguna API externa. NO usa OCR.
     * Funciona con PDFs generados por AFIP/ARCA (texto embedded).
     */
    public function extract_text($file_path) {
        // Estrategia 1: Usar librería Smalot PdfParser si está disponible
        if ($this->has_smalot_parser()) {
            return $this->extract_with_smalot($file_path);
        }

        // Estrategia 2: Fallback a extracción raw de PDF
        return $this->extract_raw_pdf_text($file_path);
    }

    /**
     * Extracción raw: busca streams de texto en el PDF
     * Funciona con PDFs de AFIP porque usan texto plano embedded.
     */
    private function extract_raw_pdf_text($file_path) {
        $content = file_get_contents($file_path);
        
        // 1. Descomprimir streams FlateDecode si existen
        $content = $this->inflate_flatestreams($content);
        
        // 2. Extraer texto entre paréntesis (operadores Tj y TJ)
        preg_match_all('/\(([^)]*)\)\s*Tj/', $content, $tj_matches);
        preg_match_all('/\(([^)]*)\)/', $content, $paren_matches);
        
        $text = implode("\n", array_merge($tj_matches[1], $paren_matches[1]));
        
        // 3. Limpiar caracteres de control
        $text = preg_replace('/[\x00-\x08\x0B\x0C\x0E-\x1F]/', '', $text);
        
        return trim($text);
    }

    /**
     * Usa la librería Smalot PdfParser si está bundled.
     */
    private function extract_with_smalot($file_path) {
        // Buscar autoloader en varias ubicaciones
        $autoload_paths = [
            __DIR__ . '/../vendor/autoload.php',
            __DIR__ . '/../lib/pdfparser/autoload.php',
        ];
        
        foreach ($autoload_paths as $path) {
            if (file_exists($path)) {
                require_once $path;
                $parser = new \Smalot\PdfParser\Parser();
                $pdf = $parser->parseFile($file_path);
                return $pdf->getText();
            }
        }
        
        throw new \Exception('Smalot PdfParser no encontrado');
    }
}
```

### Estrategia de Bundle de PDF Parser

Se incluirá la librería [`smalot/pdfparser`](https://github.com/smalot/pdfparser) (MIT license) dentro del plugin:

```
includes/
└── lib/
    └── pdfparser/        # Smalot PdfParser (copia reducida)
        ├── autoload.php
        └── src/
            └── Smalot/
                └── PdfParser/
                    ├── Parser.php
                    ├── Document.php
                    ├── Page.php
                    ├── Element.php
                    └── ... (solo archivos necesarios)
```

**Ventajas:**
- 100% PHP, sin extensiones externas
- Funciona en cualquier hosting con PHP 7.4+
- Extrae texto de PDFs de AFIP/ARCA correctamente
- No consume tokens de API

**Limitación:** No funciona con PDFs escaneados (imagen). Para esos casos, el sistema detectará que el texto extraído es muy corto/vacío y lo marcará como "pendiente de revisión manual".

### Detección de PDF Escaneado

```php
public function is_scanned_pdf($text, $file_path) {
    // Si el texto extraído es muy corto vs el tamaño del archivo
    $file_size = filesize($file_path);
    $text_length = strlen(trim($text));
    
    // PDFs de AFIP de 50KB suelen tener ~2000+ caracteres de texto
    // PDFs escaneados de 500KB pueden tener 0-50 caracteres de texto
    if ($file_size > 50000 && $text_length < 100) {
        return true;  // Probablemente escaneado
    }
    
    return false;
}
```

---

## 3. CLIENTE DE EMAIL (IMAP MULTI-CUENTA)

### Clase IMAP

[`includes/class-imap-email.php`](wp_plugins/koux-flexible-woocommerce-price-sync/includes/class-imap-email.php):

```php
class Koux_IMAP_Email {

    /**
     * Obtiene TODAS las cuentas IMAP configuradas desde la tabla wp_koux_imap_accounts
     */
    public function get_all_accounts() {
        global $wpdb;
        $table = $wpdb->prefix . 'koux_imap_accounts';
        return $wpdb->get_results("SELECT * FROM {$table} WHERE is_active = 1");
    }

    /**
     * Procesa una cuenta IMAP: conecta, busca UNSEEN, descarga adjuntos
     */
    public function process_account($account) {
        $mailbox = '{' . $account->host . ':' . $account->port . $account->flags . '}' . $account->folder;
        $password = $this->decrypt($account->password_encrypted);
        
        $this->conn = imap_open($mailbox, $account->username, $password, 0, 3);
        if (!$this->conn) return ['error' => imap_last_error()];

        $emails = imap_search($this->conn, 'UNSEEN');
        if (!$emails) { $this->disconnect(); return []; }

        $results = [];
        foreach ($emails as $msg_num) {
            $attachments = $this->fetch_attachments($msg_num);
            $sender_info = $this->get_sender_info($msg_num);
            $rule = $this->find_matching_rule($sender_info['domain']);
            
            $results[] = [
                'msg_num'     => $msg_num,
                'from'        => $sender_info,
                'subject'     => $this->get_subject($msg_num),
                'date'        => $this->get_date($msg_num),
                'attachments' => $attachments,
                'matched_rule' => $rule,  // Regla de automatización aplicable
            ];
        }
        
        $this->disconnect();
        return $results;
    }

    /**
     * Obtiene el dominio del remitente para aplicar reglas
     */
    private function get_sender_info($msg_num) {
        $from = imap_headerinfo($this->conn, $msg_num);
        $email = $from->from[0]->mailbox . '@' . $from->from[0]->host;
        return [
            'email'  => strtolower($email),
            'domain' => strtolower($from->from[0]->host),
            'name'   => $from->from[0]->personal,
        ];
    }

    /**
     * Busca una regla de automatización que coincida con el dominio del remitente
     */
    private function find_matching_rule($domain) {
        global $wpdb;
        $table = $wpdb->prefix . 'koux_email_rules';
        
        // Buscar por dominio exacto primero, luego por dominio base
        $rule = $wpdb->get_row($wpdb->prepare(
            "SELECT * FROM {$table} 
             WHERE is_active = 1 
               AND (email_domain = %s OR email_domain = %s)
             ORDER BY priority ASC
             LIMIT 1",
            $domain,
            $this->extract_base_domain($domain)
        ));
        
        return $rule;
    }
}
```

### Tabla WordPress: `koux_imap_accounts`

```sql
CREATE TABLE wp_koux_imap_accounts (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    host VARCHAR(200) NOT NULL,
    port INT NOT NULL DEFAULT 993,
    flags VARCHAR(100) NOT NULL DEFAULT '/imap/ssl/novalidate-cert',
    username VARCHAR(200) NOT NULL,
    password_encrypted VARCHAR(500) NOT NULL COMMENT 'Encriptado con AUTH_KEY',
    folder VARCHAR(100) NOT NULL DEFAULT 'INBOX',
    processed_folder VARCHAR(100) DEFAULT 'INBOX.Procesadas',
    is_active TINYINT(1) NOT NULL DEFAULT 1,
    process_from_date DATE DEFAULT NULL,
    last_connected_at DATETIME DEFAULT NULL,
    last_error VARCHAR(500) DEFAULT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME DEFAULT NULL ON UPDATE CURRENT_TIMESTAMP
);
```

---

## 4. DEEPSEEK API (SOLO TEXTO)

### Clase DeepSeek

[`includes/class-deepseek-api.php`](wp_plugins/koux-flexible-woocommerce-price-sync/includes/class-deepseek-api.php):

```php
class Koux_DeepSeek_API {

    const API_URL = 'https://api.deepseek.com/v1/chat/completions';
    const MODEL = 'deepseek-chat';

    /**
     * Analiza el texto extraído de una factura.
     * 
     * @param string $invoice_text  Texto plano extraído del PDF
     * @param array|null $preassigned_rule  Regla de automatización (opcional)
     * @return array  JSON estructurado
     */
    public function analyze_text($invoice_text, $preassigned_rule = null) {
        // 1. Limpiar y normalizar el texto
        $clean_text = $this->normalize_text($invoice_text);
        
        // 2. Construir messages array
        $system_prompt = $this->build_system_prompt($preassigned_rule);
        $messages = [
            ['role' => 'system', 'content' => $system_prompt],
            ['role' => 'user', 'content' => "Texto de la factura:\n\n" . $clean_text],
        ];

        // 3. Llamar a DeepSeek API
        $response = wp_remote_post(self::API_URL, [
            'headers' => [
                'Authorization' => 'Bearer ' . $this->get_api_key(),
                'Content-Type'  => 'application/json',
            ],
            'body' => json_encode([
                'model'       => self::MODEL,
                'messages'    => $messages,
                'temperature' => 0.1,  // Bajo para consistencia
                'max_tokens'  => 2000,
            ]),
            'timeout' => 30,
        ]);

        // 4. Parsear respuesta
        $result = $this->parse_response($response);
        
        // 5. Si había regla pre-asignada, sobreescribir tipo
        if ($preassigned_rule && $preassigned_rule->invoice_type !== 'auto') {
            $result['tipo_documento'] = $preassigned_rule->invoice_type;
            if ($preassigned_rule->service_type) {
                $result['service_type'] = $preassigned_rule->service_type;
            }
        }
        
        return $result;
    }

    /**
     * Normaliza el texto: elimina saltos de línea excesivos,
     * espacios múltiples, caracteres no imprimibles.
     */
    private function normalize_text($text) {
        $text = preg_replace('/[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]/', '', $text);
        $text = preg_replace('/[ \t]+/', ' ', $text);
        $text = preg_replace('/\n{3,}/', "\n\n", $text);
        return trim($text);
    }
}
```

### System Prompt OPTIMIZADO (para texto, no imágenes)

```
Eres un extractor de datos de facturas argentinas en formato JSON.
Recibirás el TEXTO EXTRAÍDO de un PDF de factura.
Devuelve SOLO un JSON válido, sin texto adicional.

CLASIFICACIÓN:
- "service_bill": factura de servicios (luz, agua, internet, gas, teléfono, expensas, alquiler)
- "supplier_invoice": factura de compra de insumos/productos
- "unknown": no se puede determinar

REGLAS CRÍTICAS:
1. Si el texto contiene "EDESUR", "EDENOR", "EPEC", "kWh", "consumo", "medidor" → service_bill + extraer kWh obligatorio
2. Si el texto contiene "rollo", "cuero", "insumo", "espuma", "cierre", "tela" → supplier_invoice con items

Para service_bill:
{"tipo_documento":"service_bill","proveedor":"","cuit_proveedor":"","tipo_comprobante":"","punto_venta":0,"numero_comprobante":0,"fecha_emision":"YYYY-MM-DD","fecha_vencimiento":"YYYY-MM-DD","total":0,"neto_gravado":0,"iva_21":0,"percepciones_iibb":0,"es_factura_luz":false,"consumo_kwh":null,"periodo_facturado":""}

Para supplier_invoice:
{"tipo_documento":"supplier_invoice","proveedor":"","cuit_proveedor":"","tipo_comprobante":"","punto_venta":0,"numero_comprobante":0,"fecha_emision":"YYYY-MM-DD","fecha_vencimiento":"YYYY-MM-DD","total":0,"items":[{"descripcion":"","cantidad":1,"unidad":"UNIDAD","precio_unitario":0,"subtotal":0}],"es_insumo_produccion":true}

Para unknown:
{"tipo_documento":"unknown","error":""}
```

---

## 5. REGLAS DE NEGOCIO

### Clase Invoice Processor

[`includes/class-invoice-processor.php`](wp_plugins/koux-flexible-woocommerce-price-sync/includes/class-invoice-processor.php) — igual que el diseño original, con estos cambios:

1. **Las reglas de clasificación ya no son constantes hardcodeadas** sino que se consultan desde la tabla `wp_koux_email_rules`
2. **El match de insumos sigue siendo por LIKE** porque los nombres de insumos los define el usuario en Django
3. **Se agregó detección de PDF escaneado** para marcar como pendiente de revisión

---

## 6. GESTIÓN DE PAGOS

Sin cambios respecto al diseño original:
- CPT `koux_payment` con estados pending → paid / cancelled / overdue
- Auto-detección de vencidos en cada ciclo de cron
- Botón "Marcar como pagado" con fecha

---

## 7. SINCRONIZACIÓN ESTADÍSTICA

Sin cambios respecto al diseño original.

---

## WP-Cron Schedule

```php
// En ml_cron_schedules():
$schedules['koux_invoice_every_15min'] = [
    'interval' => 900,
    'display'  => 'Cada 15 min (KouX Facturas)',
];
$schedules['koux_stats_daily'] = [
    'interval' => 86400,
    'display'  => 'Cada 24h (KouX Estadísticas)',
];

add_action('koux_invoice_cron', [__CLASS__, 'invoice_scan_and_process']);
add_action('koux_stats_cron', [__CLASS__, 'invoice_send_stats']);
```

---

## Resumen de Archivos

### Tablas WordPress (nuevas)

| Tabla | Propósito |
|-------|-----------|
| `wp_koux_imap_accounts` | Múltiples cuentas IMAP |
| `wp_koux_email_rules` | Reglas de automatización por dominio |
| `wp_koux_invoice_queue` | Historial de procesamiento |

### Tablas Django MySQL (creadas desde WP)

| Tabla | Propósito |
|-------|-----------|
| `koux_kwh_records` | Consumo eléctrico histórico |
| `koux_monthly_stats` | Snapshots mensuales de estadísticas |

### Archivos a Crear

| Archivo | Propósito |
|---------|-----------|
| [`includes/class-invoice-automation.php`](wp_plugins/koux-flexible-woocommerce-price-sync/includes/class-invoice-automation.php) | Orquestador + WP-Cron |
| [`includes/class-imap-email.php`](wp_plugins/koux-flexible-woocommerce-price-sync/includes/class-imap-email.php) | IMAP multi-cuenta con matching de reglas |
| [`includes/class-pdf-extractor.php`](wp_plugins/koux-flexible-woocommerce-price-sync/includes/class-pdf-extractor.php) | PDF → Texto (local) con fallback raw |
| [`includes/lib/pdfparser/`](wp_plugins/koux-flexible-woocommerce-price-sync/includes/lib/pdfparser/) | Smalot PdfParser bundled |
| [`includes/class-deepseek-api.php`](wp_plugins/koux-flexible-woocommerce-price-sync/includes/class-deepseek-api.php) | DeepSeek solo texto |
| [`includes/class-invoice-processor.php`](wp_plugins/koux-flexible-woocommerce-price-sync/includes/class-invoice-processor.php) | Reglas de negocio |
| [`includes/class-payment-manager.php`](wp_plugins/koux-flexible-woocommerce-price-sync/includes/class-payment-manager.php) | CPT + pagos |
| [`includes/class-stats-webhook.php`](wp_plugins/koux-flexible-woocommerce-price-sync/includes/class-stats-webhook.php) | Estadísticas |
| [`includes/class-invoice-admin.php`](wp_plugins/koux-flexible-woocommerce-price-sync/includes/class-invoice-admin.php) | Admin: cuentas, reglas, dashboard |

### Archivos a Modificar

| Archivo | Cambios |
|---------|---------|
| [`koux-flexible-woocommerce-price-sync.php`](wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php) | `require_once` includes + hooks cron + admin tab |
| [`produccion/models.py`](produccion/models.py:1297) | Agregar campos `invoice_stats_*` a `ConfiguracionIntegraciones` |
| Migración Django nueva | Tablas `koux_kwh_records`, `koux_monthly_stats` |
| Endpoint Django nuevo | `webhooks/invoice-stats/` con HMAC |

---

## Pipeline de Datos: Comparativa de Tokens

| Enfoque | Tamaño enviado | Costo estimado por factura |
|---------|---------------|---------------------------|
| Imagen/PDF entero (base64) | ~500KB - 5MB | Alto (~500-5000 tokens) |
| Texto extraído del PDF | ~1KB - 10KB | Mínimo (~200-2000 tokens) |
| **Texto normalizado (nuestro enfoque)** | **~0.5KB - 5KB** | **~100-1000 tokens** |

La reducción de tokens es de **~10x a 100x** comparado con enviar la imagen del PDF.
