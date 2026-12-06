$ErrorActionPreference = "Stop"
$backendPath = Join-Path $PSScriptRoot "..\..\backend"

Push-Location $backendPath
try {
    python .\scripts\bootstrap_super_admin.py
    if ($LASTEXITCODE -ne 0) {
        throw "Super Admin bootstrap failed with exit code $LASTEXITCODE."
    }
}
finally {
    Pop-Location
}
