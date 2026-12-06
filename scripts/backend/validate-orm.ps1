$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "../..")).Path
$BackendDir = Join-Path $RepoRoot "backend"
$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"

if (Test-Path $VenvPython) {
    $Python = $VenvPython
} else {
    $Python = "python"
}

Push-Location $BackendDir
try {
    & $Python scripts/validate_orm_schema.py
    if ($LASTEXITCODE -ne 0) {
        throw "ORM/DDL validation failed. See output above."
    }
}
finally {
    Pop-Location
}

Write-Host "ORM schema validation completed." -ForegroundColor Green
