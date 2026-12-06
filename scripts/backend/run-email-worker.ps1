$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "../..")).Path
$BackendDir = Join-Path $RepoRoot "backend"
$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"

if (-not (Test-Path $VenvPython)) {
    throw "Backend environment not found. Run .\scripts\backend\setup.ps1 first."
}

Push-Location $BackendDir
try {
    & $VenvPython -m app.workers.email_outbox_cli @args
    if ($LASTEXITCODE -ne 0) { throw "Email outbox worker exited with code $LASTEXITCODE." }
}
finally {
    Pop-Location
}
