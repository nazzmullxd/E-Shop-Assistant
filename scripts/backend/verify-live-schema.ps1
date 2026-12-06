[CmdletBinding()]
param(
    [switch]$Phase4Baseline
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "../..")).Path
$BackendDir = Join-Path $RepoRoot "backend"
$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"

if (-not (Test-Path $VenvPython)) {
    throw "Backend environment not found. Run .\scripts\backend\setup.ps1 first."
}

Push-Location $BackendDir
try {
    if ($Phase4Baseline) {
        & $VenvPython scripts/verify_live_schema.py --phase4-baseline
    } else {
        & $VenvPython scripts/verify_live_schema.py
    }
    if ($LASTEXITCODE -ne 0) { throw "Live PostgreSQL schema verification failed." }
}
finally {
    Pop-Location
}
