[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$Recipient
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
    & $VenvPython scripts/smtp_probe.py $Recipient --confirm-send
    if ($LASTEXITCODE -ne 0) { throw "SMTP probe failed." }
}
finally {
    Pop-Location
}
