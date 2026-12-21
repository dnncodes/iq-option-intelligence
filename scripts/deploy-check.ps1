<#
.SYNOPSIS
    Run every check that must pass before a deploy, then build the frontend.

.DESCRIPTION
    .\scripts\deploy-check.ps1

    Stops at the first failing step and exits non-zero. Nothing here connects to IQ Option,
    reads .env values aloud or writes to the database.
#>
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$py   = Join-Path $root "backend\.venv\Scripts\python.exe"

function Step([string]$name, [scriptblock]$body) {
    Write-Host "==> $name"
    & $body
    if ($LASTEXITCODE -ne 0) { Write-Host "FAILED: $name" -ForegroundColor Red; exit 1 }
}

Push-Location (Join-Path $root "backend")
Step "backend lint"  { & $py -m ruff check app tests }
Step "backend tests" { & $py -m pytest -q }
Pop-Location

Push-Location (Join-Path $root "frontend")
Step "frontend types" { npx tsc -p tsconfig.app.json --noEmit }
Step "frontend lint"  { npm run lint }
Step "frontend tests" { npm test }
Step "frontend audit (runtime dependencies)" { npm audit --omit=dev --audit-level=high }
Step "frontend build" { npm run build }
Pop-Location

Write-Host "All checks passed. Start the app: cd backend; .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000" -ForegroundColor Green
