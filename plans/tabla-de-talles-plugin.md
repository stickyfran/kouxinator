# Plan: "Tabla de Talles" — Size Chart Feature for Koux Flexible WC Plugin

## Overview

Replace the existing external `ocscw_btn` size-chart button (currently injected by an unknown third-party plugin) with a native implementation inside `koux-flexible-woocommerce-price-sync`. The new implementation adds an admin configuration tab where the merchant can assign a size-chart image URL per WooCommerce product category.

### Current State
- The product page HTML shows `<div class="ocscw_btn"><button class="ocscw_open" ...>Tabla de Talles</button></div>` — injected by an external plugin (likely "One Click Size Chart" based on CSS class naming conventions).
- The `koux-flexible-woocommerce-price-sync` plugin has 7 admin tabs (Sync, Tracking, Wholesale, MercadoLibre, Pricing, Invoices, Snippets) rendered via `render_page()` → `nav-tab-wrapper` pattern.
- All plugin options live in a single `wp_options` row under key `koux_wc_sync_options`.
- The plugin file is monolithic (`koux-flexible-woocommerce-price-sync.php`, 3722 lines).

### Target Architecture

```mermaid
flowchart TD
    subgraph Backend["Admin Panel - Backend"]
        A[Admin Menu: Koux Flexible] --> B[Tab: Tabla de Talles]
        B --> C[render_size_chart_tab]
        C --> D[Fetch all WC product_cat terms]
        D --> E[Render form: category name + image URL input]
        E --> F[Save to koux_wc_sync_options.size_chart_urls]
    end

    subgraph Frontend["Product Page - Frontend"]
        G[woocommerce_single_product_summary hook - priority 35] --> H{Product has categories?}
        H -->|Yes| I[Look up first matching category in size_chart_urls]
        H -->|No| J[Don't render button]
        I -->|URL found| K[Render 'Tabla de Talles' button + inline modal HTML]
        I -->|No URL| J
        K --> L[User clicks button]
        L --> M[Vanilla JS opens modal showing size chart image]
    end

    F --> I
```

## Detailed Implementation Steps

### Step 1 — Add `size_chart_urls` option to options array

**File:** [`wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php`](wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php)

**1a. In `default_options()` (line ~276):**
Add to the returned array:
```php
// Size Chart (Tabla de Talles)
'size_chart_urls' => [],
```

**1b. In `sanitize_options()` (line ~336):**
Add sanitization block (before the `return $clean;` at line ~417):
```php
// Size Chart URLs (Tabla de Talles)
$clean['size_chart_urls'] = [];
$raw_urls = $opts['size_chart_urls'] ?? [];
if (is_array($raw_urls)) {
    foreach ($raw_urls as $cat_id => $url) {
        $cat_id = intval($cat_id);
        $clean_url = esc_url_raw(trim($url));
        if ($cat_id > 0 && !empty($clean_url)) {
            $clean['size_chart_urls'][$cat_id] = $clean_url;
        }
    }
}
```

---

### Step 2 — Add tab navigation and routing

**File:** [`wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php`](wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php)

**2a. In `render_page()` nav-tab-wrapper (after line ~1993, before `</nav>`):**
Add a new tab link:
```php
<a href="?page=koux-flexible-sync&tab=sizechart"
   class="nav-tab <?php echo $active_tab === 'sizechart' ? 'nav-tab-active' : ''; ?>">
   📐 Tabla de Talles</a>
```

**2b. In `render_page()` routing (after line ~2007, before `else:`):**
Add:
```php
<?php elseif ($active_tab === 'sizechart'): ?>
    <?php self::render_size_chart_tab($opts); ?>
```

---

### Step 3 — Create `render_size_chart_tab()` method

**File:** [`wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php`](wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php)

Add this method after `render_snippets_tab()` (after line ~3466):

```php
private static function render_size_chart_tab($opts) {
    $size_chart_urls = $opts['size_chart_urls'] ?? [];
    
    // Fetch ALL WooCommerce product categories
    $categories = get_terms([
        'taxonomy'   => 'product_cat',
        'hide_empty' => false,
        'orderby'    => 'name',
        'order'      => 'ASC',
    ]);
    
    ?>
    <div style="margin-top: 16px;">
        <h2>📐 Tabla de Talles — Configuración por Categoría</h2>
        <p>Asigná una imagen de guía de talles a cada categoría de producto. 
           Si una categoría tiene una URL configurada, los productos de esa categoría mostrarán 
           un botón "Tabla de Talles" en la página de producto individual.</p>

        <form method="post" action="options.php">
            <?php settings_fields(self::OPT_GROUP); ?>

            <?php if (is_wp_error($categories) || empty($categories)): ?>
                <div class="notice notice-warning">
                    <p>No se encontraron categorías de producto. Asegurate de que WooCommerce esté activo y tengas categorías creadas.</p>
                </div>
            <?php else: ?>
                <table class="widefat striped" style="max-width:800px;">
                    <thead>
                        <tr>
                            <th style="width:40px;">ID</th>
                            <th>Categoría</th>
                            <th>URL de la Imagen de Tabla de Talles</th>
                            <th style="width:80px;">Vista Previa</th>
                        </tr>
                    </thead>
                    <tbody>
                        <?php foreach ($categories as $cat): 
                            $cat_id = $cat->term_id;
                            $current_url = $size_chart_urls[$cat_id] ?? '';
                        ?>
                        <tr>
                            <td><?php echo intval($cat_id); ?></td>
                            <td>
                                <strong><?php echo esc_html($cat->name); ?></strong>
                                <?php if (!empty($cat->description)): ?>
                                    <br><small style="color:#888;"><?php echo esc_html($cat->description); ?></small>
                                <?php endif; ?>
                                <br><small style="color:#888;">Slug: <?php echo esc_html($cat->slug); ?> 
                                (<?php echo intval($cat->count); ?> productos)</small>
                            </td>
                            <td>
                                <input 
                                    type="url" 
                                    name="<?php echo esc_attr(self::OPT_KEY); ?>[size_chart_urls][<?php echo intval($cat_id); ?>]" 
                                    value="<?php echo esc_attr($current_url); ?>" 
                                    class="regular-text" 
                                    placeholder="https://koux.com.ar/wp-content/uploads/..."
                                    style="width:100%;max-width:500px;" 
                                />
                            </td>
                            <td style="text-align:center;">
                                <?php if (!empty($current_url)): ?>
                                    <a href="<?php echo esc_url($current_url); ?>" target="_blank" 
                                       title="Ver imagen">
                                        <span style="font-size:24px;">🖼️</span>
                                    </a>
                                <?php else: ?>
                                    <span style="color:#ccc;">—</span>
                                <?php endif; ?>
                            </td>
                        </tr>
                        <?php endforeach; ?>
                    </tbody>
                </table>
            <?php endif; ?>

            <?php submit_button('Guardar Tablas de Talles'); ?>
        </form>

        <hr />

        <h3>ℹ️ Información</h3>
        <ul style="list-style: disc; padding-left: 20px;">
            <li>La URL debe apuntar directamente a una imagen (JPG, PNG, WebP).</li>
            <li>Si un producto pertenece a <strong>varias categorías</strong>, se usará la <strong>primera</strong> que tenga una tabla de talles configurada.</li>
            <li>Si una categoría <strong>no tiene URL</strong>, los productos de esa categoría <strong>no mostrarán</strong> el botón.</li>
            <li>Las categorías "Femenina" y "Masculina" vienen preconfiguradas con imágenes por defecto al activar el plugin.</li>
        </ul>
    </div>
    <?php
}
```

---

### Step 4 — Default preconfiguration logic

**File:** [`wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php`](wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php)

**4a. Add a helper method** to preconfigure defaults. Add after `render_size_chart_tab()`:

```php
/**
 * Preconfigure default size chart URLs for known categories ("Femenina", "Masculina").
 * Runs on plugin activation or when size_chart_urls is empty.
 */
private static function ensure_default_size_charts() {
    $opts = self::get_options();
    $size_chart_urls = $opts['size_chart_urls'] ?? [];
    
    // If already configured, don't override
    if (!empty($size_chart_urls)) {
        return;
    }
    
    // Look up categories by slug
    $defaults = [
        'femenina'  => 'https://koux.com.ar/wp-content/uploads/2024/04/TablaDeTallesRamona.webp',
        'masculina' => 'https://koux.com.ar/wp-content/uploads/2024/04/TablaDeTallesMasculina.webp',
    ];
    
    foreach ($defaults as $slug => $url) {
        $term = get_term_by('slug', $slug, 'product_cat');
        if ($term && !is_wp_error($term)) {
            $size_chart_urls[$term->term_id] = $url;
        }
    }
    
    if (!empty($size_chart_urls)) {
        $opts['size_chart_urls'] = $size_chart_urls;
        update_option(self::OPT_KEY, $opts);
    }
}
```

**4b. Call this in `plugin_activate()`** (after line ~146, before closing brace):
```php
self::ensure_default_size_charts();
```

---

### Step 5 — Frontend: Button + Modal on Product Page

**File:** [`wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php`](wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php)

**5a. Hook registration in `init()`** (after line ~131):
```php
// ── Size Chart (Tabla de Talles) frontend ──
add_action('woocommerce_single_product_summary', [__CLASS__, 'render_size_chart_button'], 35);
add_action('wp_footer', [__CLASS__, 'render_size_chart_modal']);
add_action('wp_enqueue_scripts', [__CLASS__, 'enqueue_size_chart_styles']);
```

**5b. The button render method:**
```php
/**
 * Render "Tabla de Talles" button on single product page.
 * Hooked at woocommerce_single_product_summary priority 35 (near add-to-cart).
 */
public static function render_size_chart_button() {
    if (!is_product()) return;
    
    $product = wc_get_product();
    if (!$product) return;
    
    $opts = self::get_options();
    $size_chart_urls = $opts['size_chart_urls'] ?? [];
    if (empty($size_chart_urls)) return;
    
    // Get product categories, find the first one with a size chart URL
    $cat_ids = $product->get_category_ids();
    $image_url = '';
    foreach ($cat_ids as $cat_id) {
        if (!empty($size_chart_urls[$cat_id])) {
            $image_url = $size_chart_urls[$cat_id];
            break;
        }
    }
    
    if (empty($image_url)) return;
    
    ?>
    <div class="koux-size-chart-wrapper">
        <button type="button" class="koux-size-chart-btn" 
                data-size-chart-url="<?php echo esc_url($image_url); ?>">
            📐 Tabla de Talles
        </button>
    </div>
    <div class="clearfix"></div>
    <?php
}
```

**5c. CSS styles method:**
```php
/**
 * Enqueue inline CSS for size chart button and modal.
 */
public static function enqueue_size_chart_styles() {
    if (!is_product()) return;
    
    wp_register_style('koux-size-chart', false);
    wp_enqueue_style('koux-size-chart');
    wp_add_inline_style('koux-size-chart', '
        /* Button */
        .koux-size-chart-wrapper {
            margin: 12px 0;
        }
        .koux-size-chart-btn {
            display: inline-block;
            padding: 10px 20px;
            background: #eeee22;
            color: #000000;
            border: none;
            border-radius: 5px;
            cursor: pointer;
            font-size: 15px;
            font-weight: 600;
            transition: background 0.2s;
        }
        .koux-size-chart-btn:hover {
            background: #e0e000;
        }
        
        /* Modal Overlay */
        .koux-sc-overlay {
            display: none;
            position: fixed;
            top: 0; left: 0; right: 0; bottom: 0;
            background: rgba(0,0,0,0.75);
            z-index: 99999;
            justify-content: center;
            align-items: center;
            padding: 20px;
        }
        .koux-sc-overlay.koux-sc-visible {
            display: flex;
        }
        
        /* Modal Content */
        .koux-sc-modal {
            position: relative;
            background: #fff;
            border-radius: 8px;
            max-width: 90vw;
            max-height: 90vh;
            overflow: auto;
            box-shadow: 0 20px 60px rgba(0,0,0,0.3);
            animation: kouxScFadeIn 0.2s ease;
        }
        @keyframes kouxScFadeIn {
            from { opacity: 0; transform: scale(0.95); }
            to   { opacity: 1; transform: scale(1); }
        }
        
        /* Close button */
        .koux-sc-close {
            position: absolute;
            top: 10px; right: 14px;
            background: rgba(0,0,0,0.6);
            color: #fff;
            border: none;
            border-radius: 50%;
            width: 32px; height: 32px;
            font-size: 18px;
            line-height: 30px;
            cursor: pointer;
            z-index: 2;
            text-align: center;
        }
        .koux-sc-close:hover {
            background: rgba(0,0,0,0.85);
        }
        
        /* Image */
        .koux-sc-modal img {
            display: block;
            max-width: 100%;
            height: auto;
            border-radius: 8px;
        }
    ');
}
```

**5d. Modal HTML in footer:**
```php
/**
 * Render the size chart modal (hidden by default) in wp_footer.
 */
public static function render_size_chart_modal() {
    if (!is_product()) return;
    ?>
    <div id="koux-size-chart-overlay" class="koux-sc-overlay" role="dialog" aria-modal="true" aria-label="Tabla de Talles">
        <div class="koux-sc-modal">
            <button type="button" class="koux-sc-close" aria-label="Cerrar">&times;</button>
            <img id="koux-size-chart-img" src="" alt="Tabla de Talles" />
        </div>
    </div>
    <script>
    (function() {
        var overlay = document.getElementById('koux-size-chart-overlay');
        var img = document.getElementById('koux-size-chart-img');
        var btn = document.querySelector('.koux-size-chart-btn');
        
        if (!overlay || !btn) return;
        
        btn.addEventListener('click', function() {
            var url = btn.getAttribute('data-size-chart-url');
            if (url) {
                img.src = url;
                overlay.classList.add('koux-sc-visible');
                document.body.style.overflow = 'hidden';
            }
        });
        
        overlay.addEventListener('click', function(e) {
            if (e.target === overlay || e.target.classList.contains('koux-sc-close')) {
                overlay.classList.remove('koux-sc-visible');
                document.body.style.overflow = '';
            }
        });
        
        // Close on Escape key
        document.addEventListener('keydown', function(e) {
            if (e.key === 'Escape' && overlay.classList.contains('koux-sc-visible')) {
                overlay.classList.remove('koux-sc-visible');
                document.body.style.overflow = '';
            }
        });
    })();
    </script>
    <?php
}
```

---

## Files to Modify (Summary)

| File | Changes |
|------|---------|
| [`koux-flexible-woocommerce-price-sync.php`](wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php) | Add `size_chart_urls` to `default_options()` and `sanitize_options()`; add nav-tab + routing in `render_page()`; add `render_size_chart_tab()` method; add `ensure_default_size_charts()` helper; add frontend hooks in `init()`; add `render_size_chart_button()`, `render_size_chart_modal()`, `enqueue_size_chart_styles()` methods. |

**No new files are needed.** Everything fits the existing monolithic pattern of the plugin.

## Testing Checklist
- [ ] After activation, "Femenina" and "Masculina" categories have default URLs preconfigured
- [ ] Admin tab shows all product categories with URL fields
- [ ] Saving URLs persists correctly
- [ ] Clearing a URL and saving removes it
- [ ] Product belonging to "Femenina" shows the button with Ramona size chart
- [ ] Product belonging to "Masculina" shows the button with Masculina size chart
- [ ] Product with no configured categories does NOT show the button
- [ ] Product in multiple categories uses the first matching one
- [ ] Modal opens on button click with correct image
- [ ] Modal closes on X button, overlay click, or Escape key
- [ ] Works on mobile (responsive modal)
