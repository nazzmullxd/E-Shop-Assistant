[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "../..")).Path
$BackendDir = Join-Path $RepoRoot "backend"
$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"
$AcceptanceDir = Join-Path $RepoRoot "scripts/acceptance"
$AcceptanceRunner = Join-Path $AcceptanceDir "acceptance.py"

if (-not (Test-Path $VenvPython)) {
    throw "Create and activate backend/.venv as documented in docs/DEVELOPMENT.md."
}
# The canonical runner owns target validation and rejects skipped integrations.
& $VenvPython -c "import sys, os; sys.path.insert(0, sys.argv[1]); from acceptance import integration_target; sys.exit(0 if integration_target(os.environ) else 1)" $AcceptanceDir
if ($LASTEXITCODE -ne 0) {
    throw "Set TEST_DATABASE_URL to a disposable PostgreSQL test-named database without query options and CONFIRM_DISPOSABLE_TEST_DATABASE=YES."
}

$PreviousDatabaseUrl = $env:DATABASE_URL
try {
    $env:DATABASE_URL = $env:TEST_DATABASE_URL
    Push-Location $BackendDir
    try {
        & $VenvPython scripts/check_migration_state.py
        if ($LASTEXITCODE -ne 0) {
            throw "Migration state check failed. Do not stamp an unverified database."
        }
        & $VenvPython -m alembic upgrade head
        if ($LASTEXITCODE -ne 0) {
            throw "Alembic upgrade failed."
        }
        & $VenvPython scripts/verify_live_schema.py
        if ($LASTEXITCODE -ne 0) {
            throw "Live PostgreSQL schema verification failed."
        }
    }
    finally { Pop-Location }

    & $VenvPython $AcceptanceRunner --stage backend
    if ($LASTEXITCODE -ne 0) {
        throw "Backend regression or static ORM/DDL checks failed."
    }
    & $VenvPython $AcceptanceRunner --stage integration
    if ($LASTEXITCODE -ne 0) {
        throw "PostgreSQL integration tests failed or did not all execute."
    }
}
finally {
    if ($null -eq $PreviousDatabaseUrl) {
        Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
    } else {
        $env:DATABASE_URL = $PreviousDatabaseUrl
    }
}

Write-Host "Database and backend acceptance checks completed. SMTP delivery is probed separately." -ForegroundColor Green
