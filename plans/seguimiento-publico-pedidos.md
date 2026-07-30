# Plan: Seguimiento Público de Pedidos (WordPress Plugin + MySQL Directo)

## Resumen

Plugin de WordPress que registra la URL pública `/pedidos/AA{nro_orden}` (ej: `/pedidos/26130` para año 2026, orden #130) y muestra al cliente una página detallada con toda la información de su pedido: estado de producción, tracking de envío, garantía, etc. El plugin se conecta directamente a la base de datos MySQL remota de Django para obtener los datos enriquecidos (producción, tracking, garantía) y también consulta WooCommerce local para los datos base del pedido.

**Cero cambios en Django** — todo se maneja desde WordPress.

---

## Arquitectura

```mermaid
flowchart TB
    subgraph WP["🌐 WordPress - www.koux.com.ar"]
        PLUGIN["🧩 Plugin: koux-flexible-order-tracking"]
        REWRITE["📎 Rewrite: /pedidos/AA{order_id}/"]
        WC["🛒 WooCommerce DB (local)"]
        SETTINGS["⚙️ Admin: DB creds, garantía, TyC"]
        TEMPLATE["🎨 order-tracking.php"]
    end

    subgraph MYSQL["🗄️ MySQL Remoto (Django)"]
        PV["ventas_pedidoexternovinculo"]
        P["ventas_pedido"]
        D["ventas_detallepedido"]
        UF["produccion_unidadfisica"]
        ME["ventas_movimientoenvio"]
        EP["ventas_estadopedido"]
        M["produccion_modelo"]
    end

    CLIENT["👤 Cliente"] -->|"GET /pedidos/26130/"| REWRITE
    REWRITE --> PLUGIN
    PLUGIN -->|"1. wc_get_order(130)"| WC
    PLUGIN -->|"2. mysqli: SELECT ... JOIN ..."| MYSQL
    PLUGIN -->|"3. Render HTML"| TEMPLATE
    TEMPLATE -->|"HTML + CSS"| CLIENT
```

---

## Componente Único: Plugin WordPress `koux-flexible-order-tracking`

### Ubicación: `wp_plugins/koux-flexible-order-tracking/`

### Estructura de archivos:

```
koux-flexible-order-tracking/
├── koux-flexible-order-tracking.php       # Plugin principal
├── includes/
│   ├── class-settings.php              # Admin: WooCommerce → Seguimiento
│   ├── class-rewrite.php               # Rewrite rule y parseo URL
│   ├── class-db-connection.php         # Conexión mysqli a MySQL remoto
│   ├── class-order-resolver.php        # Resuelve URL → datos completos
│   └── class-template.php              # Renderiza el HTML
├── templates/
│   └── order-tracking.php              # Template HTML/CSS del frontend
├── assets/
│   └── css/
│       └── order-tracking.css          # Estilos inline o en archivo
└── README.md
```

---

## Flujo del Plugin

### 1. URL Rewrite

**Pattern**: `^pedidos/(\d{2})(\d+)/?$`

**Parse**: `26130` → año=`20`+`26`=`2026`, orden WooCommerce=`130`

Se registra como endpoint público (no requiere login WordPress).

**Template**: El plugin intercepta `template_include` y cuando detecta la query var `koux_order_id`, carga `templates/order-tracking.php`.

### 2. Resolución de datos

Para un pedido con WooCommerce ID = `130`:

#### Paso A: Datos base desde WooCommerce
```php
$order = wc_get_order(130);
// → nombre, email, items, precios, fecha, método de pago, dirección
```

#### Paso B: Datos enriquecidos desde MySQL Django
```sql
SELECT
    p.id AS pedido_id,
    p.fecha_creacion,
    p.estado_envio,
    p.requiere_envio,
    p.direccion_envio,
    p.localidad_envio,
    p.telefono_envio,
    p.notas,
    ep.nombre AS estado_logistico_nombre,
    ep.color AS estado_logistico_color,
    ep.icono AS estado_logistico_icono
FROM ventas_pedidoexternovinculo pev
JOIN ventas_pedido p ON p.id = pev.pedido_id
LEFT JOIN ventas_estadopedido ep ON ep.id = p.estado_logistico_id
WHERE pev.source = 'woocommerce'
  AND pev.external_id = '130'
  AND p.is_deleted = 0
```

#### Paso C: Items con estado de producción
```sql
SELECT
    d.id,
    d.precio_final_cobrado,
    d.descripcion,
    uf.estado_produccion,
    uf.notas_produccion,
    uf.es_personalizada,
    m.nombre AS modelo_nombre,
    m.talle AS modelo_talle,
    m.color AS modelo_color,
    m.genero AS modelo_genero
FROM ventas_detallepedido d
LEFT JOIN produccion_unidadfisica uf ON uf.id = d.unidad_fisica_id AND uf.is_deleted = 0
LEFT JOIN produccion_modelo m ON m.id = uf.modelo_id
WHERE d.pedido_id = {pedido_id}
  AND d.is_deleted = 0
```

#### Paso D: Timeline de envío
```sql
SELECT
    me.estado,
    me.tramo,
    me.costo,
    me.numero_seguimiento,
    me.notas,
    me.fecha,
    me.correo_estado,
    me.correo_eventos_json,
    me.correo_consultado_en
FROM ventas_movimientoenvio me
WHERE me.pedido_id = {pedido_id}
ORDER BY me.fecha ASC
```

### 3. Cálculo de Garantía

```php
$fecha_compra = new DateTime($pedido['fecha_creacion']);
$duracion_anios = (int) get_option('koux_garantia_anios', 1);
$fecha_vencimiento = (clone $fecha_compra)->modify("+{$duracion_anios} years");
$vigente = new DateTime() <= $fecha_vencimiento;
$dias_restantes = $vigente ? (int) (new DateTime())->diff($fecha_vencimiento)->days : 0;
```

### 4. Mapeo de estados de producción

| `estado_produccion` | Label (es) | Icono | Color |
|---------------------|------------|-------|-------|
| `PENDIENTE` | Pendiente de Inicio | fa-clock | #6b7280 |
| `CORTE` | En Taller de Corte | fa-cut | #f59e0b |
| `CORTE_LISTO` | Corte Listo | fa-check | #10b981 |
| `CONFECCION` | En Confección | fa-tshirt | #3b82f6 |
| `STOCK` | En Stock | fa-box | #22c55e |
| `VENDIDO` | Vendido/Entregado | fa-check-circle | #16a34a |
| `PERSONALIZADA` | Personalizada | fa-pencil-ruler | #8b5cf6 |

---

## Página de Configuración del Plugin

**Menú**: WooCommerce → Seguimiento de Pedidos

| Campo | Tipo | Descripción |
|-------|------|-------------|
| `koux_db_host` | text | MySQL host (ej: `mysql.koux.com.ar`) |
| `koux_db_port` | number | MySQL port (default: `3306`) |
| `koux_db_name` | text | MySQL database name (ej: `u195825958_koux_flexible`) |
| `koux_db_user` | text | MySQL username |
| `koux_db_password` | password | MySQL password |
| `koux_db_test` | button | "Probar conexión" — intenta conectar y muestra OK/Error |
| `koux_garantia_anios` | number | Duración de garantía en años (default: `1`) |
| `koux_garantia_terminos` | WYSIWYG | Bases y Condiciones de garantía (HTML) |
| `koux_color_primary` | color | Color principal (default: `#4f46e5`) |
| `koux_color_accent` | color | Color de acento (default: `#f59e0b`) |

### Sección: "Bases y Condiciones de Garantía"

El editor WYSIWYG permite redactar el texto legal de la garantía. Se mostrará en la página de tracking con un link "Ver bases y condiciones" que expande el contenido.

---

## Diseño del Frontend

### Layout responsive con secciones:

```
┌──────────────────────────────────────────────┐
│  🏷️ KOUX - Seguimiento de tu Pedido          │
│                                              │
│  ┌──────────────────────────────────────┐    │
│  │ 📦 PEDIDO #130                        │    │
│  │    Fecha: 15/05/2026                  │    │
│  │    Estado: ● En Producción            │    │
│  │    Total: $45.000,00                  │    │
│  └──────────────────────────────────────┘    │
│                                              │
│  ┌──────────────────────────────────────┐    │
│  │ 👤 DATOS DEL CLIENTE                  │    │
│  │    Juan Pérez                         │    │
│  │    juan@gmail.com                     │    │
│  │    📞 11-5555-1234                    │    │
│  └──────────────────────────────────────┘    │
│                                              │
│  ┌──────────────────────────────────────┐    │
│  │ 🛒 PRODUCTOS (2 items)               │    │
│  │ ┌────────────────────────────────┐   │    │
│  │ │ 🏷️ Remera Classic               │   │    │
│  │ │    Talle M · Negro · Unisex     │   │    │
│  │ │    $15.000,00                   │   │    │
│  │ │    ● En Stock Local             │   │    │
│  │ │    🔧 Notas producción: ...     │   │    │
│  │ └────────────────────────────────┘   │    │
│  │ ┌────────────────────────────────┐   │    │
│  │ │ 🏷️ Pantalón Slim                │   │    │
│  │ │    Talle 42 · Azul · Hombre     │   │    │
│  │ │    $30.000,00                   │   │    │
│  │ │    ● En Confección              │   │    │
│  │ │    ⚠️ En producción, aún no     │   │    │
│  │ │    finalizado                   │   │    │
│  │ └────────────────────────────────┘   │    │
│  └──────────────────────────────────────┘    │
│                                              │
│  ┌──────────────────────────────────────┐    │
│  │ 🚚 SEGUIMIENTO DE ENVÍO              │    │
│  │  ● 15/05 — Empaquetar               │    │
│  │  │                                    │    │
│  │  ● 16/05 — En Camino                 │    │
│  │  │  📮 Tracking: AR123456789         │    │
│  │  │  Estado Correo: En tránsito       │    │
│  │  │                                    │    │
│  │  ○ Pendiente — Entregado             │    │
│  └──────────────────────────────────────┘    │
│                                              │
│  ┌──────────────────────────────────────┐    │
│  │ 💳 PAGOS                             │    │
│  │    Total: $45.000,00                 │    │
│  │    Pagado: $45.000,00  ✅            │    │
│  │    Pendiente: $0,00                  │    │
│  └──────────────────────────────────────┘    │
│                                              │
│  ┌──────────────────────────────────────┐    │
│  │ 🛡️ GARANTÍA (1 año)                 │    │
│  │    ✅ Vigente                        │    │
│  │    Compra: 15/05/2026                │    │
│  │    Vence:  15/05/2027                │    │
│  │    Restan: 335 días                  │    │
│  │    📋 [Ver Bases y Condiciones ▼]    │    │
│  └──────────────────────────────────────┘    │
│                                              │
│  ┌──────────────────────────────────────┐    │
│  │ 📍 DATOS DE ENTREGA                  │    │
│  │    🏠 Av. Corrientes 1234            │    │
│  │    📍 CABA                           │    │
│  │    📞 11-5555-1234                   │    │
│  └──────────────────────────────────────┘    │
└──────────────────────────────────────────────┘
```

### Estados visuales de la página:

| Situación | Qué muestra |
|-----------|------------|
| Pedido encontrado y todo OK | Página completa con todas las secciones |
| Pedido existe en WooCommerce pero NO en Django | Datos base de WC + mensaje "Estamos preparando tu pedido. La información de producción estará disponible pronto." |
| Pedido NO existe en WooCommerce | Página 404 amigable: "Pedido no encontrado. Verificá el enlace o contactanos." |
| Error de conexión a MySQL remoto | Página con datos de WC + banner: "Información de producción no disponible momentáneamente." |
| Pedido soft-deleted en Django | Tratado como no encontrado |

---

## Seguridad

- **Conexión MySQL**: El plugin usa `mysqli` con SSL si está disponible. Las credenciales se almacenan en `wp_options` (no en código).
- **Sin exposición de IDs internos**: Solo se muestra el WooCommerce order ID (que ya es público en emails de WC).
- **Validación de input**: El order ID debe ser numérico, escapado en queries SQL con prepared statements o `intval()`.
- **No se expone estructura de DB**: Las queries son fijas dentro del plugin.
- **Timeout de conexión**: 5 segundos — si la DB remota no responde, se muestra fallback parcial.

---

## Conexión a Base de Datos

El plugin usa `mysqli` nativo de PHP (no `wpdb`) para conectarse al MySQL remoto:

```php
class Koux_DB_Connection {
    private $mysqli = null;

    public function connect() {
        $this->mysqli = new mysqli(
            get_option('koux_db_host'),
            get_option('koux_db_user'),
            get_option('koux_db_password'),
            get_option('koux_db_name'),
            (int) get_option('koux_db_port', 3306)
        );
        if ($this->mysqli->connect_error) {
            $this->mysqli = null;
            return false;
        }
        $this->mysqli->set_charset('utf8mb4');
        return true;
    }

    public function query($sql, $params = []) {
        // Prepared statements con parameter binding
    }

    public function close() {
        if ($this->mysqli) {
            $this->mysqli->close();
            $this->mysqli = null;
        }
    }
}
```

La conexión se abre solo durante el request de tracking y se cierra al finalizar.

---

## Tablas consultadas (solo lectura)

| Tabla Django | Propósito |
|-------------|-----------|
| `ventas_pedidoexternovinculo` | Mapea WooCommerce order ID → Pedido ID local |
| `ventas_pedido` | Datos del pedido (estado, fechas, envío) |
| `ventas_estadopedido` | Nombre/color/ícono del estado logístico |
| `ventas_detallepedido` | Ítems del pedido con precios |
| `produccion_unidadfisica` | Estado de producción de cada unidad |
| `produccion_modelo` | Nombre, talle, color, género del modelo |
| `ventas_movimientoenvio` | Timeline de tracking de envío |
| `ventas_pagopedido` | Pagos parciales del pedido |

---

## Plan de Implementación

### Fase 1: Plugin Base
1. Crear `koux-flexible-order-tracking.php` — headers, activación, desactivación
2. Crear `class-settings.php` — página de configuración en WooCommerce
3. Crear `class-db-connection.php` — conexión mysqli con test
4. Probar conexión a MySQL remoto desde WordPress

### Fase 2: Resolución de Pedidos
5. Crear `class-rewrite.php` — rewrite rule + template redirect
6. Crear `class-order-resolver.php` — parseo URL + queries SQL + cálculos
7. Implementar mapeo de estados de producción a labels/colores/íconos

### Fase 3: Frontend
8. Crear `templates/order-tracking.php` — HTML semántico
9. Crear `assets/css/order-tracking.css` — estilos responsive
10. Implementar todas las secciones del diseño
11. Implementar fallbacks (sin conexión, pedido no encontrado, etc.)

### Fase 4: Garantía
12. Implementar cálculo de garantía en PHP
13. Editor WYSIWYG para TyC en settings
14. Mostrar badge vigente/vencida + link a TyC

### Fase 5: Testing
15. Probar con pedidos reales (existente, no existente, sin importar)
16. Probar estados de producción mixtos (un item STOCK, otro CONFECCION)
17. Probar desconexión de MySQL
