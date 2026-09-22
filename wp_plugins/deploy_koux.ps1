# Deploy script for Prontera Plugin to Koux Production FTP
$ErrorActionPreference = "Stop"

$ftpHost = "46.202.145.173" # Hostinger origin IP for ftp.koux.com.ar (bypasses Cloudflare proxy)
$ftpUser = "u195825958.temporal207"
$ftpPass = "Temporal207"
$remoteBase = "ftp://$ftpHost/wp-content/plugins/prontera-plugin"

$localPluginDir = (Join-Path $PSScriptRoot "prontera-plugin")

if (-not (Test-Path $localPluginDir)) {
    Write-Error "Local directory not found: $localPluginDir"
    exit 1
}

Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host "  PROD DEPLOY: PRONTERA PLUGIN -> KOUX.COM.AR" -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host "Local dir: $localPluginDir"
Write-Host "Remote dir: $remoteBase"
Write-Host "User: $ftpUser"
Write-Host ""

function Ensure-FtpDirectory {
    param([string]$dirUri, [System.Net.NetworkCredential]$cred)
    try {
        $req = [System.Net.FtpWebRequest]::Create($dirUri)
        $req.Credentials = $cred
        $req.Method = [System.Net.WebRequestMethods+Ftp]::MakeDirectory
        $req.UsePassive = $true
        $req.KeepAlive = $false
        $req.Timeout = 15000
        $res = $req.GetResponse()
        $res.Close()
        Write-Host "Created remote directory: $dirUri" -ForegroundColor DarkGray
    } catch {
        # Already exists or parent handled
    }
}

$cred = New-Object System.Net.NetworkCredential($ftpUser, $ftpPass)

Ensure-FtpDirectory -dirUri $remoteBase -cred $cred
Ensure-FtpDirectory -dirUri "$remoteBase/includes" -cred $cred
Ensure-FtpDirectory -dirUri "$remoteBase/templates" -cred $cred

$files = Get-ChildItem -Path $localPluginDir -Recurse -File | Where-Object {
    $_.Extension -notin @('.bak', '.tmp', '.swp') -and $_.Name -notin @('.DS_Store')
}

$total = $files.Count
$idx = 0
$uploadedBytes = 0
$stopwatch = [System.Diagnostics.Stopwatch]::StartNew()

foreach ($file in $files) {
    $idx++
    $relPath = $file.FullName.Substring($localPluginDir.Length).TrimStart('\', '/') -replace '\\', '/'
    $targetUri = "$remoteBase/$relPath"
    $fileBytes = [System.IO.File]::ReadAllBytes($file.FullName)
    $sizeKb = [math]::Round($fileBytes.Length / 1KB, 1)

    Write-Host "[$idx/$total] Uploading $relPath ($sizeKb KB)... " -NoNewline

    $fileTimer = [System.Diagnostics.Stopwatch]::StartNew()
    $req = [System.Net.FtpWebRequest]::Create($targetUri)
    $req.Credentials = $cred
    $req.Method = [System.Net.WebRequestMethods+Ftp]::UploadFile
    $req.UsePassive = $true
    $req.UseBinary = $true
    $req.KeepAlive = $false
    $req.Timeout = 30000
    $req.ContentLength = $fileBytes.Length

    $stream = $req.GetRequestStream()
    $stream.Write($fileBytes, 0, $fileBytes.Length)
    $stream.Close()

    $res = $req.GetResponse()
    $res.Close()
    $fileTimer.Stop()

    $uploadedBytes += $fileBytes.Length
    Write-Host "OK ($([math]::Round($fileTimer.Elapsed.TotalSeconds, 2))s)" -ForegroundColor Green
}

$stopwatch.Stop()
$totalMb = [math]::Round($uploadedBytes / 1MB, 2)
$totalSec = [math]::Round($stopwatch.Elapsed.TotalSeconds, 2)

Write-Host ""
Write-Host "==========================================================" -ForegroundColor Green
Write-Host "  DEPLOY EXITOSO EN KOUX.COM.AR" -ForegroundColor Green
Write-Host "  Archivos subidos: $total ($totalMb MB) en $totalSec s" -ForegroundColor Green
Write-Host "==========================================================" -ForegroundColor Green
