# Uruguay Snapshots — Versionado y Rollback

## Resumen

Agregar copias de seguridad automáticas al módulo Uruguay (`koux-flexible-sync`), permitiendo ver el historial de cambios desde cualquier fecha y hacer rollback a un snapshot anterior. Se implementa como una interfaz alterna en `/uruguayadmin/` que **no modifica** la interfaz original en `/uruguay/`.

---

## Arquitectura Actual

```
/usuario/ (PWA mobile-first)
├── PIN gate (2003)
├── Lista de modelos agrupados por nombre + talles
├── Vender / Cambiar / Editar desde la UI
├── Timeline de movimientos (historial)
└── Tablas MySQL: koux_uruguay_modelos + koux_uruguay_movimientos
```

**Operaciones que mutan datos** (todas vía AJAX en [`class-uruguay.php`](wp_plugins/koux-flexible-woocommerce-price-sync/includes/class-uruguay.php)):
1. [`save_modelo`](wp_plugins/koux-flexible-woocommerce-price-sync/includes/class-uruguay.php:144) — crear/editar modelo + registrar INCORPORACION
2. [`vender`](wp_plugins/koux-flexible-woocommerce-price-sync/includes/class-uruguay.php:231) — decrementar stock + registrar VENTA
3. [`cambiar`](wp_plugins/koux-flexible-woocommerce-price-sync/includes/class-uruguay.php:277) — devolver original a stock, descontar reemplazo + registrar CAMBIO
4. [`delete_modelo`](wp_plugins/koux-flexible-woocommerce-price-sync/includes/class-uruguay.php:391) — eliminar modelo
5. [`update_notas`](wp_plugins/koux-flexible-woocommerce-price-sync/includes/class-uruguay.php:423) — editar notas de un movimiento

**Routing** (en [`koux-flexible-woocommerce-price-sync.php`](wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php:2766)):
- `parse_request` hook detecta `^/uruguay/?$` → setea `$GLOBALS['koux_uruguay_active'] = true`
- `template_include` hook devuelve `templates/uruguay.php`

---

## Diseño de la Solución

```mermaid
flowchart TD
    A[Usuario en /uruguay/] -->|save_modelo, vender, cambiar, delete_modelo, update_notas| B[class-uruguay.php AJAX handler]
    B --> C[Mutación en DB]
    C --> D[tomar_snapshot - snapshotea ambas tablas]
    D --> E[koux_uruguay_snapshots]

    F[Admin en /uruguayadmin/] -->|GET /uruguayadmin/| G[uruguay-admin.php template]
    G --> H[Ver timeline de snapshots]
    H --> I[Ver diff entre snapshots]
    H --> J[Rollback a snapshot seleccionado]
    J --> K[Pre-rollback: snapshot del estado actual]
    K --> L[Restaurar ambas tablas desde snapshot]
    L --> M[Registrar movimiento ROLLBACK en movimientos]
```

### Tabla Nueva: `koux_uruguay_snapshots`

```sql
CREATE TABLE wp_koux_uruguay_snapshots (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    trigger_action VARCHAR(50) NOT NULL COMMENT 'save_modelo|vender|cambiar|delete_modelo|update_notas',
    trigger_modelo_id INT UNSIGNED NULL COMMENT 'modelo afectado (si aplica)',
    trigger_movimiento_id INT UNSIGNED NULL COMMENT 'movimiento afectado (si aplica)',
    modelos_json LONGTEXT NOT NULL COMMENT 'JSON completo de koux_uruguay_modelos al momento del snapshot',
    movimientos_json LONGTEXT NOT NULL COMMENT 'JSON completo de koux_uruguay_movimientos al momento del snapshot',
    modelos_count INT UNSIGNED NOT NULL DEFAULT 0,
    movimientos_count INT UNSIGNED NOT NULL DEFAULT 0,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_created (created_at),
    INDEX idx_action (trigger_action),
    INDEX idx_modelo (trigger_modelo_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
```

**Diseño intencional:** Se guarda el JSON completo en vez de referencias FK porque:
- Es inmutable (no se rompe si se borran modelos)
- Facilita el diff entre snapshots
- Permite rollback directo sin depender del estado actual
- Para tablas de ~pocos cientos de registros, el overhead es mínimo

### Modificación: ENUM `movimientos.tipo`

Agregar `'ROLLBACK'` al ENUM existente:
```sql
ALTER TABLE wp_koux_uruguay_movimientos 
MODIFY COLUMN tipo ENUM('INCORPORACION','VENTA','CAMBIO','ROLLBACK') NOT NULL;
```

Esto se hace en `create_tables()` y también como migración en `plugin_activate()`.

---

## Cambios en Archivos

### 1. [`class-uruguay.php`](wp_plugins/koux-flexible-woocommerce-price-sync/includes/class-uruguay.php) — Backend

#### Nuevas constantes
```php
const SNAPSHOTS_TABLE = 'koux_uruguay_snapshots';
```

#### Nuevo método: `tomar_snapshot()`
```php
/**
 * Toma un snapshot completo de ambas tablas.
 * Se llama DESPUÉS de cada mutación exitosa.
 */
public static function tomar_snapshot(string $trigger_action, ?int $modelo_id = null, ?int $movimiento_id = null): int {
    global $wpdb;
    $table_mod = $wpdb->prefix . self::MODELOS_TABLE;
    $table_mov = $wpdb->prefix . self::MOVIMIENTOS_TABLE;
    $table_snap = $wpdb->prefix . self::SNAPSHOTS_TABLE;

    $modelos = $wpdb->get_results("SELECT * FROM {$table_mod} ORDER BY id", ARRAY_A);
    $movimientos = $wpdb->get_results("SELECT * FROM {$table_mov} ORDER BY id", ARRAY_A);

    $wpdb->insert($table_snap, [
        'trigger_action'       => $trigger_action,
        'trigger_modelo_id'    => $modelo_id,
        'trigger_movimiento_id' => $movimiento_id,
        'modelos_json'         => wp_json_encode($modelos ?: []),
        'movimientos_json'     => wp_json_encode($movimientos ?: []),
        'modelos_count'        => count($modelos ?: []),
        'movimientos_count'    => count($movimientos ?: []),
    ], ['%s', '%d', '%d', '%s', '%s', '%d', '%d']);

    return $wpdb->insert_id;
}
```

#### Puntos de inserción en cada mutación
Agregar `self::tomar_snapshot(...)` al final de cada método (después de que la operación fue exitosa, antes de `wp_send_json_success`):

| Método | `trigger_action` | `modelo_id` | `movimiento_id` |
|--------|-----------------|-------------|-----------------|
| `ajax_save_modelo` (línea ~207/223) | `'save_modelo'` | `$dup_id` o `$new_id` | `null` |
| `ajax_vender` (línea ~265) | `'vender'` | `$modelo_id` | `$mov_id` |
| `ajax_cambiar` (línea ~340) | `'cambiar'` | `$reemplazo_modelo_id` | `$wpdb->insert_id` |
| `ajax_delete_modelo` (línea ~401) | `'delete_modelo'` | `$id` | `null` |
| `ajax_update_notas` (línea ~444) | `'update_notas'` | `null` | `$id` |

#### Nuevos métodos AJAX para el admin

```php
// GET snapshots list (paginated)
public static function ajax_get_snapshots() { ... }

// GET single snapshot detail (devuelve los JSON parseados)
public static function ajax_get_snapshot_detail() { ... }

// POST restore from snapshot
public static function ajax_rollback_to_snapshot() { ... }
```

Registrar los hooks en `init()`:
```php
$admin_actions = ['get_snapshots', 'get_snapshot_detail', 'rollback_to_snapshot'];
foreach ($admin_actions as $a) {
    add_action('wp_ajax_koux_uruguay_' . $a, [__CLASS__, 'ajax_' . $a]);
}
```

**Nota:** Estos son solo `wp_ajax_*` (no `nopriv`) porque son para admin.

#### Método `rollback_to_snapshot()` (detalle)

```php
public static function ajax_rollback_to_snapshot() {
    // 1. Verificar PIN
    if (!self::verify_pin()) { wp_send_json_error(['error' => 'No autorizado'], 403); }

    global $wpdb;
    $snap_id = absint($_POST['snapshot_id'] ?? 0);
    // 2. Obtener snapshot
    $snap = $wpdb->get_row($wpdb->prepare(
        "SELECT * FROM {$wpdb->prefix}koux_uruguay_snapshots WHERE id = %d", $snap_id
    ), ARRAY_A);
    if (!$snap) { wp_send_json_error(['error' => 'Snapshot no encontrado']); }

    // 3. Tomar snapshot PRE-rollback (safety net)
    $pre_snap_id = self::tomar_snapshot('pre_rollback', null, null);

    // 4. Restaurar modelos
    $modelos = json_decode($snap['modelos_json'], true);
    $wpdb->query("DELETE FROM {$wpdb->prefix}koux_uruguay_modelos");
    foreach ($modelos as $m) {
        $wpdb->insert("{$wpdb->prefix}koux_uruguay_modelos", [
            'id' => $m['id'], 'nombre' => $m['nombre'],
            'talle' => $m['talle'], 'cantidad' => $m['cantidad'],
            'created_at' => $m['created_at'], 'updated_at' => $m['updated_at'],
        ], ['%d','%s','%s','%d','%s','%s']);
    }

    // 5. Restaurar movimientos
    $movimientos = json_decode($snap['movimientos_json'], true);
    $wpdb->query("DELETE FROM {$wpdb->prefix}koux_uruguay_movimientos");
    foreach ($movimientos as $mv) {
        $wpdb->insert("{$wpdb->prefix}koux_uruguay_movimientos", [
            'id' => $mv['id'], 'modelo_id' => $mv['modelo_id'],
            'tipo' => $mv['tipo'], 'cantidad' => $mv['cantidad'],
            'modelo_relacionado_id' => $mv['modelo_relacionado_id'] ?? null,
            'fecha' => $mv['fecha'], 'notas' => $mv['notas'] ?? null,
        ], ['%d','%d','%s','%d','%d','%s','%s']);
    }

    // 6. Registrar movimiento ROLLBACK
    self::registrar_movimiento(0, 'ROLLBACK', 0, null,
        sprintf('Rollback al snapshot #%d (%s). Pre-rollback snapshot: #%d',
            $snap_id, $snap['created_at'], $pre_snap_id)
    );

    wp_send_json_success(['ok' => true, 'pre_snapshot_id' => $pre_snap_id]);
}
```

---

### 2. [`koux-flexible-woocommerce-price-sync.php`](wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php) — Plugin principal

#### Registrar ruta `/uruguayadmin/`

Agregar hooks en `init()` (cerca de línea 160-163 donde ya están los de `/uruguay/`):

```php
// ── Uruguay Admin module (snapshot timeline + rollback) ──
add_action('parse_request', [__CLASS__, 'uruguay_admin_redirect'], 3);
add_filter('template_include', [__CLASS__, 'uruguay_admin_template'], 101);
```

```php
public static function uruguay_admin_redirect($wp) {
    $request_uri = parse_url($_SERVER['REQUEST_URI'], PHP_URL_PATH);
    if (!preg_match('#^/uruguayadmin/?$#', $request_uri)) {
        return;
    }
    $GLOBALS['koux_uruguay_admin_active'] = true;
    $wp->query_vars = ['pagename' => 'koux-uruguay-admin'];
    $wp->query_vars['post_type'] = 'page';
    status_header(200);
    nocache_headers();
}

public static function uruguay_admin_template($template) {
    if (!empty($GLOBALS['koux_uruguay_admin_active'])) {
        $tpl = plugin_dir_path(__FILE__) . 'templates/uruguay-admin.php';
        if (file_exists($tpl)) return $tpl;
    }
    return $template;
}
```

#### Actualizar `create_tables()` en `class-uruguay.php`

Agregar la tabla `koux_uruguay_snapshots` y el ALTER para el ENUM.

#### Actualizar `render_uruguay_tab()` en el plugin principal

Agregar un enlace prominente al nuevo admin:

```php
<p>
    <a href="<?php echo esc_url(home_url('/uruguayadmin/')); ?>" 
       class="button button-primary" target="_blank">
       🕒 Historial de cambios y Rollback
    </a>
</p>
```

---

### 3. [`templates/uruguay-admin.php`](wp_plugins/koux-flexible-woocommerce-price-sync/templates/uruguay-admin.php) — Nueva Template

Template desktop-oriented (no mobile-first como `/uruguay/`), diseñada para usarse desde una computadora.

#### Estructura

```
/uruguayadmin/
├── PIN gate (mismo PIN 2003, misma cookie que /uruguay/)
├── Header: "🧥 Uruguay Admin — Timeline de Cambios"
├── Filtros: por fecha (rango), por acción (save_modelo, vender, etc.)
├── Timeline de snapshots (vertical, descendente por fecha)
│   ├── Cada entrada muestra:
│   │   ├── Fecha y hora
│   │   ├── Acción que disparó el snapshot
│   │   ├── Modelo afectado (si aplica)
│   │   ├── Cantidad de modelos/movimientos en ese momento
│   │   ├── Botón "🔍 Ver detalle" → expande diff
│   │   └── Botón "⏪ Rollback" → confirmación → ejecuta
│   └── Paginación (cargar más)
└── Modal de confirmación de rollback
```

#### Funcionalidades clave

1. **PIN gate**: Reutiliza la cookie `koux_uruguay_pin` — si ya entraste a `/uruguay/`, no pide PIN de nuevo.

2. **Timeline**: Lista todos los snapshots con `created_at DESC`. Cada uno muestra:
   - Timestamp (formato AR: `DD/MM/AA HH:MM`)
   - Badge de acción (`save_modelo` verde, `vender` rojo, `cambiar` naranja, `delete_modelo` gris, `update_notas` azul, `ROLLBACK` violeta)
   - Modelo involucrado (nombre + talle si existe)
   - Counts: `📦 45 modelos | 📋 230 movimientos`

3. **Diff viewer**: Al hacer clic en "Ver detalle":
   - Compara el snapshot seleccionado con el anterior
   - Muestra en una tabla side-by-side:
     - Modelos agregados/eliminados/modificados (cambios en cantidad)
     - Movimientos nuevos desde el snapshot anterior

4. **Rollback**:
   - Click en "⏪ Rollback" → modal de confirmación
   - "⚠️ Esto restaurará modelos y movimientos al estado del snapshot del DD/MM/AA HH:MM. Se creará un snapshot del estado actual antes de restaurar. ¿Continuar?"
   - Si confirma → ejecuta `rollback_to_snapshot` AJAX
   - Toast de éxito → recarga la timeline

#### Diseño visual

- Fondo oscuro (`#0f0f0f`) consistente con `/uruguay/`
- Layout desktop: max-width 900px, centrado
- Timeline vertical con línea izquierda (similar al historial actual pero más espacioso)
- Tablas de diff con colores: verde para agregado, rojo para eliminado, amarillo para modificado

---

## Flujo Completo

```mermaid
sequenceDiagram
    participant U as Usuario /uruguay/
    participant AJAX as class-uruguay.php
    participant DB as MySQL
    participant SNAP as koux_uruguay_snapshots
    participant ADMIN as Admin /uruguayadmin/

    U->>AJAX: vender(modelo_id=5)
    AJAX->>DB: UPDATE cantidad - 1
    AJAX->>DB: INSERT movimiento VENTA
    AJAX->>DB: SELECT * FROM modelos
    AJAX->>DB: SELECT * FROM movimientos
    AJAX->>SNAP: INSERT snapshot (trigger=vender, modelo=5)
    AJAX-->>U: success (nueva_cantidad=3)

    ADMIN->>AJAX: get_snapshots()
    AJAX->>SNAP: SELECT * ORDER BY created_at DESC LIMIT 30
    SNAP-->>AJAX: [snapshot1, snapshot2, ...]
    AJAX-->>ADMIN: JSON array

    ADMIN->>AJAX: rollback_to_snapshot(snapshot_id=42)
    AJAX->>SNAP: INSERT pre-rollback snapshot
    AJAX->>DB: DELETE FROM modelos
    AJAX->>DB: INSERT modelos FROM snapshot#42
    AJAX->>DB: DELETE FROM movimientos
    AJAX->>DB: INSERT movimientos FROM snapshot#42
    AJAX->>DB: INSERT movimiento ROLLBACK
    AJAX-->>ADMIN: success
```

---

## Resumen de Archivos a Modificar/Crear

| Archivo | Acción | Cambios |
|---------|--------|---------|
| [`class-uruguay.php`](wp_plugins/koux-flexible-woocommerce-price-sync/includes/class-uruguay.php) | **Modificar** | Agregar `SNAPSHOTS_TABLE`, `tomar_snapshot()`, hooks en cada mutación, 3 nuevos AJAX handlers, actualizar `create_tables()` |
| [`koux-flexible-woocommerce-price-sync.php`](wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php) | **Modificar** | Agregar `uruguay_admin_redirect()`, `uruguay_admin_template()`, actualizar `render_uruguay_tab()` con link |
| [`templates/uruguay-admin.php`](wp_plugins/koux-flexible-woocommerce-price-sync/templates/uruguay-admin.php) | **Crear** | Template completa del admin de snapshots |
| [`plans/uruguay-snapshots.md`](plans/uruguay-snapshots.md) | **Crear** | Este documento |

---

## Consideraciones

1. **Privacidad**: `/uruguayadmin/` usa el mismo PIN (2003) y cookie que `/uruguay/`. No requiere login de WordPress.

2. **Rendimiento**: Cada snapshot copia ambas tablas enteras como JSON. Para ~500 modelos y ~5000 movimientos, cada snapshot pesa ~200-500 KB. Con uso moderado (docenas de operaciones/día), el crecimiento es manejable. Se podría agregar un cleanup automático de snapshots > 90 días en el futuro.

3. **Integridad**: El rollback es atómico a nivel de aplicación (no de DB). Si falla a mitad del rollback, el pre-rollback snapshot permite recuperar. Para atomicidad real se podría usar `START TRANSACTION` / `COMMIT`.

4. **No se toca `/uruguay/`**: La PWA original no se modifica. Solo se agrega el hook `tomar_snapshot()` al final de cada mutación existente, que es transparente para el usuario.

5. **El movimiento ROLLBACK** usa `modelo_id=0` ya que no está asociado a un modelo específico sino al snapshot completo.
