# 🚀 SETUP DE KOUX FLEXIBLE EN NUEVA COMPUTADORA

Si recibiste el proyecto copiado de otra PC, seguí estos pasos exactos.

---

## ⚠️ PROBLEMA CONOCIDO: El `venv/` NO funciona en otra PC

El entorno virtual tiene **rutas hardcodeadas** de la PC anterior. 

**Error típico:**
```
couldn't find executable at 'C:\Users\Franco\AppData\Local\Python\pythoncore-3.14-64\python.exe': 
El sistema no puede encontrar la ruta especificada.
```

**SOLUCIÓN: Eliminar y recrear el venv**

---

## PASOS DE SETUP (Paso a paso)

### 1️⃣ Verificar que tenés Python y Node.js

**Windows (PowerShell):**
```powershell
python --version
node --version
npm --version
```

Debería mostrar versiones (Python 3.11+, Node 18+).

Si no está instalado, descargá:
- Python: https://www.python.org/downloads/
- Node.js: https://nodejs.org/

> ⚠️ **Importante:** Al instalar Python en Windows, MARCA "Add Python to PATH"

---

### 2️⃣ Entrar a la carpeta del proyecto

```powershell
cd c:\ruta\donde\descargaste\koux_flexible
```

Por ejemplo:
```powershell
cd c:\Users\cuero\koux_flexible
```

---

### 3️⃣ ELIMINAR el venv viejo

⚠️ **ESTO ES IMPORTANTE** — si viene copiado de otra PC, NO funcionará.

```powershell
Remove-Item -Recurse -Force venv
```

Si pregunta, presioná `S` (Sí).

---

### 4️⃣ Crear venv NUEVO en tu PC

```powershell
python -m venv venv
```

Esto crea una carpeta `venv/` nueva con rutas correctas para tu PC.

---

### 5️⃣ Activar el venv

```powershell
.\venv\Scripts\activate
```

Ahora el prompt debe mostrar `(venv)` al principio:
```
(venv) PS C:\Users\cuero\koux_flexible>
```

---

### 6️⃣ Instalar dependencias Python

```powershell
pip install -r requirements.txt
```

Verás un montón de líneas. Espérá a que termine — puede tardar 1-2 minutos.

---

### 7️⃣ Instalar dependencias Node.js

```powershell
npm install
```

Esto instala Tailwind CSS y otros paquetes necesarios para el CSS.

---

### 8️⃣ Compilar el CSS

```powershell
npm run build:css
```

Debería generar el archivo `static/css/output.css`. Verás un mensaje tipo:
```
✓ generated static/css/output.css (133 KB, minified)
```

---

### 9️⃣ Aplicar migraciones de BD

```powershell
python manage.py migrate
```

Esto prepara la base de datos. No debería haber errores (ignorá warnings de migraciones).

---

### 🔟 ¡LISTO! Iniciar el servidor

**OPCIÓN A: Con la terminal visible**

```powershell
python manage.py runserver
```

O usá el script:
```powershell
.\start-server.ps1
```

**OPCIÓN B: Silencioso (sin terminales visibles)**

Doble-clic en:
- `start-server.vbs` — completamente silencioso
- `start-server-debug.vbs` — con ventana para ver errores

---

## 🌐 Acceder al sistema

En tu navegador:
```
http://localhost:8000
```

**Credenciales:**
- Usuario: `admin`
- Contraseña: `admin`

---

## 📋 Checklist

- [ ] Carpeta `venv/` ELIMINADA
- [ ] Python y Node.js instalados
- [ ] `.\venv\Scripts\activate` corrió bien
- [ ] `pip install -r requirements.txt` sin errores
- [ ] `npm install` sin errores
- [ ] `npm run build:css` generó `output.css`
- [ ] `python manage.py migrate` corrió bien
- [ ] `python manage.py runserver` sin errores
- [ ] http://localhost:8000 abre la página
- [ ] Puedo loguearme con admin/admin

---

## 🚨 Si falla en algún paso

**Error 1: "venv no está activado"**
```powershell
.\venv\Scripts\activate
```

**Error 2: "No module named X"**
→ El venv no está activado. Ver Error 1.

**Error 3: "CSS not found"**
```powershell
npm run build:css
```

**Error 4: "No such table"**
```powershell
python manage.py migrate
```

**Error 5: Rutas de Franco/coero**
→ Eliminá `venv/` completamente y repetí desde paso 3.

---

## ✅ Si todo funcionó

Ahora usá estos comandos útiles:

```powershell
# Iniciar con el script (recomendado)
.\start-server.ps1

# O silencioso
start .\start-server.vbs

# Ver logs (en otra ventana PS)
python manage.py runserver 0.0.0.0:8000
```

Para detener: `Ctrl+C` en la terminal.

---

## 💾 Datos que se copian

- **db.sqlite3** — toda la base de datos (pedidos, clientes, stock, usuarios)
- **media/** — imágenes subidas
- **Configuración** — está en la BD y settings.py

Lo que NO se copia (se recrea exacto):
- `venv/` — recreado con tus rutas
- `node_modules/` — recreado con `npm install`
- `static/css/output.css` — regenerado con `npm run build:css`

---

## 🆘 Preguntas?

Reviá la sección "Solución de problemas comunes" en README.md

---

**Última actualización:** Marzo 2026
