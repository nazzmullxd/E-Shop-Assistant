$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "../..")).Path
$BackendDir = Join-Path $RepoRoot "backend"
$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"

if (-not (Test-Path $VenvPython)) {
    throw "Backend environment not found. Run .\scripts\backend\setup.ps1 first."
}

Push-Location $BackendDir
try {
    & $VenvPython -m alembic current
    if ($LASTEXITCODE -ne 0) { throw "Could not read current Alembic revision." }
    & $VenvPython -m alembic history
    if ($LASTEXITCODE -ne 0) { throw "Could not read Alembic migration history." }
}
finally {
    Pop-Location
}
