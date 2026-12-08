param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$ShotDatasetArgs
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$python = Join-Path $repoRoot ".venv/Scripts/python.exe"

if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw "Project Python environment is missing. Run scripts/setup_backend.ps1."
}
if ($null -eq $ShotDatasetArgs -or $ShotDatasetArgs.Count -eq 0) {
    throw "A shot-dataset command is required."
}

Push-Location $repoRoot
try {
    & $python -m coframe_evaluation.shot_dataset.cli @ShotDatasetArgs
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
