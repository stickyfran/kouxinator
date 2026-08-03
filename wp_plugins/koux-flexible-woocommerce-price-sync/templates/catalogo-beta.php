<?php
/**
 * Catálogo Beta — Template standalone de catálogo snap-scroll premium.
 *
 * Renderiza el catálogo de productos con:
 * - Scroll snap por fila (mandatory, row-by-row)
 * - Imágenes 4:5 con object-fit: cover
 * - 3 variantes de diseño (minimal, editorial, brutalist)
 * - Colores y tipografía configurables desde el admin
 * - Filtro de categorías por pills con AJAX
 * - Infinite scroll con IntersectionObserver
 *
 * Cargado por Koux_Catalogo_Beta::catalogo_template() en la ruta
 * /categoria-producto/prueba/
 */

if (!defined('ABSPATH')) { exit; }

// ─── Datos de configuración ───────────────────────────────────────────────────
$cb_opts    = Koux_Catalogo_Beta::get_options();
$plugin_opts = get_option('koux_wc_sync_options', []);

$design     = $cb_opts['catalogo_beta_design']              ?? 'minimal';
$bg         = $cb_opts['catalogo_beta_bg_color']            ?? '#0a0a0a';
$card_bg    = $cb_opts['catalogo_beta_card_bg']             ?? '#141414';
$text_color = $cb_opts['catalogo_beta_text_color']          ?? '#ffffff';
$accent     = $cb_opts['catalogo_beta_accent_color']        ?? '#c9a84c';
$price_c    = $cb_opts['catalogo_beta_price_color']         ?? '#a8f0c6';
$inst_c     = $cb_opts['catalogo_beta_installment_color']   ?? '#FFD700';
$header_bg  = $cb_opts['catalogo_beta_header_bg']           ?? '#0a0a0a';
$font       = $cb_opts['catalogo_beta_font_family']         ?? 'Inter';
$fw_title   = $cb_opts['catalogo_beta_font_weight_title']   ?? '600';
$fs_title   = intval($cb_opts['catalogo_beta_font_size_title'] ?? 13);
$fs_price   = intval($cb_opts['catalogo_beta_font_size_price'] ?? 17);
$radius     = intval($cb_opts['catalogo_beta_border_radius'] ?? 10);
$cols_dt    = intval($cb_opts['catalogo_beta_columns_desktop'] ?? 3);
$cols_mb    = intval($cb_opts['catalogo_beta_columns_mobile'] ?? 2);
$per_page   = intval($cb_opts['catalogo_beta_products_per_page'] ?? 24);
$show_cats   = !empty($cb_opts['catalogo_beta_show_category_filter']);
$show_inst   = !empty($cb_opts['catalogo_beta_show_installments']);
$img_ratio   = $cb_opts['catalogo_beta_image_ratio']         ?? '4/5';
$img_fit     = $cb_opts['catalogo_beta_image_fit']           ?? 'cover';
$img_bg      = $cb_opts['catalogo_beta_image_bg']            ?? '#1a1a2e';

$txt_align   = $cb_opts['catalogo_beta_text_align']          ?? 'left';
$compact_sp  = !empty($cb_opts['catalogo_beta_compact_spacing']);
$show_arrow  = !empty($cb_opts['catalogo_beta_show_scroll_arrow']);
$arrow_style = $cb_opts['catalogo_beta_scroll_arrow_style']  ?? 'minimal';
$text_anim   = $cb_opts['catalogo_beta_text_animation']      ?? 'slide_fade';
$gal_trans   = $cb_opts['catalogo_beta_gallery_transition']  ?? 'crossfade';
$sneak_peek  = $cb_opts['catalogo_beta_sneak_peek']          ?? 'subtle';
$intro_bnc   = !empty($cb_opts['catalogo_beta_intro_bounce']);
$rows_dt     = intval($cb_opts['catalogo_beta_rows_desktop'] ?? 1);
$rows_mb     = intval($cb_opts['catalogo_beta_rows_mobile'] ?? 1);
$arrow_hide  = !empty($cb_opts['catalogo_beta_scroll_arrow_autohide']);
$auto_gal_dt = !empty($cb_opts['catalogo_beta_auto_gallery_desktop']) || (!isset($cb_opts['catalogo_beta_auto_gallery_desktop']) && !empty($cb_opts['catalogo_beta_auto_gallery']));
$auto_gal_mb = !empty($cb_opts['catalogo_beta_auto_gallery_mobile'])  || (!isset($cb_opts['catalogo_beta_auto_gallery_mobile'])  && !empty($cb_opts['catalogo_beta_auto_gallery']));
$auto_int    = intval($cb_opts['catalogo_beta_auto_gallery_interval'] ?? 5);
$horiz_swipe = !empty($cb_opts['catalogo_beta_enable_horizontal_swipe']);
$edge_arrows       = !empty($cb_opts['catalogo_beta_show_edge_arrows']);
$edge_autocollapse = !empty($cb_opts['catalogo_beta_edge_arrows_autocollapse']);
$intro_wiggle      = !empty($cb_opts['catalogo_beta_intro_wiggle']);

$anim_dur          = floatval($cb_opts['catalogo_beta_anim_duration'] ?? 0.45);
$price_merge_delay = intval($cb_opts['catalogo_beta_price_merge_delay'] ?? 600);
$price_unmerge_to  = intval($cb_opts['catalogo_beta_price_unmerge_timeout'] ?? 20000);
$price_fold_dir  = $cb_opts['catalogo_beta_price_fold_direction'] ?? 'unmerged_to_merged';
$edge_collapse_to  = intval($cb_opts['catalogo_beta_edge_collapse_timeout'] ?? 2500);
$title_overlay     = !empty($cb_opts['catalogo_beta_title_overlay_anim']) || ($text_anim === 'title_overlay');
$title_anim_dur    = floatval($cb_opts['catalogo_beta_title_anim_duration'] ?? 1.2);
$dt_font_scale     = intval($cb_opts['catalogo_beta_desktop_font_scale'] ?? 40);

$scale_title_dt    = intval($cb_opts['catalogo_beta_scale_title_desktop'] ?? $dt_font_scale);
$scale_price_dt    = intval($cb_opts['catalogo_beta_scale_price_desktop'] ?? $dt_font_scale);
$scale_aux_dt      = intval($cb_opts['catalogo_beta_scale_aux_desktop']   ?? $dt_font_scale);
$factor_title_dt   = round(1 + ($scale_title_dt / 100), 2);
$factor_price_dt   = round(1 + ($scale_price_dt / 100), 2);
$factor_aux_dt     = round(1 + ($scale_aux_dt / 100), 2);

$logo_collapsed_sz = intval($cb_opts['catalogo_beta_logo_collapsed_size'] ?? 22);
$hover_effect      = $cb_opts['catalogo_beta_hover_effect'] ?? 'none';

$intro_mode_dt     = $cb_opts['catalogo_beta_intro_mode_desktop'] ?? 'slide_down';
$intro_mode_mb     = $cb_opts['catalogo_beta_intro_mode_mobile']  ?? 'slide_down';
$logo_merge        = !isset($cb_opts['catalogo_beta_logo_merge']) || !empty($cb_opts['catalogo_beta_logo_merge']);

$peek_map = [
    'none'   => '1.0',
    'subtle' => '0.94',
    'medium' => '0.88',
    'large'  => '0.82',
];
$peek_factor = $peek_map[$sneak_peek] ?? '0.94';

// ─── Carga inicial de productos ───────────────────────────────────────────────
$result   = Koux_Catalogo_Beta::get_products($per_page, 1, 'all');
$products = $result['products'];
$has_more = $result['has_more'];
$categories = $show_cats ? Koux_Catalogo_Beta::get_categories() : [];

// ─── Nonce AJAX ──────────────────────────────────────────────────────────────
$ajax_nonce = wp_create_nonce('koux_catalogo_nonce');
$ajax_url   = admin_url('admin-ajax.php');

// ─── Google Font URL ──────────────────────────────────────────────────────────
$gfonts_map = [
    'Inter'             => 'Inter:wght@300;400;500;600;700;800',
    'Outfit'            => 'Outfit:wght@300;400;500;600;700;800',
    'Space Grotesk'     => 'Space+Grotesk:wght@300;400;500;600;700',
    'Roboto'            => 'Roboto:wght@300;400;500;700',
    'DM Sans'           => 'DM+Sans:wght@300;400;500;600;700',
    'Plus Jakarta Sans' => 'Plus+Jakarta+Sans:wght@300;400;500;600;700;800',
    'Montserrat'        => 'Montserrat:wght@300;400;500;600;700;800',
];
$gfont_query = $gfonts_map[$font] ?? 'Inter:wght@300;400;500;600;700;800';

?><!DOCTYPE html>
<html <?php language_attributes(); ?>>
<head>
    <meta charset="<?php bloginfo('charset'); ?>">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover">
    <meta name="theme-color" content="<?php echo esc_attr($bg); ?>">
    <title>Catálogo — <?php bloginfo('name'); ?></title>
    <meta name="description" content="Explorar el catálogo completo de <?php bloginfo('name'); ?>. Imágenes, precios y cuotas.">

    <!-- Google Fonts -->
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link href="https://fonts.googleapis.com/css2?family=<?php echo esc_attr($gfont_query); ?>&display=swap" rel="stylesheet">

    <?php wp_head(); ?>

    <style>
    /* ─── Reset & Base ──────────────────────────────────────────────────── */
    *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }

    :root {
        --cb-bg:          <?php echo esc_attr($bg); ?>;
        --cb-card-bg:     <?php echo esc_attr($card_bg); ?>;
        --cb-text:        <?php echo esc_attr($text_color); ?>;
        --cb-accent:      <?php echo esc_attr($accent); ?>;
        --cb-price:       <?php echo esc_attr($price_c); ?>;
        --cb-installment: <?php echo esc_attr($inst_c); ?>;
        --cb-header-bg:   <?php echo esc_attr($header_bg); ?>;
        --cb-font:        '<?php echo esc_attr($font); ?>', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
        --cb-fw-title:    <?php echo esc_attr($fw_title); ?>;
        --cb-fs-title:    <?php echo esc_attr($fs_title); ?>px;
        --cb-fs-price:    <?php echo esc_attr($fs_price); ?>px;
        --cb-radius:      <?php echo esc_attr($radius); ?>px;
        --cb-cols:        <?php echo esc_attr($cols_dt); ?>;
        --cb-cols-mb:     <?php echo esc_attr($cols_mb); ?>;
        --cb-rows-dt:     <?php echo esc_attr($rows_dt); ?>;
        --cb-rows-mb:     <?php echo esc_attr($rows_mb); ?>;
        --cb-gap:         6px;
        --cb-header-h:    60px;
        --cb-img-ratio:   <?php echo esc_attr($img_ratio === 'auto' ? 'auto' : str_replace('/', ' / ', $img_ratio)); ?>;
        --cb-img-fit:     <?php echo esc_attr($img_fit); ?>;
        --cb-img-bg:      <?php echo esc_attr($img_bg); ?>;
        --cb-text-align:  <?php echo esc_attr($txt_align); ?>;
        --cb-price-justify: <?php echo $txt_align === 'center' ? 'center' : ($txt_align === 'right' ? 'flex-end' : 'flex-start'); ?>;
        --cb-peek-factor: <?php echo esc_attr($peek_factor); ?>;
        --cb-anim-duration: <?php echo esc_attr($anim_dur); ?>s;
        --cb-title-anim-dur: <?php echo esc_attr($title_anim_dur); ?>s;
        --cb-dt-scale-title: <?php echo esc_attr($factor_title_dt); ?>;
        --cb-dt-scale-price: <?php echo esc_attr($factor_price_dt); ?>;
        --cb-dt-scale-aux: <?php echo esc_attr($factor_aux_dt); ?>;
        --cb-logo-collapsed-size: <?php echo esc_attr($logo_collapsed_sz); ?>px;
        --cb-overlay-title-color: <?php echo esc_attr($cb_opts['catalogo_beta_title_overlay_color'] ?? '#FFD700'); ?>;
        --cb-initial-title-color: <?php echo esc_attr($cb_opts['catalogo_beta_initial_title_color'] ?? $cb_opts['catalogo_beta_title_overlay_color'] ?? '#FFD700'); ?>;
        --cb-final-title-color: <?php echo esc_attr($cb_opts['catalogo_beta_final_title_color'] ?? '#FFFFFF'); ?>;
        --cb-controls-fade-opacity: <?php echo floatval(($cb_opts['catalogo_beta_controls_autofade_opacity'] ?? 20) / 100); ?>;
        --cb-arrow-v-size-mb: <?php echo intval($cb_opts['catalogo_beta_arrow_vertical_size_mobile'] ?? 14); ?>px;
        --cb-arrow-v-size-dt: <?php echo intval($cb_opts['catalogo_beta_arrow_vertical_size_desktop'] ?? 18); ?>px;
        --cb-arrow-h-size-mb: <?php echo intval($cb_opts['catalogo_beta_arrow_horizontal_size_mobile'] ?? 14); ?>px;
        --cb-arrow-h-size-dt: <?php echo intval($cb_opts['catalogo_beta_arrow_horizontal_size_desktop'] ?? 20); ?>px;
    }

    html, body {
        height: 100%;
        overflow: hidden;
        background: var(--cb-bg);
        color: var(--cb-text);
        font-family: var(--cb-font);
        -webkit-font-smoothing: antialiased;
        -moz-osx-font-smoothing: grayscale;
    }

    a { text-decoration: none; color: inherit; }
    img { display: block; max-width: 100%; }
    button { font-family: var(--cb-font); cursor: pointer; border: none; background: none; }

    /* ─── Layout principal ──────────────────────────────────────────────── */
    #cb-app {
        display: flex;
        flex-direction: column;
        height: 100dvh;
        height: 100vh; /* fallback */
        overflow: hidden;
    }

    /* ─── Header ────────────────────────────────────────────────────────── */
    #cb-header {
        height: var(--cb-header-h);
        flex-shrink: 0;
        background: var(--cb-header-bg);
        backdrop-filter: blur(20px);
        -webkit-backdrop-filter: blur(20px);
        border-bottom: 1px solid rgba(255,255,255,0.06);
        display: flex;
        align-items: center;
        padding: 0 12px;
        gap: 12px;
        z-index: 100;
        position: relative;
    }

    #cb-logo {
        font-size: 16px;
        font-weight: 800;
        letter-spacing: 0.12em;
        color: var(--cb-text);
        text-transform: uppercase;
        white-space: nowrap;
        flex-shrink: 0;
        padding: 0 4px;
        transition: all 0.45s cubic-bezier(0.16, 1, 0.3, 1);
    }

    #cb-logo a {
        color: inherit;
        display: inline-flex;
        align-items: center;
        position: relative;
        height: 24px;
    }

    #cb-logo .cb-logo-text {
        display: inline-block;
        max-width: 250px;
        overflow: hidden;
        white-space: nowrap;
        transition: opacity 0.45s cubic-bezier(0.16, 1, 0.3, 1),
                    max-width 0.45s cubic-bezier(0.16, 1, 0.3, 1),
                    transform 0.45s cubic-bezier(0.16, 1, 0.3, 1),
                    filter 0.45s ease;
        transform-origin: center left;
    }

    #cb-logo .cb-logo-icon {
        height: var(--cb-logo-collapsed-size, 36px);
        max-height: 48px;
        width: auto;
        max-width: 0px;
        opacity: 0;
        transform: scale(0.6);
        transition: opacity 0.45s cubic-bezier(0.16, 1, 0.3, 1),
                    max-width 0.45s cubic-bezier(0.16, 1, 0.3, 1),
                    transform 0.45s cubic-bezier(0.16, 1, 0.3, 1),
                    filter 0.45s ease;
        pointer-events: none;
        filter: drop-shadow(0 2px 4px rgba(0,0,0,0.3));
        object-fit: contain;
    }

    #cb-header.cb-logo-merged #cb-logo.has-merge .cb-logo-text {
        opacity: 0;
        max-width: 0px;
        transform: scale(0.6);
        filter: blur(4px);
        pointer-events: none;
    }

    #cb-header.cb-logo-merged #cb-logo.has-merge .cb-logo-icon {
        opacity: 1;
        max-width: 180px;
        width: auto;
        height: var(--cb-logo-collapsed-size, 36px);
        transform: scale(1);
        filter: blur(0);
        pointer-events: auto;
    }

    #cb-logo-sep {
        width: 1px;
        height: 20px;
        background: rgba(255,255,255,0.15);
        flex-shrink: 0;
    }

    /* ─── Categorías ────────────────────────────────────────────────────── */
    #cb-categories {
        display: flex;
        gap: 6px;
        overflow-x: auto;
        scrollbar-width: none;
        -webkit-overflow-scrolling: touch;
        flex: 1;
        align-items: center;
        padding: 4px 0;
    }
    #cb-categories::-webkit-scrollbar { display: none; }

    .cb-cat-pill {
        white-space: nowrap;
        padding: 5px 14px;
        border-radius: 20px;
        border: 1px solid rgba(255,255,255,0.14);
        color: rgba(255,255,255,0.65);
        font-size: 12px;
        font-family: var(--cb-font);
        font-weight: 500;
        background: transparent;
        cursor: pointer;
        transition: background 0.18s, color 0.18s, border-color 0.18s;
        letter-spacing: 0.02em;
    }

    .cb-cat-pill:hover {
        background: rgba(255,255,255,0.06);
        color: var(--cb-text);
    }

    .cb-cat-pill.active {
        background: var(--cb-accent);
        color: #000;
        border-color: var(--cb-accent);
        font-weight: 600;
    }

    /* ─── Carrito WooCommerce ────────────────────────────────────────────── */
    #cb-cart {
        flex-shrink: 0;
        padding: 6px 10px;
        border-radius: 8px;
        color: rgba(255,255,255,0.75);
        font-size: 12px;
        transition: color 0.2s, background 0.2s;
        display: flex;
        align-items: center;
        gap: 6px;
        position: relative;
        text-decoration: none;
    }
    #cb-cart:hover {
        color: var(--cb-accent);
        background: rgba(255,255,255,0.06);
    }
    .cb-cart-badge {
        background: var(--cb-accent);
        color: #000;
        font-size: 10px;
        font-weight: 800;
        min-width: 16px;
        height: 16px;
        border-radius: 10px;
        display: inline-flex;
        align-items: center;
        justify-content: center;
        padding: 0 4px;
        box-shadow: 0 0 8px rgba(201, 168, 76, 0.4);
    }

    /* ─── Carrito Desplegable (Side Cart Drawer) ─────────────────────────── */
    .cb-cart-overlay {
        position: fixed;
        inset: 0;
        background: rgba(0, 0, 0, 0.7);
        backdrop-filter: blur(8px);
        -webkit-backdrop-filter: blur(8px);
        z-index: 999;
        opacity: 0;
        pointer-events: none;
        transition: opacity 0.35s cubic-bezier(0.16, 1, 0.3, 1);
    }
    .cb-cart-overlay.open {
        opacity: 1;
        pointer-events: auto;
    }

    .cb-side-cart {
        position: fixed;
        top: 0;
        right: -100%;
        bottom: 0;
        width: 380px;
        max-width: 90vw;
        background: rgba(16, 16, 26, 0.96);
        backdrop-filter: blur(24px);
        -webkit-backdrop-filter: blur(24px);
        border-left: 1px solid rgba(255, 255, 255, 0.12);
        box-shadow: -10px 0 40px rgba(0, 0, 0, 0.8);
        z-index: 1000;
        display: flex;
        flex-direction: column;
        transition: right 0.4s cubic-bezier(0.16, 1, 0.3, 1);
        color: #e0e0e0;
        font-family: inherit;
    }
    .cb-side-cart.open {
        right: 0;
    }

    /* Off-Canvas Side Index (Izquierda — Portada sin Header) */
    .cb-side-index {
        position: fixed;
        top: 0;
        left: -100vw;
        width: 100vw;
        height: 100vh;
        background: var(--cb-bg, #0a0a0a);
        z-index: 99999;
        box-shadow: 10px 0 40px rgba(0, 0, 0, 0.8);
        transition: left 0.4s cubic-bezier(0.16, 1, 0.3, 1);
        color: #e0e0e0;
        display: flex;
        flex-direction: column;
        overflow: hidden;
    }
    .cb-side-index.open {
        left: 0;
    }
    #cb-index-overlay {
        position: fixed;
        top: 0;
        left: 0;
        right: 0;
        bottom: 0;
        background: rgba(0, 0, 0, 0.7);
        backdrop-filter: blur(8px);
        -webkit-backdrop-filter: blur(8px);
        z-index: 99998;
        opacity: 0;
        visibility: hidden;
        transition: opacity 0.3s ease, visibility 0.3s ease;
    }
    #cb-index-overlay.open {
        opacity: 1;
        visibility: visible;
    }
    #cb-side-index-close {
        position: absolute;
        top: 16px;
        right: 16px;
        z-index: 100000;
        background: rgba(0, 0, 0, 0.75);
        border: 1px solid rgba(255, 255, 255, 0.2);
        color: #fff;
        width: 40px;
        height: 40px;
        border-radius: 50%;
        display: flex;
        align-items: center;
        justify-content: center;
        cursor: pointer;
        backdrop-filter: blur(8px);
        transition: background 0.2s ease, transform 0.2s ease;
        box-shadow: 0 4px 12px rgba(0,0,0,0.5);
    }
    #cb-side-index-close:hover {
        background: var(--cb-accent, #c9a84c);
        color: #000;
        transform: scale(1.08);
    }
    #cb-side-index-inner {
        width: 100%;
        height: 100%;
        flex: 1;
        overflow: hidden;
    }

    #cb-side-cart-inner {
        display: flex;
        flex-direction: column;
        height: 100%;
        width: 100%;
    }

    .cb-side-cart-header {
        padding: 20px 22px;
        display: flex;
        align-items: center;
        justify-content: space-between;
        border-bottom: 1px solid rgba(255, 255, 255, 0.08);
    }
    .cb-side-cart-title {
        display: flex;
        align-items: center;
        gap: 10px;
        font-size: 16px;
        font-weight: 700;
        color: #fff;
        letter-spacing: 0.02em;
    }
    .cb-side-cart-title svg {
        color: var(--cb-accent, #c9a84c);
    }
    .cb-side-cart-badge-count {
        background: var(--cb-accent, #c9a84c);
        color: #000;
        font-size: 11px;
        font-weight: 800;
        padding: 2px 8px;
        border-radius: 12px;
    }
    .cb-side-cart-close {
        background: none;
        border: none;
        color: rgba(255, 255, 255, 0.6);
        font-size: 24px;
        cursor: pointer;
        line-height: 1;
        padding: 4px 8px;
        border-radius: 6px;
        transition: color 0.2s, background 0.2s;
    }
    .cb-side-cart-close:hover {
        color: #fff;
        background: rgba(255, 255, 255, 0.1);
    }

    .cb-side-cart-body {
        flex: 1;
        overflow-y: auto;
        padding: 16px 20px;
    }

    .cb-side-cart-empty {
        height: 100%;
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: center;
        text-align: center;
        padding: 40px 20px;
    }
    .cb-side-cart-empty-icon {
        margin-bottom: 16px;
    }
    .cb-side-cart-empty-title {
        font-size: 16px;
        font-weight: 600;
        color: #fff;
        margin: 0 0 6px;
    }
    .cb-side-cart-empty-subtitle {
        font-size: 13px;
        color: rgba(255, 255, 255, 0.5);
        margin: 0 0 20px;
    }
    .cb-side-cart-explore-btn {
        background: rgba(255, 255, 255, 0.08);
        border: 1px solid rgba(255, 255, 255, 0.15);
        color: #fff;
        padding: 10px 20px;
        border-radius: 8px;
        font-size: 13px;
        font-weight: 600;
        cursor: pointer;
        transition: all 0.2s;
    }
    .cb-side-cart-explore-btn:hover {
        background: var(--cb-accent, #c9a84c);
        color: #000;
        border-color: var(--cb-accent, #c9a84c);
    }

    .cb-side-cart-items {
        list-style: none;
        margin: 0;
        padding: 0;
        display: flex;
        flex-direction: column;
        gap: 16px;
    }
    .cb-side-cart-item {
        display: flex;
        gap: 14px;
        padding-bottom: 16px;
        border-bottom: 1px solid rgba(255, 255, 255, 0.06);
    }
    .cb-side-cart-item-thumb {
        width: 64px;
        height: 76px;
        border-radius: 8px;
        overflow: hidden;
        background: rgba(255, 255, 255, 0.05);
        flex-shrink: 0;
    }
    .cb-side-cart-item-thumb img {
        width: 100%;
        height: 100%;
        object-fit: cover;
    }
    .cb-side-cart-item-details {
        flex: 1;
        display: flex;
        flex-direction: column;
        justify-content: space-between;
    }
    .cb-side-cart-item-header {
        display: flex;
        justify-content: space-between;
        align-items: flex-start;
        gap: 8px;
    }
    .cb-side-cart-item-name {
        margin: 0;
        font-size: 13px;
        font-weight: 600;
        color: #fff;
        line-height: 1.3;
    }
    .cb-side-cart-remove {
        background: none;
        border: none;
        color: rgba(255, 255, 255, 0.4);
        font-size: 18px;
        cursor: pointer;
        padding: 0 4px;
        line-height: 1;
        transition: color 0.2s;
    }
    .cb-side-cart-remove:hover {
        color: #ff5555;
    }
    .cb-side-cart-item-price {
        font-size: 12px;
        color: rgba(255, 255, 255, 0.7);
        margin: 4px 0;
    }
    .cb-side-cart-item-actions {
        display: flex;
        align-items: center;
        justify-content: space-between;
        margin-top: 4px;
    }
    .cb-side-cart-qty-control {
        display: flex;
        align-items: center;
        background: rgba(255, 255, 255, 0.07);
        border: 1px solid rgba(255, 255, 255, 0.12);
        border-radius: 6px;
        overflow: hidden;
    }
    .cb-cart-qty-btn {
        background: none;
        border: none;
        color: #fff;
        width: 26px;
        height: 24px;
        font-size: 13px;
        font-weight: 700;
        cursor: pointer;
        transition: background 0.15s;
    }
    .cb-cart-qty-btn:hover {
        background: rgba(255, 255, 255, 0.15);
    }
    .cb-cart-qty-val {
        padding: 0 8px;
        font-size: 12px;
        font-weight: 700;
        color: #fff;
    }
    .cb-side-cart-item-subtotal {
        font-size: 13.5px;
        font-weight: 700;
        color: var(--cb-accent, #c9a84c);
    }

    .cb-side-cart-footer {
        padding: 18px 20px;
        border-top: 1px solid rgba(255, 255, 255, 0.08);
        background: rgba(10, 10, 18, 0.8);
        display: flex;
        flex-direction: column;
        gap: 12px;
    }
    .cb-side-cart-subtotal-row {
        display: flex;
        justify-content: space-between;
        align-items: center;
        font-size: 15px;
        font-weight: 600;
        color: #fff;
    }
    .cb-side-cart-subtotal-amount {
        font-size: 17px;
        font-weight: 800;
        color: var(--cb-accent, #c9a84c);
    }
    .cb-side-cart-badge-promo {
        display: flex;
        align-items: center;
        gap: 6px;
        font-size: 11px;
        color: #27ae60;
        background: rgba(39, 174, 96, 0.1);
        border: 1px solid rgba(39, 174, 96, 0.2);
        padding: 6px 10px;
        border-radius: 6px;
    }
    .cb-side-cart-checkout-btn {
        background: var(--cb-accent, #c9a84c);
        color: #000;
        text-decoration: none;
        padding: 12px 18px;
        border-radius: 8px;
        font-size: 14px;
        font-weight: 700;
        display: flex;
        align-items: center;
        justify-content: center;
        gap: 8px;
        transition: transform 0.2s, box-shadow 0.2s, background 0.2s;
        box-shadow: 0 4px 16px rgba(201, 168, 76, 0.3);
    }
    .cb-side-cart-checkout-btn:hover {
        background: #dfbd5a;
        transform: translateY(-1px);
        box-shadow: 0 6px 20px rgba(201, 168, 76, 0.45);
    }
    .cb-side-cart-view-cart-link {
        color: rgba(255, 255, 255, 0.6);
        text-decoration: none;
        text-align: center;
        font-size: 12px;
        transition: color 0.2s;
    }
    .cb-side-cart-view-cart-link:hover {
        color: #fff;
        text-decoration: underline;
    }

    /* ─── Catálogo snap-scroll ───────────────────────────────────────────── */
    #cb-catalog {
        flex: 1;
        overflow-y: scroll;
        scroll-snap-type: y mandatory;
        scroll-behavior: smooth;
        -webkit-overflow-scrolling: touch;
        overscroll-behavior-y: contain;
        scrollbar-width: none;
        background: var(--cb-bg);
        opacity: 1;
        transition: opacity 0.25s ease;
    }
    #cb-catalog.cb-catalog-init {
        opacity: 0 !important;
        visibility: hidden !important;
    }
    #cb-catalog::-webkit-scrollbar { display: none; }

    /* ─── Filas (snap targets) ──────────────────────────────────────────── */
    .cb-row {
        scroll-snap-align: start;
        scroll-snap-stop: always;
        height: calc((100dvh - var(--cb-header-h)) * var(--cb-peek-factor));
        max-height: calc((100dvh - var(--cb-header-h)) * var(--cb-peek-factor));
        min-height: calc((100vh  - var(--cb-header-h)) * var(--cb-peek-factor));
        display: grid;
        grid-template-columns: repeat(var(--cb-cols-mb, 2), 1fr);
        grid-template-rows: repeat(var(--cb-rows-mb, 1), 1fr);
        /* Each card row inside the grid gets equal share of the row height */
        grid-auto-rows: 1fr;
        gap: var(--cb-gap);
        padding: var(--cb-gap);
        align-items: stretch;   /* Cards stretch to fill cell height */
        transition: transform 0.3s cubic-bezier(0.2, 0.9, 0.3, 1), opacity 0.3s ease;
        will-change: transform, opacity;
        box-sizing: border-box;
        overflow: hidden;       /* Clip any overflow caused by content */
    }
    @media (min-width: 768px) {
        .cb-row {
            grid-template-columns: repeat(var(--cb-cols, 3), 1fr);
            grid-template-rows: repeat(var(--cb-rows-dt, 1), 1fr);
            height:     calc((100dvh - var(--cb-header-h)) * var(--cb-peek-factor));
            max-height: calc((100dvh - var(--cb-header-h)) * var(--cb-peek-factor));
            min-height: calc((100vh  - var(--cb-header-h)) * var(--cb-peek-factor));
        }
    }

    /* ─── Cards: base ────────────────────────────────────────────────────── */
    .cb-card {
        border-radius: var(--cb-radius);
        overflow: hidden;
        background: var(--cb-card-bg);
        display: flex;
        flex-direction: column;
        position: relative;
        will-change: transform;
        min-height: 0;
        height: 100%;
        transition: transform 0.3s cubic-bezier(0.25, 1, 0.5, 1),
                    box-shadow 0.3s cubic-bezier(0.25, 1, 0.5, 1),
                    border-color 0.3s ease;
    }

    /* Hover Effect Variants — Strictly on :hover (mouse interaction), not on auto-gallery */
    .cb-hover-lift_shadow.cb-card:hover {
        transform: translateY(-5px) scale(1.015);
        box-shadow: 0 16px 36px rgba(0, 0, 0, 0.55), 0 0 1px rgba(255, 255, 255, 0.15);
        z-index: 5;
    }

    .cb-hover-scale_image.cb-card:hover .cb-card__image--primary {
        transform: scale(1.08);
    }

    .cb-hover-glow.cb-card:hover {
        box-shadow: 0 0 0 2px var(--cb-initial-title-color, #FFD700), 0 0 32px var(--cb-initial-title-color, #FFD700), 0 12px 36px rgba(0, 0, 0, 0.7);
        transform: translateY(-4px) scale(1.01);
        z-index: 5;
    }
    .cb-hover-glow.cb-card:hover .cb-card__name,
    .cb-hover-border_beam.cb-card:hover .cb-card__name {
        color: var(--cb-initial-title-color, #FFD700);
        text-shadow: 0 0 16px var(--cb-initial-title-color, #FFD700), 0 2px 10px rgba(0, 0, 0, 0.85);
    }

    /* Hover Effect: Border Beam & Glow (Línea de luz que recorre bordes) */
    .cb-hover-border_beam.cb-card {
        position: relative;
    }
    .cb-hover-border_beam.cb-card::before {
        content: '';
        position: absolute;
        top: -50%;
        left: -50%;
        width: 200%;
        height: 200%;
        background: conic-gradient(transparent 70%, var(--cb-accent) 92%, #ffffff 100%);
        opacity: 0;
        transition: opacity 0.35s ease;
        pointer-events: none;
        z-index: 10;
        transform-origin: center center;
    }
    .cb-hover-border_beam.cb-card:hover {
        box-shadow: 0 0 0 1px var(--cb-accent), 0 0 24px rgba(201, 168, 76, 0.4), 0 12px 36px rgba(0, 0, 0, 0.6);
        transform: translateY(-4px) scale(1.01);
        z-index: 5;
    }
    .cb-hover-border_beam.cb-card:hover::before {
        opacity: 1;
        animation: cb-beam-spin 3s linear infinite;
    }
    @keyframes cb-beam-spin {
        100% { transform: rotate(360deg); }
    }

    .cb-card__link {
        display: flex;
        flex-direction: column;
        flex: 1 1 0;
        min-height: 0;
        text-decoration: none;
        color: inherit;
        overflow: hidden;
    }

    /*
     * Image wrap: maintains the configured aspect ratio (default 4:5 portrait).
     * max-height: 100% → can't overflow the card.
     * width: auto      → derives width FROM height, so the portrait box is always fully visible.
     * margin: 0 auto   → centers horizontally inside the card if narrower than card width.
     *
     * This means: in a landscape cell (wider than tall), the image box becomes narrower
     * than the card width, showing the FULL jacket instead of cropping it.
     */
    .cb-card__image-wrap {
        position: relative;
        flex: 1 1 0;
        min-height: 0;
        /* Derive width from height and aspect ratio — this is the KEY fix */
        aspect-ratio: var(--cb-img-ratio, 4/5);
        max-height: 100%;
        max-width: 100%;
        width: auto;
        align-self: center;
        overflow: hidden;
        background: var(--cb-img-bg);
    }

    .cb-card__image {
        position: absolute;
        inset: 0;
        width: 100%;
        height: 100%;
        /* Within the correctly-sized 4:5 box, cover fills it without cropping the jacket */
        object-fit: var(--cb-img-fit, cover);
        object-position: center center;
        display: block;
        transition: transform 0.4s cubic-bezier(0.25, 0.46, 0.45, 0.94), opacity 0.4s ease;
    }

    .cb-card__image--primary {
        position: absolute;
        inset: 0;
        z-index: 1;
    }
    .cb-card__image--secondary {
        position: absolute;
        inset: 0;
        z-index: 2;
        opacity: 0;
        pointer-events: none;
    }

    /* Galería Dots */
    .cb-card__gallery-dots {
        position: absolute;
        bottom: 6px;
        left: 50%;
        transform: translateX(-50%);
        display: flex;
        gap: 4px;
        z-index: 3;
        pointer-events: none;
        <?php if (empty($cb_opts['catalogo_beta_show_gallery_dots'])): ?>
        display: none !important;
        <?php endif; ?>
    }
    .cb-gallery-dot {
        width: 5px;
        height: 5px;
        border-radius: 50%;
        background: rgba(255,255,255,0.4);
        transition: background 0.2s, transform 0.2s;
    }
    .cb-gallery-dot.active {
        background: #fff;
        transform: scale(1.3);
    }
    .cb-card.cb-card--active-mobile .cb-gallery-dot:first-child,
    .cb-card:hover .cb-gallery-dot:first-child {
        background: rgba(255,255,255,0.4);
        transform: scale(1);
    }
    .cb-card.cb-card--active-mobile .cb-gallery-dot:nth-child(2),
    .cb-card:hover .cb-gallery-dot:nth-child(2) {
        background: #fff;
        transform: scale(1.3);
    }

    /* Transiciones 2da Foto */
    /* Crossfade */
    .cb-gal-crossfade.cb-card:hover .cb-card__image--secondary,
    .cb-gal-crossfade.cb-card.cb-card--active-mobile .cb-card__image--secondary {
        opacity: 1;
        transform: scale(1.02);
    }
    /* Slide */
    .cb-gal-slide .cb-card__image--secondary {
        opacity: 1;
        transform: translateX(100%);
    }
    .cb-gal-slide.cb-card:hover .cb-card__image--secondary,
    .cb-gal-slide.cb-card.cb-card--active-mobile .cb-card__image--secondary {
        transform: translateX(0);
    }
    /* Zoom */
    .cb-gal-zoom .cb-card__image--secondary {
        transform: scale(1.15);
        opacity: 0;
    }
    .cb-gal-zoom.cb-card:hover .cb-card__image--primary,
    .cb-gal-zoom.cb-card.cb-card--active-mobile .cb-card__image--primary {
        transform: scale(0.92);
        opacity: 0.3;
    }
    .cb-gal-zoom.cb-card:hover .cb-card__image--secondary,
    .cb-gal-zoom.cb-card.cb-card--active-mobile .cb-card__image--secondary {
        opacity: 1;
        transform: scale(1);
    }

    /* Info bar: fixed height at bottom, does NOT compete with image */
    .cb-card__info {
        flex: 0 0 auto;
        padding: <?php echo $compact_sp ? '6px 8px 8px' : '10px 12px 12px'; ?>;
        display: flex;
        flex-direction: column;
        justify-content: flex-end;
        text-align: var(--cb-text-align);
        background: linear-gradient(to bottom, transparent 0%, var(--cb-card-bg) 100%);
        width: 100%;
    }

    .cb-card__name {
        font-size: var(--cb-fs-title);
        font-weight: var(--cb-fw-title);
        color: var(--cb-final-title-color, var(--cb-text));
        line-height: 1.25;
        margin-bottom: 5px;
        letter-spacing: -0.01em;
        text-transform: uppercase;
        transition: color 0.3s ease, text-shadow 0.3s ease, transform 0.3s ease;
    }

    /* ─── Price Block — animación "label merge" ──────────────────────────── */
    .cb-price-block {
        display: flex;
        flex-direction: column;
        gap: 3px;
        margin-bottom: 0;
    }

    /* Fila del precio: precio + etiqueta "en Transferencia" */
    /* Fila del precio: precio + etiqueta "en Transferencia" */
    .cb-price-row {
        display: flex;
        align-items: baseline;
        justify-content: var(--cb-price-justify, flex-start);
        gap: 0;
        overflow: hidden;
        position: relative;
        width: 100%;
    }

    .cb-price-amount {
        font-size: var(--cb-fs-price);
        font-weight: 700;
        color: var(--cb-price);
        letter-spacing: -0.02em;
        line-height: 1;
        position: relative;
        z-index: 2;
        transition: font-size 0.45s cubic-bezier(0.34, 1.56, 0.64, 1),
                    letter-spacing 0.45s ease;
    }

    .cb-price-amount--empty { opacity: 0.4; }

    /*
     * Etiqueta "en Transferencia":
     * Estado expandido (default): visible a la derecha del precio
     * Estado mergeado (.cb-price-merged): se mueve detrás del número, se achica y desvanece
     */
    .cb-price-label {
        font-size: 0.84em;
        font-weight: 550;
        color: rgba(255, 255, 255, 0.92);
        margin-left: 5px;
        max-width: 200px;
        white-space: nowrap;
        position: relative;
        z-index: 1;
        opacity: 1;
        transform: translateX(0) scale(1);
        transform-origin: left center;
        transition: opacity 0.4s ease,
                    max-width 0.45s cubic-bezier(0.34, 1.56, 0.64, 1),
                    transform 0.45s cubic-bezier(0.34, 1.56, 0.64, 1),
                    margin-left 0.45s ease,
                    font-size 0.45s ease;
    }

    /* Estado mergeado: el label se encoge detrás del precio */
    .cb-price-merged .cb-price-label {
        opacity: 0;
        max-width: 0px;
        transform: translateX(-100%) scale(0.4);
        margin-left: 0px;
        font-size: 0.3em;
        pointer-events: none;
    }
    /* El precio se hace un poco más grande cuando el label se fusiona */
    .cb-price-merged .cb-price-amount {
        letter-spacing: -0.03em;
    }

    /* Fila de cuotas: texto + total entre paréntesis */
    .cb-inst-row {
        display: flex;
        align-items: baseline;
        justify-content: var(--cb-price-justify, flex-start);
        gap: 0;
        overflow: hidden;
        position: relative;
        width: 100%;
    }

    .cb-inst-text {
        font-size: 12px;
        color: var(--cb-installment);
        font-weight: 600;
        line-height: 1.2;
        opacity: 0.95;
        position: relative;
        z-index: 2;
        transition: font-size 0.45s ease;
    }

    /*
     * Total de cuotas "($xxx.xxx)":
     * Estado expandido: visible a la derecha del texto cuotas
     * Estado mergeado: se mueve detrás y desaparece
     */
    .cb-inst-total {
        font-size: 11.5px;
        font-weight: 500;
        color: rgba(255, 255, 255, 0.78);
        font-style: italic;
        margin-left: 4px;
        max-width: 180px;
        white-space: nowrap;
        position: relative;
        z-index: 1;
        opacity: 1;
        transform: translateX(0) scale(1);
        transform-origin: left center;
        transition: opacity 0.4s ease,
                    max-width 0.45s cubic-bezier(0.34, 1.56, 0.64, 1),
                    transform 0.45s cubic-bezier(0.34, 1.56, 0.64, 1),
                    margin-left 0.45s ease;
    }
    .cb-inst-total--subtle { font-style: normal; color: rgba(255,255,255,0.55); }

    .cb-price-merged .cb-inst-total {
        opacity: 0;
        max-width: 0px;
        transform: translateX(-100%) scale(0.4);
        margin-left: 0px;
        pointer-events: none;
    }

    /* Compat: antiguas clases por si quedara algo en el DOM */
    .cb-card__price--noprice { opacity: 0.4; }

    /* ─── Variante: MINIMAL ──────────────────────────────────────────────── */
    .cb-design-minimal .cb-card {
        box-shadow: 0 1px 8px rgba(0,0,0,0.25);
    }

    .cb-design-minimal .cb-card__name {
        font-weight: 500;
        text-transform: uppercase;
        letter-spacing: 0.04em;
        font-size: calc(var(--cb-fs-title) - 1px);
    }

    .cb-design-minimal .cb-card__info {
        background: var(--cb-card-bg);
    }

    /* ─── Variante: EDITORIAL ────────────────────────────────────────────── */
    .cb-design-editorial .cb-card {
        position: relative;
        box-shadow: 0 4px 24px rgba(0,0,0,0.4);
    }

    .cb-design-editorial .cb-card__image-wrap::after {
        content: '';
        position: absolute;
        inset: 0;
        background: linear-gradient(to bottom, transparent 40%, rgba(0,0,0,0.82) 100%);
        pointer-events: none;
    }

    .cb-design-editorial .cb-card__info {
        position: absolute;
        bottom: 0;
        left: 0;
        right: 0;
        padding: 10px 12px 12px;
        background: transparent;
        z-index: 2;
    }

    .cb-design-editorial .cb-card__name {
        font-weight: 300;
        letter-spacing: 0.08em;
        font-size: calc(var(--cb-fs-title) + 1px);
        text-shadow: 0 1px 3px rgba(0,0,0,0.5);
    }

    .cb-design-editorial .cb-price-amount {
        font-weight: 800;
        font-size: calc(var(--cb-fs-price) + 1px);
        text-shadow: 0 1px 4px rgba(0,0,0,0.5);
    }

    /* Badge de cuotas superpuesto en editorial */
    .cb-card__installment-badge {
        position: absolute;
        top: 10px;
        right: 10px;
        background: var(--cb-accent);
        color: #000;
        font-size: 10px;
        font-weight: 700;
        padding: 3px 8px;
        border-radius: 12px;
        z-index: 3;
        letter-spacing: 0.02em;
    }

    /* Card grande en editorial (feature card) */
    .cb-design-editorial .cb-card--feature {
        grid-column: span 2;
    }

    .cb-design-editorial .cb-card--feature .cb-card__name {
        font-size: calc(var(--cb-fs-title) + 3px);
    }

    /* ─── Variante: BRUTALIST ────────────────────────────────────────────── */
    .cb-design-brutalist .cb-card {
        border: 1px solid rgba(255,255,255,0.08);
        border-radius: calc(var(--cb-radius) * 0.6);
        transition: border-color 0.15s, transform 0.2s cubic-bezier(0.34, 1.56, 0.64, 1);
    }

    .cb-design-brutalist .cb-card:hover {
        border-color: var(--cb-accent);
    }

    .cb-design-brutalist .cb-card__image-wrap {
        position: relative;
    }

    /* Badge de precio dentro de la imagen (brutalist) */
    .cb-card__price-badge {
        position: absolute;
        bottom: 8px;
        left: 8px;
        background: rgba(0,0,0,0.72);
        backdrop-filter: blur(8px);
        -webkit-backdrop-filter: blur(8px);
        border: 1px solid rgba(255,255,255,0.12);
        border-radius: 6px;
        padding: 4px 8px;
        z-index: 2;
    }

    .cb-card__price-badge-cash {
        font-size: calc(var(--cb-fs-price) - 2px);
        font-weight: 800;
        color: var(--cb-price);
        letter-spacing: -0.02em;
    }

    .cb-design-brutalist .cb-card__info {
        background: color-mix(in srgb, var(--cb-card-bg), #000 20%);
        padding: 8px 10px 10px;
        border-top: 1px solid rgba(255,255,255,0.05);
    }

    .cb-design-brutalist .cb-card__name {
        font-weight: 800;
        text-transform: uppercase;
        font-size: calc(var(--cb-fs-title) - 1px);
        letter-spacing: 0.03em;
    }

    /* Línea cuotas inline (brutalist) */
    .cb-card__installment-line {
        display: flex;
        align-items: center;
        gap: 4px;
        margin-top: 2px;
    }

    .cb-card__installment-count {
        font-size: 11px;
        font-weight: 700;
        color: var(--cb-installment);
    }

    .cb-card__installment-sep {
        color: rgba(255,255,255,0.25);
        font-size: 11px;
    }

    .cb-card__installment-line .cb-card__installment {
        font-size: 11px;
        color: var(--cb-installment);
        font-weight: 600;
    }

    /* ─── Loading state ──────────────────────────────────────────────────── */
    @keyframes cb-shimmer {
        0%   { background-position: -200% center; }
        100% { background-position:  200% center; }
    }

    .cb-card--loading .cb-card__image {
        background: linear-gradient(90deg, #1a1a2e 25%, #2d2d44 50%, #1a1a2e 75%);
        background-size: 200% 100%;
        animation: cb-shimmer 1.5s infinite linear;
    }

    /* ─── Loader more / spinner ──────────────────────────────────────────── */
    #cb-loader {
        display: flex;
        align-items: center;
        justify-content: center;
        padding: 24px;
        color: rgba(255,255,255,0.3);
        font-size: 13px;
        gap: 8px;
    }

    @keyframes cb-spin {
        to { transform: rotate(360deg); }
    }

    .cb-spinner {
        width: 18px;
        height: 18px;
        border: 2px solid rgba(255,255,255,0.1);
        border-top-color: var(--cb-accent);
        border-radius: 50%;
        animation: cb-spin 0.7s linear infinite;
        display: none;
    }

    .cb-spinner.visible { display: block; }

    /* ─── Indicador de posición (dots) ──────────────────────────────────── */
    #cb-progress {
        position: fixed;
        right: 10px;
        top: 50%;
        transform: translateY(-50%);
        display: flex;
        flex-direction: column;
        gap: 6px;
        z-index: 200;
        pointer-events: none;
    }

    .cb-dot {
        width: 4px;
        height: 4px;
        border-radius: 50%;
        background: rgba(255,255,255,0.2);
        transition: background 0.2s, transform 0.2s;
    }

    .cb-dot.active {
        background: var(--cb-accent);
        transform: scale(1.6);
    }

    /* ─── Toast ──────────────────────────────────────────────────────────── */
    #cb-toast {
        position: fixed;
        bottom: 24px;
        left: 50%;
        transform: translateX(-50%) translateY(20px);
        background: rgba(30,30,30,0.9);
        backdrop-filter: blur(12px);
        color: #fff;
        font-size: 12px;
        padding: 8px 18px;
        border-radius: 20px;
        opacity: 0;
        pointer-events: none;
        transition: opacity 0.2s, transform 0.2s;
        white-space: nowrap;
        z-index: 500;
    }

    #cb-toast.show {
        opacity: 1;
        transform: translateX(-50%) translateY(0);
    }

    /* ─── Animación de entrada de cards y textos ───────────────────────── */
    @keyframes cb-card-in {
        from { opacity: 0; transform: translateY(12px); }
        to   { opacity: 1; transform: translateY(0); }
    }

    .cb-card {
        animation: cb-card-in 0.3s cubic-bezier(0.25, 0.46, 0.45, 0.94) both;
    }

    /* Animación A: Slide & Fade */
    .cb-anim-slide_fade .cb-card__name,
    .cb-anim-slide_fade .cb-price-block {
        opacity: 0;
        transform: translateY(10px);
        transition: opacity var(--cb-anim-duration, 0.45s) cubic-bezier(0.16, 1, 0.3, 1), transform var(--cb-anim-duration, 0.45s) cubic-bezier(0.16, 1, 0.3, 1);
    }
    .cb-row--active .cb-anim-slide_fade .cb-card__name { opacity: 1; transform: translateY(0); transition-delay: 0.05s; }
    .cb-row--active .cb-anim-slide_fade .cb-price-block { opacity: 1; transform: translateY(0); transition-delay: 0.12s; }

    /* Animación B: Blur-in */
    .cb-anim-blur_in .cb-card__name,
    .cb-anim-blur_in .cb-price-block {
        opacity: 0;
        filter: blur(5px);
        transition: opacity var(--cb-anim-duration, 0.45s) ease, filter var(--cb-anim-duration, 0.45s) ease;
    }
    .cb-row--active .cb-anim-blur_in .cb-card__name { opacity: 1; filter: blur(0); transition-delay: 0.05s; }
    .cb-row--active .cb-anim-blur_in .cb-price-block { opacity: 1; filter: blur(0); transition-delay: 0.12s; }

    /* Animación C: Mask Reveal */
    .cb-anim-mask_reveal .cb-card__name,
    .cb-anim-mask_reveal .cb-price-block {
        clip-path: inset(0 0 100% 0);
        transition: clip-path var(--cb-anim-duration, 0.45s) cubic-bezier(0.25, 1, 0.5, 1);
    }
    .cb-row--active .cb-anim-mask_reveal .cb-card__name { clip-path: inset(0 0 0 0); transition-delay: 0.05s; }
    .cb-row--active .cb-anim-mask_reveal .cb-price-block { clip-path: inset(0 0 0 0); transition-delay: 0.12s; }

    /* Animación D: Title Overlay Drop (Superpuesto en foto a posición normal) */
    @keyframes cb-title-drop-in {
        0% {
            font-size: var(--cb-overlay-title-fs, calc(var(--cb-fs-title) + 6px));
            font-weight: 900;
            letter-spacing: 0.02em;
            transform: translateY(-46px) scale(1.12);
            background: transparent;
            color: var(--cb-initial-title-color, #FFD700);
            text-shadow: 0 0 18px var(--cb-initial-title-color, #FFD700), 0 2px 10px rgba(0, 0, 0, 0.85);
            border: none;
            padding: 0;
            border-radius: 0;
            backdrop-filter: none;
            -webkit-backdrop-filter: none;
            box-shadow: none;
            z-index: 25;
            width: 100%;
            max-width: 100%;
            margin: 0;
        }
        35% {
            font-size: var(--cb-overlay-title-fs, calc(var(--cb-fs-title) + 6px));
            font-weight: 900;
            letter-spacing: 0.02em;
            transform: translateY(-46px) scale(1.12);
            background: transparent;
            color: var(--cb-initial-title-color, #FFD700);
            text-shadow: 0 0 18px var(--cb-initial-title-color, #FFD700), 0 2px 10px rgba(0, 0, 0, 0.85);
            border: none;
            padding: 0;
            border-radius: 0;
            backdrop-filter: none;
            -webkit-backdrop-filter: none;
            box-shadow: none;
        }
        100% {
            font-size: var(--cb-final-title-fs, var(--cb-fs-title));
            font-weight: var(--cb-fw-title);
            letter-spacing: -0.01em;
            transform: translateY(0) scale(1);
            background: transparent;
            color: var(--cb-final-title-color, #FFFFFF);
            text-shadow: none;
            border: none;
            padding: 0;
            border-radius: 0;
            box-shadow: none;
            backdrop-filter: none;
            -webkit-backdrop-filter: none;
            margin: 0;
            width: 100%;
            max-width: 100%;
        }
    }

    .cb-anim-title_overlay .cb-card__name {
        position: relative;
        font-size: var(--cb-overlay-title-fs, calc(var(--cb-fs-title) + 6px));
        font-weight: 900;
        letter-spacing: 0.02em;
        transform: translateY(-46px) scale(1.12);
        background: transparent;
        color: var(--cb-initial-title-color, #FFD700);
        text-shadow: 0 0 18px var(--cb-initial-title-color, #FFD700), 0 2px 10px rgba(0, 0, 0, 0.85);
        border: none;
        padding: 0;
        border-radius: 0;
        backdrop-filter: none;
        -webkit-backdrop-filter: none;
        box-shadow: none;
        z-index: 25;
        width: 100%;
        max-width: 100%;
        margin: 0;
    }

    .cb-row--active .cb-anim-title_overlay .cb-card__name {
        animation: cb-title-drop-in var(--cb-title-anim-dur, 1.2s) cubic-bezier(0.16, 1, 0.3, 1) forwards;
    }

    /* Flecha Indicadora de Scroll Vertical */
    .cb-scroll-indicator {
        position: fixed;
        bottom: 20px;
        left: 50%;
        transform: translateX(-50%);
        z-index: 180;
        cursor: pointer;
        display: flex;
        align-items: center;
        gap: 6px;
        padding: 8px 14px;
        border-radius: 20px;
        background: rgba(20,20,20,0.78);
        backdrop-filter: blur(10px);
        -webkit-backdrop-filter: blur(10px);
        border: 1px solid rgba(255,255,255,0.12);
        color: var(--cb-accent);
        font-size: var(--cb-arrow-v-size-mb, 14px);
        font-weight: 600;
        transition: opacity 0.35s ease, transform 0.3s cubic-bezier(0.34, 1.56, 0.64, 1);
        animation: cb-indicator-bounce 2s infinite ease-in-out;
    }
    .cb-scroll-indicator svg {
        width: var(--cb-arrow-v-size-mb, 14px);
        height: var(--cb-arrow-v-size-mb, 14px);
        transition: transform 0.22s cubic-bezier(0.34, 1.56, 0.64, 1);
    }
    @media (min-width: 641px) {
        .cb-scroll-indicator {
            font-size: var(--cb-arrow-v-size-dt, 18px);
        }
        .cb-scroll-indicator svg {
            width: var(--cb-arrow-v-size-dt, 18px);
            height: var(--cb-arrow-v-size-dt, 18px);
        }
    }
    .cb-autofaded {
        opacity: var(--cb-controls-fade-opacity, 0.2) !important;
    }
    .cb-scroll-indicator svg {
        transition: transform 0.22s cubic-bezier(0.34, 1.56, 0.64, 1);
    }
    .cb-scroll-indicator.cb-scroll-stretching svg {
        transform: scaleY(1.42) scaleX(0.9) translateY(1px);
    }
    @media (hover: hover) {
        .cb-scroll-indicator:hover {
            border-color: var(--cb-accent);
            box-shadow: 0 0 16px rgba(255,255,255,0.22);
        }
        .cb-scroll-indicator:hover svg {
            transform: scaleY(1.35) translateY(1px);
        }
    }
    .cb-scroll-indicator.hidden {
        opacity: 0;
        pointer-events: none;
        transform: translateX(-50%) translateY(12px);
    }
    @keyframes cb-indicator-bounce {
        0%, 20%, 50%, 80%, 100% { transform: translateX(-50%) translateY(0); }
        40% { transform: translateX(-50%) translateY(-6px); }
        60% { transform: translateX(-50%) translateY(-3px); }
    }

    /* ─── Responsive mobile ──────────────────────────────────────────────── */
    @media (max-width: 640px) {
        :root {
            --cb-cols:    var(--cb-cols-mb);
            --cb-gap:     4px;
            --cb-header-h: 52px;
        }

        #cb-header { padding: 0 8px; gap: 8px; }
        #cb-logo { font-size: 14px; padding: 0 4px; }

        .cb-cat-pill { font-size: 11px; padding: 4px 10px; }

        .cb-card__info { padding: 7px 8px 9px; }
        .cb-card__name { font-size: calc(var(--cb-fs-title) - 2px); margin-bottom: 3px; }
        .cb-card__price { font-size: calc(var(--cb-fs-price) - 2px); }
        .cb-price-label { font-size: 0.82em; font-weight: 550; }
        .cb-inst-text { font-size: 11.5px; }
        .cb-inst-total { font-size: 11px; }
        .cb-card__installment { font-size: 11px; }
        .cb-card__price-badge-cash { font-size: calc(var(--cb-fs-price) - 4px); }
        .cb-card__installment-badge { font-size: 10px; padding: 2px 6px; }

        #cb-progress { display: none; }
    }

    /* ─── Escala de Tipografía en Desktop (%) ──────────────────────────────── */
    @media (min-width: 641px) {
        .cb-card__name {
            --cb-final-title-fs: calc(var(--cb-fs-title) * var(--cb-dt-font-factor, 1.4));
            --cb-overlay-title-fs: calc((var(--cb-fs-title) + 6px) * var(--cb-dt-font-factor, 1.4));
            font-size: var(--cb-final-title-fs);
        }
        .cb-price-amount {
            font-size: calc(var(--cb-fs-price) * var(--cb-dt-font-factor, 1.4));
        }
        .cb-price-label {
            font-size: calc(0.84em * var(--cb-dt-font-factor, 1.4));
        }
        .cb-inst-text {
            font-size: calc(12px * var(--cb-dt-font-factor, 1.4));
        }
        .cb-inst-total {
            font-size: calc(11.5px * var(--cb-dt-font-factor, 1.4));
        }
    }

    /* Columnas 1 en mobile si está configurado así */
    <?php if ($cols_mb === 1): ?>
    @media (max-width: 640px) {
        :root { --cb-cols-mb: 1; }
        .cb-design-editorial .cb-card--feature { grid-column: span 1; }
    }
    <?php endif; ?>

    /* Editorial: feature card (1 grande + 2 normales) */
    <?php if ($design === 'editorial'): ?>
    @media (min-width: 641px) {
        /* Cada grupo de 3: el primero ocupa 2 columnas */
        .cb-card:nth-child(3n+1) { grid-column: span 2; }
    }
    <?php endif; ?>

    /* ─── Edge Floating Category Hint Arrows ────────────────────────────── */
    .cb-edge-arrow {
        position: fixed;
        top: 50%;
        transform: translateY(-50%);
        z-index: 110;
        background: rgba(20, 20, 20, 0.88);
        backdrop-filter: blur(16px);
        -webkit-backdrop-filter: blur(16px);
        border: 1px solid rgba(255, 255, 255, 0.15);
        color: var(--cb-text);
        padding: 8px 14px;
        border-radius: 24px;
        font-size: var(--cb-arrow-h-size-mb, 14px);
        font-weight: 600;
        display: flex;
        align-items: center;
        gap: 6px;
        cursor: pointer;
        box-shadow: 0 8px 24px rgba(0,0,0,0.5);
        transition: opacity 0.35s ease, transform 0.35s ease, border-color 0.25s ease, background 0.25s ease;
        user-select: none;
        white-space: nowrap;
    }
    .cb-edge-arrow svg {
        width: var(--cb-arrow-h-size-mb, 14px);
        height: var(--cb-arrow-h-size-mb, 14px);
        flex-shrink: 0;
    }
    @media (min-width: 641px) {
        .cb-edge-arrow {
            font-size: var(--cb-arrow-h-size-dt, 20px);
        }
        .cb-edge-arrow svg {
            width: var(--cb-arrow-h-size-dt, 20px);
            height: var(--cb-arrow-h-size-dt, 20px);
        }
    }
    .cb-edge-label {
        max-width: 280px;
        opacity: 1;
        white-space: nowrap !important;
        overflow: hidden !important;
        text-overflow: ellipsis;
        transition: max-width 0.4s cubic-bezier(0.4, 0, 0.2, 1), opacity 0.35s ease;
        display: inline-block;
        vertical-align: middle;
        line-height: 1;
    }
    .cb-edge-arrow.collapsed .cb-edge-label {
        max-width: 0px !important;
        opacity: 0 !important;
        margin: 0 !important;
        padding: 0 !important;
    }
    .cb-edge-arrow.collapsed {
        padding: 8px 10px;
        gap: 0;
    }
    .cb-edge-arrow--prev {
        left: 12px;
        animation: cb-pulse-left 2.5s infinite ease-in-out;
    }
    .cb-edge-arrow--next {
        right: 12px;
        animation: cb-pulse-right 2.5s infinite ease-in-out;
    }
    .cb-edge-arrow.hidden {
        opacity: 0;
        pointer-events: none;
        transform: translateY(-50%) scale(0.85);
    }

    /* Desktop Hover en Flechas Flotantes Laterales */
    @media (hover: hover) {
        .cb-edge-arrow:hover {
            border-color: var(--cb-accent);
            box-shadow: 0 0 20px rgba(255,255,255,0.25);
        }
        .cb-edge-arrow--prev:hover {
            transform: translateY(-50%) scaleX(1.22) translateX(-3px) !important;
        }
        .cb-edge-arrow--next:hover {
            transform: translateY(-50%) scaleX(1.22) translateX(3px) !important;
        }
        .cb-edge-arrow:hover .cb-edge-label {
            max-width: 140px !important;
            opacity: 1 !important;
        }
    }

    /* Estiramiento en interacción para Flechas Flotantes Laterales */
    .cb-edge-arrow.cb-edge-stretching.cb-edge-arrow--prev {
        transform: translateY(-50%) scaleX(1.3) translateX(-4px) !important;
    }
    .cb-edge-arrow.cb-edge-stretching.cb-edge-arrow--next {
        transform: translateY(-50%) scaleX(1.3) translateX(4px) !important;
    }

    /* ─── Drag Feedback en Píldoras de Categorías y Flechas Flotantes ─────── */
    .cb-cat-pill {
        transition: background 0.2s ease, color 0.2s ease, border-color 0.2s ease, transform 0.25s cubic-bezier(0.34, 1.56, 0.64, 1), box-shadow 0.2s ease;
    }
    .cb-cat-pill.cb-pill-drag-target {
        background: rgba(201, 168, 76, 0.35) !important;
        color: #ffffff !important;
        border-color: var(--cb-accent) !important;
        transform: scale(1.12) !important;
        box-shadow: 0 0 12px rgba(201, 168, 76, 0.35) !important;
    }
    .cb-cat-pill.cb-pill-drag-ready {
        background: var(--cb-accent) !important;
        color: #000000 !important;
        font-weight: 700 !important;
        border-color: var(--cb-accent) !important;
        transform: scale(1.18) !important;
        box-shadow: 0 0 20px var(--cb-accent) !important;
    }

    .cb-edge-arrow.cb-edge-drag-target {
        background: var(--cb-accent) !important;
        color: #000000 !important;
        border-color: var(--cb-accent) !important;
        transform: translateY(-50%) scale(1.14) !important;
        box-shadow: 0 0 22px var(--cb-accent) !important;
    }
    .cb-edge-arrow.cb-edge-drag-ready {
        transform: translateY(-50%) scale(1.22) !important;
        box-shadow: 0 0 28px var(--cb-accent) !important;
    }
    @keyframes cb-pulse-left {
        0%, 100% { transform: translateY(-50%) translateX(0); }
        50% { transform: translateY(-50%) translateX(-4px); }
    }
    @keyframes cb-pulse-right {
        0%, 100% { transform: translateY(-50%) translateX(0); }
        50% { transform: translateY(-50%) translateX(4px); }
    }

    /* ─── Category Transition HUD ────────────────────────────────────────── */
    #cb-cat-hud {
        position: fixed;
        top: calc(var(--cb-header-h) + 16px);
        left: 50%;
        transform: translateX(-50%) translateY(-10px);
        z-index: 120;
        background: rgba(10, 10, 10, 0.92);
        backdrop-filter: blur(20px);
        -webkit-backdrop-filter: blur(20px);
        border: 1px solid var(--cb-accent);
        color: var(--cb-accent);
        padding: 6px 16px;
        border-radius: 20px;
        font-size: 12px;
        font-weight: 700;
        letter-spacing: 0.05em;
        text-transform: uppercase;
        pointer-events: none;
        opacity: 0;
        transition: opacity 0.25s ease, transform 0.25s ease;
        box-shadow: 0 4px 20px rgba(0,0,0,0.4);
    }
    #cb-cat-hud.show {
        opacity: 1;
        transform: translateX(-50%) translateY(0);
    }

    /* ─── Micro-interacción al snap ──────────────────────────────────────── */
    .cb-row.snapping .cb-card {
        transform: scale(0.98);
    }

    .cb-row.snapped .cb-card {
        transform: scale(1);
        transition: transform 0.25s cubic-bezier(0.34, 1.56, 0.64, 1);
    }
    </style>
</head>
<body class="cb-design-<?php echo esc_attr($design); ?>" style="background: <?php echo esc_attr($bg); ?>;">

<!-- HUD de categoría activa -->
<div id="cb-cat-hud" aria-hidden="true"></div>

<!-- Flechas indicadoras flotantes laterales de categoría -->
<?php if ($edge_arrows && $show_cats): ?>
<button type="button" class="cb-edge-arrow cb-edge-arrow--prev hidden" id="cb-edge-prev" aria-label="Categoría anterior">
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><path d="M15 18l-6-6 6-6"/></svg>
    <span class="cb-edge-label"></span>
</button>
<button type="button" class="cb-edge-arrow cb-edge-arrow--next hidden" id="cb-edge-next" aria-label="Categoría siguiente">
    <span class="cb-edge-label"></span>
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><path d="M9 18l6-6-6-6"/></svg>
</button>
<?php endif; ?>

<div id="cb-app">

    <!-- ─── Header ─────────────────────────────────────────────────────────── -->
    <header id="cb-header">
        <div id="cb-logo" class="<?php echo $logo_merge ? 'has-merge' : ''; ?>">
            <a href="#" id="cb-logo-link" title="Ver Página de Inicio (Portada)">
                <span class="cb-logo-text"><?php bloginfo('name'); ?></span>
                <?php if ($logo_merge): ?>
                <img class="cb-logo-icon" src="https://koux.com.ar/wp-content/uploads/2024/02/LogoBlancoTransparente-1.png" alt="Koux Logo">
                <?php endif; ?>
            </a>
        </div>

        <?php if ($show_cats): ?>
        <?php $all_cfg = Koux_Catalogo_Beta::get_all_category_config(); ?>
        <?php if (!empty($categories) || $all_cfg['enabled']): ?>
        <div id="cb-logo-sep"></div>
        <nav id="cb-categories" aria-label="Filtrar por categoría">
            <?php if ($all_cfg['enabled']): ?>
            <button class="cb-cat-pill active" data-slug="all">
                <?php echo esc_html($all_cfg['label']); ?>
            </button>
            <?php endif; ?>
            <?php foreach ($categories as $cat): ?>
            <button class="cb-cat-pill<?php echo (!$all_cfg['enabled'] && $cat === reset($categories)) ? ' active' : ''; ?>" data-slug="<?php echo esc_attr($cat->slug); ?>">
                <?php echo esc_html($cat->custom_label ?? $cat->name); ?>
            </button>
            <?php endforeach; ?>
        </nav>
        <?php endif; ?>
        <?php endif; ?>

        <?php
        $cart_url   = function_exists('wc_get_cart_url') ? wc_get_cart_url() : home_url('/carrito/');
        $cart_count = (function_exists('WC') && WC()->cart) ? WC()->cart->get_cart_contents_count() : 0;
        ?>
        <a id="cb-cart" href="<?php echo esc_url($cart_url); ?>" title="Ver Carrito de Compras">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <circle cx="9" cy="21" r="1"/><circle cx="20" cy="21" r="1"/>
                <path d="M1 1h4l2.68 13.39a2 2 0 0 0 2 1.61h9.72a2 2 0 0 0 2-1.61L23 6H6"/>
            </svg>
            <?php if ($cart_count > 0): ?>
                <span class="cb-cart-badge"><?php echo esc_html($cart_count); ?></span>
            <?php endif; ?>
        </a>
    </header>

    <!-- ─── Catálogo snap-scroll ─────────────────────────────────────────── -->
    <main id="cb-catalog" class="cb-catalog-init" role="main" aria-label="Catálogo de productos">

        <?php
        // Agrupar productos en bloques por pantalla (snap targets).
        // En mobile se agrupan en (cols_mb * rows_mb) productos (ej. 2x2 = 4 productos por fila).
        // En desktop se agrupan en (cols_dt * rows_dt) productos (ej. 3x1 = 3 productos por fila).
        $is_mobile_req = wp_is_mobile() || (!empty($_SERVER['HTTP_USER_AGENT']) && preg_match('/Mobile|Android|iPhone|iPad|iPod|IEMobile|Opera Mini/i', $_SERVER['HTTP_USER_AGENT']));
        $chunk_size = $is_mobile_req ? max(1, $cols_mb * $rows_mb) : max(1, $cols_dt * $rows_dt);
        $chunks = array_chunk($products, $chunk_size);
        foreach ($chunks as $row_idx => $row_products):
        ?>
        <div class="cb-row" data-row="<?php echo esc_attr($row_idx); ?>">
            <?php foreach ($row_products as $product): ?>
                <?php echo Koux_Catalogo_Beta::render_product_card($product, $cb_opts, $plugin_opts); ?>
            <?php endforeach; ?>
        </div>
        <?php endforeach; ?>

        <!-- Sentinel para infinite scroll -->
        <?php if ($has_more): ?>
        <div id="cb-sentinel" style="height: 1px; visibility: hidden;"></div>
        <?php endif; ?>

        <!-- Loader -->
        <div id="cb-loader" <?php if (!$has_more) echo 'style="display:none"'; ?>>
            <span class="cb-spinner" id="cb-spinner"></span>
            <span id="cb-loader-text">Cargando más productos…</span>
        </div>

    </main>

</div>

<!-- ─── Indicador de posición ──────────────────────────────────────────────── -->
<div id="cb-progress" aria-hidden="true"></div>

<!-- ─── Flecha Indicadora de Scroll ────────────────────────────────────────── -->
<?php if ($show_arrow): ?>
<div id="cb-scroll-indicator" class="cb-scroll-indicator cb-scroll-indicator--<?php echo esc_attr($arrow_style); ?>" role="button" aria-label="Deslizar a la siguiente fila">
    <?php if ($arrow_style === 'pill'): ?>
        <span>Deslizá para explorar</span>
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><path d="M12 5v14M19 12l-7 7-7-7"/></svg>
    <?php elseif ($arrow_style === 'chevron'): ?>
        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M7 13l5 5 5-5M7 6l5 5 5-5"/></svg>
    <?php else: ?>
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 5v14M19 12l-7 7-7-7"/></svg>
    <?php endif; ?>
</div>
<?php endif; ?>

<!-- ─── Toast ──────────────────────────────────────────────────────────────── -->
<div id="cb-toast" role="status" aria-live="polite"></div>

<?php wp_footer(); ?>

<script>
(function() {
    'use strict';

    // ─── Config ──────────────────────────────────────────────────────────────
    var AJAX_URL    = <?php echo json_encode($ajax_url); ?>;
    var NONCE       = <?php echo json_encode($ajax_nonce); ?>;
    var PER_PAGE    = <?php echo intval($per_page); ?>;
    var DESIGN      = <?php echo json_encode($design); ?>;
    var COLS_DT     = <?php echo intval($cols_dt); ?>;
    var COLS_MB     = <?php echo intval($cols_mb); ?>;
    var ROWS_DT     = <?php echo intval($rows_dt); ?>;
    var ROWS_MB     = <?php echo intval($rows_mb); ?>;
    var TEXT_ANIM   = <?php echo json_encode($text_anim); ?>;
    var GAL_TRANS   = <?php echo json_encode($gal_trans); ?>;
    var INTRO_BNC   = <?php echo $intro_bnc ? 'true' : 'false'; ?>;
    var ARROW_HIDE  = <?php echo $arrow_hide ? 'true' : 'false'; ?>;
    var AUTO_GAL_DT = <?php echo $auto_gal_dt ? 'true' : 'false'; ?>;
    var AUTO_GAL_MB = <?php echo $auto_gal_mb ? 'true' : 'false'; ?>;
    var AUTO_INT    = <?php echo intval($auto_int); ?>;
    var HORIZ_SWIPE = <?php echo $horiz_swipe ? 'true' : 'false'; ?>;
    var EDGE_ARROWS = <?php echo $edge_arrows ? 'true' : 'false'; ?>;
    var EDGE_AUTOCOLLAPSE = <?php echo $edge_autocollapse ? 'true' : 'false'; ?>;
    var INTRO_WIGGLE= <?php echo $intro_wiggle ? 'true' : 'false'; ?>;
    var PRICE_MERGE_DELAY = <?php echo intval($price_merge_delay); ?>;
    var PRICE_UNMERGE_TIMEOUT = <?php echo intval($price_unmerge_to); ?>;
    var PRICE_FOLD_DIR = <?php echo json_encode($price_fold_dir); ?>;
    var EDGE_COLLAPSE_TIMEOUT = <?php echo intval($edge_collapse_to); ?>;
    var TITLE_OVERLAY = <?php echo $title_overlay ? 'true' : 'false'; ?>;
    var LOGO_MERGE    = <?php echo $logo_merge ? 'true' : 'false'; ?>;
    var INTRO_MODE_DT = <?php echo json_encode($intro_mode_dt); ?>;
    var INTRO_MODE_MB = <?php echo json_encode($intro_mode_mb); ?>;
    var HOME_URL      = <?php echo json_encode(home_url('/')); ?>;

    var edgeCollapseTimer = null;

    function resetEdgeArrowCollapseTimer(wasCollapsed) {
        if (!EDGE_AUTOCOLLAPSE) return;
        var prevBtn = document.getElementById('cb-edge-prev');
        var nextBtn = document.getElementById('cb-edge-next');
        if (!prevBtn && !nextBtn) return;

        if (prevBtn) prevBtn.classList.remove('collapsed');
        if (nextBtn) nextBtn.classList.remove('collapsed');

        clearTimeout(edgeCollapseTimer);
        var delay = wasCollapsed ? 400 : EDGE_COLLAPSE_TIMEOUT;
        edgeCollapseTimer = setTimeout(function() {
            if (prevBtn) prevBtn.classList.add('collapsed');
            if (nextBtn) nextBtn.classList.add('collapsed');
        }, delay);
    }

    // ─── Estado ───────────────────────────────────────────────────────────────
    var state = {
        currentCategory: 'all',
        page: 1,
        loading: false,
        hasMore: <?php echo $has_more ? 'true' : 'false'; ?>,
        totalRows: <?php echo count($chunks); ?>,
        currentRow: 0,
        hasScrolledPastFirst: false,
    };

    var currentAbortController = null;

    // ─── DOM refs ─────────────────────────────────────────────────────────────
    var catalog  = document.getElementById('cb-catalog');
    var progress = document.getElementById('cb-progress');
    var toast    = document.getElementById('cb-toast');
    var sentinel = document.getElementById('cb-sentinel');
    var spinner  = document.getElementById('cb-spinner');
    var loader   = document.getElementById('cb-loader');

    // ─── Toast & HUD ──────────────────────────────────────────────────────────
    var toastTimer;
    function showToast(msg) {
        toast.textContent = msg;
        toast.classList.add('show');
        clearTimeout(toastTimer);
        toastTimer = setTimeout(function() { toast.classList.remove('show'); }, 2200);
    }

    function showCategoryHUD(name) {
        var hud = document.getElementById('cb-cat-hud');
        if (!hud) return;
        hud.textContent = name;
        hud.classList.add('show');
        clearTimeout(hud._timer);
        hud._timer = setTimeout(function() {
            hud.classList.remove('show');
        }, 1200);
    }

    // ─── Actualizar Flechas Indicadoras Flotantes de Orilla ────────────────────
    function updateEdgeArrows(wasCollapsed) {
        if (!EDGE_ARROWS) return;
        var prevBtn = document.getElementById('cb-edge-prev');
        var nextBtn = document.getElementById('cb-edge-next');
        if (!prevBtn || !nextBtn) return;

        var pills = Array.from(document.querySelectorAll('.cb-cat-pill'));
        var activeIdx = pills.findIndex(function(p) { return p.classList.contains('active'); });

        if (activeIdx > 0) {
            var prevName = pills[activeIdx - 1].textContent.trim();
            var prevLbl = prevBtn.querySelector('.cb-edge-label');
            if (prevLbl) prevLbl.textContent = prevName;
            prevBtn.classList.remove('hidden');
        } else if (activeIdx === 0) {
            var prevLbl = prevBtn.querySelector('.cb-edge-label');
            if (prevLbl) prevLbl.textContent = 'Índice 🏠';
            prevBtn.classList.remove('hidden');
        } else {
            prevBtn.classList.add('hidden');
        }

        if (activeIdx < pills.length - 1) {
            var nextName = pills[activeIdx + 1].textContent.trim();
            var nextLbl = nextBtn.querySelector('.cb-edge-label');
            if (nextLbl) nextLbl.textContent = nextName;
            nextBtn.classList.remove('hidden');
        } else if (activeIdx === pills.length - 1) {
            var nextLbl = nextBtn.querySelector('.cb-edge-label');
            if (nextLbl) nextLbl.textContent = 'Ver Carrito 🛒';
            nextBtn.classList.remove('hidden');
        } else {
            nextBtn.classList.add('hidden');
        }

        resetEdgeArrowCollapseTimer(wasCollapsed);
    }

    // ─── Progress dots ────────────────────────────────────────────────────────
    function buildProgressDots() {
        var rows = catalog.querySelectorAll('.cb-row');
        progress.innerHTML = '';
        rows.forEach(function(_, i) {
            var dot = document.createElement('div');
            dot.className = 'cb-dot' + (i === 0 ? ' active' : '');
            dot.dataset.row = i;
            progress.appendChild(dot);
        });
    }

    function updateProgressDots(rowIdx) {
        progress.querySelectorAll('.cb-dot').forEach(function(dot, i) {
            dot.classList.toggle('active', i === rowIdx);
        });
    }

    var snapObserver;
    var priceMergeTimer = null;
    var lastMergedRow = -1;

    function mergePricesInRow(row) {
        row.querySelectorAll('.cb-price-block').forEach(function(block) {
            block.classList.add('cb-price-merged');
        });
    }

    function unmergePricesInRow(row) {
        row.querySelectorAll('.cb-price-block').forEach(function(block) {
            block.classList.remove('cb-price-merged');
        });
    }

    function triggerPriceMerge(row, rowIdx) {
        if (PRICE_FOLD_DIR === 'merged_to_unmerged') {
            // Modo Inverso: Comienza PLEGADO (merged) -> se DESPLIEGA (unmerged) tras delay
            if (rowIdx !== lastMergedRow) {
                clearTimeout(priceMergeTimer);
                catalog.querySelectorAll('.cb-row').forEach(function(r) {
                    if (r !== row) mergePricesInRow(r);
                });
                lastMergedRow = rowIdx;

                setTimeout(function() {
                    unmergePricesInRow(row);
                }, PRICE_MERGE_DELAY);
            }

            clearTimeout(priceMergeTimer);
            priceMergeTimer = setTimeout(function() {
                mergePricesInRow(row);
                lastMergedRow = -1;
            }, PRICE_UNMERGE_TIMEOUT);
        } else {
            // Modo Normal: Comienza DESPLEGADO (unmerged) -> se PLEGA (merged) tras delay
            if (rowIdx !== lastMergedRow) {
                clearTimeout(priceMergeTimer);
                catalog.querySelectorAll('.cb-row').forEach(function(r) {
                    if (r !== row) unmergePricesInRow(r);
                });
                lastMergedRow = rowIdx;

                setTimeout(function() {
                    mergePricesInRow(row);
                }, PRICE_MERGE_DELAY);
            }

            clearTimeout(priceMergeTimer);
            priceMergeTimer = setTimeout(function() {
                unmergePricesInRow(row);
                lastMergedRow = -1;
            }, PRICE_UNMERGE_TIMEOUT);
        }
    }

    function initSnapObserver() {
        if (snapObserver) snapObserver.disconnect();

        var rows = catalog.querySelectorAll('.cb-row');
        snapObserver = new IntersectionObserver(function(entries) {
            entries.forEach(function(entry) {
                if (entry.isIntersecting && entry.intersectionRatio > 0.4) {
                    var rowIdx = parseInt(entry.target.dataset.row, 10);
                    state.currentRow = rowIdx;
                    updateProgressDots(rowIdx);

                    rows.forEach(function(r) {
                        r.classList.remove('snapping', 'snapped', 'cb-row--active');
                    });
                    entry.target.classList.add('snapped', 'cb-row--active');

                    // Animar merge de precios al enfocar fila
                    triggerPriceMerge(entry.target, rowIdx);

                    // Lógica de Logo Merge en Header
                    if (LOGO_MERGE) {
                        var headerEl = document.getElementById('cb-header');
                        if (headerEl) {
                            headerEl.classList.toggle('cb-logo-merged', rowIdx > 0 || (catalog && catalog.scrollTop > 30));
                        }
                    }

                    // Lógica de flecha indicadora de scroll vertical
                    var scrollArrow = document.getElementById('cb-scroll-indicator');
                    if (scrollArrow) {
                        if (ARROW_HIDE) {
                            if (rowIdx > 0) {
                                scrollArrow.classList.add('hidden');
                            } else {
                                scrollArrow.classList.remove('hidden');
                            }
                        } else {
                            var isLastRow = (rowIdx >= state.totalRows - 1) && !state.hasMore;
                            if (isLastRow) {
                                scrollArrow.classList.add('hidden');
                            } else {
                                scrollArrow.classList.remove('hidden');
                            }
                        }
                    }
                }
            });
        }, {
            root: catalog,
            threshold: 0.4,
        });

        rows.forEach(function(row) {
            row.querySelectorAll('.cb-card').forEach(function(card) {
                if (TEXT_ANIM !== 'none' && !card.classList.contains('cb-anim-' + TEXT_ANIM)) {
                    card.classList.add('cb-anim-' + TEXT_ANIM);
                }
                if (TITLE_OVERLAY && !card.classList.contains('cb-anim-title_overlay')) {
                    card.classList.add('cb-anim-title_overlay');
                }
                if (GAL_TRANS && !card.classList.contains('cb-gal-' + GAL_TRANS)) {
                    card.classList.add('cb-gal-' + GAL_TRANS);
                }
            });
            snapObserver.observe(row);
        });
    }

    // Scroll listener en catálogo para efecto estirado de flecha y logo merge fluido
    var scrollStretchTimer = null;
    if (catalog) {
        catalog.addEventListener('scroll', function() {
            var indicator = document.getElementById('cb-scroll-indicator');
            if (indicator) {
                indicator.classList.add('cb-scroll-stretching');
                clearTimeout(scrollStretchTimer);
                scrollStretchTimer = setTimeout(function() {
                    indicator.classList.remove('cb-scroll-stretching');
                }, 150);
            }

            if (LOGO_MERGE) {
                var headerEl = document.getElementById('cb-header');
                if (headerEl) {
                    headerEl.classList.toggle('cb-logo-merged', catalog.scrollTop > 30 || state.currentRow > 0);
                }
            }
        }, { passive: true });
    }

    // Scroll listener en barra de categorías para estiramiento y re-pliegue rápido de flechas laterales
    var categoriesNav = document.getElementById('cb-categories');
    var categoryScrollTimer = null;
    if (categoriesNav) {
        categoriesNav.addEventListener('scroll', function() {
            var prevBtn = document.getElementById('cb-edge-prev');
            var nextBtn = document.getElementById('cb-edge-next');
            if (prevBtn) prevBtn.classList.add('cb-edge-stretching');
            if (nextBtn) nextBtn.classList.add('cb-edge-stretching');

            clearTimeout(categoryScrollTimer);
            categoryScrollTimer = setTimeout(function() {
                if (prevBtn) prevBtn.classList.remove('cb-edge-stretching');
                if (nextBtn) nextBtn.classList.remove('cb-edge-stretching');
                resetEdgeArrowCollapseTimer(true);
            }, 200);
        }, { passive: true });
    }

    // ─── Cambiar Categoría (con slide, centrado e indicadores) ───────────────
    function switchCategory(pillEl, direction) {
        var slug = pillEl.dataset.slug;
        if (slug === state.currentCategory) return;

        var catPills = document.querySelectorAll('.cb-cat-pill');
        catPills.forEach(function(p) { p.classList.remove('active'); });
        pillEl.classList.add('active');
        pillEl.scrollIntoView({ behavior: 'smooth', inline: 'center', block: 'nearest' });

        state.currentCategory = slug;
        state.page = 1;
        state.hasMore = true;
        lastMergedRow = -1;

        showCategoryHUD(pillEl.textContent.trim());
        updateEdgeArrows();
        loadProducts(true, direction);
    }

    // ─── Event Listeners de Filtro de Categorías ──────────────────────────────
    var catPills = document.querySelectorAll('.cb-cat-pill');
    catPills.forEach(function(pill) {
        pill.addEventListener('click', function() {
            var slug = this.dataset.slug;
            if (slug === 'index') {
                openSideIndex();
                return;
            }
            var activePill = document.querySelector('.cb-cat-pill.active');
            var pillsArr = Array.from(catPills);
            var currentIdx = pillsArr.indexOf(activePill);
            var targetIdx = pillsArr.indexOf(this);
            var dir = targetIdx > currentIdx ? 'next' : 'prev';
            switchCategory(this, dir);
        });
    });

    // ─── Click Event Listeners en Flechas Flotantes de Orilla ───────────────
    document.getElementById('cb-edge-prev')?.addEventListener('click', function() {
        var pills = Array.from(document.querySelectorAll('.cb-cat-pill'));
        var activeIdx = pills.findIndex(function(p) { return p.classList.contains('active'); });
        if (activeIdx > 0) {
            switchCategory(pills[activeIdx - 1], 'prev');
        } else if (activeIdx === 0) {
            openSideIndex();
        }
    });

    document.getElementById('cb-edge-next')?.addEventListener('click', function() {
        var pills = Array.from(document.querySelectorAll('.cb-cat-pill'));
        var activeIdx = pills.findIndex(function(p) { return p.classList.contains('active'); });
        if (activeIdx < pills.length - 1) {
            switchCategory(pills[activeIdx + 1], 'next');
        } else if (activeIdx === pills.length - 1) {
            openSideCart();
        }
    });

    // ─── Carga de productos (AJAX con AbortController) ────────────────────────
    function loadProducts(reset, direction) {
        if (reset && currentAbortController) {
            currentAbortController.abort();
            state.loading = false;
        }

        if (state.loading) return;
        if (!state.hasMore && !reset) return;

        currentAbortController = new AbortController();
        var signal = currentAbortController.signal;

        state.loading = true;
        if (spinner) { spinner.classList.add('visible'); }
        if (loader) { loader.style.display = 'flex'; }

        if (reset) {
            state.page = 1;
            var existingRows = catalog.querySelectorAll('.cb-row');
            if (direction && existingRows.length > 0) {
                var tx = direction === 'next' ? '-90px' : '90px';
                existingRows.forEach(function(r) {
                    r.style.transform = 'translateX(' + tx + ')';
                    r.style.opacity = '0';
                });
            }
        } else {
            state.page++;
        }

        var fd = new FormData();
        fd.append('action',   'koux_catalogo_load_more');
        fd.append('nonce',    NONCE);
        fd.append('page',     state.page);
        fd.append('category', state.currentCategory);

        fetch(AJAX_URL, { method: 'POST', body: fd, signal: signal })
            .then(function(r) { return r.json(); })
            .then(function(res) {
                if (!res.success) {
                    showToast('Error al cargar productos.');
                    return;
                }

                var data = res.data;
                state.hasMore = data.has_more;

                if (reset) {
                    catalog.querySelectorAll('.cb-row').forEach(function(r) { r.remove(); });
                    catalog.scrollTop = 0;
                }

                var tmpDiv = document.createElement('div');
                tmpDiv.innerHTML = data.html;
                var cards = Array.from(tmpDiv.children);

                if (cards.length === 0) {
                    if (reset) {
                        catalog.insertAdjacentHTML('afterbegin',
                            '<div class="cb-row" data-row="0" style="align-items:center;justify-content:center;display:flex;opacity:0.4;font-size:14px;">Sin productos en esta categoría</div>'
                        );
                    }
                } else {
                    var existingRows = catalog.querySelectorAll('.cb-row').length;
                    var isMobile = window.innerWidth < 768;
                    var chunkSize = isMobile ? (COLS_MB * ROWS_MB) : (COLS_DT * ROWS_DT);
                    if (chunkSize < 1) chunkSize = 1;
                    var chunks = chunkArray(cards, chunkSize);
                    var insertRef = sentinel || loader;

                    chunks.forEach(function(chunk, ci) {
                        var row = document.createElement('div');
                        row.className = 'cb-row';
                        row.dataset.row = existingRows + ci;
                        if (reset && direction) {
                            var startTx = direction === 'next' ? '90px' : '-90px';
                            row.style.transform = 'translateX(' + startTx + ')';
                            row.style.opacity = '0';
                        }
                        chunk.forEach(function(c, idx) {
                            c.style.animationDelay = (idx * 40) + 'ms';
                            row.appendChild(c);
                        });
                        catalog.insertBefore(row, insertRef);

                        if (reset && direction) {
                            requestAnimationFrame(function() {
                                setTimeout(function() {
                                    row.style.transform = 'translateX(0)';
                                    row.style.opacity = '1';
                                }, 30);
                            });
                        }
                    });

                    state.totalRows = catalog.querySelectorAll('.cb-row').length;
                }

                initSnapObserver();
                buildProgressDots();

                if (!state.hasMore) {
                    if (loader) loader.style.display = 'none';
                }
            })
            .catch(function(err) {
                if (err.name === 'AbortError') return;
                showToast('Error de conexión.');
            })
            .finally(function() {
                state.loading = false;
                if (spinner) spinner.classList.remove('visible');
            });
    }

    // ─── Infinite scroll ──────────────────────────────────────────────────────
    if (sentinel) {
        var scrollObserver = new IntersectionObserver(function(entries) {
            if (entries[0].isIntersecting && state.hasMore && !state.loading) {
                loadProducts(false);
            }
        }, {
            root: catalog,
            rootMargin: '0px 0px 300px 0px',
            threshold: 0,
        });
        scrollObserver.observe(sentinel);
    }

    // ─── Helper: chunk array ──────────────────────────────────────────────────
    function chunkArray(arr, size) {
        var out = [];
        for (var i = 0; i < arr.length; i += size) {
            out.push(arr.slice(i, i + size));
        }
        return out;
    }

    // ─── Keyboard navigation (←→ = categorías, ↑↓ = filas) ─────────────────
    document.addEventListener('keydown', function(e) {
        if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
            e.preventDefault();
            var rows = catalog.querySelectorAll('.cb-row');
            var target = state.currentRow + (e.key === 'ArrowDown' ? 1 : -1);
            target = Math.max(0, Math.min(rows.length - 1, target));
            if (rows[target]) {
                rows[target].scrollIntoView({ behavior: 'smooth', block: 'start' });
            }
        } else if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
            var sideCart = document.getElementById('cb-side-cart');
            var sideIndex = document.getElementById('cb-side-index');
            var isCartOpen = sideCart && sideCart.classList.contains('open');
            var isIndexOpen = sideIndex && sideIndex.classList.contains('open');

            if (isCartOpen) {
                if (e.key === 'ArrowLeft') closeSideCart();
                return;
            }
            if (isIndexOpen) {
                if (e.key === 'ArrowRight' || e.key === 'Escape') closeSideIndex();
                return;
            }

            var pills = Array.from(document.querySelectorAll('.cb-cat-pill'));
            var activeIdx = pills.findIndex(function(p) { return p.classList.contains('active'); });
            if (activeIdx !== -1) {
                var targetIdx = e.key === 'ArrowRight' ? activeIdx + 1 : activeIdx - 1;
                if (targetIdx >= 0 && targetIdx < pills.length) {
                    switchCategory(pills[targetIdx], e.key === 'ArrowRight' ? 'next' : 'prev');
                } else if (e.key === 'ArrowRight' && targetIdx >= pills.length) {
                    openSideCart();
                } else if (e.key === 'ArrowLeft' && targetIdx < 0) {
                    openSideIndex();
                }
            }
        }
    });

    // ─── Micro-animación al scroll ────────────────────────────────────────────
    var scrollTimer;
    catalog.addEventListener('scroll', function() {
        clearTimeout(scrollTimer);
        catalog.querySelectorAll('.cb-row').forEach(function(r) {
            r.classList.add('snapping');
            r.classList.remove('snapped');
        });
        scrollTimer = setTimeout(function() {
            catalog.querySelectorAll('.cb-row').forEach(function(r) {
                r.classList.remove('snapping');
            });
        }, 120);

        resetEdgeArrowCollapseTimer();

        var scrollArrow = document.getElementById('cb-scroll-indicator');
        if (scrollArrow) {
            if (ARROW_HIDE && catalog.scrollTop > 35) {
                state.hasScrolledPastFirst = true;
                scrollArrow.classList.add('hidden');
            } else if (!ARROW_HIDE) {
                var isLastRow = (state.currentRow >= state.totalRows - 1) && !state.hasMore;
                if (!isLastRow) {
                    scrollArrow.classList.remove('hidden');
                }
            }
        }
    }, { passive: true });

    // ─── Touch: Swipe Gestual de Alta Retención y Bloqueo de Ángulo Estricto ─
    if (HORIZ_SWIPE) {
        var touchStartX = 0;
        var touchStartY = 0;
        var touchDiffX = 0;
        var isHorizontalDrag = false;
        var isVerticalLocked = false;
        var thresholdFired = false;
        var activeRowEl = null;

        catalog.addEventListener('touchstart', function(e) {
            if (e.touches.length === 1) {
                touchStartX = e.touches[0].clientX;
                touchStartY = e.touches[0].clientY;
                touchDiffX = 0;
                isHorizontalDrag = false;
                isVerticalLocked = false;
                thresholdFired = false;
                activeRowEl = catalog.querySelector('.cb-row--active') || catalog.querySelector('.cb-row');
            }
        }, { passive: true });

        catalog.addEventListener('touchmove', function(e) {
            if (e.touches.length !== 1 || isVerticalLocked) return;
            var currentX = e.touches[0].clientX;
            var currentY = e.touches[0].clientY;
            var diffX = currentX - touchStartX;
            var diffY = currentY - touchStartY;

            // Bloqueo estricto de ángulo: |diffX| > |diffY| * 3.0
            if (!isHorizontalDrag && !isVerticalLocked) {
                if (Math.abs(diffY) > 10 && Math.abs(diffY) > Math.abs(diffX)) {
                    isVerticalLocked = true;
                    return;
                }
                if (Math.abs(diffX) > 15 && Math.abs(diffX) > Math.abs(diffY) * 3.0) {
                    isHorizontalDrag = true;
                }
            }

            if (isHorizontalDrag) {
                // Desplegar flecha si estaba contraída
                resetEdgeArrowCollapseTimer();

                // Fórmula de amortiguación magnética
                touchDiffX = diffX * (0.35 / (1 + Math.abs(diffX) / 300));
                if (activeRowEl) {
                    activeRowEl.style.transition = 'none';
                    activeRowEl.style.transform = 'translateX(' + touchDiffX + 'px)';
                }

                // Feedback visual en flechas de orilla y píldoras del header
                var pills = Array.from(document.querySelectorAll('.cb-cat-pill'));
                var activeIdx = pills.findIndex(function(p) { return p.classList.contains('active'); });
                var isNext = diffX < 0;
                var targetIdx = isNext ? activeIdx + 1 : activeIdx - 1;

                var prevEdge = document.getElementById('cb-edge-prev');
                var nextEdge = document.getElementById('cb-edge-next');
                var activeEdge = isNext ? nextEdge : prevEdge;
                var inactiveEdge = isNext ? prevEdge : nextEdge;

                if (inactiveEdge) inactiveEdge.classList.remove('cb-edge-drag-target', 'cb-edge-drag-ready');

                var rawThreshold = 125;
                var isReady = Math.abs(diffX) > rawThreshold;

                if (activeEdge && ((targetIdx >= 0 && targetIdx < pills.length) || (isNext && targetIdx >= pills.length) || (!isNext && targetIdx < 0))) {
                    activeEdge.classList.add('cb-edge-drag-target');
                    activeEdge.classList.toggle('cb-edge-drag-ready', isReady);
                }

                pills.forEach(function(p, i) {
                    if (i === targetIdx && targetIdx >= 0 && targetIdx < pills.length) {
                        p.classList.add('cb-pill-drag-target');
                        p.classList.toggle('cb-pill-drag-ready', isReady);
                    } else if (!p.classList.contains('active')) {
                        p.classList.remove('cb-pill-drag-target', 'cb-pill-drag-ready');
                    }
                });

                if (Math.abs(diffX) > 60 && !thresholdFired) {
                    if (navigator.vibrate) { try { navigator.vibrate(8); } catch(err){} }
                }
                if (isReady && !thresholdFired) {
                    thresholdFired = true;
                    if (navigator.vibrate) { try { navigator.vibrate(22); } catch(err){} }
                }
            }
        }, { passive: true });

        catalog.addEventListener('touchend', function(e) {
            if (!isHorizontalDrag) return;

            // Limpiar clases de drag feedback en flechas y píldoras
            var prevEdge = document.getElementById('cb-edge-prev');
            var nextEdge = document.getElementById('cb-edge-next');
            if (prevEdge) prevEdge.classList.remove('cb-edge-drag-target', 'cb-edge-drag-ready', 'cb-edge-stretching');
            if (nextEdge) nextEdge.classList.remove('cb-edge-drag-target', 'cb-edge-drag-ready', 'cb-edge-stretching');

            document.querySelectorAll('.cb-cat-pill').forEach(function(p) {
                p.classList.remove('cb-pill-drag-target', 'cb-pill-drag-ready');
            });

            if (activeRowEl) {
                activeRowEl.style.transition = 'transform 0.35s cubic-bezier(0.2, 0.9, 0.3, 1), opacity 0.35s ease';
            }

            if (thresholdFired) {
                if (navigator.vibrate) { try { navigator.vibrate([15, 30, 25]); } catch(err){} }
                var pills = Array.from(document.querySelectorAll('.cb-cat-pill'));
                var activeIdx = pills.findIndex(function(p) { return p.classList.contains('active'); });
                if (activeIdx !== -1) {
                    var isNext = touchDiffX < 0;
                    var targetIdx = isNext ? activeIdx + 1 : activeIdx - 1;
                    if (targetIdx >= 0 && targetIdx < pills.length) {
                        switchCategory(pills[targetIdx], isNext ? 'next' : 'prev');
                    } else if (isNext && targetIdx >= pills.length) {
                        openSideCart();
                        if (activeRowEl) activeRowEl.style.transform = 'translateX(0)';
                    } else if (!isNext && targetIdx < 0) {
                        openSideIndex();
                        if (activeRowEl) activeRowEl.style.transform = 'translateX(0)';
                    } else {
                        if (activeRowEl) activeRowEl.style.transform = 'translateX(0)';
                        resetEdgeArrowCollapseTimer(true);
                    }
                }
            } else {
                if (activeRowEl) activeRowEl.style.transform = 'translateX(0)';
                resetEdgeArrowCollapseTimer(true);
            }

            isHorizontalDrag = false;
            touchDiffX = 0;
        }, { passive: true });
    }

    // ─── Auto-Galería ─────────────────────────────────────────────────────────
    function initAutoGallery() {
        if (!AUTO_GAL_DT && !AUTO_GAL_MB) return;
        setInterval(function() {
            var isMobile = window.innerWidth < 768;
            var shouldRun = isMobile ? AUTO_GAL_MB : AUTO_GAL_DT;
            if (!shouldRun) return;

            var activeRow = catalog.querySelector('.cb-row--active') || catalog.querySelector('.cb-row');
            if (!activeRow) return;
            var galCards = activeRow.querySelectorAll('.cb-card--has-gallery');
            // Transición simultánea en sincronía perfecta para todas las tarjetas
            galCards.forEach(function(card) {
                card.classList.add('cb-card--active-mobile');
            });
            setTimeout(function() {
                galCards.forEach(function(card) {
                    card.classList.remove('cb-card--active-mobile');
                });
            }, 2500);
        }, Math.max(3, AUTO_INT) * 1000);
    }

    // ─── Flecha de Scroll Vertical ───────────────────────────────────────────
    var scrollArrow = document.getElementById('cb-scroll-indicator');
    if (scrollArrow) {
        scrollArrow.addEventListener('click', function() {
            var rows = catalog.querySelectorAll('.cb-row');
            var nextRow = state.currentRow + 1;
            if (rows[nextRow]) {
                rows[nextRow].scrollIntoView({ behavior: 'smooth', block: 'start' });
            }
        });
    }

    // ─── Mobile Tap en Galería ───────────────────────────────────────────────
    catalog.addEventListener('touchstart', function(e) {
        var card = e.target.closest('.cb-card--has-gallery');
        if (card) {
            var allCards = catalog.querySelectorAll('.cb-card--has-gallery');
            allCards.forEach(function(c) { if (c !== card) c.classList.remove('cb-card--active-mobile'); });
            card.classList.toggle('cb-card--active-mobile');
        }
    }, { passive: true });

    // ─── Intro Wiggle Horizontal (Peek Affordance) ───────────────────────────
    function triggerIntroWiggle() {
        if (!INTRO_WIGGLE) return;
        setTimeout(function() {
            var firstRow = catalog.querySelector('.cb-row');
            if (!firstRow) return;
            firstRow.style.transition = 'transform 0.35s cubic-bezier(0.34, 1.56, 0.64, 1)';
            firstRow.style.transform = 'translateX(-22px)';
            setTimeout(function() {
                firstRow.style.transform = 'translateX(0)';
            }, 380);
        }, 700);
    }

    // ─── Animación de Intro (bounce: 1->2->1 vs slide_down: 2->1) ────────────
    var introAnimDone = false;
    function triggerIntroAnimation() {
        if (introAnimDone) return;

        var isMobile = window.innerWidth < 768;
        var mode = isMobile ? INTRO_MODE_MB : INTRO_MODE_DT;

        if (!mode || mode === 'none') return;

        var rows = catalog ? catalog.querySelectorAll('.cb-row') : [];
        if (rows.length < 1) return;

        if (mode === 'slide_down') {
            if (rows.length >= 2) {
                introAnimDone = true;
                setTimeout(function() {
                    catalog.scrollTo({ top: 0, behavior: 'smooth' });
                }, 350);
            }
        } else if (mode === 'bounce') {
            introAnimDone = true;
            setTimeout(function() {
                catalog.scrollBy({ top: 38, behavior: 'smooth' });
                setTimeout(function() {
                    catalog.scrollBy({ top: -38, behavior: 'smooth' });
                }, 450);
            }, 600);
        }
    }

    // ─── Rechunk Inicial para Viewport Activo ───────────────────────────
    function rechunkCatalogRows() {
        var isMobile = window.innerWidth < 768;
        var targetChunk = isMobile ? (COLS_MB * ROWS_MB) : (COLS_DT * ROWS_DT);
        if (targetChunk < 1) targetChunk = 1;

        var allCards = Array.from(catalog.querySelectorAll('.cb-card'));
        if (allCards.length === 0) return;

        var existingRows = catalog.querySelectorAll('.cb-row');
        existingRows.forEach(function(r) { r.remove(); });

        var chunks = chunkArray(allCards, targetChunk);
        var insertRef = sentinel || loader;

        var mode = isMobile ? INTRO_MODE_MB : INTRO_MODE_DT;
        var initialActiveIdx = (mode === 'slide_down' && chunks.length >= 2) ? 1 : 0;

        chunks.forEach(function(chunk, ci) {
            var row = document.createElement('div');
            row.className = 'cb-row' + (ci === initialActiveIdx ? ' cb-row--active snapped' : '');
            row.dataset.row = ci;
            chunk.forEach(function(c) {
                row.appendChild(c);
            });
            catalog.insertBefore(row, insertRef);
        });

        state.totalRows = chunks.length;
    }

    // ─── Auto-transparencia por inactividad ──────────────────────────────────
    var CONTROLS_AUTOFADE = <?php echo !empty($cb_opts['catalogo_beta_controls_autofade']) ? 'true' : 'false'; ?>;
    var CONTROLS_FADE_DELAY = <?php echo intval($cb_opts['catalogo_beta_controls_autofade_delay'] ?? 2500); ?>;

    function initControlsAutofade() {
        if (!CONTROLS_AUTOFADE) return;

        var timer = null;
        function resetFade() {
            var scrollArrow = document.getElementById('cb-scroll-indicator');
            var edgePrev    = document.getElementById('cb-edge-prev');
            var edgeNext    = document.getElementById('cb-edge-next');
            var items       = [scrollArrow, edgePrev, edgeNext];

            items.forEach(function(el) {
                if (el) el.classList.remove('cb-autofaded');
            });
            if (timer) clearTimeout(timer);
            timer = setTimeout(function() {
                items.forEach(function(el) {
                    if (el) el.classList.add('cb-autofaded');
                });
            }, CONTROLS_FADE_DELAY);
        }

        ['scroll', 'mousemove', 'touchstart', 'touchmove', 'click', 'keydown'].forEach(function(evt) {
            window.addEventListener(evt, resetFade, { passive: true });
        });
        if (catalog) {
            catalog.addEventListener('scroll', resetFade, { passive: true });
        }

        resetFade();
    }

    // ─── Init App (Garantizar ejecución única) ────────────────────────────────
    function initApp() {
        if (window._cbAppInitialized) return;
        window._cbAppInitialized = true;

        rechunkCatalogRows();

        // Si la animación es slide_down, posicionar inmediatamente en Fila 2 (offsetTop) ANTES de initSnapObserver
        var isMobile = window.innerWidth < 768;
        var mode = isMobile ? INTRO_MODE_MB : INTRO_MODE_DT;
        var rows = catalog ? catalog.querySelectorAll('.cb-row') : [];

        if (mode === 'slide_down' && rows.length >= 2 && catalog) {
            state.currentRow = 1;
            catalog.scrollTop = rows[1].offsetTop;
        } else if (catalog) {
            catalog.scrollTop = 0;
        }

        requestAnimationFrame(function() {
            if (catalog) catalog.classList.remove('cb-catalog-init');
        });

        buildProgressDots();
        initSnapObserver();
        initAutoGallery();
        updateEdgeArrows();
        triggerIntroWiggle();
        triggerIntroAnimation();
        initControlsAutofade();
        initSideCartEvents();
        initSideIndexEvents();
    }

    // ─── Side Index (Página de Inicio sin Header) ─────────────────────────────
    window.openSideIndex = function() {
        var sideIndex    = document.getElementById('cb-side-index');
        var indexOverlay = document.getElementById('cb-index-overlay');
        if (sideIndex) sideIndex.classList.add('open');
        if (indexOverlay) indexOverlay.classList.add('open');
    };

    window.closeSideIndex = function() {
        var sideIndex    = document.getElementById('cb-side-index');
        var indexOverlay = document.getElementById('cb-index-overlay');
        if (sideIndex) sideIndex.classList.remove('open');
        if (indexOverlay) indexOverlay.classList.remove('open');
    };

    function initSideIndexEvents() {
        var sideIndex    = document.getElementById('cb-side-index');
        var indexOverlay = document.getElementById('cb-index-overlay');
        var indexClose   = document.getElementById('cb-side-index-close');
        var logoLink     = document.getElementById('cb-logo-link') || document.querySelector('#cb-logo a');

        if (logoLink) {
            logoLink.addEventListener('click', function(e) {
                e.preventDefault();
                openSideIndex();
            });
        }

        if (indexOverlay) indexOverlay.addEventListener('click', closeSideIndex);
        if (indexClose) indexClose.addEventListener('click', closeSideIndex);

        // Ocultar el encabezado dentro del iframe de la portada
        var indexIframe = document.getElementById('cb-index-iframe');
        if (indexIframe) {
            indexIframe.addEventListener('load', function() {
                try {
                    var doc = indexIframe.contentDocument || indexIframe.contentWindow.document;
                    if (doc) {
                        var style = doc.createElement('style');
                        style.innerHTML = 'header, #cb-header, #site-header, .site-header, #masthead, .elementor-location-header, .wh-header, nav.main-navigation, footer, .site-footer { display: none !important; } body, html { padding-top: 0 !important; margin-top: 0 !important; background: transparent !important; }';
                        doc.head.appendChild(style);
                    }
                } catch(err) {}
            });
        }

        // Gesture Touch: Deslizar de izquierda a derecha (diffX > 45) sobre el panel de índice para cerrarlo y volver al catálogo
        var indexTouchStartX = 0;
        var indexTouchStartY = 0;
        if (sideIndex) {
            sideIndex.addEventListener('touchstart', function(e) {
                if (e.touches.length === 1) {
                    indexTouchStartX = e.touches[0].clientX;
                    indexTouchStartY = e.touches[0].clientY;
                }
            }, { passive: true });

            sideIndex.addEventListener('touchend', function(e) {
                if (e.changedTouches.length === 1) {
                    var endX = e.changedTouches[0].clientX;
                    var endY = e.changedTouches[0].clientY;
                    var diffX = endX - indexTouchStartX;
                    var diffY = endY - indexTouchStartY;

                    // Deslizar a la derecha para cerrar (Swipe back al catálogo)
                    if (diffX > 45 && Math.abs(diffX) > Math.abs(diffY)) {
                        closeSideIndex();
                    }
                }
            }, { passive: true });
        }
    }

    // ─── Side Cart Interactivity & AJAX ───────────────────────────────────────
    window.openSideCart = function() {
        var sideCart    = document.getElementById('cb-side-cart');
        var cartOverlay = document.getElementById('cb-cart-overlay');
        if (sideCart) sideCart.classList.add('open');
        if (cartOverlay) cartOverlay.classList.add('open');
    };

    window.closeSideCart = function() {
        var sideCart    = document.getElementById('cb-side-cart');
        var cartOverlay = document.getElementById('cb-cart-overlay');
        if (sideCart) sideCart.classList.remove('open');
        if (cartOverlay) cartOverlay.classList.remove('open');
    };

    function initSideCartEvents() {
        var sideCart    = document.getElementById('cb-side-cart');
        var cartOverlay = document.getElementById('cb-cart-overlay');
        var cartBtn     = document.getElementById('cb-cart');

        if (cartBtn) {
            cartBtn.addEventListener('click', function(e) {
                e.preventDefault();
                openSideCart();
            });
        }

        if (cartOverlay) {
            cartOverlay.addEventListener('click', closeSideCart);
        }

        // Gesture Touch: Deslizar de izquierda a derecha sobre el carrito para cerrarlo y volver al catálogo
        var cartTouchStartX = 0;
        var cartTouchStartY = 0;
        if (sideCart) {
            sideCart.addEventListener('touchstart', function(e) {
                if (e.touches.length === 1) {
                    cartTouchStartX = e.touches[0].clientX;
                    cartTouchStartY = e.touches[0].clientY;
                }
            }, { passive: true });

            sideCart.addEventListener('touchend', function(e) {
                if (e.changedTouches.length === 1) {
                    var endX = e.changedTouches[0].clientX;
                    var endY = e.changedTouches[0].clientY;
                    var diffX = endX - cartTouchStartX;
                    var diffY = endY - cartTouchStartY;

                    // Deslizar a la derecha para cerrar (Swipe back)
                    if (diffX > 45 && Math.abs(diffX) > Math.abs(diffY)) {
                        closeSideCart();
                    }
                }
            }, { passive: true });
        }

        document.addEventListener('keydown', function(e) {
            if (e.key === 'Escape') closeSideCart();
        });

        document.addEventListener('click', function(e) {
            if (e.target.closest('#cb-side-cart-close') || e.target.closest('#cb-side-cart-close-btn')) {
                closeSideCart();
            }

            var qtyBtn = e.target.closest('.cb-cart-qty-btn');
            if (qtyBtn) {
                var key = qtyBtn.dataset.key;
                var qty = parseInt(qtyBtn.dataset.qty, 10);
                updateCartQty(key, qty);
            }

            var removeBtn = e.target.closest('.cb-side-cart-remove');
            if (removeBtn) {
                var key = removeBtn.dataset.key;
                removeCartItem(key);
            }
        });

        function updateCartQty(key, qty) {
            var formData = new FormData();
            formData.append('action', 'koux_catalogo_cart_update_qty');
            formData.append('nonce', NONCE);
            formData.append('key', key);
            formData.append('qty', qty);

            fetch(AJAX_URL, { method: 'POST', body: formData })
                .then(function(res) { return res.json(); })
                .then(function(data) {
                    if (data.success) {
                        var inner = document.getElementById('cb-side-cart-inner');
                        if (inner) inner.innerHTML = data.data.html;
                        updateCartBadge(data.data.cart_count);
                    }
                })
                .catch(function(err) { console.error(err); });
        }

        function removeCartItem(key) {
            var formData = new FormData();
            formData.append('action', 'koux_catalogo_cart_remove_item');
            formData.append('nonce', NONCE);
            formData.append('key', key);

            fetch(AJAX_URL, { method: 'POST', body: formData })
                .then(function(res) { return res.json(); })
                .then(function(data) {
                    if (data.success) {
                        var inner = document.getElementById('cb-side-cart-inner');
                        if (inner) inner.innerHTML = data.data.html;
                        updateCartBadge(data.data.cart_count);
                    }
                })
                .catch(function(err) { console.error(err); });
        }

        function updateCartBadge(count) {
            var cartBtn = document.getElementById('cb-cart');
            if (!cartBtn) return;
            var badge = cartBtn.querySelector('.cb-cart-badge');
            if (count > 0) {
                if (!badge) {
                    badge = document.createElement('span');
                    badge.className = 'cb-cart-badge';
                    cartBtn.appendChild(badge);
                }
                badge.textContent = count;
            } else if (badge) {
                badge.remove();
            }
        }
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initApp);
    } else {
        initApp();
    }

})();
</script>

<!-- ─── Side Cart Drawer HTML Structure ──────────────────────────────────── -->
<div id="cb-cart-overlay" class="cb-cart-overlay"></div>
<aside id="cb-side-cart" class="cb-side-cart" aria-label="Carrito de compras">
    <div id="cb-side-cart-inner">
        <?php echo Koux_Catalogo_Beta::render_side_cart_html(); ?>
    </div>
</aside>

<!-- ─── Off-Canvas Side Index HTML Structure (Página de Inicio sin Header) ─── -->
<div id="cb-index-overlay" class="cb-overlay"></div>
<aside id="cb-side-index" class="cb-side-index" role="dialog" aria-label="Página de Inicio" aria-modal="true">
    <button id="cb-side-index-close" aria-label="Volver al catálogo" title="Volver al catálogo (Esc / Swipe →)">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
            <line x1="18" y1="6" x2="6" y2="18"></line>
            <line x1="6" y1="6" x2="18" y2="18"></line>
        </svg>
    </button>
    <div id="cb-side-index-inner">
        <iframe id="cb-index-iframe" src="<?php echo esc_url(home_url('/')); ?>" title="Página de Inicio" style="width:100%; height:100%; border:none; background:#0a0a0a;"></iframe>
    </div>
</aside>

</body>
</html>
