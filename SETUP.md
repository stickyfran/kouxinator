# 🚀 Setup Koux Flexible en Nueva Computadora

## Requisitos Previos
- Python 3.14+
- Git
- pip

## Paso 1: Clonar el repositorio
```bash
git clone https://github.com/stickyfran/kouxinator.git
cd koux_flexible
```

## Paso 2: Crear y activar el entorno virtual

### Windows (PowerShell o CMD)
```bash
python -m venv venv
venv\Scripts\activate
```

### Windows (Git Bash)
```bash
python -m venv venv
source venv/Scripts/activate
```

### Linux/Mac
```bash
python3 -m venv venv
source venv/bin/activate
```

## Paso 3: Instalar dependencias
```bash
pip install -r requirements.txt
```

## Paso 4: Crear archivo `.env`
```bash
# Windows
copy .env.example .env

# Linux/Mac
cp .env.example .env
```

Edita el archivo `.env` creado con tus valores (mínimo necesario):
```
DJANGO_SECRET_KEY=django-insecure-your-secret-key-here
DJANGO_DEBUG=True
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1
```

## Paso 5: Aplicar migraciones
```bash
python manage.py migrate
```

## Paso 6: Crear superusuario (admin)
```bash
python manage.py createsuperuser
# Username: admin
# Email: admin@example.com
# Password: (tu contraseña)
```

## Paso 7: Ejecutar servidor de desarrollo
```bash
python manage.py runserver
```

Abre navegador en: **http://localhost:8000**  
Admin panel: **http://localhost:8000/admin**

---

## ⚠️ Si obtienes error "CSRF token invalid" (403)

Este error ocurre cuando las cookies no se guardan correctamente. Solución:

1. **Borra cookies del navegador**:
   - F12 → Storage (Firefox) o Application (Chrome)
   - Elimina todas las cookies de localhost:8000

2. **Borra la caché**:
   - Presiona `Ctrl+Shift+Delete` en el navegador y limpia caché

3. **Reinicia el servidor**:
   ```bash
   Ctrl+C (para detener)
   python manage.py runserver
   ```

4. **Intenta de nuevo**: Accede a http://localhost:8000/login

---

## 🔧 Troubleshooting

### Error: "No module named 'django'"
```bash
pip install -r requirements.txt
```

### Error: "DJANGO_SECRET_KEY" not found
- Verifica que el archivo `.env` existe en la raíz del proyecto
- Revisa que contiene `DJANGO_SECRET_KEY=...`

### Error: "db.sqlite3" no existe
```bash
python manage.py migrate
```

### Problemas de permisos en Windows
Si Django no puede escribir en `media/` o `staticfiles/`:
```bash
# En PowerShell como administrador
icacls "C:\ruta\a\koux_flexible\media" /grant:r "$env:USERNAME`:`(OI`)`(CI`)F"
icacls "C:\ruta\a\koux_flexible\staticfiles" /grant:r "$env:USERNAME`:`(OI`)`(CI`)F"
```

---

## 📊 Base de datos

### SQLite (por defecto, recomendado para desarrollo local)
Automático - usa `db.sqlite3`

### MySQL (producción)
Edita `.env`:
```
DB_ENGINE=mysql
DB_NAME=koux_flexible
DB_USER=root
DB_PASSWORD=tu_contraseña
DB_HOST=localhost
DB_PORT=3306
```

---

## ✨ Listo para usar!
El sistema está configurado. Accede a **http://localhost:8000** con las credenciales de admin que creaste.
