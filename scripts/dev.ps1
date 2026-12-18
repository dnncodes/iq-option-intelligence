<#
.SYNOPSIS
    Start the backend API and the frontend dev server with one command.

.DESCRIPTION
    Run from anywhere:   .\scripts\dev.ps1
    Stop both:           .\scripts\dev.ps1 -Stop
    Logs are written to .run\logs\.

    Each process is stopped as a whole tree. The Windows virtualenv launches a child
    python.exe, and stopping only the parent would leave the API running.
#>
[CmdletBinding()]
param(
    [switch]$Stop,
    [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"
$root        = Split-Path -Parent $PSScriptRoot
$runDir      = Join-Path $root ".run"
$logDir      = Join-Path $runDir "logs"
$pidFile     = Join-Path $runDir "pids.json"
$backendDir  = Join-Path $root "backend"
$frontendDir = Join-Path $root "frontend"
$python      = Join-Path $backendDir ".venv\Scripts\python.exe"
$apiUrl      = "http://127.0.0.1:8000/api/health"
$webUrl      = "http://localhost:5173/"

function Stop-Services {
    if (-not (Test-Path $pidFile)) { Write-Host "Nothing to stop."; return }
    $saved = Get-Content $pidFile -Raw | ConvertFrom-Json
    foreach ($name in "backend", "frontend") {
        $id = $saved.$name
        if (-not $id) { continue }
        # /T stops the whole process tree; /F forces it. A missing process is not an error.
        & taskkill.exe /PID $id /T /F *> $null
        if ($LASTEXITCODE -eq 0) { Write-Host "Stopped $name (PID $id)" }
        else { Write-Host "$name was not running (PID $id)" }
    }
    Remove-Item $pidFile -Force
}

function Wait-Until([string]$url, [int]$seconds) {
    $deadline = (Get-Date).AddSeconds($seconds)
    while ((Get-Date) -lt $deadline) {
        try {
            $null = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 2
            return $true
        } catch {
            Start-Sleep -Milliseconds 500
        }
    }
    return $false
}

if ($Stop) { Stop-Services; exit 0 }

# Check the setup before starting anything, with a clear next step for each problem.
if (-not (Test-Path $python)) {
    throw "Backend is not set up. Run: cd backend; python -m venv .venv; .\.venv\Scripts\python.exe -m pip install -e ."
}
if (-not (Test-Path (Join-Path $frontendDir "node_modules"))) {
    throw "Frontend is not set up. Run: cd frontend; npm install"
}
if (Test-Path $pidFile) {
    throw "Already running. Stop it first with: .\scripts\dev.ps1 -Stop"
}

New-Item -ItemType Directory -Force -Path $logDir | Out-Null

$api = Start-Process -FilePath $python `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000" `
    -WorkingDirectory $backendDir `
    -RedirectStandardOutput (Join-Path $logDir "backend.log") `
    -RedirectStandardError (Join-Path $logDir "backend.err.log") `
    -WindowStyle Hidden -PassThru

# npm.ps1 is blocked by the default PowerShell execution policy, so npm runs through cmd.
$web = Start-Process -FilePath "cmd.exe" -ArgumentList "/c", "npm run dev" `
    -WorkingDirectory $frontendDir `
    -RedirectStandardOutput (Join-Path $logDir "frontend.log") `
    -RedirectStandardError (Join-Path $logDir "frontend.err.log") `
    -WindowStyle Hidden -PassThru

@{ backend = $api.Id; frontend = $web.Id } | ConvertTo-Json | Set-Content -Path $pidFile -Encoding utf8

$apiReady = Wait-Until $apiUrl 30
$webReady = Wait-Until $webUrl 60

Write-Host ""
Write-Host ("Backend API   : {0}  ({1})" -f "http://127.0.0.1:8000", $(if ($apiReady) { "ready" } else { "NOT READY, see $logDir\backend.err.log" }))
Write-Host ("Frontend      : {0}  ({1})" -f $webUrl, $(if ($webReady) { "ready" } else { "NOT READY, see $logDir\frontend.err.log" }))
Write-Host "Logs          : $logDir"
Write-Host "Stop both     : .\scripts\dev.ps1 -Stop"

if ($apiReady -and $webReady -and -not $NoBrowser) { Start-Process $webUrl }
