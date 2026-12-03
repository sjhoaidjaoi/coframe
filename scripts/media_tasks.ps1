param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$CommandArgs
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$python = Join-Path $repoRoot ".venv/Scripts/python.exe"
Push-Location $repoRoot
try {
    & $python -m coframe_backend.media.task_cli @CommandArgs
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
