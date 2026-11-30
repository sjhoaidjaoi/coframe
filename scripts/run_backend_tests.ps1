param(
    [switch]$Integration
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$python = Join-Path $repoRoot ".venv/Scripts/python.exe"

if (-not (Test-Path $python)) {
    throw "Project Python environment is missing. Run scripts/setup_backend.ps1."
}

Push-Location $repoRoot
try {
    if ($Integration) {
        $testEnv = Join-Path $repoRoot ".env.test"
        if (-not (Test-Path $testEnv)) {
            throw "Integration testing requires .env.test from scripts/setup_mysql.ps1."
        }
        $env:COFRAME_ENV_FILE = $testEnv
        $env:COFRAME_RUN_MYSQL_TESTS = "1"
    }
    & $python -m pytest @args
    exit $LASTEXITCODE
}
finally {
    Remove-Item Env:COFRAME_ENV_FILE -ErrorAction SilentlyContinue
    Remove-Item Env:COFRAME_RUN_MYSQL_TESTS -ErrorAction SilentlyContinue
    Pop-Location
}
