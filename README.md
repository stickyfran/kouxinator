# 🚀 KOUX FLEXIBLE

Sistema de gestión de producción, ventas y facturación para una empresa de camperas.

**Stack:** Django 6.0.2 · Python 3.14 · SQLite3 (MySQL-ready) · Tailwind CSS 4 + DaisyUI 5 · PostCSS · Node.js  
**Idioma:** Español argentino (`es-ar`) · Zona horaria: `America/Argentina/Buenos_Aires`  
**Login:** `admin` / `admin` · URL: [https://localhost:8000](https://localhost:8000)

---

## 📋 Tabla de Contenidos

- [Instalación desde Cero (Windows)](#-instalación-desde-cero-windows)
- [Instalación desde Cero (Linux)](#-instalación-desde-cero-linux)
- [Migración a Otra PC](#-migración-a-otra-pc)
- [Primer Inicio](#-primer-inicio)
- [Uso Diario](#-uso-diario)
- [Tareas Programadas (Cron Jobs)](#-tareas-programadas-cron-jobs)
- [Referencia del Proyecto](#-referencia-del-proyecto)

---

## 🪟 Instalación desde Cero (Windows)

### Requisitos previos

| Herramienta | Versión mínima | Dónde descargar |
|-------------|---------------|-----------------|
| **Python** | 3.11+ | [python.org](https://www.python.org/downloads/) — ✅ marcar "Add Python to PATH" |
| **Node.js** | 18+ | [nodejs.org](https://nodejs.org/) |
| **Git** (opcional) | Cualquiera | [git-scm.com](https://git-scm.com/) |

Verificar instalación:
```powershell
python --version
node --version
npm --version
```

### 1. Obtener el proyecto

```powershell
# Opción A: Clonar con Git
git clone https://github.com/stickyfran/kouxinator.git
cd koux_flexible

# Opción B: Carpeta copiada de otra PC
# (seguir la sección "Migración a Otra PC" abajo)
```

### 2. Crear y activar entorno virtual

```powershell
python -m venv venv
.\venv\Scripts\activate
```

> ✅ El prompt debe mostrar `(venv)` al inicio.

### 3. Instalar dependencias

```powershell
pip install -r requirements.txt
npm install
```

### 4. Compilar CSS

```powershell
npm run build:css
```

### 5. Configurar entorno

```powershell
# Copiar .env.example a .env
copy .env.example .env
```

Editar `.env` con un editor de texto (mínimo necesario para desarrollo):

```ini
DJANGO_SECRET_KEY=django-insecure-genera-una-clave-unica-aqui
DJANGO_DEBUG=True
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1
CSRF_TRUSTED_ORIGINS=https://localhost:8000,https://127.0.0.1:8000
```

### 6. Aplicar migraciones

```powershell
python manage.py migrate
```

### 7. Seed data (opcional pero recomendado)

```powershell
python manage.py seed
```

Esto crea roles, canales de venta, métodos de pago y estados de pedido predeterminados.

### 8. Crear superusuario

```powershell
python manage.py createsuperuser
# Username: admin
# Email: admin@example.com
# Password: (elegí una contraseña)
```

O con una sola línea (contraseña default `admin`):
```powershell
$env:DJANGO_SUPERUSER_PASSWORD="admin"
python manage.py createsuperuser --username admin --email admin@koux.com --noinput
```

### 9. Iniciar servidor

```powershell
python run_https.py
```

Abrir navegador en **[https://localhost:8000](https://localhost:8000)**

> 🔐 El certificado SSL autofirmado genera una advertencia de seguridad en el navegador. Es normal en desarrollo. Hacé clic en "Avanzado" → "Continuar".

---

## 🐧 Instalación desde Cero (Linux)

> **Para futuro:** Cuando se migre a un servidor Linux dedicado.

### Requisitos previos

```bash
# Debian/Ubuntu
sudo apt update && sudo apt install -y python3 python3-venv python3-pip nodejs npm git

# Verificar
python3 --version
node --version
npm --version
```

### 1. Obtener el proyecto

```bash
git clone https://github.com/stickyfran/kouxinator.git
cd koux_flexible
```

### 2. Crear y activar entorno virtual

```bash
python3 -m venv venv
source venv/bin/activate
```

### 3. Instalar dependencias

```bash
pip install -r requirements.txt
npm install
```

### 4. Compilar CSS

```bash
npm run build:css
```

### 5. Configurar entorno

```bash
cp .env.example .env
nano .env   # o vim, o cualquier editor
```

### 6. Aplicar migraciones y seed

```bash
python manage.py migrate
python manage.py seed
```

### 7. Crear superusuario

```bash
DJANGO_SUPERUSER_PASSWORD="admin" python manage.py createsuperuser --username admin --email admin@koux.com --noinput
```

### 8. Iniciar servidor

```bash
python run_https.py
```

### Cron jobs en Linux

```bash
# Editar crontab
crontab -e

# Agregar (ajustar ruta del proyecto):
*/30 * * * * cd /ruta/a/koux_flexible && /ruta/a/venv/bin/python manage.py pull_ml_orders --limit 50 >> logs/cron_pull_ml_orders.log 2>&1
*/30 * * * * cd /ruta/a/koux_flexible && /ruta/a/venv/bin/python manage.py sync_ml_statuses >> logs/cron_sync_ml_statuses.log 2>&1
*/30 * * * * cd /ruta/a/koux_flexible && /ruta/a/venv/bin/python manage.py sync_ml_claims >> logs/cron_sync_ml_claims.log 2>&1
0 2 * * * cd /ruta/a/koux_flexible && /ruta/a/venv/bin/python backup_db.py --rotate 7 >> logs/cron_backup_db.log 2>&1
```

---

## 💾 Migración a Otra PC

Para mover el sistema a otra computadora **manteniendo todos los datos**:

### En la PC ORIGEN

Copiar estos archivos/carpetas:
- ✅ Todo el proyecto (`koux_flexible/`)
- ✅ `db.sqlite3` (la base de datos con todos los datos)
- ✅ `media/` (imágenes de modelos, avatares, branding)

> ⚠️ **NO copiar:** `venv/`, `node_modules/`, `__pycache__/` — se recrean en destino.

### En la PC DESTINO

```powershell
# 1. Entrar a la carpeta del proyecto
cd ruta\donde\copiaste\koux_flexible

# 2. ELIMINAR el venv viejo (rutas hardcodeadas de la PC anterior)
Remove-Item -Recurse -Force venv

# 3. Crear venv NUEVO
python -m venv venv

# 4. Activar
.\venv\Scripts\activate

# 5. Instalar dependencias
pip install -r requirements.txt
npm install
npm run build:css

# 6. Aplicar migraciones (por si hay nuevas desde la copia)
python manage.py migrate

# 7. Iniciar servidor
python run_https.py
```

---

## ▶️ Primer Inicio

Después de la instalación, el sistema se accede en:

| URL | Descripción |
|-----|-------------|
| [https://localhost:8000](https://localhost:8000) | Dashboard principal |
| [https://localhost:8000/login/](https://localhost:8000/login/) | Inicio de sesión |
| [https://localhost:8000/admin/](https://localhost:8000/admin/) | Django Admin |

**Credenciales default:** `admin` / `admin`

---

## 📆 Uso Diario

### Iniciar el servidor

**Opción 1 — Un clic (recomendado):**
- Hacer doble clic en [`start_hidden.vbs`](start_hidden.vbs) — arranca oculto sin ventanas
- O ejecutar [`start.bat`](start.bat) — ventana visible con logs

**Opción 2 — PowerShell:**
```powershell
.\start-server.ps1
```

**Opción 3 — Manual:**
```powershell
.\venv\Scripts\activate
python run_https.py
```

### Comandos frecuentes

| Comando | Descripción |
|---------|-------------|
| `python manage.py migrate` | Aplicar migraciones pendientes |
| `python manage.py makemigrations` | Crear nuevas migraciones |
| `python manage.py shell` | Consola interactiva de Django |
| `python manage.py generatesuperuser` | Crear nuevo superusuario |
| `python manage.py seed` | Poblar datos iniciales (roles, canales, etc.) |
| `python manage.py generar_alertas` | Generar alertas de stock bajo/retrasos |
| `npm run build:css` | Compilar Tailwind CSS |
| `npm run watch:css` | Compilar automáticamente al editar CSS |
| `python manage.py check --deploy` | Verificar seguridad del entorno |
| `python manage.py showmigrations` | Ver estado de migraciones |

### Tareas de mantenimiento

```powershell
# Backup manual de la base de datos
python backup_db.py --rotate 7

# Verificar migraciones aplicadas
python manage.py showmigrations
```

---

## ⏰ Tareas Programadas (Cron Jobs)

Koux Flexible sincroniza datos de Mercado Libre y hace backups automáticos. Como actualmente corre en una PC local (no 24/7), se usa Windows Task Scheduler.

### Script unificado

[`scheduler.ps1`](scheduler.ps1) ejecuta todas las tareas secuencialmente:

```powershell
.\scheduler.ps1                # Backup + ML Sync
.\scheduler.ps1 -BackupOnly    # Solo backup
.\scheduler.ps1 -MLSyncOnly    # Solo ML sync
```

### Instalación en Task Scheduler

Ejecutar en **PowerShell como Administrador**:

```powershell
# ─── Tarea 1: ML Sync cada 30 minutos ──────────────────────
$actionML = New-ScheduledTaskAction `
    -Execute "PowerShell.exe" `
    -Argument "-ExecutionPolicy Bypass -File 'C:\Users\Kes\Documents\Programando\koux_flexible\scheduler.ps1' -MLSyncOnly" `
    -WorkingDirectory "C:\Users\Kes\Documents\Programando\koux_flexible"

$triggerML = New-ScheduledTaskTrigger `
    -RepetitionInterval (New-TimeSpan -Minutes 30) `
    -At (Get-Date) `
    -RepetitionDuration ([TimeSpan]::MaxValue)

Register-ScheduledTask `
    -TaskName "Koux Flexible ML Sync" `
    -Action $actionML `
    -Trigger $triggerML `
    -RunLevel Highest `
    -User "Kes" `
    -Description "Sincroniza órdenes, estados y reclamos de Mercado Libre cada 30 min"

# ─── Tarea 2: Backup diario a las 02:00 ─────────────────────
$actionBK = New-ScheduledTaskAction `
    -Execute "PowerShell.exe" `
    -Argument "-ExecutionPolicy Bypass -File 'C:\Users\Kes\Documents\Programando\koux_flexible\scheduler.ps1' -BackupOnly" `
    -WorkingDirectory "C:\Users\Kes\Documents\Programando\koux_flexible"

$triggerBK = New-ScheduledTaskTrigger -Daily -At 02:00AM

Register-ScheduledTask `
    -TaskName "Koux Flexible Backup DB" `
    -Action $actionBK `
    -Trigger $triggerBK `
    -RunLevel Highest `
    -User "Kes" `
    -Description "Backup diario de base de datos a las 02:00"
```

> ⚠️ Las tareas solo se ejecutan mientras la PC esté encendida. Cuando se tenga una PC dedicada 24/7, migrar a Linux crontab (ver sección de Linux).

### Verificar tareas

```powershell
Get-ScheduledTask -TaskName "Koux Flexible*" | Format-Table TaskName,State,NextRunTime
Get-Content "C:\Users\Kes\Documents\Programando\koux_flexible\logs\scheduler.log" -Tail 20
```

### ¿Qué hace cada tarea?

| Tarea | Frecuencia | Comando |
|-------|------------|---------|
| `pull_ml_orders` | Cada 30 min | Importa órdenes de Mercado Libre nuevas desde el plugin WordPress |
| `sync_ml_statuses` | Cada 30 min | Sincroniza cambios de estado en pedidos ML existentes |
| `sync_ml_claims` | Cada 30 min | Importa reclamos nuevos/actualizados de ML |
| `backup_db.py --rotate 7` | Diario 02:00 | Backup de base de datos (conserva últimos 7) |

---

## 📚 Referencia del Proyecto

> Documentación completa de modelos, vistas, URLs, formularios, arquitectura y configuración.  
> Ver también: [`plans/`](plans/) para planes de implementación detallados.

### Estructura de Apps Django

```
koux_flexible/          → Core: settings, urls, auth, context processors, branding, roles, signals
produccion/          → Talleres, modelos, insumos, unidades físicas, depósitos, pipeline, tipo de cambio
ventas/              → Clientes, pedidos, canales, métodos de pago, envíos, reportes, venta rápida
fiscal/              → Facturación electrónica ARCA/AFIP, libro IVA, retenciones, jurisdicciones
auditoria/           → Trail de auditoría (crear/editar/eliminar con diff JSON)
notificaciones/      → Notificaciones internas, alertas de stock bajo y retraso producción
usuarios/            → Roles con permisos granulares, perfiles de usuario con avatar
```

### Modelos — Resumen

| App | Modelos principales |
|-----|-------------------|
| **produccion** | `Taller`, `Modelo`, `ModeloInsumo`, `Insumo`, `MovimientoInsumo`, `UnidadFisica`, `Deposito`, `DepositoMovimiento`, `TipoCambio`, `PagoTaller`, `ConfiguracionSistema`, `CostoFijo`, `Proveedor`, `Compra`, `PagoProveedor`, `ImagenComprobanteCompra`, `CategoriaPrecio`, `ConfiguracionIntegraciones` |
| **ventas** | `Cliente`, `Pedido`, `DetallePedido`, `CanalVenta`, `MetodoPago`, `EsquemaPrecioCanal`, `EstadoPedido`, `MovimientoEnvio`, `CostoTramoEnvio`, `ImagenPedido`, `PagoPedido`, `RemitoMayorista`, `PedidoExternoVinculo`, `PedidoExternoIgnorado`, `MLOrderClaim`, `MLPendingItem` |
| **fiscal** | `ConfiguracionFiscal`, `ComprobanteVenta`, `ComprobanteCompra`, `RetencionSufrida`, `AlicuotaIVA`, `Jurisdiccion`, `TokenWSAA`, `TopeMonotributo` |
| **auditoria** | `RegistroAuditoria` |
| **notificaciones** | `Notificacion`, `ConfiguracionAlerta`, `PushSubscription` |
| **usuarios** | `Rol`, `PerfilUsuario` |

### Patrones de Arquitectura

| Patrón | Implementación |
|--------|---------------|
| **Soft Delete** | `SoftDeleteMixin` — `obj.soft_delete(user)` / `obj.restore(user)`. Manager `objects` filtra `is_deleted=False` |
| **Auditoría** | `audit_crear()`, `audit_editar()`, `audit_eliminar()` con diff `{campo: {old, new}}` + IP tracking |
| **Singleton** | `ConfiguracionSistema.get_solo()`, `ConfiguracionFiscal.get()`, `ConfiguracionAlerta.load()` — patrones de configuración global |
| **FSM (Pipeline)** | `UnidadFisica.VALID_TRANSITIONS` — mapeo estado → estados válidos. `avanzar_estado()` valida cada transición |
| **FSM (Envíos)** | `TRANSICIONES_ENVIO` — mapeo de flujo de envíos: ENVIAR → EN_CAMINO → ENTREGADO → DEVOLUCION/CAMBIO → ... |
| **Caching** | `LocMemCache` (in-memory). Claves con TTL: 30s-300s según frecuencia de cambio |
| **Permisos** | Granulares por acción (`'ventas.crear'`), almacenados en `Rol.permisos` (JSONField). Decorador: `@permiso_required('app.accion')` |
| **Context Processors** | 5 processors: user_role, talleres_menu, nav_badges, branding, notificaciones — todos cacheados |
| **Historial** | `django-simple-history` con `HistoricalRecords()` en modelos clave (`obj.history.all()`) |

### URLs principales

| Ruta | App |
|------|-----|
| `/` → `/ventas/` | Dashboard ventas |
| `/produccion/` | Producción (modelos, talleres, insumos, pipeline, depósitos) |
| `/ventas/` | Ventas (pedidos, clientes, canales, envíos, venta rápida) |
| `/fiscal/` | Fiscal (facturación ARCA, libro IVA, retenciones) |
| `/auditoria/` | Log de auditoría |
| `/notificaciones/` | Notificaciones y alertas |
| `/usuarios/` | Gestión de usuarios y roles |

### Configuración de Producción

Cuando se tenga una PC dedicada 24/7 o servidor:

```ini
# .env — Valores de producción
DJANGO_DEBUG=False
DJANGO_SECRET_KEY=<clave única segura>
DJANGO_ALLOWED_HOSTS=localhost,koux.com.ar,www.koux.com.ar
CSRF_TRUSTED_ORIGINS=https://koux.com.ar,https://www.koux.com.ar
DJANGO_USE_CACHED_LOADER=True
```

Con `DEBUG=False`, Django activa automáticamente (ver [`koux_flexible/settings.py:255`](koux_flexible/settings.py:255)):
- `SECURE_SSL_REDIRECT = True`
- `SESSION_COOKIE_SECURE = True`
- `CSRF_COOKIE_SECURE = True`
- `SECURE_HSTS_SECONDS = 31536000` (con subdominios y preload)
- `X_FRAME_OPTIONS = 'DENY'`
- `SECURE_CONTENT_TYPE_NOSNIFF = True`
- `SECURE_BROWSER_XSS_FILTER = True`

Verificar con:
```bash
python manage.py check --deploy
```

### HTTPS / SSL

El proyecto incluye [`run_https.py`](run_https.py) con dos modos:

**Local (desarrollo):** Certificados autofirmados generados automáticamente por [`generate_ssl_cert.py`](generate_ssl_cert.py).

**Producción (dominio real):** Configurar `SSL_CERT_FILE` y `SSL_KEY_FILE` en `.env` apuntando a certificados de Let's Encrypt:

```ini
SSL_CERT_FILE=/etc/letsencrypt/live/tudominio.com/fullchain.pem
SSL_KEY_FILE=/etc/letsencrypt/live/tudominio.com/privkey.pem
```

### Dependencias

**Python** ([`requirements.txt`](requirements.txt)): Django 6.0.2, django-simple-history, django-widget-tweaks, Pillow, python-dotenv, whitenoise, openpyxl, xhtml2pdf, qrcode, PyMySQL, mysqlclient

**Node.js** ([`package.json`](package.json)): tailwindcss 4, daisyui 5, postcss, cssnano

---

## 🔧 Troubleshooting

### Error "CSRF token invalid" (403)

```powershell
# 1. Borrar cookies del navegador (F12 → Application → Cookies → localhost)
# 2. Borrar caché (Ctrl+Shift+Delete)
# 3. Reiniciar servidor
```

### Error al hacer `pip install` con mysqlclient en Windows

```powershell
# Si mysqlclient falla, instalar PyMySQL (ya está en requirements.txt como fallback)
# El código en settings.py detecta automáticamente si mysqlclient no está disponible
```

### Error "certificate verify failed" en SSL

```powershell
# En desarrollo, el certificado autofirmado es normal. Hacer clic en "Avanzado" → "Continuar"
# Para confiar el CA local: (como Administrador)
certutil -addstore Root "ssl\ca.pem"
```

---

## 📁 Archivos importantes

| Archivo | Propósito |
|---------|-----------|
| [`run_https.py`](run_https.py) | Servidor HTTPS (dev y prod) |
| [`start.bat`](start.bat) | Inicio rápido Windows (migra + SSL + servidor) |
| [`start-server.ps1`](start-server.ps1) | Inicio PowerShell (migra + CSS + SSL + servidor) |
| [`start_hidden.vbs`](start_hidden.vbs) | Inicio oculto (sin ventana) |
| [`scheduler.ps1`](scheduler.ps1) | Tareas programadas (Task Scheduler) |
| [`backup_db.py`](backup_db.py) | Backup de base de datos (MySQL o SQLite) |
| [`generate_ssl_cert.py`](generate_ssl_cert.py) | Generación de certificados SSL autofirmados |
| [`.env.example`](.env.example) | Template de configuración de entorno |
| [`manage.py`](manage.py) | CLI de Django |
| [`requirements.txt`](requirements.txt) | Dependencias Python |
| [`package.json`](package.json) | Dependencias Node.js |
| [`build_css.js`](build_css.js) | Build de CSS con PostCSS |
| [`seed_data.py`](seed_data.py) | Datos de semilla |
| [`reset_db_produccion.py`](reset_db_produccion.py) | Reset de base de datos |

---

*Documentación generada el 19/06/2026 · Ver [`plans/`](plans/) para planes detallados de implementación.*
