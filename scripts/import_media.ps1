param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$MediaCommandArgs
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$python = Join-Path $repoRoot ".venv/Scripts/python.exe"

if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw "Project Python environment is missing. Run scripts/setup_backend.ps1."
}
if ($null -eq $MediaCommandArgs -or $MediaCommandArgs.Count -eq 0) {
    throw "Media command arguments are required."
}

Push-Location $repoRoot
try {
    & $python -m coframe_backend.media.cli @MediaCommandArgs
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
