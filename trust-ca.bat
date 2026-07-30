@echo off
title Koux Flexible - Trust CA Certificate
cd /d "%~dp0"
echo ========================================
echo   KOUX FLEXIBLE - Trust CA Certificate
echo ========================================
echo.
echo Este script importa el certificado CA de Koux Flexible
echo en el almacen de certificados raiz de confianza de Windows.
echo.
echo NOTA: Se requieren permisos de Administrador.
echo Si no se ejecuta como Administrador, el comando fallara.
echo.
pause

call .\venv\Scripts\activate.bat
python trust_ca.py

echo.
echo Para instrucciones de Firefox, ejecuta:
echo   python trust_ca.py --firefox
echo.
pause
