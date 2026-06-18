# KouXinator WooCommerce Integration

Plugin de WordPress que integra KouXinator (sistema de gestión Django) con WooCommerce.

## Funcionalidades

### 1. Sincronización de Precios
Recibe pushes de precios desde KouXinator vía REST API y actualiza `regular_price` de productos/variaciones en WooCommerce por SKU.

- **Endpoint**: `POST /wp-json/koux-sync/v1/prices`
- **Auth**: HMAC-SHA256 con API Key + API Secret + Timestamp

### 2. Seguimiento Público de Pedidos
Página pública donde los clientes pueden consultar el estado completo de su pedido:

- **URL**: `www.koux.com.ar/pedidos/AA{nro}` (ej: `/pedidos/26130/` para año 2026, orden #130)
- **Muestra**:
  - Resumen del pedido (fecha, estado, total, método de pago)
  - Datos del cliente
  - Productos con estado de producción individual (Pendiente → Corte → Confección → Stock → Vendido)
  - Timeline de seguimiento de envío (tracking, Correo Argentino)
  - Pagos (total, pagado, pendiente)
  - Garantía (vigencia, vencimiento, bases y condiciones)

El plugin se conecta directamente a la base de datos MySQL remota de Django para obtener datos enriquecidos de producción y tracking.

## Instalación

1. Copiar la carpeta `kouxinator-woocommerce-price-sync` a:
   `wp-content/plugins/kouxinator-woocommerce-price-sync/`

2. Activar el plugin desde WordPress Admin → Plugins.

3. Ir a WooCommerce → **KouXinator Sync**.

## Configuración

### Pestaña "Sincronización de Precios"
- **API Key / API Secret**: Credenciales para el handshake HMAC. Generar con el botón "Generar nuevas credenciales".
- **Ventana timestamp**: Tolerancia en segundos para requests (default: 300).

Copiá estas credenciales en KouXinator (Configuración → Integraciones).

### Pestaña "Seguimiento de Pedidos"
- **Conexión MySQL**: Host, puerto, base de datos, usuario y contraseña de la base MySQL remota donde corre Django.
- **Probar conexión**: Botón para verificar conectividad.
- **Garantía**: Duración en años (default: 1) y Bases y Condiciones (editor HTML).
- **URLs de ejemplo**: Se muestran ejemplos del formato `/pedidos/AA{nro}`.

### Pestaña "Mercado Libre"
El plugin actúa como proxy entre Mercado Libre y KouXinator (Django). Para conectarlo:

1. Creá una aplicación en [developers.mercadolibre.com.ar](https://developers.mercadolibre.com.ar/)
2. Configurá estas dos **URLs exactas** en tu aplicación:

   | Campo en ML | URL |
   |-------------|-----|
   | **Redirect URI** | `https://www.koux.com.ar/wp-json/koux-sync/v1/ml/oauth/callback` |
   | **Notifications URL** | `https://www.koux.com.ar/wp-json/koux-sync/v1/ml/webhooks` |

   - **Redirect URI**: Para el flujo OAuth (autorizar la app).
   - **Notifications URL**: Para que ML envíe notificaciones de eventos (órdenes nuevas, cambios de estado, reclamos).

3. En WooCommerce → KouXinator Sync → Mercado Libre, ingresá el **App ID** y **Client Secret** de tu app.
4. Hacé clic en **"Conectar Mercado Libre"** para autorizar el acceso.

> ⚠️ ML requiere **HTTPS** para entornos productivos. Asegurate de que `koux.com.ar` tenga SSL activo.

## Requisitos

- WordPress 5.0+
- WooCommerce 5.0+
- PHP 7.4+ con extensión `mysqli`
- Acceso de red desde el servidor WordPress a la base de datos MySQL de Django

## Cómo compartir el enlace con tus clientes

El formato de URL es: `https://www.koux.com.ar/pedidos/AA{número_de_orden}`

Donde:
- **AA**: últimos 2 dígitos del año (ej: `26` para 2026)
- **{número_de_orden}**: ID de la orden en WooCommerce

Ejemplos:
- Orden #130 del 2026 → `https://www.koux.com.ar/pedidos/26130/`
- Orden #487 del 2025 → `https://www.koux.com.ar/pedidos/25487/`

Podés incluir este link en los emails de WooCommerce (ej: email de "Pedido Completado") usando el shortcode o editando las plantillas de email.

## Handshake (precios)

KouXinator envía:
- `X-Koux-ApiKey`
- `X-Koux-Timestamp`
- `X-Koux-Signature` = `HMAC_SHA256(timestamp + "\n" + body, api_secret)`

Body:
```json
{
  "dry_run": false,
  "items": [
    { "product_id": 123, "sku": "SKU-XXX", "regular_price": "19999.00" }
  ]
}
```

## Estructura del plugin

```
kouxinator-woocommerce-price-sync/
├── kouxinator-woocommerce-price-sync.php   # Plugin principal (clase Kouxinator_WC_Integration)
├── templates/
│   └── order-tracking.php                  # Template público de seguimiento
└── README.md                               # Este archivo
```
