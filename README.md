# KOUXINATOR — Mapa Completo del Proyecto

Sistema de gestión de producción, ventas y facturación para una empresa de camperas.

**Stack:** Django 6.0.2 · Python 3.14 · SQLite3 (MySQL-ready) · Tailwind CSS 4 + DaisyUI 5 · PostCSS · Node.js
**Idioma:** Español argentino (`es-ar`) · Zona horaria: `America/Argentina/Buenos_Aires`
**Login:** `admin` / `admin` · URL: https://localhost:8000

---

## Estructura de Apps Django

```
kouxinator/          → Core: settings, urls, auth, context processors, branding, roles, signals
produccion/          → Talleres, modelos, insumos, unidades físicas, depósitos, pipeline, tipo de cambio
ventas/              → Clientes, pedidos, canales, métodos de pago, envíos, reportes, venta rápida
fiscal/              → Facturación electrónica ARCA/AFIP, libro IVA, retenciones, jurisdicciones
auditoria/           → Trail de auditoría (crear/editar/eliminar con diff JSON)
notificaciones/      → Notificaciones internas, alertas de stock bajo y retraso producción
usuarios/            → Roles con permisos granulares, perfiles de usuario con avatar
```

### Installed Apps (settings.py)
```python
django.contrib.admin, .auth, .contenttypes, .sessions, .messages, .staticfiles
widget_tweaks          # Formularios
simple_history         # Historial de cambios en modelos
usuarios, produccion, ventas, auditoria, notificaciones, fiscal
```

---

## Modelos — Referencia Completa

### produccion/models.py

#### SoftDeleteMixin (Abstract)
Mixin usado en casi todos los modelos. Manager `objects` filtra `is_deleted=False`. Usar `Model.all_objects` para incluir eliminados.
- `is_deleted` (BooleanField, db_index) · `deleted_at` (DateTimeField) · `deleted_by` (FK → User)
- **Métodos:** `soft_delete(user)`, `restore(user)`, override `delete(hard_delete=False)`

#### Taller (SoftDeleteMixin)
- `nombre` (CharField 100) · `tipo` (CORTE | CONFECCION | AMBOS)
- `contacto` · `direccion` · `precio_estandar_corte` · `precio_estandar_confeccion` (Decimal)
- **HistoricalRecords:** Sí
- **Relaciones inversas:** `modelos_corte`, `modelos_confeccion`, `cortes`, `confecciones` (UnidadFisica)

#### TipoCambio
- `fecha` (DateField, unique) · `dolar_oficial` · `dolar_blue` · `ipc_mensual` · `ipc_acumulado` · `notas`
- **Métodos:** `ultimo()`, `dolar_actual()` (cached 1h), `ipc_actual()` (cached 1h), `invalidar_cache()`

#### HistorialPrecioInsumo
- `insumo` (FK → Insumo) · `fecha` · `costo_unitario` · `moneda` (ARS|USD) · `tipo_cambio_usado` · `costo_ars` · `ipc_al_momento` · `notas`

#### Insumo (SoftDeleteMixin)
- `nombre` (CharField 150, unique) · `descripcion` · `unidad_medida` (UNIDAD|METRO|KG|LITRO|ROLLO)
- `moneda` (ARS|USD) · `costo_unitario` · `proveedor` · `stock_minimo`
- **Properties:** `moneda_simbolo`, `costo_ars`, `stock_actual`, `stock_bajo`
- **Métodos:** `registrar_precio(notas)`

#### MovimientoInsumo
- `insumo` (FK) · `tipo` (ENTRADA|SALIDA) · `cantidad` · `notas` · `fecha` · `registrado_por` (FK → User)

#### Modelo (SoftDeleteMixin)
- `nombre` (CharField 100) · `talle` · `color` (CharField 50) · `genero` (M|F|U) · `precio_lista`
- `imagen` (ImageField, upload_to='modelos/', auto-resize 720px)
- `taller_corte` (FK → Taller) · `costo_corte` · `taller_confeccion` (FK → Taller) · `costo_confeccion`
- **Meta:** `unique_together = ['nombre', 'talle', 'color']`
- **Properties:** `costo_insumos`, `costo_talleres`, `costo_total`, `insumos`

#### ModeloInsumo
- `modelo` (FK) · `insumo` (FK) · `cantidad`
- **Meta:** `unique_together = ['modelo', 'insumo']`
- **Properties:** `subtotal`, `subtotal_original`

#### UnidadFisica (SoftDeleteMixin)
Unidad individual en el pipeline de producción.
- `modelo` (FK → Modelo, null) · `pedido` (FK → Pedido, null) · `deposito` (FK → Deposito, null)
- `estado_produccion` (PENDIENTE|CORTE|CORTE_LISTO|CONFECCION|STOCK|VENDIDO|PERSONALIZADA)
- `taller_corte` (FK) · `costo_corte_real` · `pagado_corte` · `fecha_pago_corte`
- `taller_confeccion` (FK) · `costo_confeccion_real` · `pagado_confeccion` · `fecha_pago_confeccion`
- `es_personalizada` · `notas_medidas` · Timestamps: `fecha_corte`, `fecha_confeccion`, `fecha_stock`, `fecha_vendido`
- **Constantes:**
  - `VALID_TRANSITIONS`: Dict estado → estados válidos siguientes
  - `NEXT_STATE`: Progresión natural (PENDIENTE→CORTE→CORTE_LISTO→CONFECCION→STOCK→VENDIDO)
  - `ESTADO_FECHA_MAP`: Mapeo estado → campo fecha
- **Properties:** `siguiente_estado`, `transiciones_validas`, `dias_en_estado`, `costo_total`
- **Métodos:** `puede_avanzar_a(nuevo_estado)`, `avanzar_estado(nuevo_estado)`

#### Deposito (SoftDeleteMixin)
- `nombre` · `descripcion` · `fecha_creacion` · `fecha_actualizacion`
- **Property:** `cantidad_unidades`

#### DepositoMovimiento
- `deposito` (FK) · `unidad_fisica` (FK) · `tipo_movimiento` (ENTRADA|SALIDA) · `fecha` · `usuario` · `notas`

#### PagoTaller
- `taller` (FK) · `fecha` · `tipo` (CORTE|CONFECCION|MIXTO) · `monto_total`
- `unidades` (M2M → UnidadFisica) · `notas` · `registrado_por`

#### ConfiguracionSistema (Singleton pk=1)
- `formato_precio` (DOT_MIL|COMMA_MIL|DOT_MIL_DEC|SIN_SEP) · `nombre_app` · `logo` · `favicon`
- `remito_titulo` · `remito_telefono` · `remito_email` · `remito_direccion`
- **Método:** `get_solo()`

---

### ventas/models.py

#### Cliente (SoftDeleteMixin)
- `nombre` · `telefono` · `email` · `direccion` · `notas` · `es_mayorista` · `fecha_creacion`

#### MetodoPago
- `nombre` (unique) · `activo`

#### CanalVenta (SoftDeleteMixin)
- `nombre` (unique) · `color` (hex) · **Relación:** `esquemas_precio`

#### EsquemaPrecioCanal
- `canal` (FK → CanalVenta) · `metodo_pago` (FK → MetodoPago) · `porcentaje` (% markup)
- **Meta:** `unique_together = ['canal', 'metodo_pago']`

#### EstadoPedido (SoftDeleteMixin)
- `nombre` (unique) · `color` (hex) · `icono` (Font Awesome class)

#### Pedido (SoftDeleteMixin)
- `canal` (FK → CanalVenta) · `estado_logistico` (FK → EstadoPedido) · `cliente` (FK, null) · `nombre_comprador`
- `metodo_pago` (FK, null) · `moneda_pago` (ARS|USD) · `fecha_creacion`
- `monto_total` · `monto_sena` · `telefono_envio` · `direccion_envio` · `notas`
- `requiere_envio` · `estado_envio` (CharField, db_index) — Estado actual del envío
- **Método:** `calcular_total()`

#### DetallePedido (SoftDeleteMixin)
- `pedido` (FK) · `unidad_fisica` (OneToOneField → UnidadFisica, null) · `descripcion` (items custom)
- `precio_final_cobrado` · `estado_previo` (para restauración al eliminar)
- **IMPORTANTE:** Usa **hard-delete** en vez de soft-delete para evitar UNIQUE constraint con OneToOne

#### ImagenPedido
- `pedido` (FK, related_name='imagenes') · `imagen` (upload_to='pedidos/') · `descripcion` · `fecha_subida`

#### Envíos — FSM (Finite State Machine)
```
ENVIAR → EN_CAMINO → ENTREGADO → DEVOLUCION|CAMBIO → ENVIO_KOUX → RECIBIDO_KOUX → CAMBIO_ENVIAR → CAMBIO_EN_CAMINO → CAMBIO_ENTREGADO → (repeat)
```
**Constantes:** `ESTADO_ENVIO_CHOICES`, `TRANSICIONES_ENVIO`, `ENVIO_A_LOGISTICO`, `TRAMO_CHOICES`

#### CostoTramoEnvio
- `tramo` (ENVIO_INICIAL|DEVOLUCION|CAMBIO, unique) · `costo_estandar`

#### MovimientoEnvio
- `pedido` (FK) · `estado` · `tramo` · `costo` · `numero_seguimiento` · `notas` · `fecha` · `registrado_por`

---

### usuarios/models.py

#### Rol
- `nombre` (unique) · `permisos` (JSONField — lista de códigos o `"__all__"`) · `color` (hex) · `icono` (FA class) · `descripcion`
- **Métodos:** `tiene_permiso(permiso)`, `tiene_todos()`

#### PerfilUsuario
- `user` (OneToOneField → User) · `rol` (FK → Rol, null) · `avatar` (ImageField, upload_to='avatars/')

---

### fiscal/models.py

#### ConfiguracionFiscal (Singleton pk=1)
- `cuit` · `razon_social` · `domicilio_fiscal` · `inicio_actividades` · `condicion_iva` (RI|MONO)
- `cert_pem` · `key_pem` (contenido PEM para ARCA) · `homologacion` (modo testing) · `punto_venta_default`
- `nro_inscripcion_cm` · `coeficiente_unificado` · `es_monotributo` · `categoria_monotributo`

#### AlicuotaIVA
- `codigo_arca` (unique) · `descripcion` · `porcentaje` · `vigente`

#### Jurisdiccion
- `codigo` (unique, COMARB) · `nombre` · `alicuota_iibb` · `activa` · `nro_inscripcion` · `fecha_inicio_actividad`

#### ComprobanteVenta
- `pedido` (OneToOneField → Pedido, null) · `tipo` (int — Factura/NC/ND A/B/C) · `punto_venta` · `numero`
- `fecha_emision` · `fecha_vto_pago` · Receptor: `tipo_doc`, `nro_doc`, `razon_social`, `condicion_iva`
- IVA: `neto_gravado`, `neto_no_gravado`, `exento`, `iva_27`, `iva_21`, `iva_105`, `iva_5`, `iva_25`
- Percepciones: `percepciones_iva`, `percepciones_iibb`, `percepciones_municipales`, `imp_internos`
- `total` · `cae` · `cae_vto` · `resultado` (A|R|P) · `obs_arca` · `response_raw` (JSON) · `anulado`
- **Meta:** Unique (tipo, punto_venta, numero)
- **Properties:** `total_iva`, `esta_aprobado` · **Método:** `calcular_desde_neto(neto, alicuota_pct)`

#### ComprobanteCompra
- Similar estructura a ComprobanteVenta + `cuit_emisor` · `razon_social_emisor` · `credito_fiscal_computable`
- **Meta:** Unique (cuit_emisor, tipo, punto_venta, numero)

#### RetencionSufrida
- Gestión de retenciones sufridas

#### TopeMonotributo
- `categoria` · `tope_anual_bienes` · `tope_anual_servicios` · `vigente_desde` · `vigente_hasta`

---

### auditoria/models.py

#### RegistroAuditoria
- `usuario` (FK → User) · `accion` (CREAR|EDITAR|ELIMINAR) · `modelo` · `objeto_id` · `objeto_repr`
- `cambios` (JSONField — `{campo: {old, new}}`) · `ip` (GenericIPAddressField) · `fecha` (db_index)
- **Properties:** `cambios_lista`, `icono_accion`, `badge_accion`

---

### notificaciones/models.py

#### Notificacion
- `tipo` (STOCK_BAJO|RETRASO_PRODUCCION|INFO|ALERTA) · `titulo` · `mensaje` · `enlace` (URL relativa)
- `usuario` (FK, null=global) · `leida` (db_index) · `fecha`

#### ConfiguracionAlerta (Singleton pk=1)
- `stock_minimo_por_modelo` (default=3) · `dias_retraso_produccion` (default=7)

---

## Views — Todas las Funciones

### ventas/views.py
| Vista | Descripción |
|---|---|
| `dashboard()` | Dashboard de ventas con filtros (estado_envio, canal, búsqueda, año/mes) |
| `cliente_list/create/edit/delete/export()` | CRUD + exportación de clientes |
| `canal_list/create/edit/delete()` | CRUD de canales de venta |
| `metodo_pago_list/create/edit/delete()` | CRUD de métodos de pago |
| `estado_list/create/edit/delete()` | CRUD de estados de pedido |
| `pedido_list/create/detail/edit/delete/export()` | CRUD + exportación de pedidos |
| `pedido_remito()` | Remito/etiqueta térmica (100mm×150mm, ZPL, html2canvas PNG) |
| `pedido_imagenes_upload()`, `imagen_pedido_delete()` | Imágenes adjuntas al pedido |
| `detalle_delete()` | Eliminar item de pedido |
| `venta_rapida()` | Venta en mostrador con matriz de stock + items custom |
| `venta_rapida(modelo_pk)` | Venta rápida con modelo preseleccionado |
| `pedidos_produccion()` | Pedidos en producción |
| `envio_panel()` | Panel de envíos |
| `costos_envio()` | Configuración de costos de envío |
| `envio_avanzar()` | Avanzar estado de envío (FSM) |
| `papelera()`, `restore_item()` | Papelera de reciclaje |
| `object_history()` | Historial de cambios (simple_history) |

### produccion/views.py
| Vista | Descripción |
|---|---|
| `dashboard()` | Dashboard de producción |
| `ajustes()` | Configuración del sistema (formato precio, branding, remito) |
| `taller_list/create/edit/delete/detail/config/export()` | CRUD + detalle + config de talleres |
| `pago_comprobante()` | Comprobante de pago a taller |
| `deposito_list/create/edit/delete/detail()` | CRUD de depósitos |
| `transferir_a_deposito()`, `transferir_del_deposito()`, `vender_desde_deposito()` | Movimientos de depósito |
| `modelo_list/create/edit/delete/export()` | CRUD de modelos |
| `modelo_quick_add()`, `modelo_quick_add_talle()`, `modelo_insumos_json()` | Acciones rápidas de modelos |
| `insumo_list/create/edit/delete/export()` | CRUD de insumos |
| `insumo_stock()`, `movimiento_insumo_crear()`, `movimiento_insumo_historial()` | Stock de insumos |
| `tipo_cambio_list/create/edit/delete()` | CRUD tipo de cambio |
| `unidad_list/create/edit/delete/export()`, `unidad_bulk_create()` | CRUD + creación masiva de unidades |
| `unidad_quick_stock_add()`, `unidad_quick_stock_remove()` | Acciones rápidas sobre stock |
| `pipeline()` | Pipeline de producción visual |
| `avanzar_estado()`, `avanzar_estado_bulk()` | Avanzar estado de unidad (individual/lote) |
| `enviar_a_corte()`, `enviar_a_confeccion()` | Enviar unidades a taller |
| `gsheets_config()`, `gsheets_exportar()` | Exportación a Google Sheets |

### fiscal/views.py
| Vista | Descripción |
|---|---|
| `dashboard()`, `calendario_fiscal()` | Dashboard fiscal y calendario |
| `manual_fiscal()` | Manual de procedimientos fiscales |
| `configuracion()` | Configuración ARCA (singleton) |
| `test_conexion_arca()` | Test de conexión con ARCA |
| `comprobantes_venta()`, `descargar_pdf_factura()` | Listado y descarga PDF de comprobantes |
| `nota_credito_form()`, `nota_credito_emitir()` | Notas de crédito |
| `comprobantes_compra()`, `comprobante_compra_crear/editar/eliminar()` | CRUD comprobantes de compra |
| `retenciones()`, `retencion_crear/editar/eliminar()` | CRUD retenciones |
| `alicuotas()`, `jurisdicciones()` | Alícuotas IVA y jurisdicciones |
| `facturar_pedido_form()`, `facturar_pedido_view()` | Facturar un pedido |
| `facturar_manual_form()`, `facturar_manual_emitir()` | Facturación manual |
| `libro_iva()`, `sifere()` | Libro IVA y SIFERE |
| `importar_retenciones()`, `conciliar_retenciones_view()`, `marcar_aplicadas_view()` | Importación y conciliación |

### auditoria/views.py
- `auditoria_list()` — Log con filtros (acción, modelo, usuario, búsqueda)
- `auditoria_detail()` — Detalle de registro
- `auditoria_export()` — Exportar a CSV

### notificaciones/views.py
- `notificacion_list()` — Lista con filtros (tipo, leída)
- `marcar_leida()`, `marcar_todas_leidas()` — Marcar como leída
- `generar_alertas_view()` — Generar alertas manualmente
- `configuracion_alertas()` — Configurar umbrales

### kouxinator/user_views.py
- `user_list/create/edit()`, `user_toggle_active()` — CRUD usuarios
- `rol_list/create/edit/delete()` — CRUD roles

---

## URLs — Mapa Completo

### Root (kouxinator/urls.py)
```
/                         → redirect a /ventas/
/admin/                   → Django Admin
/manifest.json            → PWA manifest (cached 300s)
/login/  /logout/         → Autenticación
/produccion/              → produccion.urls
/ventas/                  → ventas.urls
/reportes/                → ventas.report_urls
/auditoria/               → auditoria.urls
/notificaciones/          → notificaciones.urls
/fiscal/                  → fiscal.urls
/usuarios/                → kouxinator.user_urls
```

### ventas/ (app_name='ventas')
```
''                                         → dashboard
clientes/                                  → cliente_list
clientes/nuevo/                            → cliente_create
clientes/<pk>/editar/                      → cliente_edit
clientes/<pk>/eliminar/                    → cliente_delete
clientes/exportar/                         → cliente_export
canales/  canales/nuevo/  canales/<pk>/editar|eliminar/
metodos-pago/  metodos-pago/nuevo/  metodos-pago/<pk>/editar|eliminar/
estados/  estados/nuevo/  estados/<pk>/editar|eliminar/
pedidos/                                   → pedido_list
pedidos/nuevo/                             → pedido_create
pedidos/<pk>/                              → pedido_detail
pedidos/<pk>/remito/                       → pedido_remito
pedidos/<pk>/editar/                       → pedido_edit
pedidos/<pk>/eliminar/                     → pedido_delete
pedidos/<pk>/imagenes/                     → pedido_imagenes_upload
imagenes/<pk>/eliminar/                    → imagen_pedido_delete
pedidos/exportar/                          → pedido_export
detalles/<pk>/eliminar/                    → detalle_delete
venta-rapida/                              → venta_rapida
venta-rapida/<modelo_pk>/                  → venta_rapida (preseleccionado)
pedidos-produccion/                        → pedidos_produccion
envios/                                    → envio_panel
envios/costos/                             → costos_envio
pedidos/<pk>/envio/avanzar/                → envio_avanzar
papelera/                                  → papelera
restaurar/<modelo_nombre>/<pk>/            → restore_item
historial/<modelo_nombre>/<pk>/            → object_history
```

### produccion/ (app_name='produccion')
```
''                                         → dashboard
talleres/                                  → taller_list
talleres/configuracion/                    → taller_config
talleres/<pk>/                             → taller_detail
talleres/nuevo/  talleres/<pk>/editar|eliminar/  talleres/exportar/
pagos/<pago_pk>/comprobante/               → pago_comprobante
depositos/  depositos/nuevo/  depositos/<pk>/  depositos/<pk>/editar|eliminar/
transferencias/a-deposito/                 → transferir_a_deposito
transferencias/<pk>/del-deposito/          → transferir_del_deposito
transferencias/<pk>/vender-desde-deposito/ → vender_desde_deposito
modelos/  modelos/nuevo/  modelos/<pk>/editar|eliminar|quick-add|insumos-json/
modelos/quick-add-talle/  modelos/exportar/
insumos/  insumos/nuevo/  insumos/<pk>/editar|eliminar/  insumos/exportar/
insumos/stock/  insumos/stock/movimiento/  insumos/<pk>/movimientos/
tipo-cambio/  tipo-cambio/nuevo/  tipo-cambio/<pk>/editar|eliminar/
unidades/  unidades/nueva/  unidades/lote/  unidades/<pk>/editar|eliminar/
unidades/<pk>/quick-stock/  unidades/<pk>/quick-stock-remove/  unidades/exportar/
pipeline/                                  → pipeline
unidades/<pk>/avanzar/                     → avanzar_estado
unidades/avanzar-lote/                     → avanzar_estado_bulk
enviar-a-corte/  enviar-a-confeccion/
ajustes/                                   → ajustes
gsheets/configurar/  gsheets/exportar/
papelera/  restaurar/<modelo>/<pk>/  historial/<modelo>/<pk>/
```

### fiscal/ (app_name='fiscal')
```
''                                         → dashboard
calendario/  manual/  configuracion/  test-conexion/
comprobantes-venta/  comprobantes-venta/<pk>/pdf/
comprobantes-venta/<pk>/nota-credito/  .../nota-credito/emitir/
comprobantes-compra/  comprobantes-compra/crear/  .../editar/  .../eliminar/
retenciones/  retenciones/crear/  retenciones/<pk>/editar|eliminar/
alicuotas/  jurisdicciones/
facturar/<pedido_pk>/  facturar/<pedido_pk>/emitir/
facturar-manual/  facturar-manual/emitir/
libro-iva/  sifere/
importar-retenciones/  conciliar/  marcar-aplicadas/
```

### auditoria/ (app_name='auditoria')
```
''  <pk>/  exportar/
```

### notificaciones/ (app_name='notificaciones')
```
''  <pk>/leida/  marcar-todas/  generar/  configuracion/
```

### usuarios/ (app_name='usuarios')
```
''  nuevo/  <pk>/editar/  <pk>/toggle-activo/
roles/  roles/nuevo/  roles/<pk>/editar|eliminar/
```

---

## Forms

### ventas/forms.py
- `ClienteForm` (→ Cliente) · `MetodoPagoForm` (→ MetodoPago) · `CanalVentaForm` (→ CanalVenta)
- `EsquemaPrecioCanalFormSet` (InlineFormSet CanalVenta → EsquemaPrecioCanal)
- `EstadoPedidoForm` (→ EstadoPedido) · `PedidoForm` (→ Pedido) · `DetallePedidoForm` (→ DetallePedido, con queryset filtering)

### produccion/forms.py
- `TallerForm` · `ModeloForm` (con filtrado de talleres) · `InsumoForm` · `MovimientoInsumoForm`
- `ModeloInsumoForm` · `UnidadFisicaForm` · `BulkUnidadForm` (creación masiva) · `TipoCambioForm`

### kouxinator/forms.py
- `UserCreateForm` (→ User + password + rol + avatar, validación .webp)
- `UserEditForm` (similar, para edición)

---

## Context Processors

### kouxinator/context_processors.py

1. **`user_role_context(request)`**
   - Inyecta: `user_role`, `user_permisos` (set), `is_admin`
   - Cachea en request object para evitar N+1

2. **`talleres_context(request)`**
   - Inyecta: `talleres_menu` (cached 60s), `active_taller_id` (regex URL `/talleres/(\d+)/`)

3. **`nav_badges_context(request)`**
   - Inyecta: `badge_ventas_procesando`, `badge_corte`, `badge_confeccion`
   - Cached 30s. Filtra: estado_envio en procesando_states OR estado_logistico='En Producción'

4. **`branding_context(request)`**
   - Inyecta: `app_name`, `app_logo_url`, `app_favicon_url`
   - Cached 300s desde ConfiguracionSistema singleton

### notificaciones/context_processors.py

5. **`notificaciones_context(request)`**
   - Inyecta: `notificaciones_count`, `notificaciones_recientes` (5 no leídas)
   - Cached por usuario 60s con key `notif_unread_{user_id}`

---

## Template Tags y Filtros

### ventas/templatetags/ventas_tags.py
- **`|pesos`** — Formatea decimal como precio según `ConfiguracionSistema.formato_precio` (cached 60s)
  - DOT_MIL: `1.000` · COMMA_MIL: `1,000` · DOT_MIL_DEC: `1.000,50` · SIN_SEP: `1000`
- **`|get_item:key`** — Obtener valor de dict por key (fallback 0)
- **`|split_first_arrow`** — Divide label en '→', devuelve lista de 2 partes

---

## Decoradores y Permisos

### kouxinator/roles.py
- **`@permiso_required(*permisos)`** — Verifica si el usuario tiene ALGUNO de los permisos listados
  - Superusers bypass. `'__all__'` en rol.permisos = acceso total
  - Fallback: redirect a `ventas:dashboard` con mensaje de error
  - Uso: `@permiso_required('ventas.crear', 'ventas.editar')`

### kouxinator/permisos.py
- `PERMISOS_DISPONIBLES` (OrderedDict) — Agrupados por categoría:
  - Ventas, Clientes, Canales y Estados, Envíos
  - Producción (Modelos, Talleres, Insumos, Unidades, Pipeline, Ajustes)
  - Fiscal, Reportes, Auditoría, Notificaciones, Usuarios
- `TODOS_LOS_PERMISOS` — Lista plana de todos los códigos de permisos

---

## Middleware

```python
# kouxinator/settings.py MIDDLEWARE (en orden)
1. GZipMiddleware                    # Compresión de respuesta
2. SecurityMiddleware                # Headers de seguridad
3. WhiteNoiseMiddleware              # Static files con compresión (gzip + brotli)
4. SessionMiddleware
5. CommonMiddleware
6. CsrfViewMiddleware                # Protección CSRF
7. AuthenticationMiddleware
8. MessageMiddleware
9. XFrameOptionsMiddleware           # Protección clickjacking
10. ConditionalGetMiddleware          # Optimización cache
11. HistoryRequestMiddleware          # Tracking para simple_history
```

---

## Signals

### kouxinator/signals.py
1. **`crear_roles_default`** (post_migrate, app='usuarios')
   - Crea roles predeterminados desde `ROLES_PREDETERMINADOS` si no existen
   - Migra usuarios de `django.contrib.auth.Group` → `PerfilUsuario`

2. **`crear_perfil_usuario`** (post_save, sender=User)
   - Auto-crea `PerfilUsuario` cuando se crea un User

---

## Services y Utilidades

### auditoria/utils.py
- `snapshot(obj)` — Dict con valores actuales de los campos del objeto
- `_compute_diff(antes, despues)` — Diff entre dos snapshots
- `audit_crear(request, obj)` — Log de creación
- `audit_editar(request, obj, antes)` — Log de edición con diff
- `audit_eliminar(request, obj)` — Log de eliminación
- `audit_bulk_crear/editar/eliminar()` — Versiones bulk
- `_get_ip(request)` — Extraer IP del request

### notificaciones/services.py
- `generar_alertas()` — Genera alertas de stock bajo + retraso producción
  - Verifica stock por modelo < `config.stock_minimo_por_modelo`
  - Verifica stock insumo < `stock_minimo`
  - Verifica retrasos > `config.dias_retraso_produccion` días
  - Pre-fetch de notificaciones existentes para evitar duplicados

### fiscal/services/
- `facturacion.py` — Generación de facturas e integración ARCA
- `pdf_factura.py` — Generación PDF de facturas (xhtml2pdf)
- `retenciones.py` — Gestión de retenciones
- `notificaciones_fiscal.py` — Alertas fiscales
- `vencimientos.py` — Tracking de vencimientos
- `conciliacion.py` — Lógica de conciliación

### fiscal/arca/
- `wsaa.py` — Autenticación ARCA (WSAA): `obtener_autorizacion(servicio)`, modelo `TokenWSAA`
- Soporta homologación (testing) vs producción

---

## Management Commands

```bash
python manage.py seed              # Seed data: roles, canales, métodos pago, estados
python manage.py exportar_gsheets  # Exportar producción a Google Sheets
python manage.py generar_alertas   # Generar alertas de stock/retrasos
```

---

## Templates

### Estructura
```
templates/
├── base.html                      → Template base (sidebar, navbar, context processors)
├── includes/
│   └── pagination.html            → Paginación reutilizable
├── registration/
│   └── login.html
├── ventas/
│   ├── dashboard.html, reportes.html, report_comparacion.html
│   ├── pedido_list/form/detail.html, pedidos_produccion.html
│   ├── venta_rapida.html (~364 líneas, matriz de stock)
│   ├── remito.html (etiqueta térmica 100×150mm, ZPL, html2canvas, QR)
│   ├── envio_panel.html, costos_envio.html
│   ├── cliente_list/form.html
│   ├── canal_list/form.html, estado_list/form.html, metodo_pago_list/form.html
│   └── papelera.html, confirm_delete/restore.html, object_history.html
├── produccion/
│   ├── dashboard.html, ajustes.html, pipeline.html
│   ├── taller_list/form/detail/config.html, pago_comprobante.html
│   ├── modelo_list/form.html
│   ├── insumo_list/form/stock.html, movimiento_insumo_form/historial.html
│   ├── unidad_list/form/bulk_form.html
│   ├── deposito_list/form/detail.html, transferir_a/del_deposito.html
│   ├── enviar_a_corte/confeccion.html, tipo_cambio_list/form.html
│   └── gsheets_config.html, papelera.html, confirm_delete/restore.html
├── fiscal/
│   ├── dashboard.html, calendario_fiscal.html, manual.html, configuracion.html
│   ├── comprobantes_venta/compra.html, facturar_pedido/manual.html
│   ├── nota_credito.html, retenciones.html, retencion_crear.html
│   ├── libro_iva.html, sifere.html, importar_retenciones.html
│   ├── alicuotas.html, jurisdicciones.html, factura_pdf.html
├── auditoria/  → auditoria_list.html, auditoria_detail.html
├── notificaciones/  → notificacion_list.html, configuracion.html
└── usuarios/  → user_list/form.html, rol_list/form.html
```

---

## Static & Media

### CSS Build System
- **Input:** `static/css/styles.css` (Tailwind 4 + DaisyUI 5 + PostCSS)
- **Output:** `static/css/output.css` (compilado y minificado)
- **Build:** `npm run build:css` — PostCSS pipeline: Tailwind → DaisyUI → postcss-nested → postcss-simple-vars → cssnano
- **Watch:** `npm run watch:css`

### Archivos Estáticos
```
static/
├── css/styles.css       → Input CSS
├── css/output.css       → CSS compilado (no editar)
├── fontawesome/         → Font Awesome 6 (local)
└── icons/               → Íconos PWA (192px, 512px)
```

### Media (uploads)
```
media/
├── branding/            → Logo y favicon (ConfiguracionSistema)
├── modelos/             → Imágenes de productos (auto-resize 720px)
├── pedidos/             → Imágenes adjuntas a pedidos
└── avatars/             → Avatares de usuarios (WebP, max 720px)
```

---

## Patrones de Arquitectura

### Soft Delete
- `SoftDeleteMixin` en casi todos los modelos
- `objects` → ActiveManager (filtra `is_deleted=False`)
- `all_objects` → Manager completo (incluye eliminados)
- `obj.soft_delete(user)` / `obj.restore(user)`
- `obj.delete()` → soft por defecto, `obj.delete(hard_delete=True)` → físico

### Auditoría
1. Antes de editar: `antes = snapshot(obj)`
2. Guardar cambios
3. `audit_editar(request, obj, antes)` → log con diff `{campo: {old, new}}`
4. IP del usuario trackeada

### Singleton
- **ConfiguracionSistema** (produccion) — Branding, formato precio, datos remito
- **ConfiguracionFiscal** (fiscal) — CUIT, certificados ARCA
- **ConfiguracionAlerta** (notificaciones) — Umbrales de alertas
- Acceso: `.get_solo()` / `.get()` / `.load()`

### Permisos
- Granulares por acción: `'ventas.crear'`, `'produccion.modelos.ver'`
- Almacenados en `Rol.permisos` (JSONField)
- `'__all__'` = acceso completo
- Decorador: `@permiso_required('app.accion')`
- Superusers bypass automático

### Caching
- **Backend:** LocMemCache (in-process, single server)
- **Claves:** `_precio_formato` (60s), `talleres_menu` (60s), `branding_config` (300s), `notif_unread_{uid}` (60s), `nav_badges` (30s)
- Request-level caching en context processors

### Historial
- `django-simple-history` con `history = HistoricalRecords()` en modelos clave
- Manager: `obj.history.all()` para ver cambios

---

## Flujos de Negocio

### Pipeline de Producción
```
PENDIENTE → CORTE → CORTE_LISTO → CONFECCION → STOCK → VENDIDO
PERSONALIZADA → STOCK → VENDIDO
```
- Cada transición valida contra `VALID_TRANSITIONS`
- Timestamps automáticos en cada cambio de estado
- Soporta avance individual y bulk (lote)

### Flujo de Envíos
```
ENVIAR → EN_CAMINO → ENTREGADO
                       ↓
                 DEVOLUCION / CAMBIO
                       ↓
                 ENVIO_KOUX → RECIBIDO_KOUX → CAMBIO_ENVIAR → CAMBIO_EN_CAMINO → CAMBIO_ENTREGADO
                                                                                        ↓
                                                                          (repeat DEVOLUCION/CAMBIO)
```
- FSM con `TRANSICIONES_ENVIO` que mapea estado → estados válidos
- `ENVIO_A_LOGISTICO` sincroniza estado_envio → estado_logistico del pedido

### Venta Rápida
1. Seleccionar canal, estado_logístico, cliente (opcional), método pago
2. Armar items desde matriz de stock (precio calculado por canal/método) + items custom
3. Sistema auto-crea: Pedido + DetallePedidos + marca unidades VENDIDO + MovimientoEnvio
4. Transaction rollback on error

### Remito / Etiqueta Térmica
- Formato: 100mm × 150mm (203 DPI → 812×1200 dots ZPL)
- Genera QR con datos del pedido
- Botón "Copiar a Portapapeles" — html2canvas → PNG → Clipboard API
- Datos footer desde ConfiguracionSistema (remito_titulo, remito_direccion, remito_telefono)

---

## Configuración (settings.py)

### Base de Datos
- **Default:** SQLite3 (`db.sqlite3`)
- **MySQL:** Via env `DB_ENGINE=mysql` (PyMySQL como fallback de mysqlclient)
- Connection pooling: `CONN_MAX_AGE=600`, `CONN_HEALTH_CHECKS=True`

### Seguridad (producción, DEBUG=False)
```python
SECURE_BROWSER_XSS_FILTER = True
SECURE_CONTENT_TYPE_NOSNIFF = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
X_FRAME_OPTIONS = 'DENY'
SECURE_SSL_REDIRECT = True
SECURE_HSTS_SECONDS = 31536000 (con preload y subdomains)
```

### Auth
- `LOGIN_URL = 'login'`
- `LOGIN_REDIRECT_URL = 'ventas:dashboard'`
- `LOGOUT_REDIRECT_URL = 'login'`

### Sessions
- Engine: `cached_db` (en memoria + DB fallback)

### Cache
- Backend: `LocMemCache` (in-memory, single process)
- Timeout: 300s, Max entries: 1000

### Logging
- Console handler. Loggers: root, django, produccion, ventas
- Level: INFO (DEBUG si DEBUG=True)

---

## Dependencias

### Python (requirements.txt)
```
Django==6.0.2
django-simple-history==3.11.0
django-widget-tweaks==1.5.1
Pillow==12.1.1
python-dotenv==1.1.0
whitenoise==6.12.0
openpyxl==3.1.5
xhtml2pdf==0.2.17
qrcode==8.2
PyMySQL==1.1.1
mysqlclient==2.2.7
sqlparse==0.5.5
tzdata==2025.3
asgiref==3.11.1
```

### Node.js (package.json)
```
tailwindcss ^4.1.16
@tailwindcss/postcss ^4.2.0
daisyui ^5.3.10
postcss ^8.5.6
postcss-cli ^11.0.1
postcss-nested ^7.0.2
postcss-simple-vars ^7.0.1
cssnano ^7.1.3 (dev)
```

---

## 🔐 HTTPS / SSL

El proyecto incluye [`run_https.py`](run_https.py) que maneja HTTPS en dos modos automáticamente:

### Modo Local (desarrollo)

Usa certificados **autofirmados** generados por [`generate_ssl_cert.py`](generate_ssl_cert.py). Funciona sin configuración adicional.

```bash
# Iniciar servidor HTTPS (genera certs automáticamente si no existen)
python run_https.py

# O usando los scripts de inicio:
.\start.bat                    # Windows
.\start-server.ps1             # Windows PowerShell
./start.sh                     # Linux/Mac
```

**Para evitar la advertencia de seguridad** en el navegador (una sola vez):

```bash
# Windows (como Administrador) — Chrome/Edge/Brave confiarán automáticamente:
python trust_ca.py

# Firefox — seguir las instrucciones que muestra:
python trust_ca.py --firefox
```

O usar [`mkcert`](https://github.com/FiloSottile/mkcert) que instala su CA automáticamente:
```bash
choco install mkcert           # o: winget install FiloSottile.mkcert
mkcert -install
mkcert -key-file ssl\key.pem -cert-file ssl\fullchain.pem localhost 127.0.0.1
```

### Modo Producción (con dominio real)

Cuando tengas un dominio público, obtené certificados **gratuitos y confiables** con Let's Encrypt:

```bash
# En el servidor (una sola vez, renovación automática):
certbot certonly --standalone -d tudominio.com -d www.tudominio.com
```

Luego configurá en [`.env`](.env):

```env
# Producción
SSL_CERT_FILE=/etc/letsencrypt/live/tudominio.com/fullchain.pem
SSL_KEY_FILE=/etc/letsencrypt/live/tudominio.com/privkey.pem
DJANGO_ALLOWED_HOSTS=tudominio.com,www.tudominio.com
CSRF_TRUSTED_ORIGINS=https://tudominio.com,https://www.tudominio.com
DJANGO_DEBUG=False
```

El mismo [`run_https.py`](run_https.py) detecta las variables y usa los certificados reales automáticamente.

---

## Comandos Útiles

```bash
# Activar venv
source venv/bin/activate.fish      # Fish shell
source venv/bin/activate           # Bash
.\venv\Scripts\activate            # Windows PowerShell

# Servidor
python run_https.py                # HTTPS (recomendado)
.\start.bat                        # Windows - inicio rápido
.\start-server.ps1                 # Windows PowerShell

# Django
python manage.py migrate           # Aplicar migraciones
python manage.py makemigrations    # Crear migraciones
python manage.py createsuperuser   # Crear superusuario
python manage.py seed              # Seed data
python manage.py generar_alertas   # Generar alertas stock/retrasos
python manage.py shell             # Django shell

# CSS
npm run build:css                  # Compilar Tailwind una vez
npm run watch:css                  # Watch mode

# SSL / Certificados
python generate_ssl_cert.py        # Generar certs autofirmados
python trust_ca.py                 # Importar CA en Windows
python trust_ca.py --firefox       # Instrucciones para Firefox

# Seed data (alternativo)
cat seed_data.py | python manage.py shell     # Linux
python manage.py shell < seed_data.py         # Bash

# Backup DB
cp db.sqlite3 db.sqlite3.bak_$(date +%Y%m%d)

# Reset producción
python manage.py shell < reset_db_produccion.py
```

---

## Setup desde Cero

1. Clonar repo
2. `python -m venv venv && source venv/bin/activate`
3. `pip install -r requirements.txt`
4. `npm install`
5. `npm run build:css`
6. `python manage.py migrate`
7. `DJANGO_SUPERUSER_PASSWORD=admin python manage.py createsuperuser --username admin --email admin@koux.com --noinput`
8. `cat seed_data.py | python manage.py shell`
9. `python manage.py generar_alertas`
10. `python run_https.py` → https://localhost:8000

---

## Migración a Otra PC

**Copiar:** Todo el proyecto + `db.sqlite3` + `media/`. **NO copiar:** `venv/`, `node_modules/`, `__pycache__/`.

En destino: Eliminar venv viejo → crear nuevo → `pip install -r requirements.txt` → `npm install` → `npm run build:css` → `python manage.py migrate` → `python run_https.py`.

---

## Notas Importantes

- **DetallePedido** usa hard-delete (no soft-delete) para evitar UNIQUE constraint del OneToOneField con UnidadFisica
- **Formato de precios**: Siempre usar `|pesos` en templates. Configurado en `/produccion/ajustes/`
- **Imágenes**: Modelos se auto-redimensionan a 720px. Avatares se convierten a WebP
- **Branding**: Dinámico via ConfiguracionSistema — logo, favicon, nombre configurables en ajustes
- **CSS classes no compiladas**: Si un color de Tailwind no aparece en el output.css, usar inline `style=""` como fallback
- **Zoom global**: `html { zoom: 1.15; }` en base.html
- **Clipboard API**: Solo soporta `image/png`. JPEG y WebP no son soportados para copiar al portapapeles
