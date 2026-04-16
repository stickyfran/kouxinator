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
echo Servidor corriendo en: http://127.0.0.1:8000
echo Presiona Ctrl+C para detener.
echo.
python manage.py runserver
pause
