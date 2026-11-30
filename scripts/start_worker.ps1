param(
    [switch]$Once
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$python = Join-Path $repoRoot ".venv/Scripts/python.exe"

if (-not (Test-Path $python)) {
    throw "Project Python environment is missing. Run scripts/setup_backend.ps1."
}

$arguments = @("-m", "coframe_backend.worker.main")
if ($Once) {
    $arguments += "--once"
}

Push-Location $repoRoot
try {
    & $python @arguments
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
