# PowerShell - Update Repository Script
# No silent - muestra todo en consola

# Obtener la ruta del script
$strPath = Split-Path -Parent $MyInvocation.MyCommand.Path
Write-Host "[*] Ruta del script: $strPath" -ForegroundColor Cyan

# 1. Matar instancias existentes de python.exe
Write-Host "`n[!] Cerrando instancias de Python..." -ForegroundColor Yellow
try {
    Get-Process -Name python -ErrorAction SilentlyContinue | Stop-Process -Force -Verbose
    Write-Host "[OK] Python cerrado" -ForegroundColor Green
} catch {
    Write-Host "[INFO] No hay instancias de Python ejecutándose" -ForegroundColor Gray
}

# 2. Cambiar al directorio del proyecto
Set-Location -Path $strPath
Write-Host "`n[*] Directorio actual: $(Get-Location)" -ForegroundColor Cyan

# 3. Verificar si git existe
if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    Write-Host "`n[ERROR] Git no está instalado o no está en PATH" -ForegroundColor Red
    Read-Host "Presiona ENTER para cerrar"
    exit 1
}

# 4. Clonar o hacer pull
Write-Host "`n[*] Actualizando repositorio..." -ForegroundColor Yellow

if (Test-Path ".git") {
    Write-Host "[*] Repositorio ya existe. Ejecutando git pull..." -ForegroundColor Cyan
    & git pull origin master
} else {
    Write-Host "[*] Clonando repositorio..." -ForegroundColor Cyan
    # Si no existe, nos movemos al padre y clonamos
    Set-Location -Path (Split-Path -Parent $strPath)
    & git clone https://github.com/stickyfran/kouxinator.git
    Set-Location -Path $strPath
}

if ($LASTEXITCODE -eq 0) {
    Write-Host "`n[OK] Actualización completada correctamente" -ForegroundColor Green
} else {
    Write-Host "`n[ERROR] Error durante la actualización (código: $LASTEXITCODE)" -ForegroundColor Red
}

# 5. Mantener la ventana abierta
Write-Host "`n" -ForegroundColor Yellow
Write-Host "=======================================" -ForegroundColor Cyan
Write-Host "Presiona ENTER para cerrar esta ventana" -ForegroundColor Cyan
Write-Host "=======================================" -ForegroundColor Cyan
Read-Host
