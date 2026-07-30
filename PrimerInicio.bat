@echo off
cls
REM ============================================================================
REM KOUX FLEXIBLE - PRIMER INICIO EN NUEVA PC
REM ============================================================================
REM Este script configura el entorno completo para ejecutar Koux Flexible
REM SOLO PARA LA PRIMERA VEZ en una PC nueva
REM ============================================================================

echo.
echo ╔═════════════════════════════════════════════════════════════════════════╗
echo ║                 KOUX FLEXIBLE - PRIMER INICIO (NUEVA PC)                  ║
echo ╚═════════════════════════════════════════════════════════════════════════╝
echo.
echo ATENCIÓN: Este script debe ejecutarse UNA SOLA VEZ en una PC nueva.
echo.
echo Hará lo siguiente:
echo   1. Eliminar el venv antiguo (si existe)
echo   2. Crear un venv nuevo con rutas correctas para esta PC
echo   3. Instalar todas las dependencias Python (Django, etc)
echo   4. Instalar dependencias Node.js (Tailwind CSS)
echo   5. Compilar el CSS
echo   6. Aplicar migraciones a la base de datos
echo   7. Iniciar el servidor en http://localhost:8000
echo.
echo ¿Deseas continuar? (Y/N)
set /p respuesta="Tu respuesta: "

if /i "%respuesta%"=="N" (
    echo.
    echo Operación cancelada. Se requiere ejecutar este script para iniciar.
    pause
    exit /b 1
)

if /i not "%respuesta%"=="Y" (
    echo.
    echo Entrada inválida. Por favor, responde Y o N.
    pause
    exit /b 1
)

echo.
echo ============================================================================
echo Iniciando proceso de setup...
echo ============================================================================
echo.

REM ─────────────────────────────────────────────────────────────────────────
REM 1. ELIMINAR VENV ANTIGUO
REM ─────────────────────────────────────────────────────────────────────────
echo [1/7] Eliminando venv antiguo (si existe)...
if exist venv (
    echo Encontrado venv. Eliminando...
    rmdir /s /q venv 2>nul
    if errorlevel 1 (
        echo ⚠️  No se pudo eliminar venv. Intenta manualmente: rmdir /s /q venv
    ) else (
        echo ✓ venv eliminado correctamente
    )
) else (
    echo ℹ️  No existe venv previo (primera instalación)
)
echo.

REM ─────────────────────────────────────────────────────────────────────────
REM 2. CREAR VENV NUEVO
REM ─────────────────────────────────────────────────────────────────────────
echo [2/7] Creando venv nuevo...
python -m venv venv
if errorlevel 1 (
    echo ❌ ERROR: No se pudo crear venv. ¿Está Python instalado y en PATH?
    pause
    exit /b 1
)
echo ✓ venv creado correctamente
echo.

REM ─────────────────────────────────────────────────────────────────────────
REM 3. INSTALAR DEPENDENCIAS PYTHON
REM ─────────────────────────────────────────────────────────────────────────
echo [3/7] Instalando dependencias Python (Django, etc)...
call venv\Scripts\activate.bat
if errorlevel 1 (
    echo ❌ ERROR: No se pudo activar venv
    pause
    exit /b 1
)
pip install -r requirements.txt
if errorlevel 1 (
    echo ❌ ERROR: No se pudieron instalar las dependencias Python
    pause
    exit /b 1
)
echo ✓ Dependencias Python instaladas
echo.

REM ─────────────────────────────────────────────────────────────────────────
REM 4. INSTALAR DEPENDENCIAS NODE.JS
REM ─────────────────────────────────────────────────────────────────────────
echo [4/7] Instalando dependencias Node.js (npm install)...
call npm install
if errorlevel 1 (
    echo ⚠️  Advertencia: npm install tuvo algunos problemas, pero continuamos...
)
echo ✓ Dependencias Node.js instaladas
echo.

REM ─────────────────────────────────────────────────────────────────────────
REM 5. COMPILAR CSS
REM ─────────────────────────────────────────────────────────────────────────
echo [5/7] Compilando CSS (Tailwind)...
call npm run build:css
if errorlevel 1 (
    echo ⚠️  Advertencia: La compilación CSS tuvo algunos problemas, pero continuamos...
)
echo ✓ CSS compilado
echo.

REM ─────────────────────────────────────────────────────────────────────────
REM 6. APLICAR MIGRACIONES
REM ─────────────────────────────────────────────────────────────────────────
echo [6/7] Aplicando migraciones de base de datos...
python manage.py migrate
if errorlevel 1 (
    echo ⚠️  Advertencia: Las migraciones tuvieron algunos problemas
)
echo ✓ Migraciones aplicadas
echo.

REM ─────────────────────────────────────────────────────────────────────────
REM 7. INICIAR SERVIDOR
REM ─────────────────────────────────────────────────────────────────────────
echo [7/7] Iniciando servidor Django...
echo.
echo ============================================================================
echo ✓ ¡SETUP COMPLETADO EXITOSAMENTE!
echo ============================================================================
echo.
echo El servidor iniciará en 3 segundos...
echo Accede a: http://localhost:8000
echo.
echo Para detener el servidor, presiona CTRL+C
echo.
timeout /t 3

python manage.py runserver

pause
