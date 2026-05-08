# KouXinator WooCommerce Price Sync (plugin)

## Qué hace
- Expone un endpoint REST para que **KouXinator empuje** precios a WooCommerce.
- Para cada item recibido `{product_id, sku, regular_price}`:
  - Busca el producto por `product_id`.
  - Si es **variable**, busca la variación por **SKU** y actualiza `regular_price`.
  - Si es **simple**, actualiza el producto.

## Instalación
1. Copiar la carpeta `kouxinator-woocommerce-price-sync` a:
   - `wp-content/plugins/kouxinator-woocommerce-price-sync/`
2. Activar el plugin desde WordPress Admin → Plugins.
3. Ir a WooCommerce → **KouXinator Sync**.

## Requisitos
- WooCommerce activo
- Variaciones con **SKU** cargado
- KouXinator accesible desde el servidor de WordPress

## Handshake (seguridad)
KouXinator envía:
- `X-Koux-ApiKey`
- `X-Koux-Timestamp`
- `X-Koux-Signature` = `HMAC_SHA256(timestamp + "\\n" + body, api_secret)`

## Endpoint del plugin
- `POST /wp-json/koux-sync/v1/prices`

Body:

```json
{
  "dry_run": false,
  "items": [
    { "product_id": 123, "sku": "SKU-XXX", "regular_price": "19999.00" }
  ]
}
```
