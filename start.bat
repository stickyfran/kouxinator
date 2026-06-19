@echo off
title Koux Flexible Server
cd /d "%~dp0"
echo ========================================
echo   KOUX FLEXIBLE - Iniciando servidor...
echo ========================================
echo.

call .\venv\Scripts\activate.bat

echo Aplicando migraciones pendientes...
python manage.py migrate --run-syncdb
if %errorlevel% neq 0 (
    echo.
    echo [91mERROR: Las migraciones fallaron. Revisa el mensaje arriba.[0m
    echo [91mEl servidor NO se iniciara para evitar errores en runtime.[0m
    echo.
    pause
    exit /b 1
)

echo.
if not exist "ssl\cert.pem" (
    echo Generando certificado SSL autofirmado...
    python generate_ssl_cert.py
    echo.
)

echo Servidor corriendo en: https://127.0.0.1:8000
echo Presiona Ctrl+C para detener.
echo.
python run_https.py
pause
