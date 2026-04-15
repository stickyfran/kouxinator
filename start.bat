@echo off
title Kouxinator Server
cd /d "%~dp0"
echo ========================================
echo   KOUXINATOR - Iniciando servidor...
echo ========================================
echo.

call .\venv\Scripts\activate.bat

echo Aplicando migraciones pendientes...
python manage.py migrate --run-syncdb 2>nul

echo.
if not exist "ssl\fullchain.pem" (
    echo Generando certificado SSL autofirmado...
    python generate_ssl_cert.py
    echo.
)

echo Servidor corriendo en: https://127.0.0.1:8000
echo Presiona Ctrl+C para detener.
echo.
python manage.py runserver_plus --cert-file ssl\fullchain.pem --key-file ssl\key.pem --nopin --reloader-type watchdog
pause
