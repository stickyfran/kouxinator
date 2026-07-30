# Wholesale Catalog Plugin — Plan de Implementación

## Resumen

Agregar un catálogo mayorista con precios con descuento configurable, accesible vía `/mayorista/` y `/mayorista/{categoria}/`. Todo se implementa **exclusivamente en el plugin WordPress** [`koux-flexible-woocommerce-price-sync.php`](wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php), sin cambios en Django.

## Flujo Actual

```
Precio lista (WooCommerce regular_price)
  → Plugin muestra: "Precio efectivo $X" + "6 cuotas de $Y (Total $Z)"
    donde $Z = $X × 1.42857 (factor de inflación)
  → Carrito: precio inflado × factor, descuento simulado para no-MP
```

## Flujo Deseado (Mayorista)

```
/mayorista/  →  Misma tienda WooCommerce pero con:
  1. Precio con descuento: precio_lista × (1 - descuento%/100)
  2. SIN precio en tarjeta (ocultar cuotas/precio inflado)
  3. Descuento configurable desde admin (default 20%)
```

---

## 1. Configuración Admin (Pricing Tab)

### Nuevas opciones a agregar en `default_options()` y `sanitize_options()`

| Campo | Clave | Tipo | Default |
|-------|-------|------|---------|
| Habilitar mayorista | `wholesale_enabled` | bool | false |
| % de descuento mayorista | `wholesale_discount_percent` | int (0-100) | 20 |
| Texto etiqueta mayorista | `wholesale_label` | string | "Precio mayorista" |
| Color precio mayorista | `wholesale_price_color` | hex | `#00d4aa` |
| URL slug mayorista | `wholesale_slug` | string | `mayorista` |

### Nuevo HTML Section en `render_pricing_tab()`

Sección "� wholesale / Mayorista" que se agrega al formulario de precios, antes del preview.

```
[HABILITAR] Mayorista wholesale
Slug URL: [mayorista]
% descuento: [20] %
Etiqueta: [Precio mayorista]
Color: [#00d4aa]
```

---

## 2. URL Rewriting

### Estrategia

Usar `add_rewrite_rule()` + `add_rewrite_tag()` en lugar de `parse_request` como tracking, porque necesitamos que WooCommerce procese correctamente categorías y productos.

### Rewrite Rules

```php
// /mayorista/ → shop page
add_rewrite_rule('^mayorista/?$', 'index.php?koux_wholesale=1&post_type=product', 'top');

// /mayorista/{category_slug}/ → category page
add_rewrite_rule('^mayorista/([^/]+)/?$', 'index.php?koux_wholesale=1&product_cat=$matches[1]', 'top');
```

### Query Var

Registrar `koux_wholesale` como query var público vía `query_vars` filter.

### Flush on Activation

En `plugin_activate()` y al guardar settings, llamar `flush_rewrite_rules()`.

### Detección de modo

```php
function is_wholesale_mode(): bool {
    return get_query_var('koux_wholesale') === '1' 
        || get_query_var('koux_wholesale') === true;
}
```

---

## 3. Modificación de Precios en Wholesale Mode

### Hook: `woocommerce_product_get_price` (y `get_regular_price`, `get_sale_price`)

Cuando `is_wholesale_mode()`:
- Calcular `precio_descuento = precio_original * (1 - wholesale_discount_percent/100)`

### Hook: `woocommerce_get_price_html` (reemplazar parcialmente)

Cuando `is_wholesale_mode()`:
- Mostrar SOLO el precio con descuento, con la etiqueta configurada
- NO mostrar cuotas, NO mostrar precio inflado, NO mostrar "en efectivo"
- Aplicar color configurado

### Hook: `woocommerce_variable_price_html`

Misma lógica para productos variables: mostrar rango de precios con descuento.

### Hook: `woocommerce_available_variation` (para JS de variaciones)

Cuando `is_wholesale_mode()`:
- Modificar `display_price` y `display_regular_price` de cada variación
- NO inyectar el script `pricing_variation_script()` en wholesale mode

### Hook: `pricing_format_price_html` (modificar existente)

Agregar condición al inicio:
```php
if (self::is_wholesale_mode()) {
    return self::wholesale_price_html($product);
}
```

---

## 4. Ocultar Precio en Tarjeta (Cuotas/Inflado)

### En wholesale mode, desactivar:

1. `pricing_format_price_html` → reemplazar con `wholesale_price_html` que NO muestra cuotas
2. `pricing_variation_script` → no inyectar JS de variaciones
3. `pricing_enqueue_styles` → no inyectar estilos de cuotas (o inyectar estilos wholesale)

### Comportamiento en carrito (FUTURO — no implementar ahora)

El carrito no se modifica. Cuando el usuario agregue un producto en wholesale mode, se agrega con el precio original (sin descuento). El descuento en carrito es una feature futura.

---

## 5. Navegación y Categorías

### Shop page (`/mayorista/`)

- WooCommerce Shop page mostrando todos los productos con precios mayoristas
- Los filtros/categorías laterales deben apuntar a `/mayorista/{slug}/`

### Category page (`/mayorista/masculino/`)

- WooCommerce product category page con precios mayoristas
- Usar `term_link` filter para reescribir links de categorías en wholesale mode

### Breadcrumbs

Modificar breadcrumbs para que muestren "Mayorista" como raíz en lugar de "Tienda".

---

## 6. Novo Template Wholesale (Opcional)

Si la personalización visual es necesaria, se puede crear un template override:

```php
// En init() o template_include filter
add_filter('template_include', [__CLASS__, 'wholesale_template']);
```

Pero inicialmente usar los templates nativos de WooCommerce con solo modificaciones de precio — es más simple y mantenible.

---

## 7. Resumen de Cambios en el Plugin

### Archivo a modificar:
[`wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php`](wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php)

### Métodos a agregar:

| Método | Descripción |
|--------|-------------|
| `wholesale_default_options()` | Defaults de configuración wholesale |
| `wholesale_register_rewrite_rules()` | Registrar rewrite rules + query var |
| `is_wholesale_mode()` | Detectar si estamos en modo mayorista |
| `wholesale_price_html($product)` | Generar HTML de precio mayorista |
| `wholesale_product_get_price($price, $product)` | Aplicar descuento al precio |
| `wholesale_get_variation_prices($prices, $product)` | Precios de variaciones con descuento |
| `wholesale_available_variation($variation, $product, $variation_obj)` | Variación JS data |
| `wholesale_term_link($url, $term, $taxonomy)` | Reescribir links de categorías |
| `wholesale_breadcrumb($crumbs)` | Modificar breadcrumbs |
| `wholesale_render_settings()` | HTML de config en Pricing tab |

### Métodos a modificar:

| Método | Cambio |
|--------|--------|
| `default_options()` | Agregar defaults wholesale |
| `sanitize_options()` | Sanitizar nuevos campos |
| `init()` | Registrar hooks wholesale si enabled |
| `pricing_format_price_html()` | Early return si wholesale mode |
| `pricing_variation_script()` | No ejecutar si wholesale mode |
| `render_pricing_tab()` | Agregar sección wholesale |
| `plugin_activate()` | Flush rewrite rules |

---

## 8. Diagrama de Flujo

```mermaid
flowchart TD
    A[Usuario visita /mayorista/] --> B{Wholesale enabled?}
    B -->|No| C[404 o redirect a shop]
    B -->|Sí| D[Rewrite rule: koux_wholesale=1]
    D --> E[WooCommerce carga shop/category]
    E --> F{Hook: get_price}
    F --> G[Aplicar descuento %]
    F --> H[Hook: get_price_html]
    H --> I[Mostrar solo precio mayorista]
    H --> J[Ocultar cuotas/precio tarjeta]
    G --> K[Productos listados con descuento]
    I --> K
    J --> K
    K --> L[Agregar al carrito = precio con descuento? FUTURO]
```

## 9. Separación de Responsabilidades

### Implementación (Code Mode)

1. Agregar constantes y defaults para wholesale options
2. Agregar sanitize de nuevos campos
3. Agregar rewrite rules + query var registration
4. Agregar `is_wholesale_mode()` helper
5. Agregar hooks de precio (`get_price`, `get_price_html`, variaciones)
6. Modificar `pricing_format_price_html` para early return en wholesale
7. Modificar `pricing_variation_script` para no-ejecutar en wholesale
8. Agregar wholesale section HTML en `render_pricing_tab`
9. Agregar `plugin_activate` flush rewrite
10. Agregar filtro de term_link para categorías
11. Agregar filtro de breadcrumbs

---

## NOTAS TÉCNICAS

- **Rewrite rules**: Usar `add_rewrite_rule` con prioridad 'top' para evitar conflictos con WooCommerce
- **Query var**: Registrar con `query_vars` filter, valor '1' o 'true'
- **Precio descuento**: Aplicar via `woocommerce_product_get_price` con prioridad alta (999)
- **Descuento**: `precio_descuento = precio_original * (100 - descuento) / 100`
- **Flush rules**: Solo en activation y cuando se cambia el slug wholesale
- **Variables**: Asegurar que `woocommerce_available_variation` filtre `display_price` y `display_regular_price`
