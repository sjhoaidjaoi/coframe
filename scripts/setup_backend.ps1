param(
    [switch]$Reinstall
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$uv = Join-Path $repoRoot ".tools/bin/uv.exe"
$pythonInstallDir = Join-Path $repoRoot ".tools/python"

if (-not (Test-Path $uv)) {
    throw "uv is missing at $uv. Follow docs/development/local-setup.md."
}

$env:UV_PYTHON_INSTALL_DIR = $pythonInstallDir
Push-Location $repoRoot
try {
    if ($Reinstall) {
        & $uv sync --locked --reinstall --link-mode copy
    }
    else {
        & $uv sync --locked --link-mode copy
    }
    if ($LASTEXITCODE -ne 0) {
        throw "uv sync failed with exit code $LASTEXITCODE"
    }
    & (Join-Path $repoRoot ".venv/Scripts/python.exe") -c "import fastapi, sqlalchemy, pymysql; print('backend-imports-ok')"
    if ($LASTEXITCODE -ne 0) {
        throw "backend import verification failed"
    }
}
finally {
    Pop-Location
}
