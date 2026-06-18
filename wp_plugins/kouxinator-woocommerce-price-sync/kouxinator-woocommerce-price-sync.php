<?php
/**
 * Plugin Name: KouXinator WooCommerce Integration
 * Description: Sincronización de precios + Mercado Libre (proxy) + Seguimiento público de pedidos.
 * Version: 0.3.0
 * Author: KouX
 *
 * Funcionalidades:
 * 1. Recibe pushes de precios desde KouXinator y actualiza productos/variaciones en WooCommerce.
 * 2. Integración con Mercado Libre (OAuth, fetch de órdenes) → expone REST para Django.
 * 3. Página pública /pedidos/AA{nro} para que los clientes vean el estado de su pedido,
 *    estado de producción, tracking de envío, garantía, etc.
 *
 * Seguridad/handshake (precios y ML pull):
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

    // ─── Mercado Libre API endpoints ───
    const ML_AUTH_URL = 'https://auth.mercadolibre.com.ar/authorization';
    const ML_TOKEN_URL = 'https://api.mercadolibre.com/oauth/token';
    const ML_API = 'https://api.mercadolibre.com';

    // ═══════════════════════════════════════════════════════════
    //  INIT & HOOKS
    // ═══════════════════════════════════════════════════════════

    public static function init() {
        // Activation / deactivation
        register_activation_hook(__FILE__, [__CLASS__, 'plugin_activate']);
        register_deactivation_hook(__FILE__, [__CLASS__, 'plugin_deactivate']);

        // Admin
        add_action('admin_menu', [__CLASS__, 'admin_menu']);
        add_action('admin_init', [__CLASS__, 'register_settings']);
        add_action('admin_post_koux_test_db', [__CLASS__, 'ajax_test_db_connection']);

        // REST API
        add_action('rest_api_init', [__CLASS__, 'register_rest_routes']);

        // ── Tracking público (muy temprano: parse_request, antes de redirects) ──
        add_action('parse_request', [__CLASS__, 'tracking_redirect'], 0);

        // ── Cron: sync ML orders cada 15 min ──
        add_filter('cron_schedules', [__CLASS__, 'ml_cron_schedules']);
        add_action('koux_ml_sync_cron', [__CLASS__, 'ml_sync_orders']);
    }

    // ═══════════════════════════════════════════════════════════
    //  ACTIVATION / DEACTIVATION
    // ═══════════════════════════════════════════════════════════

    public static function plugin_activate() {
        self::create_ml_orders_table();
        self::create_ml_claims_table();
        self::ensure_last_status_change_column();
        if (!wp_next_scheduled('koux_ml_sync_cron')) {
            wp_schedule_event(time(), 'koux_ml_every_15min', 'koux_ml_sync_cron');
        }
    }

    /**
     * Agrega la columna last_status_change si no existe (dbDelta no maneja ALTER TABLE).
     */
    private static function ensure_last_status_change_column() {
        global $wpdb;
        $table = $wpdb->prefix . self::ML_ORDERS_TABLE;
        // phpcs:ignore WordPress.DB.DirectDatabaseQuery.DirectQuery,WordPress.DB.DirectDatabaseQuery.NoCaching
        $col = $wpdb->get_var($wpdb->prepare(
            "SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS
             WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s AND COLUMN_NAME = 'last_status_change'",
            DB_NAME,
            $table
        ));
        if (!$col) {
            // phpcs:ignore WordPress.DB.DirectDatabaseQuery.DirectQuery,WordPress.DB.DirectDatabaseQuery.NoCaching
            $wpdb->query("ALTER TABLE `{$table}` ADD COLUMN `last_status_change` DATETIME NULL");
        }
    }

    public static function plugin_deactivate() {
        $ts = wp_next_scheduled('koux_ml_sync_cron');
        if ($ts) {
            wp_unschedule_event($ts, 'koux_ml_sync_cron');
        }
    }

    public static function ml_cron_schedules($schedules) {
        $schedules['koux_ml_every_15min'] = [
            'interval' => 900,
            'display'  => 'Cada 15 minutos (KouX ML Sync)',
        ];
        return $schedules;
    }

    // ═══════════════════════════════════════════════════════════
    //  ML ORDERS TABLE
    // ═══════════════════════════════════════════════════════════

    const ML_ORDERS_TABLE = 'koux_ml_orders';
    const ML_CLAIMS_TABLE = 'koux_ml_claims';

    private static function create_ml_orders_table() {
        global $wpdb;
        $table = $wpdb->prefix . self::ML_ORDERS_TABLE;
        $charset = $wpdb->get_charset_collate();

        $sql = "CREATE TABLE IF NOT EXISTS {$table} (
            id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
            ml_order_id VARCHAR(64) NOT NULL,
            status VARCHAR(20) NOT NULL DEFAULT 'pending',
            raw_json LONGTEXT NOT NULL,
            processed TINYINT(1) NOT NULL DEFAULT 0,
            processed_at DATETIME NULL,
            last_status_change DATETIME NULL,
            created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE KEY uq_ml_order_id (ml_order_id),
            KEY idx_processed (processed, created_at),
            KEY idx_last_status_change (last_status_change)
        ) {$charset};";

        require_once ABSPATH . 'wp-admin/includes/upgrade.php';
        dbDelta($sql);
    }

    private static function create_ml_claims_table() {
        global $wpdb;
        $table = $wpdb->prefix . self::ML_CLAIMS_TABLE;
        $charset = $wpdb->get_charset_collate();

        $sql = "CREATE TABLE IF NOT EXISTS {$table} (
            id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
            ml_claim_id VARCHAR(64) NOT NULL,
            ml_order_id VARCHAR(64) NOT NULL,
            claim_type VARCHAR(30) NOT NULL DEFAULT '',
            status VARCHAR(20) NOT NULL DEFAULT 'open',
            raw_json LONGTEXT NOT NULL,
            processed TINYINT(1) NOT NULL DEFAULT 0,
            created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE KEY uq_ml_claim (ml_claim_id, ml_order_id),
            KEY idx_processed (processed),
            KEY idx_order_id (ml_order_id)
        ) {$charset};";

        require_once ABSPATH . 'wp-admin/includes/upgrade.php';
        dbDelta($sql);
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
            // Mercado Libre
            'ml_app_id'            => '',
            'ml_client_secret'     => '',
            'ml_site_id'           => 'MLA',
            'ml_timeout_s'         => 25,
            // ML OAuth tokens (no se muestran en formulario, se guardan internamente)
            'ml_access_token'      => '',
            'ml_refresh_token'     => '',
            'ml_expires_at'        => 0,
            'ml_seller_id'         => '',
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

        // Mercado Libre (config)
        $clean['ml_app_id']        = sanitize_text_field(trim($opts['ml_app_id'] ?? ''));
        $clean['ml_client_secret'] = sanitize_text_field(trim($opts['ml_client_secret'] ?? ''));
        $clean['ml_site_id']       = sanitize_text_field(trim($opts['ml_site_id'] ?? 'MLA'));
        $clean['ml_timeout_s']     = intval($opts['ml_timeout_s'] ?? 25);
        if ($clean['ml_timeout_s'] <= 0) $clean['ml_timeout_s'] = 25;

        // Tokens (no vienen del formulario, se preservan del merge)
        $clean['ml_access_token']  = $opts['ml_access_token'] ?? '';
        $clean['ml_refresh_token'] = $opts['ml_refresh_token'] ?? '';
        $clean['ml_expires_at']    = intval($opts['ml_expires_at'] ?? 0);
        $clean['ml_seller_id']     = sanitize_text_field(trim($opts['ml_seller_id'] ?? ''));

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
    //  REST API – ALL ROUTES
    // ═══════════════════════════════════════════════════════════

    public static function register_rest_routes() {
        // Price sync
        register_rest_route(self::REST_NS, '/prices', [
            'methods'             => 'POST',
            'callback'            => [__CLASS__, 'rest_prices'],
            'permission_callback' => '__return_true',
        ]);

        // ML OAuth
        register_rest_route(self::REST_NS, '/ml/oauth/start', [
            'methods'             => 'GET',
            'callback'            => [__CLASS__, 'rest_ml_oauth_start'],
            'permission_callback' => '__return_true',
        ]);
        register_rest_route(self::REST_NS, '/ml/oauth/callback', [
            'methods'             => 'GET',
            'callback'            => [__CLASS__, 'rest_ml_oauth_callback'],
            'permission_callback' => '__return_true',
        ]);
        register_rest_route(self::REST_NS, '/ml/oauth/status', [
            'methods'             => 'GET',
            'callback'            => [__CLASS__, 'rest_ml_oauth_status'],
            'permission_callback' => '__return_true',
        ]);

        // ML Orders – para Django pull (protegidos con HMAC)
        register_rest_route(self::REST_NS, '/ml/orders', [
            'methods'             => 'GET',
            'callback'            => [__CLASS__, 'rest_ml_orders_list'],
            'permission_callback' => '__return_true',
        ]);
        register_rest_route(self::REST_NS, '/ml/orders/(?P<ml_order_id>[a-zA-Z0-9\-_]+)', [
            'methods'             => 'GET',
            'callback'            => [__CLASS__, 'rest_ml_orders_get'],
            'permission_callback' => '__return_true',
        ]);
        register_rest_route(self::REST_NS, '/ml/orders/(?P<ml_order_id>[a-zA-Z0-9\-_]+)/processed', [
            'methods'             => 'POST',
            'callback'            => [__CLASS__, 'rest_ml_orders_mark_processed'],
            'permission_callback' => '__return_true',
        ]);

        // ML sync (trigger manual)
        register_rest_route(self::REST_NS, '/ml/sync', [
            'methods'             => 'POST',
            'callback'            => [__CLASS__, 'rest_ml_sync'],
            'permission_callback' => '__return_true',
        ]);

        // ML status-updates (for Django sync)
        register_rest_route(self::REST_NS, '/ml/orders/status-updates', [
            'methods'             => 'GET',
            'callback'            => [__CLASS__, 'rest_ml_status_updates'],
            'permission_callback' => '__return_true',
        ]);

        // ML Claims
        register_rest_route(self::REST_NS, '/ml/claims', [
            'methods'             => 'GET',
            'callback'            => [__CLASS__, 'rest_ml_claims_list'],
            'permission_callback' => '__return_true',
        ]);
        register_rest_route(self::REST_NS, '/ml/claims/(?P<ml_claim_id>[a-zA-Z0-9\-_]+)/processed', [
            'methods'             => 'POST',
            'callback'            => [__CLASS__, 'rest_ml_claims_mark_processed'],
            'permission_callback' => '__return_true',
        ]);

        // ML Webhooks (notificaciones de ML → WP)
        register_rest_route(self::REST_NS, '/ml/webhooks', [
            'methods'             => 'POST',
            'callback'            => [__CLASS__, 'rest_ml_webhooks'],
            'permission_callback' => '__return_true',
        ]);

        // ML Shipments tracking update (Django → WP → ML)
        register_rest_route(self::REST_NS, '/ml/shipments/(?P<shipment_id>[a-zA-Z0-9\-_]+)/tracking', [
            'methods'             => 'POST',
            'callback'            => [__CLASS__, 'rest_ml_shipment_tracking'],
            'permission_callback' => '__return_true',
        ]);
    }

    // ═══════════════════════════════════════════════════════════
    //  HMAC AUTH (shared with price sync and ML endpoints)
    // ═══════════════════════════════════════════════════════════

    /**
     * Verifica HMAC auth. Para ML GET requests sin body, usa '' como body.
     * Devuelve true o WP_Error.
     */
    private static function auth_ok($request, $raw_body = '') {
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

    // ═══════════════════════════════════════════════════════════
    //  REST API – PRICE SYNC
    // ═══════════════════════════════════════════════════════════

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
    //  MERCADO LIBRE – OAUTH
    // ═══════════════════════════════════════════════════════════

    private static function ml_authorization_url($state) {
        $opts = self::get_options();
        $app_id = $opts['ml_app_id'] ?? '';
        $redirect_uri = rest_url(self::REST_NS . '/ml/oauth/callback');
        $q = http_build_query([
            'response_type' => 'code',
            'client_id'     => $app_id,
            'redirect_uri'  => $redirect_uri,
            'state'         => $state,
        ]);
        return self::ML_AUTH_URL . '?' . $q;
    }

    private static function ml_exchange_code($code) {
        $opts = self::get_options();
        $app_id = $opts['ml_app_id'] ?? '';
        $secret = $opts['ml_client_secret'] ?? '';
        $redirect_uri = rest_url(self::REST_NS . '/ml/oauth/callback');
        $timeout = $opts['ml_timeout_s'] ?? 25;

        $data = [
            'grant_type'    => 'authorization_code',
            'client_id'     => $app_id,
            'client_secret' => $secret,
            'code'          => $code,
            'redirect_uri'  => $redirect_uri,
        ];

        $resp = wp_remote_post(self::ML_TOKEN_URL, [
            'body'    => $data,
            'timeout' => $timeout,
        ]);

        if (is_wp_error($resp)) {
            return new WP_Error('ml_api', 'Error de conexión con ML: ' . $resp->get_error_message());
        }
        $status = wp_remote_retrieve_response_code($resp);
        $body = wp_remote_retrieve_body($resp);
        if ($status !== 200) {
            return new WP_Error('ml_api', 'ML token HTTP ' . $status . ': ' . substr($body, 0, 400));
        }
        return json_decode($body, true);
    }

    private static function ml_refresh_token($refresh_token) {
        $opts = self::get_options();
        $app_id = $opts['ml_app_id'] ?? '';
        $secret = $opts['ml_client_secret'] ?? '';
        $timeout = $opts['ml_timeout_s'] ?? 25;

        $data = [
            'grant_type'    => 'refresh_token',
            'client_id'     => $app_id,
            'client_secret' => $secret,
            'refresh_token' => $refresh_token,
        ];

        $resp = wp_remote_post(self::ML_TOKEN_URL, [
            'body'    => $data,
            'timeout' => $timeout,
        ]);

        if (is_wp_error($resp)) {
            return new WP_Error('ml_api', 'ML refresh error: ' . $resp->get_error_message());
        }
        $status = wp_remote_retrieve_response_code($resp);
        $body = wp_remote_retrieve_body($resp);
        if ($status !== 200) {
            return new WP_Error('ml_api', 'ML refresh HTTP ' . $status . ': ' . substr($body, 0, 400));
        }
        return json_decode($body, true);
    }

    /**
     * Retorna access_token vigente, refrescándolo si es necesario.
     * Guarda en opciones. Si no hay token o falla, devuelve WP_Error.
     */
    private static function ml_ensure_fresh_token() {
        $opts = self::get_options();
        $access = $opts['ml_access_token'] ?? '';
        $refresh = $opts['ml_refresh_token'] ?? '';
        $expires_at = intval($opts['ml_expires_at'] ?? 0);

        if (empty($access) && empty($refresh)) {
            return new WP_Error('ml_auth', 'No hay token de Mercado Libre. Conectá la app desde WooCommerce → KouXinator Sync → Mercado Libre.');
        }

        // Si no ha expirado (con 60 segundos de margen), devolver actual
        if ($expires_at > 0 && $expires_at > (time() + 60)) {
            return $access;
        }

        if (empty($refresh)) {
            return new WP_Error('ml_auth', 'Token ML expirado sin refresh. Reconectá la app.');
        }

        $data = self::ml_refresh_token($refresh);
        if (is_wp_error($data)) {
            return $data;
        }

        $new_access = $data['access_token'] ?? '';
        $new_refresh = $data['refresh_token'] ?? $refresh;
        $exp_in = intval($data['expires_in'] ?? 0);

        $opts['ml_access_token'] = $new_access;
        $opts['ml_refresh_token'] = $new_refresh;
        $opts['ml_expires_at'] = time() + max($exp_in - 60, 300);
        update_option(self::OPT_KEY, $opts);

        return $new_access;
    }

    private static function ml_api_get($path, $access_token, $params = []) {
        $opts = self::get_options();
        $timeout = $opts['ml_timeout_s'] ?? 25;
        $url = self::ML_API . $path;
        if (!empty($params)) {
            $url .= '?' . http_build_query($params);
        }
        $resp = wp_remote_get($url, [
            'headers' => [
                'Authorization' => 'Bearer ' . $access_token,
            ],
            'timeout' => $timeout,
        ]);
        if (is_wp_error($resp)) {
            return new WP_Error('ml_api', 'ML API error: ' . $resp->get_error_message());
        }
        $status = wp_remote_retrieve_response_code($resp);
        $body = wp_remote_retrieve_body($resp);
        if ($status !== 200) {
            return new WP_Error('ml_api', 'ML API HTTP ' . $status . ' [' . $path . ']: ' . substr($body, 0, 400));
        }
        return json_decode($body, true);
    }

    private static function ml_get_my_user($access_token) {
        return self::ml_api_get('/users/me', $access_token);
    }

    private static function ml_search_orders($access_token, $seller_id, $offset = 0, $limit = 50) {
        return self::ml_api_get('/orders/search', $access_token, [
            'seller' => $seller_id,
            'offset' => max(0, $offset),
            'limit'  => min(50, max(1, $limit)),
        ]);
    }

    private static function ml_get_order($access_token, $order_id) {
        return self::ml_api_get('/orders/' . urlencode($order_id), $access_token);
    }

    private static function ml_get_order_claims($access_token, $order_id) {
        return self::ml_api_get('/orders/' . urlencode($order_id) . '/claims', $access_token);
    }

    /**
     * Store claims in koux_ml_claims table (UPSERT by ml_claim_id + ml_order_id).
     */
    private static function ml_store_claims($ml_order_id, $claims) {
        global $wpdb;
        $table = $wpdb->prefix . self::ML_CLAIMS_TABLE;

        foreach ($claims as $claim) {
            $claim_id = strval($claim['id'] ?? '');
            if (empty($claim_id)) continue;

            $claim_type = substr(strval($claim['type'] ?? ''), 0, 30);
            $claim_status = substr(strval($claim['status'] ?? 'open'), 0, 20);
            $raw = json_encode($claim, JSON_UNESCAPED_UNICODE);

            // Check if exists
            $exists = $wpdb->get_var($wpdb->prepare(
                "SELECT COUNT(*) FROM {$table} WHERE ml_claim_id = %s AND ml_order_id = %s",
                $claim_id,
                $ml_order_id
            ));

            if ($exists > 0) {
                $wpdb->update(
                    $table,
                    [
                        'status'   => $claim_status,
                        'raw_json' => $raw,
                    ],
                    [
                        'ml_claim_id' => $claim_id,
                        'ml_order_id' => $ml_order_id,
                    ],
                    ['%s', '%s'],
                    ['%s', '%s']
                );
            } else {
                $wpdb->insert($table, [
                    'ml_claim_id' => $claim_id,
                    'ml_order_id' => $ml_order_id,
                    'claim_type'  => $claim_type,
                    'status'      => $claim_status,
                    'raw_json'    => $raw,
                    'processed'   => 0,
                ]);
            }
        }
    }


    // ═══════════════════════════════════════════════════════════
    //  REST API – ML OAUTH
    // ═══════════════════════════════════════════════════════════

    public static function rest_ml_oauth_start($request) {
        $opts = self::get_options();
        if (empty($opts['ml_app_id']) || empty($opts['ml_client_secret'])) {
            return new WP_Error('ml_config', 'Configurá ML App ID y ML Client Secret en WooCommerce → KouXinator Sync → Mercado Libre.', ['status' => 400]);
        }
        $state = self::generate_token(24);
        // Store state in a transient (15 min TTL)
        set_transient('koux_ml_oauth_state_' . $state, $state, 900);
        $auth_url = self::ml_authorization_url($state);
        return new WP_REST_Response([
            'ok'      => true,
            'auth_url' => $auth_url,
        ]);
    }

    public static function rest_ml_oauth_callback($request) {
        $code = $request->get_param('code');
        $state = $request->get_param('state');
        $error = $request->get_param('error');

        if ($error) {
            return new WP_Error('ml_oauth', 'ML rechazó la autorización: ' . sanitize_text_field($error), ['status' => 400]);
        }
        if (!$code || !$state) {
            return new WP_Error('ml_oauth', 'Faltan parámetros code/state.', ['status' => 400]);
        }

        // Verify state
        $stored = get_transient('koux_ml_oauth_state_' . $state);
        if (!$stored || $stored !== $state) {
            return new WP_Error('ml_oauth', 'State inválido o expirado.', ['status' => 403]);
        }
        delete_transient('koux_ml_oauth_state_' . $state);

        $data = self::ml_exchange_code($code);
        if (is_wp_error($data)) {
            return $data;
        }

        $access = $data['access_token'] ?? '';
        $refresh = $data['refresh_token'] ?? '';
        $exp_in = intval($data['expires_in'] ?? 0);

        // Get seller info
        $me = self::ml_get_my_user($access);
        $seller_id = '';
        if (!is_wp_error($me) && isset($me['id'])) {
            $seller_id = strval($me['id']);
        }

        $opts = self::get_options();
        $opts['ml_access_token'] = $access;
        $opts['ml_refresh_token'] = $refresh;
        $opts['ml_expires_at'] = time() + max($exp_in - 60, 300);
        $opts['ml_seller_id'] = $seller_id;
        update_option(self::OPT_KEY, $opts);

        return new WP_REST_Response([
            'ok'        => true,
            'seller_id' => $seller_id,
            'message'   => 'Conexión con Mercado Libre exitosa.',
        ]);
    }

    public static function rest_ml_oauth_status($request) {
        $opts = self::get_options();
        $has_token = !empty($opts['ml_access_token']);
        $expires_at = intval($opts['ml_expires_at'] ?? 0);
        $remaining = max(0, $expires_at - time());

        return new WP_REST_Response([
            'ok'            => true,
            'connected'     => $has_token,
            'seller_id'     => $opts['ml_seller_id'] ?? '',
            'expires_at'    => $expires_at ? date('c', $expires_at) : null,
            'seconds_left'  => $remaining,
            'needs_refresh' => $has_token && $remaining < 3600,
        ]);
    }

    // ═══════════════════════════════════════════════════════════
    //  ML ORDERS SYNC (fetch from ML API, store in local table)
    // ═══════════════════════════════════════════════════════════

    public static function ml_sync_orders() {
        $token = self::ml_ensure_fresh_token();
        if (is_wp_error($token)) {
            error_log('KouX ML Sync: ' . $token->get_error_message());
            return ['ok' => false, 'error' => $token->get_error_message()];
        }

        $opts = self::get_options();
        $seller_id = $opts['ml_seller_id'] ?? '';
        if (empty($seller_id)) {
            $me = self::ml_get_my_user($token);
            if (is_wp_error($me)) {
                error_log('KouX ML Sync: no se pudo obtener seller_id');
                return ['ok' => false, 'error' => 'No se pudo obtener seller_id'];
            }
            $seller_id = strval($me['id'] ?? '');
            $opts['ml_seller_id'] = $seller_id;
            update_option(self::OPT_KEY, $opts);
        }

        global $wpdb;
        $table = $wpdb->prefix . self::ML_ORDERS_TABLE;
        $new_count = 0;
        $offset = 0;
        $limit = 50;
        $max_pages = 5; // limit to 250 orders per sync

        $now_gmt = current_time('mysql', 1);

        for ($page = 0; $page < $max_pages; $page++) {
            $data = self::ml_search_orders($token, $seller_id, $offset, $limit);
            if (is_wp_error($data)) {
                error_log('KouX ML Sync: search error: ' . $data->get_error_message());
                break;
            }

            $results = $data['results'] ?? [];
            if (empty($results)) break;

            foreach ($results as $order) {
                $ml_id = strval($order['id'] ?? '');
                $new_status = substr($order['status'] ?? 'pending', 0, 20);
                if (empty($ml_id)) continue;

                // Get full order detail
                $detail = self::ml_get_order($token, $ml_id);
                if (is_wp_error($detail)) continue;
                $raw = json_encode($detail, JSON_UNESCAPED_UNICODE);

                // FETCH CLAIMS for this order
                $claims = self::ml_get_order_claims($token, $ml_id);
                if (!is_wp_error($claims) && !empty($claims)) {
                    self::ml_store_claims($ml_id, $claims);
                }

                // Check if already exists → UPDATE, else INSERT
                $existing = $wpdb->get_row($wpdb->prepare(
                    "SELECT id, status FROM {$table} WHERE ml_order_id = %s",
                    $ml_id
                ), ARRAY_A);

                if ($existing) {
                    $update_data = [
                        'raw_json' => $raw,
                    ];
                    $update_types = ['%s'];

                    // Track status change
                    if ($existing['status'] !== $new_status) {
                        $update_data['status'] = $new_status;
                        $update_data['last_status_change'] = $now_gmt;
                        $update_types[] = '%s';
                        $update_types[] = '%s';
                    }

                    $wpdb->update(
                        $table,
                        $update_data,
                        ['id' => $existing['id']],
                        $update_types,
                        ['%d']
                    );
                } else {
                    $wpdb->insert($table, [
                        'ml_order_id'        => $ml_id,
                        'status'             => $new_status,
                        'raw_json'           => $raw,
                        'processed'          => 0,
                        'last_status_change' => $now_gmt,
                    ]);
                    $new_count++;
                }
            }

            $total = intval($data['paging']['total'] ?? 0);
            $offset += $limit;
            if ($offset >= $total) break;
        }

        return ['ok' => true, 'new_orders' => $new_count];
    }

    // ═══════════════════════════════════════════════════════════
    //  REST API – ML ORDERS (for Django pull, HMAC-protected)
    // ═══════════════════════════════════════════════════════════

    /**
     * Auth helper for ML endpoints that require HMAC.
     * GET requests: body = '' (empty string).
     * POST requests: body = request body.
     */
    private static function ml_auth_check($request) {
        $method = $request->get_method();
        $body = '';
        if ($method === 'POST') {
            $body = $request->get_body();
        }
        return self::auth_ok($request, $body);
    }

    public static function rest_ml_orders_list($request) {
        $auth = self::ml_auth_check($request);
        if (is_wp_error($auth)) return $auth;

        global $wpdb;
        $table = $wpdb->prefix . self::ML_ORDERS_TABLE;

        $limit = min(100, max(1, intval($request->get_param('limit') ?? 50)));
        $offset = max(0, intval($request->get_param('offset') ?? 0));

        $total = intval($wpdb->get_var(
            "SELECT COUNT(*) FROM {$table} WHERE processed = 0"
        ));

        $rows = $wpdb->get_results($wpdb->prepare(
            "SELECT id, ml_order_id, status, raw_json, created_at
             FROM {$table}
             WHERE processed = 0
             ORDER BY created_at ASC
             LIMIT %d OFFSET %d",
            $limit,
            $offset
        ), ARRAY_A);

        $orders = [];
        foreach ($rows as $row) {
            $raw = json_decode($row['raw_json'], true);
            $orders[] = [
                'id'            => intval($row['id']),
                'ml_order_id'   => $row['ml_order_id'],
                'status'        => $row['status'],
                'date_created'  => $raw['date_created'] ?? null,
                'total_amount'  => $raw['total_amount'] ?? null,
                'currency_id'   => $raw['currency_id'] ?? 'ARS',
                'buyer'         => $raw['buyer'] ?? null,
                'order_items'   => $raw['order_items'] ?? [],
                'shipping'      => $raw['shipping'] ?? null,
                'payments'      => $raw['payments'] ?? [],
                'raw_json'      => $raw,
            ];
        }

        return new WP_REST_Response([
            'ok'     => true,
            'total'  => $total,
            'offset' => $offset,
            'limit'  => $limit,
            'orders' => $orders,
        ]);
    }

    public static function rest_ml_orders_get($request) {
        $auth = self::ml_auth_check($request);
        if (is_wp_error($auth)) return $auth;

        $ml_order_id = $request->get_param('ml_order_id');

        global $wpdb;
        $table = $wpdb->prefix . self::ML_ORDERS_TABLE;

        $row = $wpdb->get_row($wpdb->prepare(
            "SELECT id, ml_order_id, status, raw_json, processed, created_at
             FROM {$table}
             WHERE ml_order_id = %s",
            $ml_order_id
        ), ARRAY_A);

        if (!$row) {
            return new WP_Error('ml_not_found', 'Orden ML no encontrada.', ['status' => 404]);
        }

        $raw = json_decode($row['raw_json'], true);

        return new WP_REST_Response([
            'ok'            => true,
            'id'            => intval($row['id']),
            'ml_order_id'   => $row['ml_order_id'],
            'processed'     => (bool) $row['processed'],
            'date_created'  => $raw['date_created'] ?? null,
            'order'         => $raw,
        ]);
    }

    public static function rest_ml_orders_mark_processed($request) {
        $auth = self::ml_auth_check($request);
        if (is_wp_error($auth)) return $auth;

        $ml_order_id = $request->get_param('ml_order_id');

        global $wpdb;
        $table = $wpdb->prefix . self::ML_ORDERS_TABLE;

        $updated = $wpdb->update(
            $table,
            [
                'processed'    => 1,
                'processed_at' => current_time('mysql'),
            ],
            ['ml_order_id' => $ml_order_id],
            ['%d', '%s'],
            ['%s']
        );

        if ($updated === false) {
            return new WP_Error('ml_db_error', 'Error al actualizar la orden.', ['status' => 500]);
        }

        return new WP_REST_Response([
            'ok'    => true,
            'message' => 'Orden marcada como procesada.',
        ]);
    }

    public static function rest_ml_sync($request) {
        $auth = self::ml_auth_check($request);
        if (is_wp_error($auth)) return $auth;

        $result = self::ml_sync_orders();
        return new WP_REST_Response($result);
    }

    // ═══════════════════════════════════════════════════════════
    //  REST API – ML CLAIMS
    // ═══════════════════════════════════════════════════════════

    public static function rest_ml_claims_list($request) {
        $auth = self::ml_auth_check($request);
        if (is_wp_error($auth)) return $auth;

        global $wpdb;
        $table = $wpdb->prefix . self::ML_CLAIMS_TABLE;

        $limit = min(100, max(1, intval($request->get_param('limit') ?? 50)));
        $offset = max(0, intval($request->get_param('offset') ?? 0));
        $order_id_filter = sanitize_text_field($request->get_param('ml_order_id') ?? '');

        $where = 'WHERE processed = 0';
        $params = [];
        if ($order_id_filter) {
            $where .= ' AND ml_order_id = %s';
            $params[] = $order_id_filter;
        }

        $total = intval($wpdb->get_var(
            $order_id_filter
                ? $wpdb->prepare("SELECT COUNT(*) FROM {$table} WHERE processed = 0 AND ml_order_id = %s", $order_id_filter)
                : "SELECT COUNT(*) FROM {$table} WHERE processed = 0"
        ));

        $query = $wpdb->prepare(
            "SELECT id, ml_claim_id, ml_order_id, claim_type, status, raw_json, created_at
             FROM {$table}
             {$where}
             ORDER BY created_at DESC
             LIMIT %d OFFSET %d",
            ...($params ? array_merge($params, [$limit, $offset]) : [$limit, $offset])
        );
        $rows = $wpdb->get_results($query, ARRAY_A);

        $claims = [];
        foreach ($rows as $row) {
            $claims[] = [
                'id'          => intval($row['id']),
                'ml_claim_id' => $row['ml_claim_id'],
                'ml_order_id' => $row['ml_order_id'],
                'type'        => $row['claim_type'],
                'status'      => $row['status'],
                'date_created' => $row['created_at'],
            ];
        }

        return new WP_REST_Response([
            'ok'     => true,
            'total'  => $total,
            'offset' => $offset,
            'limit'  => $limit,
            'claims' => $claims,
        ]);
    }

    public static function rest_ml_claims_mark_processed($request) {
        $auth = self::ml_auth_check($request);
        if (is_wp_error($auth)) return $auth;

        $ml_claim_id = $request->get_param('ml_claim_id');

        global $wpdb;
        $table = $wpdb->prefix . self::ML_CLAIMS_TABLE;

        $updated = $wpdb->update(
            $table,
            ['processed' => 1],
            ['ml_claim_id' => $ml_claim_id],
            ['%d'],
            ['%s']
        );

        if ($updated === false) {
            return new WP_Error('ml_db_error', 'Error al actualizar el claim.', ['status' => 500]);
        }

        return new WP_REST_Response([
            'ok'    => true,
            'message' => 'Claim marcado como procesado.',
        ]);
    }


    /**
     * GET /ml/orders/status-updates?since=YYYY-MM-DD HH:MM:SS
     * Retorna órdenes que cambiaron de status después de la fecha indicada.
     */
    public static function rest_ml_status_updates($request) {
        $auth = self::ml_auth_check($request);
        if (is_wp_error($auth)) return $auth;

        global $wpdb;
        $table = $wpdb->prefix . self::ML_ORDERS_TABLE;

        $since = sanitize_text_field($request->get_param('since') ?? '');
        $limit = min(100, max(1, intval($request->get_param('limit') ?? 50)));

        $where = '';
        $params = [];
        if ($since) {
            $where = 'WHERE last_status_change >= %s';
            $params[] = $since;
        }

        $total = intval($wpdb->get_var(
            $since
                ? $wpdb->prepare("SELECT COUNT(*) FROM {$table} WHERE last_status_change >= %s", $since)
                : "SELECT COUNT(*) FROM {$table}"
        ));

        $rows = $wpdb->get_results($wpdb->prepare(
            "SELECT id, ml_order_id, status, raw_json, processed, last_status_change, created_at
             FROM {$table}
             {$where}
             ORDER BY last_status_change DESC
             LIMIT %d",
            ...($params ? array_merge($params, [$limit]) : [$limit])
        ), ARRAY_A);

        $updates = [];
        foreach ($rows as $row) {
            $raw = json_decode($row['raw_json'], true);
            $updates[] = [
                'id'                 => intval($row['id']),
                'ml_order_id'        => $row['ml_order_id'],
                'status'             => $row['status'],
                'processed'          => (bool) $row['processed'],
                'last_status_change' => $row['last_status_change'],
                'date_created'       => $raw['date_created'] ?? null,
                'total_amount'       => $raw['total_amount'] ?? null,
                'currency_id'        => $raw['currency_id'] ?? 'ARS',
            ];
        }

        return new WP_REST_Response([
            'ok'      => true,
            'total'   => $total,
            'since'   => $since ?: null,
            'limit'   => $limit,
            'updates' => $updates,
        ]);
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
                <a href="?page=kouxinator-sync&tab=mercadolibre"
                   class="nav-tab <?php echo $active_tab === 'mercadolibre' ? 'nav-tab-active' : ''; ?>">
                   🔌 Mercado Libre
                </a>
            </nav>

            <?php if ($active_tab === 'sync'): ?>
                <?php self::render_sync_tab($opts); ?>
            <?php elseif ($active_tab === 'mercadolibre'): ?>
                <?php self::render_mercadolibre_tab($opts); ?>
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
                                        onclick="var el=document.getElementById('api_secret');el.type=el.type==='password'?'text':'password';this.textContent=el.type==='password'?'? Mostrar':'? Ocultar';">
                                    ? Mostrar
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
            <p>Estas credenciales son usadas tanto por <strong>Price Sync</strong> como por <strong>ML Pull</strong> (Django consulta órdenes ML al plugin).</p>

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

    // ═══════════════════════════════════════════════════════════
    //  ADMIN – MERCADO LIBRE TAB
    // ═══════════════════════════════════════════════════════════

    private static function render_mercadolibre_tab($opts) {
        $ml_app_id = $opts['ml_app_id'] ?? '';
        $ml_client_secret = $opts['ml_client_secret'] ?? '';
        $ml_site_id = $opts['ml_site_id'] ?? 'MLA';
        $ml_timeout_s = $opts['ml_timeout_s'] ?? 25;
        $has_token = !empty($opts['ml_access_token']);
        $seller_id = $opts['ml_seller_id'] ?? '';
        $expires_at = intval($opts['ml_expires_at'] ?? 0);
        $remaining = max(0, $expires_at - time());
        $oauth_callback_url  = rest_url(self::REST_NS . '/ml/oauth/callback');
        $webhook_callback_url = rest_url(self::REST_NS . '/ml/webhooks');
        ?>
        <div style="margin-top: 16px;">
            <h2>Integración con Mercado Libre</h2>
            <p>El plugin actúa como <strong>proxy</strong> entre Mercado Libre y KouXinator (Django).</p>
            <ul style="list-style: disc; padding-left: 20px;">
                <li>Mercado Libre envía notificaciones a este sitio (<code>koux.com.ar</code>).</li>
                <li>El plugin sincroniza periódicamente las órdenes desde la API de ML.</li>
                <li>Django consulta (<strong>pull</strong>) las órdenes desde este plugin via REST API.</li>
            </ul>

            <h3>Estado de la Conexión</h3>
            <?php if ($has_token): ?>
                <div class="notice notice-success inline">
                    <p>✅ Conectado como <strong><?php echo esc_html($seller_id ?: '?'); ?></strong></p>
                    <p>Token expira en: <strong><?php echo esc_html(gmdate('H:i:s', $remaining)); ?></strong></p>
                </div>
            <?php else: ?>
                <div class="notice notice-warning inline">
                    <p>🔴 No conectado. Configurá los datos de la aplicación de Mercado Libre y autorizá el acceso.</p>
                </div>
            <?php endif; ?>

            <h3>Configuración de la App de Mercado Libre</h3>
            <p>Creá una aplicación en <a href="https://developers.mercadolibre.com.ar/" target="_blank">developers.mercadolibre.com.ar</a> y configurá estas dos URLs:</p>
            <table class="widefat striped" style="max-width:700px;">
                <thead><tr><th style="width:180px;">Campo en ML</th><th>Valor</th></tr></thead>
                <tbody>
                    <tr>
                        <td><strong>Redirect URI</strong></td>
                        <td><code><?php echo esc_html($oauth_callback_url); ?></code></td>
                    </tr>
                    <tr>
                        <td><strong>Notifications URL</strong></td>
                        <td><code><?php echo esc_html($webhook_callback_url); ?></code></td>
                    </tr>
                </tbody>
            </table>
            <p class="description">📌 <strong>Redirect URI:</strong> Para el flujo OAuth (inicio de sesión con ML).<br>
            📌 <strong>Notifications URL:</strong> Para que ML envíe notificaciones de eventos (órdenes nuevas, cambios de estado, reclamos).</p>

            <form method="post" action="options.php">
                <?php settings_fields(self::OPT_GROUP); ?>
                <table class="form-table" role="presentation">
                    <tr>
                        <th scope="row"><label for="ml_app_id">App ID</label></th>
                        <td><input name="<?php echo esc_attr(self::OPT_KEY); ?>[ml_app_id]" id="ml_app_id"
                                   value="<?php echo esc_attr($ml_app_id); ?>" class="regular-text" /></td>
                    </tr>
                    <tr>
                        <th scope="row"><label for="ml_client_secret">Client Secret</label></th>
                        <td><input name="<?php echo esc_attr(self::OPT_KEY); ?>[ml_client_secret]" id="ml_client_secret"
                                   type="password" value="<?php echo esc_attr($ml_client_secret); ?>"
                                   class="regular-text" autocomplete="off" /></td>
                    </tr>
                    <tr>
                        <th scope="row"><label for="ml_site_id">Site ID</label></th>
                        <td><input name="<?php echo esc_attr(self::OPT_KEY); ?>[ml_site_id]" id="ml_site_id"
                                   value="<?php echo esc_attr($ml_site_id); ?>" class="small-text" /></td>
                    </tr>
                    <tr>
                        <th scope="row"><label for="ml_timeout_s">Timeout (seg)</label></th>
                        <td><input name="<?php echo esc_attr(self::OPT_KEY); ?>[ml_timeout_s]" id="ml_timeout_s"
                                   type="number" min="5" max="60" step="1"
                                   value="<?php echo esc_attr($ml_timeout_s); ?>" class="small-text" /></td>
                    </tr>
                </table>
                <?php submit_button('Guardar configuración de Mercado Libre'); ?>
            </form>

            <hr />

            <h3>Autorizar Aplicación</h3>
            <p>Después de guardar App ID y Client Secret, hacé clic en "Conectar" para autorizar el acceso a Mercado Libre.</p>
            <button id="koux-ml-connect-btn" class="button button-primary">
                🔗 Conectar Mercado Libre
            </button>
            <span id="koux-ml-connect-status" style="margin-left: 10px; font-weight: 600;"></span>
            <script>
            (function() {
                var btn = document.getElementById('koux-ml-connect-btn');
                var status = document.getElementById('koux-ml-connect-status');
                if (!btn) return;
                btn.addEventListener('click', function() {
                    status.textContent = '⏳ Conectando...';
                    status.style.color = '#6b7280';
                    btn.disabled = true;
                    fetch('<?php echo esc_js(rest_url(self::REST_NS . '/ml/oauth/start')); ?>')
                        .then(function(r) { return r.json(); })
                        .then(function(j) {
                            if (j.ok && j.auth_url) {
                                status.textContent = '';
                                window.open(j.auth_url, '_blank');
                            } else {
                                status.textContent = '❌ Error: no se pudo obtener la URL de autorización.';
                                status.style.color = '#dc2626';
                                btn.disabled = false;
                            }
                        })
                        .catch(function(err) {
                            status.textContent = '❌ Error de red: ' + err.message;
                            status.style.color = '#dc2626';
                            btn.disabled = false;
                        });
                });
            })();
            </script>

            <hr />

            <h3>REST API para Django</h3>
            <p>Django consulta las órdenes desde estos endpoints (usando las mismas credenciales HMAC del Price Sync):</p>
            <table class="widefat striped" style="max-width:700px;">
                <thead><tr><th>Endpoint</th><th>Descripción</th></tr></thead>
                <tbody>
                    <tr><td><code>GET <?php echo esc_html(rest_url(self::REST_NS . '/ml/orders')); ?></code></td><td>Lista órdenes ML pendientes</td></tr>
                    <tr><td><code>GET <?php echo esc_html(rest_url(self::REST_NS . '/ml/orders/{id}')); ?></code></td><td>Detalle de una orden</td></tr>
                    <tr><td><code>POST <?php echo esc_html(rest_url(self::REST_NS . '/ml/orders/{id}/processed')); ?></code></td><td>Marca orden como procesada</td></tr>
                    <tr><td><code>POST <?php echo esc_html(rest_url(self::REST_NS . '/ml/sync')); ?></code></td><td>Dispara sincronización manual</td></tr>
                    <tr><td><code>GET <?php echo esc_html(rest_url(self::REST_NS . '/ml/oauth/status')); ?></code></td><td>Estado de la conexión ML</td></tr>
                </tbody>
            </table>

            <h3>Credenciales HMAC para Django</h3>
            <p>Django usa las mismas credenciales del <strong>Price Sync</strong> (arriba en la pestaña "Sincronización de Precios") para autenticarse en estos endpoints.</p>

            <h3>Cron de Sincronización</h3>
            <p>El plugin sincroniza órdenes desde Mercado Libre automáticamente cada 15 minutos.</p>
            <p>Próxima ejecución programada: 
                <?php
                $next = wp_next_scheduled('koux_ml_sync_cron');
                echo $next ? esc_html(gmdate('Y-m-d H:i:s', $next)) : '—';
                ?>
            </p>
            <p>Total de órdenes en tabla local: 
                <?php
                global $wpdb;
                $table = $wpdb->prefix . self::ML_ORDERS_TABLE;
                $total = $wpdb->get_var("SELECT COUNT(*) FROM {$table}");
                $pending = $wpdb->get_var("SELECT COUNT(*) FROM {$table} WHERE processed = 0");
                echo intval($total) . ' (' . intval($pending) . ' pendientes)';
                ?>
            </p>
        </div>
        <?php
        }

    // ═══════════════════════════════════════════════════════════
    //  ML WEBHOOKS – Receive notifications from Mercado Libre
    // ═══════════════════════════════════════════════════════════

    /**
     * POST /ml/webhooks
     * Recibe notificaciones de Mercado Libre (topic: orders, claims, etc).
     * ML envía el resource como query param: /ml/webhooks?topic=orders&resource_id=123
     */
    public static function rest_ml_webhooks($request) {
        $topic = sanitize_text_field($request->get_param('topic') ?? '');
        $resource_id = sanitize_text_field($request->get_param('resource_id') ?? '');
        $body = json_decode($request->get_body(), true);

        if (empty($topic) || empty($resource_id)) {
            return new WP_Error('ml_webhook', 'Faltan topic/resource_id.', ['status' => 400]);
        }

        // Store webhook event for async processing
        global $wpdb;
        $table_name = $wpdb->prefix . 'koux_ml_webhooks';
        self::ensure_webhooks_table();

        $wpdb->insert($table_name, [
            'topic'       => $topic,
            'resource_id' => $resource_id,
            'raw_json'    => json_encode($body ?: [], JSON_UNESCAPED_UNICODE),
            'processed'   => 0,
        ]);

        // Trigger immediate sync for relevant topics
        if (in_array($topic, ['orders', 'orders_v2', 'claims'])) {
            // Dispatch async sync via WP cron (one-shot)
            if (!wp_next_scheduled('koux_ml_webhook_sync')) {
                wp_schedule_single_event(time() + 5, 'koux_ml_webhook_sync');
            }
        }

        return new WP_REST_Response(['ok' => true, 'message' => 'Webhook recibido.'], 200);
    }

    private static function ensure_webhooks_table() {
        global $wpdb;
        $table = $wpdb->prefix . 'koux_ml_webhooks';
        $charset = $wpdb->get_charset_collate();

        $sql = "CREATE TABLE IF NOT EXISTS {$table} (
            id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
            topic VARCHAR(50) NOT NULL,
            resource_id VARCHAR(64) NOT NULL,
            raw_json LONGTEXT NOT NULL,
            processed TINYINT(1) NOT NULL DEFAULT 0,
            created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            KEY idx_processed (processed, created_at),
            KEY idx_topic (topic)
        ) {$charset};";

        require_once ABSPATH . 'wp-admin/includes/upgrade.php';
        dbDelta($sql);
    }

    // ═══════════════════════════════════════════════════════════
    //  ML SHIPMENTS – Update tracking on Mercado Libre
    // ═══════════════════════════════════════════════════════════

    /**
     * POST /ml/shipments/{shipment_id}/tracking
     * Django envía número de tracking para actualizar en Mercado Libre.
     *
     * Body JSON: { "tracking_number": "ABC123", "carrier": "correo_argentino" }
     */
    public static function rest_ml_shipment_tracking($request) {
        $auth = self::ml_auth_check($request);
        if (is_wp_error($auth)) return $auth;

        $shipment_id = $request->get_param('shipment_id');
        $body = json_decode($request->get_body(), true);
        $tracking_number = sanitize_text_field($body['tracking_number'] ?? '');
        $carrier = sanitize_text_field($body['carrier'] ?? 'correo_argentino');

        if (empty($shipment_id) || empty($tracking_number)) {
            return new WP_Error('ml_shipment', 'Faltan shipment_id/tracking_number.', ['status' => 400]);
        }

        $token = self::ml_ensure_fresh_token();
        if (is_wp_error($token)) {
            return $token;
        }

        $opts = self::get_options();
        $timeout = $opts['ml_timeout_s'] ?? 25;

        $data = [
            'tracking_number' => $tracking_number,
            'carrier'         => $carrier,
            'status'          => 'shipped',
        ];

        $resp = wp_remote_post(self::ML_API . '/shipments/' . urlencode($shipment_id), [
            'headers' => [
                'Authorization' => 'Bearer ' . $token,
                'Content-Type'  => 'application/json',
            ],
            'body'    => json_encode($data, JSON_UNESCAPED_UNICODE),
            'method'  => 'PUT',
            'timeout' => $timeout,
        ]);

        if (is_wp_error($resp)) {
            return new WP_Error('ml_api', 'Error al actualizar tracking: ' . $resp->get_error_message(), ['status' => 500]);
        }

        $status = wp_remote_retrieve_response_code($resp);
        $resp_body = wp_remote_retrieve_body($resp);

        if ($status < 200 || $status >= 300) {
            return new WP_Error('ml_api', 'ML rechazó tracking update HTTP ' . $status . ': ' . substr($resp_body, 0, 400), ['status' => $status]);
        }

        return new WP_REST_Response([
            'ok'      => true,
            'message' => 'Tracking actualizado en Mercado Libre.',
            'data'    => json_decode($resp_body, true),
        ]);
    }
}

Kouxinator_WC_Integration::init();
