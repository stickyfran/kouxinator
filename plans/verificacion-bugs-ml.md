# Plan de Verificación: Bugs de Mercado Libre — Análisis Integral

> **Fecha:** 19/06/2026
> **Contexto:** Verificación de los bugs listados en `plans/analisis-integral-sugerencias.md` (Prioridad 1) y `plans/mercadolibre-roadmap-bugs.md`.
> **Resultado:** ✅ Todos los bugs ya están corregidos en el código actual.

---

## Resumen

Se revisaron exhaustivamente los 11 bugs documentados. **El 100% ya fue resuelto en el código fuente.** Los documentos de plan están desactualizados respecto al estado real del repositorio.

---

## Verificación Detallada: Cada Bug y su Fix

### 🔴 Bugs Críticos (FIX-1 a FIX-5 + FIX-WP1 a FIX-WP3)

| ID | Archivo | Bug Original | Fix Verificado | Línea |
|----|---------|-------------|----------------|-------|
| **FIX-1** | [`ventas/management/commands/sync_ml_statuses.py`](ventas/management/commands/sync_ml_statuses.py) | `audit_crear(request, pedido, cambio=...)` → `TypeError` (3er arg no existe) | Ahora usa `audit_editar(request, pedido, antes)` con snapshot previo | L192 |
| **FIX-2** | [`wp_plugins/.../koux-flexible-woocommerce-price-sync.php`](wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php) | `dbDelta()` no agrega `last_status_change` | `ensure_last_status_change_column()` con `ALTER TABLE` explícito, llamado desde `plugin_activate()` | L73, L82-96 |
| **FIX-3** | [`wp_plugins/.../koux-flexible-woocommerce-price-sync.php`](wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php) | `create_ml_claims_table()` anidada en `create_ml_orders_table()` | Llamada independiente en `plugin_activate()` | L71-72 |
| **FIX-4** | [`ventas/external_import_services.py`](ventas/external_import_services.py) | `allow_partial=True` crea Pedido sin items | `ValueError` explícito cuando `items_data` queda vacío | L499-502 |
| **FIX-5** | [`ventas/external_import_services.py`](ventas/external_import_services.py) | `PedidoExternoVinculo` creado sin items asignados | Verifica `pedido.items.exists()`, borra pedido huérfano si no hay items | L630-636 |
| **FIX-WP1** | [`wp_plugins/.../koux-flexible-woocommerce-price-sync.php`](wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php) | `ml_sync_orders` solo inserta, nunca actualiza | Actualiza `raw_json`, `status` y `last_status_change` en órdenes existentes | L982-1002 |
| **FIX-WP2** | [`wp_plugins/.../koux-flexible-woocommerce-price-sync.php`](wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php) | `rest_ml_orders_list` no incluye `raw_json` | Incluye `raw_json` completo en la respuesta | L1079 |
| **FIX-WP3** | [`wp_plugins/.../koux-flexible-woocommerce-price-sync.php`](wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php) | Claims solo para órdenes nuevas | `ml_get_order_claims()` se llama para TODAS las órdenes (antes del if/else de INSERT vs UPDATE) | L970-974 |

### 🟡 Bugs Medios/Bajos (BUG-MED-3, BUG-MED-4, BUG-LOW-2)

| ID | Archivo | Bug Original | Fix Verificado | Línea |
|----|---------|-------------|----------------|-------|
| **BUG-MED-3** | [`ventas/management/commands/sync_ml_claims.py`](ventas/management/commands/sync_ml_claims.py) | `date_created = timezone.now()` en vez de fecha real | Extrae `date_created_raw` del claim, parsea con `dateutil.parser`, fallback a `now()` solo si falla | L108-116 |
| **BUG-MED-4** | [`integrations/mercadolibre_pull.py`](integrations/mercadolibre_pull.py) | `from_db()` llamaba `from_env()` como fallback, podía lanzar error inesperado | `from_db()` lanza `MLPullError` con mensaje claro, sin fallback a `from_env()` | L56-66 |
| **BUG-LOW-2** | [`ventas/models.py`](ventas/models.py) + [`ventas/migrations/0040_ml_claim_status_choices.py`](ventas/migrations/0040_ml_claim_status_choices.py) | `MLOrderClaim.status` sin `choices`, `get_status_display` no funcionaba | Migration 0040 agrega choices (open/under_review/resolved/closed) al modelo | L691-701 (modelo) |

---

## Mejoras Adicionales Detectadas (No Estaban en los Planes Originales)

El código actual va más allá de simplemente corregir los bugs; incluye mejoras significativas:

| Feature | Archivo | Descripción |
|---------|---------|-------------|
| Notificaciones automáticas | [`sync_ml_statuses.py`](ventas/management/commands/sync_ml_statuses.py) | Crea `Notificacion` cuando cambia el status de un pedido ML | L194-207 |
| Notificaciones de reclamos | [`sync_ml_claims.py`](ventas/management/commands/sync_ml_claims.py) | Crea `Notificacion` tipo ALERTA para nuevos reclamos ML | L131-151 |
| Notificaciones de importación | [`pull_ml_orders.py`](ventas/management/commands/pull_ml_orders.py) | Crea `Notificacion` cuando se importa un nuevo pedido ML | L160-178 |
| Pending items | [`sync_ml_claims.py`](ventas/management/commands/sync_ml_claims.py) | `MLPendingItem` guarda items sin vínculo para revisión posterior + `allow_partial` | L473-485 (external_import_services) |
| raw_json en list endpoint | WP plugin [`koux-flexible-woocommerce-price-sync.php`](wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php) | `rest_ml_orders_list` ya incluye `raw_json`, eliminando el doble HTTP request | L1079 |
| update_or_create en claims | [`sync_ml_claims.py`](ventas/management/commands/sync_ml_claims.py) | `MLOrderClaim.objects.update_or_create()` evita duplicados | L119-129 |

---

## ⚠️ Trabajo Restante (No es código, es operaciones)

Estas tareas son de despliegue/configuración, no de código:

### 1. Aplicar migraciones en producción

La migración [`ventas/migrations/0040_ml_claim_status_choices.py`](ventas/migrations/0040_ml_claim_status_choices.py) debe ejecutarse en Hostinger si no se ha aplicado aún:

```bash
python manage.py migrate ventas
```

### 2. Configurar cron jobs

Los comandos deben ejecutarse periódicamente en producción:

```bash
# Cada 30 min: pull de órdenes ML nuevas
*/30 * * * * cd /path/to/koux_flexible && python manage.py pull_ml_orders --limit 50

# Cada 30 min: sincronizar cambios de status
*/30 * * * * cd /path/to/koux_flexible && python manage.py sync_ml_statuses

# Cada 30 min: sincronizar reclamos
*/30 * * * * cd /path/to/koux_flexible && python manage.py sync_ml_claims

# Diario: backup de DB
0 2 * * * cd /path/to/koux_flexible && python backup_db.py
```

### 3. Verificar DEBUG=False

Confirmar que `DEBUG=False` en el `.env` de Hostinger y que `ALLOWED_HOSTS` incluya el dominio real.

---

## Conclusión

**No se requiere trabajo de desarrollo para corregir los bugs listeados en `plans/analisis-integral-sugerencias.md`.** Todos fueron resueltos. Las únicas tareas pendientes son operativas: aplicar migraciones, configurar cron jobs, y verificar settings de producción.
