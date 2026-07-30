@echo off
REM Script batch para ejecutar PowerShell sin silent
REM Permite que se vea la consola y el usuario interactúe

cd /d "%~dp0"

REM Ejecutar PowerShell con política de ejecución para este proceso
REM -NoExit mantiene la ventana abierta para ver resultados
REM -ExecutionPolicy Bypass permite ejecutar sin restricciones
powershell -NoExit -ExecutionPolicy Bypass -File "%~dp0update-repo.ps1"
