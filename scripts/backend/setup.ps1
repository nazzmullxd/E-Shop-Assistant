$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "../..")).Path
$BackendDir = Join-Path $RepoRoot "backend"
$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"

$PythonVersion = & python -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
if ($LASTEXITCODE -ne 0) {
    throw "Python was not found. Install Python 3.11, 3.12 or 3.13 and add it to PATH."
}
$VersionParts = $PythonVersion.Split('.')
$MinorVersion = [int]$VersionParts[1]
if ([int]$VersionParts[0] -ne 3 -or $MinorVersion -lt 11 -or $MinorVersion -gt 13) {
    throw "Python 3.11–3.13 is required. Detected Python $PythonVersion."
}

if (-not (Test-Path $VenvPython)) {
    Write-Host "Creating backend virtual environment..." -ForegroundColor Cyan
    Push-Location $BackendDir
    try {
        python -m venv .venv
    }
    finally {
        Pop-Location
    }
}

if (-not (Test-Path $VenvPython)) {
    throw "Could not create backend virtual environment. Confirm Python 3.11–3.13 is installed."
}

Write-Host "Installing backend dependencies..." -ForegroundColor Cyan
Push-Location $BackendDir
try {
    & $VenvPython -m pip install --upgrade pip
    & $VenvPython -m pip install -e ".[dev]"
}
finally {
    Pop-Location
}

$EnvFile = Join-Path $BackendDir ".env"
if (-not (Test-Path $EnvFile)) {
    Copy-Item (Join-Path $BackendDir ".env.example") $EnvFile
    Write-Host "Created backend/.env. Edit DATABASE_URL before running readiness checks." -ForegroundColor Yellow
}

Write-Host "Backend Part 1 setup completed." -ForegroundColor Green
