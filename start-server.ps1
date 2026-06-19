#!/usr/bin/env powershell
<#
.SYNOPSIS
    Inicia el servidor Django de Koux Flexible con HTTPS
.DESCRIPTION
    Activa el entorno virtual, compila CSS si es necesario, genera certificados SSL,
    y arranca el servidor HTTPS en puerto 8000 usando run_https.py
.EXAMPLE
    .\start-server.ps1
#>

# Obtener la ruta del script
$scriptPath = Split-Path -Parent -Path $MyInvocation.MyCommand.Definition
Push-Location $scriptPath

# Colores para output
$colors = @{
    info   = "Cyan"
    ok     = "Green"
    warn   = "Yellow"
    error  = "Red"
}

function Write-Log {
    param([string]$Message, [string]$Type = "info")
    Write-Host $Message -ForegroundColor $colors[$Type]
}

Write-Log "═══════════════════════════════════════" "info"
Write-Log "       🚀 KOUX FLEXIBLE Server Starter" "info"
Write-Log "═══════════════════════════════════════" "info"

# Verificar que existe venv
if (-not (Test-Path ".\venv\Scripts\Activate.ps1")) {
    Write-Log "❌ ERROR: venv no encontrado" "error"
    Write-Log "   Ejecuta primero: python -m venv venv" "warn"
    Read-Host "   Presiona ENTER para salir"
    exit 1
}

# Activar venv
Write-Log "`n📦 Activando entorno virtual..." "info"
& .\venv\Scripts\Activate.ps1

# Verificar Python
$pythonVersion = python --version 2>&1
Write-Log "   ✓ $pythonVersion" "ok"

# Compilar CSS si fue modificado
Write-Log "`n🎨 Verificando CSS..." "info"
if ((Test-Path ".\static\css\styles.css") -and (Test-Path ".\static\css\output.css") -and
    ((Get-Item ".\static\css\styles.css").LastWriteTime -gt (Get-Item ".\static\css\output.css").LastWriteTime)) {
    Write-Log "   CSS modificado, recompilando..." "warn"
    npm run build:css
}
else {
    Write-Log "   ✓ CSS actualizado" "ok"
}

# Verificar y aplicar migraciones
Write-Log "`n🗄️  Aplicando migraciones pendientes..." "info"
python manage.py migrate
if ($LASTEXITCODE -ne 0) {
    Write-Log "   ❌ ERROR: Las migraciones fallaron. Revisa el mensaje arriba." "error"
    Write-Log "   ❌ El servidor NO se iniciara para evitar errores en runtime." "error"
    Read-Host "   Presiona ENTER para salir"
    Pop-Location
    exit 1
}
Write-Log "   ✓ Migraciones aplicadas correctamente" "ok"

# Generar certificado SSL si no existe
if (-not (Test-Path ".\ssl\cert.pem")) {
    Write-Log "`n🔐 Generando certificado SSL autofirmado..." "warn"
    python generate_ssl_cert.py
}

# Iniciar servidor HTTPS
Write-Log "`n🌐 Iniciando servidor en https://localhost:8000" "info"
Write-Log "   📝 Presiona Ctrl+C para detener" "info"
Write-Log "`n" "info"

python run_https.py

# Limpiar
Pop-Location
