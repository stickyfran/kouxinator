# Roadmap: Integracion Mercado Libre via WordPress

## Bugs Encontrados en Review Final

### BUG-CRIT-1: `audit_crear` con 3er argumento inexistente
**Archivo:** [`ventas/management/commands/sync_ml_statuses.py:191`](ventas/management/commands/sync_ml_statuses.py:191)
```python
audit_crear(request, pedido, cambio=f'Status ML: {old_status} → {new_status}')
```
La funcion `audit_crear(request, obj)` solo acepta 2 parametros. El 3er kwarg `cambio=...` no existe y causara `TypeError` en runtime.
**Fix:** Cambiar por `audit_editar(request, pedido, antes_snapshot)` o simplemente eliminar la linea de auditoria.

### BUG-CRIT-2: WP `dbDelta()` no agrega columnas a tablas existentes
**Archivo:** [`wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php:103-113`](wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php:103)
El `CREATE TABLE IF NOT EXISTS` con la nueva columna `last_status_change` NO la agrega a instalaciones existentes. WordPress `dbDelta()` solo maneja CREATE TABLE, no ALTER TABLE.
**Fix:** Agregar `plugin_activate()` que ejecute manualmente `ALTER TABLE ... ADD COLUMN IF NOT EXISTS last_status_change`.

### BUG-CRIT-3: `create_ml_claims_table()` solo se llama dentro de `create_ml_orders_table()`
**Archivo:** [`wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php:113-116`](wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php:113)
`create_ml_orders_table()` usa `CREATE TABLE IF NOT EXISTS` — si la tabla ya existe, no entra al bloque, entonces `create_ml_claims_table()` nunca se ejecuta en upgrades.
**Fix:** Mover `create_ml_claims_table()` a `plugin_activate()` directamente, no anidarla.

### BUG-MED-1: `import_mercadolibre_order` con `allow_partial=True` crea Pedido sin items
**Archivo:** [`ventas/external_import_services.py:495-496`](ventas/external_import_services.py:495)
Si todos los items fallan (sin vinculo, sin stock), `items_data` queda vacio pero el Pedido se crea igual con 0 items.
**Fix:** Agregar guard `if not items_data: raise ValueError(...)` tambien en modo partial cuando no hay items disponibles.

### BUG-MED-2: `PedidoExternoVinculo` se crea incluso con `allow_partial` sin items
**Archivo:** [`ventas/external_import_services.py:601-606`](ventas/external_import_services.py:601)
El vinculo se crea al final del `transaction.atomic()` incluso si el pedido quedo sin items.
**Fix:** Verificar que al menos un item fue asignado antes de crear el vinculo.

### BUG-MED-3: `sync_ml_claims` usa `timezone.now()` como `date_created`
**Archivo:** [`ventas/management/commands/sync_ml_claims.py:103`](ventas/management/commands/sync_ml_claims.py:103)
```python
'date_created': timezone.now(),
```
Deberia usar la fecha real del claim desde ML, no `now()`. El campo `created_at` del endpoint WP (`$row['created_at']`) tiene la fecha correcta.

### BUG-MED-4: `from_env()` fallback en `MLPullConfig.from_db()` puede fallar en produccion
**Archivo:** [`integrations/mercadolibre_pull.py:56-59`](integrations/mercadolibre_pull.py:56)
```python
if not base_url:
    return MLPullConfig.from_env()
```
Si no hay DB config y no hay env vars, esto lanza `MLPullError` en vez de retornar None o permitir catch. Los comandos no manejan esto bien.

### BUG-LOW-1: WP `ml_sync_orders` no fetch claims de ordenes existentes
**Archivo:** [`wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php`](wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php)
Solo fetchea claims para ordenes NUEVAS (las que se insertan por primera vez). Ordenes existentes que ya estaban en la tabla nunca reciben fetch de claims.
**Fix:** Siempre fetchear claims, sin importar si la orden es nueva o existente.

### BUG-LOW-2: `mercadolibre_pending_items` usa `mercadolibre_pending_items` pero `get_status_display` no existe en el modelo
**Archivo:** [`templates/ventas/pedido_detail.html`](templates/ventas/pedido_detail.html) (claims section)
```django
{{ claim.get_status_display|default:claim.status }}
```
El modelo `MLOrderClaim.status` no tiene `choices`, por lo que `get_status_display` retorna el valor crudo. Funciona pero es misleading.

### BUG-LOW-3: `sync_ml_claims` no actualiza `date_created` desde el JSON del claim
El claim tiene `date_created` en el JSON de ML pero el codigo no lo extrae. Solo usa `timezone.now()`.

---

## Que Falta Implementar / Roadmap

### Fase 1: Arreglar Bugs (Prioridad CRITICA)
Deben arreglarse antes de deploy a produccion:

| ID | Tarea | Esfuerzo |
|----|-------|----------|
| FIX-1 | `sync_ml_statuses.py`: reemplazar `audit_crear` con `audit_editar` | Bajo |
| FIX-2 | WP: agregar `ALTER TABLE` para `last_status_change` en `plugin_activate` | Bajo |
| FIX-3 | WP: sacar `create_ml_claims_table()` del anidamiento en `create_ml_orders_table()` | Bajo |
| FIX-4 | `external_import_services.py`: evitar crear Pedido sin items en modo `allow_partial` | Bajo |
| FIX-5 | `external_import_services.py`: no crear `PedidoExternoVinculo` si no se asignaron items | Bajo |

### Fase 2: Mejoras de Robustez (Prioridad MEDIA)

| ID | Tarea | Esfuerzo |
|----|-------|----------|
| ROB-1 | WP: `ml_sync_orders` fetchear claims siempre (no solo para nuevas) | Bajo |
| ROB-2 | `sync_ml_claims.py`: usar `date_created` del claim JSON de ML en vez de `now()` | Bajo |
| ROB-3 | `mercadolibre_pull.py`: `from_db()` no llamar `from_env()` como fallback — devolver error claro | Bajo |
| ROB-4 | `MLOrderClaim.status`: agregar `choices` para que `get_status_display` funcione | Bajo |
| ROB-5 | `sync_ml_claims`: pasar `raw_json` del claim (guardar el JSON completo, no solo campos sueltos) | Medio |

### Fase 3: Features Faltantes (Prioridad MEDIA)

| ID | Tarea | Esfuerzo |
|----|-------|----------|
| FEAT-1 | **Notificaciones automaticas**: cuando se importa un pedido ML, crear notificacion interna | Medio |
| FEAT-2 | **Notificaciones automaticas**: cuando cambia el status de un pedido ML | Medio |
| FEAT-3 | **Notificaciones automaticas**: cuando se detecta un nuevo reclamo ML | Medio |
| FEAT-4 | **WP: Webhooks de ML**: registrar y recibir notificaciones de ML para sync en tiempo real | Alto |
| FEAT-5 | **Shipping data**: al importar pedido ML con envio, obtener direccion desde `/shipments/{id}` | Medio |
| FEAT-6 | **Actualizar tracking en ML**: cuando se despacha en Django, notificar a ML via WP (POST `/shipments`) | Alto |

### Fase 4: Deploy y Monitoreo (Prioridad ALTA)

| ID | Tarea | Esfuerzo |
|----|-------|----------|
| DEP-1 | Crear app de Mercado Libre y configurar redirect_uri a `koux.com.ar/wp-json/koux-sync/v1/ml/oauth/callback` | Medio |
| DEP-2 | Configurar `ConfiguracionIntegraciones` en Django Admin con credenciales reales | Bajo |
| DEP-3 | Configurar WP plugin con ML App ID + Client Secret | Bajo |
| DEP-4 | Ejecutar migraciones Django: `python manage.py migrate` | Bajo |
| DEP-5 | Probar OAuth flow: conectar WP con ML | Bajo |
| DEP-6 | Probar sync: `python manage.py pull_ml_orders --dry-run` | Bajo |
| DEP-7 | Probar importacion real: `python manage.py pull_ml_orders --limit 5` | Bajo |
| DEP-8 | Configurar cron en Django para `pull_ml_orders`, `sync_ml_statuses`, `sync_ml_claims` (cada 30 min) | Bajo |
| DEP-9 | Monitorear logs de WP (`error_log`) y Django para errores | Continuo |

### Fase 5: Mejoras UX (Prioridad BAJA)

| ID | Tarea | Esfuerzo |
|----|-------|----------|
| UX-1 | Link "Items pendientes" en la pagina de importaciones ML | Bajo |
| UX-2 | Boton "Reintentar importacion" desde tablero de pending items | Medio |
| UX-3 | Badge de "ML Orders pendientes" en el dashboard de importaciones | Bajo |
| UX-4 | Columna "Status ML" en la lista de pedidos ML (mostrar si cambió desde que se sincronizó) | Medio |

---

## Resumen de Archivos con Bugs a Corregir

| Archivo | Bugs |
|---------|------|
| [`ventas/management/commands/sync_ml_statuses.py`](ventas/management/commands/sync_ml_statuses.py) | CRIT-1 |
| [`wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php`](wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php) | CRIT-2, CRIT-3, LOW-1 |
| [`ventas/external_import_services.py`](ventas/external_import_services.py) | MED-1, MED-2 |
| [`ventas/management/commands/sync_ml_claims.py`](ventas/management/commands/sync_ml_claims.py) | MED-3 |
| [`integrations/mercadolibre_pull.py`](integrations/mercadolibre_pull.py) | MED-4 |
| [`ventas/models.py`](ventas/models.py) | LOW-2 |
