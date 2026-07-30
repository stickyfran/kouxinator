@echo off
chcp 65001 >nul
title Git Commit & Push

echo.
echo ========================================
echo         GIT COMMIT ^& PUSH
echo ========================================
echo.

git add .
if %errorlevel% neq 0 (
    echo [ERROR] git add fallo.
    pause
    exit /b %errorlevel%
)

echo [OK] git add completado.
echo.

set /p COMMIT_MSG="Ingrese el mensaje del commit: "

if "%COMMIT_MSG%"=="" (
    echo [ERROR] El mensaje del commit no puede estar vacio.
    pause
    exit /b 1
)

echo.
git commit -m "%COMMIT_MSG%"
if %errorlevel% neq 0 (
    echo [ERROR] git commit fallo.
    pause
    exit /b %errorlevel%
)

echo [OK] git commit completado.
echo.
echo Haciendo git push...
echo.

git push
if %errorlevel% neq 0 (
    echo [ERROR] git push fallo.
    pause
    exit /b %errorlevel%
)

echo.
echo [OK] git push completado exitosamente!
echo.
echo Cerrando en 3 segundos...
timeout /t 3 /nobreak >nul
exit
