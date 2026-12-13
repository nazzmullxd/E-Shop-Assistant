$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "../..")).Path
$BackendDir = Join-Path $RepoRoot "backend"
$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"

if (-not (Test-Path $VenvPython)) {
    throw "Create and activate backend/.venv as documented in docs/DEVELOPMENT.md."
}

Push-Location $BackendDir
try {
    & $VenvPython scripts/check_migration_state.py
    if ($LASTEXITCODE -ne 0) {
        throw "Database is not stamped with an Alembic baseline. Refusing to upgrade."
    }

    & $VenvPython -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) {
        throw "Alembic upgrade failed. Review the database error and migration file."
    }

    & $VenvPython scripts/verify_live_schema.py
    if ($LASTEXITCODE -ne 0) {
        throw "Migration command completed, but live schema verification detected drift."
    }
}
finally {
    Pop-Location
}
