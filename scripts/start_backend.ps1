$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$python = Join-Path $repoRoot ".venv/Scripts/python.exe"

if (-not (Test-Path $python)) {
    throw "Project Python environment is missing. Run scripts/setup_backend.ps1."
}

Push-Location $repoRoot
try {
    & $python -m uvicorn coframe_backend.main:app --host 127.0.0.1 --port 8000
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
