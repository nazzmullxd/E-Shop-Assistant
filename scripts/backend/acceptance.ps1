[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "../..")).Path
$BackendDir = Join-Path $RepoRoot "backend"
$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"

if (-not (Test-Path $VenvPython)) {
    throw "Backend environment not found. Run .\scripts\backend\setup.ps1 first."
}
if ([string]::IsNullOrWhiteSpace($env:TEST_DATABASE_URL)) {
    throw "Set TEST_DATABASE_URL to a disposable PostgreSQL test database."
}
if ($env:CONFIRM_DISPOSABLE_TEST_DATABASE -ne "YES") {
    throw "Set CONFIRM_DISPOSABLE_TEST_DATABASE=YES only after confirming the target database is disposable."
}
if ($env:TEST_DATABASE_URL -notmatch "/([^/?]+)(\?.*)?$") {
    throw "TEST_DATABASE_URL must include a database name."
}
$DatabaseName = $Matches[1]
if ($DatabaseName -notmatch "(?i)test") {
    throw "Safety check: TEST_DATABASE_URL database name must include 'test'. Detected '$DatabaseName'."
}

# Validate through the same target policy as the cross-platform integration runner.
& $VenvPython -c "import sys, os; sys.path.insert(0, sys.argv[1]); from acceptance import integration_target; sys.exit(0 if integration_target(os.environ) else 1)" (Join-Path $RepoRoot "scripts/acceptance")
if ($LASTEXITCODE -ne 0) { throw "Invalid disposable PostgreSQL test target." }

$PreviousDatabaseUrl = $env:DATABASE_URL
try {
    # Force all Alembic and live-schema commands to target TEST_DATABASE_URL.
    $env:DATABASE_URL = $env:TEST_DATABASE_URL
    Push-Location $BackendDir
    try {
        Write-Host "[1/6] Checking that the disposable database has an adopted Phase 4 baseline..." -ForegroundColor Cyan
        & $VenvPython scripts/check_migration_state.py
        if ($LASTEXITCODE -ne 0) { throw "Migration state check failed. Do not stamp an unverified database." }

        Write-Host "[2/6] Applying reviewed Alembic migrations to head..." -ForegroundColor Cyan
        & $VenvPython -m alembic upgrade head
        if ($LASTEXITCODE -ne 0) { throw "Alembic upgrade failed." }

        Write-Host "[3/6] Comparing the live PostgreSQL schema with all ORM metadata..." -ForegroundColor Cyan
        & $VenvPython scripts/verify_live_schema.py
        if ($LASTEXITCODE -ne 0) { throw "Live PostgreSQL schema verification failed." }

        Write-Host "[4/6] Running static ORM/DDL contract validation..." -ForegroundColor Cyan
        & $VenvPython scripts/validate_orm_schema.py
        if ($LASTEXITCODE -ne 0) { throw "ORM/DDL contract validation failed." }

        Write-Host "[5/6] Running the Python unit/API suite (excluding integration tests)..." -ForegroundColor Cyan
        & $VenvPython -m pytest -q -m "not integration"
        if ($LASTEXITCODE -ne 0) { throw "Python unit/API tests failed." }

        Write-Host "[6/6] Running opt-in PostgreSQL integration tests..." -ForegroundColor Cyan
        & $VenvPython -m pytest -m integration -v
        if ($LASTEXITCODE -ne 0) { throw "PostgreSQL integration tests failed." }
    }
    finally {
        Pop-Location
    }
}
finally {
    if ($null -eq $PreviousDatabaseUrl) {
        Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
    } else {
        $env:DATABASE_URL = $PreviousDatabaseUrl
    }
}

Write-Host "Phase 6 database/security acceptance checks completed. SMTP provider delivery must be probed separately." -ForegroundColor Green
