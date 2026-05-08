<?php
/**
 * Plugin Name: KouXinator WooCommerce Price Sync
 * Description: Recibe pushes de precios desde KouXinator y actualiza productos/variaciones en WooCommerce.
 * Version: 0.1.0
 * Author: KouX
 *
 * Requisitos:
 * - WooCommerce activo
 * - Si no hay SKU, puede actualizar TODAS las variaciones de un product_id.
 *
 * Seguridad/handshake:
 * - KouXinator llama al plugin con headers:
 *   X-Koux-ApiKey: <api_key>
 *   X-Koux-Timestamp: <unix seconds>
 *   X-Koux-Signature: <hex hmac_sha256(timestamp + "\\n" + body, api_secret)>
 */

if (!defined('ABSPATH')) { exit; }

class Kouxinator_WC_Price_Sync {
    const OPT_GROUP = 'koux_wc_sync';
    const OPT_KEY = 'koux_wc_sync_options';
    const REST_NS = 'koux-sync/v1';

    public static function init() {
        add_action('admin_menu', [__CLASS__, 'admin_menu']);
        add_action('admin_init', [__CLASS__, 'register_settings']);
        add_action('rest_api_init', [__CLASS__, 'register_rest_routes']);
    }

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

    public static function register_settings() {
        register_setting(self::OPT_GROUP, self::OPT_KEY, [
            'type' => 'array',
            'sanitize_callback' => [__CLASS__, 'sanitize_options'],
            'default' => [
                'api_key' => '',
                'api_secret' => '',
                'max_skew_seconds' => 300,
            ],
        ]);
    }

    public static function sanitize_options($opts) {
        $clean = [];
        $clean['api_key'] = sanitize_text_field(trim($opts['api_key'] ?? ''));
        $clean['api_secret'] = sanitize_text_field(trim($opts['api_secret'] ?? ''));
        $clean['max_skew_seconds'] = intval($opts['max_skew_seconds'] ?? 300);
        if ($clean['max_skew_seconds'] <= 0) $clean['max_skew_seconds'] = 300;
        return $clean;
    }

    private static function get_options() {
        return get_option(self::OPT_KEY, []);
    }

    private static function admin_notice($type, $msg) {
        printf('<div class="notice notice-%s"><p>%s</p></div>', esc_attr($type), wp_kses_post($msg));
    }

    private static function hmac_signature($timestamp, $body, $secret) {
        $data = $timestamp . "\n" . $body;
        return hash_hmac('sha256', $data, $secret);
    }

    private static function generate_token($bytes) {
        return bin2hex(random_bytes($bytes));
    }

    public static function register_rest_routes() {
        register_rest_route(self::REST_NS, '/prices', [
            'methods' => 'POST',
            'callback' => [__CLASS__, 'rest_prices'],
            'permission_callback' => '__return_true', // auth via HMAC in handler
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
        $hdr_ts = $request->get_header('x-koux-timestamp');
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
            // sku es opcional: si falta, se aplica a TODAS las variaciones del producto variable.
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
                    // No SKU: aplicar a TODAS las variaciones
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
                        // dry-run: contar cuántas se tocarían
                        $updated += count($variation_ids);
                    }
                }
            } elseif ($type === 'simple') {
                // Fallback: si el SKU apunta a producto simple, el sku no se usa para lookup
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
            'ok' => true,
            'dry_run' => $dry,
            'updated' => $updated,
            'not_found' => array_values(array_unique($not_found)),
            'not_variable' => $not_variable,
            'missing_sku' => $missing_sku,
            'missing_variation' => $missing_variation,
            'errors' => $errors,
        ];
    }

    public static function render_page() {
        if (!current_user_can('manage_woocommerce')) {
            wp_die('No autorizado.');
        }

        // Generate credentials (one-click)
        if (isset($_POST['koux_generate_creds'])) {
            check_admin_referer('koux_sync_generate', 'koux_sync_nonce');
            $opts = self::get_options();
            $opts['api_key'] = self::generate_token(16);
            $opts['api_secret'] = self::generate_token(32);
            update_option(self::OPT_KEY, $opts);
            self::admin_notice('success', 'Credenciales generadas. Copialas a KouXinator (se muestran abajo).');
        }

        $opts = self::get_options();
        ?>
        <div class="wrap">
            <h1>KouXinator → WooCommerce: Push de precios</h1>
            <p>KouXinator envía a este sitio los precios calculados y el plugin actualiza el <strong>regular_price</strong> de productos/variaciones por SKU.</p>

            <h2>Configuración</h2>
            <form method="post" action="options.php">
                <?php settings_fields(self::OPT_GROUP); ?>
                <?php $o = $opts; ?>
                <table class="form-table" role="presentation">
                    <tr>
                        <th scope="row"><label for="api_key">API Key</label></th>
                        <td><input name="<?php echo esc_attr(self::OPT_KEY); ?>[api_key]" id="api_key" value="<?php echo esc_attr($o['api_key'] ?? ''); ?>" class="regular-text" /></td>
                    </tr>
                    <tr>
                        <th scope="row"><label for="api_secret">API Secret</label></th>
                        <td><input name="<?php echo esc_attr(self::OPT_KEY); ?>[api_secret]" id="api_secret" value="<?php echo esc_attr($o['api_secret'] ?? ''); ?>" class="regular-text" /></td>
                    </tr>
                    <tr>
                        <th scope="row"><label for="max_skew_seconds">Ventana timestamp (seg)</label></th>
                        <td><input name="<?php echo esc_attr(self::OPT_KEY); ?>[max_skew_seconds]" id="max_skew_seconds" value="<?php echo esc_attr($o['max_skew_seconds'] ?? 300); ?>" class="small-text" /></td>
                    </tr>
                </table>
                <?php submit_button('Guardar configuración'); ?>
            </form>

            <hr />
            <h2>Credenciales y endpoint</h2>
            <p><strong>Endpoint:</strong> <code><?php echo esc_html(rest_url(self::REST_NS . '/prices')); ?></code></p>
            <p>Usá esta API Key/Secret en KouXinator para firmar requests (HMAC). Si las cambiás, KouXinator debe actualizarse.</p>
            <form method="post">
                <?php wp_nonce_field('koux_sync_generate', 'koux_sync_nonce'); ?>
                <?php submit_button('Generar nuevas credenciales', 'secondary', 'koux_generate_creds'); ?>
            </form>
        </div>
        <?php
    }
}

Kouxinator_WC_Price_Sync::init();

