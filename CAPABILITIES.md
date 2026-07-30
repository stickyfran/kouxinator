# 🧵 Koux Flexible — Capacidades del Sistema

**Sistema integral de gestión para producción textil, ventas multicanal, logística, finanzas y fiscalidad argentina.**

---

## 📐 Arquitectura General

| Capa | Tecnología |
|------|-----------|
| Backend | Django 6.0 + Python 3.14 |
| Frontend | Tailwind CSS v4 + DaisyUI 5 + Chart.js 4 + Font Awesome 6 |
| Base de datos | PostgreSQL (SQLite en desarrollo) |
| PWA | Service Worker + Manifest dinámico, instalable en móvil/desktop |
| APIs externas | WooCommerce REST API, Mercado Libre API (OAuth2), ARCA (facturación electrónica), Correo Argentino (seguimiento) |
| Exportación | CSV, Excel, Google Sheets |
| Soft Delete | django-simple-history en todos los modelos principales |

---

## 👥 1. Gestión de Usuarios y Roles

### Roles predeterminados
| Rol | Alcance |
|-----|---------|
| **Admin** | Acceso total al sistema |
| **Operario** | Producción: modelos, talleres, insumos, unidades, pipeline, depósitos |
| **Vendedor** | Ventas, clientes, canales, envíos, facturación, reportes |

### Sistema de permisos granular
- 55+ permisos atómicos agrupados en 15 categorías
- Cada rol tiene una lista blanca de permisos asignables
- Los roles pueden crearse/editarse/eliminarse desde la UI
- Cada usuario tiene avatar, perfil, estado activo/inactivo
- Tema claro/oscuro persistente por usuario (`localStorage`)
- Sidebar colapsable (icon-only) con toggle y persistencia

---

## 👕 2. Producción — Núcleo Textil

### Modelos
- CRUD completo de modelos de ropa (nombre, color, talle, género, precio lista, costo estándar)
- Agrupación por nombre+color con variantes de talle
- Imágenes por modelo, push a WooCommerce
- Categorías de precio para ventas masivas
- Vista de unidades por modelo con filtros (disponibles, depósito, producción, vendidas, papelera)
- Quick-add de stock (+/-) desde la grilla de talles

### Unidades Físicas (UnidadFisica)
- **Ciclo de vida completo por estado:**
  ```
  PENDIENTE → CORTE → CORTE_LISTO → CONFECCIÓN → STOCK → VENDIDO
                    ↕                               ↕ (depósito/local)
              PERSONALIZADA
  ```
- Cada unidad trackea: taller de corte, costo real corte, taller confección, costo real confección, depósito asignado, pedido asociado, notas de producción, pagos a talleres
- **Pipeline Kanban** visual con columnas por estado y talleres
- Avance individual o en lote entre estados
- Creación individual, por lote, o desde quick-stock
- Historial completo: timeline visual + django-simple-history + pedidos asociados
- Soft delete con papelera y restauración
- Exportación CSV

### Talleres
- CRUD de talleres (Corte, Confección, o Ambos)
- Vista detallada con unidades en proceso, pagos pendientes, remitos
- Registro de pagos a talleres (parciales/totales) con comprobantes
- Remitos de entrega a talleres
- Impresión de etiquetas de corte (tamaño personalizado)
- Exportación CSV

### Insumos
- CRUD de insumos (telas, hilos, botones, etc.)
- Moneda ARS/USD con tipo de cambio
- Asignación de insumos a modelos (ModeloInsumo) con cantidad
- Stock de insumos con movimientos (entradas/salidas)
- Historial de movimientos por insumo
- Proveedores con compras, pagos y comprobantes

### Depósitos
- CRUD de depósitos externos
- Transferencia de unidades a/desde depósitos
- Venta directa desde depósito
- Filtro "stock local" vs "todas las ubicaciones"

### Pipeline de Producción
- Vista kanban con columnas: Pendientes, En Corte (por taller), Corte Listo, En Confección (por taller), Stock
- Envío masivo a corte / confección con selección de taller
- Avance individual con un click desde el pipeline
- Reversión de estados con registro de auditoría

### Costos Fijos
- Registro de costos fijos mensuales (alquiler, servicios, etc.)
- Fetch automático vía API/AI (placeholder para integraciones)
- Impacto en reportes de rentabilidad

---

## 🛒 3. Ventas

### Pedidos
- CRUD completo con canal de venta, estado logístico, cliente, método de pago
- Ventas mayoristas y minoristas con precios diferenciados
- Venta rápida: crear pedido + asignar stock en un solo paso
- Cálculo automático de precios por esquema de canal
- Detalle de pedido con timeline de estados
- Imágenes del pedido (upload múltiple)
- Remitos mayoristas (factura proforma para clientes mayoristas)
- Pagos de pedido (parciales/totales) con método y moneda
- Soft delete y papelera

### Canales de Venta
- CRUD de canales (Web, Instagram, WhatsApp, Local, etc.) con color e ícono
- Esquemas de precio por canal (porcentaje de aumento sobre precio lista)
- Estados de pedido configurables con color e ícono (customizables)

### Clientes
- CRUD de clientes con datos de contacto, dirección, depósito asignado
- Clasificación mayorista/minorista
- Historial de pedidos por cliente
- Exportación CSV

### Envíos
- Panel de envíos con estados (Pendiente, En Tránsito, Entregado)
- Costos de envío configurables por tramo (localidad)
- Integración con Correo Argentino (número de seguimiento + refresh automático)
- Avance manual de estado de envío

### Integraciones E-commerce
- **WooCommerce**: importación de pedidos, prefill en venta rápida
- **Mercado Libre**: OAuth2, sincronización de pedidos, prefill
- **Push a WooCommerce**: publicación de modelos con precio y stock

### Métodos de Pago
- CRUD de métodos de pago (Efectivo, Transferencia, MercadoPago, etc.)
- Asignación a nivel pedido

---

## 📊 4. Reportes y Analítica

### Reporte Anual Interactivo
- Gráfico principal Chart.js con:
  - Series semanales (bloques de 7 días) para todo el año
  - 3 categorías alternables: **Financiero**, **Logística**, **Producción**
  - Sub-series toggleables (padres/hijos) con badges de color
  - Doble eje Y: monetario (izquierda) + unidades (derecha)
  - Toggle ARS ↔ USD con tipo de cambio
  - **Data labels**: solo valores máximos por mes (resto en tooltip)
  - **Eje X**: etiquetas por mes con totales de categoría + colores por dataset
  - Bandas de fondo alternadas por mes con etiquetas enormes
  - Líneas verticales de inicio de mes + líneas semanales punteadas
  - **Clip + overflow prevenido** con `grace: 8%` en eje Y
  - Click en el gráfico → drill-down al detalle del mes

### Métricas Anuales
- KPI cards: Ingresos Totales, Costos Totales (Insumos + Corte + Confección), Ganancia, Stock/Vendidas
- Valor de venta y costo del stock actual
- Totales por serie: Ventas totales, Minorista, Mayorista, Ganancias, Cortes, Confecciones, Stock local, Devoluciones, Cambios

### Rentabilidad por Modelo
- Tabla con ingreso, costos desglosados (insumos, corte, confección), ganancia y margen %
- Badges de margen (verde ≥40%, amarillo ≥20%, rojo <20%)

### Ventas por Canal
- Resumen con total de pedidos y monto por canal

### Rendimiento de Talleres
- Tabla con cortes realizados, costo, confecciones y costo por taller

### Reportes Mensuales (ventas/reportes/)
- Filtro por año, mes y tipo de cliente
- Métricas de ventas, ganancias, producción, devoluciones y cambios

### Comparación de Años
- Vista side-by-side de métricas entre dos años

### Exportación
- CSV y Excel de todos los datos de reportes

---

## 🧾 5. Módulo Fiscal (ARCA/AFIP)

### Facturación Electrónica
- Facturación de pedidos individuales desde la UI
- Facturación manual (sin pedido asociado)
- Notas de crédito vinculadas a comprobantes
- Descarga de PDF de facturas
- Test de conexión con ARCA

### Comprobantes de Compra
- Registro manual de comprobantes de compra
- CRUD completo

### Retenciones
- Registro de retenciones sufridas (IVA, Ganancias, IIBB)
- Importación masiva de retenciones
- Conciliación automática contra comprobantes
- Marcado de retenciones aplicadas

### Libro IVA Digital
- Vista del libro IVA con comprobantes de venta y compra

### SIFERE / Convenio Multilateral
- Preparación de datos para SIFERE (régimen de recaudación)

### Catálogos Fiscales
- Alícuotas de IVA
- Jurisdicciones para IIBB

---

## 🔍 6. Auditoría

- Registro automático de toda creación, edición y eliminación
- `snapshot()` del estado anterior en cada cambio
- Filtro por modelo, acción, usuario y fecha
- Vista detallada de cada registro de auditoría
- Exportación CSV del log completo
- django-simple-history en los modelos principales (historial de cambios con diff)

---

## 🔔 7. Notificaciones y Alertas

- Sistema de alertas configurables por umbrales
- Generación manual desde UI o vía comando `manage.py generar_alertas`
- Campana de notificaciones en sidebar con badge de cantidad
- Panel de notificaciones con lista, marcado individual/global como leída
- Alertas para: stock bajo, pagos pendientes, unidades atrasadas en producción

---

## ⚙️ 8. Configuración y Ajustes

### Ajustes del Sistema
- Tipo de cambio ARS/USD (histórico, CRUD)
- Nombre de la app y favicon personalizado
- Edición masiva de precios de modelos
- Edición masiva de costos de modelos
- Categorías de precio para ventas masivas
- Push masivo a WooCommerce

### Google Sheets
- Configuración de credenciales
- Exportación automática de datos de producción

### Papelera y Restauración
- Soft delete en modelos, unidades, pedidos
- Vista de papelera con restore individual
- Historial de cambios por objeto (django-simple-history)

---

## 🧩 9. Características Técnicas

| Feature | Detalle |
|---------|---------|
| PWA | Instalable, offline-ready, manifest dinámico con favicon custom |
| Tema oscuro | Sistema de tokens CSS cohesivo Linear/Vercel-style |
| Sidebar | Colapsable a icon-only con persistencia localStorage |
| Responsive | Mobile-first con breakpoints sm/md/lg/xl |
| Búsqueda global | Floating search en header con parámetros de filtro |
| PrecioFormatter | Formateo ARS con separador de miles en inputs |
| Transiciones | Animaciones CSS + cubic-bezier en sidebar, tema, botones |
| Data labels | Coloreados por dataset individual vía plugin custom |
| CSRF | Protección en todos los formularios y AJAX |
| Transacciones | `select_for_update()` + `transaction.atomic()` en operaciones críticas |
| Paginación | En listas de unidades, pedidos, clientes, etc. |

---

## 📦 10. Resumen de Módulos

| Módulo | URL Base | Funcionalidad Principal |
|--------|----------|------------------------|
| **Ventas** | `/ventas/` | Pedidos, clientes, canales, envíos, venta rápida, importaciones |
| **Producción** | `/produccion/` | Modelos, talleres, unidades, insumos, depósitos, pipeline |
| **Reportes** | `/reportes/` | Dashboard anual, rentabilidad, comparación, exportación |
| **Fiscal** | `/fiscal/` | Facturación ARCA, libro IVA, SIFERE, retenciones |
| **Auditoría** | `/auditoria/` | Log de cambios, exportación |
| **Notificaciones** | `/notificaciones/` | Alertas, umbrales, campana |
| **Usuarios** | `/usuarios/` | CRUD usuarios, roles, perfiles, permisos |

---

*Documento generado automáticamente a partir del análisis del código fuente. Versión: Mayo 2026.*
