$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "../..")).Path
$BackendDir = Join-Path $RepoRoot "backend"
$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"

if (-not (Test-Path $VenvPython)) {
    throw "Backend environment not found. Run .\scripts\backend\setup.ps1 first."
}

Write-Host "This operation verifies the live PostgreSQL schema before recording the Phase 4 baseline." -ForegroundColor Cyan
Write-Host "It does not create or alter application tables, but it does create Alembic's version marker." -ForegroundColor Yellow

Push-Location $BackendDir
try {
    & $VenvPython scripts/stamp_baseline.py
    if ($LASTEXITCODE -ne 0) { throw "Baseline verification/stamping failed. No baseline was recorded unless the script reported success." }
}
finally {
    Pop-Location
}
