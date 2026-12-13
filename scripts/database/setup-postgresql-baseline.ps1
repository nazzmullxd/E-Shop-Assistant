[CmdletBinding()]
param(
    [string]$DatabaseName = "eshop_assistant",
    [string]$DbUser = "postgres",
    [string]$HostName = "localhost",
    [int]$Port = 5432
)

$ErrorActionPreference = "Stop"

if ($DatabaseName -notmatch '^[a-z][a-z0-9_]{0,62}$') {
    throw "DatabaseName must start with a lowercase letter and contain only lowercase letters, digits, or underscores (max 63 characters)."
}

foreach ($commandName in @("psql", "createdb")) {
    if (-not (Get-Command $commandName -ErrorAction SilentlyContinue)) {
        throw "$commandName was not found in PATH. Add PostgreSQL's bin directory to PATH, then reopen PowerShell."
    }
}

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "../..")).Path
$Schema001 = Join-Path $ProjectRoot "database/postgresql/001_initial_schema.sql"
$Schema002 = Join-Path $ProjectRoot "database/postgresql/002_phase4_schema_hardening.sql"
$Validation = Join-Path $ProjectRoot "database/postgresql/003_phase4_validation.sql"

foreach ($file in @($Schema001, $Schema002, $Validation)) {
    if (-not (Test-Path $file)) {
        throw "Required SQL file not found: $file"
    }
}

Write-Host "Checking PostgreSQL connection..." -ForegroundColor Cyan
& psql -X -h $HostName -p $Port -U $DbUser -d postgres -v ON_ERROR_STOP=1 -c "SELECT version();"
if ($LASTEXITCODE -ne 0) {
    throw "Could not connect to PostgreSQL maintenance database 'postgres'."
}

$exists = (& psql -X -A -t -h $HostName -p $Port -U $DbUser -d postgres -v ON_ERROR_STOP=1 -c "SELECT 1 FROM pg_database WHERE datname = '$DatabaseName';").Trim()
if ($LASTEXITCODE -ne 0) {
    throw "Could not check whether database '$DatabaseName' exists."
}

if ($exists -ne "1") {
    Write-Host "Creating database '$DatabaseName'..." -ForegroundColor Cyan
    & createdb -h $HostName -p $Port -U $DbUser $DatabaseName
    if ($LASTEXITCODE -ne 0) {
        throw "Database creation failed."
    }
    $applyInitial = $true
}
else {
    $hasUsers = (& psql -X -A -t -h $HostName -p $Port -U $DbUser -d $DatabaseName -v ON_ERROR_STOP=1 -c "SELECT CASE WHEN to_regclass('public.users') IS NULL THEN 0 ELSE 1 END;").Trim()
    $hasProducts = (& psql -X -A -t -h $HostName -p $Port -U $DbUser -d $DatabaseName -v ON_ERROR_STOP=1 -c "SELECT CASE WHEN to_regclass('public.products') IS NULL THEN 0 ELSE 1 END;").Trim()
    if ($LASTEXITCODE -ne 0) {
        throw "Could not inspect existing target database."
    }

    if ($hasUsers -eq "1" -and $hasProducts -eq "1") {
        Write-Host "Existing Phase 3 schema detected. The initial schema will NOT be rerun." -ForegroundColor Yellow
        $applyInitial = $false
    }
    else {
        $objectCount = (& psql -X -A -t -h $HostName -p $Port -U $DbUser -d $DatabaseName -v ON_ERROR_STOP=1 -c "SELECT COUNT(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'public' AND c.relkind IN ('r','v','m','S','p');").Trim()
        if ($LASTEXITCODE -ne 0) {
            throw "Could not inspect existing database objects."
        }
        if ([int]$objectCount -gt 0) {
            throw "Database '$DatabaseName' contains objects but does not look like the expected Phase 3 schema. No changes were made. Use a new empty database or inspect it manually."
        }
        $applyInitial = $true
    }
}

if ($applyInitial) {
    Write-Host "Applying PostgreSQL initial schema (001)..." -ForegroundColor Cyan
    & psql -X -h $HostName -p $Port -U $DbUser -d $DatabaseName -v ON_ERROR_STOP=1 -f $Schema001
    if ($LASTEXITCODE -ne 0) {
        throw "Applying 001_initial_schema.sql failed. Review the PostgreSQL error output."
    }
}

Write-Host "Applying Phase 4 schema hardening (002)..." -ForegroundColor Cyan
& psql -X -h $HostName -p $Port -U $DbUser -d $DatabaseName -v ON_ERROR_STOP=1 -f $Schema002
if ($LASTEXITCODE -ne 0) {
    throw "Applying 002_phase4_schema_hardening.sql failed. No data import was performed. Review the PostgreSQL error output."
}

Write-Host "Running Phase 4 runtime validation (003)..." -ForegroundColor Cyan
& psql -X -h $HostName -p $Port -U $DbUser -d $DatabaseName -v ON_ERROR_STOP=1 -f $Validation
if ($LASTEXITCODE -ne 0) {
    throw "Phase 4 PostgreSQL validation failed. Review the reported missing objects or records."
}

Write-Host "Phase 4 PostgreSQL setup and clean-schema validation completed." -ForegroundColor Green
Write-Host "Database: $DatabaseName | Host: $HostName | Port: $Port | User: $DbUser"
