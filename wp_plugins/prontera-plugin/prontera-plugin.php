<?php
/**
 * Plugin Name: Prontera Plugin (Theme & Frontend Experience) v1
 * Description: Motor visual y de experiencia frontend para Prontera (Catálogo Beta Snap-Scroll, SPA Engine, KouxCheckout visual, Size Chart & Theme Wizard).
 * Version: 1.9.0
 * Author: Prontera / Koux Argentina
 */

if (!defined('ABSPATH')) { exit; }

// ─── Direct Inclusions of Prontera Frontend Modules ───
require_once __DIR__ . '/includes/class-catalogo-beta.php';
require_once __DIR__ . '/includes/class-koux-checkout.php';
require_once __DIR__ . '/includes/class-prontera-videacao.php';
require_once __DIR__ . '/includes/class-prontera-pixelizado.php';
require_once __DIR__ . '/includes/class-prontera-nosotros.php';
require_once __DIR__ . '/includes/class-prontera-theme-wizard.php';
require_once __DIR__ . '/includes/class-prontera-analytics.php';

class Prontera_Plugin {
    const VERSION       = '1.9.0';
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

        // WooCommerce Wholesale Price Filters
        add_filter('woocommerce_product_get_price', [__CLASS__, 'wholesale_product_get_price'], 999, 2);
        add_filter('woocommerce_product_get_regular_price', [__CLASS__, 'wholesale_product_get_price'], 999, 2);
        add_filter('woocommerce_product_get_sale_price', [__CLASS__, 'wholesale_product_get_price'], 999, 2);
        add_filter('woocommerce_get_price_html', [__CLASS__, 'wholesale_format_price_html'], 1000, 2);
        add_filter('woocommerce_available_variation', [__CLASS__, 'wholesale_available_variation'], 999, 3);

        // Direct cache purge handler
        add_action('init', function() {
            if (isset($_GET['koux_force_purge'])) {
                self::purge_all_cache();
                echo "PURGED_COMPLETELY";
                exit;
            }
        }, 1);

        // Cache purge AJAX & direct hook (LiteSpeed, Hostinger CDN, WP Cache) - Protected (Admin only)
        add_action('wp_ajax_prontera_purge_cache', [__CLASS__, 'ajax_purge_cache']);
        add_action('init', [__CLASS__, 'handle_direct_cache_purge'], 1);

        // Initialize sub-modules
        Koux_Catalogo_Beta::init();
        Koux_Checkout::init();
        Prontera_Videacao::init();
        Prontera_Pixelizado::init();
        Prontera_Nosotros::init();
        Prontera_Theme_Wizard::init();
        Prontera_Analytics::init();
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

        add_submenu_page(
            'prontera-spa',
            'Catálogo SPA',
            '🛍️ Catálogo SPA',
            'manage_woocommerce',
            'prontera-spa',
            [__CLASS__, 'render_spa_page']
        );

        add_submenu_page(
            'prontera-spa',
            'Editor de Categorías y Páginas del Header',
            '🏷️ Editor Categorías & Páginas',
            'manage_woocommerce',
            'prontera-spa-categories',
            [__CLASS__, 'render_spa_categories_page']
        );

        add_submenu_page(
            'prontera-spa',
            'Logos y Marca (Desktop y Móvil)',
            '🖼️ Logos & Marca',
            'manage_woocommerce',
            'prontera-spa-logo',
            [__CLASS__, 'render_spa_logo_page']
        );

        add_submenu_page(
            'prontera-spa',
            'Checkout Koux',
            '🛒 Checkout',
            'manage_woocommerce',
            'prontera-spa-checkout',
            [__CLASS__, 'render_spa_checkout_page']
        );

        add_submenu_page(
            'prontera-spa',
            'Tabla de Talles',
            '📐 Talles',
            'manage_woocommerce',
            'prontera-spa-sizechart',
            [__CLASS__, 'render_spa_sizechart_page']
        );

        add_submenu_page(
            'prontera-spa',
            'Precios y Cuotas',
            '💳 Precios',
            'manage_woocommerce',
            'prontera-spa-pricing',
            [__CLASS__, 'render_spa_pricing_page']
        );

        add_submenu_page(
            'prontera-spa',
            'Portal Mayorista KOUX',
            '🏬 Portal Mayorista',
            'manage_woocommerce',
            'prontera-spa-wholesale',
            [__CLASS__, 'render_spa_wholesale_page']
        );

        add_submenu_page(
            'prontera-spa',
            'Videacao (Videos)',
            '🎥 Videos',
            'manage_woocommerce',
            'prontera-spa-videacao',
            [__CLASS__, 'render_spa_videacao_page']
        );

        add_submenu_page(
            'prontera-spa',
            'Pixelizado (Fotos)',
            '📸 Fotos',
            'manage_woocommerce',
            'prontera-spa-pixelizado',
            [__CLASS__, 'render_spa_pixelizado_page']
        );

        add_submenu_page(
            'prontera-spa',
            'Nosotros & Equipo',
            '👥 Nosotros',
            'manage_woocommerce',
            'prontera-spa-nosotros',
            [__CLASS__, 'render_spa_nosotros_page']
        );

        add_submenu_page(
            'prontera-spa',
            'Temas y Wizard',
            '🪄 Temas & Wizard',
            'manage_woocommerce',
            'prontera-spa-themewizard',
            [__CLASS__, 'render_spa_themewizard_page']
        );

        add_submenu_page(
            'prontera-spa',
            'Telemetría & Analytics',
            '📊 Analytics',
            'manage_woocommerce',
            'prontera-spa-analytics',
            [__CLASS__, 'render_spa_analytics_page']
        );

        add_submenu_page(
            'prontera-spa',
            'Backups y Resguardos',
            '💾 Backups',
            'manage_woocommerce',
            'prontera-spa-backup',
            [__CLASS__, 'render_spa_backup_page']
        );
    }

    public static function render_spa_analytics_page() {
        self::render_spa_page('analytics');
    }

    public static function render_spa_categories_page() {
        self::render_spa_page('catalogo', 'categories');
    }

    public static function render_spa_logo_page() {
        self::render_spa_page('catalogo', 'logo');
    }

    public static function render_spa_checkout_page() {
        self::render_spa_page('checkout');
    }

    public static function render_spa_sizechart_page() {
        self::render_spa_page('sizechart');
    }

    public static function render_spa_pricing_page() {
        self::render_spa_page('pricing');
    }

    public static function render_spa_wholesale_page() {
        self::render_spa_page('wholesale');
    }

    public static function render_spa_videacao_page() {
        self::render_spa_page('videacao');
    }

    public static function render_spa_pixelizado_page() {
        self::render_spa_page('pixelizado');
    }

    public static function render_spa_nosotros_page() {
        self::render_spa_page('nosotros');
    }

    public static function render_spa_themewizard_page() {
        self::render_spa_page('themewizard');
    }

    public static function render_spa_backup_page() {
        self::render_spa_page('backup');
    }

    public static function enqueue_admin_media($hook) {
        if (is_admin() && is_string($hook) && strpos($hook, 'prontera-spa') !== false && function_exists('wp_enqueue_media')) {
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
            'wholesale_enabled'          => true,
            'wholesale_slug'             => 'mayorista',
            'wholesale_discount_percent' => 20,
            'wholesale_label'            => 'Precio mayorista',
            'wholesale_price_color'      => '#00d4aa',
            'wholesale_menu_items'       => '',
            'wholesale_banner_enabled'   => true,
            'wholesale_banner_title'     => 'Portal Mayorista KOUX',
            'wholesale_banner_btn_text'  => 'Contactar Ventas Mayoristas',
            'wholesale_banner_btn_url'   => 'https://wa.me/5491123456789',
            'wholesale_banner_discount_text' => '20% OFF en Todo el Catálogo',
            'wholesale_advisor_header_btn'   => true,
            'wholesale_advisor_text'         => 'Asesor Mayorista',
            'wholesale_advisor_display'      => 'icon_text',
            'wholesale_advisor_icon'         => 'whatsapp',
            'wholesale_advisor_url'          => 'https://wa.me/5491123456789?text=Hola%20quiero%20hacer%20un%20pedido%20mayorista',
            'wholesale_advisor_bg_color'     => '#00d4aa',
            'wholesale_advisor_text_color'   => '#0a0a0a',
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
        $merged_input = is_array($input) ? $input : [];
        if (empty($merged_input) && isset($_POST['prontera_spa_options']) && is_array($_POST['prontera_spa_options'])) {
            $merged_input = wp_unslash($_POST['prontera_spa_options']);
        }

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
        if (class_exists('Prontera_Nosotros') && method_exists('Prontera_Nosotros', 'sanitize_into')) {
            Prontera_Nosotros::sanitize_into($clean, $merged_input);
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
                    'id'                  => $inst_id,
                    'title'               => $v_title,
                    'slides'              => $slides,
                    'slider_height'       => sanitize_text_field($inst_data['slider_height'] ?? '100vh'),
                    'container_width'     => sanitize_text_field($inst_data['container_width'] ?? 'full'),
                    'content_position'    => sanitize_text_field($inst_data['content_position'] ?? 'centered'),
                    'behind_header'       => !empty($inst_data['behind_header']) || (($inst_data['content_position'] ?? '') === 'behind_header'),
                    'text_align'          => sanitize_text_field($inst_data['text_align'] ?? 'left'),
                    'content_align_h'     => sanitize_text_field($inst_data['content_align_h'] ?? 'left'),
                    'show_cta_button'     => !empty($inst_data['show_cta_button']),
                    'cta_align'           => sanitize_text_field($inst_data['cta_align'] ?? 'inherit'),
                    'cta_open_mode'       => sanitize_text_field($inst_data['cta_open_mode'] ?? 'modal'),
                    'title_color'         => sanitize_hex_color($inst_data['title_color'] ?? '#ffffff') ?: '#ffffff',
                    'show_counter'        => !empty($inst_data['show_counter']),
                    'show_next_arrow'     => !empty($inst_data['show_next_arrow']),
                    'bg_overlay_opacity'  => intval($inst_data['bg_overlay_opacity'] ?? 35),
                    'nav_style'           => sanitize_text_field($inst_data['nav_style'] ?? 'glass'),
                    'nav_color'           => sanitize_hex_color($inst_data['nav_color'] ?? '#00d4aa') ?: '#00d4aa',
                    'nav_hover_color'     => sanitize_hex_color($inst_data['nav_hover_color'] ?? '#ffffff') ?: '#ffffff',
                    'title_font'          => sanitize_text_field($inst_data['title_font'] ?? 'Averia Serif Libre, serif'),
                    'title_size'          => sanitize_text_field($inst_data['title_size'] ?? '48px'),
                    'label_font'          => sanitize_text_field($inst_data['label_font'] ?? "'Montserrat', sans-serif"),
                    'label_size'          => sanitize_text_field($inst_data['label_size'] ?? '12px'),
                    'info_font'           => sanitize_text_field($inst_data['info_font'] ?? "'Montserrat', sans-serif"),
                    'cta_style'           => sanitize_text_field($inst_data['cta_style'] ?? 'solid_pill'),
                    'cta_bg'              => sanitize_hex_color($inst_data['cta_bg'] ?? '#00d4aa') ?: '#00d4aa',
                    'cta_color'           => sanitize_hex_color($inst_data['cta_color'] ?? '#0b0c18') ?: '#0b0c18',
                    'cta_hover_bg'        => sanitize_hex_color($inst_data['cta_hover_bg'] ?? '#ffffff') ?: '#ffffff',
                    'cta_hover_color'     => sanitize_hex_color($inst_data['cta_hover_color'] ?? '#0b0c18') ?: '#0b0c18',
                    'cta_radius'          => sanitize_text_field($inst_data['cta_radius'] ?? '30px'),
                    'text_animation'      => sanitize_text_field($inst_data['text_animation'] ?? 'typewriter'),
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

        if (class_exists('Prontera_Nosotros') && method_exists('Prontera_Nosotros', 'sanitize_into')) {
            Prontera_Nosotros::sanitize_into($clean, $merged_input);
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

        if (isset($input['wholesale_slug']) || isset($merged_input['wholesale_slug']) || isset($input['wholesale_discount_percent']) || isset($merged_input['wholesale_discount_percent']) || isset($input['wholesale_enabled']) || isset($merged_input['wholesale_enabled'])) {
            $src = !empty($merged_input) ? $merged_input : $input;
            $clean['wholesale_enabled']          = !empty($src['wholesale_enabled']);
            $clean['wholesale_slug']             = sanitize_title_with_dashes(trim($src['wholesale_slug'] ?? 'mayorista'));
            if (empty($clean['wholesale_slug'])) $clean['wholesale_slug'] = 'mayorista';
            $disc = intval($src['wholesale_discount_percent'] ?? 20);
            if ($disc < 0 || $disc > 100) $disc = 20;
            $clean['wholesale_discount_percent'] = $disc;
            $clean['wholesale_label']            = sanitize_text_field(trim($src['wholesale_label'] ?? 'Precio mayorista'));
            $clean['wholesale_price_color']      = sanitize_hex_color($src['wholesale_price_color'] ?? '#00d4aa') ?: '#00d4aa';
            $clean['wholesale_menu_items']       = sanitize_textarea_field($src['wholesale_menu_items'] ?? '');
            $clean['wholesale_banner_enabled']   = !empty($src['wholesale_banner_enabled']);
            $clean['wholesale_banner_title']     = sanitize_text_field(trim($src['wholesale_banner_title'] ?? 'Portal Mayorista KOUX'));
            $clean['wholesale_banner_btn_text']  = sanitize_text_field(trim($src['wholesale_banner_btn_text'] ?? 'Contactar Ventas Mayoristas'));
            $clean['wholesale_banner_btn_url']   = esc_url_raw(trim($src['wholesale_banner_btn_url'] ?? 'https://wa.me/5491123456789'));
            $clean['wholesale_banner_discount_text'] = sanitize_text_field(trim($src['wholesale_banner_discount_text'] ?? '20% OFF en Todo el Catálogo'));
            $clean['wholesale_advisor_header_btn']   = !empty($src['wholesale_advisor_header_btn']);
            $clean['wholesale_advisor_text']         = sanitize_text_field(trim($src['wholesale_advisor_text'] ?? 'Asesor Mayorista'));
            $clean['wholesale_advisor_display']      = in_array($src['wholesale_advisor_display'] ?? '', ['icon_text', 'icon_only', 'text_only'], true) ? $src['wholesale_advisor_display'] : 'icon_text';
            $clean['wholesale_advisor_icon']         = in_array($src['wholesale_advisor_icon'] ?? '', ['whatsapp', 'chat', 'support'], true) ? $src['wholesale_advisor_icon'] : 'whatsapp';
            $clean['wholesale_advisor_url']          = esc_url_raw(trim($src['wholesale_advisor_url'] ?? 'https://wa.me/5491123456789'));
            $clean['wholesale_advisor_bg_color']     = sanitize_hex_color($src['wholesale_advisor_bg_color'] ?? '#00d4aa') ?: '#00d4aa';
            $clean['wholesale_advisor_text_color']   = sanitize_hex_color($src['wholesale_advisor_text_color'] ?? '#0a0a0a') ?: '#0a0a0a';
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

        // 3. Nosotros instances (ONLY custom instances get auto WP pages; 'default' uses virtual 'prontera_nosotros')
        $n_insts = $clean['nosotros_instances'] ?? [];
        if (is_array($n_insts)) {
            foreach ($n_insts as $id => $n_data) {
                if (empty($id) || $id === 'default') continue;
                $title = !empty($n_data['title']) ? $n_data['title'] : ('Nosotros ' . ucfirst($id));

                $slug = 'nosotros-' . $id;
                $page_id = self::ensure_gallery_page($title, $slug, '[prontera_nosotros id="' . esc_attr($id) . '"]');

                if ($page_id) {
                    $pslug = 'page_' . $page_id;
                    if (!isset($cat_cfg[$pslug])) {
                        $cat_cfg[$pslug] = [
                            'enabled' => 1,
                            'label'   => $title,
                            'order'   => 58,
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

        if (!isset($cat_cfg['prontera_nosotros'])) {
            $cat_cfg['prontera_nosotros'] = ['enabled' => 0, 'label' => 'Nosotros', 'order' => 92];
        } else {
            if (isset($cat_cfg['prontera_nosotros']['label'])) {
                $cat_cfg['prontera_nosotros']['label'] = trim(str_replace(['👥', '  '], ['', ' '], $cat_cfg['prontera_nosotros']['label']));
            }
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

    public static function render_spa_page($tab = null, $subtab = null) {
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
            }
        }

        // Handle Restore Snapshot Action
        if (!empty($_POST['prontera_restore_snapshot_action']) && check_admin_referer('prontera_restore_snapshot_nonce')) {
            $snap_id = sanitize_key($_POST['prontera_restore_snapshot_id'] ?? '');
            if (!empty($snap_id)) {
                $history = get_option('prontera_spa_backups_history', []);
                $target_snap = null;
                if (is_array($history)) {
                    foreach ($history as $s) {
                        if (isset($s['id']) && $s['id'] === $snap_id) {
                            $target_snap = $s;
                            break;
                        }
                    }
                }

                if ($target_snap && !empty($target_snap['spa_options'])) {
                    $restored_opts = $target_snap['spa_options'];
                    $existing_opts = get_option(self::SPA_OPT_KEY, []);
                    if (!empty($existing_opts['api_key'])) {
                        $restored_opts['api_key'] = $existing_opts['api_key'];
                    }
                    if (!empty($existing_opts['api_secret'])) {
                        $restored_opts['api_secret'] = $existing_opts['api_secret'];
                    }

                    update_option(self::SPA_OPT_KEY, $restored_opts);
                    $import_message = '¡Punto de restauración del ' . esc_html($target_snap['time_str'] ?? '') . ' aplicado con éxito!';
                    $import_status  = 'success';
                } else {
                    $import_message = 'No se encontró la versión solicitada para restaurar.';
                    $import_status  = 'error';
                }
            }
        }

        // Handle Delete Snapshot Action
        if (!empty($_GET['action']) && $_GET['action'] === 'delete_snapshot' && !empty($_GET['snap_id']) && check_admin_referer('delete_snap_' . $_GET['snap_id'])) {
            $del_snap_id = sanitize_key($_GET['snap_id']);
            $history = get_option('prontera_spa_backups_history', []);
            if (is_array($history)) {
                $history = array_filter($history, function($s) use ($del_snap_id) {
                    return isset($s['id']) && $s['id'] !== $del_snap_id;
                });
                update_option('prontera_spa_backups_history', array_values($history));
                $import_message = 'Punto de restauración eliminado del historial.';
                $import_status  = 'success';
            }
        }

        // Handle Rename Snapshot Action
        if (!empty($_POST['prontera_rename_snapshot_action']) && check_admin_referer('prontera_rename_snapshot_nonce')) {
            $snap_id = sanitize_key($_POST['prontera_rename_snapshot_id'] ?? '');
            $new_name = sanitize_text_field($_POST['prontera_rename_snapshot_name'] ?? '');
            if (!empty($snap_id) && !empty($new_name)) {
                $history = get_option('prontera_spa_backups_history', []);
                if (is_array($history)) {
                    foreach ($history as &$s) {
                        if (isset($s['id']) && $s['id'] === $snap_id) {
                            $s['note'] = $new_name;
                            break;
                        }
                    }
                    unset($s);
                    update_option('prontera_spa_backups_history', $history);
                    $import_message = '¡Backup renombrado exitosamente a "' . esc_html($new_name) . '"!';
                    $import_status  = 'success';
                }
            }
        }

        // Handle Manual Snapshot Action
        if (!empty($_POST['prontera_create_manual_snapshot']) && check_admin_referer('prontera_manual_snap_nonce')) {
            $custom_name = sanitize_text_field($_POST['manual_snapshot_name'] ?? '');
            if (empty($custom_name)) {
                $custom_name = 'Punto de Restauración Manual';
            }
            $current_opts = get_option(self::SPA_OPT_KEY, self::default_spa_options());
            self::create_snapshot($current_opts, $custom_name);
            $import_message = '¡Punto de restauración manual "' . esc_html($custom_name) . '" creado con éxito!';
            $import_status  = 'success';
        }

        $spa_opts      = self::get_spa_options();
        $active_tab    = $tab ?? sanitize_text_field($_GET['tab'] ?? 'catalogo');
        $active_subtab = $subtab ?? sanitize_text_field($_GET['subtab'] ?? '');
        ?>
        <div class="wrap koux-admin-wrap">
            <?php self::render_admin_dark_styles(); ?>

            <div class="koux-top-module-bar" style="background:#121424; border:1px solid rgba(255,255,255,0.08); border-radius:14px; padding:12px 20px; margin-bottom:20px; display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:12px;">
                <div style="display:flex; align-items:center; gap:12px; flex-wrap:wrap;">
                    <span style="font-size:11px; font-weight:700; color:#00d4aa; text-transform:uppercase; letter-spacing:1px; display:inline-flex; align-items:center; gap:6px; margin-right:4px;">🎨 Prontera SPA <span style="background:linear-gradient(135deg, #00d4aa 0%, #3b82f6 100%); color:#000; padding:1px 6px; border-radius:10px; font-size:10px; font-weight:800;">v1</span></span>

                    <!-- Pilar 1: Conversión & Catálogo SPA -->
                    <div style="display:flex; align-items:center; gap:4px; background:#0c0d18; padding:3px 6px; border-radius:22px; border:1px solid rgba(255,255,255,0.08);">
                        <span style="font-size:10px; font-weight:800; color:#00d4aa; text-transform:uppercase; padding:0 6px;">Conversión:</span>
                        <a href="?page=prontera-spa&tab=catalogo" style="background:<?php echo ($active_tab === 'catalogo' && empty($active_subtab)) ? 'linear-gradient(135deg, rgba(0, 212, 170, 0.25) 0%, rgba(59, 130, 246, 0.25) 100%)' : 'transparent'; ?>; color:<?php echo ($active_tab === 'catalogo' && empty($active_subtab)) ? '#00d4aa' : '#a0a0c0'; ?>; border:1px solid <?php echo ($active_tab === 'catalogo' && empty($active_subtab)) ? '#00d4aa' : 'transparent'; ?>; padding:5px 14px; border-radius:18px; font-size:12px; font-weight:700; text-decoration:none; display:inline-flex; align-items:center; gap:6px;">
                            <span>🛍️</span> Catálogo SPA
                        </a>
                        <a href="?page=prontera-spa&tab=catalogo&subtab=categories" style="background:<?php echo ($active_tab === 'catalogo' && $active_subtab === 'categories') ? 'rgba(0, 212, 170, 0.2)' : 'transparent'; ?>; color:<?php echo ($active_tab === 'catalogo' && $active_subtab === 'categories') ? '#00d4aa' : '#a0a0c0'; ?>; border:1px solid <?php echo ($active_tab === 'catalogo' && $active_subtab === 'categories') ? '#00d4aa' : 'transparent'; ?>; padding:5px 12px; border-radius:18px; font-size:11px; font-weight:600; text-decoration:none; display:inline-flex; align-items:center; gap:4px;">
                            <span>🏷️</span> Categorías & Header
                        </a>
                        <a href="?page=prontera-spa&tab=catalogo&subtab=logo" style="background:<?php echo ($active_tab === 'catalogo' && $active_subtab === 'logo') ? 'rgba(0, 212, 170, 0.2)' : 'transparent'; ?>; color:<?php echo ($active_tab === 'catalogo' && $active_subtab === 'logo') ? '#00d4aa' : '#a0a0c0'; ?>; border:1px solid <?php echo ($active_tab === 'catalogo' && $active_subtab === 'logo') ? '#00d4aa' : 'transparent'; ?>; padding:5px 12px; border-radius:18px; font-size:11px; font-weight:600; text-decoration:none; display:inline-flex; align-items:center; gap:4px;">
                            <span>🖼️</span> Logos & Marca
                        </a>
                        <a href="?page=prontera-spa&tab=checkout" style="background:<?php echo $active_tab === 'checkout' ? 'rgba(0, 212, 170, 0.2)' : 'transparent'; ?>; color:<?php echo $active_tab === 'checkout' ? '#00d4aa' : '#a0a0c0'; ?>; border:1px solid <?php echo $active_tab === 'checkout' ? '#00d4aa' : 'transparent'; ?>; padding:5px 12px; border-radius:18px; font-size:11px; font-weight:600; text-decoration:none; display:inline-flex; align-items:center; gap:4px;">
                            <span>🛒</span> Checkout
                        </a>
                        <a href="?page=prontera-spa&tab=sizechart" style="background:<?php echo $active_tab === 'sizechart' ? 'rgba(0, 212, 170, 0.2)' : 'transparent'; ?>; color:<?php echo $active_tab === 'sizechart' ? '#00d4aa' : '#a0a0c0'; ?>; border:1px solid <?php echo $active_tab === 'sizechart' ? '#00d4aa' : 'transparent'; ?>; padding:5px 12px; border-radius:18px; font-size:11px; font-weight:600; text-decoration:none; display:inline-flex; align-items:center; gap:4px;">
                            <span>📐</span> Talles
                        </a>
                        <a href="?page=prontera-spa&tab=pricing" style="background:<?php echo $active_tab === 'pricing' ? 'rgba(0, 212, 170, 0.2)' : 'transparent'; ?>; color:<?php echo $active_tab === 'pricing' ? '#00d4aa' : '#a0a0c0'; ?>; border:1px solid <?php echo $active_tab === 'pricing' ? '#00d4aa' : 'transparent'; ?>; padding:5px 12px; border-radius:18px; font-size:11px; font-weight:600; text-decoration:none; display:inline-flex; align-items:center; gap:4px;">
                            <span>💳</span> Precios
                        </a>
                        <a href="?page=prontera-spa&tab=wholesale" style="background:<?php echo $active_tab === 'wholesale' ? 'rgba(0, 212, 170, 0.2)' : 'transparent'; ?>; color:<?php echo $active_tab === 'wholesale' ? '#00d4aa' : '#a0a0c0'; ?>; border:1px solid <?php echo $active_tab === 'wholesale' ? '#00d4aa' : 'transparent'; ?>; padding:5px 12px; border-radius:18px; font-size:11px; font-weight:600; text-decoration:none; display:inline-flex; align-items:center; gap:4px;">
                            <span>🏬</span> Mayorista
                        </a>
                    </div>

                    <!-- Pilar 2: Galerías Visuales -->
                    <div style="display:flex; align-items:center; gap:4px; background:#0c0d18; padding:3px 6px; border-radius:22px; border:1px solid rgba(255,255,255,0.08);">
                        <span style="font-size:10px; font-weight:800; color:#64748b; text-transform:uppercase; padding:0 6px;">Galerías:</span>
                        <a href="?page=prontera-spa&tab=videacao" style="background:<?php echo $active_tab === 'videacao' ? 'rgba(0, 212, 170, 0.2)' : 'transparent'; ?>; color:<?php echo $active_tab === 'videacao' ? '#00d4aa' : '#a0a0c0'; ?>; border:1px solid <?php echo $active_tab === 'videacao' ? '#00d4aa' : 'transparent'; ?>; padding:5px 12px; border-radius:18px; font-size:11px; font-weight:600; text-decoration:none; display:inline-flex; align-items:center; gap:4px;">
                            <span>🎥</span> Videos
                        </a>
                        <a href="?page=prontera-spa&tab=pixelizado" style="background:<?php echo $active_tab === 'pixelizado' ? 'rgba(0, 212, 170, 0.2)' : 'transparent'; ?>; color:<?php echo $active_tab === 'pixelizado' ? '#00d4aa' : '#a0a0c0'; ?>; border:1px solid <?php echo $active_tab === 'pixelizado' ? '#00d4aa' : 'transparent'; ?>; padding:5px 12px; border-radius:18px; font-size:11px; font-weight:600; text-decoration:none; display:inline-flex; align-items:center; gap:4px;">
                            <span>📸</span> Fotos
                        </a>
                    </div>

                    <!-- Pilar 3: Institucional & Nosotros (Luego de Galerías) -->
                    <div style="display:flex; align-items:center; background:#0c0d18; padding:3px 6px; border-radius:22px; border:1px solid rgba(255,255,255,0.08);">
                        <a href="?page=prontera-spa&tab=nosotros" style="background:<?php echo $active_tab === 'nosotros' ? 'linear-gradient(135deg, rgba(0, 212, 170, 0.25) 0%, rgba(59, 130, 246, 0.25) 100%)' : 'transparent'; ?>; color:<?php echo $active_tab === 'nosotros' ? '#00d4aa' : '#a0a0c0'; ?>; border:1px solid <?php echo $active_tab === 'nosotros' ? '#00d4aa' : 'transparent'; ?>; padding:5px 14px; border-radius:18px; font-size:11px; font-weight:700; text-decoration:none; display:inline-flex; align-items:center; gap:6px;">
                            <span>👥</span> Nosotros & Equipo
                        </a>
                    </div>

                    <!-- Pilar 4: Estilo & Temas -->
                    <div style="display:flex; align-items:center; background:#0c0d18; padding:3px 6px; border-radius:22px; border:1px solid rgba(255,255,255,0.08);">
                        <a href="?page=prontera-spa&tab=themewizard" style="background:<?php echo $active_tab === 'themewizard' ? 'linear-gradient(135deg, rgba(168, 85, 247, 0.3) 0%, rgba(99, 102, 241, 0.3) 100%)' : 'transparent'; ?>; color:<?php echo $active_tab === 'themewizard' ? '#c084fc' : '#a0a0c0'; ?>; border:1px solid <?php echo $active_tab === 'themewizard' ? '#a855f7' : 'transparent'; ?>; padding:5px 12px; border-radius:18px; font-size:11px; font-weight:700; text-decoration:none; display:inline-flex; align-items:center; gap:4px;">
                            <span>🪄</span> Temas & Wizard
                        </a>
                    </div>

                    <!-- Pilar 5: Sistema & Resguardos -->
                    <div style="display:flex; align-items:center; background:#0c0d18; padding:3px 6px; border-radius:22px; border:1px solid rgba(255,255,255,0.08);">
                        <a href="?page=prontera-spa&tab=backup" style="background:<?php echo $active_tab === 'backup' ? 'rgba(0, 212, 170, 0.2)' : 'transparent'; ?>; color:<?php echo $active_tab === 'backup' ? '#00d4aa' : '#a0a0c0'; ?>; border:1px solid <?php echo $active_tab === 'backup' ? '#00d4aa' : 'transparent'; ?>; padding:5px 12px; border-radius:18px; font-size:11px; font-weight:600; text-decoration:none; display:inline-flex; align-items:center; gap:4px;">
                            <span>💾</span> Backups
                        </a>
                    </div>

                    <!-- Pilar 6: Telemetría & Analytics -->
                    <div style="display:flex; align-items:center; background:#0c0d18; padding:3px 6px; border-radius:22px; border:1px solid rgba(255,255,255,0.08);">
                        <a href="?page=prontera-spa&tab=analytics" style="background:<?php echo $active_tab === 'analytics' ? 'linear-gradient(135deg, rgba(245, 158, 11, 0.25) 0%, rgba(239, 68, 68, 0.25) 100%)' : 'transparent'; ?>; color:<?php echo $active_tab === 'analytics' ? '#fbbf24' : '#a0a0c0'; ?>; border:1px solid <?php echo $active_tab === 'analytics' ? '#f59e0b' : 'transparent'; ?>; padding:5px 14px; border-radius:18px; font-size:11px; font-weight:700; text-decoration:none; display:inline-flex; align-items:center; gap:6px;">
                            <span>📊</span> Telemetría & Analytics
                        </a>
                    </div>
                </div>

                <div style="display:flex; align-items:center; gap:8px;">
                    <button type="button" id="pn-purge-cache-btn" onclick="pronteraPurgeGlobalCache(this)" style="background:rgba(239, 68, 68, 0.15); color:#f87171; border:1px solid rgba(239, 68, 68, 0.4); padding:6px 14px; border-radius:18px; font-size:11px; font-weight:700; cursor:pointer; display:inline-flex; align-items:center; gap:6px; transition:all 0.2s ease;">
                        <span>🧹</span> Purgar Caché Global
                    </button>
                    <a href="<?php echo esc_url(home_url('/')); ?>" target="_blank" style="background:#0c0d18; color:#00d4aa; border:1px solid rgba(0,212,170,0.3); padding:6px 14px; border-radius:18px; font-size:11px; font-weight:700; text-decoration:none; display:inline-flex; align-items:center; gap:6px;">
                        <span>↗</span> Ver Tienda en Vivo
                    </a>
                </div>
            </div>

            <div class="koux-dashboard-content" style="width:100% !important; max-width:100% !important;">
                <?php if ($active_tab === 'analytics'): ?>
                    <?php Prontera_Analytics::render_dashboard(); ?>
                <?php elseif ($active_tab === 'checkout'): ?>
                    <?php Koux_Checkout::render_spa_settings_tab($spa_opts); ?>
                <?php elseif ($active_tab === 'videacao'): ?>
                    <?php Prontera_Videacao::render_admin_tab($spa_opts); ?>
                <?php elseif ($active_tab === 'pixelizado'): ?>
                    <?php Prontera_Pixelizado::render_admin_tab($spa_opts); ?>
                <?php elseif ($active_tab === 'nosotros'): ?>
                    <?php Prontera_Nosotros::render_admin_tab($spa_opts); ?>
                <?php elseif ($active_tab === 'sizechart'): ?>
                    <?php self::render_size_chart_tab($spa_opts); ?>
                <?php elseif ($active_tab === 'pricing'): ?>
                    <?php self::render_pricing_visual_tab($spa_opts); ?>
                <?php elseif ($active_tab === 'wholesale'): ?>
                    <?php self::render_wholesale_tab($spa_opts); ?>
                <?php elseif ($active_tab === 'themewizard'): ?>
                    <?php Prontera_Theme_Wizard::render_admin_tab($spa_opts, $import_message, $import_status); ?>
                <?php elseif ($active_tab === 'backup'): ?>
                    <?php self::render_backup_tab($spa_opts, $import_message, $import_status); ?>
                <?php else: ?>
                    <?php Koux_Catalogo_Beta::render_settings_tab($spa_opts); ?>
                <?php endif; ?>
            </div>

            <!-- Botón Flotante Global de Guardar Cambios -->
            <div id="prontera-floating-save-container" class="pn-floating-save-wrap">
                <button type="button" id="prontera-global-save-btn" class="pn-floating-save-btn" onclick="pronteraGlobalAjaxSave(event)">
                    <span class="pn-save-icon">💾</span>
                    <span class="pn-save-spinner" style="display:none;">⏳</span>
                    <span class="pn-save-text">Guardar Cambios</span>
                    <span class="pn-save-kbd">Ctrl+S</span>
                </button>
            </div>

            <!-- Notificación Flotante Toast -->
            <div id="prontera-floating-toast" class="pn-toast" style="display:none;">
                <div class="pn-toast-icon">✓</div>
                <div class="pn-toast-content">
                    <div class="pn-toast-title">¡Cambios Guardados Exitosamente!</div>
                    <div class="pn-toast-msg">Se actualizaron todos los ajustes sin recargar la página.</div>
                </div>
                <button type="button" class="pn-toast-close" onclick="closePronteraToast()">×</button>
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

                    <!-- Sección de Historial de Versiones Automáticas (Snapshots) -->
                    <?php
                    $history = get_option('prontera_spa_backups_history', []);
                    if (!is_array($history)) $history = [];
                    self::purge_old_snapshots($history);
                    ?>
                    <div style="margin-top: 30px; background: #14162a; border: 1px solid rgba(255,255,255,0.08); border-radius: 12px; padding: 20px;">
                        <div style="display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 12px; margin-bottom: 16px;">
                            <div>
                                <h3 style="margin: 0; color: #a855f7; font-size: 16px; display: flex; align-items: center; gap: 8px;">
                                    <span>📜</span> Historial de Versiones Automáticas (Puntos de Restauración)
                                </h3>
                                <p style="color: #94a3b8; font-size: 12px; margin: 4px 0 0 0;">
                                    Cada cambio realizado crea una versión automática. Se conservan <strong>todas las versiones de hoy</strong> y <strong>al menos 1 versión por día</strong> de días anteriores (purga intradía automática).
                                </p>
                            </div>
                            <div style="display: flex; align-items: center; gap: 10px;">
                                <form method="post" action="?page=prontera-spa&tab=backup" style="margin: 0; display: flex; align-items: center; gap: 8px; flex-wrap: wrap;">
                                    <?php wp_nonce_field('prontera_manual_snap_nonce'); ?>
                                    <input type="hidden" name="prontera_create_manual_snapshot" value="1">
                                    <input type="text" name="manual_snapshot_name" placeholder="Nombre del backup (opcional)..." style="background: #0c0d18; border: 1px solid rgba(255,255,255,0.15); color: #fff; border-radius: 20px; padding: 6px 14px; font-size: 11px; width: 220px;">
                                    <button type="submit" style="background: rgba(168, 85, 247, 0.2); color: #c084fc; border: 1px solid #a855f7; padding: 6px 14px; border-radius: 20px; font-size: 12px; font-weight: 700; cursor: pointer; display: inline-flex; align-items: center; gap: 6px; white-space: nowrap;">
                                        ➕ Crear Backup
                                    </button>
                                </form>
                                <span style="background: #0c0d18; border: 1px solid rgba(255,255,255,0.1); color: #94a3b8; padding: 6px 12px; border-radius: 20px; font-size: 11px; font-weight: 700;">
                                    <?php echo count($history); ?> Versiones
                                </span>
                            </div>
                        </div>

                        <?php if (empty($history)): ?>
                            <div style="background: #0c0d18; border: 1px dashed rgba(255,255,255,0.1); border-radius: 8px; padding: 24px; text-align: center; color: #94a3b8; font-size: 13px;">
                                ℹ️ Aún no hay versiones automáticas registradas. Se creará una versión automáticamente la próxima vez que guardes o modifiques alguna opción.
                            </div>
                        <?php else: ?>
                            <div style="overflow-x: auto;">
                                <table style="width: 100%; border-collapse: collapse; font-size: 12px; text-align: left;">
                                    <thead>
                                        <tr style="background: #0c0d18; color: #94a3b8; text-transform: uppercase; font-size: 10px; letter-spacing: 0.5px;">
                                            <th style="padding: 10px 14px; border-radius: 6px 0 0 6px;">📅 Fecha y Hora</th>
                                            <th style="padding: 10px 14px;">📝 Nombre / Nota de Backup</th>
                                            <th style="padding: 10px 14px;">🏷️ Retención</th>
                                            <th style="padding: 10px 14px; text-align: right; border-radius: 0 6px 6px 0;">⚡ Acciones</th>
                                        </tr>
                                    </thead>
                                    <tbody>
                                        <?php 
                                        $today = date('Y-m-d');
                                        foreach ($history as $snap):
                                            $is_today = ($snap['date_str'] ?? '') === $today;
                                            $snap_payload = [
                                                '_meta' => [
                                                    'app' => 'Prontera SPA (Snapshot)',
                                                    'timestamp' => $snap['timestamp'],
                                                    'exported_at' => $snap['time_str'],
                                                ],
                                                'prontera_spa_options' => $snap['spa_options'],
                                            ];
                                            $snap_json = json_encode($snap_payload, JSON_PRETTY_PRINT | JSON_UNESCAPED_UNICODE);
                                        ?>
                                            <tr style="border-bottom: 1px solid rgba(255,255,255,0.05); transition: background 0.2s;" onmouseover="this.style.background='rgba(255,255,255,0.02)'" onmouseout="this.style.background='transparent'">
                                                <td style="padding: 12px 14px; font-family: monospace; font-weight: 700; color: #fff;">
                                                    <?php echo esc_html($snap['time_str'] ?? ''); ?>
                                                </td>
                                                <td style="padding: 12px 14px; color: #e2e8f0; font-weight: 600;">
                                                    <?php echo esc_html($snap['note'] ?? 'Modificación'); ?>
                                                </td>
                                                <td style="padding: 12px 14px;">
                                                    <?php if ($is_today): ?>
                                                        <span style="background: rgba(0, 212, 170, 0.15); color: #00d4aa; border: 1px solid rgba(0, 212, 170, 0.3); padding: 2px 8px; border-radius: 10px; font-size: 10px; font-weight: 700;">
                                                            ✨ Hoy (Intradía)
                                                        </span>
                                                    <?php else: ?>
                                                        <span style="background: rgba(59, 130, 246, 0.15); color: #60a5fa; border: 1px solid rgba(59, 130, 246, 0.3); padding: 2px 8px; border-radius: 10px; font-size: 10px; font-weight: 700;">
                                                            📌 Resumen Diario (1/día)
                                                        </span>
                                                    <?php endif; ?>
                                                </td>
                                                <td style="padding: 12px 14px; text-align: right;">
                                                    <div style="display: inline-flex; gap: 8px; align-items: center; justify-content: flex-end;">
                                                        <form method="post" action="?page=prontera-spa&tab=backup" style="margin:0;" onsubmit="return confirm('¿Estás seguro de que deseas restaurar la configuración al punto: <?php echo esc_js($snap['time_str']); ?>?');">
                                                            <?php wp_nonce_field('prontera_restore_snapshot_nonce'); ?>
                                                            <input type="hidden" name="prontera_restore_snapshot_action" value="1">
                                                            <input type="hidden" name="prontera_restore_snapshot_id" value="<?php echo esc_attr($snap['id']); ?>">
                                                            <button type="submit" style="background: #a855f7; color: #fff; border: none; border-radius: 6px; padding: 6px 12px; font-size: 11px; font-weight: 700; cursor: pointer; display: inline-flex; align-items: center; gap: 4px;">
                                                                🔄 Restaurar
                                                            </button>
                                                        </form>
                                                        <button type="button" onclick="promptRenameSnap('<?php echo esc_js($snap['id']); ?>', '<?php echo esc_js($snap['note'] ?? ''); ?>')" style="background: #1a1d30; color: #38bdf8; border: 1px solid rgba(56, 189, 248, 0.3); border-radius: 6px; padding: 6px 10px; font-size: 11px; font-weight: 600; cursor: pointer; display: inline-flex; align-items: center; gap: 4px;" title="Renombrar este backup">
                                                            ✏️ Renombrar
                                                        </button>
                                                        <button type="button" onclick="downloadSingleSnap('<?php echo esc_js($snap['id']); ?>')" style="background: #1e293b; color: #cbd5e1; border: 1px solid rgba(255,255,255,0.1); border-radius: 6px; padding: 6px 10px; font-size: 11px; font-weight: 600; cursor: pointer; display: inline-flex; align-items: center; gap: 4px;">
                                                            📥 JSON
                                                        </button>
                                                        <a href="<?php echo esc_url(wp_nonce_url('?page=prontera-spa&tab=backup&action=delete_snapshot&snap_id=' . $snap['id'], 'delete_snap_' . $snap['id'])); ?>" onclick="return confirm('¿Eliminar este snapshot del historial?');" style="background: rgba(239,68,68,0.15); color: #f87171; border: 1px solid rgba(239,68,68,0.3); border-radius: 6px; padding: 6px 8px; font-size: 11px; text-decoration: none; display: inline-flex; align-items: center;">
                                                            🗑️
                                                        </a>
                                                    </div>
                                                    <script>
                                                        if (!window.snapData) window.snapData = {};
                                                        window.snapData['<?php echo esc_js($snap['id']); ?>'] = <?php echo $snap_json; ?>;
                                                    </script>
                                                </td>
                                            </tr>
                                        <?php endforeach; ?>
                                    </tbody>
                                </table>
                            </div>
                        <?php endif; ?>
                    </div>

                </div>
            </div>
        </div>

        <!-- Form Oculto para Renombrar Snapshot -->
        <form id="prontera-rename-snap-form" method="post" action="?page=prontera-spa&tab=backup" style="display: none;">
            <?php wp_nonce_field('prontera_rename_snapshot_nonce'); ?>
            <input type="hidden" name="prontera_rename_snapshot_action" value="1">
            <input type="hidden" id="prontera_rename_snap_id" name="prontera_rename_snapshot_id" value="">
            <input type="hidden" id="prontera_rename_snap_name" name="prontera_rename_snapshot_name" value="">
        </form>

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

        function downloadSingleSnap(id) {
            if (!window.snapData || !window.snapData[id]) return;
            var payload = JSON.stringify(window.snapData[id], null, 2);
            var blob = new Blob([payload], { type: 'application/json' });
            var url = URL.createObjectURL(blob);
            var a = document.createElement('a');
            a.href = url;
            a.download = 'prontera-snapshot-' + id + '.json';
            document.body.appendChild(a);
            a.click();
            document.body.removeChild(a);
            URL.revokeObjectURL(url);
        }

        function promptRenameSnap(id, currentName) {
            var newName = prompt('Ingresá el nuevo nombre para este punto de backup:', currentName);
            if (newName !== null && newName.trim() !== '') {
                document.getElementById('prontera_rename_snap_id').value = id;
                document.getElementById('prontera_rename_snap_name').value = newName.trim();
                document.getElementById('prontera-rename-snap-form').submit();
            }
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

    public static function on_spa_options_updated($old_val, $value, $option_name) {
        if (empty($value) || !is_array($value) || $old_val === $value) return;

        $tab = sanitize_key($_GET['tab'] ?? 'catalogo');
        $tab_names = [
            'catalogo'   => 'Catálogo Beta',
            'videacao'   => 'Módulo Videación',
            'pixelizado' => 'Módulo Pixelizado',
            'checkout'   => 'Checkout SPA',
            'sizechart'  => 'Tabla de Talles',
            'pricing'    => 'Precios',
            'backup'     => 'Restauración Manual',
        ];
        $note = 'Modificación en ' . ($tab_names[$tab] ?? 'Configuración');

        if (!empty($_POST['prontera_restore_snapshot_action'])) {
            $note = 'Restauración desde Historial de Versiones';
        } elseif (!empty($_POST['prontera_spa_import_action'])) {
            $note = 'Importación de Backup JSON';
        }

        self::create_snapshot($value, $note);
        self::purge_all_cache();
    }

    public static function handle_direct_cache_purge() {
        if (!empty($_GET['prontera_purge_cache'])) {
            if (!current_user_can('manage_woocommerce')) {
                wp_die('Acceso denegado. Se requieren permisos de administrador para purgar caché.', 'Error de Permisos', ['response' => 403]);
            }
            if (!check_admin_referer('prontera_direct_purge_nonce')) {
                wp_die('Enlace de purga expirado o inválido.', 'Error de Seguridad', ['response' => 403]);
            }
            $opts = get_option(self::SPA_OPT_KEY, []);
            if (isset($opts['catalogo_beta_category_config']['prontera_nosotros'])) {
                $p_nos = $opts['catalogo_beta_category_config']['prontera_nosotros'];
                $p_nos['label'] = trim(str_replace(['👥', '  '], ['', ' '], $p_nos['label'] ?? 'Nosotros')) ?: 'Nosotros';
                if (!empty($_GET['prontera_disable_nosotros']) || strpos($p_nos['label'], '👥') !== false || $p_nos['label'] === 'Nosotros') {
                    $p_nos['enabled'] = false;
                }
                $opts['catalogo_beta_category_config']['prontera_nosotros'] = $p_nos;
                update_option(self::SPA_OPT_KEY, $opts);
            }
            self::purge_all_cache();
            if (!empty($_GET['prontera_diag'])) {
                header('Content-Type: application/json');
                $opts = get_option(self::SPA_OPT_KEY, []);
                $cat_cfg = $opts['catalogo_beta_category_config'] ?? [];
                $custom_pages = Koux_Catalogo_Beta::get_custom_pages();
                $diag = [
                    'category_config' => $cat_cfg,
                    'custom_pages' => $custom_pages,
                    'time' => date('Y-m-d H:i:s'),
                ];
                echo json_encode($diag, JSON_PRETTY_PRINT);
                exit;
            }
            if (!empty($_GET['prontera_direct_redirect'])) {
                wp_redirect(admin_url('admin.php?page=prontera-spa'));
                exit;
            }
        }
    }

    public static function ajax_purge_cache() {
        check_ajax_referer('prontera_purge_cache_nonce', 'nonce');
        if (!current_user_can('manage_woocommerce')) {
            wp_send_json_error(['message' => 'No autorizado.'], 403);
        }
        self::purge_all_cache();
        wp_send_json_success(['message' => 'Caché global purgada exitosamente (LiteSpeed & Hostinger CDN).']);
    }

    public static function purge_all_cache() {
        // 1. LiteSpeed Cache Plugin
        if (class_exists('\LiteSpeed\Purge')) {
            try { \LiteSpeed\Purge::purge_all(); } catch(\Throwable $e) {}
        }
        if (class_exists('LiteSpeed_Cache_Purge')) {
            try { \LiteSpeed_Cache_Purge::purge_all(); } catch(\Throwable $e) {}
        }
        if (has_action('litespeed_purge_all')) {
            do_action('litespeed_purge_all');
        }
        if (has_action('litespeed_purge_url')) {
            do_action('litespeed_purge_url', home_url('/'));
            do_action('litespeed_purge_url', home_url('/tienda/'));
            do_action('litespeed_purge_url', home_url('/categoria-producto/prueba/'));
        }

        // 2. LiteSpeed Direct Headers
        if (!headers_sent()) {
            header('X-LiteSpeed-Purge: *');
            header('X-LiteSpeed-Cache-Control: no-cache, no-store, must-revalidate, max-age=0');
            header('Cache-Control: no-cache, no-store, must-revalidate, max-age=0');
        }

        // 3. WordPress Core Object Cache
        if (function_exists('wp_cache_flush')) {
            wp_cache_flush();
        }

        // 4. OPcache reset
        if (function_exists('opcache_reset')) {
            @opcache_reset();
        }

        // 5. Hostinger Cache / CDN
        if (class_exists('\Hostinger\WpPlugin\Cache\Purge')) {
            try { \Hostinger\WpPlugin\Cache\Purge::purge_all(); } catch(\Throwable $e) {}
        }
        if (has_action('hostinger_purge_cache')) {
            do_action('hostinger_purge_cache');
        }

        // 6. W3 Total Cache / WP Super Cache / WP Rocket / Autoptimize
        if (function_exists('w3tc_flush_all')) {
            w3tc_flush_all();
        }
        if (function_exists('wp_cache_clear_cache')) {
            wp_cache_clear_cache();
        }
        if (function_exists('rocket_clean_domain')) {
            rocket_clean_domain();
        }
        if (class_exists('AutoptimizeCache')) {
            AutoptimizeCache::clearall();
        }

        // 7. Prontera Internal Transients
        delete_transient('koux_cat_beta_categories');
    }

    public static function create_snapshot($spa_options, $note = 'Versión Automática') {
        if (!is_array($spa_options) || empty($spa_options)) {
            return;
        }

        $clean_opts = $spa_options;
        unset($clean_opts['api_key'], $clean_opts['api_secret'], $clean_opts['max_skew_seconds']);

        $history = get_option('prontera_spa_backups_history', []);
        if (!is_array($history)) $history = [];

        $now = time();
        if (!empty($history[0]['timestamp']) && ($now - $history[0]['timestamp']) < 5) {
            return;
        }

        $snap_id = 'snap_' . $now . '_' . substr(md5(uniqid()), 0, 4);
        $new_snap = [
            'id'          => $snap_id,
            'timestamp'   => $now,
            'date_str'    => date('Y-m-d', $now),
            'time_str'    => date('Y-m-d H:i:s', $now),
            'note'        => $note,
            'spa_options' => $clean_opts,
        ];

        array_unshift($history, $new_snap);
        self::purge_old_snapshots($history);
        update_option('prontera_spa_backups_history', $history);
    }

    public static function purge_old_snapshots(&$history) {
        if (!is_array($history) || empty($history)) {
            $history = [];
            return;
        }

        $today = date('Y-m-d');
        $by_date = [];

        foreach ($history as $snap) {
            if (!is_array($snap) || empty($snap['timestamp'])) continue;
            $d_str = !empty($snap['date_str']) ? $snap['date_str'] : date('Y-m-d', $snap['timestamp']);
            if (!isset($by_date[$d_str])) {
                $by_date[$d_str] = [];
            }
            $by_date[$d_str][] = $snap;
        }

        $purged = [];

        foreach ($by_date as $d_str => $snaps) {
            usort($snaps, function($a, $b) {
                return ($b['timestamp'] ?? 0) <=> ($a['timestamp'] ?? 0);
            });

            if ($d_str === $today) {
                foreach ($snaps as $s) {
                    $purged[] = $s;
                }
            } else {
                $purged[] = $snaps[0];
            }
        }

        usort($purged, function($a, $b) {
            return ($b['timestamp'] ?? 0) <=> ($a['timestamp'] ?? 0);
        });

        $history = array_slice($purged, 0, 60);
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
            /* ══════ 💾 BOTÓN FLOTANTE GLOBAL & NOTIFICACIÓN TOAST ══════ */
            .pn-floating-save-wrap {
                position: fixed;
                bottom: 28px;
                right: 28px;
                z-index: 999999;
                display: flex;
                align-items: center;
                gap: 10px;
                animation: pnFadeInUp 0.35s cubic-bezier(0.16, 1, 0.3, 1);
            }
            @keyframes pnFadeInUp {
                from { opacity: 0; transform: translateY(16px); }
                to { opacity: 1; transform: translateY(0); }
            }
            .pn-floating-save-btn {
                background: linear-gradient(135deg, #00d4aa 0%, #00a884 100%);
                color: #05060b !important;
                font-weight: 800;
                font-size: 13px;
                padding: 12px 22px;
                border-radius: 30px;
                border: none;
                cursor: pointer;
                box-shadow: 0 8px 24px rgba(0, 212, 170, 0.4), 0 2px 6px rgba(0,0,0,0.6);
                display: inline-flex;
                align-items: center;
                gap: 8px;
                transition: all 0.25s cubic-bezier(0.4, 0, 0.2, 1);
                letter-spacing: 0.02em;
            }
            .pn-floating-save-btn:hover {
                transform: translateY(-3px) scale(1.03);
                box-shadow: 0 12px 30px rgba(0, 212, 170, 0.55), 0 4px 10px rgba(0,0,0,0.7);
                background: linear-gradient(135deg, #0bf0c2 0%, #00c49b 100%);
            }
            .pn-floating-save-btn:active {
                transform: translateY(0) scale(0.98);
            }
            .pn-floating-save-btn.pn-saving {
                background: linear-gradient(135deg, #38bdf8 0%, #2563eb 100%);
                color: #ffffff !important;
                cursor: wait;
                box-shadow: 0 8px 24px rgba(56, 189, 248, 0.4);
            }
            .pn-floating-save-btn.pn-saved {
                background: linear-gradient(135deg, #10b981 0%, #059669 100%);
                color: #ffffff !important;
                box-shadow: 0 8px 24px rgba(16, 185, 129, 0.45);
            }
            .pn-save-kbd {
                background: rgba(0, 0, 0, 0.25);
                color: inherit;
                font-size: 10px;
                font-weight: 700;
                padding: 2px 6px;
                border-radius: 6px;
                margin-left: 4px;
                border: 1px solid rgba(0, 0, 0, 0.15);
            }

            /* Toast Notificación Flotante */
            .pn-toast {
                position: fixed;
                bottom: 86px;
                right: 28px;
                z-index: 999999;
                background: rgba(12, 14, 24, 0.96);
                backdrop-filter: blur(16px);
                -webkit-backdrop-filter: blur(16px);
                border: 1px solid #00d4aa;
                box-shadow: 0 16px 40px rgba(0, 0, 0, 0.8), 0 0 24px rgba(0, 212, 170, 0.3);
                border-radius: 14px;
                padding: 14px 18px;
                display: flex;
                align-items: center;
                gap: 14px;
                max-width: 420px;
                color: #fff;
                transform: translateY(20px);
                opacity: 0;
                transition: all 0.35s cubic-bezier(0.16, 1, 0.3, 1);
                pointer-events: auto;
            }
            .pn-toast.pn-toast--show {
                transform: translateY(0);
                opacity: 1;
            }
            .pn-toast-icon {
                width: 32px;
                height: 32px;
                border-radius: 50%;
                background: rgba(0, 212, 170, 0.15);
                border: 1px solid #00d4aa;
                color: #00d4aa;
                display: flex;
                align-items: center;
                justify-content: center;
                font-size: 16px;
                font-weight: 900;
                flex-shrink: 0;
            }
            .pn-toast-title {
                font-size: 13px;
                font-weight: 800;
                color: #fff;
                margin-bottom: 2px;
            }
            .pn-toast-msg {
                font-size: 11px;
                color: #94a3b8;
                line-height: 1.35;
            }
            .pn-toast-close {
                background: transparent;
                border: none;
                color: #64748b;
                font-size: 18px;
                cursor: pointer;
                padding: 0 4px;
                line-height: 1;
                transition: color 0.2s;
            }
            .pn-toast-close:hover {
                color: #fff;
            }
            .pn-toast.pn-toast--error {
                border-color: #ef4444;
                box-shadow: 0 16px 40px rgba(0, 0, 0, 0.8), 0 0 24px rgba(239, 68, 68, 0.3);
            }
            .pn-toast.pn-toast--error .pn-toast-icon {
                background: rgba(239, 68, 68, 0.15);
                border-color: #ef4444;
                color: #ef4444;
            }
        </style>
        <script>
        window.selectVCard = function(cardEl, ev) {
            if (!cardEl) return;
            var radio = cardEl.querySelector('input[type="radio"]');
            if (radio) {
                radio.checked = true;
                var grid = cardEl.closest('.cb-vgrid') || cardEl.parentElement;
                if (grid) {
                    grid.querySelectorAll('.cb-vcard').forEach(function(c) { c.classList.remove('active'); });
                }
                cardEl.classList.add('active');
                if (typeof updateCBPreview === 'function') updateCBPreview();
                if (typeof updateNosotrosLivePreview === 'function') updateNosotrosLivePreview();
                if (typeof updateNosotrosPreview === 'function') updateNosotrosPreview();
                try {
                    radio.dispatchEvent(new Event('change', { bubbles: true }));
                } catch(err){}
                return;
            }
            var chk = cardEl.querySelector('input[type="checkbox"]');
            if (chk) {
                if (cardEl.tagName !== 'LABEL') {
                    chk.checked = !chk.checked;
                }
                setTimeout(function() {
                    if (chk.checked) {
                        cardEl.classList.add('active');
                    } else {
                        cardEl.classList.remove('active');
                    }
                    var badge = cardEl.querySelector('.cb-vcard-badge');
                    if (badge) {
                        badge.textContent = chk.checked ? '✓ Activo' : '+ Elegir';
                    }
                    if (typeof updateCBPreview === 'function') updateCBPreview();
                    if (typeof updateNosotrosPreview === 'function') updateNosotrosPreview();
                }, 10);
                return;
            }
        };

        document.addEventListener('change', function(e) {
            if (!e.target) return;
            if (e.target.matches('.cb-vcard input[type="checkbox"]')) {
                var card = e.target.closest('.cb-vcard');
                if (card) {
                    if (e.target.checked) {
                        card.classList.add('active');
                    } else {
                        card.classList.remove('active');
                    }
                    var badge = card.querySelector('.cb-vcard-badge');
                    if (badge) {
                        badge.textContent = e.target.checked ? '✓ Activo' : '+ Elegir';
                    }
                }
            } else if (e.target.matches('.cb-vcard input[type="radio"]')) {
                var card = e.target.closest('.cb-vcard');
                if (card) {
                    var grid = card.closest('.cb-vgrid') || card.parentElement;
                    if (grid) {
                        grid.querySelectorAll('.cb-vcard').forEach(function(c) { c.classList.remove('active'); });
                    }
                    card.classList.add('active');
                }
            }
        });

        // ══════ 💾 TRACKING DE CAMBIOS & FORMATEO DE HORA ESPAÑOL ══════
        var pronteraModifiedFeatures = new Set();

        function getFieldFriendlyName(el) {
            if (!el) return '';
            var label = el.closest('label')?.innerText?.trim() ||
                        el.closest('.cb-admin-field')?.querySelector('label')?.innerText?.trim() ||
                        el.closest('.cb-vcard')?.querySelector('.cb-vcard-title')?.innerText?.trim() ||
                        el.closest('tr')?.querySelector('th label')?.innerText?.trim() ||
                        el.closest('.cb-admin-section')?.querySelector('h3, h4, h5')?.innerText?.trim();
            if (label) {
                label = label.replace(/^[\p{Emoji}\s\d\.\-—]+/u, '').trim();
                if (label.length > 28) label = label.substring(0, 26) + '...';
                return label;
            }
            var name = el.getAttribute('name') || '';
            name = name.replace(/.*\[([^\]]+)\]$/, '$1').replace('catalogo_beta_', '').replace(/_/g, ' ');
            return name ? name.charAt(0).toUpperCase() + name.slice(1) : '';
        }

        document.addEventListener('input', function(e) {
            if (e.target && e.target.closest('.koux-dashboard-content')) {
                var name = getFieldFriendlyName(e.target);
                if (name) pronteraModifiedFeatures.add(name);
            }
        });
        document.addEventListener('change', function(e) {
            if (e.target && e.target.closest('.koux-dashboard-content')) {
                var name = getFieldFriendlyName(e.target);
                if (name) pronteraModifiedFeatures.add(name);
            }
        });

        function formatPronteraSpanishTime(date) {
            var hours = date.getHours();
            var minutes = String(date.getMinutes()).padStart(2, '0');
            var seconds = String(date.getSeconds()).padStart(2, '0');
            var ampm = hours >= 12 ? 'p. m.' : 'a. m.';
            hours = hours % 12;
            hours = hours ? hours : 12;
            var strHours = String(hours).padStart(2, '0');
            return strHours + ':' + minutes + ':' + seconds + ' ' + ampm;
        }

        // ══════ 💾 GUARDADO ASÍNCRONO AJAX GLOBAL SIN RECARGA ══════
        window.pronteraGlobalAjaxSave = function(e) {
            if (e && e.preventDefault) e.preventDefault();

            var activeForm = document.querySelector('#cb-admin-form') ||
                             document.querySelector('#prontera-nosotros-form') ||
                             document.querySelector('#px-admin-form') ||
                             document.querySelector('#v-admin-form') ||
                             document.querySelector('#theme-wizard-form') ||
                             document.querySelector('.koux-dashboard-content form[action="options.php"]') ||
                             document.querySelector('.koux-dashboard-content form');

            if (!activeForm) {
                showPronteraToast('No se encontró formulario de configuración en esta pestaña.', 'error');
                return;
            }

            var btn = document.getElementById('prontera-global-save-btn');
            if (btn) {
                btn.classList.remove('pn-saved');
                btn.classList.add('pn-saving');
                btn.disabled = true;
                var icon = btn.querySelector('.pn-save-icon');
                var spin = btn.querySelector('.pn-save-spinner');
                var text = btn.querySelector('.pn-save-text');
                if (icon) icon.style.display = 'none';
                if (spin) spin.style.display = 'inline';
                if (text) text.textContent = 'Guardando...';
            }

            if (typeof prepareAdminSubmit === 'function') {
                try { prepareAdminSubmit(); } catch(err) {}
            }

            var formData = new FormData(activeForm);
            var actionUrl = activeForm.getAttribute('action') || 'options.php';

            fetch(actionUrl, {
                method: 'POST',
                body: formData,
                headers: {
                    'X-Requested-With': 'XMLHttpRequest'
                }
            })
            .then(function(res) {
                if (btn) {
                    btn.classList.remove('pn-saving');
                    btn.classList.add('pn-saved');
                    btn.disabled = false;
                    var icon = btn.querySelector('.pn-save-icon');
                    var spin = btn.querySelector('.pn-save-spinner');
                    var text = btn.querySelector('.pn-save-text');
                    if (spin) spin.style.display = 'none';
                    if (icon) {
                        icon.style.display = 'inline';
                        icon.textContent = '✓';
                    }
                    if (text) text.textContent = '¡Guardado!';

                    setTimeout(function() {
                        btn.classList.remove('pn-saved');
                        if (icon) icon.textContent = '💾';
                        if (text) text.textContent = 'Guardar Cambios';
                    }, 2500);
                }

                var now = new Date();
                var timeStr = formatPronteraSpanishTime(now);
                var message = '';

                if (pronteraModifiedFeatures.size > 0) {
                    var items = Array.from(pronteraModifiedFeatures);
                    var previewItems = items.slice(0, 3).join(', ');
                    if (items.length > 3) previewItems += ' y ' + (items.length - 3) + ' más';
                    message = 'Se guardaron los cambios en: ' + previewItems + ' (' + timeStr + ').';
                    pronteraModifiedFeatures.clear();
                } else {
                    message = 'Todos los cambios fueron guardados y confirmados con éxito (' + timeStr + ').';
                }

                showPronteraToast(message, 'success', '¡Cambios Guardados Exitosamente!');
            })
            .catch(function(err) {
                if (btn) {
                    btn.classList.remove('pn-saving');
                    btn.disabled = false;
                    var icon = btn.querySelector('.pn-save-icon');
                    var spin = btn.querySelector('.pn-save-spinner');
                    var text = btn.querySelector('.pn-save-text');
                    if (spin) spin.style.display = 'none';
                    if (icon) {
                        icon.style.display = 'inline';
                        icon.textContent = '⚠️';
                    }
                    if (text) text.textContent = 'Reintentar';
                }
                showPronteraToast('Ocurrió un error al guardar: ' + (err.message || 'Error de red'), 'error');
            });
        };

        var pronteraToastTimeout;
        window.showPronteraToast = function(msg, type, title) {
            type = type || 'success';
            var toast = document.getElementById('prontera-floating-toast');
            if (!toast) return;

            clearTimeout(pronteraToastTimeout);
            toast.className = 'pn-toast ' + (type === 'error' ? 'pn-toast--error' : 'pn-toast--success');
            var iconEl = toast.querySelector('.pn-toast-icon');
            var titleEl = toast.querySelector('.pn-toast-title');
            var msgEl = toast.querySelector('.pn-toast-msg');

            if (iconEl) iconEl.textContent = (type === 'error' ? '⚠️' : '✓');
            if (titleEl) titleEl.textContent = title || (type === 'error' ? 'Error al guardar' : '¡Cambios Guardados Exitosamente!');
            if (msgEl) msgEl.textContent = msg;

            toast.style.display = 'flex';
            setTimeout(function() {
                toast.classList.add('pn-toast--show');
            }, 10);

            pronteraToastTimeout = setTimeout(function() {
                closePronteraToast();
            }, 4800);
        };

        window.closePronteraToast = function() {
            var toast = document.getElementById('prontera-floating-toast');
            if (!toast) return;
            toast.classList.remove('pn-toast--show');
            setTimeout(function() {
                toast.style.display = 'none';
            }, 350);
        };

        window.pronteraPurgeGlobalCache = function(btn) {
            if (!btn) btn = document.getElementById('pn-purge-cache-btn');
            if (btn) {
                btn.disabled = true;
                btn.innerHTML = '<span>⏳</span> Purgando...';
            }
            var formData = new FormData();
            formData.append('action', 'prontera_purge_cache');
            formData.append('nonce', '<?php echo esc_js(wp_create_nonce('prontera_purge_cache_nonce')); ?>');

            fetch('<?php echo esc_url(admin_url('admin-ajax.php')); ?>', {
                method: 'POST',
                headers: { 'X-Requested-With': 'XMLHttpRequest' },
                body: formData
            })
            .then(function(r) { return r.json(); })
            .then(function(data) {
                if (btn) {
                    btn.disabled = false;
                    btn.innerHTML = '<span>✓</span> ¡Caché Purgada!';
                    setTimeout(function() {
                        btn.innerHTML = '<span>🧹</span> Purgar Caché Global';
                    }, 3000);
                }
                showPronteraToast('Caché global purgada exitosamente en LiteSpeed & Hostinger CDN. Los visitantes verán la tienda actualizada.', 'success', '¡Caché Purgada!');
            })
            .catch(function(err) {
                if (btn) {
                    btn.disabled = false;
                    btn.innerHTML = '<span>🧹</span> Purgar Caché Global';
                }
                showPronteraToast('Error al conectar para purgar la caché.', 'error');
            });
        };

        // Atajo de teclado: Ctrl+S / Cmd+S
        document.addEventListener('keydown', function(e) {
            if ((e.ctrlKey || e.metaKey) && e.key === 's') {
                e.preventDefault();
                pronteraGlobalAjaxSave();
            }
        });

        // Interceptar envío de cualquier formulario en .koux-dashboard-content
        document.addEventListener('submit', function(e) {
            if (e.target && e.target.closest('.koux-dashboard-content')) {
                var action = e.target.getAttribute('action') || '';
                if (action.includes('options.php')) {
                    e.preventDefault();
                    pronteraGlobalAjaxSave(e);
                }
            }
        });
        </script>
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

    // ═══════════════════════════════════════════════════════════
    //  🏬 PORTAL MAYORISTA (PRONTERA SPA)
    // ═══════════════════════════════════════════════════════════

    /**
     * Obtiene la configuración consolidada del portal mayorista desde prontera_spa_options.
     */
    public static function get_wholesale_options() {
        $spa_opts = self::get_spa_options();
        $ws_opts = get_option('koux_wc_sync_options', []);
        return [
            'enabled'               => isset($spa_opts['wholesale_enabled']) ? !empty($spa_opts['wholesale_enabled']) : !empty($ws_opts['wholesale_enabled']),
            'slug'                  => !empty($spa_opts['wholesale_slug']) ? sanitize_title($spa_opts['wholesale_slug']) : (!empty($ws_opts['wholesale_slug']) ? sanitize_title($ws_opts['wholesale_slug']) : 'mayorista'),
            'discount_percent'      => intval($spa_opts['wholesale_discount_percent'] ?? ($ws_opts['wholesale_discount_percent'] ?? 20)),
            'label'                 => !empty($spa_opts['wholesale_label']) ? $spa_opts['wholesale_label'] : ($ws_opts['wholesale_label'] ?? 'Precio mayorista'),
            'price_color'           => !empty($spa_opts['wholesale_price_color']) ? $spa_opts['wholesale_price_color'] : ($ws_opts['wholesale_price_color'] ?? '#00d4aa'),
            'menu_items'            => $spa_opts['wholesale_menu_items'] ?? ($ws_opts['wholesale_menu_items'] ?? ''),
            'banner_enabled'        => isset($spa_opts['wholesale_banner_enabled']) ? !empty($spa_opts['wholesale_banner_enabled']) : true,
            'banner_title'          => !empty($spa_opts['wholesale_banner_title']) ? $spa_opts['wholesale_banner_title'] : 'Portal Mayorista KOUX',
            'banner_btn_text'       => !empty($spa_opts['wholesale_banner_btn_text']) ? $spa_opts['wholesale_banner_btn_text'] : 'Contactar Ventas Mayoristas',
            'banner_btn_url'        => !empty($spa_opts['wholesale_banner_btn_url']) ? $spa_opts['wholesale_banner_btn_url'] : 'https://wa.me/5491123456789',
            'banner_discount_text'  => !empty($spa_opts['wholesale_banner_discount_text']) ? $spa_opts['wholesale_banner_discount_text'] : '20% OFF en Todo el Catálogo',
            'advisor_header_btn'    => isset($spa_opts['wholesale_advisor_header_btn']) ? !empty($spa_opts['wholesale_advisor_header_btn']) : true,
            'advisor_text'          => !empty($spa_opts['wholesale_advisor_text']) ? $spa_opts['wholesale_advisor_text'] : 'Asesor Mayorista',
            'advisor_display'       => !empty($spa_opts['wholesale_advisor_display']) ? $spa_opts['wholesale_advisor_display'] : 'icon_text',
            'advisor_icon'          => !empty($spa_opts['wholesale_advisor_icon']) ? $spa_opts['wholesale_advisor_icon'] : 'whatsapp',
            'advisor_url'           => !empty($spa_opts['wholesale_advisor_url']) ? $spa_opts['wholesale_advisor_url'] : (!empty($spa_opts['wholesale_banner_btn_url']) ? $spa_opts['wholesale_banner_btn_url'] : 'https://wa.me/5491123456789'),
            'advisor_bg_color'      => !empty($spa_opts['wholesale_advisor_bg_color']) ? $spa_opts['wholesale_advisor_bg_color'] : '#00d4aa',
            'advisor_text_color'    => !empty($spa_opts['wholesale_advisor_text_color']) ? $spa_opts['wholesale_advisor_text_color'] : '#0a0a0a',
        ];
    }

    /**
     * Detecta si la petición actual corresponde al modo mayorista.
     */
    public static function is_wholesale_mode(): bool {
        if (class_exists('Koux_Catalogo_Beta')) {
            return Koux_Catalogo_Beta::is_wholesale_mode();
        }
        $val = get_query_var('koux_wholesale');
        return $val === '1' || $val === true || $val === 1;
    }

    public static function wholesale_product_get_price($price, $product) {
        if (!self::is_wholesale_mode()) {
            return $price;
        }
        $ws = self::get_wholesale_options();
        if (empty($ws['enabled'])) return $price;
        $discount = $ws['discount_percent'];
        if ($discount <= 0) return $price;
        $float_price = floatval($price);
        if ($float_price <= 0) return $price;
        return (string) round($float_price * (100 - $discount) / 100, 2);
    }

    public static function wholesale_format_price_html($price_html, $product) {
        if (!self::is_wholesale_mode()) {
            return $price_html;
        }
        $ws = self::get_wholesale_options();
        if (empty($ws['enabled'])) return $price_html;
        $label = $ws['label'];
        $color = $ws['price_color'];
        $currency = function_exists('get_woocommerce_currency_symbol') ? get_woocommerce_currency_symbol() : '$';
        
        if ($product && $product->is_type('variable')) {
            $min_price = floatval($product->get_variation_price('min', true));
            if ($min_price > 0) {
                return '<span class="price cb-wholesale-price-tag" style="color:' . esc_attr($color) . ' !important; font-weight:700;">' . $currency . number_format($min_price, 0, ',', '.') . ' <span style="font-size:13px; font-weight:500;">' . esc_html($label) . '</span></span>';
            }
        } elseif ($product) {
            $price = floatval($product->get_price());
            if ($price > 0) {
                return '<span class="price cb-wholesale-price-tag" style="color:' . esc_attr($color) . ' !important; font-weight:700;">' . $currency . number_format($price, 0, ',', '.') . ' <span style="font-size:13px; font-weight:500;">' . esc_html($label) . '</span></span>';
            }
        }
        return $price_html;
    }

    public static function wholesale_available_variation($variation_data, $product, $variation) {
        if (!self::is_wholesale_mode()) {
            return $variation_data;
        }
        $ws = self::get_wholesale_options();
        if (empty($ws['enabled'])) return $variation_data;
        $price = floatval($variation->get_price());
        $currency = function_exists('get_woocommerce_currency_symbol') ? get_woocommerce_currency_symbol() : '$';
        $variation_data['price_html'] = '<span class="price cb-wholesale-price-tag" style="color:' . esc_attr($ws['price_color']) . ' !important; font-weight:700;">' . $currency . number_format($price, 0, ',', '.') . ' <span style="font-size:13px; font-weight:500;">' . esc_html($ws['label']) . '</span></span>';
        $variation_data['display_price'] = $price;
        $variation_data['display_regular_price'] = floatval($variation->get_regular_price());
        return $variation_data;
    }

    /**
     * Renderiza la pestaña visual completa del Portal Mayorista en Prontera SPA.
     */
    public static function render_wholesale_tab($spa_opts) {
        $ws_opts     = self::get_wholesale_options();
        $ws_enabled  = !empty($ws_opts['enabled']);
        $ws_slug     = $ws_opts['slug'];
        $ws_discount = $ws_opts['discount_percent'];
        $ws_label    = $ws_opts['label'];
        $ws_color    = $ws_opts['price_color'];
        $ws_menu     = $ws_opts['menu_items'];
        $b_enabled   = !empty($ws_opts['banner_enabled']);
        $b_title     = $ws_opts['banner_title'];
        $b_btn_text  = $ws_opts['banner_btn_text'];
        $b_btn_url   = $ws_opts['banner_btn_url'];
        $b_disc_text = $ws_opts['banner_discount_text'];
        
        $adv_enabled = !empty($ws_opts['advisor_header_btn']);
        $adv_text    = $ws_opts['advisor_text'];
        $adv_display = $ws_opts['advisor_display'];
        $adv_icon    = $ws_opts['advisor_icon'];
        $adv_url     = $ws_opts['advisor_url'];
        $adv_bg      = $ws_opts['advisor_bg_color'];
        $adv_txt_col = $ws_opts['advisor_text_color'];

        $currency    = function_exists('get_woocommerce_currency_symbol') ? get_woocommerce_currency_symbol() : '$';
        $precio_ejemplo = 100000;
        $precio_ws = round($precio_ejemplo * (100 - $ws_discount) / 100);
        ?>
        <div class="koux-split-container">
            <div class="koux-controls-column">
                <div class="card" style="background:#121424; border:1px solid rgba(255,255,255,0.08); border-radius:14px; padding:24px;">
                    <div style="display:flex; align-items:center; justify-content:space-between; margin-bottom:16px;">
                        <h2 style="margin:0; font-size:20px; font-weight:800; color:#fff; display:flex; align-items:center; gap:8px;">
                            <span>🏬</span> Portal Mayorista B2B (Prontera SPA)
                        </h2>
                        <span style="background:rgba(0,212,170,0.15); color:#00d4aa; padding:4px 10px; border-radius:20px; font-size:11px; font-weight:800; border:1px solid rgba(0,212,170,0.3);">
                            SPA V1.9
                        </span>
                    </div>
                    <p style="color:#94a3b8; font-size:13px; margin-bottom:24px; line-height:1.6;">
                        Controla de forma 100% personalizada los precios mayoristas, banner superior, reemplazo del carrito en header por botón de comunicación/asesor directo, y enlaces de catálogo.
                    </p>

                    <form id="prontera-wholesale-form" method="post" action="options.php">
                        <?php settings_fields(self::SPA_OPT_GROUP); ?>

                        <!-- ⚙️ SECCIÓN 1: REGLAS Y PRECIOS -->
                        <div style="background:rgba(255,255,255,0.02); border:1px solid rgba(255,255,255,0.06); border-radius:12px; padding:18px; margin-bottom:20px;">
                            <h3 style="margin:0 0 16px 0; font-size:14px; font-weight:700; color:#00d4aa; text-transform:uppercase; letter-spacing:0.5px;">
                                ⚙️ Parámetros del Catálogo Mayorista
                            </h3>

                            <table class="form-table" role="presentation" style="margin:0;">
                                <tr>
                                    <th scope="row" style="padding:10px 0; color:#e2e8f0; font-size:13px;"><label for="wholesale_enabled">Activar Portal Mayorista</label></th>
                                    <td style="padding:10px 0;">
                                        <label class="pn-switch" style="display:inline-flex; align-items:center; gap:10px; cursor:pointer;">
                                            <input type="hidden" name="<?php echo esc_attr(self::SPA_OPT_KEY); ?>[wholesale_enabled]" value="0" />
                                            <input name="<?php echo esc_attr(self::SPA_OPT_KEY); ?>[wholesale_enabled]" id="wholesale_enabled" type="checkbox" value="1" <?php checked($ws_enabled); ?> onchange="updateWSPreview()" />
                                            <span style="color:#cbd5e1; font-size:13px; font-weight:600;">Habilitar rutas y precios mayoristas</span>
                                        </label>
                                    </td>
                                </tr>
                                <tr>
                                    <th scope="row" style="padding:10px 0; color:#e2e8f0; font-size:13px;"><label for="wholesale_slug">URL Slug del Portal</label></th>
                                    <td style="padding:10px 0;">
                                        <div style="display:flex; align-items:center; gap:6px;">
                                            <span style="color:#64748b; font-family:monospace;">/</span>
                                            <input name="<?php echo esc_attr(self::SPA_OPT_KEY); ?>[wholesale_slug]" id="wholesale_slug" type="text" value="<?php echo esc_attr($ws_slug); ?>" style="width:160px; background:#0c0d18; border:1px solid rgba(255,255,255,0.15); color:#fff; padding:6px 10px; border-radius:6px; font-weight:600;" oninput="updateWSPreview()" />
                                            <span style="color:#64748b; font-family:monospace;">/</span>
                                        </div>
                                        <p class="description" style="color:#64748b; font-size:11px; margin-top:4px;">Ej: <code>mayorista</code> → <code>/mayorista/</code> y <code>/mayorista/{categoria}/</code></p>
                                    </td>
                                </tr>
                                <tr>
                                    <th scope="row" style="padding:10px 0; color:#e2e8f0; font-size:13px;"><label for="wholesale_discount_percent">% Descuento Mayorista</label></th>
                                    <td style="padding:10px 0;">
                                        <div style="display:flex; align-items:center; gap:8px;">
                                            <input name="<?php echo esc_attr(self::SPA_OPT_KEY); ?>[wholesale_discount_percent]" id="wholesale_discount_percent" type="number" min="0" max="100" step="1" value="<?php echo esc_attr($ws_discount); ?>" style="width:90px; background:#0c0d18; border:1px solid rgba(255,255,255,0.15); color:#fff; padding:6px 10px; border-radius:6px; font-weight:700; font-size:15px;" oninput="updateWSPreview()" />
                                            <span style="font-weight:800; color:#00d4aa;">% OFF</span>
                                        </div>
                                        <p class="description" style="color:#64748b; font-size:11px; margin-top:4px;">Se calcula automáticamente sobre el precio base en efectivo de cada producto.</p>
                                    </td>
                                </tr>
                                <tr>
                                    <th scope="row" style="padding:10px 0; color:#e2e8f0; font-size:13px;"><label for="wholesale_label">Etiqueta de Precio</label></th>
                                    <td style="padding:10px 0;">
                                        <input name="<?php echo esc_attr(self::SPA_OPT_KEY); ?>[wholesale_label]" id="wholesale_label" type="text" value="<?php echo esc_attr($ws_label); ?>" style="width:240px; background:#0c0d18; border:1px solid rgba(255,255,255,0.15); color:#fff; padding:6px 10px; border-radius:6px;" oninput="updateWSPreview()" />
                                        <p class="description" style="color:#64748b; font-size:11px; margin-top:4px;">Texto mostrado junto al importe (ej: "Precio mayorista" o "X Mayor").</p>
                                    </td>
                                </tr>
                                <tr>
                                    <th scope="row" style="padding:10px 0; color:#e2e8f0; font-size:13px;"><label for="wholesale_price_color">Color del Precio y Badge</label></th>
                                    <td style="padding:10px 0;">
                                        <div style="display:flex; align-items:center; gap:10px;">
                                            <input name="<?php echo esc_attr(self::SPA_OPT_KEY); ?>[wholesale_price_color]" id="wholesale_price_color" type="color" value="<?php echo esc_attr($ws_color); ?>" style="width:44px; height:36px; border:none; border-radius:6px; cursor:pointer; background:none;" oninput="updateWSPreview()" />
                                            <input type="text" id="wholesale_price_color_hex" value="<?php echo esc_attr($ws_color); ?>" style="width:100px; background:#0c0d18; border:1px solid rgba(255,255,255,0.15); color:#fff; padding:6px 10px; border-radius:6px; font-family:monospace;" oninput="document.getElementById('wholesale_price_color').value = this.value; updateWSPreview();" />
                                        </div>
                                    </td>
                                </tr>
                            </table>
                        </div>

                        <!-- 💬 SECCIÓN 2: BOTÓN DE ASESOR / COMUNICARSE EN EL HEADER (REEMPLAZA AL CARRITO) -->
                        <div style="background:rgba(255,255,255,0.02); border:1px solid rgba(0,212,170,0.25); border-radius:12px; padding:18px; margin-bottom:20px;">
                            <h3 style="margin:0 0 16px 0; font-size:14px; font-weight:700; color:#00d4aa; text-transform:uppercase; letter-spacing:0.5px; display:flex; align-items:center; gap:8px;">
                                <span>💬</span> Botón de Asesor en el Header (Reemplazo de Carrito en Mayorista)
                            </h3>
                            <p style="color:#94a3b8; font-size:12px; margin-top:-6px; margin-bottom:16px;">
                                En modo mayorista, este botón sustituye al icono de carrito de compras en la barra superior fija, permitiendo que el cliente contacte directamente con tu asesor o canal de WhatsApp.
                            </p>

                            <table class="form-table" role="presentation" style="margin:0;">
                                <tr>
                                    <th scope="row" style="padding:10px 0; color:#e2e8f0; font-size:13px;"><label for="wholesale_advisor_header_btn">Mostrar Botón en Header</label></th>
                                    <td style="padding:10px 0;">
                                        <label class="pn-switch" style="display:inline-flex; align-items:center; gap:10px; cursor:pointer;">
                                            <input type="hidden" name="<?php echo esc_attr(self::SPA_OPT_KEY); ?>[wholesale_advisor_header_btn]" value="0" />
                                            <input name="<?php echo esc_attr(self::SPA_OPT_KEY); ?>[wholesale_advisor_header_btn]" id="wholesale_advisor_header_btn" type="checkbox" value="1" <?php checked($adv_enabled); ?> onchange="updateWSPreview()" />
                                            <span style="color:#cbd5e1; font-size:13px; font-weight:600;">Reemplazar carrito por botón de Asesor Mayorista</span>
                                        </label>
                                    </td>
                                </tr>
                                <tr>
                                    <th scope="row" style="padding:10px 0; color:#e2e8f0; font-size:13px;"><label for="wholesale_advisor_text">Texto del Botón</label></th>
                                    <td style="padding:10px 0;">
                                        <input name="<?php echo esc_attr(self::SPA_OPT_KEY); ?>[wholesale_advisor_text]" id="wholesale_advisor_text" type="text" value="<?php echo esc_attr($adv_text); ?>" style="width:100%; max-width:320px; background:#0c0d18; border:1px solid rgba(255,255,255,0.15); color:#fff; padding:6px 10px; border-radius:6px;" oninput="updateWSPreview()" />
                                        <p class="description" style="color:#64748b; font-size:11px; margin-top:4px;">Ej: <code>Asesor Mayorista</code>, <code>Contactar Ventas</code>, o <code>WhatsApp</code></p>
                                    </td>
                                </tr>
                                <tr>
                                    <th scope="row" style="padding:10px 0; color:#e2e8f0; font-size:13px;"><label for="wholesale_advisor_display">Modo de Visualización</label></th>
                                    <td style="padding:10px 0;">
                                        <select name="<?php echo esc_attr(self::SPA_OPT_KEY); ?>[wholesale_advisor_display]" id="wholesale_advisor_display" style="background:#0c0d18; border:1px solid rgba(255,255,255,0.15); color:#fff; padding:6px 10px; border-radius:6px;" onchange="updateWSPreview()">
                                            <option value="icon_text" <?php selected($adv_display, 'icon_text'); ?>>Icono + Texto (Recomendado)</option>
                                            <option value="icon_only" <?php selected($adv_display, 'icon_only'); ?>>Solo Icono (Compacto)</option>
                                            <option value="text_only" <?php selected($adv_display, 'text_only'); ?>>Solo Texto</option>
                                        </select>
                                    </td>
                                </tr>
                                <tr>
                                    <th scope="row" style="padding:10px 0; color:#e2e8f0; font-size:13px;"><label for="wholesale_advisor_icon">Icono de Comunicación</label></th>
                                    <td style="padding:10px 0;">
                                        <select name="<?php echo esc_attr(self::SPA_OPT_KEY); ?>[wholesale_advisor_icon]" id="wholesale_advisor_icon" style="background:#0c0d18; border:1px solid rgba(255,255,255,0.15); color:#fff; padding:6px 10px; border-radius:6px;" onchange="updateWSPreview()">
                                            <option value="whatsapp" <?php selected($adv_icon, 'whatsapp'); ?>>🟢 WhatsApp (Logo Oficial)</option>
                                            <option value="chat" <?php selected($adv_icon, 'chat'); ?>>💬 Burbuja de Conversación</option>
                                            <option value="support" <?php selected($adv_icon, 'support'); ?>>🎧 Soporte / Headset</option>
                                        </select>
                                    </td>
                                </tr>
                                <tr>
                                    <th scope="row" style="padding:10px 0; color:#e2e8f0; font-size:13px;"><label for="wholesale_advisor_url">Enlace Directo (WhatsApp / URL)</label></th>
                                    <td style="padding:10px 0;">
                                        <input name="<?php echo esc_attr(self::SPA_OPT_KEY); ?>[wholesale_advisor_url]" id="wholesale_advisor_url" type="url" value="<?php echo esc_attr($adv_url); ?>" style="width:100%; max-width:420px; background:#0c0d18; border:1px solid rgba(255,255,255,0.15); color:#fff; padding:6px 10px; border-radius:6px;" oninput="updateWSPreview()" />
                                        <p class="description" style="color:#64748b; font-size:11px; margin-top:4px;">Ej: <code>https://wa.me/5491123456789?text=Hola%20quiero%20hacer%20un%20pedido%20mayorista</code></p>
                                    </td>
                                </tr>
                                <tr>
                                    <th scope="row" style="padding:10px 0; color:#e2e8f0; font-size:13px;"><label for="wholesale_advisor_bg_color">Colores del Botón</label></th>
                                    <td style="padding:10px 0;">
                                        <div style="display:flex; align-items:center; gap:16px; flex-wrap:wrap;">
                                            <div style="display:flex; align-items:center; gap:8px;">
                                                <span style="font-size:12px; color:#cbd5e1;">Fondo:</span>
                                                <input name="<?php echo esc_attr(self::SPA_OPT_KEY); ?>[wholesale_advisor_bg_color]" id="wholesale_advisor_bg_color" type="color" value="<?php echo esc_attr($adv_bg); ?>" style="width:36px; height:32px; border:none; border-radius:6px; cursor:pointer; background:none;" oninput="updateWSPreview()" />
                                                <input type="text" id="wholesale_advisor_bg_color_hex" value="<?php echo esc_attr($adv_bg); ?>" style="width:90px; background:#0c0d18; border:1px solid rgba(255,255,255,0.15); color:#fff; padding:4px 8px; border-radius:6px; font-family:monospace; font-size:12px;" oninput="document.getElementById('wholesale_advisor_bg_color').value = this.value; updateWSPreview();" />
                                            </div>
                                            <div style="display:flex; align-items:center; gap:8px;">
                                                <span style="font-size:12px; color:#cbd5e1;">Texto/Icono:</span>
                                                <input name="<?php echo esc_attr(self::SPA_OPT_KEY); ?>[wholesale_advisor_text_color]" id="wholesale_advisor_text_color" type="color" value="<?php echo esc_attr($adv_txt_col); ?>" style="width:36px; height:32px; border:none; border-radius:6px; cursor:pointer; background:none;" oninput="updateWSPreview()" />
                                                <input type="text" id="wholesale_advisor_text_color_hex" value="<?php echo esc_attr($adv_txt_col); ?>" style="width:90px; background:#0c0d18; border:1px solid rgba(255,255,255,0.15); color:#fff; padding:4px 8px; border-radius:6px; font-family:monospace; font-size:12px;" oninput="document.getElementById('wholesale_advisor_text_color').value = this.value; updateWSPreview();" />
                                            </div>
                                        </div>
                                    </td>
                                </tr>
                            </table>
                        </div>

                        <!-- 📢 SECCIÓN 3: BANNER SUPERIOR EXCLUSIVO -->
                        <div style="background:rgba(255,255,255,0.02); border:1px solid rgba(255,255,255,0.06); border-radius:12px; padding:18px; margin-bottom:20px;">
                            <h3 style="margin:0 0 16px 0; font-size:14px; font-weight:700; color:#a855f7; text-transform:uppercase; letter-spacing:0.5px;">
                                📢 Banner Superior Mayorista
                            </h3>

                            <table class="form-table" role="presentation" style="margin:0;">
                                <tr>
                                    <th scope="row" style="padding:10px 0; color:#e2e8f0; font-size:13px;"><label for="wholesale_banner_enabled">Mostrar Banner Superior</label></th>
                                    <td style="padding:10px 0;">
                                        <label class="pn-switch" style="display:inline-flex; align-items:center; gap:10px; cursor:pointer;">
                                            <input type="hidden" name="<?php echo esc_attr(self::SPA_OPT_KEY); ?>[wholesale_banner_enabled]" value="0" />
                                            <input name="<?php echo esc_attr(self::SPA_OPT_KEY); ?>[wholesale_banner_enabled]" id="wholesale_banner_enabled" type="checkbox" value="1" <?php checked($b_enabled); ?> onchange="updateWSPreview()" />
                                            <span style="color:#cbd5e1; font-size:13px; font-weight:600;">Habilitar banner flotante en la cabecera del catálogo mayorista</span>
                                        </label>
                                    </td>
                                </tr>
                                <tr>
                                    <th scope="row" style="padding:10px 0; color:#e2e8f0; font-size:13px;"><label for="wholesale_banner_title">Título del Banner</label></th>
                                    <td style="padding:10px 0;">
                                        <input name="<?php echo esc_attr(self::SPA_OPT_KEY); ?>[wholesale_banner_title]" id="wholesale_banner_title" type="text" value="<?php echo esc_attr($b_title); ?>" style="width:100%; max-width:380px; background:#0c0d18; border:1px solid rgba(255,255,255,0.15); color:#fff; padding:6px 10px; border-radius:6px;" oninput="updateWSPreview()" />
                                    </td>
                                </tr>
                                <tr>
                                    <th scope="row" style="padding:10px 0; color:#e2e8f0; font-size:13px;"><label for="wholesale_banner_discount_text">Texto de Descuento</label></th>
                                    <td style="padding:10px 0;">
                                        <input name="<?php echo esc_attr(self::SPA_OPT_KEY); ?>[wholesale_banner_discount_text]" id="wholesale_banner_discount_text" type="text" value="<?php echo esc_attr($b_disc_text); ?>" style="width:100%; max-width:380px; background:#0c0d18; border:1px solid rgba(255,255,255,0.15); color:#fff; padding:6px 10px; border-radius:6px;" oninput="updateWSPreview()" />
                                    </td>
                                </tr>
                                <tr>
                                    <th scope="row" style="padding:10px 0; color:#e2e8f0; font-size:13px;"><label for="wholesale_banner_btn_text">Texto del Botón CTA</label></th>
                                    <td style="padding:10px 0;">
                                        <input name="<?php echo esc_attr(self::SPA_OPT_KEY); ?>[wholesale_banner_btn_text]" id="wholesale_banner_btn_text" type="text" value="<?php echo esc_attr($b_btn_text); ?>" style="width:100%; max-width:380px; background:#0c0d18; border:1px solid rgba(255,255,255,0.15); color:#fff; padding:6px 10px; border-radius:6px;" oninput="updateWSPreview()" />
                                    </td>
                                </tr>
                                <tr>
                                    <th scope="row" style="padding:10px 0; color:#e2e8f0; font-size:13px;"><label for="wholesale_banner_btn_url">Enlace del Botón (WhatsApp / Contacto)</label></th>
                                    <td style="padding:10px 0;">
                                        <input name="<?php echo esc_attr(self::SPA_OPT_KEY); ?>[wholesale_banner_btn_url]" id="wholesale_banner_btn_url" type="url" value="<?php echo esc_attr($b_btn_url); ?>" style="width:100%; max-width:380px; background:#0c0d18; border:1px solid rgba(255,255,255,0.15); color:#fff; padding:6px 10px; border-radius:6px;" oninput="updateWSPreview()" />
                                    </td>
                                </tr>
                            </table>
                        </div>

                        <!-- 📋 SECCIÓN 4: MENÚ DE NAVEGACIÓN (OPCIONAL) -->
                        <div style="background:rgba(255,255,255,0.02); border:1px solid rgba(255,255,255,0.06); border-radius:12px; padding:18px;">
                            <h3 style="margin:0 0 16px 0; font-size:14px; font-weight:700; color:#38bdf8; text-transform:uppercase; letter-spacing:0.5px;">
                                📋 Menú de Navegación Personalizado (Opcional)
                            </h3>
                            <textarea name="<?php echo esc_attr(self::SPA_OPT_KEY); ?>[wholesale_menu_items]" id="wholesale_menu_items" rows="4" style="width:100%; background:#0c0d18; border:1px solid rgba(255,255,255,0.15); color:#fff; padding:8px 12px; border-radius:6px; font-family:monospace; font-size:12px;"><?php echo esc_textarea($ws_menu); ?></textarea>
                            <p class="description" style="color:#64748b; font-size:11px; margin-top:4px;">
                                Si deseas sobreescribir el menú del header en modo mayorista, ingresa una línea por ítem: <code>Etiqueta | URL</code>. Dejar vacío para usar las categorías estándar sincronizadas.
                            </p>
                        </div>
                    </form>
                </div>
            </div>

            <!-- COLUMNA DERECHA: PREVISUALIZACIÓN Y RUTAS -->
            <div class="koux-preview-column">
                <div class="koux-preview-card" style="background:#121424; border:1px solid rgba(255,255,255,0.08); border-radius:14px; padding:24px; position:sticky; top:20px;">
                    <div class="koux-preview-badge" style="margin-bottom:14px; display:inline-flex; align-items:center; gap:6px; background:rgba(0,212,170,0.15); color:#00d4aa; padding:4px 10px; border-radius:20px; font-size:11px; font-weight:800;">
                        <span>👁️ Previsualización Mayorista en Tiempo Real</span>
                    </div>

                    <!-- Header Preview with Advisor Button -->
                    <div style="background:#0a0c16; border:1px solid rgba(255,255,255,0.12); border-radius:10px; padding:10px 14px; margin-bottom:14px; display:flex; align-items:center; justify-content:space-between;">
                        <div style="font-size:12px; font-weight:900; letter-spacing:0.1em; color:#fff;">KOUX</div>
                        <div id="ws-prev-header-btn-wrap">
                            <a id="ws-prev-header-btn" href="javascript:void(0);" style="display:inline-flex; align-items:center; gap:6px; background:<?php echo esc_attr($adv_bg); ?>; color:<?php echo esc_attr($adv_txt_col); ?>; border-radius:100px; padding:5px 12px; font-size:11px; font-weight:700; text-decoration:none; box-shadow:0 2px 8px rgba(0,212,170,0.3);">
                                <span id="ws-prev-header-icon">
                                    <?php if ($adv_icon === 'chat'): ?>💬<?php elseif ($adv_icon === 'support'): ?>🎧<?php else: ?>🟢<?php endif; ?>
                                </span>
                                <span id="ws-prev-header-text" style="font-size:11px; font-weight:700; text-transform:uppercase;"><?php echo esc_html($adv_text); ?></span>
                            </a>
                        </div>
                    </div>

                    <!-- Mini Banner Preview -->
                    <div id="ws-preview-banner" style="background:#181828; border:1px solid rgba(0,212,170,0.3); border-radius:10px; padding:12px 16px; margin-bottom:18px; display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:10px;">
                        <div>
                            <div id="ws-prev-banner-title" style="font-size:13px; font-weight:800; color:#fff; letter-spacing:0.5px;"><?php echo esc_html($b_title); ?></div>
                            <div id="ws-prev-banner-disc" style="font-size:11px; font-weight:700; color:<?php echo esc_attr($ws_color); ?>; margin-top:2px;"><?php echo esc_html($b_disc_text); ?></div>
                        </div>
                        <span id="ws-prev-banner-btn" style="background:<?php echo esc_attr($ws_color); ?>; color:#0a0a0a; font-weight:800; font-size:10px; padding:5px 10px; border-radius:6px; text-transform:uppercase; letter-spacing:0.5px;">
                            <?php echo esc_html($b_btn_text); ?>
                        </span>
                    </div>

                    <!-- Card Preview -->
                    <div style="background:#0a0b14; border:1px solid rgba(255,255,255,0.06); border-radius:12px; padding:16px; max-width:280px; margin:0 auto 20px auto; position:relative; overflow:hidden;">
                        <!-- Badge -->
                        <div id="ws-prev-card-badge" style="position:absolute; top:12px; left:12px; background:<?php echo esc_attr($ws_color); ?>; color:#0a0a0a; font-weight:800; font-size:10px; padding:3px 7px; border-radius:4px; z-index:4; letter-spacing:0.04em; text-transform:uppercase;">
                            <span id="ws-prev-badge-pct"><?php echo esc_html($ws_discount); ?></span>% OFF MAYORISTA
                        </div>

                        <!-- Card Image -->
                        <div style="width:100%; aspect-ratio:3/4; background:#1c1d2e; border-radius:8px; display:flex; align-items:center; justify-content:center; margin-bottom:12px; color:#64748b; font-size:36px;">
                            🧥
                        </div>

                        <!-- Card Info -->
                        <div style="font-size:13px; font-weight:700; color:#fff; margin-bottom:6px;">CAMPERA BOMBER KOUX</div>
                        <div style="display:flex; align-items:baseline; gap:8px;">
                            <span id="ws-prev-card-price" style="font-size:18px; font-weight:800; color:<?php echo esc_attr($ws_color); ?>;">
                                <?php echo $currency . number_format($precio_ws, 0, ',', '.'); ?>
                            </span>
                            <span id="ws-prev-card-label" style="font-size:11px; font-weight:600; color:<?php echo esc_attr($ws_color); ?>;">
                                <?php echo esc_html($ws_label); ?>
                            </span>
                        </div>
                        <div style="font-size:11px; color:#64748b; text-decoration:line-through; margin-top:2px;">
                            <?php echo $currency . number_format($precio_ejemplo, 0, ',', '.'); ?>
                        </div>
                    </div>

                    <!-- URLs Table -->
                    <div style="background:rgba(255,255,255,0.02); border:1px solid rgba(255,255,255,0.06); border-radius:10px; padding:14px;">
                        <div style="font-size:11px; font-weight:700; color:#94a3b8; text-transform:uppercase; letter-spacing:0.5px; margin-bottom:10px;">
                            🔗 URLs Activas del Portal Mayorista
                        </div>
                        <div style="display:flex; flex-direction:column; gap:6px; font-size:12px;">
                            <a id="ws-prev-url-home" href="<?php echo esc_url(home_url('/' . $ws_slug . '/')); ?>" target="_blank" style="color:#00d4aa; text-decoration:none; word-break:break-all; display:flex; align-items:center; gap:6px;">
                                <span>↗</span> <code>/<?php echo esc_html($ws_slug); ?>/</code> (Catálogo Completo)
                            </a>
                            <a id="ws-prev-url-cat" href="<?php echo esc_url(home_url('/' . $ws_slug . '/camperas/')); ?>" target="_blank" style="color:#94a3b8; text-decoration:none; word-break:break-all; display:flex; align-items:center; gap:6px;">
                                <span>↗</span> <code>/<?php echo esc_html($ws_slug); ?>/{categoria}/</code>
                            </a>
                        </div>
                    </div>
                </div>
            </div>
        </div>

        <script>
        function updateWSPreview() {
            var discEl = document.getElementById('wholesale_discount_percent');
            var disc = discEl ? (parseInt(discEl.value) || 0) : 20;
            if (disc < 0) disc = 0;
            if (disc > 100) disc = 100;
            var slugEl = document.getElementById('wholesale_slug');
            var slug = slugEl ? (slugEl.value.trim() || 'mayorista') : 'mayorista';
            var labelEl = document.getElementById('wholesale_label');
            var label = labelEl ? (labelEl.value.trim() || 'Precio mayorista') : 'Precio mayorista';
            var colorEl = document.getElementById('wholesale_price_color');
            var color = colorEl ? (colorEl.value || '#00d4aa') : '#00d4aa';
            var hexInput = document.getElementById('wholesale_price_color_hex');
            if (hexInput) hexInput.value = color;

            var basePrice = 100000;
            var wsPrice = Math.round(basePrice * (100 - disc) / 100);
            var formattedPrice = '$' + wsPrice.toLocaleString('es-AR');

            var badgePct = document.getElementById('ws-prev-badge-pct');
            if (badgePct) badgePct.textContent = disc;

            var badge = document.getElementById('ws-prev-card-badge');
            if (badge) badge.style.backgroundColor = color;

            var cardPrice = document.getElementById('ws-prev-card-price');
            if (cardPrice) {
                cardPrice.textContent = formattedPrice;
                cardPrice.style.color = color;
            }

            var cardLabel = document.getElementById('ws-prev-card-label');
            if (cardLabel) {
                cardLabel.textContent = label;
                cardLabel.style.color = color;
            }

            var bTitleEl = document.getElementById('wholesale_banner_title');
            var bDiscEl = document.getElementById('wholesale_banner_discount_text');
            var bBtnEl = document.getElementById('wholesale_banner_btn_text');

            var prevBTitle = document.getElementById('ws-prev-banner-title');
            if (prevBTitle && bTitleEl) prevBTitle.textContent = bTitleEl.value;
            var prevBDisc = document.getElementById('ws-prev-banner-disc');
            if (prevBDisc && bDiscEl) {
                prevBDisc.textContent = bDiscEl.value;
                prevBDisc.style.color = color;
            }
            var prevBBtn = document.getElementById('ws-prev-banner-btn');
            if (prevBBtn && bBtnEl) {
                prevBBtn.textContent = bBtnEl.value;
                prevBBtn.style.backgroundColor = color;
            }

            // Advisor Header Button Preview
            var advTextEl = document.getElementById('wholesale_advisor_text');
            var advDispEl = document.getElementById('wholesale_advisor_display');
            var advIconEl = document.getElementById('wholesale_advisor_icon');
            var advBgEl   = document.getElementById('wholesale_advisor_bg_color');
            var advTxtEl  = document.getElementById('wholesale_advisor_text_color');
            var advBgHex  = document.getElementById('wholesale_advisor_bg_color_hex');
            var advTxtHex = document.getElementById('wholesale_advisor_text_color_hex');

            if (advBgHex && advBgEl) advBgHex.value = advBgEl.value;
            if (advTxtHex && advTxtEl) advTxtHex.value = advTxtEl.value;

            var prevHBtn = document.getElementById('ws-prev-header-btn');
            var prevHText = document.getElementById('ws-prev-header-text');
            var prevHIcon = document.getElementById('ws-prev-header-icon');

            if (prevHBtn && advBgEl && advTxtEl) {
                prevHBtn.style.backgroundColor = advBgEl.value;
                prevHBtn.style.color = advTxtEl.value;
            }
            if (prevHText && advTextEl) {
                prevHText.textContent = advTextEl.value || 'Asesor Mayorista';
                prevHText.style.display = (advDispEl && advDispEl.value === 'icon_only') ? 'none' : 'inline';
            }
            if (prevHIcon && advIconEl) {
                prevHIcon.style.display = (advDispEl && advDispEl.value === 'text_only') ? 'none' : 'inline';
                if (advIconEl.value === 'chat') {
                    prevHIcon.textContent = '💬';
                } else if (advIconEl.value === 'support') {
                    prevHIcon.textContent = '🎧';
                } else {
                    prevHIcon.textContent = '🟢';
                }
            }

            var urlHome = document.getElementById('ws-prev-url-home');
            if (urlHome) {
                urlHome.innerHTML = '<span>↗</span> <code>/' + slug + '/</code> (Catálogo Completo)';
            }
            var urlCat = document.getElementById('ws-prev-url-cat');
            if (urlCat) {
                urlCat.innerHTML = '<span>↗</span> <code>/' + slug + '/{categoria}/</code>';
            }
        }
        </script>
        <?php
    }
}

Prontera_Plugin::init();

