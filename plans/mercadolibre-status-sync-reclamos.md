# Revision de Codigo + Plan: Status Sync, Reclamos, y Vinculacion Inteligente ML

## Parte 1: Revision de Bugs y Problemas en el Codigo Implementado

### WP Plugin (`koux-flexible-woocommerce-price-sync.php`)

#### BUG-1 [ALTO]: `ml_sync_orders` no actualiza ordenes existentes
**Linea:** [`wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php:827-832`](wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php:827)
```php
$exists = $wpdb->get_var($wpdb->prepare(
    "SELECT COUNT(*) FROM {$table} WHERE ml_order_id = %s", $ml_id
));
if ($exists > 0) continue;  // ← BUG: nunca actualiza raw_json si cambio el status en ML
```
**Impacto:** Si una orden cambio de `pending` a `paid` en ML, la tabla local jamas lo refleja. El `raw_json` queda congelado al momento del primer sync.
**Fix:** Reemplazar `continue` con un `UPDATE` del `raw_json` y `status`.

#### BUG-2 [ALTO]: `rest_ml_orders_list` usa `raw_json` decodificado para `status`
**Linea:** [`wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php:903`](wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php:903)
```php
'status' => $raw['status'] ?? $row['status'],
```
El campo `$row['status']` es el status al momento del primer sync. `$raw['status']` es lo mismo (el JSON que se guardo). Si ML cambio el status y no se actualizo (BUG-1), el status devuelto es incorrecto.

#### BUG-3 [MEDIO]: `render_sync_tab` referencia `ml_pull_api_key` que no existe
**Linea:** [`wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php:1459-1466`](wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php:1459)
El boton "Generar nuevas credenciales ML Pull" setea `$opts['ml_pull_api_key']` y `$opts['ml_pull_api_secret']`, pero estos campos no existen en `default_options()` ni en `sanitize_options()`. Decidimos reusar `api_key`/`api_secret` - el boton deberia eliminarse o corregirse.

#### BUG-4 [BAJO]: `rest_ml_orders_list` no incluye `raw_json` en la respuesta
**Linea:** [`wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php:897-912`](wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php:897)
El list endpoint devuelve un resumen parseado sin el `raw_json` completo. Esto obliga a Django a hacer un segundo request (`pull_order_detail`) por cada orden, duplicando llamadas HTTP y latencia.

#### BUG-5 [BAJO]: `ml_ensure_fresh_token` guarda `ml_expires_at` como timestamp numerico, no string
**Linea:** [`wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php:652`](wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php:652)
```php
$opts['ml_expires_at'] = time() + max($exp_in - 60, 300);
```
El `default_options()` lo define como `0` (int), pero `sanitize_options` lo convierte con `intval()`. Esto es consistente. Sin embargo, `rest_ml_oauth_status` hace `date('c', $expires_at)` que funcionara bien con ints.

---

### Django (`integrations/mercadolibre_pull.py`)

#### BUG-6 [MEDIO]: `from_db()` fallback a `from_env()` puede romper silenciosamente
**Linea:** [`integrations/mercadolibre_pull.py:56-59`](integrations/mercadolibre_pull.py:56)
```python
if not base_url:
    return MLPullConfig.from_env()  # ← si env vars no existen, esto lanza MLPullError
```
Si la DB no tiene configuradas las credenciales y tampoco hay env vars, el comando `pull_ml_orders` y las vistas de importaciones fallaran con error. El `importaciones_hub` lo captura, pero `pull_ml_orders` no (se necesita un try/except mas amplio).

#### BUG-7 [MEDIO]: `pull_ml_orders.py` hace doble request por orden
**Linea:** [`ventas/management/commands/pull_ml_orders.py:119-122`](ventas/management/commands/pull_ml_orders.py:119)
Primero llama `pull_orders()` (lista) y luego para CADA orden llama `pull_order_detail()`. Esto es O(n+1) HTTP requests. Si el list endpoint incluyera `raw_json`, seria O(1).

#### BUG-8 [MEDIO]: `import_mercadolibre_order` requiere stock en deposito local
**Linea:** [`ventas/external_import_services.py:510-517`](ventas/external_import_services.py:510)
```python
for item in items_data:
    available = stock_disponible.get(item['modelo_pk'], 0)
    if available < item['cantidad']:
        raise ValueError(f'Stock insuficiente...')
```
Si no hay `ModeloMercadoLibre` vinculado O no hay stock, la importacion falla completamente. Esto no es compatible con un flujo automatizado donde el usuario luego gestiona manualmente. El comando `pull_ml_orders` deberia poder importar aunque no haya stock (creando el Pedido sin items, o con items pendientes).

#### BUG-9 [BAJO]: Uso de `RequestFactory` de Django test client en comando de produccion
**Linea:** [`ventas/management/commands/pull_ml_orders.py:81-84`](ventas/management/commands/pull_ml_orders.py:81)
```python
from django.test.client import RequestFactory
factory = RequestFactory()
request = factory.post("/dummy/pull_ml_orders/")
```
Esto funciona pero es un antipatron. Deberiamos usar `WSGIRequest` o pasar `user` directamente.

#### BUG-10 [BAJO]: Imports no usados en `import_views.py`
**Linea:** [`ventas/import_views.py:22-31`](ventas/import_views.py:22) y [`ventas/import_views.py:38`](ventas/import_views.py:38)
`MercadoLibreConfig`, `MercadoLibreError`, `authorization_url`, `exchange_code_for_tokens`, `ensure_fresh_token`, `get_my_user`, `ml_get_order`, `search_orders`, `MercadoLibreToken`, `secrets`, `timedelta`, `timezone`, `HttpResponseBadRequest` ya no se usan tras el refactor.

---

## Parte 2: Plan de Sincronizacion de Estados (ML ↔ Django via WP)

### Mapeo de Estados ML → Django

| ML Status | Estado Logistico (Django) | Accion |
|-----------|--------------------------|--------|
| `confirmed` | "En Produccion" | El pedido fue confirmado, falta pago |
| `paid` | "En Produccion" | Ya se pago, se puede empezar a producir |
| `ready_to_ship` | "Listo para Enviar" | Produccion terminada, empaquetar |
| `shipped` | "Enviado" | Ya se despacho |
| `delivered` | "Entregado" | Llego a destino |
| `cancelled` | "Cancelado" | Se cancelo en ML |
| `payment_required` | "Pendiente de Pago" | Falta que el comprador pague |

### Arquitectura de Status Sync

```mermaid
sequenceDiagram
    participant D as Django
    participant WP as WordPress Plugin
    participant ML as Mercado Libre API

    Note over WP,ML: Cron WP cada 15 min
    WP->>ML: GET /orders/search (todas)
    ML-->>WP: lista con status actual
    WP->>WP: INSERT nuevas + UPDATE raw_json/status de existentes

    Note over D,WP: Cron Django cada 30 min
    D->>WP: GET /ml/orders/status-updates?since=2026-06-18T00:00:00Z
    WP-->>D: lista de cambios de status
    D->>D: Actualiza estado_logistico en Pedido local
```

### Cambios Necesarios

1. **WP: `ml_sync_orders` debe hacer UPSERT** (no solo INSERT)
   - Si la orden ya existe, hacer `UPDATE raw_json, status WHERE ml_order_id = ?`
   - Guardar `last_status_change` (cuando cambio el status)

2. **WP: Nuevo endpoint `GET /ml/orders/status-updates`**
   - Filtra ordenes ya procesadas (`processed=1`) cuyo status cambio
   - Retorna: `ml_order_id`, `old_status`, `new_status`, `changed_at`

3. **WP: `koux_ml_orders` tabla - nuevo campo `last_status_change`**
   ```sql
   ALTER TABLE koux_ml_orders ADD COLUMN last_status_change DATETIME NULL;
   ```

4. **Django: `PedidoExternoVinculo` necesita tracking de status ML**
   - Nuevo campo: `ml_last_status` (CharField, ultimo status conocido)
   - Nuevo campo: `ml_last_sync_at` (DateTime, cuando se sincronizo)

5. **Django: Comando `sync_ml_statuses`**
   - `python manage.py sync_ml_statuses`
   - Obtiene status updates desde WP
   - Actualiza `estado_logistico` en Pedidos locales

6. **Django: Mapper `ML_STATUS_TO_LOGISTICO`**
   ```python
   ML_STATUS_TO_LOGISTICO = {
       'confirmed': 'En Produccion',
       'paid': 'En Produccion',
       'ready_to_ship': 'Listo para Enviar',
       'shipped': 'Enviado',
       'delivered': 'Entregado',
       'cancelled': 'Cancelado',
   }
   ```

---

## Parte 3: Plan de Reclamos / Claims

### Que expone Mercado Libre

ML API: `GET /orders/{id}/claims` devuelve un array de claims con:
- `id`, `type` (cancel_order, return, exchange, complain), `status` (open, under_review, resolved, closed)
- `date_created`, `last_updated`

### Modelo Propuesto

```python
class MLOrderClaim(models.Model):
    """Reclamo de Mercado Libre vinculado a un Pedido local."""
    pedido = models.ForeignKey(
        Pedido, on_delete=models.CASCADE, related_name='ml_claims',
        verbose_name='Pedido'
    )
    ml_claim_id = models.CharField(max_length=64, db_index=True)
    ml_order_id = models.CharField(max_length=64, db_index=True)
    claim_type = models.CharField(max_length=30)  # cancel_order, return, exchange, complain
    status = models.CharField(max_length=20)  # open, under_review, resolved, closed
    raw_json = models.JSONField(default=dict)
    date_created = models.DateTimeField()
    last_updated = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [('ml_claim_id', 'ml_order_id')]
```

### Flujo de Sincronizacion de Claims

```mermaid
flowchart TD
    WP[WP Cron: ml_sync_orders] -->|fetch /orders/search| ML[ML API]
    ML -->|ordenes| WP
    WP -->|para cada orden con claims| ML2[ML API: GET /orders/ID/claims]
    ML2 -->|claims| WP
    WP -->|guarda en koux_ml_claims| DB_WP[(WP DB)]
    Django[Django: sync_ml_claims] -->|GET /ml/claims| WP
    WP -->|claims JSON| Django
    Django -->|crea/actualiza MLOrderClaim| DB_DJ[(Django DB)]
    Django -->|muestra en UI de Pedido| UI[Detalle de Pedido]
```

### Cambios Necesarios

1. **WP: Nueva tabla `koux_ml_claims`**
   ```sql
   CREATE TABLE koux_ml_claims (
       id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
       ml_claim_id VARCHAR(64) NOT NULL,
       ml_order_id VARCHAR(64) NOT NULL,
       claim_type VARCHAR(30) NOT NULL,
       status VARCHAR(20) NOT NULL DEFAULT 'open',
       raw_json LONGTEXT NOT NULL,
       processed TINYINT(1) NOT NULL DEFAULT 0,
       created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
       UNIQUE KEY uq_ml_claim (ml_claim_id, ml_order_id),
       KEY idx_processed (processed)
   )
   ```

2. **WP: Fetch claims en `ml_sync_orders`**
   - Despues de obtener cada orden, llamar a `GET /orders/{id}/claims`
   - Guardar claims nuevos en `koux_ml_claims`
   - Solo para ordenes que YA fueron procesadas (imported) tiene sentido

3. **WP: Endpoint `GET /ml/claims`**
   - HMAC protegido
   - Retorna claims no procesados

4. **WP: Endpoint `POST /ml/claims/{id}/processed`**

5. **Django: Migracion con modelo `MLOrderClaim`**

6. **Django: Comando `sync_ml_claims`**

7. **Django: Mostrar claims en UI de Pedido**
   - Seccion "Reclamos de Mercado Libre" en el detalle de pedido
   - Badge con tipo y estado del claim
   - Mensajes/alertas si hay claims abiertos

---

## Parte 4: Vinculacion Inteligente para Reducir Intervencion Manual

### Problema Actual

Actualmente, importar un pedido de ML requiere:
1. Tener `ModeloMercadoLibre` vinculado para cada `ml_item_id`
2. Tener stock disponible en deposito local
3. Intervencion manual via "Venta Rapida" prefill

Si falla cualquiera de estos, la importacion automatica no funciona.

### Estrategia de Vinculacion Inteligente

```mermaid
flowchart TD
    CMD[pull_ml_orders command] -->|obtiene orden ML| CHECK{ModeloMercadoLibre vinculado?}
    CHECK -->|SI: todos los items| STOCK{Stock suficiente?}
    CHECK -->|NO: algunos items| PARTIAL[Importacion Parcial]
    CHECK -->|NO: ningun item| MANUAL[Cola de Revision Manual]

    STOCK -->|SI| AUTO[Importacion Automatica Completa]
    STOCK -->|NO| TO_PRODUCE[Crear Pedido + Items pendientes]

    PARTIAL -->|crea Pedido con items vinculados| NOTES[Notas: items no vinculados quedan para revision]
    MANUAL -->|guarda en tabla de revision| REVIEW[Tablero de Revision ML]
    TO_PRODUCE -->|marca items sin stock como 'A producir'| PEDIDO[Pedido creado, items pendientes]

    AUTO -->|Pedido completo| DONE[Listo]
    NOTES -->|Notifica en UI| UI[UI: items faltan vincular]
    REVIEW -->|Admin vincula modelos| LINK[Admin UI: Vincular ML items]
```

### Cambios Necesarios

1. **`import_mercadolibre_order` modificado**:
   - Nuevo parametro: `allow_partial=True`
   - Si `allow_partial=True`, crea el Pedido con los items que SI tienen vinculo y stock
   - Los items sin vinculo van en `notas` del pedido como referencia
   - NO falla si falta stock: crea el pedido en estado "En Produccion" con items pendientes

2. **Nuevo modelo `MLPendingItem`** (o reutilizar `PedidoExternoIgnorado`):
   ```python
   class MLPendingItem(models.Model):
       """Items de ML que no pudieron vincularse automaticamente."""
       ml_order_id = models.CharField(max_length=64)
       ml_item_id = models.CharField(max_length=32)
       ml_item_title = models.CharField(max_length=255)
       quantity = models.IntegerField(default=1)
       unit_price = models.DecimalField(max_digits=16, decimal_places=2)
       resolved = models.BooleanField(default=False)
       created_at = models.DateTimeField(auto_now_add=True)
   ```

3. **UI: Tablero de Revision de Items ML no vinculados**
   - Nueva vista en Django admin: `/ventas/importaciones/mercadolibre/pending-items/`
   - Muestra items ML sin `ModeloMercadoLibre`
   - Permite vincular rapidamente: seleccionar item ML → elegir Modelo → guardar
   - Boton "Reintentar importacion" que re-ejecuta el proceso para ese ml_order_id

4. **Auto-vinculacion por titulo (opcional, baja prioridad)**:
   - Buscar `Modelo` cuyo `nombre` contenga palabras clave del `title` del item ML
   - Si hay match unico, sugerirlo (no aplicarlo automaticamente)
   - Guardar sugerencia en `MLPendingItem.suggested_modelo_id`

5. **Mensajes al Usuario (notificaciones internas)**:
   - Cuando se importa parcialmente: notificacion "Pedido ML #X importado - Y items sin vincular"
   - Cuando hay un reclamo nuevo: notificacion "Reclamo ML en Pedido #Z: tipo=X, estado=open"
   - Cuando cambia el status de ML: notificacion "Pedido #Z cambio a 'shipped' en ML"
   - Usar el sistema de notificaciones existente en [`notificaciones/services.py`](notificaciones/services.py)

---

## Parte 5: Resumen de Cambios Pendientes (Priorizados)

### Prioridad 1: Bugs criticos (arreglar antes de deploy)

| ID | Archivo | Que hacer |
|----|---------|-----------|
| BUG-1 | WP plugin | `ml_sync_orders`: hacer UPDATE en vez de skip cuando la orden ya existe |
| BUG-2 | WP plugin | `rest_ml_orders_list`: usar status de raw_json actualizado |
| BUG-3 | WP plugin | Eliminar referencias a `ml_pull_api_key` separadas |
| BUG-7 | Django | Opcional: incluir `raw_json` en list endpoint para evitar doble request |
| BUG-8 | Django | `import_mercadolibre_order`: soportar `allow_partial=True` sin requerir stock |

### Prioridad 2: Status Sync (nuevo feature)

| ID | Archivo | Que hacer |
|----|---------|-----------|
| SS-1 | WP plugin | `koux_ml_orders.last_status_change` column |
| SS-2 | WP plugin | Endpoint `GET /ml/orders/status-updates` |
| SS-3 | Django | `PedidoExternoVinculo.ml_last_status` + `ml_last_sync_at` fields + migration |
| SS-4 | Django | `ML_STATUS_TO_LOGISTICO` mapper |
| SS-5 | Django | Comando `sync_ml_statuses` o integrar en `pull_ml_orders` |

### Prioridad 3: Claims/Reclamos (nuevo feature)

| ID | Archivo | Que hacer |
|----|---------|-----------|
| CL-1 | WP plugin | Tabla `koux_ml_claims` + fetch en `ml_sync_orders` |
| CL-2 | WP plugin | Endpoints `GET /ml/claims`, `POST /ml/claims/{id}/processed` |
| CL-3 | Django | Modelo `MLOrderClaim` + migracion |
| CL-4 | Django | Comando `sync_ml_claims` |
| CL-5 | Django | UI: Seccion de reclamos en detalle de Pedido |

### Prioridad 4: Vinculacion Inteligente (nuevo feature)

| ID | Archivo | Que hacer |
|----|---------|-----------|
| VI-1 | Django | `import_mercadolibre_order` con `allow_partial=True` |
| VI-2 | Django | Modelo `MLPendingItem` + migracion |
| VI-3 | Django | Vista: Tablero de items ML no vinculados |
| VI-4 | Django | UI: Vincular item ML → Modelo desde el tablero |
| VI-5 | Django | Notificaciones automaticas en eventos ML (import, reclamo, status change) |
