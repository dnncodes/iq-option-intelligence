<#
.SYNOPSIS
    Start the backend API and the frontend dev server with one command.

.DESCRIPTION
    Run the app:                 .\scripts\dev.ps1
    Run the app and record data: .\scripts\dev.ps1 -Record
    Run the built app (one process, http://127.0.0.1:8000): .\scripts\dev.ps1 -Production
    Run every engine: .\scripts\dev.ps1 -Production -Record -Emit -Notify -Paper
    Stop everything:             .\scripts\dev.ps1 -Stop
    Logs are written to .run\logs\.

    -Emit re-runs the signal emitter every 6 hours. A run takes about 11 minutes and needs about 1 GB free, so on a small machine it can starve the recorder while it runs.
    A disk guard starts with any engine and stops them all if a drive falls below 500 MB free.
    -Paper starts the paper-money trader. It opens simulated trades on the emitter's signal and
    settles them from stored candles. It never contacts IQ Option or a broker. It needs an emitter
    run (-Emit, or app.evaluation.emit) to have written docs\signals\latest-signal.json.
    -Notify starts the Telegram notifier. It posts the live Strategy 1 signal and its result to
    the chat in .env when TELEGRAM_ENABLED=true, and is a dry run otherwise.

    -Record starts the market recorder, which fetches live one-second bars from IQ Option
    into backend\data\iq_intelligence.db. It needs IQ_SSID in .env. Let it run for as
    long as you want data; Strategy 1 needs about 39 uninterrupted minutes.

    Each process is stopped as a whole tree. The Windows virtualenv launches a child
    python.exe, and stopping only the parent would leave the API running.
#>
[CmdletBinding()]
param(
    [switch]$Stop,
    [switch]$Record,
    [switch]$Production,
    [switch]$Emit,
    [switch]$Notify,
    [switch]$Paper,
    [switch]$Shadow,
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
$webUrl      = if ($Production) { "http://127.0.0.1:8000/" } else { "http://localhost:5173/" }

# Returns the process with this PID only when it is still a process started from this project.
# Windows reuses PIDs, so a stale entry in pids.json can name an unrelated program; that one is left alone.
function Get-ProjectProcess($id) {
    if (-not $id) { return $null }
    $proc = Get-CimInstance Win32_Process -Filter "ProcessId=$id" -ErrorAction SilentlyContinue
    if ($proc -and $proc.CommandLine -and
        $proc.CommandLine.IndexOf($root, [System.StringComparison]::OrdinalIgnoreCase) -ge 0) {
        return $proc
    }
    return $null
}

function Stop-Services {
    if (-not (Test-Path $pidFile)) { Write-Host "Nothing to stop."; return }
    $saved = Get-Content $pidFile -Raw | ConvertFrom-Json
    # The disk guard is last: it runs this script itself, so it stops everything before itself.
    foreach ($name in "paper", "notifier", "emitter", "shadow", "recorder", "backend", "frontend", "guard") {
        $id = $saved.$name
        if (-not $id) { continue }
        if (-not (Get-ProjectProcess $id)) {
            Write-Host "$name was not running (PID $id); nothing stopped"
            continue
        }
        # /T stops the whole process tree; /F forces it.
        & taskkill.exe /PID $id /T /F *> $null
        if ($LASTEXITCODE -eq 0) { Write-Host "Stopped $name (PID $id)" }
        else { Write-Host "$name could not be stopped (PID $id)" -ForegroundColor Yellow }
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
    $recorded = Get-Content $pidFile -Raw | ConvertFrom-Json
    $live = @($recorded.PSObject.Properties | Where-Object { Get-ProjectProcess $_.Value })
    if ($live.Count -gt 0) {
        Write-Host "Already running. Stop it first with: .\scripts\dev.ps1 -Stop" -ForegroundColor Red
        exit 1  # not a throw: the trap below would stop the services that are running
    }
    # Every recorded process has exited: the file is left over from a run that ended.
    Write-Host "Removing stale .run\pids.json: none of its processes is still running." -ForegroundColor Yellow
    Remove-Item $pidFile -Force
}
if ($Record) {
    # Check that the key is present without printing its value.
    $envFile = Join-Path $root ".env"
    $hasSsid = (Test-Path $envFile) -and ((Get-Content $envFile) -match '^IQ_SSID=\S+')
    if (-not $hasSsid) {
        throw "Recording needs IQ_SSID in .env (see the setup guide). Nothing was started."
    }
}

if ($Notify) {
    # Check that the bot settings are present without printing their values.
    $envFile = Join-Path $root ".env"
    $hasBot = (Test-Path $envFile) -and ((Get-Content $envFile) -match '^TELEGRAM_BOT_TOKEN=\S+') -and ((Get-Content $envFile) -match '^TELEGRAM_CHAT_ID=\S+')
    if (-not $hasBot) { throw "-Notify needs TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in .env. Nothing was started." }
}

New-Item -ItemType Directory -Force -Path $logDir | Out-Null

# Port ownership, checked BEFORE the trap below: refuse to start when another process already holds
# the API port. Stopping here would not touch anything, so already-running services stay up.
$listener = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue |
    Select-Object -First 1
if ($listener) {
    $owner = Get-CimInstance Win32_Process -Filter "ProcessId=$($listener.OwningProcess)" `
        -ErrorAction SilentlyContinue
    Write-Host ("Port 8000 is already in use by PID $($listener.OwningProcess) " +
                "($($owner.ExecutablePath)). Run .\scripts\dev.ps1 -Stop first.") -ForegroundColor Red
    exit 1
}

# Every PID is saved the moment its process starts, so -Stop always finds everything. If anything
# fails after this point, what was already started is stopped, never left running unseen.
$state = @{}
function Save-State { $state | ConvertTo-Json | Set-Content -Path $pidFile -Encoding utf8 }
# Only what this run started is stopped on failure; $state exists only once startup begins.
trap { Write-Host "Start failed: $_" -ForegroundColor Red; if ($state) { Stop-Services }; break }

$api = Start-Process -FilePath $python `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000" `
    -WorkingDirectory $backendDir `
    -RedirectStandardOutput (Join-Path $logDir "backend.log") `
    -RedirectStandardError (Join-Path $logDir "backend.err.log") `
    -WindowStyle Hidden -PassThru
$state.backend = $api.Id; Save-State

# -Production serves the built frontend from the API itself, so no dev server is started.
# npm.ps1 is blocked by the default PowerShell execution policy, so npm runs through cmd.
if ($Production -and -not (Test-Path (Join-Path $frontendDir "dist\index.html"))) {
    Write-Host "No frontend build found. Building it once..."
    Push-Location $frontendDir
    & cmd.exe /c "npm run build"
    Pop-Location
    if (-not (Test-Path (Join-Path $frontendDir "dist\index.html"))) { throw "Frontend build failed." }
}
# Vite proxies /api to the backend. Start it only after the API answers, or the first
# requests fail with ECONNREFUSED.
if (-not $Production) {
    if (-not (Wait-Until $apiUrl 30)) { Write-Host "Backend API has not answered yet; starting the frontend anyway. See $logDir\backend.err.log" -ForegroundColor Yellow }
}
$web = if ($Production) { $null } else { Start-Process -FilePath "cmd.exe" -ArgumentList "/c", "npm run dev" `
    -WorkingDirectory $frontendDir `
    -RedirectStandardOutput (Join-Path $logDir "frontend.log") `
    -RedirectStandardError (Join-Path $logDir "frontend.err.log") `
    -WindowStyle Hidden -PassThru }

if ($web) { $state.frontend = $web.Id; Save-State }
if ($Record) {
    $rec = Start-Process -FilePath $python `
        -ArgumentList "-m", "app.recorder", "--health-interval", "300" `
        -WorkingDirectory $backendDir `
        -RedirectStandardOutput (Join-Path $logDir "recorder.log") `
        -RedirectStandardError (Join-Path $logDir "recorder.err.log") `
        -WindowStyle Hidden -PassThru
    $state.recorder = $rec.Id; Save-State
}
if ($Emit) {
    # One run now, then one every 6 hours. The loop's whole process tree is stopped by -Stop.
    $loop = "while (`$true) { & '$python' -m app.evaluation.emit; Start-Sleep -Seconds 21600 }"
    $emitProc = Start-Process -FilePath "powershell.exe" -ArgumentList "-NoProfile", "-Command", $loop `
        -WorkingDirectory $backendDir `
        -RedirectStandardOutput (Join-Path $logDir "emitter.log") `
        -RedirectStandardError (Join-Path $logDir "emitter.err.log") `
        -WindowStyle Hidden -PassThru
    $state.emitter = $emitProc.Id; Save-State
}
if ($Notify) {
    $note = Start-Process -FilePath $python `
        -ArgumentList "-m", "app.notify" `
        -WorkingDirectory $backendDir `
        -RedirectStandardOutput (Join-Path $logDir "notifier.log") `
        -RedirectStandardError (Join-Path $logDir "notifier.err.log") `
        -WindowStyle Hidden -PassThru
    $state.notifier = $note.Id; Save-State
}
if ($Shadow) {
    # Records candidate signals and settles them. It never posts. Each start overwrites
    # shadow.log, as the other services do.
    $sh = Start-Process -FilePath $python `
        -ArgumentList "-m", "app.shadow", "--poll", "30" `
        -WorkingDirectory $backendDir `
        -RedirectStandardOutput (Join-Path $logDir "shadow.log") `
        -RedirectStandardError (Join-Path $logDir "shadow.err.log") `
        -WindowStyle Hidden -PassThru
    $state.shadow = $sh.Id; Save-State
}
if ($Paper) {
    $paperProc = Start-Process -FilePath $python `
        -ArgumentList "-m", "app.paper", "--poll", "30" `
        -WorkingDirectory $backendDir `
        -RedirectStandardOutput (Join-Path $logDir "paper.log") `
        -RedirectStandardError (Join-Path $logDir "paper.err.log") `
        -WindowStyle Hidden -PassThru
    $state.paper = $paperProc.Id; Save-State
}
if ($Record -or $Emit -or $Notify -or $Paper -or $Shadow) {
    $guard = Start-Process -FilePath "powershell.exe" `
        -ArgumentList "-NoProfile", "-File", (Join-Path $PSScriptRoot "disk-guard.ps1") `
        -RedirectStandardOutput (Join-Path $logDir "disk-guard.out.log") `
        -RedirectStandardError (Join-Path $logDir "disk-guard.err.log") `
        -WindowStyle Hidden -PassThru
    $state.guard = $guard.Id; Save-State
}

$apiReady = Wait-Until $apiUrl 30
$webReady = if ($Production) { $apiReady } else { Wait-Until $webUrl 60 }

Write-Host ""
Write-Host ("Backend API   : {0}  ({1})" -f "http://127.0.0.1:8000", $(if ($apiReady) { "ready" } else { "NOT READY, see $logDir\backend.err.log" }))
Write-Host ("Frontend      : {0}  ({1})" -f $webUrl, $(if ($webReady) { "ready" } else { "NOT READY, see $logDir\frontend.err.log" }))
if ($Emit) { Write-Host "Emitter       : running now and every 6 hours, log in $logDir\emitter.log" }
if ($Notify) { Write-Host "Notifier      : running, log in $logDir\notifier.log" }
if ($Record) { Write-Host "Recorder      : running, health lines every 5 minutes in $logDir\recorder.log" }
if ($Shadow) { Write-Host "Shadow        : running, log in $logDir\shadow.log (records only, never posts)" }
Write-Host "Logs          : $logDir"
Write-Host "Stop both     : .\scripts\dev.ps1 -Stop"

if ($apiReady -and $webReady -and -not $NoBrowser) { Start-Process $webUrl }
