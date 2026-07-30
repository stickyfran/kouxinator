# Mercado Libre via WordPress Plugin

## Resumen

Actualmente Django se comunica directamente con la API de Mercado Libre (OAuth, fetch de ordenes). El problema es que el OAuth redirect_uri y las notificaciones de ML deben apuntar a un dominio publico (`koux.com.ar`), que es donde corre WordPress, no donde corre Django.

**Solucion:** Mover toda la comunicacion con la API de Mercado Libre al plugin de WordPress. Django hace **pull** desde el plugin para obtener las ordenes de ML.

---

## Arquitectura Actual vs Nueva

```mermaid
flowchart LR
    subgraph ACTUAL["Actual"]
        D1[Django] -->|OAuth + fetch orders| ML1[Mercado Libre API]
        ML1 -->|redirect_uri| D1
    end

    subgraph NUEVA["Nueva"]
        D2[Django] -->|HMAC pull orders| WP[WordPress Plugin]
        WP -->|OAuth + fetch orders| ML2[Mercado Libre API]
        ML2 -->|redirect_uri + webhooks| WP
    end
```

---

## Flujo Detallado

```mermaid
sequenceDiagram
    participant D as Django
    participant WP as WordPress Plugin
    participant ML as Mercado Libre API

    Note over WP,ML: Setup inicial - admin WP
    WP->>ML: OAuth authorize
    ML-->>WP: callback con code
    WP->>ML: exchange code -> access_token + refresh_token
    WP->>WP: Guarda tokens en opciones

    Note over WP,ML: Sincronizacion periodica
    WP->>ML: GET /orders/search con access_token
    ML-->>WP: lista de ordenes
    WP->>WP: Guarda ordenes nuevas en tabla koux_ml_orders

    Note over D,WP: Pull desde Django
    D->>WP: GET /wp-json/koux-sync/v1/ml/orders con HMAC
    WP-->>D: JSON con ordenes pendientes
    D->>D: Importa ordenes - misma logica existente
    D->>WP: POST /ml/orders/ID/processed con HMAC
    WP-->>D: OK
```

---

## Plan de Implementacion

### Fase 1: WordPress Plugin - ML Admin + OAuth

**Archivo:** [`wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php`](wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php)

1. **Nuevo tab "Mercado Libre"** en la pagina de admin:
   - Campos: `ml_app_id`, `ml_client_secret`, `ml_site_id` (default MLA), `ml_timeout_s`
   - Estos se agregan a `default_options()` y `sanitize_options()`
   - Boton "Conectar Mercado Libre" que inicia OAuth
   - Mostrar estado: conectado/desconectado, seller_id, expiracion del token

2. **OAuth Flow:**
   - `GET /wp-json/koux-sync/v1/ml/oauth/start` -> redirige a ML auth URL
   - `GET /wp-json/koux-sync/v1/ml/oauth/callback` -> recibe code, exchange por tokens, guarda en WP options
   - `GET /wp-json/koux-sync/v1/ml/oauth/status` -> devuelve estado actual de la conexion

3. **Metodos PHP para ML API:**
   - `ml_authorization_url()` - genera URL de OAuth
   - `ml_exchange_code($code)` - intercambia code por tokens
   - `ml_refresh_token()` - refresca access_token con refresh_token
   - `ml_get_my_user($access_token)` - obtiene seller_id
   - `ml_search_orders($access_token, $seller_id, $offset, $limit)` - busca ordenes
   - `ml_get_order($access_token, $order_id)` - obtiene detalle de una orden
   - `ml_ensure_fresh_token()` - verifica/refresca token (cacheado en opciones)

4. **Nuevas opciones guardadas en WordPress:**
   ```php
   'ml_app_id'           => '',
   'ml_client_secret'    => '',
   'ml_site_id'          => 'MLA',
   'ml_timeout_s'        => 25,
   'ml_access_token'     => '',  // encriptado
   'ml_refresh_token'    => '',  // encriptado
   'ml_expires_at'       => '',  // timestamp
   'ml_seller_id'        => '',
   ```

---

### Fase 2: WordPress Plugin - Almacenamiento de Ordenes ML

**Archivo:** [`wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php`](wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php)

1. **Crear tabla `koux_ml_orders`** en activacion del plugin:
   ```sql
   CREATE TABLE koux_ml_orders (
       id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
       ml_order_id VARCHAR(64) NOT NULL,
       status VARCHAR(20) NOT NULL DEFAULT 'pending',
       raw_json LONGTEXT NOT NULL,
       processed TINYINT(1) NOT NULL DEFAULT 0,
       processed_at DATETIME NULL,
       created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
       UNIQUE KEY uq_ml_order_id (ml_order_id),
       KEY idx_processed (processed, created_at)
   )
   ```

2. **Metodo `ml_sync_orders()`:**
   - Obtiene token fresco
   - Llama a `ml_search_orders()` paginando
   - Para cada orden nueva (no existente en la tabla), la inserta con `raw_json` completo
   - Retorna cantidad de ordenes nuevas encontradas

---

### Fase 3: WordPress Plugin - REST API para Django

**Archivo:** [`wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php`](wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php)

Nuevos endpoints REST (namespace `koux-sync/v1`):

| Metodo | Ruta | Descripcion |
|--------|------|-------------|
| `GET` | `/ml/orders` | Lista ordenes ML no procesadas (HMAC auth). Params: `?limit=50&offset=0` |
| `GET` | `/ml/orders/{ml_order_id}` | Detalle de una orden ML especifica |
| `POST` | `/ml/orders/{ml_order_id}/processed` | Marca una orden como procesada por Django |
| `POST` | `/ml/sync` | Dispara sincronizacion manual (debugging) |

**Auth:** Mismo HMAC-SHA256 que el endpoint `/prices` existente (reusa `api_key`/`api_secret`).

**Formato de respuesta** de `GET /ml/orders`:
```json
{
  "ok": true,
  "total": 5,
  "offset": 0,
  "limit": 50,
  "orders": [
    {
      "ml_order_id": "123456789",
      "status": "paid",
      "date_created": "2026-06-15T10:30:00Z",
      "total_amount": 25000.00,
      "currency_id": "ARS",
      "buyer": { "id": 111, "nickname": "COMPRADOR" },
      "order_items": [
        {
          "item": { "id": "MLM123", "title": "Remera" },
          "quantity": 2,
          "unit_price": 12500.00
        }
      ],
      "shipping": { },
      "payments": [ ]
    }
  ]
}
```

---

### Fase 4: Django - Configuracion y Cliente Pull

**Archivos nuevos/modificados:**

1. **Migracion** `produccion/migrations/0046_ml_pull_config.py`:
   - Nuevos campos en `ConfiguracionIntegraciones`:
     ```python
     ml_pull_url = models.CharField(max_length=300, blank=True, default='',
         verbose_name='ML Pull URL',
         help_text='URL del plugin WP para pull de ordenes ML')
     ml_pull_api_key = models.CharField(max_length=200, blank=True, default='',
         verbose_name='ML Pull API Key')
     ml_pull_api_secret = models.CharField(max_length=200, blank=True, default='',
         verbose_name='ML Pull API Secret')
     ml_pull_timeout_s = models.PositiveSmallIntegerField(default=25,
         verbose_name='ML Pull Timeout (s)')
     ```

2. **Cliente** `integrations/mercadolibre_pull.py`:
   - `MLPullConfig` dataclass (`.from_db()`, `.from_env()`)
   - `pull_orders(cfg, offset, limit)` -> lista ordenes
   - `pull_order_detail(cfg, ml_order_id)` -> detalle de orden
   - `mark_processed(cfg, ml_order_id)` -> marca como procesada
   - `trigger_sync(cfg)` -> dispara sync en WP (opcional)
   - HMAC signing (misma logica que `woocommerce_push.py`)

3. **Management command** `ventas/management/commands/pull_ml_orders.py`:
   - `python manage.py pull_ml_orders [--dry-run] [--limit=50]`
   - Obtiene ordenes pendientes del plugin WP
   - Para cada una, llama a `import_mercadolibre_order()` existente (reusa logica actual)
   - Marca como procesada en WP

---

### Fase 5: Django - Refactor de Vistas ML Existentes

**Archivo:** [`ventas/import_views.py`](ventas/import_views.py)

1. **Modificar `mercadolibre_orders_list`:**
   - En lugar de llamar a ML API directamente, llamar al plugin WP via `integrations/mercadolibre_pull.py`
   - La lista de ordenes ahora viene de WordPress

2. **Modificar `mercadolibre_order_prefill`:**
   - Obtener la orden desde WordPress (que a su vez la obtuvo de ML)
   - El resto de la logica de prefill es igual

3. **Eliminar/deprecar `mercadolibre_oauth_start` y `mercadolibre_oauth_callback`:**
   - El OAuth ahora se maneja desde WordPress
   - Estas vistas pueden redirigir al admin de WordPress o mostrar mensaje de "Configura desde WordPress"

4. **Actualizar `importaciones_hub`:**
   - Verificar conexion ML consultando al plugin WP en lugar de a ML directamente

---

### Fase 6: WordPress Plugin - Cron para Sincronizacion Automatica

**Archivo:** [`wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php`](wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php)

1. Registrar cron job de WordPress (ej. cada 15 minutos):
   ```php
   add_action('koux_ml_sync_cron', [__CLASS__, 'ml_sync_orders']);
   if (!wp_next_scheduled('koux_ml_sync_cron')) {
       wp_schedule_event(time(), 'koux_ml_every_15min', 'koux_ml_sync_cron');
   }
   ```

2. Custom cron schedule para 15 minutos.

---

## Consideraciones de Seguridad

1. **Tokens OAuth en WordPress:** Se almacenan en `wp_options`. Evaluar encriptacion con `openssl_encrypt` usando `AUTH_KEY`/`SECURE_AUTH_KEY` como clave.
2. **HMAC entre Django y WP:** Reutilizar el mismo esquema del price sync existente (probado, funciona).
3. **HTTPS obligatorio** para todos los endpoints (ML API, WP REST, Django admin).
4. **Rate limiting:** WordPress ya tiene rate limiting basico en REST API. Considerar limite en `ml_search_orders` para no exceder rate limits de ML.

## Migracion de Datos

No se requiere migracion de datos existentes:
- Las ordenes ML ya importadas a Django (`PedidoExternoVinculo` con `source='mercadolibre'`) se mantienen.
- Las credenciales ML en Django (`ConfiguracionIntegraciones.ml_app_id`, etc.) se mantienen como fallback o se migran manualmente a WordPress.
- Los vinculos `ModeloMercadoLibre` (ml_item_id -> modelo) se siguen usando igual en la importacion.

---

## Resumen de Archivos a Crear/Modificar

| Archivo | Accion |
|---------|--------|
| `wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php` | Anadir tab ML, OAuth, tabla koux_ml_orders, REST endpoints, cron |
| `integrations/mercadolibre_pull.py` | NUEVO - Cliente Python para pull desde WP |
| `integrations/__init__.py` | Sin cambios |
| `integrations/mercadolibre.py` | Sin cambios - se mantiene como fallback |
| `ventas/import_views.py` | Modificar vistas ML para usar pull en vez de API directa |
| `ventas/urls.py` | Ajustar rutas de ML si se eliminan vistas OAuth |
| `ventas/management/commands/pull_ml_orders.py` | NUEVO - Comando de pull |
| `produccion/models.py` | Anadir campos ml_pull_* a ConfiguracionIntegraciones |
| `produccion/migrations/0046_ml_pull_config.py` | NUEVO - Migracion de nuevos campos |
