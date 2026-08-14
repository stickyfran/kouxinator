<?php
/**
 * Plugin Name: Prontera Plugin (Theme & Frontend Experience) v1
 * Description: Motor visual y de experiencia frontend para Prontera (Catálogo Beta Snap-Scroll, SPA Engine, KouxCheckout visual & Size Chart).
 * Version: 1.2.0
 * Author: Prontera / Koux Argentina
 */

if (!defined('ABSPATH')) { exit; }

// ─── Direct Inclusions of Prontera Frontend Modules ───
require_once __DIR__ . '/includes/class-catalogo-beta.php';
require_once __DIR__ . '/includes/class-koux-checkout.php';
require_once __DIR__ . '/includes/class-prontera-videacao.php';
require_once __DIR__ . '/includes/class-prontera-pixelizado.php';

class Prontera_Plugin {
    const VERSION       = '1.2.0';
    const VERSION_TAG   = 'v1';
    const SPA_OPT_GROUP = 'prontera_spa';
    const SPA_OPT_KEY   = 'prontera_spa_options';

    public static function init() {
        register_activation_hook(__FILE__, [__CLASS__, 'plugin_activate']);

        // Admin Menu & Settings
        add_action('admin_menu', [__CLASS__, 'admin_menu']);
        add_action('admin_init', [__CLASS__, 'register_settings']);
        add_action('admin_enqueue_scripts', [__CLASS__, 'enqueue_admin_media']);

        // Size Chart (Tabla de Talles) frontend hooks
        add_action('woocommerce_single_product_summary', [__CLASS__, 'render_size_chart_button'], 35);
        add_action('wp_footer', [__CLASS__, 'render_size_chart_modal']);
        add_action('wp_enqueue_scripts', [__CLASS__, 'enqueue_size_chart_styles']);
        add_shortcode('koux_tabla_talles', [__CLASS__, 'shortcode_tabla_talles']);

        // Pricing visual formatting frontend hooks
        $pricing_opts = get_option('koux_wc_sync_options', []);
        if (!empty($pricing_opts['pricing_enabled']) && !empty($pricing_opts['pricing_enable_frontend'])) {
            add_filter('woocommerce_get_price_html', [__CLASS__, 'pricing_format_price_html'], 999, 2);
            add_action('wp_head', [__CLASS__, 'pricing_enqueue_styles']);
            add_action('wp_footer', [__CLASS__, 'pricing_variation_script']);
        }

        // Initialize sub-modules
        Koux_Catalogo_Beta::init();
        Koux_Checkout::init();
        Prontera_Videacao::init();
        Prontera_Pixelizado::init();
    }

    public static function plugin_activate() {
        self::ensure_default_size_charts();
    }

    public static function admin_menu() {
        add_menu_page(
            'Prontera SPA v1',
            'Prontera SPA v1',
            'manage_woocommerce',
            'prontera-spa',
            [__CLASS__, 'render_spa_page'],
            'dashicons-admin-appearance',
            29
        );
    }

    public static function enqueue_admin_media($hook) {
        if (is_admin() && function_exists('wp_enqueue_media')) {
            wp_enqueue_media();
        }
    }

    public static function register_settings() {
        register_setting(self::SPA_OPT_GROUP, self::SPA_OPT_KEY, [
            'type' => 'array',
            'sanitize_callback' => [__CLASS__, 'sanitize_spa_options'],
            'default' => self::default_spa_options(),
        ]);
        // NOTA: koux_wc_sync_options es propiedad de koux-flexible-link.
        // No se registra aquí para evitar conflictos de doble sanitización.
    }

    public static function get_spa_options() {
        return get_option(self::SPA_OPT_KEY, self::default_spa_options());
    }

    public static function default_spa_options() {
        return [
            'pricing_cash_label'         => 'en efectivo',
            'pricing_installment_prefix' => 'pagos de',
            'pricing_total_prefix'       => '(',
            'pricing_total_suffix'       => ')',
            'pricing_cash_color'         => '#a8f0c6',
            'pricing_installment_color'  => '#FFD700',
            'pricing_text_color'         => '#ffffff',
            'wholesale_label'            => 'Precio mayorista',
            'wholesale_price_color'      => '#00d4aa',
            'size_chart_urls'              => [],
            'size_chart_button_text'       => '📐 Tabla de Talles',
            'size_chart_button_text_color'  => '#000000',
            'size_chart_button_bg_color'    => '#eeee22',
            'koux_checkout_theme'          => 'dark',
            'koux_checkout_accent_color'     => '#a8f0c6',
            'koux_checkout_trust_badges'     => true,
            'koux_checkout_transfer_label'   => 'Transferencia Bancaria',
            'koux_checkout_transfer_desc'    => 'Precio especial por pago directo. Acreditación en 24hs.',
            'koux_checkout_mp_label'         => 'Tarjeta de Crédito / Débito',
            'koux_checkout_mp_desc'          => 'Todas las tarjetas. Hasta 6 cuotas sin interés.',
            'videacao_slides'                => Prontera_Videacao::default_slides(),
            'pixelizado_title'               => 'Galería de Fotos & Videos',
            'pixelizado_subtitle'            => 'Colección Exclusiva',
            'pixelizado_items'               => Prontera_Pixelizado::default_items(),
        ];
    }

    public static function sanitize_spa_options($input) {
        $merged_input = array_merge(
            is_array($_POST['koux_wc_sync_options'] ?? null) ? $_POST['koux_wc_sync_options'] : [],
            is_array($_POST['prontera_spa_options'] ?? null) ? $_POST['prontera_spa_options'] : [],
            is_array($input) ? $input : []
        );

        $existing = self::get_spa_options();
        $clean    = $existing;

        // Preservar o actualizar credenciales de sincronización
        $existing_sync = get_option('koux_wc_sync_options', []);
        if (!is_array($existing_sync)) $existing_sync = [];

        if (!empty($merged_input['api_key'])) {
            $clean['api_key'] = sanitize_text_field(trim($merged_input['api_key']));
        } elseif (!empty($existing_sync['api_key'])) {
            $clean['api_key'] = $existing_sync['api_key'];
        }

        if (!empty($merged_input['api_secret'])) {
            $clean['api_secret'] = sanitize_text_field(trim($merged_input['api_secret']));
        } elseif (!empty($existing_sync['api_secret'])) {
            $clean['api_secret'] = $existing_sync['api_secret'];
        }

        if (!empty($merged_input['max_skew_seconds'])) {
            $clean['max_skew_seconds'] = intval($merged_input['max_skew_seconds']);
        } elseif (!empty($existing_sync['max_skew_seconds'])) {
            $clean['max_skew_seconds'] = $existing_sync['max_skew_seconds'];
        }

        if (class_exists('Koux_Catalogo_Beta') && method_exists('Koux_Catalogo_Beta', 'sanitize_into')) {
            Koux_Catalogo_Beta::sanitize_into($clean, $merged_input);
        }
        if (class_exists('Koux_Checkout') && method_exists('Koux_Checkout', 'sanitize_into')) {
            Koux_Checkout::sanitize_into($clean, $merged_input);
        }

        if (isset($merged_input['videacao_instances']) && is_array($merged_input['videacao_instances'])) {
            $existing_v_inst = $existing['videacao_instances'] ?? [];
            if (!is_array($existing_v_inst)) $existing_v_inst = [];

            foreach ($merged_input['videacao_instances'] as $inst_id => $inst_data) {
                $inst_id = sanitize_key($inst_id);
                if (empty($inst_id)) continue;

                $v_title = sanitize_text_field($inst_data['title'] ?? 'Galería de Videos');
                $slides = [];
                if (!empty($inst_data['slides']) && is_array($inst_data['slides'])) {
                    foreach ($inst_data['slides'] as $s) {
                        if (!is_array($s)) continue;
                        $slides[] = [
                            'active'      => !empty($s['active']),
                            'label'       => sanitize_text_field($s['label'] ?? ''),
                            'title'       => sanitize_text_field($s['title'] ?? ''),
                            'info'        => sanitize_text_field($s['info'] ?? ''),
                            'button_text' => sanitize_text_field($s['button_text'] ?? 'Ver Completo'),
                            'bgVideo'     => esc_url_raw($s['bgVideo'] ?? ''),
                            'fullVideo'   => esc_url_raw($s['fullVideo'] ?? ''),
                        ];
                    }
                }

                $existing_v_inst[$inst_id] = [
                    'id'               => $inst_id,
                    'title'            => $v_title,
                    'slides'           => $slides,
                    'slider_height'    => sanitize_text_field($inst_data['slider_height'] ?? '100vh'),
                    'container_width'  => sanitize_text_field($inst_data['container_width'] ?? 'full'),
                    'content_position' => sanitize_text_field($inst_data['content_position'] ?? 'centered'),
                    'behind_header'    => !empty($inst_data['behind_header']) || (($inst_data['content_position'] ?? '') === 'behind_header'),
                    'nav_style'        => sanitize_text_field($inst_data['nav_style'] ?? 'glass'),
                    'nav_color'        => sanitize_hex_color($inst_data['nav_color'] ?? '#00d4aa') ?: '#00d4aa',
                    'nav_hover_color'  => sanitize_hex_color($inst_data['nav_hover_color'] ?? '#ffffff') ?: '#ffffff',
                    'title_font'       => sanitize_text_field($inst_data['title_font'] ?? 'Averia Serif Libre, serif'),
                    'title_size'       => sanitize_text_field($inst_data['title_size'] ?? '48px'),
                    'label_font'       => sanitize_text_field($inst_data['label_font'] ?? 'Montserrat, sans-serif'),
                    'label_size'       => sanitize_text_field($inst_data['label_size'] ?? '12px'),
                    'cta_style'        => sanitize_text_field($inst_data['cta_style'] ?? 'solid'),
                    'cta_bg'           => sanitize_hex_color($inst_data['cta_bg'] ?? '#00d4aa') ?: '#00d4aa',
                    'cta_color'        => sanitize_hex_color($inst_data['cta_color'] ?? '#0b0c18') ?: '#0b0c18',
                    'cta_hover_bg'     => sanitize_hex_color($inst_data['cta_hover_bg'] ?? '#ffffff') ?: '#ffffff',
                    'cta_hover_color'  => sanitize_hex_color($inst_data['cta_hover_color'] ?? '#0b0c18') ?: '#0b0c18',
                    'cta_radius'       => sanitize_text_field($inst_data['cta_radius'] ?? '30px'),
                ];

                if ($inst_id === 'default') {
                    $clean['videacao_slides'] = $slides;
                }
            }
            $clean['videacao_instances'] = $existing_v_inst;
        } elseif (isset($input['videacao_slides']) && is_array($input['videacao_slides'])) {
            $clean_v = [];
            foreach ($input['videacao_slides'] as $s) {
                if (!is_array($s)) continue;
                $clean_v[] = [
                    'active'      => !empty($s['active']),
                    'label'       => sanitize_text_field($s['label'] ?? ''),
                    'title'       => sanitize_text_field($s['title'] ?? ''),
                    'info'        => sanitize_text_field($s['info'] ?? ''),
                    'button_text' => sanitize_text_field($s['button_text'] ?? 'Ver Completo'),
                    'bgVideo'     => esc_url_raw($s['bgVideo'] ?? ''),
                    'fullVideo'   => esc_url_raw($s['fullVideo'] ?? ''),
                ];
            }
            $clean['videacao_slides'] = $clean_v;
        }

        if (isset($merged_input['pixelizado_instances']) && is_array($merged_input['pixelizado_instances'])) {
            $existing_p_inst = $existing['pixelizado_instances'] ?? [];
            if (!is_array($existing_p_inst)) $existing_p_inst = [];

            foreach ($merged_input['pixelizado_instances'] as $inst_id => $inst_data) {
                $inst_id = sanitize_key($inst_id);
                if (empty($inst_id)) continue;

                $p_title    = sanitize_text_field($inst_data['title'] ?? 'Galería de Fotos & Videos');
                $p_subtitle = sanitize_text_field($inst_data['subtitle'] ?? '');

                $items = [];
                if (!empty($inst_data['items']) && is_array($inst_data['items'])) {
                    foreach ($inst_data['items'] as $it) {
                        if (!is_array($it)) continue;
                        $items[] = [
                            'active'      => !empty($it['active']),
                            'type'        => in_array($it['type'] ?? '', ['image', 'video'], true) ? $it['type'] : 'image',
                            'videoMode'   => in_array($it['videoMode'] ?? '', ['hover', 'autoplay'], true) ? $it['videoMode'] : 'hover',
                            'title'       => sanitize_text_field($it['title'] ?? ''),
                            'description' => sanitize_text_field($it['description'] ?? ''),
                            'src'         => esc_url_raw($it['src'] ?? ''),
                            'fullSrc'     => esc_url_raw($it['fullSrc'] ?? ''),
                        ];
                    }
                }

                $existing_p_inst[$inst_id] = [
                    'id'              => $inst_id,
                    'title'           => $p_title,
                    'subtitle'        => $p_subtitle,
                    'hide_title'      => !empty($inst_data['hide_title']),
                    'items'           => $items,
                    'layout'          => sanitize_text_field($inst_data['layout'] ?? 'grid'),
                    'columns'         => sanitize_text_field($inst_data['columns'] ?? '3'),
                    'aspect_ratio'    => sanitize_text_field($inst_data['aspect_ratio'] ?? 'auto'),
                    'container_width' => sanitize_text_field($inst_data['container_width'] ?? 'full'),
                    'title_font'      => sanitize_text_field($inst_data['title_font'] ?? 'Montserrat, sans-serif'),
                    'title_size'      => sanitize_text_field($inst_data['title_size'] ?? '28px'),
                    'btn_style'       => sanitize_text_field($inst_data['btn_style'] ?? 'solid'),
                    'btn_bg'          => sanitize_hex_color($inst_data['btn_bg'] ?? '#00d4aa') ?: '#00d4aa',
                    'btn_color'       => sanitize_hex_color($inst_data['btn_color'] ?? '#0b0c18') ?: '#0b0c18',
                    'btn_hover_bg'    => sanitize_hex_color($inst_data['btn_hover_bg'] ?? '#059669') ?: '#059669',
                    'btn_hover_color' => sanitize_hex_color($inst_data['btn_hover_color'] ?? '#ffffff') ?: '#ffffff',
                    'btn_radius'      => sanitize_text_field($inst_data['btn_radius'] ?? '8px'),
                ];

                if ($inst_id === 'default') {
                    $clean['pixelizado_title']    = $p_title;
                    $clean['pixelizado_subtitle'] = $p_subtitle;
                    $clean['pixelizado_items']    = $items;
                }
            }
            $clean['pixelizado_instances'] = $existing_p_inst;
        } else {
            if (isset($input['pixelizado_title'])) {
                $clean['pixelizado_title']    = sanitize_text_field($input['pixelizado_title']);
                $clean['pixelizado_subtitle'] = sanitize_text_field($input['pixelizado_subtitle'] ?? '');
            }

            if (isset($input['pixelizado_items']) && is_array($input['pixelizado_items'])) {
                $clean_p = [];
                foreach ($input['pixelizado_items'] as $it) {
                    if (!is_array($it)) continue;
                    $clean_p[] = [
                        'active'      => !empty($it['active']),
                        'type'        => in_array($it['type'] ?? '', ['image', 'video'], true) ? $it['type'] : 'image',
                        'videoMode'   => in_array($it['videoMode'] ?? '', ['hover', 'autoplay'], true) ? $it['videoMode'] : 'hover',
                        'title'       => sanitize_text_field($it['title'] ?? ''),
                        'description' => sanitize_text_field($it['description'] ?? ''),
                        'src'         => esc_url_raw($it['src'] ?? ''),
                        'fullSrc'     => esc_url_raw($it['fullSrc'] ?? ''),
                    ];
                }
                $clean['pixelizado_items'] = $clean_p;
            }
        }

        if (isset($input['pricing_cash_label'])) {
            $clean['pricing_cash_label']         = sanitize_text_field($input['pricing_cash_label']);
            $clean['pricing_installment_prefix'] = sanitize_text_field($input['pricing_installment_prefix'] ?? 'pagos de');
            $clean['pricing_total_prefix']       = sanitize_text_field($input['pricing_total_prefix'] ?? '(');
            $clean['pricing_total_suffix']       = sanitize_text_field($input['pricing_total_suffix'] ?? ')');
            $clean['pricing_cash_color']         = sanitize_hex_color($input['pricing_cash_color'] ?? '#a8f0c6') ?: '#a8f0c6';
            $clean['pricing_installment_color']  = sanitize_hex_color($input['pricing_installment_color'] ?? '#FFD700') ?: '#FFD700';
            $clean['pricing_text_color']         = sanitize_hex_color($input['pricing_text_color'] ?? '#ffffff') ?: '#ffffff';
        }

        if (isset($input['size_chart_button_text'])) {
            $clean['size_chart_button_text']       = sanitize_text_field($input['size_chart_button_text']);
            $clean['size_chart_button_text_color']  = sanitize_hex_color($input['size_chart_button_text_color'] ?? '#000000') ?: '#000000';
            $clean['size_chart_button_bg_color']    = sanitize_hex_color($input['size_chart_button_bg_color'] ?? '#eeee22') ?: '#eeee22';
            $urls = [];
            if (!empty($input['size_chart_urls']) && is_array($input['size_chart_urls'])) {
                foreach ($input['size_chart_urls'] as $cat_id => $url) {
                    $val = trim($url);
                    if (in_array($val, ['html_masculino', 'html_ramona', 'masculino', 'ramona', 'femenino', 'none'], true)) {
                        $urls[intval($cat_id)] = $val;
                    } elseif (strpos($val, '<') !== false) {
                        $urls[intval($cat_id)] = wp_kses_post($val);
                    } else {
                        $urls[intval($cat_id)] = esc_url_raw($val);
                    }
                }
            }
            $clean['size_chart_urls'] = $urls;
        }

        self::auto_sync_gallery_pages_and_header_nav($clean);

        return $clean;
    }

    public static function auto_sync_gallery_pages_and_header_nav(&$clean) {
        if (!is_array($clean)) return;

        $cat_cfg = $clean['catalogo_beta_category_config'] ?? [];
        if (!is_array($cat_cfg)) {
            $existing_opts = get_option('prontera_spa_options', []);
            $cat_cfg = $existing_opts['catalogo_beta_category_config'] ?? [];
        }
        if (!is_array($cat_cfg)) $cat_cfg = [];

        // 1. Videación instances (ONLY custom instances get auto WP pages; 'default' uses virtual 'prontera_galeria')
        $v_insts = $clean['videacao_instances'] ?? [];
        if (is_array($v_insts)) {
            foreach ($v_insts as $id => $v_data) {
                if (empty($id) || $id === 'default') continue;
                $title = !empty($v_data['title']) ? $v_data['title'] : ('Galería de Videos ' . ucfirst($id));
                
                $slug = 'video-' . $id;
                $page_id = self::ensure_gallery_page($title, $slug, '[prontera_galeria id="' . esc_attr($id) . '"]');

                if ($page_id) {
                    $pslug = 'page_' . $page_id;
                    if (!isset($cat_cfg[$pslug])) {
                        $cat_cfg[$pslug] = [
                            'enabled' => 1,
                            'label'   => $title,
                            'order'   => 50,
                        ];
                    }
                }
            }
        }

        // 2. Pixelizado instances (ONLY custom instances get auto WP pages; 'default' uses virtual 'prontera_fotos')
        $p_insts = $clean['pixelizado_instances'] ?? [];
        if (is_array($p_insts)) {
            foreach ($p_insts as $id => $p_data) {
                if (empty($id) || $id === 'default') continue;
                $title = !empty($p_data['title']) ? $p_data['title'] : ('Galería de Fotos ' . ucfirst($id));

                $slug = 'foto-' . $id;
                $page_id = self::ensure_gallery_page($title, $slug, '[prontera_fotos id="' . esc_attr($id) . '"]');

                if ($page_id) {
                    $pslug = 'page_' . $page_id;
                    if (!isset($cat_cfg[$pslug])) {
                        $cat_cfg[$pslug] = [
                            'enabled' => 1,
                            'label'   => $title,
                            'order'   => 55,
                        ];
                    }
                }
            }
        }

        // Default virtual modules: ONLY set if not present at all. NEVER overwrite user's enabled toggle!
        if (!isset($cat_cfg['prontera_galeria'])) {
            $cat_cfg['prontera_galeria'] = ['enabled' => 1, 'label' => '🎥 Galería Videos', 'order' => 90];
        }

        if (!isset($cat_cfg['prontera_fotos'])) {
            $cat_cfg['prontera_fotos'] = ['enabled' => 1, 'label' => '📸 Galería Fotos', 'order' => 91];
        }

        $clean['catalogo_beta_category_config'] = $cat_cfg;
    }

    private static function ensure_gallery_page($title, $slug, $shortcode) {
        $existing = get_page_by_path($slug);
        if ($existing && $existing->post_type === 'page') {
            if (strpos($existing->post_content, $shortcode) === false) {
                wp_update_post([
                    'ID'           => $existing->ID,
                    'post_content' => $shortcode,
                ]);
            }
            return $existing->ID;
        }

        $query = new WP_Query([
            'post_type'      => 'page',
            'post_status'    => 'publish',
            's'              => $shortcode,
            'posts_per_page' => 1,
        ]);
        if (!empty($query->posts)) {
            return $query->posts[0]->ID;
        }

        $page_id = wp_insert_post([
            'post_title'   => $title,
            'post_name'    => $slug,
            'post_content' => $shortcode,
            'post_status'  => 'publish',
            'post_type'    => 'page',
        ]);

        return is_wp_error($page_id) ? 0 : $page_id;
    }

    public static function render_spa_page() {
        if (!current_user_can('manage_woocommerce')) {
            wp_die('No autorizado.');
        }

        if (function_exists('wp_enqueue_media')) {
            wp_enqueue_media();
        }

        $import_message = '';
        $import_status  = '';
        if (!empty($_POST['prontera_spa_import_action']) && check_admin_referer('prontera_spa_import_nonce')) {
            $raw_json = trim(stripslashes($_POST['prontera_backup_json'] ?? ''));
            if (!empty($raw_json)) {
                $decoded = json_decode($raw_json, true);
                if (is_array($decoded)) {
                    $spa_data = null;
                    $sync_data = null;

                    if (isset($decoded['prontera_spa_options']) && is_array($decoded['prontera_spa_options'])) {
                        $spa_data = $decoded['prontera_spa_options'];
                    }
                    if (isset($decoded['koux_wc_sync_options']) && is_array($decoded['koux_wc_sync_options'])) {
                        $sync_data = $decoded['koux_wc_sync_options'];
                    }
                    if (isset($decoded['koux_price_sync_options']) && is_array($decoded['koux_price_sync_options'])) {
                        update_option('koux_price_sync_options', $decoded['koux_price_sync_options']);
                    }
                    if (isset($decoded['koux_size_chart_category_map']) && is_array($decoded['koux_size_chart_category_map'])) {
                        update_option('koux_size_chart_category_map', $decoded['koux_size_chart_category_map']);
                    }

                    if (!$spa_data && !$sync_data) {
                        unset($decoded['_meta']);
                        $spa_data = $decoded;
                        $sync_data = $decoded;
                    }

                    // Excluir claves API y credenciales del sistema para no sobreescribir la seguridad del sitio
                    if (is_array($spa_data)) {
                        unset($spa_data['api_key'], $spa_data['api_secret'], $spa_data['max_skew_seconds']);
                    }
                    if (is_array($sync_data)) {
                        unset($sync_data['api_key'], $sync_data['api_secret'], $sync_data['max_skew_seconds']);
                    }

                    if ($spa_data) {
                        $sanitized = self::sanitize_spa_options($spa_data);
                        update_option(self::SPA_OPT_KEY, $sanitized);
                        if ($sync_data && is_array($sync_data)) {
                            $existing_sync = get_option('koux_wc_sync_options', []);
                            if (!is_array($existing_sync)) $existing_sync = [];
                            unset($existing_sync['api_key'], $existing_sync['api_secret']);
                            update_option('koux_wc_sync_options', array_merge(get_option('koux_wc_sync_options', []), $sync_data));
                        }
                        $import_message = '¡Backup restaurado con éxito! Se aplicaron los estilos y galerías sin alterar credenciales API.';
                        $import_status  = 'success';
                    } else {
                        $import_message = 'El JSON ingresado no contiene datos válidos de configuración.';
                        $import_status  = 'error';
                    }
                } else {
                    $import_message = 'Error al procesar el JSON: Formato o sintaxis inválida.';
                    $import_status  = 'error';
                }
            } else {
                $import_message = 'Por favor, ingresá o cargá un JSON de backup válido.';
                $import_status  = 'error';
            }
        }

        $spa_opts   = self::get_spa_options();
        $active_tab = sanitize_text_field($_GET['tab'] ?? 'catalogo');
        ?>
        <div class="wrap koux-admin-wrap">
            <?php self::render_admin_dark_styles(); ?>

            <div class="koux-top-module-bar" style="background:#121424; border:1px solid rgba(255,255,255,0.08); border-radius:14px; padding:12px 20px; margin-bottom:20px; display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:12px;">
                <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
                    <span style="font-size:11px; font-weight:700; color:#00d4aa; text-transform:uppercase; letter-spacing:1px; margin-right:8px; display:inline-flex; align-items:center; gap:6px;">🎨 Prontera SPA <span style="background:linear-gradient(135deg, #00d4aa 0%, #3b82f6 100%); color:#000; padding:1px 6px; border-radius:10px; font-size:10px; font-weight:800;">v1</span></span>
                    <a href="?page=prontera-spa&tab=catalogo" style="background:<?php echo ($active_tab === 'catalogo' || empty($active_tab)) ? 'linear-gradient(135deg, rgba(0, 212, 170, 0.2) 0%, rgba(59, 130, 246, 0.2) 100%)' : '#141424'; ?>; color:<?php echo ($active_tab === 'catalogo' || empty($active_tab)) ? '#00d4aa' : '#a0a0c0'; ?>; border:1px solid <?php echo ($active_tab === 'catalogo' || empty($active_tab)) ? '#00d4aa' : 'rgba(255,255,255,0.08)'; ?>; padding:6px 14px; border-radius:20px; font-size:12px; font-weight:600; text-decoration:none; display:inline-flex; align-items:center; gap:6px;">
                        <span>🛍️</span> Catálogo Beta (SPA)
                    </a>
                    <a href="?page=prontera-spa&tab=videacao" style="background:<?php echo $active_tab === 'videacao' ? 'linear-gradient(135deg, rgba(0, 212, 170, 0.2) 0%, rgba(59, 130, 246, 0.2) 100%)' : '#141424'; ?>; color:<?php echo $active_tab === 'videacao' ? '#00d4aa' : '#a0a0c0'; ?>; border:1px solid <?php echo $active_tab === 'videacao' ? '#00d4aa' : 'rgba(255,255,255,0.08)'; ?>; padding:6px 14px; border-radius:20px; font-size:12px; font-weight:600; text-decoration:none; display:inline-flex; align-items:center; gap:6px;">
                        <span>🎥</span> Videos (prontera_galeria)
                    </a>
                    <a href="?page=prontera-spa&tab=pixelizado" style="background:<?php echo $active_tab === 'pixelizado' ? 'linear-gradient(135deg, rgba(0, 212, 170, 0.2) 0%, rgba(59, 130, 246, 0.2) 100%)' : '#141424'; ?>; color:<?php echo $active_tab === 'pixelizado' ? '#00d4aa' : '#a0a0c0'; ?>; border:1px solid <?php echo $active_tab === 'pixelizado' ? '#00d4aa' : 'rgba(255,255,255,0.08)'; ?>; padding:6px 14px; border-radius:20px; font-size:12px; font-weight:600; text-decoration:none; display:inline-flex; align-items:center; gap:6px;">
                        <span>📸</span> Fotos (prontera_fotos)
                    </a>
                    <a href="?page=prontera-spa&tab=checkout" style="background:<?php echo $active_tab === 'checkout' ? 'linear-gradient(135deg, rgba(0, 212, 170, 0.2) 0%, rgba(59, 130, 246, 0.2) 100%)' : '#141424'; ?>; color:<?php echo $active_tab === 'checkout' ? '#00d4aa' : '#a0a0c0'; ?>; border:1px solid <?php echo $active_tab === 'checkout' ? '#00d4aa' : 'rgba(255,255,255,0.08)'; ?>; padding:6px 14px; border-radius:20px; font-size:12px; font-weight:600; text-decoration:none; display:inline-flex; align-items:center; gap:6px;">
                        <span>🛒</span> Checkout SPA
                    </a>
                    <a href="?page=prontera-spa&tab=sizechart" style="background:<?php echo $active_tab === 'sizechart' ? 'linear-gradient(135deg, rgba(0, 212, 170, 0.2) 0%, rgba(59, 130, 246, 0.2) 100%)' : '#141424'; ?>; color:<?php echo $active_tab === 'sizechart' ? '#00d4aa' : '#a0a0c0'; ?>; border:1px solid <?php echo $active_tab === 'sizechart' ? '#00d4aa' : 'rgba(255,255,255,0.08)'; ?>; padding:6px 14px; border-radius:20px; font-size:12px; font-weight:600; text-decoration:none; display:inline-flex; align-items:center; gap:6px;">
                        <span>📐</span> Tabla de Talles
                    </a>
                    <a href="?page=prontera-spa&tab=pricing" style="background:<?php echo $active_tab === 'pricing' ? 'linear-gradient(135deg, rgba(0, 212, 170, 0.2) 0%, rgba(59, 130, 246, 0.2) 100%)' : '#141424'; ?>; color:<?php echo $active_tab === 'pricing' ? '#00d4aa' : '#a0a0c0'; ?>; border:1px solid <?php echo $active_tab === 'pricing' ? '#00d4aa' : 'rgba(255,255,255,0.08)'; ?>; padding:6px 14px; border-radius:20px; font-size:12px; font-weight:600; text-decoration:none; display:inline-flex; align-items:center; gap:6px;">
                        <span>🎨</span> Precios
                    </a>
                    <a href="?page=prontera-spa&tab=backup" style="background:<?php echo $active_tab === 'backup' ? 'linear-gradient(135deg, rgba(0, 212, 170, 0.2) 0%, rgba(59, 130, 246, 0.2) 100%)' : '#141424'; ?>; color:<?php echo $active_tab === 'backup' ? '#00d4aa' : '#a0a0c0'; ?>; border:1px solid <?php echo $active_tab === 'backup' ? '#00d4aa' : 'rgba(255,255,255,0.08)'; ?>; padding:6px 14px; border-radius:20px; font-size:12px; font-weight:600; text-decoration:none; display:inline-flex; align-items:center; gap:6px;">
                        <span>💾</span> Backups
                    </a>
                </div>
            </div>

            <div class="koux-dashboard-content" style="width:100% !important; max-width:100% !important;">
                <?php if ($active_tab === 'checkout'): ?>
                    <?php Koux_Checkout::render_spa_settings_tab($spa_opts); ?>
                <?php elseif ($active_tab === 'videacao'): ?>
                    <?php Prontera_Videacao::render_admin_tab($spa_opts); ?>
                <?php elseif ($active_tab === 'pixelizado'): ?>
                    <?php Prontera_Pixelizado::render_admin_tab($spa_opts); ?>
                <?php elseif ($active_tab === 'sizechart'): ?>
                    <?php self::render_size_chart_tab($spa_opts); ?>
                <?php elseif ($active_tab === 'pricing'): ?>
                    <?php self::render_pricing_visual_tab($spa_opts); ?>
                <?php elseif ($active_tab === 'backup'): ?>
                    <?php self::render_backup_tab($spa_opts, $import_message, $import_status); ?>
                <?php else: ?>
                    <?php Koux_Catalogo_Beta::render_settings_tab($spa_opts); ?>
                <?php endif; ?>
            </div>
        </div>
        <?php
    }

    private static function render_backup_tab($opts, $import_message = '', $import_status = '') {
        $spa_opts        = get_option(self::SPA_OPT_KEY, self::default_spa_options());
        $sync_opts       = get_option('koux_wc_sync_options', []);
        $price_sync_opts = get_option('koux_price_sync_options', []);
        $sc_map          = get_option('koux_size_chart_category_map', []);

        // Excluir claves API y credenciales privadas del archivo exportado
        if (is_array($spa_opts)) {
            unset($spa_opts['api_key'], $spa_opts['api_secret'], $spa_opts['max_skew_seconds']);
        }
        if (is_array($sync_opts)) {
            unset($sync_opts['api_key'], $sync_opts['api_secret'], $sync_opts['max_skew_seconds']);
        }
        if (is_array($price_sync_opts)) {
            unset($price_sync_opts['api_key'], $price_sync_opts['api_secret']);
        }
        
        $export_payload = [
            '_meta' => [
                'app'         => 'Prontera SPA',
                'version'     => '1.0.0',
                'exported_at' => date('Y-m-d H:i:s'),
                'site_url'    => get_site_url(),
            ],
            'prontera_spa_options'         => $spa_opts,
            'koux_wc_sync_options'         => $sync_opts,
            'koux_price_sync_options'      => $price_sync_opts,
            'koux_size_chart_category_map' => $sc_map,
        ];
        
        $json_export = json_encode($export_payload, JSON_PRETTY_PRINT | JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
        ?>
        <div class="koux-split-container">
            <div class="koux-controls-column" style="flex: 1; min-width: 100%;">
                <div class="card">
                    <h2>💾 Guardar y Cargar Configuraciones (Backup & Restore)</h2>
                    <p style="color:#94a3b8;font-size:13px;margin-bottom:20px;">
                       Exportá toda la apariencia y comportamiento de la SPA (Catálogo, Checkout, Tabla de Talles y Precios) en un archivo JSON seguro.
                       Podés respaldar tu diseño antes de realizar actualizaciones o migrarlo a otra tienda.
                    </p>

                    <?php if (!empty($import_message)): ?>
                        <div style="background: <?php echo $import_status === 'success' ? 'rgba(0, 212, 170, 0.15)' : 'rgba(239, 68, 68, 0.15)'; ?>; border: 1px solid <?php echo $import_status === 'success' ? '#00d4aa' : '#ef4444'; ?>; color: <?php echo $import_status === 'success' ? '#00d4aa' : '#f87171'; ?>; padding: 14px 18px; border-radius: 10px; margin-bottom: 20px; font-weight: 600;">
                            <?php echo esc_html($import_message); ?>
                        </div>
                    <?php endif; ?>

                    <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(400px, 1fr)); gap: 24px;">
                        
                        <!-- Columna Exportar -->
                        <div style="background: #14162a; border: 1px solid rgba(255,255,255,0.08); border-radius: 12px; padding: 20px;">
                            <h3 style="margin-top: 0; color: #00d4aa; font-size: 16px; display: flex; align-items: center; gap: 8px;">
                                <span>📤</span> Exportar Configuración Actual
                            </h3>
                            <p style="color: #94a3b8; font-size: 12px; margin-bottom: 12px;">
                                Copiá este código JSON o descargalo para guardar un respaldo completo de tu tienda SPA.
                            </p>
                            <textarea id="prontera-export-json" readonly style="width: 100%; height: 260px; font-family: monospace; font-size: 11px; background: #0c0d18; color: #a0a0c0; border: 1px solid rgba(255,255,255,0.1); border-radius: 8px; padding: 12px; resize: vertical; margin-bottom: 14px;"><?php echo esc_textarea($json_export); ?></textarea>
                            
                            <div style="display: flex; gap: 10px; flex-wrap: wrap;">
                                <button type="button" onclick="copyPronteraExportJson()" style="background: #00d4aa; color: #000; border: none; border-radius: 8px; padding: 10px 16px; font-weight: 700; font-size: 13px; cursor: pointer; display: inline-flex; align-items: center; gap: 6px;">
                                    <span>📋</span> Copiar al Portapapeles
                                </button>
                                <button type="button" onclick="downloadPronteraExportJson()" style="background: #1a1d30; color: #fff; border: 1px solid rgba(255,255,255,0.15); border-radius: 8px; padding: 10px 16px; font-weight: 600; font-size: 13px; cursor: pointer; display: inline-flex; align-items: center; gap: 6px;">
                                    <span>📥</span> Descargar Archivo JSON
                                </button>
                            </div>
                        </div>

                        <!-- Columna Importar -->
                        <div style="background: #14162a; border: 1px solid rgba(255,255,255,0.08); border-radius: 12px; padding: 20px;">
                            <h3 style="margin-top: 0; color: #3b82f6; font-size: 16px; display: flex; align-items: center; gap: 8px;">
                                <span>📥</span> Restaurar / Cargar Backup
                            </h3>
                            <p style="color: #94a3b8; font-size: 12px; margin-bottom: 12px;">
                                Pegá un código JSON guardado previamente o seleccioná un archivo `.json` de backup.
                            </p>

                            <form method="post" action="?page=prontera-spa&tab=backup" onsubmit="return confirm('¿Estás seguro de que deseas sobrescribir la configuración actual de la SPA con este backup?');">
                                <?php wp_nonce_field('prontera_spa_import_nonce'); ?>
                                <input type="hidden" name="prontera_spa_import_action" value="1">

                                <div style="margin-bottom: 10px;">
                                    <input type="file" id="prontera-import-file-input" accept=".json" style="font-size: 12px; color: #94a3b8;" onchange="loadBackupFile(event)">
                                </div>

                                <textarea id="prontera-import-json" name="prontera_backup_json" placeholder="Pegá aquí el JSON de backup..." style="width: 100%; height: 215px; font-family: monospace; font-size: 11px; background: #0c0d18; color: #38bdf8; border: 1px solid rgba(59,130,246,0.3); border-radius: 8px; padding: 12px; resize: vertical; margin-bottom: 14px;" required></textarea>

                                <button type="submit" style="background: linear-gradient(135deg, #3b82f6 0%, #2563eb 100%); color: #fff; border: none; border-radius: 8px; padding: 10px 20px; font-weight: 700; font-size: 13px; cursor: pointer; display: inline-flex; align-items: center; gap: 6px; box-shadow: 0 4px 14px rgba(59,130,246,0.3);">
                                    <span>🔄</span> Restaurar Configuración Ahora
                                </button>
                            </form>
                        </div>

                    </div>
                </div>
            </div>
        </div>

        <script>
        function copyPronteraExportJson() {
            var txt = document.getElementById('prontera-export-json');
            txt.select();
            txt.setSelectionRange(0, 999999);
            navigator.clipboard.writeText(txt.value).then(function() {
                alert('¡Configuración copiada al portapapeles con éxito!');
            }, function() {
                document.execCommand('copy');
                alert('¡Configuración copiada al portapapeles!');
            });
        }

        function downloadPronteraExportJson() {
            var txt = document.getElementById('prontera-export-json').value;
            var blob = new Blob([txt], { type: 'application/json' });
            var url = URL.createObjectURL(blob);
            var a = document.createElement('a');
            var filename = 'prontera-spa-backup-' + new Date().toISOString().slice(0,10) + '.json';
            a.href = url;
            a.download = filename;
            document.body.appendChild(a);
            a.click();
            document.body.removeChild(a);
            URL.revokeObjectURL(url);
        }

        function loadBackupFile(evt) {
            var file = evt.target.files[0];
            if (!file) return;
            var reader = new FileReader();
            reader.onload = function(e) {
                document.getElementById('prontera-import-json').value = e.target.result;
            };
            reader.readAsText(file);
        }
        </script>
        <?php
    }

    public static function render_admin_dark_styles() {
        ?>
        <style>
            body.wp-admin,
            #wpbody,
            #wpbody-content,
            #wpcontent,
            #wpwrap {
                background-color: #0b0b14 !important;
                color: #e0e0e0 !important;
            }
            .koux-admin-wrap { color: #e2e8f0; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; }
            .koux-admin-wrap .card { background: #121424; border: 1px solid rgba(255,255,255,0.08); border-radius: 14px; padding: 24px; color: #e2e8f0; }
            .koux-admin-wrap h2, .koux-admin-wrap h3 { color: #ffffff; font-weight: 700; }
            .koux-admin-wrap table.form-table th { color: #cbd5e1; }
            .koux-admin-wrap input[type=text], .koux-admin-wrap input[type=number], .koux-admin-wrap input[type=url], .koux-admin-wrap select, .koux-admin-wrap textarea {
                background: #1a1d30; border: 1px solid rgba(255,255,255,0.12); color: #ffffff; border-radius: 8px; padding: 8px 12px;
            }
            .koux-split-container { display: flex; gap: 24px; flex-wrap: wrap; }
            .koux-controls-column { flex: 1; min-width: 320px; }
            .koux-preview-column { width: 380px; min-width: 300px; position: sticky; top: 32px; align-self: flex-start; }
            .koux-preview-card { background: #121424; border: 1px solid rgba(255,255,255,0.08); border-radius: 14px; padding: 20px; }
            .koux-preview-badge { display: inline-block; background: rgba(0, 212, 170, 0.15); color: #00d4aa; padding: 4px 10px; border-radius: 20px; font-size: 11px; font-weight: 700; text-transform: uppercase; margin-bottom: 12px; }
        </style>
        <?php
    }

    private static function render_size_chart_tab($opts) {
        $size_chart_urls = $opts['size_chart_urls'] ?? [];
        $btn_text  = $opts['size_chart_button_text'] ?? '📐 Tabla de Talles';
        $btn_color = $opts['size_chart_button_text_color'] ?? '#000000';
        $btn_bg    = $opts['size_chart_button_bg_color'] ?? '#eeee22';
        $categories = get_terms([
            'taxonomy'   => 'product_cat',
            'hide_empty' => false,
            'orderby'    => 'name',
            'order'      => 'ASC',
        ]);
        ?>
        <div class="koux-split-container">
            <div class="koux-controls-column">
                <div class="card">
                    <h2>📐 Tabla de Talles — Configuración</h2>
                    <p style="color:#94a3b8;font-size:13px;margin-bottom:20px;">
                       Asigná una imagen de guía de talles a cada categoría de producto. 
                       Si una categoría tiene una URL configurada, se mostrará el botón en la ficha individual de producto.
                    </p>

                    <form method="post" action="options.php">
                        <?php settings_fields(self::SPA_OPT_GROUP); ?>

                        <h3>🎨 Personalización del Botón</h3>
                        <table class="form-table" role="presentation">
                            <tr>
                                <th scope="row"><label for="size_chart_button_text">Texto del botón</label></th>
                                <td>
                                    <input type="text"
                                        name="<?php echo esc_attr(self::SPA_OPT_KEY); ?>[size_chart_button_text]"
                                        id="size_chart_button_text"
                                        value="<?php echo esc_attr($btn_text); ?>"
                                        oninput="document.getElementById('size-chart-live-btn').innerText = this.value || '📐 Tabla de Talles';" />
                                </td>
                            </tr>
                            <tr>
                                <th scope="row"><label for="size_chart_button_text_color">Color del texto</label></th>
                                <td>
                                    <input type="color"
                                        name="<?php echo esc_attr(self::SPA_OPT_KEY); ?>[size_chart_button_text_color]"
                                        id="size_chart_button_text_color"
                                        value="<?php echo esc_attr($btn_color); ?>"
                                        oninput="document.getElementById('size-chart-live-btn').style.color = this.value;" />
                                </td>
                            </tr>
                            <tr>
                                <th scope="row"><label for="size_chart_button_bg_color">Color de fondo</label></th>
                                <td>
                                    <input type="color"
                                        name="<?php echo esc_attr(self::SPA_OPT_KEY); ?>[size_chart_button_bg_color]"
                                        id="size_chart_button_bg_color"
                                        value="<?php echo esc_attr($btn_bg); ?>"
                                        oninput="document.getElementById('size-chart-live-btn').style.backgroundColor = this.value;" />
                                </td>
                            </tr>
                        </table>

                        <h3 style="margin-top:30px;">📂 Tabla de Talles por Categoría</h3>
                        <?php if (is_wp_error($categories) || empty($categories)): ?>
                            <div class="notice notice-warning">
                                <p>No se encontraron categorías de producto. Asegurate de que WooCommerce esté activo.</p>
                            </div>
                        <?php else: ?>
                            <table class="widefat striped" style="border-radius:10px;overflow:hidden;margin-bottom:20px;">
                                <thead>
                                    <tr>
                                        <th style="width:35%;">Categoría</th>
                                        <th>Tabla de Talles Asignada</th>
                                    </tr>
                                </thead>
                                <tbody>
                                    <?php foreach ($categories as $cat):
                                        $cat_id = $cat->term_id;
                                        $current_url = $size_chart_urls[$cat_id] ?? '';
                                        $preset_val = 'custom';
                                        if ($current_url === 'none') {
                                            $preset_val = 'none';
                                        } elseif ($current_url === 'html_masculino' || strpos($current_url, 'Masculina') !== false) {
                                            $preset_val = 'html_masculino';
                                        } elseif ($current_url === 'html_ramona' || strpos($current_url, 'Ramona') !== false) {
                                            $preset_val = 'html_ramona';
                                        } elseif (empty($current_url)) {
                                            $cat_name_lower = strtolower($cat->name);
                                            if (strpos($cat_name_lower, 'hombre') !== false || strpos($cat_name_lower, 'masculin') !== false) {
                                                $preset_val = 'html_masculino';
                                                $current_url = 'html_masculino';
                                            } elseif (strpos($cat_name_lower, 'ramona') !== false || strpos($cat_name_lower, 'femenin') !== false || strpos($cat_name_lower, 'mujer') !== false) {
                                                $preset_val = 'html_ramona';
                                                $current_url = 'html_ramona';
                                            } else {
                                                $preset_val = 'none';
                                                $current_url = 'none';
                                            }
                                        }
                                    ?>
                                    <tr>
                                        <td>
                                            <strong><?php echo esc_html($cat->name); ?></strong>
                                            <br><small style="color:#64748b;">ID: <?php echo intval($cat_id); ?> | <?php echo intval($cat->count); ?> prods</small>
                                        </td>
                                        <td>
                                            <select style="margin-bottom:6px;width:100%;max-width:340px;background:#1e2238;color:#fff;border:1px solid rgba(255,255,255,0.12);border-radius:6px;padding:6px 10px;" onchange="
                                                var input = document.getElementById('sc_input_<?php echo intval($cat_id); ?>');
                                                if (this.value !== 'custom') { input.value = this.value; }
                                            ">
                                                <option value="html_masculino" <?php selected($preset_val, 'html_masculino'); ?>>👔 Masculino (Tabla HTML Elegante)</option>
                                                <option value="html_ramona" <?php selected($preset_val, 'html_ramona'); ?>>👗 Femenino — Modelo Ramona (Tabla HTML Elegante)</option>
                                                <option value="none" <?php selected($preset_val, 'none'); ?>>🚫 Ninguna (Sin Tabla de Talles)</option>
                                                <option value="custom" <?php selected($preset_val, 'custom'); ?>>🖼️ URL de Imagen / HTML Personalizado</option>
                                            </select>
                                            <br>
                                            <input type="text"
                                                id="sc_input_<?php echo intval($cat_id); ?>"
                                                name="<?php echo esc_attr(self::SPA_OPT_KEY); ?>[size_chart_urls][<?php echo intval($cat_id); ?>]"
                                                value="<?php echo esc_attr($current_url); ?>"
                                                placeholder="html_masculino, html_ramona o https://..." style="width:100%;max-width:340px;" />
                                        </td>
                                    </tr>
                                    <?php endforeach; ?>
                                </tbody>
                            </table>
                        <?php endif; ?>

                        <?php submit_button('Guardar Tablas de Talles'); ?>
                    </form>
                </div>
            </div>

            <div class="koux-preview-column">
                <div class="koux-preview-card">
                    <div class="koux-preview-badge">
                        <span>✨ Previsualización en Vivo</span>
                    </div>
                    <p style="font-size:12px;color:#94a3b8;margin-bottom:16px;">
                        Así es exactamente como se verá el botón en la ficha individual de tu producto en WooCommerce / Prontera SPA:
                    </p>

                    <div class="koux-preview-canvas" style="background:#131525;padding:24px;border-radius:14px;border:1px solid rgba(255,255,255,0.08);">
                        <div style="width:100%;max-width:320px;background:#0d0e1a;border-radius:12px;padding:16px;border:1px solid rgba(255,255,255,0.05);text-align:left;">
                            <div style="width:100%;height:140px;background:#1a1d30;border-radius:8px;display:flex;align-items:center;justify-content:center;color:#64748b;font-size:32px;margin-bottom:12px;">
                                👕
                            </div>
                            <div style="font-weight:700;color:#ffffff;font-size:15px;margin-bottom:4px;">Campera de Cuero Koux</div>
                            <div style="color:#00d4aa;font-weight:700;font-size:16px;margin-bottom:12px;">$ 185.000 <span style="font-size:12px;color:#64748b;font-weight:normal;">(en efectivo)</span></div>
                            
                            <button type="button" id="size-chart-live-btn" style="width:100%;padding:12px;background:<?php echo esc_attr($btn_bg); ?>;color:<?php echo esc_attr($btn_color); ?>;border:none;border-radius:10px;font-weight:700;font-size:13px;cursor:pointer;transition:all 0.2s ease;box-shadow:0 4px 14px rgba(0,0,0,0.2);">
                                <?php echo esc_html($btn_text); ?>
                            </button>
                        </div>
                    </div>
                </div>
            </div>
        </div>
        <?php
    }

    private static function ensure_default_size_charts() {
        $opts = self::get_spa_options();
        $size_chart_urls = $opts['size_chart_urls'] ?? [];
        if (!empty($size_chart_urls)) return;

        $defaults = [
            'femenina'  => 'html_ramona',
            'ramona'    => 'html_ramona',
            'mujer'     => 'html_ramona',
            'masculina' => 'html_masculino',
            'hombre'    => 'html_masculino',
        ];

        foreach ($defaults as $slug => $url) {
            $term = get_term_by('slug', $slug, 'product_cat');
            if ($term && !is_wp_error($term)) {
                $size_chart_urls[$term->term_id] = $url;
            }
        }

        if (!empty($size_chart_urls)) {
            $opts['size_chart_urls'] = $size_chart_urls;
            update_option(self::SPA_OPT_KEY, $opts);
        }
    }

    public static function render_size_chart_button() {
        if (!is_product()) return;

        $product = wc_get_product();
        if (!$product) return;

        $opts = self::get_spa_options();
        $size_chart_urls = $opts['size_chart_urls'] ?? [];
        if (empty($size_chart_urls)) return;

        $cat_ids = $product->get_category_ids();
        $image_url = '';
        foreach ($cat_ids as $cat_id) {
            if (!empty($size_chart_urls[$cat_id])) {
                $image_url = $size_chart_urls[$cat_id];
                break;
            }
        }

        if (empty($image_url)) return;

        $btn_text = $opts['size_chart_button_text'] ?? '📐 Tabla de Talles';
        ?>
        <div class="koux-size-chart-wrapper">
            <button type="button" class="koux-size-chart-btn" data-size-chart-url="<?php echo esc_attr($image_url); ?>">
                <?php echo esc_html($btn_text); ?>
            </button>
        </div>
        <div class="clearfix"></div>
        <?php
    }

    public static function enqueue_size_chart_styles() {
        if (!is_product()) return;

        $opts = self::get_spa_options();
        $btn_color = $opts['size_chart_button_text_color'] ?? '#000000';
        $btn_bg    = $opts['size_chart_button_bg_color'] ?? '#eeee22';
        $btn_hover = self::darken_hex_color($btn_bg, 20);

        wp_register_style('koux-size-chart', false);
        wp_enqueue_style('koux-size-chart');
        wp_add_inline_style('koux-size-chart', '
            .koux-size-chart-wrapper { margin: 12px 0; }
            .koux-size-chart-btn {
                display: inline-block; padding: 10px 20px; background: ' . $btn_bg . '; color: ' . $btn_color . ';
                border: none; border-radius: 5px; cursor: pointer; font-size: 15px; font-weight: 600; transition: background 0.2s;
            }
            .koux-size-chart-btn:hover { background: ' . $btn_hover . '; }
            .koux-sc-overlay {
                display: none; position: fixed; top: 0; left: 0; right: 0; bottom: 0;
                background: rgba(0,0,0,0.75); z-index: 99999; justify-content: center; align-items: center; padding: 20px;
            }
            .koux-sc-overlay.koux-sc-visible { display: flex; }
            .koux-sc-modal {
                position: relative; background: #fff; border-radius: 8px; max-width: 90vw; max-height: 90vh; overflow: auto;
                box-shadow: 0 20px 60px rgba(0,0,0,0.3); animation: kouxScFadeIn 0.2s ease;
            }
            @keyframes kouxScFadeIn { from { opacity: 0; transform: scale(0.95); } to { opacity: 1; transform: scale(1); } }
            .koux-sc-close {
                position: absolute; top: 10px; right: 14px; background: rgba(0,0,0,0.6); color: #fff; border: none;
                border-radius: 50%; width: 32px; height: 32px; font-size: 18px; line-height: 30px; cursor: pointer; z-index: 2; text-align: center;
            }
            .koux-sc-close:hover { background: rgba(0,0,0,0.85); }
            .koux-sc-modal img { display: block; max-width: 100%; height: auto; border-radius: 8px; }
        ');
    }

    private static function darken_hex_color($hex, $amount = 20) {
        $hex = ltrim($hex, '#');
        if (strlen($hex) === 3) {
            $hex = $hex[0] . $hex[0] . $hex[1] . $hex[1] . $hex[2] . $hex[2];
        }
        $r = max(0, hexdec(substr($hex, 0, 2)) - $amount);
        $g = max(0, hexdec(substr($hex, 2, 2)) - $amount);
        $b = max(0, hexdec(substr($hex, 4, 2)) - $amount);
        return '#' . sprintf('%02x%02x%02x', $r, $g, $b);
    }

    public static function render_size_chart_modal() {
        if (!is_product()) return;
        ?>
        <script>
        (function() {
            var btns = document.querySelectorAll('.koux-size-chart-btn');
            btns.forEach(function(btn) {
                btn.addEventListener('click', function() {
                    var url = this.getAttribute('data-size-chart-url');
                    if (url && typeof window.openSizeChartModal === 'function') {
                        window.openSizeChartModal(url);
                    }
                });
            });
        })();
        </script>
        <?php
    }

    public static function shortcode_tabla_talles($atts) {
        $atts = shortcode_atts([
            'titulo' => 'Tabla de Medidas',
            'tipo'   => 'estandar',
        ], $atts, 'koux_tabla_talles');

        ob_start();
        ?>
        <div class="koux-size-guide-modal-content">
            <div class="koux-size-guide-header" style="display:flex; justify-content:space-between; align-items:center; margin-bottom:14px;">
                <h3 class="koux-sg-title" style="margin:0; font-size:18px; font-weight:800; color:#fff;"><?php echo esc_html($atts['titulo']); ?></h3>
                <div class="koux-sg-unit-toggle" style="display:flex; gap:6px; background:rgba(255,255,255,0.08); padding:3px; border-radius:20px;">
                    <button type="button" class="koux-sg-unit-btn active" data-unit="cm" style="background:#c9a84c; color:#000; font-weight:800; border:none; padding:4px 12px; border-radius:16px; cursor:pointer; font-size:12px;">CM</button>
                    <button type="button" class="koux-sg-unit-btn" data-unit="in" style="background:transparent; color:#fff; font-weight:600; border:none; padding:4px 12px; border-radius:16px; cursor:pointer; font-size:12px;">IN</button>
                </div>
            </div>
            <div class="koux-size-table-responsive" style="overflow-x:auto;">
                <table class="koux-size-table" data-current-unit="cm" style="width:100%; border-collapse:collapse; text-align:center; font-size:14px; color:#e0e0e0;">
                    <thead>
                        <tr style="border-bottom:2px solid rgba(255,255,255,0.15); color:#fff; font-weight:700;">
                            <th style="padding:10px;">Talle</th>
                            <th style="padding:10px;">Ancho</th>
                            <th style="padding:10px;">Alto</th>
                            <th style="padding:10px;">Profundidad</th>
                        </tr>
                    </thead>
                    <tbody>
                        <tr style="border-bottom:1px solid rgba(255,255,255,0.06);"><td style="padding:10px; font-weight:800; color:var(--cb-accent, #c9a84c);">S</td><td style="padding:10px;" data-cm="20 cm" data-in="7.8 in">20 cm</td><td style="padding:10px;" data-cm="14 cm" data-in="5.5 in">14 cm</td><td style="padding:10px;" data-cm="5 cm" data-in="2.0 in">5 cm</td></tr>
                        <tr style="border-bottom:1px solid rgba(255,255,255,0.06);"><td style="padding:10px; font-weight:800; color:var(--cb-accent, #c9a84c);">M</td><td style="padding:10px;" data-cm="22 cm" data-in="8.6 in">22 cm</td><td style="padding:10px;" data-cm="16 cm" data-in="6.3 in">16 cm</td><td style="padding:10px;" data-cm="6 cm" data-in="2.3 in">6 cm</td></tr>
                        <tr style="border-bottom:1px solid rgba(255,255,255,0.06);"><td style="padding:10px; font-weight:800; color:var(--cb-accent, #c9a84c);">L</td><td style="padding:10px;" data-cm="25 cm" data-in="9.8 in">25 cm</td><td style="padding:10px;" data-cm="18 cm" data-in="7.0 in">18 cm</td><td style="padding:10px;" data-cm="7 cm" data-in="2.7 in">7 cm</td></tr>
                        <tr style="border-bottom:1px solid rgba(255,255,255,0.06);"><td style="padding:10px; font-weight:800; color:var(--cb-accent, #c9a84c);">XL</td><td style="padding:10px;" data-cm="28 cm" data-in="11.0 in">28 cm</td><td style="padding:10px;" data-cm="20 cm" data-in="7.8 in">20 cm</td><td style="padding:10px;" data-cm="8 cm" data-in="3.1 in">8 cm</td></tr>
                    </tbody>
                </table>
            </div>
            <p class="koux-sg-tip" style="margin-top:12px; font-size:12px; opacity:0.6; text-align:center;">💡 Medidas tomadas sobre superficie plana sin estirar.</p>
        </div>
        <?php
        return ob_get_clean();
    }

    private static function render_pricing_visual_tab($spa_opts) {
        $comb = get_option('koux_wc_sync_options', []);
        $cash_label   = $spa_opts['pricing_cash_label'] ?? 'en efectivo';
        $inst_prefix  = $spa_opts['pricing_installment_prefix'] ?? 'pagos de';
        $total_prefix = $spa_opts['pricing_total_prefix'] ?? '(';
        $total_suffix = $spa_opts['pricing_total_suffix'] ?? ')';
        $cash_color   = $spa_opts['pricing_cash_color'] ?? '#a8f0c6';
        $inst_color   = $spa_opts['pricing_installment_color'] ?? '#FFD700';
        $text_color   = $spa_opts['pricing_text_color'] ?? '#ffffff';
        $factor       = floatval($comb['pricing_inflation_factor'] ?? 1.42857);
        $installments = intval($comb['pricing_installments'] ?? 6);
        $currency     = function_exists('get_woocommerce_currency_symbol') ? get_woocommerce_currency_symbol() : '$';
        
        $precio_ejemplo = 10000;
        $precio_mp_ejemplo = $precio_ejemplo * $factor;
        $cuota_ejemplo = $precio_mp_ejemplo / max(1, $installments);
        ?>
        <div class="koux-split-container">
            <div class="koux-controls-column">
                <div class="card">
                    <h2>🎨 Precios & Estilos Visuales</h2>
                    <p style="color:#94a3b8;font-size:13px;margin-bottom:20px;">
                        Personalización estética de etiquetas, cuotas y colores de precios en la tienda y catálogo SPA.
                    </p>

                    <form method="post" action="options.php">
                        <?php settings_fields(self::SPA_OPT_GROUP); ?>

                        <h3>🎨 Formato y Colores en Tienda</h3>
                        <table class="form-table" role="presentation">
                            <tr>
                                <th scope="row"><label for="pricing_cash_label">Texto "en efectivo"</label></th>
                                <td>
                                    <input name="<?php echo esc_attr(self::SPA_OPT_KEY); ?>[pricing_cash_label]" id="pricing_cash_label"
                                           type="text" value="<?php echo esc_attr($cash_label); ?>" 
                                           oninput="document.getElementById('live-cash-label').innerText = ' ' + this.value;" />
                                </td>
                            </tr>
                            <tr>
                                <th scope="row"><label for="pricing_installment_prefix">Texto antes de cuota</label></th>
                                <td>
                                    <input name="<?php echo esc_attr(self::SPA_OPT_KEY); ?>[pricing_installment_prefix]" id="pricing_installment_prefix"
                                           type="text" value="<?php echo esc_attr($inst_prefix); ?>" 
                                           oninput="document.getElementById('live-inst-prefix').innerText = ' ' + this.value + ' ';" />
                                </td>
                            </tr>
                            <tr>
                                <th scope="row"><label for="pricing_total_prefix">Prefijo del total</label></th>
                                <td>
                                    <input name="<?php echo esc_attr(self::SPA_OPT_KEY); ?>[pricing_total_prefix]" id="pricing_total_prefix"
                                           type="text" value="<?php echo esc_attr($total_prefix); ?>" 
                                           oninput="document.getElementById('live-total-prefix').innerText = this.value;" />
                                </td>
                            </tr>
                            <tr>
                                <th scope="row"><label for="pricing_total_suffix">Sufijo del total</label></th>
                                <td>
                                    <input name="<?php echo esc_attr(self::SPA_OPT_KEY); ?>[pricing_total_suffix]" id="pricing_total_suffix"
                                           type="text" value="<?php echo esc_attr($total_suffix); ?>" 
                                           oninput="document.getElementById('live-total-suffix').innerText = this.value;" />
                                </td>
                            </tr>
                            <tr>
                                <th scope="row"><label for="pricing_cash_color">Color del precio en efectivo</label></th>
                                <td>
                                    <input name="<?php echo esc_attr(self::SPA_OPT_KEY); ?>[pricing_cash_color]" id="pricing_cash_color"
                                           type="color" value="<?php echo esc_attr($cash_color); ?>" 
                                           oninput="document.getElementById('live-cash-price').style.color = this.value;" />
                                </td>
                            </tr>
                            <tr>
                                <th scope="row"><label for="pricing_installment_color">Color de las cuotas</label></th>
                                <td>
                                    <input name="<?php echo esc_attr(self::SPA_OPT_KEY); ?>[pricing_installment_color]" id="pricing_installment_color"
                                           type="color" value="<?php echo esc_attr($inst_color); ?>" 
                                           oninput="document.getElementById('live-inst-price').style.color = this.value;" />
                                </td>
                            </tr>
                            <tr>
                                <th scope="row"><label for="pricing_text_color">Color texto complementario</label></th>
                                <td>
                                    <input name="<?php echo esc_attr(self::SPA_OPT_KEY); ?>[pricing_text_color]" id="pricing_text_color"
                                           type="color" value="<?php echo esc_attr($text_color); ?>" 
                                           oninput="document.querySelectorAll('.live-text-color').forEach(el => el.style.color = this.value);" />
                                </td>
                            </tr>
                        </table>

                        <?php submit_button('Guardar Estilos de Precios'); ?>
                    </form>
                </div>
            </div>

            <div class="koux-preview-column">
                <div class="koux-preview-card">
                    <div class="koux-preview-badge">
                        <span>👁️ Previsualización de Precios en Tienda</span>
                    </div>
                    <p style="font-size:12px;color:#94a3b8;margin-bottom:16px;">
                        Así se formateará el bloque de precios en tus productos individuales y catálogo:
                    </p>

                    <div class="koux-preview-canvas" style="background:#0a0b14;padding:24px;border-radius:14px;border:1px solid rgba(255,255,255,0.08);align-items:flex-start;">
                        <div style="background:#121424;padding:20px;border-radius:12px;width:100%;box-sizing:border-box;border:1px solid rgba(255,255,255,0.05);">
                            <span style="display:block;margin-bottom:6px;">
                                <strong id="live-cash-price" style="color:<?php echo esc_attr($cash_color); ?>;font-weight:700;font-size:24px;">
                                    <?php echo $currency . self::pricing_format_number($precio_ejemplo); ?>
                                </strong>
                                <span class="live-text-color" id="live-cash-label" style="font-size:16px;font-weight:400;color:<?php echo esc_attr($text_color); ?>;">
                                    <?php echo ' ' . esc_html($cash_label); ?>
                                </span>
                            </span>

                            <span style="display:block;font-size:16px;">
                                <strong id="live-inst-price" style="color:<?php echo esc_attr($inst_color); ?>;font-weight:700;">
                                    <?php echo esc_html($installments); ?><span id="live-inst-prefix"><?php echo ' ' . esc_html($inst_prefix) . ' '; ?></span><?php echo $currency . self::pricing_format_number($cuota_ejemplo); ?>
                                </strong>
                                <i class="live-text-color" style="font-style:italic;font-weight:400;color:<?php echo esc_attr($text_color); ?>;">
                                    <span id="live-total-prefix"><?php echo esc_html($total_prefix); ?></span><?php echo $currency . self::pricing_format_number($precio_mp_ejemplo); ?><span id="live-total-suffix"><?php echo esc_html($total_suffix); ?></span>
                                </i>
                            </span>
                            
                            <p style="color:#64748b;font-size:12px;margin-top:12px;margin-bottom:0;">
                                💡 Calculado dinámicamente para un producto base de <?php echo $currency . self::pricing_format_number($precio_ejemplo); ?>.
                            </p>
                        </div>
                    </div>
                </div>
            </div>
        </div>
        <?php
    }

    public static function is_wholesale_mode() {
        if (class_exists('KouxFlexible_WC_Integration') && is_callable(['KouxFlexible_WC_Integration', 'is_wholesale_mode'])) {
            return KouxFlexible_WC_Integration::is_wholesale_mode();
        }
        $val = get_query_var('koux_wholesale');
        return $val === '1' || $val === true || $val === 1;
    }

    public static function pricing_format_price_html($price_html, $product) {
        if (self::is_wholesale_mode()) return $price_html;
        if (is_admin() || !$product || !$product->is_purchasable()) return $price_html;

        $opts = self::get_spa_options();
        $biz_opts = get_option('koux_wc_sync_options', []);
        $factor = floatval($biz_opts['pricing_inflation_factor'] ?? 1.42857);
        if ($factor <= 0) $factor = 1.42857;
        $installments = max(1, intval($biz_opts['pricing_installments'] ?? 6));
        $cash_label = $opts['pricing_cash_label'] ?? 'en efectivo';
        $installment_prefix = $opts['pricing_installment_prefix'] ?? 'pagos de';
        $total_prefix = $opts['pricing_total_prefix'] ?? '(';
        $total_suffix = $opts['pricing_total_suffix'] ?? ')';

        $precio_efectivo = (float) $product->get_price();
        $precio_mp = $precio_efectivo * $factor;
        $valor_cuota = $precio_mp / $installments;
        $currency = function_exists('get_woocommerce_currency_symbol') ? get_woocommerce_currency_symbol() : '$';

        return sprintf(
            '<span class="woocommerce-Price-amount amount" style="display: block;">
                <span class="full-price-row" style="display: block; margin-bottom: 4px;">
                    <strong style="color: %s !important; font-weight: 700 !important; font-size: 24px;">%s%s</strong>
                    <span class="koux-cash-label" style="font-size: 16px; font-weight: 400; color: %s;">%s</span>
                </span>
                <span class="installment-info-row" style="display: block; font-size: 16px;">
                    <strong style="color: %s !important; font-weight: 700 !important;">%d %s %s%s</strong>
                    <i class="koux-installment-total" style="font-style: italic; font-weight: 400; color: %s;">%s%s%s%s</i>
                </span>
            </span>',
            esc_attr($opts['pricing_cash_color'] ?? '#a8f0c6'),
            $currency,
            self::pricing_format_number($precio_efectivo),
            esc_attr($opts['pricing_text_color'] ?? '#ffffff'),
            esc_html($cash_label),
            esc_attr($opts['pricing_installment_color'] ?? '#FFD700'),
            $installments,
            esc_html($installment_prefix),
            $currency,
            self::pricing_format_number($valor_cuota),
            esc_attr($opts['pricing_text_color'] ?? '#ffffff'),
            esc_html($total_prefix),
            $currency,
            self::pricing_format_number($precio_mp),
            esc_html($total_suffix)
        );
    }

    public static function pricing_enqueue_styles() {
        $opts = self::get_spa_options();
        $cash_color = esc_attr($opts['pricing_cash_color'] ?? '#a8f0c6');
        $installment_color = esc_attr($opts['pricing_installment_color'] ?? '#FFD700');
        $text_color = esc_attr($opts['pricing_text_color'] ?? '#ffffff');

        echo "<style id='prontera-pricing-custom-css'>
            .woocommerce-Price-amount.amount { display: block !important; }
            .full-price-row strong { color: {$cash_color} !important; }
            .installment-info-row strong { color: {$installment_color} !important; }
            .full-price-row span, .installment-info-row i { color: {$text_color} !important; }
        </style>";
    }

    public static function pricing_variation_script() {
        if (self::is_wholesale_mode()) return;
        if (!is_product()) return;

        $opts = self::get_spa_options();
        $biz_opts = get_option('koux_wc_sync_options', []);
        $factor = floatval($biz_opts['pricing_inflation_factor'] ?? 1.42857);
        if ($factor <= 0) $factor = 1.42857;
        $installments = max(1, intval($biz_opts['pricing_installments'] ?? 6));
        $cash_label = esc_js($opts['pricing_cash_label'] ?? 'en efectivo');
        $installment_prefix = esc_js($opts['pricing_installment_prefix'] ?? 'pagos de');
        $total_prefix = esc_js($opts['pricing_total_prefix'] ?? '(');
        $total_suffix = esc_js($opts['pricing_total_suffix'] ?? ')');
        $cash_color = esc_js($opts['pricing_cash_color'] ?? '#a8f0c6');
        $installment_color = esc_js($opts['pricing_installment_color'] ?? '#FFD700');
        $text_color = esc_js($opts['pricing_text_color'] ?? '#ffffff');
        $currency = function_exists('get_woocommerce_currency_symbol') ? get_woocommerce_currency_symbol() : '$';

        ?>
        <script>
        jQuery(document).ready(function($) {
            $(document).on('found_variation', function(event, variation) {
                var precioEfectivo = variation.display_price;
                var precioMP = precioEfectivo * <?php echo $factor; ?>;
                var cuota = precioMP / <?php echo $installments; ?>;
                var currency = '<?php echo $currency; ?>';

                var formatNumber = function(num) {
                    return Math.round(num).toLocaleString('es-ES');
                };

                var htmlString =
                    '<span class="full-price-row" style="display: block; margin-bottom: 4px;">' +
                        '<strong style="color: <?php echo $cash_color; ?> !important; font-weight: 700 !important; font-size: 24px;">' +
                            currency + formatNumber(precioEfectivo) +
                        '</strong> ' +
                        '<span class="koux-cash-label" style="font-size: 16px; font-weight: 400; color: <?php echo $text_color; ?>;"><?php echo $cash_label; ?></span>' +
                    '</span>' +
                    '<span class="installment-info-row" style="display: block; font-size: 16px;">' +
                        '<strong style="color: <?php echo $installment_color; ?> !important; font-weight: 700 !important;">' +
                            '<?php echo $installments; ?> <?php echo $installment_prefix; ?> ' + currency + formatNumber(cuota) +
                        '</strong> ' +
                        '<i class="koux-installment-total" style="font-style: italic; font-weight: 400; color: <?php echo $text_color; ?>;">' +
                            '<?php echo $total_prefix; ?>' + currency + formatNumber(precioMP) + '<?php echo $total_suffix; ?>' +
                        '</i>' +
                    '</span>';

                $('.woocommerce-Price-amount.amount').html(htmlString);
            });
        });
        </script>
        <?php
    }

    private static function pricing_format_number($number) {
        return number_format((float) $number, 0, ',', '.');
    }
}

Prontera_Plugin::init();
