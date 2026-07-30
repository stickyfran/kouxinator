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

# 4. Clonar o hacer pull + Commit + Push
Write-Host "`n[*] Actualizando repositorio..." -ForegroundColor Yellow

if (Test-Path ".git") {
    Write-Host "[*] Repositorio ya existe. Ejecutando git pull..." -ForegroundColor Cyan
    & git pull origin master
    
    if ($LASTEXITCODE -eq 0) {
        Write-Host "[*] Agregando cambios..." -ForegroundColor Cyan
        & git add -A
        
        Write-Host "[*] Haciendo commit..." -ForegroundColor Cyan
        & git commit -m "Auto-sync from update script"
        
        if ($LASTEXITCODE -eq 0 -or $LASTEXITCODE -eq 1) {
            # Code 0 = commit exitoso, Code 1 = nothing to commit (es normal)
            Write-Host "[*] Enviando a GitHub..." -ForegroundColor Cyan
            & git push origin master
            
            if ($LASTEXITCODE -eq 0) {
                Write-Host "`n[OK] Push completado correctamente" -ForegroundColor Green
            } else {
                Write-Host "[ERROR] Error en git push (código: $LASTEXITCODE)" -ForegroundColor Red
            }
        }
    } else {
        Write-Host "[ERROR] Error durante git pull (código: $LASTEXITCODE)" -ForegroundColor Red
    }
} else {
    Write-Host "[*] Clonando repositorio..." -ForegroundColor Cyan
    # Si no existe, nos movemos al padre y clonamos
    Set-Location -Path (Split-Path -Parent $strPath)
    & git clone https://github.com/stickyfran/kouxinator.git
    Set-Location -Path $strPath
    
    if ($LASTEXITCODE -eq 0) {
        Write-Host "`n[OK] Clonación completada correctamente" -ForegroundColor Green
    } else {
        Write-Host "`n[ERROR] Error durante la clonación (código: $LASTEXITCODE)" -ForegroundColor Red
    }
}

# 5. Mantener la ventana abierta
Write-Host "`n" -ForegroundColor Yellow
Write-Host "=======================================" -ForegroundColor Cyan
Write-Host "Presiona ENTER para cerrar esta ventana" -ForegroundColor Cyan
Write-Host "=======================================" -ForegroundColor Cyan
Read-Host
