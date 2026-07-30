# Koux Flexible — Mapa del Proyecto

Sistema de gestión de producción y ventas para una empresa de camperas.
Stack: Django 6.0.2, Python 3.14, SQLite3 (con soporte MySQL), Tailwind CSS + DaisyUI, Node.js.
Idioma del código y UI: Español argentino (`es-ar`). Zona horaria: `America/Argentina/Buenos_Aires`.

## Estructura de Apps Django

```
koux_flexible/          → App principal (settings, urls, auth, context processors, branding)
produccion/          → Gestión de producción (talleres, modelos, insumos, unidades físicas, depósitos, pipeline)
ventas/              → Gestión de ventas (clientes, pedidos, canales, métodos de pago, envíos, reportes)
fiscal/              → Facturación electrónica ARCA/AFIP (comprobantes, libro IVA, retenciones)
auditoria/           → Trail de auditoría (registros de crear/editar/eliminar)
notificaciones/      → Notificaciones internas y alertas de stock
usuarios/            → Roles y perfiles de usuario con permisos granulares
```

## Modelos Clave

### produccion/models.py
- **Taller** — Talleres de corte/confección con precios estándar
- **Modelo** — Producto/diseño (nombre, talle, color, género, precio_lista, imagen). Unique: (nombre, talle, color)
- **ModeloInsumo** — Relación modelo ↔ insumo con cantidad
- **Insumo** — Materiales con stock, proveedor, moneda (ARS/USD), historial de precios
- **MovimientoInsumo** — Entradas/salidas de stock de insumos
- **UnidadFisica** — Unidad individual en pipeline: PENDIENTE → CORTE → CORTE_LISTO → CONFECCION → STOCK → VENDIDO
- **Deposito** — Almacenes con movimientos de entrada/salida
- **PagoTaller** — Pagos a talleres con comprobante
- **ConfiguracionSistema** — Singleton: nombre_app, logo, favicon, formato_precio
- **TipoCambio** — Cotizaciones dólar e IPC
- **SoftDeleteMixin** — Mixin para soft-delete (is_deleted, deleted_at, deleted_by). Usado en casi todos los modelos

### ventas/models.py
- **Cliente** — Nombre, teléfono, email, dirección, es_mayorista, notas
- **CanalVenta** — Canales (Local, MercadoLibre, Web) con color hex
- **MetodoPago** — Métodos de pago activos
- **EsquemaPrecioCanal** — % de aumento por canal+método de pago
- **EstadoPedido** — Estados logísticos con color e ícono
- **Pedido** — Pedido de venta: canal, estado_logistico, cliente, método_pago, moneda, monto_total, envío
- **DetallePedido** — Items del pedido: FK pedido, OneToOne unidad_fisica, precio_final_cobrado
- **MovimientoEnvio** — Estados del flujo de envío (ENVIAR → EN_CAMINO → ENTREGADO → ...)
- **CostoTramoEnvio** — Costos estándar por tramo de envío

### usuarios/models.py
- **Rol** — Roles con permisos JSON ("`__all__`" = admin)
- **PerfilUsuario** — OneToOne User, FK Rol, avatar

### fiscal/models.py
- Facturación electrónica, comprobantes de compra/venta, retenciones, libro IVA

### auditoria/models.py
- **RegistroAuditoria** — Log de acciones con diff JSON (campo cambios: {old, new})

### notificaciones/models.py
- **Notificacion** — Alertas por usuario (STOCK_BAJO, RETRASO_PRODUCCION, INFO, ALERTA)
- **ConfiguracionAlerta** — Singleton con umbrales

## URLs Principales

```
/                    → redirect a /ventas/
/ventas/             → Dashboard de ventas, pedidos, clientes, canales, envíos, papelera
/produccion/         → Dashboard producción, talleres, modelos, insumos, unidades, pipeline, depósitos
/reportes/           → Reportes de ventas con exportación Excel/CSV
/fiscal/             → Facturación ARCA, libro IVA, retenciones
/auditoria/          → Log de auditoría
/notificaciones/     → Notificaciones del usuario
/usuarios/           → Gestión de usuarios y roles
/login/ /logout/     → Autenticación
/admin/              → Django Admin
```

## Templates

Ubicación: `templates/`. Base template: `templates/base.html`.
Cada app tiene su carpeta: `templates/ventas/`, `templates/produccion/`, etc.
Partial reutilizable: `templates/includes/pagination.html`.

## Static & Media

- `static/css/styles.css` — Input CSS (Tailwind + DaisyUI)
- `static/css/output.css` — CSS compilado (generado por `npm run build:css`)
- `static/fontawesome/` — Font Awesome 6 (local)
- `static/icons/` — Íconos PWA
- `media/branding/` — Logo y favicon de la app
- `media/modelos/` — Imágenes de productos (redimensionadas a 720px)
- `media/avatars/` — Avatares de usuarios

## Context Processors (disponibles en todos los templates)

- `user_role_context` → `user_role`, `user_permisos` (set), `is_admin`
- `talleres_context` → `talleres_menu`, `active_taller_id`
- `branding_context` → `app_name`, `app_logo_url`, `app_favicon_url`
- `notificaciones_context` → Notificaciones no leídas del usuario

## Patrones del Proyecto

- **Soft Delete**: Casi todos los modelos usan `SoftDeleteMixin`. Manager por defecto filtra `is_deleted=False`. Usar `Model.all_objects` para incluir eliminados.
- **Auditoría**: Usar `audit_crear()`, `audit_editar()`, `audit_eliminar()`, `snapshot()` de `auditoria/utils.py`.
- **Permisos**: Decorador `@permiso_required('ventas.ver')` de `koux_flexible/roles.py`. Permisos en formato `app.accion`.
- **Historial**: `django-simple-history` en modelos con `history = HistoricalRecords()`.
- **Template tags**: `{% load ventas_tags %}` → filtro `|pesos` para formatear precios según ConfiguracionSistema.
- **Formato de precios**: Configurable en ajustes (DOT_MIL, COMMA_MIL, etc.). Usar siempre `|pesos` en templates.
- **CSS**: Tailwind CSS con DaisyUI. Build: `npm run build:css`. Input: `static/css/styles.css`, Output: `static/css/output.css`.
- **Base de datos**: SQLite3 por defecto, MySQL via env `DB_ENGINE=mysql`. PyMySQL como fallback de mysqlclient.
- **Branding**: Dinámico via `ConfiguracionSistema` singleton. Logo/favicon/nombre configurables en `/produccion/ajustes/`.

## Comandos Útiles

```bash
source venv/bin/activate.fish   # Activar venv (fish shell)
python manage.py runserver      # Iniciar servidor dev
python manage.py migrate        # Aplicar migraciones
python manage.py makemigrations # Crear migraciones
npm run build:css               # Compilar Tailwind CSS
```

## Login por Defecto

- Usuario: `admin` / Contraseña: `admin`
- URL: http://localhost:8000
