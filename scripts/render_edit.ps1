param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]] $CommandArgs
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $repoRoot ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw "CoFrame Python environment is missing."
}

Push-Location $repoRoot
try {
    & $python -m coframe_backend.media.render_cli @CommandArgs
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
