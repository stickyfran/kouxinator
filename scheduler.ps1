<#
.SYNOPSIS
    Koux Flexible Scheduled Tasks — ML Sync & Database Backup
.DESCRIPTION
    Script unificado para ejecución programada via Windows Task Scheduler.
    Diseñado para correr mientras la PC esté encendida.

    Uso directo:
        .\scheduler.ps1              # Ejecuta backup + ML sync
        .\scheduler.ps1 -BackupOnly  # Solo backup
        .\scheduler.ps1 -MLSyncOnly  # Solo ML sync

    Task Scheduler (como Admin):
        Register-ScheduledTask (ver plan 3.1-infraestructura.md)
#>

param(
    [switch]$BackupOnly,
    [switch]$MLSyncOnly
)

$ErrorActionPreference = "Continue"
$BASE = Split-Path -Parent -Path $MyInvocation.MyCommand.Definition
$VENV_PYTHON = "$BASE\venv\Scripts\python.exe"
$LOG_DIR = "$BASE\logs"
$TIMESTAMP_FORMAT = "yyyy-MM-dd HH:mm:ss"

# Asegurar que existe logs/
if (-not (Test-Path $LOG_DIR)) {
    New-Item -ItemType Directory -Path $LOG_DIR -Force | Out-Null
}

function Write-SchedulerLog {
    param([string]$Message, [string]$Type = "INFO")
    $ts = Get-Date -Format $TIMESTAMP_FORMAT
    "$ts [$Type] $Message" | Out-File -FilePath "$LOG_DIR\scheduler.log" -Append -Encoding utf8
    Write-Host "$ts [$Type] $Message"
}

Write-SchedulerLog "═══════════════════════════════════════" "START"
Write-SchedulerLog "Inicio de ejecución programada" "START"

# ── 1. Backup diario ─────────────────────────────────────────
if (-not $MLSyncOnly) {
    Write-SchedulerLog "Ejecutando backup_db.py..."
    $result = & $VENV_PYTHON "$BASE\backup_db.py" --rotate 7 2>&1
    if ($LASTEXITCODE -eq 0) {
        Write-SchedulerLog "Backup completado exitosamente" "OK"
    } else {
        Write-SchedulerLog "Error en backup: $result" "ERROR"
    }
}

# ── 2. ML Sync ──────────────────────────────────────────────
if (-not $BackupOnly) {
    Write-SchedulerLog "Ejecutando pull_ml_orders..."
    & $VENV_PYTHON "$BASE\manage.py" pull_ml_orders --limit 50 2>&1 | `
        Out-File "$LOG_DIR\cron_pull_ml_orders.log" -Append -Encoding utf8
    Write-SchedulerLog "pull_ml_orders finalizado (exit code: $LASTEXITCODE)"

    Write-SchedulerLog "Ejecutando sync_ml_statuses..."
    & $VENV_PYTHON "$BASE\manage.py" sync_ml_statuses 2>&1 | `
        Out-File "$LOG_DIR\cron_sync_ml_statuses.log" -Append -Encoding utf8
    Write-SchedulerLog "sync_ml_statuses finalizado (exit code: $LASTEXITCODE)"

    Write-SchedulerLog "Ejecutando sync_ml_claims..."
    & $VENV_PYTHON "$BASE\manage.py" sync_ml_claims 2>&1 | `
        Out-File "$LOG_DIR\cron_sync_ml_claims.log" -Append -Encoding utf8
    Write-SchedulerLog "sync_ml_claims finalizado (exit code: $LASTEXITCODE)"
}

Write-SchedulerLog "Fin de ejecución programada" "END"
Write-SchedulerLog "═══════════════════════════════════════" "END"
