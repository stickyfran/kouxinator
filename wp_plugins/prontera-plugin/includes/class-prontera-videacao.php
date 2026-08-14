<?php
/**
 * Prontera Videacao — Módulo de Slider de Video con Scroll Preciso.
 * 
 * Slug nativo: prontera_galeria
 * Shortcodes: [prontera_galeria], [prontera_videacao]
 */

if (!defined('ABSPATH')) { exit; }

class Prontera_Videacao {

    const QV_SLUG = 'prontera_galeria';

    public static function init() {
        add_filter('query_vars', [__CLASS__, 'query_vars']);
        add_action('parse_request', [__CLASS__, 'parse_request'], 4);
        add_action('template_redirect', [__CLASS__, 'template_redirect'], 1);

        add_shortcode('prontera_galeria', [__CLASS__, 'render_shortcode']);
        add_shortcode('prontera_videacao', [__CLASS__, 'render_shortcode']);
    }

    public static function query_vars($vars) {
        $vars[] = self::QV_SLUG;
        return $vars;
    }

    public static function parse_request($wp) {
        $req = trim($wp->request, '/');
        if (
            $req === self::QV_SLUG ||
            $req === 'categoria-producto/' . self::QV_SLUG ||
            strpos($req, 'video-') === 0 ||
            isset($_GET[self::QV_SLUG]) ||
            (!empty($_GET['cb_raw_home']) && (is_page() || is_singular()))
        ) {
            $wp->query_vars[self::QV_SLUG] = '1';
        }
    }

    public static function template_redirect() {
        global $wp, $post;
        if (!empty($wp->query_vars[self::QV_SLUG])) {
            $instance_id = sanitize_key($_GET['id'] ?? '');
            if (empty($instance_id) && $post && !empty($post->post_name)) {
                if (strpos($post->post_name, 'video-') === 0) {
                    $instance_id = substr($post->post_name, 6);
                }
            }
            if (empty($instance_id) && !empty($wp->request) && strpos(trim($wp->request, '/'), 'video-') === 0) {
                $instance_id = substr(trim($wp->request, '/'), 6);
            }
            if (empty($instance_id) && $post && !empty($post->post_content)) {
                if (preg_match('/\[prontera_galeria\s+id=["\']?([a-zA-Z0-9_-]+)["\']?\]/', $post->post_content, $m)) {
                    $instance_id = $m[1];
                }
            }
            if (empty($instance_id)) $instance_id = 'default';

            self::render_standalone(true, $instance_id);
            exit;
        }
    }

    public static function default_slides() {
        return [
            [
                'id'          => 1,
                'active'      => true,
                'label'       => 'Salado Cine',
                'title'       => 'La noche de 12 años',
                'info'        => '2018 - ALVARO BRECHNER',
                'bgVideo'     => 'https://dcalcagno.com/wp-content/uploads/2025/07/12noches.webm',
                'fullVideo'   => 'https://dcalcagno.com/wp-content/uploads/2025/07/12noches.webm',
                'button_text' => 'Ver Completo',
            ],
            [
                'id'          => 2,
                'active'      => true,
                'label'       => 'Leica',
                'title'       => '100 años',
                'info'        => '2018 - TINO & JONES',
                'bgVideo'     => 'https://dcalcagno.com/wp-content/uploads/revslider/dcalca/LEICA_100_anos__Short_film-Trim.webm',
                'fullVideo'   => 'https://dcalcagno.com/wp-content/uploads/revslider/dcalca/LEICA_100_anos__Short_film-Trim.webm',
                'button_text' => 'Ver Completo',
            ],
            [
                'id'          => 3,
                'active'      => true,
                'label'       => 'U FILMS',
                'title'       => '9',
                'info'        => '2020 - M. BARRENECHEA - N. BRANCA',
                'bgVideo'     => 'https://dcalcagno.com/wp-content/uploads/revslider/reproductor/9FilmTrailer.webm',
                'fullVideo'   => 'https://dcalcagno.com/wp-content/uploads/revslider/reproductor/9FilmTrailer.webm',
                'button_text' => 'Ver Completo',
            ],
        ];
    }

    public static function get_instances() {
        $opts = get_option(Prontera_Plugin::SPA_OPT_KEY, []);
        $instances = $opts['videacao_instances'] ?? [];
        if (!is_array($instances) || empty($instances)) {
            $instances = [
                'default' => [
                    'id'     => 'default',
                    'title'  => 'Galería de Videos',
                    'slides' => $opts['videacao_slides'] ?? self::default_slides(),
                ]
            ];
        } else {
            if (!isset($instances['default'])) {
                $instances['default'] = [
                    'id'     => 'default',
                    'title'  => 'Galería de Videos',
                    'slides' => $opts['videacao_slides'] ?? self::default_slides(),
                ];
            }
        }
        return $instances;
    }

    public static function get_config($instance_id = 'default') {
        $instances = self::get_instances();
        if (empty($instance_id) || !isset($instances[$instance_id])) {
            $instance_id = 'default';
        }
        $inst = $instances[$instance_id] ?? reset($instances);
        $default_inst = $instances['default'] ?? [];

        if (!$inst) {
            $inst = [
                'id'     => 'default',
                'title'  => 'Galería de Videos',
                'slides' => self::default_slides(),
            ];
        }

        $slides = $inst['slides'] ?? self::default_slides();
        $slides = array_filter($slides, function($s) {
            return !isset($s['active']) || !empty($s['active']);
        });

        return [
            'id'               => $inst['id'] ?? $instance_id,
            'title'            => $inst['title'] ?? ($default_inst['title'] ?? 'Galería de Videos'),
            'slides'           => !empty($slides) ? array_values($slides) : self::default_slides(),
            'slider_height'    => $inst['slider_height'] ?? ($default_inst['slider_height'] ?? '100vh'),
            'container_width'  => $inst['container_width'] ?? ($default_inst['container_width'] ?? 'full'),
            'content_position' => $inst['content_position'] ?? ($default_inst['content_position'] ?? 'centered'),
            'behind_header'    => isset($inst['behind_header']) ? !empty($inst['behind_header']) : (!empty($default_inst['behind_header']) || (($default_inst['content_position'] ?? '') === 'behind_header')),
            'nav_style'        => $inst['nav_style'] ?? ($default_inst['nav_style'] ?? 'glass'),
            'nav_color'        => $inst['nav_color'] ?? ($default_inst['nav_color'] ?? '#00d4aa'),
            'nav_hover_color'  => $inst['nav_hover_color'] ?? ($default_inst['nav_hover_color'] ?? '#ffffff'),
            'title_font'       => $inst['title_font'] ?? ($default_inst['title_font'] ?? 'Averia Serif Libre, serif'),
            'title_size'       => $inst['title_size'] ?? ($default_inst['title_size'] ?? '48px'),
            'label_font'       => $inst['label_font'] ?? ($default_inst['label_font'] ?? 'Montserrat, sans-serif'),
            'label_size'       => $inst['label_size'] ?? ($default_inst['label_size'] ?? '12px'),
            'cta_style'        => $inst['cta_style'] ?? ($default_inst['cta_style'] ?? 'solid'),
            'cta_bg'           => $inst['cta_bg'] ?? ($default_inst['cta_bg'] ?? '#00d4aa'),
            'cta_color'        => $inst['cta_color'] ?? ($default_inst['cta_color'] ?? '#0b0c18'),
            'cta_hover_bg'     => $inst['cta_hover_bg'] ?? ($default_inst['cta_hover_bg'] ?? '#ffffff'),
            'cta_hover_color'  => $inst['cta_hover_color'] ?? ($default_inst['cta_hover_color'] ?? '#0b0c18'),
            'cta_radius'       => $inst['cta_radius'] ?? ($default_inst['cta_radius'] ?? '30px'),
        ];
    }

    public static function get_slides($instance_id = 'default') {
        $cfg = self::get_config($instance_id);
        return $cfg['slides'];
    }

    public static function render_shortcode($atts = []) {
        $atts = shortcode_atts([
            'id' => 'default',
        ], $atts, 'prontera_galeria');
        $instance_id = sanitize_key($atts['id']);
        if (empty($instance_id)) $instance_id = 'default';

        ob_start();
        self::render_frontend(false, $instance_id);
        return ob_get_clean();
    }

    public static function render_standalone($is_standalone = true, $instance_id = 'default') {
        if (empty($instance_id)) {
            $instance_id = sanitize_key($_GET['id'] ?? 'default');
        }
        if (empty($instance_id)) $instance_id = 'default';
        status_header(200);
        header('Content-Type: text/html; charset=UTF-8');
        $instances = self::get_instances();
        $inst_title = $instances[$instance_id]['title'] ?? 'Galería de Videos';
        ?>
        <!DOCTYPE html>
        <html <?php language_attributes(); ?>>
        <head>
            <meta charset="<?php bloginfo('charset'); ?>">
            <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
            <title><?php echo esc_html(get_bloginfo('name') . ' — ' . $inst_title); ?></title>
            <link rel="preconnect" href="https://fonts.googleapis.com">
            <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
            <link href="https://fonts.googleapis.com/css2?family=Averia+Serif+Libre:wght@400;700&display=swap" rel="stylesheet">
            <?php wp_head(); ?>
        </head>
        <body style="margin:0; padding:0; background:#0c0c0c; overflow:hidden;">
            <?php self::render_frontend(true, $instance_id); ?>
            <?php wp_footer(); ?>
        </body>
        </html>
        <?php
    }

    public static function render_frontend($standalone = false, $instance_id = 'default') {
        $cfg = self::get_config($instance_id);
        $slides = $cfg['slides'];
        $json_slides = json_encode($slides, JSON_HEX_TAG | JSON_HEX_AMP | JSON_HEX_APOS | JSON_HEX_QUOT);
        $wrapper_id = 'dc-slider-wrapper-' . sanitize_html_class($instance_id) . '-' . uniqid();

        $h = $cfg['slider_height'] ?? '100vh';
        $h_css = 'height: 100vh; height: 100dvh;';
        if ($h === '700px') $h_css = 'height: 700px;';
        elseif ($h === '600px') $h_css = 'height: 600px;';
        elseif ($h === '16-9') $h_css = 'aspect-ratio: 16 / 9; height: auto; min-height: 480px;';

        $c_w = $cfg['container_width'] ?? 'full';
        $max_w = '100%';
        if ($c_w === 'boxed_large') $max_w = '1400px';
        elseif ($c_w === 'boxed') $max_w = '1200px';

        $v_behind = !empty($cfg['behind_header']);
        $c_pos = $cfg['content_position'] ?? 'centered';
        $align_css = 'align-items: center;';
        if ($c_pos === 'below_header') {
            $align_css = 'align-items: flex-start; padding-top: 110px;';
        } elseif ($c_pos === 'bottom') {
            $align_css = 'align-items: flex-end; padding-bottom: 90px;';
        } elseif ($c_pos === 'behind_header') {
            $align_css = 'align-items: center;';
            $v_behind = true;
        }

        $behind_css = $v_behind ? 'position: fixed !important; top: 0 !important; left: 0 !important; right: 0 !important; bottom: 0 !important; width: 100vw !important; height: 100vh !important; min-height: 100vh !important; margin: 0 !important; padding: 0 !important; z-index: 1 !important;' : '';
        ?>
        <style>
            <?php if ($v_behind): ?>
            html, body {
                margin: 0 !important;
                padding: 0 !important;
                overflow: hidden !important;
            }
            #wpadminbar {
                display: none !important;
            }
            #cb-header, .site-header, header.site-header, .prontera-header {
                position: fixed !important;
                top: 0 !important;
                left: 0 !important;
                right: 0 !important;
                width: 100% !important;
                z-index: 999999 !important;
                pointer-events: auto !important;
                background: linear-gradient(180deg, rgba(0, 0, 0, 0.85) 0%, rgba(0, 0, 0, 0.4) 65%, rgba(0, 0, 0, 0) 100%) !important;
                backdrop-filter: blur(var(--cb-header-blur-static, 8px)) !important;
                -webkit-backdrop-filter: blur(var(--cb-header-blur-static, 8px)) !important;
                border-bottom: 1px solid rgba(255, 255, 255, 0.08) !important;
            }
            #<?php echo $wrapper_id; ?> .slide-content {
                padding-top: calc(var(--cb-header-h, 70px) + 20px) !important;
            }
            <?php endif; ?>

            #<?php echo $wrapper_id; ?> {
                --color-pink: <?php echo esc_html($cfg['cta_bg'] ?? '#00d4aa'); ?>;
                --color-white: #ffffff;
                --color-bg: #0c0c0c;
                --font-main: <?php echo esc_html($cfg['title_font'] ?? "'Averia Serif Libre', serif"); ?>;
                --font-label: <?php echo esc_html($cfg['label_font'] ?? "'Montserrat', sans-serif"); ?>;
                --title-size: <?php echo esc_html($cfg['title_size'] ?? '50px'); ?>;
                --title-lh: 1.2;
                --subtitle-size: <?php echo esc_html($cfg['title_size'] ?? '50px'); ?>;
                --subtitle-lh: 1.2;
                --info-size: <?php echo esc_html($cfg['label_size'] ?? '16px'); ?>;
                --btn-padding: 0 40px;
                --btn-height: 50px;

                position: relative;
                width: <?php echo $standalone ? '100vw' : '100%'; ?>;
                max-width: <?php echo esc_html($max_w); ?>;
                margin: 0 auto;
                <?php echo $behind_css; ?>
                <?php if ($standalone): ?>
                margin-left: calc(50% - 50vw);
                <?php echo $h_css; ?>
                <?php else: ?>
                <?php echo $h_css; ?>
                border-radius: 16px;
                <?php endif; ?>
                overflow: hidden;
                background-color: var(--color-bg);
                font-family: var(--font-main);
                color: var(--color-white);
                overscroll-behavior: none;
                box-sizing: border-box;
            }

            @media (max-width: 768px) {
                #<?php echo $wrapper_id; ?> {
                    --title-size: 30px;
                    --subtitle-size: 30px;
                    --info-size: 14px;
                    --btn-padding: 0 28px;
                    --btn-height: 44px;
                }
            }

            #<?php echo $wrapper_id; ?> * {
                box-sizing: border-box;
                margin: 0;
                padding: 0;
            }

            #<?php echo $wrapper_id; ?> .slider-container {
                position: relative;
                width: 100%;
                height: 100%;
            }

            #<?php echo $wrapper_id; ?> .slide {
                position: absolute;
                top: 0; left: 0; width: 100%; height: 100%;
                opacity: 0; visibility: hidden;
                transition: opacity 0.8s ease, visibility 0.8s ease;
                z-index: 1;
                display: flex; <?php echo $align_css; ?>
            }

            #<?php echo $wrapper_id; ?> .slide.active {
                opacity: 1; visibility: visible; z-index: 2;
            }

            #<?php echo $wrapper_id; ?> .bg-video-container {
                position: absolute; top: 0; left: 0; width: 100%; height: 100%;
                z-index: -1; overflow: hidden; background: #000;
            }

            #<?php echo $wrapper_id; ?> .bg-video-container::after {
                content: ''; position: absolute; top: 0; left: 0; width: 100%; height: 100%;
                background: rgba(0,0,0,0.35);
            }

            #<?php echo $wrapper_id; ?> .bg-video {
                width: 100%; height: 100%;
                object-fit: cover; object-position: center;
                transform: scale(1.02);
                transition: transform 10s linear;
            }

            #<?php echo $wrapper_id; ?> .slide-content {
                position: relative; z-index: 10;
                padding: 0 8vw; max-width: 900px;
            }

            #<?php echo $wrapper_id; ?> .label {
                font-family: var(--font-label);
                font-size: var(--info-size); font-weight: 700;
                text-transform: uppercase; letter-spacing: 2px;
                color: var(--color-pink); margin-bottom: 8px;
                transform: translateY(30px); opacity: 0;
                transition: transform 0.6s cubic-bezier(0.25, 1, 0.5, 1), opacity 0.6s ease;
            }

            #<?php echo $wrapper_id; ?> .title {
                font-family: var(--font-main);
                font-size: var(--title-size); font-weight: 700; line-height: var(--title-lh);
                color: #ffffff; letter-spacing: -1px; margin-bottom: 12px;
                transform: translateY(30px); opacity: 0;
                transition: transform 0.6s cubic-bezier(0.25, 1, 0.5, 1), opacity 0.6s ease;
                transition-delay: 0.1s;
            }

            #<?php echo $wrapper_id; ?> .info {
                font-family: var(--font-label);
                font-size: var(--info-size); font-weight: 400; letter-spacing: 0;
                margin-top: 10px; margin-bottom: 25px; opacity: 0.85;
                transform: translateY(30px); opacity: 0;
                transition: transform 0.6s cubic-bezier(0.25, 1, 0.5, 1), opacity 0.6s ease;
                transition-delay: 0.2s;
            }

            #<?php echo $wrapper_id; ?> .btn-view {
                font-family: var(--font-label); font-size: 14px; font-weight: 800;
                color: <?php echo esc_html($cfg['cta_color'] ?? '#0b0c18'); ?>; text-transform: uppercase; text-decoration: none;
                line-height: var(--btn-height); height: var(--btn-height);
                padding: var(--btn-padding); background: <?php echo esc_html($cfg['cta_bg'] ?? '#00d4aa'); ?>;
                border: 1px solid <?php echo esc_html($cfg['cta_bg'] ?? '#00d4aa'); ?>;
                border-radius: <?php echo esc_html($cfg['cta_radius'] ?? '30px'); ?>; cursor: pointer;
                box-shadow: 0px 4px 15px rgba(0,0,0,0.3);
                display: inline-flex; align-items: center; justify-content: center;
                transform: translateY(30px); opacity: 0;
                transition: transform 0.6s cubic-bezier(0.25, 1, 0.5, 1), opacity 0.6s ease, background 0.3s, color 0.3s, border-color 0.3s;
                transition-delay: 0.3s;
            }

            #<?php echo $wrapper_id; ?> .btn-view:hover {
                background: <?php echo esc_html($cfg['cta_hover_bg'] ?? '#ffffff'); ?>;
                color: <?php echo esc_html($cfg['cta_hover_color'] ?? '#0b0c18'); ?>;
                border-color: <?php echo esc_html($cfg['cta_hover_bg'] ?? '#ffffff'); ?>;
            }

            #<?php echo $wrapper_id; ?> .slide.active .label,
            #<?php echo $wrapper_id; ?> .slide.active .title,
            #<?php echo $wrapper_id; ?> .slide.active .info,
            #<?php echo $wrapper_id; ?> .slide.active .btn-view {
                transform: translateY(0); opacity: 1;
            }

            #<?php echo $wrapper_id; ?> .counter-wrapper {
                position: absolute; bottom: 40px; right: 40px; z-index: 20;
                font-size: 14px; letter-spacing: 2px; display: flex; align-items: center; gap: 10px; opacity: 0.8;
                font-family: var(--font-label);
            }

            #<?php echo $wrapper_id; ?> .next-arrow {
                position: absolute; bottom: 40px; left: 50%; transform: translateX(-50%);
                z-index: 9999 !important; pointer-events: auto !important; cursor: pointer !important; width: 44px; height: 44px;
                border-radius: 50%; background: rgba(0,0,0,0.4); backdrop-filter: blur(8px);
                border: 1px solid rgba(255,255,255,0.2);
                display: flex; justify-content: center; align-items: center; opacity: 0.85;
                transition: opacity 0.3s, background 0.3s; animation: v-bounce 2s infinite;
            }
            #<?php echo $wrapper_id; ?> .next-arrow * { pointer-events: none !important; }
            #<?php echo $wrapper_id; ?> .next-arrow:hover { opacity: 1; background: var(--color-pink); }
            #<?php echo $wrapper_id; ?> .next-arrow:hover svg { fill: #000; }
            #<?php echo $wrapper_id; ?> .next-arrow svg { width: 20px; height: 20px; fill: white; transition: fill 0.3s; }

            @keyframes v-bounce {
                0%, 20%, 50%, 80%, 100% { transform: translateX(-50%) translateY(0); }
                40% { transform: translateX(-50%) translateY(-10px); }
                60% { transform: translateX(-50%) translateY(-5px); }
            }

            /* Modal Video Lightbox */
            #<?php echo $wrapper_id; ?>-modal {
                position: fixed; inset: 0; z-index: 99999;
                background: rgba(0,0,0,0.92); backdrop-filter: blur(12px);
                display: flex; align-items: center; justify-content: center;
                opacity: 0; visibility: hidden; transition: opacity 0.3s ease, visibility 0.3s ease;
            }
            #<?php echo $wrapper_id; ?>-modal.active { opacity: 1; visibility: visible; }
            #<?php echo $wrapper_id; ?>-modal .v-modal-box {
                position: relative; width: 90%; max-width: 1100px; aspect-ratio: 16 / 9;
                background: #000; border-radius: 14px; overflow: hidden;
                box-shadow: 0 20px 50px rgba(0,0,0,0.8); border: 1px solid rgba(255,255,255,0.1);
            }
            #<?php echo $wrapper_id; ?>-modal .v-modal-close {
                position: absolute; top: -45px; right: 0; background: transparent; color: #fff;
                border: none; font-size: 28px; cursor: pointer; opacity: 0.8; transition: opacity 0.2s;
            }
            #<?php echo $wrapper_id; ?>-modal .v-modal-close:hover { opacity: 1; }
        </style>

        <div id="<?php echo $wrapper_id; ?>">
            <div class="slider-container">
                <?php foreach ($slides as $i => $slide): ?>
                <div class="slide <?php echo $i === 0 ? 'active' : ''; ?>" data-index="<?php echo $i; ?>">
                    <div class="bg-video-container">
                        <?php if (!empty($slide['bgVideo'])): ?>
                            <?php if (preg_match('/\.(mp4|webm|ogv)$/i', $slide['bgVideo'])): ?>
                                <video class="bg-video" autoplay loop muted playsinline poster="<?php echo esc_url($slide['poster'] ?? ''); ?>">
                                    <source src="<?php echo esc_url($slide['bgVideo']); ?>" type="video/webm">
                                </video>
                            <?php else: ?>
                                <img src="<?php echo esc_url($slide['bgVideo']); ?>" class="bg-video" alt="">
                            <?php endif; ?>
                        <?php endif; ?>
                    </div>
                    <div class="slide-content">
                        <?php if (!empty($slide['label'])): ?>
                            <div class="label"><?php echo esc_html($slide['label']); ?></div>
                        <?php endif; ?>
                        <div class="title"><?php echo esc_html($slide['title'] ?? ''); ?></div>
                        <?php if (!empty($slide['info'])): ?>
                            <div class="info"><?php echo esc_html($slide['info']); ?></div>
                        <?php endif; ?>
                        <?php if (!empty($slide['fullVideo'])): ?>
                            <button type="button" class="btn-view open-v-modal" data-url="<?php echo esc_url($slide['fullVideo']); ?>">
                                <?php echo esc_html($slide['button_text'] ?? 'Ver Completo'); ?>
                            </button>
                        <?php endif; ?>
                    </div>
                </div>
                <?php endforeach; ?>

                <div class="counter-wrapper">
                    <span class="v-current">01</span> / <span class="v-total"><?php echo str_pad(count($slides), 2, '0', STR_PAD_LEFT); ?></span>
                </div>

                <div class="next-arrow" title="Siguiente Diapositiva">
                    <svg viewBox="0 0 24 24"><path d="M7.41 8.59L12 13.17l4.59-4.58L18 10l-6 6-6-6z"/></svg>
                </div>
            </div>
        </div>

        <div id="<?php echo $wrapper_id; ?>-modal">
            <div class="v-modal-box">
                <button type="button" class="v-modal-close" title="Cerrar video">✕</button>
                <div class="v-modal-body" style="width:100%; height:100%;"></div>
            </div>
        </div>

        <script>
        (function() {
            var wrapper = document.getElementById('<?php echo $wrapper_id; ?>');
            var modal = document.getElementById('<?php echo $wrapper_id; ?>-modal');
            if (!wrapper) return;

            var slides = wrapper.querySelectorAll('.slide');
            var total = slides.length;
            var currentIdx = 0;
            var currentEl = wrapper.querySelector('.v-current');
            var arrow = wrapper.querySelector('.next-arrow');
            var isScrolling = false;

            function goToSlide(idx) {
                if (total <= 1) return;
                slides[currentIdx].classList.remove('active');
                currentIdx = (idx + total) % total;
                slides[currentIdx].classList.add('active');
                if (currentEl) {
                    currentEl.textContent = String(currentIdx + 1).padStart(2, '0');
                }
            }

            if (arrow) {
                arrow.addEventListener('click', function(e) {
                    e.stopPropagation();
                    goToSlide(currentIdx + 1);
                });
            }

            // Wheel / Trackpad Scroll Navigation
            wrapper.addEventListener('wheel', function(e) {
                if (modal && modal.classList.contains('active')) return;
                if (isScrolling) return;
                if (Math.abs(e.deltaY) > 15) {
                    e.preventDefault();
                    isScrolling = true;
                    if (e.deltaY > 0) {
                        goToSlide(currentIdx + 1);
                    } else {
                        goToSlide(currentIdx - 1);
                    }
                    setTimeout(function() { isScrolling = false; }, 700);
                }
            }, { passive: false });

            // Touch Swipe Navigation (Mobile)
            var touchStartY = 0;
            wrapper.addEventListener('touchstart', function(e) {
                if (e.touches.length === 1) {
                    touchStartY = e.touches[0].clientY;
                }
            }, { passive: true });

            wrapper.addEventListener('touchend', function(e) {
                if (modal && modal.classList.contains('active')) return;
                if (e.changedTouches.length === 1 && !isScrolling) {
                    var touchEndY = e.changedTouches[0].clientY;
                    var diffY = touchStartY - touchEndY;
                    if (Math.abs(diffY) > 35) {
                        isScrolling = true;
                        if (diffY > 0) {
                            goToSlide(currentIdx + 1);
                        } else {
                            goToSlide(currentIdx - 1);
                        }
                        setTimeout(function() { isScrolling = false; }, 700);
                    }
                }
            }, { passive: true });

            // Keyboard Navigation
            document.addEventListener('keydown', function(e) {
                if (modal && modal.classList.contains('active')) return;
                if (e.key === 'ArrowDown' || e.key === 'PageDown') {
                    goToSlide(currentIdx + 1);
                } else if (e.key === 'ArrowUp' || e.key === 'PageUp') {
                    goToSlide(currentIdx - 1);
                }
            });

            // Click Handler for Modal & Slide Background
            wrapper.addEventListener('click', function(e) {
                var btnModal = e.target.closest('.open-v-modal');
                if (btnModal) {
                    var url = btnModal.getAttribute('data-url');
                    if (url && modal) {
                        var body = modal.querySelector('.v-modal-body');
                        if (url.indexOf('youtube.com') !== -1 || url.indexOf('youtu.be') !== -1) {
                            var ytId = url.split('v=')[1] || url.split('/').pop();
                            body.innerHTML = '<iframe src="https://www.youtube.com/embed/' + ytId + '?autoplay=1" style="width:100%; height:100%; border:none;" allow="autoplay; encrypted-media" allowfullscreen></iframe>';
                        } else if (url.indexOf('vimeo.com') !== -1) {
                            var vmId = url.split('/').pop();
                            body.innerHTML = '<iframe src="https://player.vimeo.com/video/' + vmId + '?autoplay=1" style="width:100%; height:100%; border:none;" allow="autoplay; fullscreen" allowfullscreen></iframe>';
                        } else {
                            body.innerHTML = '<video src="' + url + '" style="width:100%; height:100%; object-fit:contain;" controls autoplay></video>';
                        }
                        modal.classList.add('active');
                    }
                    return;
                }
                var btnArrow = e.target.closest('.next-arrow');
                if (btnArrow) {
                    e.preventDefault();
                    e.stopPropagation();
                    goToSlide(currentIdx + 1);
                    return;
                }

                // Advance to next slide on clicking slide background
                if (!modal || !modal.classList.contains('active')) {
                    goToSlide(currentIdx + 1);
                }
            });

            if (modal) {
                var closeBtn = modal.querySelector('.v-modal-close');
                function closeModal() {
                    modal.classList.remove('active');
                    var body = modal.querySelector('.v-modal-body');
                    if (body) body.innerHTML = '';
                }
                if (closeBtn) closeBtn.addEventListener('click', closeModal);
                modal.addEventListener('click', function(e) {
                    if (e.target === modal) closeModal();
                });
            }
            <?php if ($v_behind): ?>
            try {
                var pWin = (window.parent && window.parent !== window) ? window.parent : window;
                var pHdr = pWin.document.getElementById('cb-header') || pWin.document.querySelector('.site-header') || pWin.document.querySelector('header');
                if (pHdr) {
                    pHdr.style.setProperty('position', 'fixed', 'important');
                    pHdr.style.setProperty('top', '0', 'important');
                    pHdr.style.setProperty('left', '0', 'important');
                    pHdr.style.setProperty('right', '0', 'important');
                    pHdr.style.setProperty('width', '100%', 'important');
                    pHdr.style.setProperty('z-index', '999999', 'important');
                    pHdr.style.setProperty('background', 'linear-gradient(180deg, rgba(0, 0, 0, 0.85) 0%, rgba(0, 0, 0, 0.35) 65%, rgba(0, 0, 0, 0) 100%)', 'important');
                    pHdr.style.setProperty('backdrop-filter', 'blur(8px)', 'important');
                    pHdr.style.setProperty('-webkit-backdrop-filter', 'blur(8px)', 'important');
                    pHdr.style.setProperty('border-bottom', '1px solid rgba(255, 255, 255, 0.08)', 'important');
                }
            } catch(e) {}
            <?php endif; ?>
        })();
        </script>
        <?php
    }

    public static function render_admin_tab($opts) {
        $instances = self::get_instances();

        // Handle delete instance via GET
        if (!empty($_GET['action']) && $_GET['action'] === 'delete_videacao_instance' && !empty($_GET['instance']) && check_admin_referer('delete_v_inst_' . $_GET['instance'])) {
            $del_id = sanitize_key($_GET['instance']);
            if ($del_id !== 'default' && isset($instances[$del_id])) {
                unset($instances[$del_id]);
                $opts = Prontera_Plugin::get_spa_options();
                $opts['videacao_instances'] = $instances;
                update_option(Prontera_Plugin::SPA_OPT_KEY, $opts);
                echo '<script>window.location.href="admin.php?page=prontera-spa&tab=videacao";</script>';
                exit;
            }
        }

        // Handle create instance via GET
        if (!empty($_GET['action']) && $_GET['action'] === 'create_videacao_instance' && !empty($_GET['new_id']) && check_admin_referer('create_v_inst')) {
            $new_id = sanitize_key($_GET['new_id']);
            $new_title = sanitize_text_field($_GET['new_title'] ?? ('Slider ' . $new_id));
            if (!empty($new_id) && !isset($instances[$new_id])) {
                $base_cfg = $instances['default'] ?? reset($instances) ?: [];
                $instances[$new_id] = array_merge($base_cfg, [
                    'id'     => $new_id,
                    'title'  => $new_title,
                    'slides' => self::default_slides(),
                ]);
                $opts = Prontera_Plugin::get_spa_options();
                $opts['videacao_instances'] = $instances;
                update_option(Prontera_Plugin::SPA_OPT_KEY, $opts);
                echo '<script>window.location.href="admin.php?page=prontera-spa&tab=videacao&instance=' . esc_js($new_id) . '";</script>';
                exit;
            }
        }

        if (function_exists('wp_enqueue_media')) {
            wp_enqueue_media();
        }

        $active_id = sanitize_key($_GET['instance'] ?? 'default');
        if (empty($active_id) || !isset($instances[$active_id])) {
            $active_id = 'default';
        }

        $active_cfg = self::get_config($active_id);
        $slides     = $active_cfg['slides'];
        $v_title    = $active_cfg['title'];
        $view_url   = site_url('/' . self::QV_SLUG . ($active_id !== 'default' ? '?id=' . $active_id : ''));

        $v_sheight  = $active_cfg['slider_height'] ?? '100vh';
        $v_cwidth   = $active_cfg['container_width'] ?? 'full';
        $v_cpos     = $active_cfg['content_position'] ?? 'centered';
        $v_tfont    = $active_cfg['title_font'] ?? 'Averia Serif Libre, serif';
        $v_tsize    = $active_cfg['title_size'] ?? '48px';
        $v_lfont    = $active_cfg['label_font'] ?? 'Montserrat, sans-serif';
        $v_lsize    = $active_cfg['label_size'] ?? '12px';
        $v_ctabg    = $active_cfg['cta_bg'] ?? '#00d4aa';
        $v_ctacol   = $active_cfg['cta_color'] ?? '#0b0c18';
        $v_ctahbg   = $active_cfg['cta_hover_bg'] ?? '#ffffff';
        $v_ctahcol  = $active_cfg['cta_hover_color'] ?? '#0b0c18';
        $v_ctarad   = $active_cfg['cta_radius'] ?? '30px';
        ?>
        <div class="card" style="background:#121424; border:1px solid rgba(255,255,255,0.08); border-radius:14px; padding:24px; color:#fff; width:100%; max-width:100%; box-sizing:border-box;">
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px; margin-bottom:20px; border-bottom:1px solid rgba(255,255,255,0.08); padding-bottom:16px;">
                <div>
                    <h2 style="margin:0; color:#00d4aa; font-size:20px; display:flex; align-items:center; gap:10px;">
                        <span>🎬</span> Módulo Videacao — Sliders de Videos Fullscreen & Teasers
                    </h2>
                    <p style="margin:4px 0 0 0; color:#94a3b8; font-size:13px;">
                        Ruta virtual activa: <code style="background:#090a14; color:#00d4aa; padding:2px 8px; border-radius:4px;"><?php echo esc_html('/prontera_galeria' . ($active_id !== 'default' ? '?id=' . $active_id : '')); ?></code>
                    </p>
                </div>
                <a href="<?php echo esc_url($view_url); ?>" target="_blank" style="background:linear-gradient(135deg, #00d4aa 0%, #3b82f6 100%); color:#000; padding:8px 16px; border-radius:20px; font-weight:800; font-size:12px; text-decoration:none; display:inline-flex; align-items:center; gap:6px;">
                    <span>🔗</span> Ver Slider Activo en Vivo
                </a>
            </div>

            <!-- Sleek Full-Width Instance Tab Navigator -->
            <div style="background:#0b0c18; padding:14px 18px; border-radius:12px; border:1px solid rgba(0,212,170,0.3); margin-bottom:24px;">
                <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:14px;">
                    <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
                        <span style="font-size:11px; font-weight:800; color:#00d4aa; text-transform:uppercase; margin-right:6px;">📂 Sliders Disponibles:</span>
                        <?php foreach ($instances as $inst_key => $inst_data): 
                            $is_act = ($active_id === $inst_key);
                            $cnt = count($inst_data['slides'] ?? []);
                        ?>
                            <a href="admin.php?page=prontera-spa&tab=videacao&instance=<?php echo esc_attr($inst_key); ?>" style="display:inline-flex; align-items:center; gap:6px; padding:6px 14px; border-radius:20px; font-size:13px; font-weight:700; text-decoration:none; transition:all 0.2s ease; <?php echo $is_act ? 'background:#00d4aa; color:#0b0c18; box-shadow:0 0 12px rgba(0,212,170,0.4);' : 'background:#14162a; color:#a0a0c0; border:1px solid rgba(255,255,255,0.15);'; ?>">
                                🎬 <?php echo esc_html($inst_data['title'] ?? $inst_key); ?>
                                <span style="background:<?php echo $is_act ? '#0b0c18' : '#1e293b'; ?>; color:<?php echo $is_act ? '#00d4aa' : '#fff'; ?>; font-size:10px; padding:2px 6px; border-radius:10px; font-weight:800;"><?php echo $cnt; ?></span>
                            </a>
                        <?php endforeach; ?>
                    </div>

                    <div style="display:flex; align-items:center; gap:10px; flex-wrap:wrap;">
                        <button type="button" onclick="vCreateNewInstance()" style="background:linear-gradient(135deg, #00d4aa 0%, #00b390 100%); color:#000; border:none; border-radius:8px; padding:8px 16px; font-weight:800; font-size:12px; cursor:pointer;">
                            ➕ Crear Nuevo Slider
                        </button>
                        <button type="button" onclick="vCopyShortcode('<?php echo esc_js($active_id); ?>')" style="background:#1e293b; color:#00d4aa; border:1px solid #00d4aa; border-radius:8px; padding:8px 14px; font-weight:700; font-size:12px; cursor:pointer;">
                            📋 Shortcode: <code style="color:#fff;">[prontera_galeria<?php echo $active_id !== 'default' ? ' id="' . esc_html($active_id) . '"' : ''; ?>]</code>
                        </button>
                        <?php if ($active_id !== 'default'): ?>
                            <button type="button" onclick="vDeleteCurrentInstance('<?php echo esc_js($active_id); ?>')" style="background:#ef4444; color:#fff; border:none; border-radius:8px; padding:8px 14px; font-weight:700; font-size:12px; cursor:pointer;">
                                🗑️ Eliminar este Slider
                            </button>
                        <?php endif; ?>
                    </div>
                </div>
            </div>

            <script>
            function vCreateNewInstance() {
                var slug = prompt("Ingresá el identificador único (Slug/ID) para el nuevo slider de videos:\n(ej: nuevasformas, videacao2, etc.)");
                if (!slug) return;
                slug = slug.toLowerCase().replace(/[^a-z0-9_-]/g, '');
                if (!slug) { alert('Identificador no válido.'); return; }
                var title = prompt("Ingresá el Título Principal del nuevo slider:", "Galería de Videos " + slug);
                if (title === null) return;
                var nonce = "<?php echo wp_create_nonce('create_v_inst'); ?>";
                window.location.href = 'admin.php?page=prontera-spa&tab=videacao&action=create_videacao_instance&new_id=' + encodeURIComponent(slug) + '&new_title=' + encodeURIComponent(title) + '&_wpnonce=' + nonce;
            }

            function vDeleteCurrentInstance(instId) {
                if (confirm('¿Estás seguro de eliminar el slider de videos "' + instId + '"? Esta acción no se puede deshacer.')) {
                    var nonce = "<?php echo wp_create_nonce('delete_v_inst_'); ?>" + instId;
                    window.location.href = 'admin.php?page=prontera-spa&tab=videacao&action=delete_videacao_instance&instance=' + encodeURIComponent(instId) + '&_wpnonce=' + nonce;
                }
            }

            function vCopyShortcode(instId) {
                var sc = '[prontera_galeria' + (instId !== 'default' ? ' id="' + instId + '"' : '') + ']';
                if (navigator.clipboard) {
                    navigator.clipboard.writeText(sc).then(function() {
                        alert('Shortcode copiado al portapapeles: ' + sc);
                    });
                } else {
                    prompt('Copiá tu shortcode:', sc);
                }
            }
            </script>

            <style>
            .v-split-layout {
                display: grid;
                grid-template-columns: 1fr 440px;
                gap: 24px;
                align-items: start;
            }
            @media (max-width: 1200px) {
                .v-split-layout { grid-template-columns: 1fr; }
            }
            #v-live-preview-box {
                position: sticky;
                top: 32px;
                background: #090a14;
                border: 1px solid rgba(0, 212, 170, 0.4);
                border-radius: 16px;
                padding: 16px;
                box-shadow: 0 12px 35px rgba(0,0,0,0.6);
            }
            </style>

            <form method="post" action="options.php" id="v-admin-form">
                <?php settings_fields(Prontera_Plugin::SPA_OPT_GROUP); ?>
                <input type="hidden" name="prontera_spa_options[tab_context]" value="videacao">
                <input type="hidden" name="prontera_spa_options[active_videacao_instance]" value="<?php echo esc_attr($active_id); ?>">
                <input type="hidden" name="prontera_spa_options[videacao_instances][<?php echo esc_attr($active_id); ?>][id]" value="<?php echo esc_attr($active_id); ?>">

                <!-- SPLIT VIEW CONTAINER (CONTROLS LEFT | STICKY LIVE PREVIEW RIGHT) -->
                <div class="v-split-layout">
                    <!-- LEFT COLUMN: CONTROLS & SLIDE CARDS -->
                    <div>
                        <!-- Slider Name & Dimensions -->
                        <div style="display:grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap:16px; margin-bottom:20px; background:#0b0c18; padding:18px; border-radius:12px; border:1px solid rgba(255,255,255,0.08);">
                            <div>
                                <label style="display:block; font-size:11px; font-weight:700; color:#00d4aa; text-transform:uppercase; margin-bottom:6px;">Título del Slider de Videos</label>
                                <input type="text" id="v-title-input-global" name="prontera_spa_options[videacao_instances][<?php echo esc_attr($active_id); ?>][title]" value="<?php echo esc_attr($v_title); ?>" placeholder="ej: Galería de Videos Principal" style="width:100%; background:#14162a; border:1px solid rgba(255,255,255,0.15); color:#fff; padding:8px 12px; border-radius:6px; font-size:14px; font-weight:700;">
                            </div>
                            <div>
                                <label style="display:block; font-size:11px; font-weight:700; color:#94a3b8; text-transform:uppercase; margin-bottom:6px;">Alto del Slider (Height)</label>
                                <select id="v-sheight-select" name="prontera_spa_options[videacao_instances][<?php echo esc_attr($active_id); ?>][slider_height]" style="width:100%; background:#14162a; border:1px solid rgba(255,255,255,0.15); color:#fff; padding:8px 12px; border-radius:6px; font-size:13px; font-weight:700;">
                                    <option value="100vh" <?php selected($v_sheight, '100vh'); ?>>🖥️ 100vh Fullscreen (Toda la Pantalla)</option>
                                    <option value="700px" <?php selected($v_sheight, '700px'); ?>>📐 700px Alto Destacado</option>
                                    <option value="600px" <?php selected($v_sheight, '600px'); ?>>📐 600px Alto Estándar</option>
                                    <option value="16-9" <?php selected($v_sheight, '16-9'); ?>>🎬 16:9 Aspecto Cinema</option>
                                </select>
                            </div>
                            <div>
                                <label style="display:block; font-size:11px; font-weight:700; color:#94a3b8; text-transform:uppercase; margin-bottom:6px;">Ancho del Contenedor (Body Width)</label>
                                <select id="v-cwidth-select" name="prontera_spa_options[videacao_instances][<?php echo esc_attr($active_id); ?>][container_width]" style="width:100%; background:#14162a; border:1px solid rgba(255,255,255,0.15); color:#fff; padding:8px 12px; border-radius:6px; font-size:13px; font-weight:700;">
                                    <option value="full" <?php selected($v_cwidth, 'full'); ?>>↔️ 100% Ancho Completo Body (Edge-to-Edge)</option>
                                    <option value="boxed_large" <?php selected($v_cwidth, 'boxed_large'); ?>>🔳 Ancho Máximo 1400px</option>
                                    <option value="boxed" <?php selected($v_cwidth, 'boxed'); ?>>📦 Ancho Contenido 1200px</option>
                                </select>
                            </div>
                            <div>
                                <label style="display:block; font-size:11px; font-weight:700; color:#94a3b8; text-transform:uppercase; margin-bottom:6px;">Posición Vertical del Contenido</label>
                                <select id="v-cpos-select" name="prontera_spa_options[videacao_instances][<?php echo esc_attr($active_id); ?>][content_position]" style="width:100%; background:#14162a; border:1px solid rgba(255,255,255,0.15); color:#fff; padding:8px 12px; border-radius:6px; font-size:13px; font-weight:700;">
                                    <option value="centered" <?php selected($v_cpos, 'centered'); ?>>🎯 Centro Vertical (Overlay Centrado)</option>
                                    <option value="behind_header" <?php selected($v_cpos, 'behind_header'); ?>>✨ Por Detrás del Header (Header Overlay Full Bleed)</option>
                                    <option value="below_header" <?php selected($v_cpos, 'below_header'); ?>>⬇️ Debajo del Header Top (Top Spaced)</option>
                                    <option value="bottom" <?php selected($v_cpos, 'bottom'); ?>>⏬ Parte Inferior (Bottom Spaced)</option>
                                </select>
                            </div>
                        </div>

                        <!-- 💡 Opción de Superposición por Detrás del Header -->
                        <div style="margin-bottom:20px; background:#0b0c18; padding:14px 18px; border-radius:10px; border:1px solid rgba(0,212,170,0.2); display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:12px;">
                            <div>
                                <strong style="color:#00d4aa; font-size:13px; display:block; text-transform:uppercase; letter-spacing:0.05em;">✨ Extender Slider por Detrás del Header (Header Overlay)</strong>
                                <span style="color:#aaa; font-size:11px;">El slider se extenderá hasta el borde superior de la pantalla por debajo del header transparente.</span>
                            </div>
                            <label class="cb-toggle">
                                <input type="checkbox" id="v-behind-header-check" name="prontera_spa_options[videacao_instances][<?php echo esc_attr($active_id); ?>][behind_header]" value="1" <?php checked(!empty($active_cfg['behind_header']) || $v_cpos === 'behind_header'); ?> onchange="updateVLivePreview()">
                                <span class="cb-toggle-slider"></span>
                            </label>
                        </div>

                        <!-- Advanced Typography & Button Styles -->
                        <div style="background:#0b0c18; padding:18px; border-radius:12px; border:1px solid rgba(255,255,255,0.08); margin-bottom:24px;">
                            <h4 style="margin:0 0 14px 0; color:#00d4aa; font-size:14px; text-transform:uppercase; font-weight:800; display:flex; align-items:center; gap:8px;">
                                🔤 Tipografía y Estilos del Botón CTA Popup
                            </h4>
                            <div style="display:grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap:14px;">
                                <div>
                                    <label style="display:block; font-size:11px; font-weight:700; color:#94a3b8; text-transform:uppercase; margin-bottom:4px;">Familia Fuente Título</label>
                                    <input type="text" id="v-tfont-input" name="prontera_spa_options[videacao_instances][<?php echo esc_attr($active_id); ?>][title_font]" value="<?php echo esc_attr($v_tfont); ?>" placeholder="'Averia Serif Libre', serif" style="width:100%; background:#14162a; border:1px solid rgba(255,255,255,0.15); color:#fff; padding:8px 12px; border-radius:6px; font-size:13px;">
                                </div>
                                <div>
                                    <label style="display:block; font-size:11px; font-weight:700; color:#94a3b8; text-transform:uppercase; margin-bottom:4px;">Tamaño Fuente Título</label>
                                    <input type="text" id="v-tsize-input" name="prontera_spa_options[videacao_instances][<?php echo esc_attr($active_id); ?>][title_size]" value="<?php echo esc_attr($v_tsize); ?>" placeholder="48px" style="width:100%; background:#14162a; border:1px solid rgba(255,255,255,0.15); color:#fff; padding:8px 12px; border-radius:6px; font-size:13px;">
                                </div>
                                <div>
                                    <label style="display:block; font-size:11px; font-weight:700; color:#94a3b8; text-transform:uppercase; margin-bottom:4px;">Color Fondo Botón CTA</label>
                                    <input type="color" id="v-ctabg-input" name="prontera_spa_options[videacao_instances][<?php echo esc_attr($active_id); ?>][cta_bg]" value="<?php echo esc_attr($v_ctabg); ?>" style="width:100%; height:38px; background:#14162a; border:1px solid rgba(255,255,255,0.15); border-radius:6px; cursor:pointer;">
                                </div>
                                <div>
                                    <label style="display:block; font-size:11px; font-weight:700; color:#94a3b8; text-transform:uppercase; margin-bottom:4px;">Color Texto Botón CTA</label>
                                    <input type="color" id="v-ctacol-input" name="prontera_spa_options[videacao_instances][<?php echo esc_attr($active_id); ?>][cta_color]" value="<?php echo esc_attr($v_ctacol); ?>" style="width:100%; height:38px; background:#14162a; border:1px solid rgba(255,255,255,0.15); border-radius:6px; cursor:pointer;">
                                </div>
                                <div>
                                    <label style="display:block; font-size:11px; font-weight:700; color:#94a3b8; text-transform:uppercase; margin-bottom:4px;">Color Hover Fondo CTA</label>
                                    <input type="color" id="v-ctahbg-input" name="prontera_spa_options[videacao_instances][<?php echo esc_attr($active_id); ?>][cta_hover_bg]" value="<?php echo esc_attr($v_ctahbg); ?>" style="width:100%; height:38px; background:#14162a; border:1px solid rgba(255,255,255,0.15); border-radius:6px; cursor:pointer;">
                                </div>
                                <div>
                                    <label style="display:block; font-size:11px; font-weight:700; color:#94a3b8; text-transform:uppercase; margin-bottom:4px;">Color Hover Texto CTA</label>
                                    <input type="color" id="v-ctahcol-input" name="prontera_spa_options[videacao_instances][<?php echo esc_attr($active_id); ?>][cta_hover_color]" value="<?php echo esc_attr($v_ctahcol); ?>" style="width:100%; height:38px; background:#14162a; border:1px solid rgba(255,255,255,0.15); border-radius:6px; cursor:pointer;">
                                </div>
                                <div>
                                    <label style="display:block; font-size:11px; font-weight:700; color:#94a3b8; text-transform:uppercase; margin-bottom:4px;">Borde Redondeado CTA</label>
                                    <input type="text" id="v-ctarad-input" name="prontera_spa_options[videacao_instances][<?php echo esc_attr($active_id); ?>][cta_radius]" value="<?php echo esc_attr($v_ctarad); ?>" placeholder="30px" style="width:100%; background:#14162a; border:1px solid rgba(255,255,255,0.15); color:#fff; padding:8px 12px; border-radius:6px; font-size:13px;">
                                </div>
                            </div>
                        </div>

                        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:16px; flex-wrap:wrap; gap:12px;">
                            <h3 style="margin:0; color:#fff; font-size:18px; display:flex; align-items:center; gap:8px;">
                                🎬 Diapositivas de Videacao
                            </h3>
                            <div style="display:flex; align-items:center; gap:10px;">
                                <button type="button" class="v-quick-add-btn" style="background:#1e293b; color:#00d4aa; border:1px solid #00d4aa; border-radius:8px; padding:8px 16px; font-weight:700; font-size:12px; cursor:pointer;">➕ Agregar Diapositiva</button>
                                <button type="button" class="v-quick-batch-btn" style="background:#059669; color:#fff; border:none; border-radius:8px; padding:8px 16px; font-weight:700; font-size:12px; cursor:pointer;">📸 Medios WP (Múltiples)</button>
                            </div>
                        </div>

                        <div id="v-slides-list" style="display:flex; flex-direction:column; gap:16px;">
                            <?php foreach ($slides as $idx => $slide): ?>
                            <div class="v-slide-card" draggable="true" style="background:#0b0c18; border:1px solid rgba(255,255,255,0.1); border-radius:12px; padding:18px; position:relative; cursor:move;">
                                <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:14px; border-bottom:1px solid rgba(255,255,255,0.06); padding-bottom:10px;">
                                    <div style="display:flex; align-items:center; gap:10px;">
                                        <span class="drag-handle" style="cursor:grab; font-size:18px; color:#00d4aa; user-select:none;" title="Arrastrar para reordenar">⣿</span>
                                        <div class="v-thumb-box" style="width:42px; height:42px; border-radius:8px; background:#14162a; border:1px solid rgba(255,255,255,0.15); overflow:hidden; display:flex; align-items:center; justify-content:center; flex-shrink:0;">
                                            <?php if (!empty($slide['bgVideo'])): ?>
                                                <img src="<?php echo esc_url($slide['bgVideo']); ?>" class="v-thumb-img" style="width:100%; height:100%; object-fit:cover;" onerror="this.style.display='none'">
                                            <?php else: ?>
                                                <span class="v-thumb-ph" style="font-size:18px;">🎬</span>
                                            <?php endif; ?>
                                        </div>
                                        <strong style="color:#00d4aa; font-size:14px;">Diapositiva #<span class="v-slide-index"><?php echo $idx + 1; ?></span></strong>
                                    </div>
                                    <div style="display:flex; align-items:center; gap:8px;">
                                        <div style="display:flex; background:#14162a; border:1px solid rgba(255,255,255,0.15); border-radius:6px; overflow:hidden;">
                                            <button type="button" class="v-move-up" title="Subir diapositiva" style="background:transparent; color:#00d4aa; border:none; border-right:1px solid rgba(255,255,255,0.1); padding:6px 10px; cursor:pointer; font-size:13px; font-weight:700;">⬆️</button>
                                            <button type="button" class="v-move-down" title="Bajar diapositiva" style="background:transparent; color:#00d4aa; border:none; padding:6px 10px; cursor:pointer; font-size:13px; font-weight:700;">⬇️</button>
                                        </div>
                                        <label style="display:flex; align-items:center; gap:6px; font-size:12px; color:#a0a0c0; cursor:pointer; background:#14162a; border:1px solid rgba(255,255,255,0.15); border-radius:6px; padding:5px 10px;">
                                            <input type="checkbox" class="v-active-check" name="prontera_spa_options[videacao_instances][<?php echo esc_attr($active_id); ?>][slides][<?php echo $idx; ?>][active]" value="1" <?php checked(!isset($slide['active']) || !empty($slide['active'])); ?>> Activa
                                        </label>
                                        <button type="button" class="v-delete-slide" title="Remover diapositiva rápidamente" style="background:#ef4444; color:#fff; border:none; border-radius:6px; padding:6px 12px; font-size:12px; font-weight:700; cursor:pointer; display:inline-flex; align-items:center; gap:4px;">🗑️ Remover</button>
                                    </div>
                                </div>

                                <div style="display:grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap:14px;">
                                    <div>
                                        <label style="display:block; font-size:11px; font-weight:700; color:#94a3b8; text-transform:uppercase; margin-bottom:4px;">Etiqueta / Marca (Label)</label>
                                        <input type="text" class="v-label-input" name="prontera_spa_options[videacao_instances][<?php echo esc_attr($active_id); ?>][slides][<?php echo $idx; ?>][label]" value="<?php echo esc_attr($slide['label'] ?? ''); ?>" placeholder="ej: Salado Cine" style="width:100%; background:#14162a; border:1px solid rgba(255,255,255,0.15); color:#fff; padding:8px 12px; border-radius:6px; font-size:13px;">
                                    </div>

                                    <div>
                                        <label style="display:block; font-size:11px; font-weight:700; color:#94a3b8; text-transform:uppercase; margin-bottom:4px;">Título del Proyecto</label>
                                        <input type="text" class="v-title-input" name="prontera_spa_options[videacao_instances][<?php echo esc_attr($active_id); ?>][slides][<?php echo $idx; ?>][title]" value="<?php echo esc_attr($slide['title'] ?? ''); ?>" placeholder="ej: La noche de 12 años" style="width:100%; background:#14162a; border:1px solid rgba(255,255,255,0.15); color:#fff; padding:8px 12px; border-radius:6px; font-size:13px;">
                                    </div>

                                    <div>
                                        <label style="display:block; font-size:11px; font-weight:700; color:#94a3b8; text-transform:uppercase; margin-bottom:4px;">Año / Info / Director</label>
                                        <input type="text" class="v-info-input" name="prontera_spa_options[videacao_instances][<?php echo esc_attr($active_id); ?>][slides][<?php echo $idx; ?>][info]" value="<?php echo esc_attr($slide['info'] ?? ''); ?>" placeholder="ej: 2018 - ALVARO BRECHNER" style="width:100%; background:#14162a; border:1px solid rgba(255,255,255,0.15); color:#fff; padding:8px 12px; border-radius:6px; font-size:13px;">
                                    </div>

                                    <div>
                                        <label style="display:block; font-size:11px; font-weight:700; color:#94a3b8; text-transform:uppercase; margin-bottom:4px;">Texto del Botón CTA</label>
                                        <input type="text" class="v-btntext-input" name="prontera_spa_options[videacao_instances][<?php echo esc_attr($active_id); ?>][slides][<?php echo $idx; ?>][button_text]" value="<?php echo esc_attr($slide['button_text'] ?? 'Ver Completo'); ?>" placeholder="ej: Ver Completo" style="width:100%; background:#14162a; border:1px solid rgba(255,255,255,0.15); color:#fff; padding:8px 12px; border-radius:6px; font-size:13px;">
                                    </div>

                                    <div style="grid-column: span 2;">
                                        <label style="display:block; font-size:11px; font-weight:700; color:#94a3b8; text-transform:uppercase; margin-bottom:4px;">URL Video / Imagen de Fondo (Video Loop .webm / .mp4)</label>
                                        <div style="display:flex; gap:8px;">
                                            <input type="text" class="v-bgvideo-input" name="prontera_spa_options[videacao_instances][<?php echo esc_attr($active_id); ?>][slides][<?php echo $idx; ?>][bgVideo]" value="<?php echo esc_attr($slide['bgVideo'] ?? ''); ?>" placeholder="https://.../video.webm" style="flex:1; background:#14162a; border:1px solid rgba(255,255,255,0.15); color:#fff; padding:8px 12px; border-radius:6px; font-size:13px;">
                                            <button type="button" class="v-pick-media-bg" style="background:#1e293b; color:#00d4aa; border:1px solid #00d4aa; border-radius:6px; padding:6px 12px; font-size:12px; font-weight:700; cursor:pointer; flex-shrink:0;">🖼️ Medios</button>
                                        </div>
                                    </div>

                                    <div style="grid-column: span 2;">
                                        <label style="display:block; font-size:11px; font-weight:700; color:#94a3b8; text-transform:uppercase; margin-bottom:4px;">URL Video Completo (Modal Popup / Youtube / Vimeo / .mp4)</label>
                                        <div style="display:flex; gap:8px;">
                                            <input type="text" class="v-fullvideo-input" name="prontera_spa_options[videacao_instances][<?php echo esc_attr($active_id); ?>][slides][<?php echo $idx; ?>][fullVideo]" value="<?php echo esc_attr($slide['fullVideo'] ?? ''); ?>" placeholder="https://.../full.mp4" style="flex:1; background:#14162a; border:1px solid rgba(255,255,255,0.15); color:#fff; padding:8px 12px; border-radius:6px; font-size:13px;">
                                            <button type="button" class="v-pick-media-full" style="background:#1e293b; color:#00d4aa; border:1px solid #00d4aa; border-radius:6px; padding:6px 12px; font-size:12px; font-weight:700; cursor:pointer; flex-shrink:0;">🎬 Medios</button>
                                        </div>
                                    </div>
                                </div>
                            </div>
                            <?php endforeach; ?>
                        </div>

                        <div style="margin-top:20px; display:flex; flex-wrap:wrap; gap:12px; align-items:center;">
                            <button type="button" id="v-add-slide" style="background:#1e293b; color:#00d4aa; border:1px dashed #00d4aa; border-radius:8px; padding:10px 20px; font-weight:700; font-size:13px; cursor:pointer;">
                                ➕ Agregar Diapositiva Vacía
                            </button>
                            <button type="button" id="v-batch-media" style="background:#059669; color:#fff; border:none; border-radius:8px; padding:10px 20px; font-weight:700; font-size:13px; cursor:pointer; display:inline-flex; align-items:center; gap:6px;">
                                📸 Elegir / Cargar Múltiples de Galería de Medios
                            </button>
                            <?php submit_button('💾 Guardar Cambios en Slider (' . esc_html($active_id) . ')', 'primary', 'submit', false); ?>
                        </div>
                    </div>

                    <!-- RIGHT COLUMN: STICKY LIVE CANVAS PREVIEW -->
                    <div>
                        <div id="v-live-preview-box">
                            <!-- Rendered by JS updateVLivePreview() -->
                        </div>
                    </div>
                </div>
            </form>
        </div>

        <script>
        (function() {
            var container = document.getElementById('v-slides-list');
            var previewBox = document.getElementById('v-live-preview-box');
            var form = document.getElementById('v-admin-form');
            var activeInstId = "<?php echo esc_js($active_id); ?>";
            var activeSlideIdx = 0;
            if (!container) return;

            function updateCardThumb(card) {
                var bgInp = card.querySelector('.v-bgvideo-input');
                var thumbBox = card.querySelector('.v-thumb-box');
                if (!bgInp || !thumbBox) return;
                var url = bgInp.value.trim();
                thumbBox.innerHTML = url ? '<img src="' + url + '" class="v-thumb-img" style="width:100%; height:100%; object-fit:cover;" onerror="this.style.display=\'none\'">' : '<span class="v-thumb-ph" style="font-size:18px;">🎬</span>';
            }

            function reindex() {
                container.querySelectorAll('.v-slide-card').forEach(function(card, idx) {
                    var num = card.querySelector('.v-slide-index');
                    if (num) num.textContent = idx + 1;
                    card.querySelectorAll('input, select').forEach(function(inp) {
                        var name = inp.getAttribute('name');
                        if (name) inp.setAttribute('name', name.replace(/\[slides\]\[\d+\]/, '[slides][' + idx + ']'));
                    });
                });
                updateVLivePreview();
            }

            function getVFormValues() {
                var title = (document.getElementById('v-title-input-global') || {}).value || 'Galería de Videos';
                var height = (document.getElementById('v-sheight-select') || {}).value || '100vh';
                var width = (document.getElementById('v-cwidth-select') || {}).value || 'full';
                var pos = (document.getElementById('v-cpos-select') || {}).value || 'centered';
                var tfont = (document.getElementById('v-tfont-input') || {}).value || 'Averia Serif Libre, serif';
                var tsize = (document.getElementById('v-tsize-input') || {}).value || '48px';
                var ctabg = (document.getElementById('v-ctabg-input') || {}).value || '#00d4aa';
                var ctacol = (document.getElementById('v-ctacol-input') || {}).value || '#0b0c18';
                var ctarad = (document.getElementById('v-ctarad-input') || {}).value || '30px';

                var cards = container.querySelectorAll('.v-slide-card');
                var slides = [];
                cards.forEach(function(card, rawIdx) {
                    var actCheck = card.querySelector('.v-active-check');
                    var lblInp = card.querySelector('.v-label-input');
                    var titleInp = card.querySelector('.v-title-input');
                    var infoInp = card.querySelector('.v-info-input');
                    var btnInp = card.querySelector('.v-btntext-input');
                    var bgInp = card.querySelector('.v-bgvideo-input');
                    var fullInp = card.querySelector('.v-fullvideo-input');

                    slides.push({
                        rawIndex: rawIdx,
                        active: actCheck ? actCheck.checked : true,
                        label: lblInp ? lblInp.value : '',
                        title: titleInp ? titleInp.value : '',
                        info: infoInp ? infoInp.value : '',
                        button_text: btnInp ? btnInp.value : 'Ver Completo',
                        bgVideo: bgInp ? bgInp.value : '',
                        fullVideo: fullInp ? fullInp.value : ''
                    });
                });

                return {
                    title: title, slider_height: height, container_width: width, content_position: pos,
                    title_font: tfont, title_size: tsize, cta_bg: ctabg, cta_color: ctacol, cta_radius: ctarad,
                    slides: slides
                };
            }

            function updateVLivePreview() {
                if (!previewBox) return;
                var activeEl = document.activeElement;
                if (activeEl && (activeEl.isContentEditable || activeEl.closest('[contenteditable="true"]'))) {
                    return; // Preserve user focus while typing in canvas
                }

                var data = getVFormValues();
                var activeSlides = data.slides.filter(function(s) { return s.active; });

                if (activeSlideIdx >= activeSlides.length) {
                    activeSlideIdx = Math.max(0, activeSlides.length - 1);
                }

                var currentSlide = activeSlides[activeSlideIdx] || activeSlides[0] || null;

                var alignCss = 'align-items: center; justify-content: center;';
                var posLabel = 'Centro Vertical (Overlay)';
                if (data.content_position === 'below_header') {
                    alignCss = 'align-items: flex-start; padding-top: 50px;';
                    posLabel = 'Debajo del Header Top';
                } else if (data.content_position === 'bottom') {
                    alignCss = 'align-items: flex-end; padding-bottom: 40px;';
                    posLabel = 'Parte Inferior';
                }

                var navTabsHTML = '';
                activeSlides.forEach(function(s, idx) {
                    var isCurrent = (idx === activeSlideIdx);
                    navTabsHTML += `
                        <div class="v-pv-tab ${isCurrent ? 'active' : ''}" draggable="true" data-slide-index="${idx}" data-raw-index="${s.rawIndex}" title="Hacé clic para previsualizar o arrastrá para reordenar">
                            ⣿ ${escapeHTML(s.title || 'Diapositiva ' + (idx + 1))}
                        </div>
                    `;
                });

                var mediaHTML = '';
                var bgUrl = currentSlide ? currentSlide.bgVideo : '';
                if (bgUrl) {
                    if (bgUrl.indexOf('.mp4') !== -1 || bgUrl.indexOf('.webm') !== -1) {
                        mediaHTML = `<video class="v-pv-bg-media" src="${bgUrl}" autoplay loop muted playsinline></video>`;
                    } else {
                        mediaHTML = `<img class="v-pv-bg-media" src="${bgUrl}" onerror="this.style.display='none'" />`;
                    }
                } else {
                    mediaHTML = `<div style="display:flex; align-items:center; justify-content:center; height:100%; color:#475569; font-size:14px; font-weight:700;">🎬 Sin Video de Fondo</div>`;
                }

                var slideContentHTML = '';
                if (currentSlide) {
                    slideContentHTML = `
                        <div class="v-pv-slide-content">
                            <div class="v-pv-label v-pv-editable" contenteditable="true" data-v-edit="label" data-card-index="${currentSlide.rawIndex}" title="✏️ Hacé clic para editar la etiqueta in situ">${escapeHTML(currentSlide.label || 'Marca / Label...')}</div>
                            <h2 class="v-pv-title v-pv-editable" contenteditable="true" data-v-edit="title" data-card-index="${currentSlide.rawIndex}" title="✏️ Hacé clic para editar el título in situ">${escapeHTML(currentSlide.title || 'Título Película...')}</h2>
                            <div class="v-pv-info v-pv-editable" contenteditable="true" data-v-edit="info" data-card-index="${currentSlide.rawIndex}" title="✏️ Hacé clic para editar la información in situ">${escapeHTML(currentSlide.info || 'Año - Director...')}</div>
                            <div style="margin-top: 14px;">
                                <span class="v-pv-btn v-pv-editable" contenteditable="true" data-v-edit="button_text" data-card-index="${currentSlide.rawIndex}" title="✏️ Hacé clic para editar el botón in situ">${escapeHTML(currentSlide.button_text || 'Ver Completo')}</span>
                            </div>
                        </div>
                    `;
                }

                var mediaPickersHTML = currentSlide ? `
                    <div class="v-pv-media-bar">
                        <button type="button" class="v-pv-media-btn" data-v-pick="bgVideo" data-card-index="${currentSlide.rawIndex}">🎥 Video Fondo: <strong>${escapeHTML(currentSlide.bgVideo.split('/').pop() || 'Elegir...')}</strong></button>
                        <button type="button" class="v-pv-media-btn" data-v-pick="fullVideo" data-card-index="${currentSlide.rawIndex}">🎬 Video Popup: <strong>${escapeHTML(currentSlide.fullVideo.split('/').pop() || 'Elegir...')}</strong></button>
                    </div>
                ` : '';

                var html = `
                    <style>
                        .v-pv-wrapper {
                            --cta-bg: ${data.cta_bg};
                            --cta-col: ${data.cta_color};
                            --cta-rad: ${data.cta_radius};
                            --title-font: ${data.title_font};
                            background: #000000;
                            color: #ffffff;
                            border-radius: 12px;
                            overflow: hidden;
                            position: relative;
                            padding: 12px;
                        }
                        .v-pv-badge-bar {
                            background: #14162a; border: 1px solid rgba(0,212,170,0.3); border-radius: 8px;
                            padding: 6px 12px; margin-bottom: 12px; font-size: 11px; font-weight: 700; color: #00d4aa;
                            display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 6px;
                        }
                        .v-pv-tabs-bar {
                            display: flex; gap: 6px; overflow-x: auto; padding-bottom: 8px; margin-bottom: 12px;
                        }
                        .v-pv-tab {
                            background: #14162a; color: #94a3b8; border: 1px solid rgba(255,255,255,0.15);
                            border-radius: 16px; padding: 4px 10px; font-size: 11px; font-weight: 700; cursor: pointer;
                            white-space: nowrap; transition: all 0.2s ease;
                        }
                        .v-pv-tab.active { background: #00d4aa; color: #0b0c18; border-color: #00d4aa; font-weight: 800; }
                        .v-pv-tab.pv-dragging { opacity: 0.3; transform: scale(0.95); }
                        .v-pv-tab.pv-drag-over { border-left: 3px solid #00d4aa !important; }
                        .v-pv-stage {
                            position: relative; width: 100%; height: 260px; border-radius: 10px; overflow: hidden;
                            background: #050505; display: flex; ${alignCss} padding: 20px; box-sizing: border-box;
                        }
                        .v-pv-bg-media {
                            position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; z-index: 1; opacity: 0.65;
                        }
                        .v-pv-slide-content {
                            position: relative; z-index: 5; text-align: left; width: 100%; max-width: 360px;
                        }
                        .v-pv-label {
                            color: var(--cta-bg); font-size: 10px; font-weight: 800; text-transform: uppercase;
                            letter-spacing: 2px; margin-bottom: 4px; display: inline-block;
                        }
                        .v-pv-title {
                            font-family: var(--title-font); font-size: 24px; font-weight: 700; color: #fff;
                            line-height: 1.2; margin-bottom: 6px; display: block;
                        }
                        .v-pv-info {
                            font-size: 11px; color: rgba(255,255,255,0.8); display: block;
                        }
                        .v-pv-btn {
                            display: inline-block; background: var(--cta-bg); color: var(--cta-col);
                            font-size: 11px; font-weight: 800; text-transform: uppercase; padding: 8px 18px;
                            border-radius: var(--cta-rad); cursor: pointer; box-shadow: 0 4px 12px rgba(0,0,0,0.3);
                        }
                        .v-pv-editable {
                            outline: 1px dashed rgba(0, 212, 170, 0.4); border-radius: 4px; padding: 2px 4px;
                            transition: outline-color 0.2s, background 0.2s; cursor: text;
                        }
                        .v-pv-editable:hover, .v-pv-editable:focus {
                            outline: 2px solid #00d4aa !important; background: rgba(0, 212, 170, 0.18);
                            box-shadow: 0 0 10px rgba(0,212,170,0.3);
                        }
                        .v-pv-media-bar {
                            display: flex; gap: 8px; margin-top: 10px;
                        }
                        .v-pv-media-btn {
                            flex: 1; background: #14162a; color: #00d4aa; border: 1px solid rgba(0,212,170,0.4);
                            border-radius: 6px; padding: 6px 8px; font-size: 10px; font-weight: 700; cursor: pointer;
                            overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
                        }
                        .v-pv-media-btn:hover { background: #00d4aa; color: #0b0c18; }
                        .v-pv-next-arrow {
                            position: absolute; bottom: 12px; left: 50%; transform: translateX(-50%);
                            z-index: 20; cursor: pointer; width: 32px; height: 32px; border-radius: 50%;
                            background: rgba(0,0,0,0.6); border: 1px solid rgba(255,255,255,0.25);
                            display: flex; justify-content: center; align-items: center; transition: all 0.2s ease;
                        }
                        .v-pv-next-arrow:hover { background: #00d4aa; border-color: #00d4aa; }
                        .v-pv-next-arrow:hover svg { fill: #0b0c18 !important; }
                    </style>
                    <div class="v-pv-wrapper">
                        <div class="v-pv-badge-bar">
                            <span>🎬 <strong>${escapeHTML(data.title)}</strong></span>
                            <span>Posición: <strong>${posLabel}</strong></span>
                        </div>
                        <div class="v-pv-tabs-bar">
                            ${navTabsHTML}
                        </div>
                        <div class="v-pv-stage">
                            ${mediaHTML}
                            ${slideContentHTML}
                            <div class="v-pv-next-arrow" title="Siguiente Diapositiva (Previsualización)">
                                <svg viewBox="0 0 24 24" style="width:16px; height:16px; fill:#ffffff; pointer-events:none;"><path d="M7.41 8.59L12 13.17l4.59-4.58L18 10l-6 6-6-6z"/></svg>
                            </div>
                        </div>
                        ${mediaPickersHTML}
                    </div>
                `;

                previewBox.innerHTML = html;
            }

            // Direct Tab Drag & Drop in Preview
            var vTabDragSrcIdx = null;

            previewBox.addEventListener('dragstart', function(e) {
                var tab = e.target.closest('.v-pv-tab');
                if (!tab) return;
                vTabDragSrcIdx = parseInt(tab.getAttribute('data-raw-index'), 10);
                tab.classList.add('pv-dragging');
                e.dataTransfer.effectAllowed = 'move';
                e.dataTransfer.setData('text/plain', '');
            });

            previewBox.addEventListener('dragover', function(e) {
                if (e.preventDefault) e.preventDefault();
                e.dataTransfer.dropEffect = 'move';
                var targetTab = e.target.closest('.v-pv-tab');
                if (targetTab && vTabDragSrcIdx !== null) {
                    previewBox.querySelectorAll('.v-pv-tab').forEach(function(el){ el.classList.remove('pv-drag-over'); });
                    targetTab.classList.add('pv-drag-over');
                }
                return false;
            });

            previewBox.addEventListener('drop', function(e) {
                if (e.stopPropagation) e.stopPropagation();
                var targetTab = e.target.closest('.v-pv-tab');
                if (vTabDragSrcIdx !== null && targetTab) {
                    var targetRawIdx = parseInt(targetTab.getAttribute('data-raw-index'), 10);
                    if (!isNaN(vTabDragSrcIdx) && !isNaN(targetRawIdx) && vTabDragSrcIdx !== targetRawIdx) {
                        var cards = Array.from(container.querySelectorAll('.v-slide-card'));
                        var srcCard = cards[vTabDragSrcIdx];
                        var targetCard = cards[targetRawIdx];
                        if (srcCard && targetCard) {
                            if (vTabDragSrcIdx < targetRawIdx) {
                                container.insertBefore(srcCard, targetCard.nextSibling);
                            } else {
                                container.insertBefore(srcCard, targetCard);
                            }
                            reindex();
                        }
                    }
                }
                vTabDragSrcIdx = null;
                return false;
            });

            previewBox.addEventListener('dragend', function() {
                previewBox.querySelectorAll('.v-pv-tab').forEach(function(el){
                    el.classList.remove('pv-dragging');
                    el.classList.remove('pv-drag-over');
                });
                vTabDragSrcIdx = null;
            });

            // In-place Text Editing (Live Preview -> Left Column Form Sync)
            previewBox.addEventListener('input', function(e) {
                var target = e.target.closest('.v-pv-editable');
                if (!target) return;

                var editType = target.getAttribute('data-v-edit');
                var rawIdx = parseInt(target.getAttribute('data-card-index'), 10);
                var newText = target.innerText.trim();

                var cards = container.querySelectorAll('.v-slide-card');
                var card = cards[rawIdx];
                if (!card) return;

                if (editType === 'label') {
                    var inp = card.querySelector('.v-label-input');
                    if (inp) inp.value = newText;
                } else if (editType === 'title') {
                    var inp = card.querySelector('.v-title-input');
                    if (inp) inp.value = newText;
                } else if (editType === 'info') {
                    var inp = card.querySelector('.v-info-input');
                    if (inp) inp.value = newText;
                } else if (editType === 'button_text') {
                    var inp = card.querySelector('.v-btntext-input');
                    if (inp) inp.value = newText;
                }
            });

            // Tab Switching, Next Arrow & Interactive Media Picker Buttons in Live Preview
            previewBox.addEventListener('click', function(e) {
                var arrowBtn = e.target.closest('.v-pv-next-arrow');
                if (arrowBtn) {
                    e.preventDefault();
                    e.stopPropagation();
                    var activeSlides = getVFormValues().slides.filter(function(s){ return s.active; });
                    if (activeSlides.length > 1) {
                        activeSlideIdx = (activeSlideIdx + 1) % activeSlides.length;
                        updateVLivePreview();
                    }
                    return;
                }

                var tab = e.target.closest('.v-pv-tab');
                if (tab) {
                    activeSlideIdx = parseInt(tab.getAttribute('data-slide-index'), 10);
                    updateVLivePreview();
                    return;
                }

                var mediaBtn = e.target.closest('[data-v-pick]');
                if (mediaBtn) {
                    var fieldType = mediaBtn.getAttribute('data-v-pick');
                    var rawIdx = parseInt(mediaBtn.getAttribute('data-card-index'), 10);
                    var cards = container.querySelectorAll('.v-slide-card');
                    var card = cards[rawIdx];
                    if (!card) return;

                    var selector = (fieldType === 'fullVideo') ? '.v-fullvideo-input' : '.v-bgvideo-input';
                    var targetInput = card.querySelector(selector);

                    if (typeof wp !== 'undefined' && wp.media) {
                        var frame = wp.media({ title: 'Seleccionar Video / Imagen para ' + fieldType, multiple: false });
                        frame.on('select', function() {
                            var att = frame.state().get('selection').first().toJSON();
                            if (targetInput) targetInput.value = att.url;
                            if (fieldType === 'bgVideo') updateCardThumb(card);
                            updateVLivePreview();
                        });
                        frame.open();
                    } else {
                        var newUrl = prompt("Ingresá la URL del medio para " + fieldType + ":", targetInput ? targetInput.value : '');
                        if (newUrl !== null && targetInput) {
                            targetInput.value = newUrl;
                            if (fieldType === 'bgVideo') updateCardThumb(card);
                            updateVLivePreview();
                        }
                    }
                }
            });

            function createCard(data) {
                data = data || {};
                var idx = container.querySelectorAll('.v-slide-card').length;
                var div = document.createElement('div');
                div.className = 'v-slide-card';
                div.setAttribute('draggable', 'true');
                div.style.cssText = 'background:#0b0c18; border:1px solid rgba(255,255,255,0.1); border-radius:12px; padding:18px; position:relative; cursor:move;';

                var bgVal = data.bgVideo || data.url || '';
                var fullVal = data.fullVideo || bgVal || '';
                var labelVal = data.label || '';
                var titleVal = data.title || '';
                var infoVal = data.info || '';
                var btnTxtVal = data.button_text || 'Ver Completo';

                div.innerHTML = `
                    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:14px; border-bottom:1px solid rgba(255,255,255,0.06); padding-bottom:10px;">
                        <div style="display:flex; align-items:center; gap:10px;">
                            <span class="drag-handle" style="cursor:grab; font-size:18px; color:#00d4aa; user-select:none;" title="Arrastrar para reordenar">⣿</span>
                            <div class="v-thumb-box" style="width:42px; height:42px; border-radius:8px; background:#14162a; border:1px solid rgba(255,255,255,0.15); overflow:hidden; display:flex; align-items:center; justify-content:center; flex-shrink:0;">
                                ${bgVal ? '<img src="' + bgVal + '" class="v-thumb-img" style="width:100%; height:100%; object-fit:cover;" onerror="this.style.display=\'none\'">' : '<span class="v-thumb-ph" style="font-size:18px;">🎬</span>'}
                            </div>
                            <strong style="color:#00d4aa; font-size:14px;">Diapositiva #<span class="v-slide-index">${idx + 1}</span></strong>
                        </div>
                        <div style="display:flex; align-items:center; gap:8px;">
                            <div style="display:flex; background:#14162a; border:1px solid rgba(255,255,255,0.15); border-radius:6px; overflow:hidden;">
                                <button type="button" class="v-move-up" title="Subir diapositiva" style="background:transparent; color:#00d4aa; border:none; border-right:1px solid rgba(255,255,255,0.1); padding:6px 10px; cursor:pointer; font-size:13px; font-weight:700;">⬆️</button>
                                <button type="button" class="v-move-down" title="Bajar diapositiva" style="background:transparent; color:#00d4aa; border:none; padding:6px 10px; cursor:pointer; font-size:13px; font-weight:700;">⬇️</button>
                            </div>
                            <label style="display:flex; align-items:center; gap:6px; font-size:12px; color:#a0a0c0; cursor:pointer; background:#14162a; border:1px solid rgba(255,255,255,0.15); border-radius:6px; padding:5px 10px;">
                                <input type="checkbox" class="v-active-check" name="prontera_spa_options[videacao_instances][${activeInstId}][slides][${idx}][active]" value="1" checked> Activa
                            </label>
                            <button type="button" class="v-delete-slide" title="Remover diapositiva rápidamente" style="background:#ef4444; color:#fff; border:none; border-radius:6px; padding:6px 12px; font-size:12px; font-weight:700; cursor:pointer; display:inline-flex; align-items:center; gap:4px;">🗑️ Remover</button>
                        </div>
                    </div>

                    <div style="display:grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap:14px;">
                        <div>
                            <label style="display:block; font-size:11px; font-weight:700; color:#94a3b8; text-transform:uppercase; margin-bottom:4px;">Etiqueta / Marca (Label)</label>
                            <input type="text" class="v-label-input" name="prontera_spa_options[videacao_instances][${activeInstId}][slides][${idx}][label]" value="${labelVal}" placeholder="ej: Salado Cine" style="width:100%; background:#14162a; border:1px solid rgba(255,255,255,0.15); color:#fff; padding:8px 12px; border-radius:6px; font-size:13px;">
                        </div>

                        <div>
                            <label style="display:block; font-size:11px; font-weight:700; color:#94a3b8; text-transform:uppercase; margin-bottom:4px;">Título del Proyecto</label>
                            <input type="text" class="v-title-input" name="prontera_spa_options[videacao_instances][${activeInstId}][slides][${idx}][title]" value="${titleVal}" placeholder="ej: La noche de 12 años" style="width:100%; background:#14162a; border:1px solid rgba(255,255,255,0.15); color:#fff; padding:8px 12px; border-radius:6px; font-size:13px;">
                        </div>

                        <div>
                            <label style="display:block; font-size:11px; font-weight:700; color:#94a3b8; text-transform:uppercase; margin-bottom:4px;">Año / Info / Director</label>
                            <input type="text" class="v-info-input" name="prontera_spa_options[videacao_instances][${activeInstId}][slides][${idx}][info]" value="${infoVal}" placeholder="ej: 2018 - ALVARO BRECHNER" style="width:100%; background:#14162a; border:1px solid rgba(255,255,255,0.15); color:#fff; padding:8px 12px; border-radius:6px; font-size:13px;">
                        </div>

                        <div>
                            <label style="display:block; font-size:11px; font-weight:700; color:#94a3b8; text-transform:uppercase; margin-bottom:4px;">Texto del Botón CTA</label>
                            <input type="text" class="v-btntext-input" name="prontera_spa_options[videacao_instances][${activeInstId}][slides][${idx}][button_text]" value="${btnTxtVal}" placeholder="ej: Ver Completo" style="width:100%; background:#14162a; border:1px solid rgba(255,255,255,0.15); color:#fff; padding:8px 12px; border-radius:6px; font-size:13px;">
                        </div>

                        <div style="grid-column: span 2;">
                            <label style="display:block; font-size:11px; font-weight:700; color:#94a3b8; text-transform:uppercase; margin-bottom:4px;">URL Video / Imagen de Fondo (Video Loop .webm / .mp4)</label>
                            <div style="display:flex; gap:8px;">
                                <input type="text" class="v-bgvideo-input" name="prontera_spa_options[videacao_instances][${activeInstId}][slides][${idx}][bgVideo]" value="${bgVal}" placeholder="https://.../video.webm" style="flex:1; background:#14162a; border:1px solid rgba(255,255,255,0.15); color:#fff; padding:8px 12px; border-radius:6px; font-size:13px;">
                                <button type="button" class="v-pick-media-bg" style="background:#1e293b; color:#00d4aa; border:1px solid #00d4aa; border-radius:6px; padding:6px 12px; font-size:12px; font-weight:700; cursor:pointer; flex-shrink:0;">🖼️ Medios</button>
                            </div>
                        </div>

                        <div style="grid-column: span 2;">
                            <label style="display:block; font-size:11px; font-weight:700; color:#94a3b8; text-transform:uppercase; margin-bottom:4px;">URL Video Completo (Modal Popup / Youtube / Vimeo / .mp4)</label>
                            <div style="display:flex; gap:8px;">
                                <input type="text" class="v-fullvideo-input" name="prontera_spa_options[videacao_instances][${activeInstId}][slides][${idx}][fullVideo]" value="${fullVal}" placeholder="https://.../full.mp4" style="flex:1; background:#1e293b; color:#00d4aa; border:1px solid #00d4aa; border-radius:6px; padding:6px 12px; font-size:12px; font-weight:700; cursor:pointer; flex-shrink:0;">
                                <button type="button" class="v-pick-media-full" style="background:#1e293b; color:#00d4aa; border:1px solid #00d4aa; border-radius:6px; padding:6px 12px; font-size:12px; font-weight:700; cursor:pointer; flex-shrink:0;">🎬 Medios</button>
                            </div>
                        </div>
                    </div>
                `;
                container.appendChild(div);
                reindex();
            }

            container.addEventListener('click', function(e) {
                var btn = e.target.closest('button');
                if (!btn) return;
                var card = btn.closest('.v-slide-card');
                if (btn.classList.contains('v-pick-media-bg') || btn.classList.contains('v-pick-media-full')) {
                    var isFull = btn.classList.contains('v-pick-media-full');
                    if (typeof wp !== 'undefined' && wp.media) {
                        var frame = wp.media({ title: isFull ? 'Seleccionar Video Completo / Imagen' : 'Seleccionar Video / Imagen de Fondo', multiple: false });
                        frame.on('select', function() {
                            var att = frame.state().get('selection').first().toJSON();
                            var inp = card.querySelector(isFull ? '.v-fullvideo-input' : '.v-bgvideo-input');
                            if (inp) inp.value = att.url;
                            if (!isFull) updateCardThumb(card);
                            updateVLivePreview();
                        });
                        frame.open();
                    } else {
                        var inp = card.querySelector(isFull ? '.v-fullvideo-input' : '.v-bgvideo-input');
                        var newUrl = prompt("Ingresá la URL del medio para " + (isFull ? "Video Completo" : "Video de Fondo") + ":", inp ? inp.value : '');
                        if (newUrl !== null && inp) {
                            inp.value = newUrl;
                            if (!isFull) updateCardThumb(card);
                            updateVLivePreview();
                        }
                    }
                } else if (btn.classList.contains('v-delete-slide')) {
                    if (confirm('¿Eliminar?')) { card.remove(); reindex(); }
                } else if (btn.classList.contains('v-move-up') && card.previousElementSibling) {
                    container.insertBefore(card, card.previousElementSibling); reindex();
                } else if (btn.classList.contains('v-move-down') && card.nextElementSibling) {
                    container.insertBefore(card.nextElementSibling, card); reindex();
                }
            });

            var triggerBatch = function() {
                if (typeof wp === 'undefined' || !wp.media) {
                    alert('Galería de Medios no disponible.');
                    return;
                }
                var frame = wp.media({ title: 'Seleccionar Diapositivas Múltiples', multiple: true });
                frame.on('select', function() {
                    frame.state().get('selection').each(function(att) {
                        createCard({ bgVideo: att.toJSON().url, title: att.toJSON().title });
                    });
                });
                frame.open();
            };

            var addSlideBtn = document.getElementById('v-add-slide');
            if (addSlideBtn) addSlideBtn.addEventListener('click', function() { createCard(); });
            var batchBtn = document.getElementById('v-batch-media');
            if (batchBtn) batchBtn.addEventListener('click', triggerBatch);

            var quickAdd = document.querySelector('.v-quick-add-btn');
            var quickBatch = document.querySelector('.v-quick-batch-btn');
            if (quickAdd) quickAdd.addEventListener('click', function() { createCard(); });
            if (quickBatch) quickBatch.addEventListener('click', triggerBatch);

            // Listeners for Real-time Live Preview Updates from Left Column Controls
            if (form) {
                form.addEventListener('input', function(e) {
                    if (e.target.classList.contains('v-bgvideo-input')) updateCardThumb(e.target.closest('.v-slide-card'));
                    updateVLivePreview();
                });
                form.addEventListener('change', updateVLivePreview);
                form.addEventListener('keyup', updateVLivePreview);
            }

            function escapeHTML(str) {
                if (!str) return '';
                return str.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
            }

            // Initial render
            updateVLivePreview();
        })();
        </script>
        <?php
    }
}
