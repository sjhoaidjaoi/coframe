param(
    [Parameter(Mandatory = $true)][string]$MediaRoot,
    [Parameter(Mandatory = $true)][string]$Manifest,
    [string]$Output
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "../..")).Path
$python = Join-Path $repoRoot ".venv/Scripts/python.exe"
$auditScript = Join-Path $PSScriptRoot "audit_media.py"

if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw "Project Python environment is missing. Run scripts/setup_backend.ps1."
}
if (-not (Test-Path -LiteralPath $auditScript -PathType Leaf)) {
    throw "Media audit implementation is missing."
}
if (-not (Test-Path -LiteralPath $MediaRoot -PathType Container)) {
    throw "Media root does not exist or is not a directory: $MediaRoot"
}
if (-not (Test-Path -LiteralPath $Manifest -PathType Leaf)) {
    throw "Media audit manifest does not exist: $Manifest"
}
if ([string]::IsNullOrWhiteSpace($Output)) {
    $stamp = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ")
    $Output = Join-Path $repoRoot ".tools/media-audit/media-audit-$stamp.json"
}

$resolvedRoot = (Resolve-Path -LiteralPath $MediaRoot).Path
$resolvedManifest = (Resolve-Path -LiteralPath $Manifest).Path
$outputPath = [System.IO.Path]::GetFullPath($Output)
if ($outputPath.StartsWith($resolvedRoot + [System.IO.Path]::DirectorySeparatorChar)) {
    throw "Output must be outside the read-only media root."
}

& $python $auditScript --media-root $resolvedRoot --manifest $resolvedManifest --output $outputPath
exit $LASTEXITCODE
