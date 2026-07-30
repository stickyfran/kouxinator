@echo off
title Koux Flexible - Trust CA in Firefox
cd /d "%~dp0"
echo ========================================
echo   KOUX FLEXIBLE - Trust CA in Firefox
echo ========================================
echo.
echo Firefox usa su propio almacen de certificados
echo (no el de Windows), por lo que hay que importar
echo la CA manualmente UNA SOLA VEZ.
echo.

call .\venv\Scripts\activate.bat
python trust_ca.py --firefox

echo.
echo ========================================
echo   Instrucciones rapidas:
echo ========================================
echo.
echo 1. Firefox ^> about:preferences#privacy
echo 2. Privacidad y seguridad ^> Certificados
echo 3. Ver certificados ^> pestaña Autoridades
echo 4. Importar ^> seleccionar ssl\ca.pem
echo 5. Marcar "Confiar para identificar sitios web"
echo 6. Aceptar
echo.
echo Luego abrir: https://localhost:8000
echo.
pause
