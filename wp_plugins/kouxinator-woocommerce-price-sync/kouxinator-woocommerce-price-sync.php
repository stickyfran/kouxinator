<?php
/**
 * Plugin Name: KouXinator WooCommerce Integration
 * Description: Sincronización de precios desde KouXinator + Seguimiento público de pedidos para clientes.
 * Version: 0.2.0
 * Author: KouX
 *
 * Funcionalidades:
 * 1. Recibe pushes de precios desde KouXinator y actualiza productos/variaciones en WooCommerce.
 * 2. Página pública /pedidos/AA{nro} para que los clientes vean el estado de su pedido,
 *    estado de producción, tracking de envío, garantía, etc.
 *
 * Seguridad/handshake (precios):
 * - KouXinator llama al plugin con headers:
 *   X-Koux-ApiKey: <api_key>
 *   X-Koux-Timestamp: <unix seconds>
 *   X-Koux-Signature: <hex hmac_sha256(timestamp + "\n" + body, api_secret)>
 */

if (!defined('ABSPATH')) { exit; }

class Kouxinator_WC_Integration {
    const OPT_GROUP = 'koux_wc_sync';
    const OPT_KEY = 'koux_wc_sync_options';
    const REST_NS = 'koux-sync/v1';

    // ─── Query vars para tracking público ───
    const QV_YEAR = 'koux_order_year';
    const QV_ORDER = 'koux_order_id';

    // ─── Conexión MySQL (lazy, una por request) ───
    private static $mysqli = null;
    private static $mysqli_error = '';

    // ═══════════════════════════════════════════════════════════
    //  INIT & HOOKS
    // ═══════════════════════════════════════════════════════════

    public static function init() {
        // Admin
        add_action('admin_menu', [__CLASS__, 'admin_menu']);
        add_action('admin_init', [__CLASS__, 'register_settings']);
        add_action('admin_post_koux_test_db', [__CLASS__, 'ajax_test_db_connection']);

        // REST API (precios)
        add_action('rest_api_init', [__CLASS__, 'register_rest_routes']);

        // ── Tracking público (muy temprano: parse_request, antes de redirects) ──
        add_action('parse_request', [__CLASS__, 'tracking_redirect'], 0);
    }

    // ═══════════════════════════════════════════════════════════
    //  ADMIN MENU
    // ═══════════════════════════════════════════════════════════

    public static function admin_menu() {
        add_submenu_page(
            'woocommerce',
            'KouXinator Sync',
            'KouXinator Sync',
            'manage_woocommerce',
            'kouxinator-sync',
            [__CLASS__, 'render_page']
        );
    }

    // ═══════════════════════════════════════════════════════════
    //  SETTINGS
    // ═══════════════════════════════════════════════════════════

    public static function register_settings() {
        register_setting(self::OPT_GROUP, self::OPT_KEY, [
            'type' => 'array',
            'sanitize_callback' => [__CLASS__, 'sanitize_options'],
            'default' => self::default_options(),
        ]);
    }

    private static function default_options() {
        return [
            // Price sync
            'api_key'              => '',
            'api_secret'           => '',
            'max_skew_seconds'     => 300,
            // MySQL conexión remota (Django)
            'db_host'              => '',
            'db_port'              => '3306',
            'db_name'              => '',
            'db_user'              => '',
            'db_password'          => '',
            // Garantía
            'garantia_anios'       => 1,
            'garantia_terminos'    => '',
        ];
    }

    public static function sanitize_options($opts) {
        // 🔥 Merge with existing so each tab doesn't wipe the other's fields
        $existing = get_option(self::OPT_KEY, []);
        if (is_array($existing)) {
            $opts = array_merge($existing, $opts);
        }

        $clean = [];
        // Price sync
        $clean['api_key']          = sanitize_text_field(trim($opts['api_key'] ?? ''));
        $clean['api_secret']       = sanitize_text_field(trim($opts['api_secret'] ?? ''));
        $clean['max_skew_seconds'] = intval($opts['max_skew_seconds'] ?? 300);
        if ($clean['max_skew_seconds'] <= 0) $clean['max_skew_seconds'] = 300;

        // MySQL
        $clean['db_host']     = sanitize_text_field(trim($opts['db_host'] ?? ''));
        $clean['db_port']     = intval($opts['db_port'] ?? 3306);
        if ($clean['db_port'] <= 0) $clean['db_port'] = 3306;
        $clean['db_name']     = sanitize_text_field(trim($opts['db_name'] ?? ''));
        $clean['db_user']     = sanitize_text_field(trim($opts['db_user'] ?? ''));
        $clean['db_password'] = $opts['db_password'] ?? '';

        // Garantía
        $clean['garantia_anios']    = max(0, intval($opts['garantia_anios'] ?? 1));
        $clean['garantia_terminos'] = wp_kses_post($opts['garantia_terminos'] ?? '');

        return $clean;
    }

    private static function get_options() {
        $opts = get_option(self::OPT_KEY, []);
        return wp_parse_args($opts, self::default_options());
    }

    private static function admin_notice($type, $msg) {
        printf('<div class="notice notice-%s"><p>%s</p></div>', esc_attr($type), wp_kses_post($msg));
    }

    // ═══════════════════════════════════════════════════════════
    //  HELPERS
    // ═══════════════════════════════════════════════════════════

    private static function hmac_signature($timestamp, $body, $secret) {
        $data = $timestamp . "\n" . $body;
        return hash_hmac('sha256', $data, $secret);
    }

    private static function generate_token($bytes) {
        return bin2hex(random_bytes($bytes));
    }

    // ═══════════════════════════════════════════════════════════
    //  MYSQL CONNECTION (Lazy, singleton per request)
    // ═══════════════════════════════════════════════════════════

    private static function db_connect() {
        if (self::$mysqli !== null) {
            return self::$mysqli;
        }
        $opts = self::get_options();
        if (empty($opts['db_host']) || empty($opts['db_name']) || empty($opts['db_user'])) {
            self::$mysqli_error = 'Faltan datos de conexión a la base de datos.';
            return null;
        }

        $host = $opts['db_host'];
        $port = (int) $opts['db_port'];

        $mysqli = @new mysqli();
        if (defined('MYSQLI_OPT_CONNECT_TIMEOUT')) {
            $mysqli->options(MYSQLI_OPT_CONNECT_TIMEOUT, 5);
        }
        $mysqli->real_connect($host, $opts['db_user'], $opts['db_password'], $opts['db_name'], $port);
        if ($mysqli->connect_error) {
            self::$mysqli_error = 'Error de conexión MySQL: ' . $mysqli->connect_error;
            return null;
        }

        $mysqli->set_charset('utf8mb4');
        self::$mysqli = $mysqli;
        return $mysqli;
    }

    private static function db_query($sql, $types = '', $params = []) {
        $mysqli = self::db_connect();
        if (!$mysqli) return null;

        $stmt = $mysqli->prepare($sql);
        if (!$stmt) {
            self::$mysqli_error = 'Query prepare error: ' . $mysqli->error;
            return null;
        }

        if ($types && $params) {
            $stmt->bind_param($types, ...$params);
        }

        if (!$stmt->execute()) {
            self::$mysqli_error = 'Query execute error: ' . $stmt->error;
            $stmt->close();
            return null;
        }

        $result = $stmt->get_result();
        $stmt->close();
        return $result;
    }

    private static function db_disconnect() {
        if (self::$mysqli) {
            self::$mysqli->close();
            self::$mysqli = null;
        }
        self::$mysqli_error = '';
    }

    public static function test_db_connection() {
        $mysqli = self::db_connect();
        if (!$mysqli) {
            return [false, self::$mysqli_error];
        }
        return [true, 'Conexión exitosa a ' . self::get_options()['db_name'] . '@' . self::get_options()['db_host']];
    }

    public static function ajax_test_db_connection() {
        if (!current_user_can('manage_woocommerce')) {
            wp_send_json_error('No autorizado.');
            return;
        }
        check_admin_referer('koux_test_db_nonce', 'koux_test_db_nonce');

        $host = sanitize_text_field($_POST['db_host'] ?? '');
        $port = intval($_POST['db_port'] ?? 3306);
        $name = sanitize_text_field($_POST['db_name'] ?? '');
        $user = sanitize_text_field($_POST['db_user'] ?? '');
        $pass = $_POST['db_password'] ?? '';

        if (!$host || !$name || !$user) {
            wp_send_json_error('Faltan datos de conexión.');
            return;
        }

        $mysqli = @new mysqli($host, $user, $pass, $name, $port);
        if ($mysqli->connect_error) {
            wp_send_json_error('Error: ' . $mysqli->connect_error);
            return;
        }
        $mysqli->close();
        wp_send_json_success('Conexión exitosa a ' . $name . '@' . $host);
    }

    // ═══════════════════════════════════════════════════════════
    //  REST API – PRICE SYNC
    // ═══════════════════════════════════════════════════════════

    public static function register_rest_routes() {
        register_rest_route(self::REST_NS, '/prices', [
            'methods'             => 'POST',
            'callback'            => [__CLASS__, 'rest_prices'],
            'permission_callback' => '__return_true',
        ]);
    }

    private static function auth_ok($request, $raw_body) {
        $opts = self::get_options();
        $api_key = $opts['api_key'] ?? '';
        $api_secret = $opts['api_secret'] ?? '';
        $max_skew = intval($opts['max_skew_seconds'] ?? 300);
        if (!$api_key || !$api_secret) {
            return new WP_Error('koux_sync_auth', 'Plugin no configurado: generá credenciales en WooCommerce → KouXinator Sync.', ['status' => 500]);
        }

        $hdr_key = $request->get_header('x-koux-apikey');
        $hdr_ts  = $request->get_header('x-koux-timestamp');
        $hdr_sig = $request->get_header('x-koux-signature');
        if (!$hdr_key || !$hdr_ts || !$hdr_sig) {
            return new WP_Error('koux_sync_auth', 'Faltan headers de autenticación.', ['status' => 401]);
        }
        if (!hash_equals($api_key, trim($hdr_key))) {
            return new WP_Error('koux_sync_auth', 'API key inválida.', ['status' => 401]);
        }

        $ts = intval($hdr_ts);
        $now = time();
        if ($ts <= 0 || abs($now - $ts) > $max_skew) {
            return new WP_Error('koux_sync_auth', 'Timestamp fuera de ventana.', ['status' => 401]);
        }

        $expected = self::hmac_signature($ts, $raw_body, $api_secret);
        if (!hash_equals($expected, trim($hdr_sig))) {
            return new WP_Error('koux_sync_auth', 'Firma inválida.', ['status' => 401]);
        }
        return true;
    }

    public static function rest_prices($request) {
        if (!class_exists('WC_Product')) {
            return new WP_Error('koux_sync', 'WooCommerce no está activo.', ['status' => 500]);
        }

        $raw = $request->get_body();
        $auth = self::auth_ok($request, $raw);
        if (is_wp_error($auth)) return $auth;

        $data = json_decode($raw, true);
        if (!is_array($data)) {
            return new WP_Error('koux_sync', 'JSON inválido.', ['status' => 400]);
        }
        $items = $data['items'] ?? [];
        $dry = !empty($data['dry_run']);
        if (!is_array($items) || empty($items)) {
            return new WP_Error('koux_sync', 'Body debe incluir items[].', ['status' => 400]);
        }

        $updated = 0;
        $not_found = [];
        $not_variable = [];
        $missing_sku = [];
        $missing_variation = [];
        $errors = [];

        foreach ($items as $it) {
            $product_id = intval($it['product_id'] ?? 0);
            $sku = trim(strval($it['sku'] ?? ''));
            $price = strval($it['regular_price'] ?? '');
            if ($product_id <= 0 || $price === '') {
                $errors[] = ['item' => $it, 'error' => 'Faltan product_id/regular_price'];
                continue;
            }

            $product = wc_get_product($product_id);
            if (!$product) {
                $not_found[] = $product_id;
                continue;
            }

            $type = $product->get_type();
            if ($type === 'variable') {
                $variation_ids = $product->get_children();
                if ($sku !== '') {
                    $found_var = null;
                    foreach ($variation_ids as $vid) {
                        $v = wc_get_product($vid);
                        if (!$v) continue;
                        $vsku = trim($v->get_sku());
                        if ($vsku === '') continue;
                        if ($vsku === $sku) { $found_var = $v; break; }
                    }
                    if (!$found_var) {
                        $missing_variation[] = ['product_id' => $product_id, 'sku' => $sku];
                        continue;
                    }
                    if (!$dry) {
                        $found_var->set_regular_price($price);
                        $found_var->save();
                        wc_delete_product_transients($product_id);
                    }
                    $updated++;
                } else {
                    if (!$variation_ids) {
                        $missing_variation[] = ['product_id' => $product_id, 'sku' => ''];
                        continue;
                    }
                    if (!$dry) {
                        foreach ($variation_ids as $vid) {
                            $v = wc_get_product($vid);
                            if (!$v) continue;
                            $v->set_regular_price($price);
                            $v->save();
                            $updated++;
                        }
                        wc_delete_product_transients($product_id);
                    } else {
                        $updated += count($variation_ids);
                    }
                }
            } elseif ($type === 'simple') {
                if (!$dry) {
                    $product->set_regular_price($price);
                    $product->save();
                    wc_delete_product_transients($product_id);
                }
                $updated++;
            } else {
                $not_variable[] = ['product_id' => $product_id, 'type' => $type];
            }
        }

        return [
            'ok'                => true,
            'dry_run'           => $dry,
            'updated'           => $updated,
            'not_found'         => array_values(array_unique($not_found)),
            'not_variable'      => $not_variable,
            'missing_sku'       => $missing_sku,
            'missing_variation' => $missing_variation,
            'errors'            => $errors,
        ];
    }

    // ═══════════════════════════════════════════════════════════
    //  TRACKING PÚBLICO – URL DIRECT MATCH
    // ═══════════════════════════════════════════════════════════
    //
    // Interceptamos parse_request (MUY temprano, antes de
    // cualquier redirección canónica de WordPress o plugins).
    // Matcheamos URL directamente contra /pedidos/AA{nro}/

    public static function tracking_redirect($wp) {
        $request_uri = parse_url($_SERVER['REQUEST_URI'], PHP_URL_PATH);
        if (!preg_match('#^/pedidos/(\d{2})(\d+)/?$#', $request_uri, $matches)) {
            return;
        }

        $GLOBALS['koux_tracking_order_id'] = (int) $matches[2];
        $GLOBALS['koux_tracking_year']     = (int) $matches[1];

        // Forzar 200 y evitar caché
        $wp->query_vars = ['pagename' => 'koux-tracking'];
        status_header(200);
        nocache_headers();

        $template = plugin_dir_path(__FILE__) . 'templates/order-tracking.php';
        if (file_exists($template)) {
            require $template;
            exit;
        }
    }

    public static function flush_rewrite() {
        // No-op: usamos parse_request directo, no rewrite rules
    }

    // ═══════════════════════════════════════════════════════════
    //  ORDER RESOLVER – Consulta datos desde Django MySQL
    // ═══════════════════════════════════════════════════════════

    /**
     * Resuelve un pedido WooCommerce a sus datos completos desde Django.
     *
     * @param int $woo_order_id  El ID de la orden en WooCommerce
     * @return array  [ 'found' => bool, 'data' => array, 'error' => string ]
     */
    public static function resolve_order($woo_order_id) {
        $mysqli = self::db_connect();
        if (!$mysqli) {
            return ['found' => false, 'data' => null, 'error' => self::$mysqli_error];
        }

        // ── 1. Buscar PedidoExternoVinculo → Pedido + Estado ──
        $result = self::db_query(
            "SELECT
                pev.pedido_id,
                p.fecha_creacion,
                p.estado_envio,
                p.requiere_envio,
                p.direccion_envio,
                p.localidad_envio,
                p.telefono_envio,
                p.notas,
                p.monto_total,
                p.monto_sena,
                p.moneda_pago,
                p.nombre_comprador,
                ep.nombre AS estado_logistico_nombre,
                ep.color AS estado_logistico_color,
                ep.icono AS estado_logistico_icono
            FROM ventas_pedidoexternovinculo pev
            JOIN ventas_pedido p ON p.id = pev.pedido_id AND p.is_deleted = 0
            LEFT JOIN ventas_estadopedido ep ON ep.id = p.estado_logistico_id
            WHERE pev.source = 'woocommerce'
              AND pev.external_id = ?
            LIMIT 1",
            's',
            [(string) $woo_order_id]
        );

        if (!$result || $result->num_rows === 0) {
            return ['found' => false, 'data' => null, 'error' => ''];
        }

        $row = $result->fetch_assoc();
        $pedido_id = (int) $row['pedido_id'];

        // ── 2. Items (DetallePedido → UnidadFisica → Modelo) ──
        $items_result = self::db_query(
            "SELECT
                d.id,
                d.precio_final_cobrado,
                d.descripcion,
                uf.estado_produccion,
                uf.notas_produccion,
                uf.es_personalizada,
                m.nombre AS modelo_nombre,
                m.talle AS modelo_talle,
                m.color AS modelo_color,
                m.genero AS modelo_genero
            FROM ventas_detallepedido d
            LEFT JOIN produccion_unidadfisica uf ON uf.id = d.unidad_fisica_id AND uf.is_deleted = 0
            LEFT JOIN produccion_modelo m ON m.id = uf.modelo_id
            WHERE d.pedido_id = ?
              AND d.is_deleted = 0",
            'i',
            [$pedido_id]
        );

        $items = [];
        if ($items_result) {
            while ($item = $items_result->fetch_assoc()) {
                $items[] = $item;
            }
        }

        // ── 3. Tracking (MovimientoEnvio) ──
        $tracking_result = self::db_query(
            "SELECT
                me.estado,
                me.tramo,
                me.costo,
                me.numero_seguimiento,
                me.notas,
                me.fecha,
                me.correo_estado,
                me.correo_eventos_json,
                me.correo_consultado_en
            FROM ventas_movimientoenvio me
            WHERE me.pedido_id = ?
            ORDER BY me.fecha ASC",
            'i',
            [$pedido_id]
        );

        $tracking = [];
        if ($tracking_result) {
            while ($t = $tracking_result->fetch_assoc()) {
                $tracking[] = $t;
            }
        }

        // ── 4. Pagos (PagoPedido) ──
        $pagos_result = self::db_query(
            "SELECT
                pp.monto,
                pp.notas,
                pp.fecha,
                mp.nombre AS metodo_pago
            FROM ventas_pagopedido pp
            LEFT JOIN ventas_metodopago mp ON mp.id = pp.metodo_pago_id
            WHERE pp.pedido_id = ?
            ORDER BY pp.fecha ASC",
            'i',
            [$pedido_id]
        );

        $pagos = [];
        if ($pagos_result) {
            while ($p = $pagos_result->fetch_assoc()) {
                $pagos[] = $p;
            }
        }

        // ── 5. Mapear labels de estado de envío ──
        $estado_envio_label = self::estado_envio_label($row['estado_envio']);

        // ── 6. Mapear labels de estado de producción ──
        foreach ($items as &$it) {
            $it['estado_produccion_label'] = self::estado_produccion_label($it['estado_produccion'] ?? '');
            $it['estado_produccion_icon']  = self::estado_produccion_icon($it['estado_produccion'] ?? '');
            $it['estado_produccion_color'] = self::estado_produccion_color($it['estado_produccion'] ?? '');
        }
        unset($it);

        $data = [
            'woo_order_id'            => $woo_order_id,
            'pedido_id'               => $pedido_id,
            'fecha_creacion'          => $row['fecha_creacion'],
            'estado_logistico_nombre'  => $row['estado_logistico_nombre'],
            'estado_logistico_color'   => $row['estado_logistico_color'],
            'estado_logistico_icono'   => $row['estado_logistico_icono'],
            'estado_envio'             => $row['estado_envio'],
            'estado_envio_label'       => $estado_envio_label,
            'requiere_envio'           => (bool) $row['requiere_envio'],
            'direccion_envio'          => $row['direccion_envio'],
            'localidad_envio'          => $row['localidad_envio'],
            'telefono_envio'           => $row['telefono_envio'],
            'notas'                    => $row['notas'],
            'monto_total'              => $row['monto_total'],
            'monto_sena'               => $row['monto_sena'],
            'moneda_pago'              => $row['moneda_pago'],
            'nombre_comprador'         => $row['nombre_comprador'],
            'items'                    => $items,
            'tracking'                 => $tracking,
            'pagos'                    => $pagos,
        ];

        return ['found' => true, 'data' => $data, 'error' => ''];
    }

    /**
     * Resuelve un pedido local de Django a su WooCommerce order ID.
     *
     * @param int $pedido_id  ID local de Django (ventas_pedido.id)
     * @return int|null  WooCommerce order ID, o null si no hay vínculo
     */
    public static function resolve_woo_id_from_pedido($pedido_id) {
        $mysqli = self::db_connect();
        if (!$mysqli) return null;

        $result = self::db_query(
            "SELECT external_id FROM ventas_pedidoexternovinculo
             WHERE pedido_id = ? AND source = 'woocommerce'
             LIMIT 1",
            'i',
            [$pedido_id]
        );

        if ($result && $result->num_rows > 0) {
            $row = $result->fetch_assoc();
            return (int) $row['external_id'];
        }
        return null;
    }

    /**
     * Resuelve un pedido directamente por su ID local de Django
     * (sin necesidad de vínculo WooCommerce).
     * Se usa para pedidos creados manualmente en Django que no fueron importados.
     *
     * @param int $pedido_id  ID local de Django (ventas_pedido.id)
     * @return array  ['found' => bool, 'data' => array|null, 'error' => string]
     */
    public static function resolve_order_by_pedido_direct($pedido_id) {
        $mysqli = self::db_connect();
        if (!$mysqli) {
            return ['found' => false, 'data' => null, 'error' => self::$mysqli_error];
        }

        // ── 1. Pedido + Estado ──
        $result = self::db_query(
            "SELECT
                p.id AS pedido_id,
                p.fecha_creacion,
                p.estado_envio,
                p.requiere_envio,
                p.direccion_envio,
                p.localidad_envio,
                p.telefono_envio,
                p.notas,
                p.monto_total,
                p.monto_sena,
                p.moneda_pago,
                p.nombre_comprador,
                ep.nombre AS estado_logistico_nombre,
                ep.color AS estado_logistico_color,
                ep.icono AS estado_logistico_icono
            FROM ventas_pedido p
            LEFT JOIN ventas_estadopedido ep ON ep.id = p.estado_logistico_id
            WHERE p.id = ? AND p.is_deleted = 0
            LIMIT 1",
            'i',
            [$pedido_id]
        );

        if (!$result || $result->num_rows === 0) {
            return ['found' => false, 'data' => null, 'error' => ''];
        }

        $row = $result->fetch_assoc();

        // ── 2. Items ──
        $items_result = self::db_query(
            "SELECT
                d.id, d.precio_final_cobrado, d.descripcion,
                uf.estado_produccion, uf.notas_produccion, uf.es_personalizada,
                m.nombre AS modelo_nombre, m.talle AS modelo_talle,
                m.color AS modelo_color, m.genero AS modelo_genero
            FROM ventas_detallepedido d
            LEFT JOIN produccion_unidadfisica uf ON uf.id = d.unidad_fisica_id AND uf.is_deleted = 0
            LEFT JOIN produccion_modelo m ON m.id = uf.modelo_id
            WHERE d.pedido_id = ? AND d.is_deleted = 0",
            'i', [$pedido_id]
        );

        $items = [];
        if ($items_result) {
            while ($it = $items_result->fetch_assoc()) { $items[] = $it; }
        }

        // ── 3. Tracking ──
        $tracking_result = self::db_query(
            "SELECT estado, tramo, costo, numero_seguimiento, notas, fecha,
                    correo_estado, correo_eventos_json, correo_consultado_en
             FROM ventas_movimientoenvio
             WHERE pedido_id = ? ORDER BY fecha ASC",
            'i', [$pedido_id]
        );
        $tracking = [];
        if ($tracking_result) {
            while ($t = $tracking_result->fetch_assoc()) { $tracking[] = $t; }
        }

        // ── 4. Pagos ──
        $pagos_result = self::db_query(
            "SELECT pp.monto, pp.notas, pp.fecha, mp.nombre AS metodo_pago
             FROM ventas_pagopedido pp
             LEFT JOIN ventas_metodopago mp ON mp.id = pp.metodo_pago_id
             WHERE pp.pedido_id = ? ORDER BY pp.fecha ASC",
            'i', [$pedido_id]
        );
        $pagos = [];
        if ($pagos_result) {
            while ($p = $pagos_result->fetch_assoc()) { $pagos[] = $p; }
        }

        // Mapear labels
        $estado_envio_label = self::estado_envio_label($row['estado_envio']);
        foreach ($items as &$it) {
            $it['estado_produccion_label'] = self::estado_produccion_label($it['estado_produccion'] ?? '');
            $it['estado_produccion_icon']  = self::estado_produccion_icon($it['estado_produccion'] ?? '');
            $it['estado_produccion_color'] = self::estado_produccion_color($it['estado_produccion'] ?? '');
        }
        unset($it);

        $data = [
            'woo_order_id'            => 0,
            'pedido_id'               => $pedido_id,
            'fecha_creacion'          => $row['fecha_creacion'],
            'estado_logistico_nombre'  => $row['estado_logistico_nombre'],
            'estado_logistico_color'   => $row['estado_logistico_color'],
            'estado_logistico_icono'   => $row['estado_logistico_icono'],
            'estado_envio'             => $row['estado_envio'],
            'estado_envio_label'       => $estado_envio_label,
            'requiere_envio'           => (bool) $row['requiere_envio'],
            'direccion_envio'          => $row['direccion_envio'],
            'localidad_envio'          => $row['localidad_envio'],
            'telefono_envio'           => $row['telefono_envio'],
            'notas'                    => $row['notas'],
            'monto_total'              => $row['monto_total'],
            'monto_sena'               => $row['monto_sena'],
            'moneda_pago'              => $row['moneda_pago'],
            'nombre_comprador'         => $row['nombre_comprador'],
            'items'                    => $items,
            'tracking'                 => $tracking,
            'pagos'                    => $pagos,
        ];

        return ['found' => true, 'data' => $data, 'error' => ''];
    }

    // ─── Labels de estado de envío ───
    private static function estado_envio_label($key) {
        $map = [
            'ENVIAR'            => 'Empaquetar',
            'EN_CAMINO'         => 'En Camino',
            'ENTREGADO'         => 'Entregado',
            'DEVOLUCION'        => 'Devolución',
            'CAMBIO'            => 'Cambio',
            'ENVIO_KOUX'        => 'Envío hacia Koux',
            'RECIBIDO_KOUX'     => 'Recibido en Koux',
            'CAMBIO_ENVIAR'     => 'Enviar Cambio',
            'CAMBIO_EN_CAMINO'  => 'Cambio en Camino',
            'CAMBIO_ENTREGADO'  => 'Cambio Entregado',
        ];
        return $map[$key] ?? $key;
    }

    // ─── Labels de estado de producción ───
    private static function estado_produccion_label($key) {
        $map = [
            'PENDIENTE'      => 'Pendiente de Inicio',
            'CORTE'          => 'En Taller de Corte',
            'CORTE_LISTO'    => 'Corte Listo',
            'CONFECCION'     => 'En Confección',
            'STOCK'          => 'En Stock',
            'VENDIDO'        => 'Vendido / Entregado',
            'PERSONALIZADA'  => 'Personalizada',
        ];
        return $map[$key] ?? ($key ?: '—');
    }

    private static function estado_produccion_icon($key) {
        $map = [
            'PENDIENTE'      => '⏳',
            'CORTE'          => '✂️',
            'CORTE_LISTO'    => '✅',
            'CONFECCION'     => '🪡',
            'STOCK'          => '📦',
            'VENDIDO'        => '🏁',
            'PERSONALIZADA'  => '📐',
        ];
        return $map[$key] ?? '📋';
    }

    private static function estado_produccion_color($key) {
        $map = [
            'PENDIENTE'      => '#6b7280',
            'CORTE'          => '#f59e0b',
            'CORTE_LISTO'    => '#10b981',
            'CONFECCION'     => '#3b82f6',
            'STOCK'          => '#22c55e',
            'VENDIDO'        => '#16a34a',
            'PERSONALIZADA'  => '#8b5cf6',
        ];
        return $map[$key] ?? '#6b7280';
    }

    // ═══════════════════════════════════════════════════════════
    //  GARANTÍA
    // ═══════════════════════════════════════════════════════════

    /**
     * Calcula datos de garantía a partir de la fecha de creación del pedido.
     */
    public static function calcular_garantia($fecha_creacion) {
        $opts = self::get_options();
        $anios = (int) ($opts['garantia_anios'] ?? 1);

        try {
            $fecha_compra = new DateTime($fecha_creacion);
        } catch (\Exception $e) {
            return [
                'fecha_compra'      => '',
                'fecha_vencimiento'  => '',
                'dias_restantes'     => 0,
                'vigente'           => false,
                'duracion_anios'    => $anios,
            ];
        }

        $fecha_vencimiento = (clone $fecha_compra)->modify("+{$anios} years");
        $ahora = new DateTime();
        $vigente = $ahora <= $fecha_vencimiento;
        $dias_restantes = 0;
        if ($vigente) {
            $dias_restantes = (int) $ahora->diff($fecha_vencimiento)->days;
        }

        return [
            'fecha_compra'      => $fecha_compra->format('d/m/Y'),
            'fecha_vencimiento'  => $fecha_vencimiento->format('d/m/Y'),
            'dias_restantes'     => $dias_restantes,
            'vigente'           => $vigente,
            'duracion_anios'    => $anios,
        ];
    }

    // ═══════════════════════════════════════════════════════════
    //  ADMIN PAGE RENDER
    // ═══════════════════════════════════════════════════════════

    public static function render_page() {
        if (!current_user_can('manage_woocommerce')) {
            wp_die('No autorizado.');
        }

        // ── Acción POST: generar nuevas credenciales ──
        if (isset($_POST['koux_generate_creds'])) {
            check_admin_referer('koux_sync_generate', 'koux_sync_nonce');
            $opts = self::get_options();
            $opts['api_key'] = self::generate_token(16);
            $opts['api_secret'] = self::generate_token(32);
            update_option(self::OPT_KEY, $opts);
            self::admin_notice('success', 'Credenciales generadas. Copialas a KouXinator (se muestran abajo).');
        }

        $opts = self::get_options();
        $active_tab = sanitize_text_field($_GET['tab'] ?? 'sync');

        ?>
        <div class="wrap">
            <h1>KouXinator → WooCommerce</h1>

            <nav class="nav-tab-wrapper">
                <a href="?page=kouxinator-sync&tab=sync"
                   class="nav-tab <?php echo $active_tab === 'sync' ? 'nav-tab-active' : ''; ?>">
                   🔄 Sincronización de Precios
                </a>
                <a href="?page=kouxinator-sync&tab=tracking"
                   class="nav-tab <?php echo $active_tab === 'tracking' ? 'nav-tab-active' : ''; ?>">
                   📦 Seguimiento de Pedidos
                </a>
            </nav>

            <?php if ($active_tab === 'sync'): ?>
                <?php self::render_sync_tab($opts); ?>
            <?php else: ?>
                <?php self::render_tracking_tab($opts); ?>
            <?php endif; ?>
        </div>
        <?php
    }

    private static function render_sync_tab($opts) {
        ?>
        <div style="margin-top: 16px;">
            <p>KouXinator envía a este sitio los precios calculados y el plugin actualiza el <strong>regular_price</strong> de productos/variaciones por SKU.</p>

            <h2>Configuración</h2>
            <form method="post" action="options.php">
                <?php settings_fields(self::OPT_GROUP); ?>
                <table class="form-table" role="presentation">
                    <tr>
                        <th scope="row"><label for="api_key">API Key</label></th>
                        <td><input name="<?php echo esc_attr(self::OPT_KEY); ?>[api_key]" id="api_key"
                                   value="<?php echo esc_attr($opts['api_key'] ?? ''); ?>" class="regular-text" /></td>
                    </tr>
                    <tr>
                        <th scope="row"><label for="api_secret">API Secret</label></th>
                        <td>
                            <div style="display:flex;gap:8px;align-items:center;">
                                <input name="<?php echo esc_attr(self::OPT_KEY); ?>[api_secret]" id="api_secret"
                                       type="password" value="<?php echo esc_attr($opts['api_secret'] ?? ''); ?>"
                                       class="regular-text" autocomplete="off" />
                                <button type="button" class="button button-secondary" id="koux-toggle-secret"
                                        onclick="var el=document.getElementById('api_secret');el.type=el.type==='password'?'text':'password';this.textContent=el.type==='password'?'👁️ Mostrar':'🔒 Ocultar';">
                                    👁️ Mostrar
                                </button>
                            </div>
                            <?php if (!empty($opts['api_secret'])): ?>
                            <p class="description">✅ Credenciales configuradas. Copialas desde la tabla de abajo.</p>
                            <?php endif; ?>
                        </td>
                    </tr>
                    <tr>
                        <th scope="row"><label for="max_skew_seconds">Ventana timestamp (seg)</label></th>
                        <td><input name="<?php echo esc_attr(self::OPT_KEY); ?>[max_skew_seconds]" id="max_skew_seconds"
                                   value="<?php echo esc_attr($opts['max_skew_seconds'] ?? 300); ?>" class="small-text" /></td>
                    </tr>
                </table>
                <?php submit_button('Guardar configuración'); ?>
            </form>

            <hr />
            <h2>Credenciales actuales</h2>
            <p>Copiá estos datos en KouXinator (Configuración → Integraciones → WooCommerce):</p>

            <?php if (!empty($opts['api_key'])): ?>
            <table class="widefat striped" style="max-width:650px;">
                <thead><tr><th style="width:140px;">Campo</th><th>Valor</th></tr></thead>
                <tbody>
                    <tr><td><strong>URL / Endpoint</strong></td><td><code><?php echo esc_html(rest_url(self::REST_NS . '/prices')); ?></code></td></tr>
                    <tr><td><strong>API Key</strong></td><td><code><?php echo esc_html($opts['api_key']); ?></code></td></tr>
                    <tr><td><strong>API Secret</strong></td>
                        <td>
                            <code id="koux-secret-display" style="user-select:all;">
                                <?php echo esc_html($opts['api_secret']); ?>
                            </code>
                        </td>
                    </tr>
                </tbody>
            </table>
            <?php else: ?>
            <p>No hay credenciales generadas. Usá el botón de abajo o completá los campos manualmente.</p>
            <?php endif; ?>

            <form method="post" style="margin-top:14px;">
                <?php wp_nonce_field('koux_sync_generate', 'koux_sync_nonce'); ?>
                <?php submit_button('🔄 Generar nuevas credenciales', 'secondary', 'koux_generate_creds'); ?>
                <p class="description">Al generar nuevas, las anteriores dejarán de funcionar. Actualizá KouXinator con las nuevas.</p>
            </form>
        </div>
        <?php
    }

    private static function render_tracking_tab($opts) {
        ?>
        <div style="margin-top: 16px;">
            <p>Página pública donde los clientes pueden consultar el estado de su pedido, producción, envío y garantía.</p>
            <p><strong>URL de ejemplo:</strong> <code><?php echo esc_html(home_url('/pedidos/26130/')); ?></code> (año 2026, orden WooCommerce #130)</p>

            <form method="post" action="options.php">
                <?php settings_fields(self::OPT_GROUP); ?>

                <h2>Conexión a Base de Datos (Django/MySQL)</h2>
                <p>El plugin se conecta directamente a la base de datos MySQL donde corre Django para obtener datos enriquecidos de producción, tracking y garantía.</p>

                <table class="form-table" role="presentation">
                    <tr>
                        <th scope="row"><label for="db_host">MySQL Host</label></th>
                        <td><input name="<?php echo esc_attr(self::OPT_KEY); ?>[db_host]" id="db_host"
                                   value="<?php echo esc_attr($opts['db_host'] ?? ''); ?>" class="regular-text"
                                   placeholder="ej: mysql.koux.com.ar" /></td>
                    </tr>
                    <tr>
                        <th scope="row"><label for="db_port">Puerto</label></th>
                        <td><input name="<?php echo esc_attr(self::OPT_KEY); ?>[db_port]" id="db_port"
                                   value="<?php echo esc_attr($opts['db_port'] ?? '3306'); ?>" class="small-text" /></td>
                    </tr>
                    <tr>
                        <th scope="row"><label for="db_name">Base de Datos</label></th>
                        <td><input name="<?php echo esc_attr(self::OPT_KEY); ?>[db_name]" id="db_name"
                                   value="<?php echo esc_attr($opts['db_name'] ?? ''); ?>" class="regular-text"
                                   placeholder="ej: u195825958_kouxinator" /></td>
                    </tr>
                    <tr>
                        <th scope="row"><label for="db_user">Usuario</label></th>
                        <td><input name="<?php echo esc_attr(self::OPT_KEY); ?>[db_user]" id="db_user"
                                   value="<?php echo esc_attr($opts['db_user'] ?? ''); ?>" class="regular-text" autocomplete="off" /></td>
                    </tr>
                    <tr>
                        <th scope="row"><label for="db_password">Contraseña</label></th>
                        <td><input name="<?php echo esc_attr(self::OPT_KEY); ?>[db_password]" id="db_password"
                                   type="password" value="<?php echo esc_attr($opts['db_password'] ?? ''); ?>" class="regular-text" autocomplete="off" /></td>
                    </tr>
                </table>

                <p>
                    <button type="button" id="koux-test-db-btn" class="button button-secondary">
                        🔌 Probar Conexión MySQL
                    </button>
                    <span id="koux-test-db-result" style="margin-left: 10px; font-weight: 600;"></span>
                </p>

                <hr />

                <h2>Garantía</h2>
                <table class="form-table" role="presentation">
                    <tr>
                        <th scope="row"><label for="garantia_anios">Duración de garantía (años)</label></th>
                        <td><input name="<?php echo esc_attr(self::OPT_KEY); ?>[garantia_anios]" id="garantia_anios"
                                   type="number" min="0" max="10" step="1"
                                   value="<?php echo esc_attr($opts['garantia_anios'] ?? 1); ?>" class="small-text" /></td>
                    </tr>
                    <tr>
                        <th scope="row"><label for="garantia_terminos">Bases y Condiciones de Garantía</label></th>
                        <td>
                            <?php
                            wp_editor(
                                $opts['garantia_terminos'] ?? '',
                                'garantia_terminos',
                                [
                                    'textarea_name' => self::OPT_KEY . '[garantia_terminos]',
                                    'textarea_rows' => 10,
                                    'media_buttons' => false,
                                    'teeny'         => true,
                                ]
                            );
                            ?>
                            <p class="description">Este texto se mostrará en la página de seguimiento cuando el cliente expanda "Ver bases y condiciones".</p>
                        </td>
                    </tr>
                </table>

                <?php submit_button('Guardar configuración de Seguimiento'); ?>
            </form>

            <hr />

            <h2>Cómo compartir el enlace con tus clientes</h2>
            <p>El formato es: <code><?php echo esc_html(home_url('/pedidos/AA')); ?>{número_de_orden}</code></p>
            <p>Donde <strong>AA</strong> son los últimos 2 dígitos del año (ej: 26 para 2026) y <strong>{número_de_orden}</strong> es el ID de la orden en WooCommerce.</p>
            <p>Ejemplos:</p>
            <ul style="list-style: disc; padding-left: 20px;">
                <li>Orden #130 del 2026 → <a href="<?php echo esc_attr(home_url('/pedidos/26130/')); ?>" target="_blank"><?php echo esc_html(home_url('/pedidos/26130/')); ?></a></li>
                <li>Orden #487 del 2025 → <a href="<?php echo esc_attr(home_url('/pedidos/25487/')); ?>" target="_blank"><?php echo esc_html(home_url('/pedidos/25487/')); ?></a></li>
            </ul>
            <p><em>Nota: El año se usa como prefijo opcional para organización visual. El plugin usa principalmente el número de orden.</em></p>
        </div>
        <script>
        (function() {
            var btn = document.getElementById('koux-test-db-btn');
            var res = document.getElementById('koux-test-db-result');
            if (!btn || !res) return;
            btn.addEventListener('click', function() {
                res.textContent = '⏳ Probando...';
                res.style.color = '#6b7280';
                var formData = new FormData();
                formData.append('action', 'koux_test_db');
                formData.append('koux_test_db_nonce', '<?php echo wp_create_nonce("koux_test_db_nonce"); ?>');
                formData.append('db_host', document.getElementById('db_host').value);
                formData.append('db_port', document.getElementById('db_port').value);
                formData.append('db_name', document.getElementById('db_name').value);
                formData.append('db_user', document.getElementById('db_user').value);
                formData.append('db_password', document.getElementById('db_password').value);

                fetch('<?php echo esc_js(admin_url("admin-post.php")); ?>', {
                    method: 'POST',
                    body: formData
                })
                .then(function(r) { return r.json(); })
                .then(function(j) {
                    if (j.success) {
                        res.textContent = '✅ ' + j.data;
                        res.style.color = '#16a34a';
                    } else {
                        res.textContent = '❌ ' + j.data;
                        res.style.color = '#dc2626';
                    }
                })
                .catch(function() {
                    res.textContent = '❌ Error de red al probar conexión.';
                    res.style.color = '#dc2626';
                });
            });
        })();
        </script>
        <?php
    }
}

Kouxinator_WC_Integration::init();
