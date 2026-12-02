$ErrorActionPreference = "Stop"

& (Join-Path $PSScriptRoot "check_phase00_docs.ps1") -Mode Current
exit $LASTEXITCODE
