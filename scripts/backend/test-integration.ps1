$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "../..")).Path
$BackendDir = Join-Path $RepoRoot "backend"
$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"

if (-not (Test-Path $VenvPython)) {
    throw "Backend environment not found. Run .\scripts\backend\setup.ps1 first."
}
& $VenvPython (Join-Path $RepoRoot "scripts/acceptance/acceptance.py") --stage integration
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
