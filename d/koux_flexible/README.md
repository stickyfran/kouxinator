# KOUX FLEXIBLE

Sistema de gestión de producción y ventas para una empresa de camperas. Permite gestionar talleres, modelos, unidades físicas, pedidos, clientes y más.

---

## Migración a otra computadora (con base de datos existente)

Para mover el sistema a otra PC **manteniendo todos los datos**:

**En la PC ORIGEN — copiar estas carpetas/archivos:**
- Todo el proyecto (carpeta `koux_flexible/`)
- Asegurate de incluir **`db.sqlite3`** (la base de datos completa)
- Asegurate de incluir **`media/`** (imágenes de modelos)

> ⚠️ **IMPORTANTE:** NO copiar `venv/` ni `node_modules/` — se recrean en destino.

**En la PC DESTINO — Verificar:**

Antes de continuar, asegurate de tener instalado:
- Python 3.11+ (`python --version`)
- Node.js 18+ (`node --version`)

**En la PC DESTINO — Configurar:**

```powershell
# Entrar a la carpeta del proyecto
cd koux_flexible

# ⚠️ IMPORTANTE: Eliminar el venv viejo (si existe)
# El venv tiene rutas hardcodeadas de la PC anterior - no funcionará
Remove-Item -Recurse -Force venv

# Crear entorno virtual NUEVO
python -m venv venv

# Activar
.\venv\Scripts\activate

# Instalar dependencias Python
pip install -r requirements.txt

# Instalar dependencias Node
npm install

# Generar CSS
npm run build:css

# Aplicar migraciones (por si hay nuevas desde la migración)
python manage.py migrate

# Iniciar
python manage.py runserver
```

> Los usuarios, contraseñas y todos los datos ya están en el `db.sqlite3` copiado — no hace falta crear superusuario.

### Archivos críticos a incluir en la migración

| Archivo/Carpeta | Contenido |
|---|---|
| `db.sqlite3` | **Toda la base de datos** — pedidos, clientes, stock, usuarios |
| `media/` | Imágenes de modelos subidas |

### NO necesitás copiar

| Archivo/Carpeta | Motivo |
|---|---|
| `venv/` | Se recrea con `pip install -r requirements.txt` |
| `node_modules/` | Se recrea con `npm install` |
| `__pycache__/` | Se regenera automáticamente |
| `static/css/output.css` | Se regenera con `npm run build:css` |

---

## Requisitos previos

Antes de empezar, asegurate de tener instalado en tu computadora:

| Herramienta | Versión mínima | Descarga |
|---|---|---|
| **Python** | 3.11+ | https://www.python.org/downloads/ |
| **Node.js** | 18+ | https://nodejs.org/ |
| **Git** | cualquiera | https://git-scm.com/ |

> ⚠️ En Windows, al instalar Python marcá la opción **"Add Python to PATH"**.

---

## Setup desde cero

### 1. Clonar el proyecto

```bash
git clone <URL-del-repositorio>
cd koux_flexible
```

> Si recibiste el proyecto como `.zip`, descomprimilo y entrá a la carpeta.

---

### 2. Crear el entorno virtual de Python

**Windows (PowerShell):**
```powershell
python -m venv venv
.\venv\Scripts\activate
```

**Mac / Linux:**
```bash
python3 -m venv venv
source venv/bin/activate
```

> Sabés que el entorno está activo cuando el prompt muestra `(venv)` al principio.

---

### 3. Instalar dependencias de Python

```bash
pip install -r requirements.txt
```

Esto instala:
- Django 6.0.2
- django-simple-history (historial de cambios)
- django-widget-tweaks (formularios)
- Pillow (procesamiento de imágenes)

---

### 4. Instalar dependencias de Node.js (CSS)

```bash
npm install
```

Esto instala Tailwind CSS, DaisyUI y PostCSS.

---

### 5. Compilar el CSS

```powershell
npm run build:css
```

Esto genera el archivo `static/css/output.css`.

---

### 6. Crear la base de datos

```bash
python manage.py migrate
```

---

### 7. Crear el usuario administrador

**Opción A — Automática:**

Windows:
```powershell
$env:DJANGO_SUPERUSER_PASSWORD='admin'; python manage.py createsuperuser --username admin --email admin@koux.com --noinput
```

Mac / Linux:
```bash
DJANGO_SUPERUSER_PASSWORD=admin python manage.py createsuperuser --username admin --email admin@koux.com --noinput
```

**Opción B — Interactiva** (te pide los datos):
```bash
python manage.py createsuperuser
```

---

### 8. Cargar datos iniciales (canales, estados, etc.)

**Windows (PowerShell):**
```powershell
cat seed_data.py | python manage.py shell
```

**Mac / Linux (Bash):**
```bash
python manage.py shell < seed_data.py
```

Esto carga los canales de venta, estados de pedido y otros datos base necesarios para operar.

---

### 9. Generar alertas iniciales

```bash
python manage.py generar_alertas
```

---

### 10. Correr el servidor

**Windows (PowerShell):**
```powershell
.\venv\Scripts\activate
python manage.py runserver
```

**Mac / Linux:**
```bash
source venv/bin/activate
python manage.py runserver
```

Abrí el navegador en: **http://127.0.0.1:8000**

---

## Arranque rápido (Windows)

Si querés evitar escribir comandos cada vez, usá los scripts incluidos:

### start-server.ps1 (Con ventana visible)

Por terminal PowerShell:
```powershell
.\start-server.ps1
```

Este script:
- ✓ Activa el entorno virtual automáticamente
- ✓ Verifica que exista el venv
- ✓ Compila CSS si fue modificado
- ✓ Aplica migraciones si es necesario
- ✓ Inicia el servidor en http://localhost:8000

### start-server.vbs (Silencioso)

Doble-clic en `start-server.vbs` para arrancar **sin ventana visible** (background):
- Útil si querés que el servidor esté siempre corriendo
- No muestra preguntas ni errores en pantalla

Para ver si está corriendo: http://localhost:8000

Para detenerlo: Cierro la ventana de PowerShell (si la abrís) o ejecuto en otra terminal:
```powershell
Get-Process python | Stop-Process
```

### start-server-debug.vbs (Con ventana)

Igual que `start-server.vbs` pero **mostra la ventana PowerShell** para debugging:
- Útil para ver mensajes de error
- Mantiene la ventana abierta después de cualquier error

---

## Credenciales por defecto

| Campo | Valor |
|---|---|
| Usuario | `admin` |
| Contraseña | `admin` |

---

## Estructura del proyecto

```
koux_flexible/
├── auditoria/          # App de auditoría (log de cambios)
├── koux_flexible/         # Configuración principal de Django
│   ├── settings.py
│   ├── urls.py
│   ├── roles.py        # Decoradores de roles de usuario
│   └── context_processors.py
├── media/              # Imágenes subidas (se crea automáticamente)
│   └── modelos/
├── notificaciones/     # App de alertas y notificaciones
├── produccion/         # App de talleres, modelos y unidades físicas
├── static/
│   └── css/
│       ├── styles.css  # Fuente CSS (no editar output.css)
│       └── output.css  # CSS compilado (generado por build_css.js)
├── templates/          # Templates HTML
├── ventas/             # App de pedidos, clientes y canales
├── build_css.js        # Script para compilar CSS
├── manage.py
├── package.json        # Dependencias Node.js
├── requirements.txt    # Dependencias Python
└── seed_data.py        # Datos de prueba
```

---

## Roles de usuario

El sistema tiene 3 roles que se asignan desde el panel Admin de Django (`/admin/`):

| Rol | Acceso |
|---|---|
| **Admin** | Todo el sistema |
| **Operario** | Producción (talleres, modelos, unidades) |
| **Vendedor** | Ventas (pedidos, clientes, canales) |

Para asignar un rol a un usuario: `Admin Django → Usuarios → [usuario] → Grupos`.

---

## ⚠️ IntegrityError UNIQUE constraint — RESUELTO

**Problema**: El campo `DetallePedido.unidad_fisica` es `OneToOneField` (única por unidad). Con soft-delete, la fila se marcaba como `is_deleted=True` pero SQLite seguía contándola en la restricción UNIQUE, causando:
```
UNIQUE constraint failed: ventas_detallepedido.unidad_fisica_id
```

**Solución**: Usar **hard-delete** (`delete()`) en lugar de soft-delete (`update(is_deleted=True)`) para `DetallePedido`, porque:
- ✅ Elimina la fila → el constraint UNIQUE es satisfecho
- ✅ El historial se preserva en `simple_history` (tabla `ventas_detallepedido_history`)
- ✅ Sin pérdida de auditoría

**Dónde se aplica**:
- `venta_rapida()` — al asignar unidad a pedido rápido
- `pedido_detail()` — al agregar detalle manualmente
- `envio_avanzar()` CAMBIO_ENVIAR — al cambiar unidad de envío

---

Si modificás los estilos en `static/css/styles.css`, tenés que recompilar:

```bash
node build_css.js
```

Para compilar automáticamente mientras editás:

```powershell
npm run watch:css
```

---

## Comandos útiles

```bash
# Activar entorno virtual (Windows)
.\venv\Scripts\activate

# Aplicar migraciones nuevas
python manage.py migrate

# Recompilar CSS
npm run build:css

# Generar alertas de stock/retrasos
python manage.py generar_alertas

# Correr el servidor
python manage.py runserver

# Acceder al panel Admin
# http://127.0.0.1:8000/admin/
```

---

## Solución de problemas comunes

**Error: `No module named 'django'`**
→ El entorno virtual no está activado. Corré `.\venv\Scripts\activate` (Windows) o `source venv/bin/activate` (Mac/Linux).

**Error: `python.exe: couldn't find executable at 'C:\Users\Franco\AppData\Local\Python\...'`**
→ El `venv/` tiene rutas hardcodeadas de otra computadora. **Elimina y recrea el venv:**
```powershell
Remove-Item -Recurse -Force venv
python -m venv venv
.\venv\Scripts\activate
pip install -r requirements.txt
```
Esto ocurre SIEMPRE que copies el proyecto a otra PC — el venv no es portátil.

**Error: `No such table`**
→ Faltan migraciones. Corré `python manage.py migrate`.

**CSS no se ve / página sin estilos**
→ Falta compilar el CSS. Corré `npm run build:css`.

**Error al subir imágenes**
→ La carpeta `media/` no existe. Corré `mkdir media` en la raíz del proyecto.

**`python` no encontrado en Mac/Linux**
→ Usá `python3` en lugar de `python`.

---

## Backup de la base de datos

La base de datos es un único archivo: **`db.sqlite3`**

Para hacer backup: simplemente copiá y pegá ese archivo donde quieras.

```powershell
# Crear copia con fecha (PowerShell)
Copy-Item db.sqlite3 "db.sqlite3.bak_$(Get-Date -Format 'yyyyMMdd')"
```

> Hacé backup antes de cualquier operación de limpieza o cambio mayor.

---

## Limpiar la base de datos para producción

El script `reset_db_produccion.py` borra todos los datos de prueba y deja la base limpia para producción.

**Qué MANTIENE:**
- Canales de venta (`CanalVenta`)
- Estados de pedido (`EstadoPedido`)
- Usuarios y grupos de Django

**Qué BORRA:**
- Todos los pedidos, clientes, detalles, movimientos de envío
- Todos los talleres, modelos, unidades físicas, insumos
- Tipos de cambio, costos de tramo, pagos a talleres
- Notificaciones y auditoría
- Todo el historial de cambios (django-simple-history)

**Cómo ejecutarlo:**

```powershell
# 1. Hacer backup primero
Copy-Item db.sqlite3 "db.sqlite3.bak_$(Get-Date -Format 'yyyyMMdd')"

# 2. Ejecutar la limpieza (PowerShell)
cat reset_db_produccion.py | python manage.py shell
```

**En Bash/Linux/Mac:**
```bash
python manage.py shell < reset_db_produccion.py
```

Vas a ver una lista de cuántos registros se eliminaron en cada tabla y una verificación final de lo que quedó.
