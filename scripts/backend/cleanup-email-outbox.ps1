[CmdletBinding()]
param(
    [int]$RetentionDays = 90,
    [switch]$Apply
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "../..")).Path
$BackendDir = Join-Path $RepoRoot "backend"
$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    throw "Backend environment not found. Run .\scripts\backend\setup.ps1 first."
}
Push-Location $BackendDir
try {
    $Arguments = @("scripts/cleanup_email_outbox.py", "--retention-days", "$RetentionDays")
    if ($Apply) { $Arguments += "--apply" }
    & $VenvPython @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Email outbox cleanup failed." }
}
finally {
    Pop-Location
}
