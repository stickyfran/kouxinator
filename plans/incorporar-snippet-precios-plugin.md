# Plan: Incorporar Snippet de Precios al Plugin WooCommerce

## Objetivo

Incorporar la lógica de precios (inflado de carrito + descuento simulado + formateo frontend de precios) actualmente corriendo como snippet suelto en WordPress, al plugin existente [`koux-flexible-woocommerce-price-sync`](../wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php), y crear una pestaña de configuración para todos los parámetros.

## Estructura Actual del Plugin

El plugin [`KouxFlexible_WC_Integration`](../wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php:23) tiene:
- **3 tabs admin:** Sincronización de Precios, Seguimiento de Pedidos, Mercado Libre
- **Sistema de settings unificado** vía [`OPT_KEY = 'koux_wc_sync_options'`](../wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php:25) con [`default_options()`](../wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php:194) y [`sanitize_options()`](../wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php:222)
- Versión actual: `0.3.0`

## Nuevos Parámetros Configurables

Se agregarán los siguientes keys al array de opciones en [`default_options()`](../wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php:194):

| Key | Tipo | Default | Descripción |
|-----|------|---------|-------------|
| `pricing_enabled` | bool | `true` | Master switch para toda la lógica de precios |
| `pricing_enable_cart` | bool | `true` | Habilita inflado de carrito y descuento |
| `pricing_enable_frontend` | bool | `true` | Habilita formateo de precio en tienda |
| `pricing_inflation_factor` | float | `1.42857` | Factor para inflar precio en MP (1/0.7) |
| `pricing_cash_discount` | int | `30` | % de descuento para efectivo/transferencia |
| `pricing_installments` | int | `6` | Número de cuotas a mostrar |
| `pricing_mp_methods` | string | `woo-mercado-pago-basic,woo-mercado-pago-custom,woo-mercado-pago-ticket` | IDs de métodos MP separados por coma |
| `pricing_cash_label` | string | `en efectivo` | Texto junto al precio en efectivo |
| `pricing_installment_prefix` | string | `pagos de` | Texto antes del valor de la cuota |
| `pricing_total_prefix` | string | `( total ` | Texto antes del total MP |
| `pricing_total_suffix` | string | `)` | Texto después del total MP |
| `pricing_cash_color` | string | `#a8f0c6` | Color del precio en efectivo |
| `pricing_installment_color` | string | `#FFD700` | Color del texto de cuotas |
| `pricing_text_color` | string | `#ffffff` | Color del texto complementario |

## Nuevas Funciones a Agregar

### A. Cart & Checkout Logic (reemplaza PARTE 1 del snippet)

**1. `pricing_inflate_cart_prices($cart)`**
- Hook: `woocommerce_before_calculate_totals` (priority 10)
- Infla `$precio_real * inflation_factor` para TODOS los items del carrito
- Comportamiento actual: infla siempre (el descuento se aplica después condicionalmente)

**2. `pricing_apply_cash_discount($cart)`**
- Hook: `woocommerce_cart_calculate_fees` (priority 20)
- Lee `chosen_payment_method` de `WC()->session`
- Compara contra la lista configurable de métodos MP
- Si NO es MP, aplica descuento = `subtotal * cash_discount / 100`
- Agrega fee negativo con label configurable

**3. `pricing_checkout_refresh_script()`**
- Hook: `wp_footer` (condicional: solo en checkout)
- JS que triggers `update_checkout` al cambiar método de pago

### B. Frontend Price Display (reemplaza PARTE 2 del snippet)

**4. `pricing_format_number($price)`**
- Helper: formatea sin decimales con separador de miles (formato ARS: 1.234)

**5. `pricing_format_price_html($price_html, $product)`**
- Hook: `woocommerce_get_price_html` (priority 999)
- Calcula: `precio_mp = precio_efectivo * inflation_factor`
- Calcula: `valor_cuota = precio_mp / installments`
- Renderiza HTML con dos filas:
  - Precio en efectivo (color configurable)
  - Info de cuotas (color configurable)

**6. `pricing_enqueue_styles()`**
- Hook: `wp_enqueue_scripts`
- Inyecta CSS inline responsive usando colores configurables

**7. `pricing_variation_script()`**
- Hook: `wp_footer` (condicional: solo en `is_product()`)
- JS que escucha `found_variation` y actualiza HTML del precio dinámicamente

### C. Admin Tab (nuevo)

**8. `render_pricing_tab($opts)`**
- Nuevo tab "💰 Precios y Descuentos"
- Secciones:
  1. **Estado** - Master enable/disable + sub-toggles
  2. **Lógica de Carrito** - Factor de inflación, % descuento, métodos MP
  3. **Visualización en Tienda** - Cuotas, etiquetas de texto, colores
  4. **Vista Previa** - Simulación del precio con valores actuales

### D. Hooks (agregar en `init()`)

```php
// Solo si master switch está activo
if (!empty($opts['pricing_enabled'])) {
    if (!empty($opts['pricing_enable_cart'])) {
        add_action('woocommerce_before_calculate_totals', [__CLASS__, 'pricing_inflate_cart_prices'], 10, 1);
        add_action('woocommerce_cart_calculate_fees', [__CLASS__, 'pricing_apply_cash_discount'], 20, 1);
        add_action('wp_footer', [__CLASS__, 'pricing_checkout_refresh_script']);
    }
    if (!empty($opts['pricing_enable_frontend'])) {
        add_filter('woocommerce_get_price_html', [__CLASS__, 'pricing_format_price_html'], 999, 2);
        add_action('wp_enqueue_scripts', [__CLASS__, 'pricing_enqueue_styles']);
        add_action('wp_footer', [__CLASS__, 'pricing_variation_script']);
    }
}
```

## Cambios en Admin

### `admin_menu()` 
No requiere cambios - ya usa el mismo page slug para todos los tabs.

### `register_settings()` y `sanitize_options()`
No requieren cambios estructurales - los nuevos parámetros se agregan al array existente.

### `render_page()`
Se agrega un 4º `<a>` en `.nav-tab-wrapper`:

```php
<a href="?page=koux-flexible-sync&tab=pricing"
   class="nav-tab <?php echo $active_tab === 'pricing' ? 'nav-tab-active' : ''; ?>">
   💰 Precios y Descuentos
</a>
```

Y se agrega el condicional:
```php
<?php elseif ($active_tab === 'pricing'): ?>
    <?php self::render_pricing_tab($opts); ?>
```

### `render_pricing_tab($opts)`
Formulario con `settings_fields(self::OPT_GROUP)` como los otros tabs, con campos para cada parámetro configurable.

## Diagrama de Flujo

```mermaid
flowchart TD
    A[Visitante ve producto] --> B{¿Pricing enabled?}
    B -->|No| Z[Precio normal WC]
    B -->|Sí| C{pricing_enable_frontend}
    C -->|No| Z
    C -->|Sí| D[Filtro get_price_html]
    D --> E[Calcula precio MP = efvo * factor]
    E --> F[Calcula cuota = MP / cuotas]
    F --> G[Muestra HTML formateado]

    H[Usuario agrega al carrito] --> I{¿Pricing + cart enabled?}
    I -->|No| Z2[Carrito normal]
    I -->|Sí| J[Inflar precios x factor]
    J --> K[Elige método de pago]
    K --> L{¿Es MP?}
    L -->|Sí| M[Precio inflado se mantiene]
    L -->|No| N[Aplica descuento % al subtotal]
    N --> M
```

## Orden de Implementación

1. Agregar nuevos defaults en [`default_options()`](../wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php:194)
2. Agregar sanitización en [`sanitize_options()`](../wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php:222)
3. Agregar helper `pricing_format_number()`
4. Implementar funciones de Cart/Checkout (Parte 1)
5. Implementar funciones de Frontend (Parte 2)
6. Agregar hooks en `init()` con guards
7. Agregar tab en `render_page()` y crear `render_pricing_tab()`
8. Bump versión a `0.4.0`

## Notas Técnicas

- **Compatibilidad:** El plugin usa `is_admin() && !defined('DOING_AJAX')` checks en los callbacks originales para evitar loops. Mantener esto.
- **Variable products:** El snippet original JS usa `found_variation` event y `variation.display_price`. Esto devuelve el precio ya inflado (por el hook `woocommerce_before_calculate_totals` NO corre en product pages). Revisar: `display_price` viene del `regular_price` del producto, NO del inflado. El JS recalcula correctamente.
- **Session:** La lógica de descuento depende de `WC()->session->get('chosen_payment_method')`. Asegurar que session está disponible (WooCommerce lo inicia automáticamente en checkout).
- **Escaping:** Usar `esc_attr()`, `esc_html()`, `wp_kses_post()` según corresponda, siguiendo el estilo del plugin existente.
