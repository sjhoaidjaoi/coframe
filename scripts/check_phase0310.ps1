param(
    [switch]$Integration,
    [string]$Output
)

$ErrorActionPreference = "Stop"

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$python = Join-Path $repoRoot ".venv/Scripts/python.exe"

if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw "Project Python environment is missing. Run scripts/setup_backend.ps1."
}

Push-Location $repoRoot
try {
    $arguments = @("scripts/run_phase0310_checks.py")
    if ($Integration) {
        $arguments += "--integration"
    }
    if ($Output) {
        $arguments += @("--output", $Output)
    }
    & $python @arguments
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}

