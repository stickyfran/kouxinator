<?php
/**
 * PronteraTheme — Functions & Definitions
 * 
 * Shell mínimo que carga los módulos del tema y establece
 * el puente con el plugin Koux.
 *
 * @package PronteraTheme
 * @version 1.0.0
 * @license GPLv2+
 */

if (!defined('ABSPATH')) { exit; }

// ─── Constants ─────────────────────────────────────────────────────────────
define('PRONTERA_VERSION', '1.0.0');
define('PRONTERA_VERSION_TAG', 'v1');
define('PRONTERA_DIR', get_template_directory());
define('PRONTERA_URI', get_template_directory_uri());

// ─── Meta Generator Hook ───────────────────────────────────────────────────
add_action('wp_head', function() {
    echo '<meta name="generator" content="Prontera Theme v1 (1.0.0)" />' . "\n";
}, 1);

// ─── Core Modules ──────────────────────────────────────────────────────────
require_once PRONTERA_DIR . '/inc/theme-setup.php';
require_once PRONTERA_DIR . '/inc/enqueue.php';
require_once PRONTERA_DIR . '/inc/koux-bridge.php';
require_once PRONTERA_DIR . '/inc/scroll-snap.php';
