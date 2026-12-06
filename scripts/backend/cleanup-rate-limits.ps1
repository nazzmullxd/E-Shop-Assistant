$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$Backend = Join-Path $ProjectRoot "backend"
$Python = Join-Path $Backend ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) { throw "Backend virtual environment not found. Run scripts/backend/setup.ps1 first." }
Push-Location $Backend
try {
    & $Python ".\scripts\cleanup_rate_limit_buckets.py" @args
    if ($LASTEXITCODE -ne 0) { throw "Rate-limit cleanup failed with exit code $LASTEXITCODE" }
}
finally { Pop-Location }
