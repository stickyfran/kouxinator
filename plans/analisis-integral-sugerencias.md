# Análisis Integral de Koux Flexible — Sugerencias de Implementación

> **Fecha:** 19/06/2026  
> **Alcance:** Revisión exhaustiva de código, modelos, servicios, integraciones y planes existentes.  
> **Objetivo:** Identificar qué falta implementar, qué bugs corregir, y qué nuevas funcionalidades aportarían mayor valor.

---

## Resumen Ejecutivo

Koux Flexible es un ERP de gestión integral para producción textil con un stack sólido (Django 6.0, Tailwind CSS 4 + DaisyUI 5, MySQL/SQLite, WordPress como proxy para e-commerce). Cubre producción, ventas multicanal, logística, fiscalidad argentina (ARCA), y tiene integraciones con WooCommerce y Mercado Libre vía un plugin WordPress intermediario.

**Fortalezas detectadas:**
- Arquitectura de soft-delete consistente en casi todos los modelos
- Sistema de permisos granular con 55+ permisos atómicos
- Auditoría completa con diff-based tracking
- FSM bien definidas para pipeline de producción y flujo de envíos
- Módulo fiscal muy avanzado: WSAA, WSFE, Libro IVA Digital RG 4597, SIFERE, importadores de retenciones
- Integración Mercado Libre con sincronización bidireccional de estados y reclamos
- PWA instalable con service worker

**Debilidades detectadas:**
- Backend fiscal avanzado pero desconectado de la UI en varios exports/imports
- Bugs conocidos en la integración ML (documentados en plans/)
- Sin tests automatizados
- Sin CI/CD
- Sin logging a archivo (solo consola)
- Caché en memoria (LocMemCache) — no sobrevive reinicios ni escala horizontal
- Sin tareas asíncronas (Celery)

---

## 🔴 Prioridad 1: Bugs Críticos (Corregir Antes de Nuevo Desarrollo)

Estos bugs están documentados en [`plans/mercadolibre-roadmap-bugs.md`](plans/mercadolibre-roadmap-bugs.md) y deben resolverse antes de deployar a producción:

| ID | Archivo | Problema | Severidad |
|----|---------|----------|-----------|
| FIX-1 | [`ventas/management/commands/sync_ml_statuses.py`](ventas/management/commands/sync_ml_statuses.py) | `audit_crear` con 3er argumento inexistente → `TypeError` | 🔴 CRÍTICO |
| FIX-2 | [`wp_plugins/.../koux-flexible-woocommerce-price-sync.php`](wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php) | `dbDelta()` no agrega columna `last_status_change` en upgrades | 🔴 CRÍTICO |
| FIX-3 | [`wp_plugins/.../koux-flexible-woocommerce-price-sync.php`](wp_plugins/koux-flexible-woocommerce-price-sync/koux-flexible-woocommerce-price-sync.php) | `create_ml_claims_table()` anidada dentro de `create_ml_orders_table()` — nunca se ejecuta en upgrades | 🔴 CRÍTICO |
| FIX-4 | [`ventas/external_import_services.py`](ventas/external_import_services.py) | `import_mercadolibre_order` con `allow_partial=True` puede crear Pedido sin items | 🟡 MEDIO |
| FIX-5 | [`ventas/external_import_services.py`](ventas/external_import_services.py) | `PedidoExternoVinculo` se crea aunque no haya items asignados | 🟡 MEDIO |

**WP Plugin adicional:**
| ID | Problema |
|----|----------|
| FIX-WP1 | `ml_sync_orders` solo inserta órdenes nuevas, nunca actualiza `raw_json`/`status` de existentes — los cambios de status en ML no se reflejan |
| FIX-WP2 | `rest_ml_orders_list` no incluye `raw_json` en la respuesta, forzando doble HTTP request desde Django |
| FIX-WP3 | Claims solo se fetchean para órdenes nuevas, no para existentes |

---

## 🟠 Prioridad 2: Conectar Backend Fiscal con UI (Ya Programado, Sin Vista/Botón)

El backend fiscal está **muy avanzado** pero varios exports/imports no tienen conexión con la interfaz de usuario:

### 2.1 Exportación Libro IVA Digital RG 4597

**Backend:** [`fiscal/exports/libro_iva.py`](fiscal/exports/libro_iva.py) — completamente implementado:
- `generar_libro_iva_ventas(periodo)` → TXT comprobantes + alícuotas
- `generar_libro_iva_compras(periodo)` → TXT comprobantes + alícuotas
- `generar_libro_iva_zip(periodo)` → ZIP con 4 archivos
- `preview_libro_iva(periodo)` → Estadísticas pre-exportación

**Falta:**
- Botón "Exportar Libro IVA" en [`fiscal/views.py`](fiscal/views.py) con selector de período (mes/año)
- Vista de preview con estadísticas (débito/crédito/saldo IVA)
- Endpoint de descarga del ZIP

### 2.2 Exportación SIFERE

**Backend:** [`fiscal/exports/sifere.py`](fiscal/exports/sifere.py) — completamente implementado:
- `generar_sifere(periodo)` → archivo de importación para SIFERE Web
- `calcular_prorrateo_iibb(periodo)` → desglose por jurisdicción

**Falta:**
- Botón "Exportar SIFERE" con selector de período
- Vista de prorrateo con breakdown por jurisdicción (CABA vs GBA)
- Endpoint de descarga

### 2.3 Importación Masiva de Retenciones

**Backend:** [`fiscal/importers/mis_retenciones.py`](fiscal/importers/mis_retenciones.py) y [`fiscal/importers/sircreb.py`](fiscal/importers/sircreb.py) — completamente implementados:
- Parseo flexible de CSV con detección de encoding, separador y headers
- Mapeo inteligente de columnas ARCA → modelo `RetencionSufrida`
- Deduplicación automática

**Falta:**
- Vista de upload con drag & drop en el dashboard fiscal
- Feedback visual post-importación (nuevas, duplicadas, errores)
- Botón en cada sección (Mis Retenciones / SIRCREB)

### 2.4 Conciliación Bancaria

**Backend:** [`fiscal/services/conciliacion.py`](fiscal/services/conciliacion.py) — completamente implementado:
- `conciliar_retenciones(periodo)` — match por CUIT + fecha ±15 días + monto
- `marcar_aplicadas_ddjj(periodo)` — marcar como aplicadas en DDJJ
- `resumen_conciliacion()` — estadísticas generales

**Falta:**
- Vista de conciliación con tabla de pendientes
- Botón "Conciliar ahora" con selector de período
- Tabla de retenciones sin comprobante asociado (pendientes de match)

---

## 🟡 Prioridad 3: Features Planeadas No Implementadas

Del [`ROADMAP_RESTANTE.md`](ROADMAP_RESTANTE.md) y otros planes:

### 3.1 Infraestructura
- **Cron jobs:** Programar `pull_ml_orders`, `sync_ml_statuses`, `sync_ml_claims` cada 30 min y `backup_db.py` diario
- **DEBUG=False en producción:** Verificar `.env` en Hostinger
- **Migraciones pendientes:** Aplicar en Hostinger (`produccion/0014+`, `ventas/0018+`, `notificaciones/0002+`, `auditoria/0002+`, `fiscal/*`)

### 3.2 Fiscal
- **Certificado ARCA producción:** Reemplazar cert/key de homologación por producción real
- **Importación masiva comprobantes de compra:** CSV/Excel de proveedores (backend no existe aún)

### 3.3 CRM y Clientes
- **CRM básico:** Historial de compras por cliente, datos de facturación, cuenta corriente
- **Cuenta corriente:** Saldos, pagos parciales, estado de cuenta (requiere migración de `monto_sena` legacy a `PagoPedido`)
- **Mail automático al facturar:** Enviar PDF de factura por email al cliente

### 3.4 UX y Frontend ✅
- ~~**Optimizar mobile:** Revisar tablas y formularios en pantallas < 640px~~ → **Hecho.** CSS utilities `touch-target`, `only-mobile`, `only-desktop`. Card view mobile en `produccion/unidad_list.html`
- ~~**Dashboard unificado:** Landing page con KPIs de producción + ventas + fiscal~~ → **Cancelado.** Se mantiene la landing actual en `ventas:dashboard`
- ~~**Notificaciones push PWA:** Requiere VAPID keys + subscription endpoint~~ → **Hecho.** `PushSubscription` model, `push_service.py`, endpoints subscribe/unsubscribe, service worker con eventos push/notificationclick, VAPID settings y context processor

### 3.5 Producción
- **Costo real por unidad:** Vincular `MovimientoInsumo` con `UnidadFisica` para costo exacto (actualmente el costo es solo corte + confección, sin insumos reales)
- **Órdenes de producción:** Agrupar unidades en lotes con control de insumos requeridos vs disponibles
- **Alertas de reposición automática:** Email/notificación cuando stock de insumo baja del mínimo

### 3.6 DevOps y Calidad
- **Tests unitarios:** Especialmente para el módulo fiscal (validaciones CUIT, cálculos IVA, formatos TXT)
- **CI/CD:** GitHub Actions → test → deploy a Hostinger
- **Logging a archivo:** Rotación de logs con `RotatingFileHandler`
- **Health check endpoint:** `GET /health/` para monitoreo externo

### 3.7 Mercado Libre — Features pendientes
- **Webhooks ML:** Recibir notificaciones en tiempo real (el WP plugin ya tiene el endpoint `/ml/webhooks`)
- **Actualizar tracking en ML:** Push del número de seguimiento a ML cuando se despacha
- **Shipping data completo:** Obtener dirección desde `/shipments/{id}` al importar
- **UX de pending items:** Tablero de revisión, botón "Reintentar importación", badge de pendientes

### 3.8 Correo Argentino
- **FAB de refresh masivo:** Botón flotante en `pedido_detail` para refrescar todos los trackings (plan completo en [`plans/correo-argentino-fab.md`](plans/correo-argentino-fab.md))

---

## 🟢 Prioridad 4: Nuevas Funcionalidades (Alto Valor)

Funcionalidades no documentadas en planes existentes que sugiero implementar:

### 4.1 🧠 OCR de Facturas de Proveedores con IA

**Contexto:** El modelo [`CostoFijo`](produccion/models.py:1415) ya tiene campos preparados:
- `factura` (FileField para PDF/imagen)
- `ai_procesado` (BooleanField)
- `ai_resultado_json` (TextField)
- `ultima_actualizacion_ia` (DateTimeField)

**Propuesta:** Implementar el pipeline de procesamiento:
1. Upload de PDF/imagen de factura
2. Envío a DeepSeek/Vision API para extraer: proveedor, monto, fecha, IVA, tipo
3. Auto-completar `CostoFijo` o `ComprobanteCompra` con los datos extraídos
4. Guardar resultado crudo en `ai_resultado_json` para auditoría

**Impacto:** Reducción masiva de carga manual de facturas. Argentina tiene facturas electrónicas estandarizadas (PDF con QR de ARCA), lo que hace el OCR altamente fiable.

### 4.2 📊 Dashboard Unificado con KPIs en Tiempo Real

**Propuesta:** Una sola vista `/dashboard/` que consolide:
- **Producción:** Unidades en cada estado del pipeline, stock total, costo de stock
- **Ventas:** Ingresos del mes, pedidos pendientes, comparación vs mes anterior
- **Fiscal:** Posición IVA (débito - crédito), IIBB por jurisdicción, próximos vencimientos
- **Integraciones:** Órdenes ML/Woo pendientes de importar, reclamos abiertos
- Gráficos Chart.js con datos agregados

**Tecnología:** HTMX para carga lazy de cada sección (evita bloquear el dashboard si un módulo falla).

### 4.3 🏷️ Código de Barras / QR por Unidad Física

**Propuesta:** Cada `UnidadFisica` recibe un código único (QR o Code128) al entrar a STOCK:
- Etiqueta imprimible desde el pipeline
- Escaneo rápido para venta rápida (en vez de buscar en matriz)
- Trazabilidad completa: scan → ver historial de producción
- Inventario móvil: escanear para transferir entre depósitos

### 4.4 📦 Múltiples Imágenes por Modelo

**Contexto:** [`Modelo`](produccion/models.py:565) solo tiene `imagen` (principal) e `imagen_produccion` (instrucciones). Para e-commerce se necesitan múltiples ángulos.

**Propuesta:**
- Nuevo modelo `ImagenModelo` con FK a Modelo + ImageField + orden
- Sincronizar galería con WooCommerce vía el plugin WP
- Vista de galería en el catálogo interno

### 4.5 💰 Cálculo Automático de Precios Basado en Costos + Margen

**Propuesta:** Configurar márgenes por canal de venta:
- `Modelo.costo_total` → precio sugerido = costo × (1 + margen%)
- Al actualizar costos de insumos, sugerir actualización de `precio_lista`
- Vista de modelos con banderas: "precio desactualizado" (costo subió >5% desde último ajuste)

### 4.6 📱 App PWA Más Completa

**Lo que ya existe:** manifest.json, service worker, instalable.

**Propuesta de mejora:**
- **Offline-first:** Cachear datos críticos (stock, pedidos recientes) para consulta sin conexión
- **Background sync:** Sincronizar ventas rápidas hechas offline cuando vuelve la conexión
- **Push notifications:** Alertas de stock bajo, pedidos nuevos de ML/Woo, vencimientos fiscales
- **Atajo "Venta Rápida"** en la home screen del móvil

### 4.7 🔄 Sincronización Bidireccional de Stock con WooCommerce

**Actual:** Solo se sincronizan precios (push).

**Propuesta:** Sincronizar `stock_quantity`:
- Cada vez que una `UnidadFisica` cambia a STOCK o VENDIDO → recalcular stock del Modelo → push a WooCommerce
- Usar el mismo canal HMAC (`woocommerce_push.py`)
- Extender el endpoint del WP plugin para aceptar `stock_quantity`

### 4.8 📧 Sistema de Email Transaccional

**Propuesta:**
- Templates HTML para: confirmación de pedido, cambio de estado, factura emitida, envío despachado
- Integración con el sistema de notificaciones existente: notificación interna + email opcional
- Usar `django.core.mail` con backend SMTP (configurable desde `ConfiguracionSistema`)

### 4.9 🔍 Búsqueda Global Mejorada

**Actual:** Búsqueda básica en header.

**Propuesta:**
- Buscar por: nombre de cliente, número de pedido, SKU, nombre de modelo, CUIT
- Resultados agrupados por tipo (pedidos, clientes, modelos, facturas)
- Índice de búsqueda con `django.contrib.postgres.search` (si se migra a PostgreSQL) o con consultas OR simples

### 4.10 📐 Lotes de Producción (Batch Production)

**Propuesta:** Agrupar `UnidadFisica` en lotes:
- Modelo `LoteProduccion`: nombre, fecha_creación, estado (ABIERTO/CERRADO), notas
- Relación M2M con `UnidadFisica`
- Avance masivo: mover todo el lote a CORTE/CONFECCIÓN de una vez
- Vista de lote con progreso (X de Y unidades en cada estado)
- Cálculo de insumos requeridos para el lote completo

---

## 🔵 Prioridad 5: Mejoras Técnicas y DevOps

### 5.1 🧪 Tests Automatizados

**Situación actual:** Cero tests.

**Plan sugerido:**
1. **Fiscal (prioridad máxima):** Tests de formato TXT Libro IVA y SIFERE con fixtures de ejemplo, validación byte a byte contra especificaciones ARCA
2. **Producción:** Tests de la FSM de pipeline (`VALID_TRANSITIONS`, `avanzar_estado`)
3. **Ventas:** Tests de FSM de envíos, cálculo de precios por canal/método
4. **Integraciones:** Mock de respuestas WP plugin para tests de importación

Usar `pytest-django` con `unittest.mock` para APIs externas.

### 5.2 🚀 CI/CD con GitHub Actions

```yaml
name: CI
on: [push, pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: '3.14' }
      - run: pip install -r requirements.txt
      - run: python manage.py test --verbosity=2
  deploy:
    needs: test
    if: github.ref == 'refs/heads/main'
    # SCP/SFTP a Hostinger o git pull en servidor
```

### 5.3 📝 Logging a Archivo con Rotación

Agregar a [`koux_flexible/settings.py`](koux_flexible/settings.py:283):
```python
'handlers': {
    'console': { ... },
    'file': {
        'class': 'logging.handlers.RotatingFileHandler',
        'filename': BASE_DIR / 'logs' / 'koux_flexible.log',
        'maxBytes': 10 * 1024 * 1024,  # 10 MB
        'backupCount': 10,
        'formatter': 'verbose',
    },
},
```

### 5.4 🔄 Tareas Asíncronas con Celery

**Necesidad detectada:**
- Consultas a ARCA (WSFE) que pueden tardar 5-10 segundos → no deberían bloquear el request HTTP
- Generación de PDF de facturas
- Importación masiva de órdenes ML/WooCommerce
- Envío de emails
- Consultas a Correo Argentino

**Stack sugerido:** Celery + Redis (en vez de LocMemCache actual)

### 5.5 🐳 Docker para Desarrollo

**Propuesta:** `docker-compose.yml` con:
- Django (dev server con reload)
- MySQL 8.0
- Redis (para futuro Celery/caché)
- WordPress (para probar integraciones localmente)

Esto eliminaría la fricción de "en mi PC funciona" y facilitaría onboarding de nuevos desarrolladores.

### 5.6 🏥 Health Check Endpoint

```python
# En koux_flexible/urls.py
path('health/', lambda r: JsonResponse({
    'status': 'ok',
    'db': check_database(),
    'cache': check_cache(),
    'timestamp': timezone.now().isoformat(),
})),
```

---

## 📊 Diagrama de Prioridades

```mermaid
flowchart TD
    subgraph P1["🔴 Prioridad 1: Bugs"]
        B1["5 bugs críticos ML + 3 bugs WP"]
    end

    subgraph P2["🟠 Prioridad 2: Conectar Backend↔UI"]
        B2A["Libro IVA Digital TXT"]
        B2B["SIFERE export"]
        B2C["Upload retenciones CSV"]
        B2D["Conciliación UI"]
    end

    subgraph P3["🟡 Prioridad 3: Features Planeadas"]
        B3A["Cron jobs + deploy prod"]
        B3B["CRM clientes + cta cte"]
        B3C["Dashboard unificado"]
        B3D["Costo real + órdenes prod"]
        B3E["Tests + CI/CD + logging"]
    end

    subgraph P4["🟢 Prioridad 4: Nuevas Features"]
        B4A["OCR facturas con IA"]
        B4B["QR/barcode por unidad"]
        B4C["Precios por costo+margen"]
        B4D["Stock sync bidireccional"]
        B4E["Email transaccional"]
        B4F["Lotes de producción"]
        B4G["PWA offline + push"]
    end

    subgraph P5["🔵 Prioridad 5: DevOps"]
        B5A["Docker dev env"]
        B5B["Celery + Redis"]
        B5C["Health checks"]
    end

    P1 --> P2 --> P3 --> P4 --> P5
```

---

## 📋 Orden de Ejecución Sugerido (Próximos 30 Días)

| Día | Tarea | Tipo |
|-----|-------|------|
| 1-2 | **FIX-1 a FIX-5:** Corregir bugs críticos ML + WP plugin | 🔴 Bug |
| 3 | **FIX-WP1 a FIX-WP3:** Corregir bugs de sincronización WP | 🔴 Bug |
| 4-5 | **2.1:** Conectar Libro IVA Digital (vista + botón + descarga ZIP) | 🟠 UI |
| 6-7 | **2.2:** Conectar SIFERE (vista + botón + prorrateo) | 🟠 UI |
| 8 | **2.3:** Vista upload Mis Retenciones / SIRCREB | 🟠 UI |
| 9 | **2.4:** Vista conciliación bancaria | 🟠 UI |
| 10-11 | **3.1:** Configurar DEBUG=False, cron jobs, aplicar migraciones | 🟡 Infra |
| 12-14 | **3.7:** Features ML pendientes (webhooks, tracking push, UX pending items) | 🟡 ML |
| 15-16 | **3.8:** FAB Correo Argentino (plan ya detallado) | 🟡 UX |
| 17-19 | **4.1:** OCR facturas con IA (MVP: solo CostoFijo) | 🟢 Feature |
| 20-22 | **4.3:** QR/barcode por unidad + vista escaneo | 🟢 Feature |
| 23-25 | **4.5:** Cálculo automático de precios por costo+margen | 🟢 Feature |
| 26-28 | **5.1 + 5.2:** Tests automatizados (fiscal primero) + CI/CD básico | 🔵 DevOps |
| 29-30 | **5.3 + 5.6:** Logging a archivo + health check | 🔵 DevOps |

---

## 🎯 Quick Wins (Menos de 2 Horas Cada Uno)

Estas tareas se pueden intercalar entre features grandes para mantener el impulso:

1. **Agregar `choices` a `MLOrderClaim.status`** para que `get_status_display` funcione → 10 min
2. **Crear `makefile` o `justfile`** con comandos frecuentes → 20 min
3. **Agregar `.pre-commit-config.yaml`** con black, isort, ruff → 30 min
4. **Internacionalizar mensajes de error** con `gettext` → 1h
5. **Agregar `select_related` / `prefetch_related`** en vistas que hacen N+1 queries → 1h
6. **Agregar índices de DB faltantes** en campos frecuentemente filtrados → 30 min
7. **Crear `pyproject.toml`** con configuración de herramientas → 15 min

---

*Documento generado a partir del análisis exhaustivo del código fuente (19/06/2026).*
