# ROADMAP RESTANTE — Koux Flexible

> Actualizado tras la sesión que completó 1.2, 1.3, 2.2–2.5, 4.3, 5.1 y 5.2.

---

## Completado en esta sesión

| Item | Descripción | Estado |
|------|-------------|--------|
| 1.2 | **Seguridad**: SECRET_KEY a .env, sin fallback hardcodeado | ✅ |
| 1.3 | **Backup**: `backup_db.py` (MySQL/SQLite, gzip, rotación 7 días) | ✅ |
| 2.2 | **PDF Facturas**: Generación PDF con QR ARCA (RG 4291), xhtml2pdf | ✅ |
| 2.3 | **Notas de Crédito**: Emisión total/parcial, `emitir_nota_credito()` | ✅ |
| 2.4 | **CRUD Comprobantes Compra**: Editar/eliminar compras y retenciones | ✅ |
| 2.5 | **Calendario Fiscal**: Vista calendario con vencimientos agrupados por mes | ✅ |
| 4.3 | **PWA**: manifest.json, service worker, iconos, meta tags en base.html | ✅ |
| 5.1 | **Stock de Insumos**: Modelo `MovimientoInsumo`, ENTRADA/SALIDA, `stock_minimo`, alertas en notificaciones | ✅ |
| 5.2 | **Reportes Excel**: Export .xlsx con openpyxl (Rentabilidad, Canales, Stock) | ✅ |

---

## Pendiente

### Fase 1 — Infraestructura

| # | Tarea | Prioridad | Notas |
|---|-------|-----------|-------|
| 1.1 | **Aplicar migraciones pendientes en Hostinger** | Alta | `produccion/0014`, `0015`, `ventas/0018`, `notificaciones/0002`, `auditoria/0002`, `fiscal/*` |
| 1.4 | **Backup automático (cron/task scheduler)** | Media | Programar `backup_db.py` como tarea recurrente diaria |
| 1.5 | **Configurar DEBUG=False en producción** | Alta | Verificar que .env de Hostinger tenga `DJANGO_DEBUG=False` |

### Fase 2 — Fiscal

| # | Tarea | Prioridad | Notas |
|---|-------|-----------|-------|
| 2.1 | **Certificado ARCA real** | Alta | Reemplazar cert/key de homologación por producción en `fiscal/arca/` |
| 2.6 | **Conciliación bancaria** | Media | Ya existe `fiscal/services/conciliacion.py` — completar UI |
| 2.7 | **Importación masiva de comprobantes de compra** (CSV/Excel) | Media | Desde archivos de proveedores |
| 2.8 | **Exportación Libro IVA Digital RG 4597** | Alta | Ya existe `fiscal/exports/libro_iva.py` — conectar con vista + botón |
| 2.9 | **Exportación SIFERE** | Alta | Ya existe `fiscal/exports/sifere.py` — conectar con vista + botón |
| 2.10 | **Importación Mis Retenciones** | Media | Ya existe `fiscal/importers/mis_retenciones.py` — vista upload |
| 2.11 | **Importación SIRCREB** | Media | Ya existe `fiscal/importers/sircreb.py` — vista upload |

### Fase 3 — Ventas y Clientes

| # | Tarea | Prioridad | Notas |
|---|-------|-----------|-------|
| 3.1 | **Módulo de Clientes (CRM básico)** | Media | Historial de compras por cliente, datos de facturación, cuenta corriente |
| 3.2 | **Cuenta corriente de clientes** | Baja | Saldos, pagos parciales, estado de cuenta |
| 3.3 | **Mail automático al facturar** | Baja | Enviar PDF de factura por mail al cliente |

### Fase 4 — UX y Frontend

| # | Tarea | Prioridad | Notas |
|---|-------|-----------|-------|
| 4.1 | **Tema oscuro (dark mode)** | Baja | Toggle en preferencias de usuario, persistir en localStorage |
| 4.2 | **Optimizar mobile** | Media | Revisar tablas y formularios en pantallas < 640px |
| 4.4 | **Notificaciones push (PWA)** | Baja | Requiere VAPID keys + subscription endpoint |
| 4.5 | **Dashboard unificado** | Media | Landing page con KPIs de todas las apps (producción, ventas, fiscal) |

### Fase 5 — Producción

| # | Tarea | Prioridad | Notas |
|---|-------|-----------|-------|
| 5.3 | **Costo real por unidad** | Media | Vincular movimientos de insumos con unidades producidas para costo exacto |
| 5.4 | **Orden de producción** | Baja | Agrupar unidades en lotes con control de insumos requeridos vs disponibles |
| 5.5 | **Alertas de reposición automática** | Media | Email/notificación cuando stock de insumo baja del mínimo |

### Fase 6 — Devops y Calidad

| # | Tarea | Prioridad | Notas |
|---|-------|-----------|-------|
| 6.1 | **Tests unitarios para fiscal** | Alta | Validaciones de CUIT, cálculos IVA, notas de crédito |
| 6.2 | **CI/CD básico** | Baja | GitHub Actions: test → deploy a Hostinger |
| 6.3 | **Logging centralizado** | Media | Configurar Django logging a archivo rotativo |
| 6.4 | **Monitoreo uptime** | Baja | Health check endpoint + cron externo |

---

## Orden sugerido de próximos pasos

1. **1.1 + 1.5** — Aplicar migraciones en Hostinger y asegurar DEBUG=False
2. **2.1** — Obtener certificado ARCA de producción para facturación real
3. **2.8 + 2.9** — Conectar exportaciones Libro IVA y SIFERE ya programadas
4. **6.1** — Tests para fiscal (validar todo lo nuevo)
5. **2.6** — Completar UI de conciliación
6. **3.1** — CRM básico de clientes
7. **4.5** — Dashboard unificado
