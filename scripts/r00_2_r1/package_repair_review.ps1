$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$stamp = (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssfffZ')
$runRoot = Join-Path $repo ".tools\r00.2-r1\repair-runs\review-package-$stamp"
$stage = Join-Path $runRoot 'CoFrame-R00.2-R1-directed-repair'
$outputDir = Join-Path $repo '.tools\r00.2-r1\repair-evidence\review-package'
$zip = Join-Path $outputDir 'CoFrame-R00.2-R1-directed-repair-review.zip'

if (Test-Path -LiteralPath $runRoot) { throw "Package staging already exists: $runRoot" }
New-Item -ItemType Directory -Path $stage -Force | Out-Null
New-Item -ItemType Directory -Path $outputDir -Force | Out-Null

function Copy-Required([string]$relative, [string]$destinationRoot) {
    $source = Join-Path $repo $relative
    if (-not (Test-Path -LiteralPath $source)) { throw "Required package source is missing: $relative" }
    $destination = Join-Path $destinationRoot $relative
    $parent = Split-Path -Parent $destination
    if ($parent) { New-Item -ItemType Directory -Path $parent -Force | Out-Null }
    Copy-Item -LiteralPath $source -Destination $destination -Recurse -Force
}

foreach ($relative in @(
    'workbench',
    'scripts\r00_2_r1',
    'docs\agent',
    'docs\adr\014-freecut-single-source-of-truth-and-timeline-contract.md',
    'docs\coframe-v2\edit-command-protocol.md',
    'docs\coframe-v2\r002.1-fusion-matrix.md',
    'docs\acceptance\phase-03-1-2-4-deferred-issues.json',
    '.tools\r00.2\workspace\projects\r002-itest\project.json'
)) {
    Copy-Required $relative $stage
}

Get-ChildItem -LiteralPath (Join-Path $repo 'docs\coframe-v2\acceptance') -File -Filter 'R00.2-R1-*' |
    ForEach-Object { Copy-Required ("docs\coframe-v2\acceptance\" + $_.Name) $stage }

$evidenceSource = Join-Path $repo '.tools\r00.2-r1\repair-evidence'
if (Test-Path -LiteralPath $evidenceSource) {
    $evidenceDestination = Join-Path $stage '.tools\r00.2-r1\repair-evidence'
    New-Item -ItemType Directory -Path $evidenceDestination -Force | Out-Null
    Get-ChildItem -LiteralPath $evidenceSource -Force |
        Where-Object { $_.Name -ne 'review-package' } |
        ForEach-Object {
            Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $evidenceDestination $_.Name) -Recurse -Force
        }
}

$freecutRoot = Join-Path $repo '.tools\freecut-upstream'
$freecutBundle = Join-Path $stage 'freecut-bootstrap'
New-Item -ItemType Directory -Path $freecutBundle -Force | Out-Null
$head = (& git -C $freecutRoot rev-parse HEAD).Trim()
$branch = (& git -C $freecutRoot branch --show-current).Trim()
$statusLines = @(& git -C $freecutRoot status --short)
$diffStat = @(& git -C $freecutRoot diff --stat)
$diffName = @(& git -C $freecutRoot diff --name-only)
$untracked = @(& git -C $freecutRoot ls-files --others --exclude-standard)
$diffText = (& git -C $freecutRoot diff --binary) -join "`n"
[System.IO.File]::WriteAllText((Join-Path $freecutBundle 'freecut-local-changes.patch'), "$diffText`n", [System.Text.UTF8Encoding]::new($false))

$manifest = [ordered]@{
    fixed_commit = '5ceeeb388eef5423640b7db157706274bf1b8165'
    actual_head = $head
    branch = $branch
    status = $statusLines
    diff_stat = $diffStat
    diff_name_only = $diffName
    untracked = $untracked
    full_source_included = $false
    reason_full_source_excluded = 'Keep the review package bounded; bootstrap the fixed MIT-licensed FreeCut source and apply the retained local patch/untracked files.'
}
$manifest | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $freecutBundle 'worktree-manifest.json') -Encoding utf8

foreach ($relative in $untracked) {
    $source = Join-Path $freecutRoot $relative
    $destination = Join-Path $freecutBundle ("untracked\" + $relative)
    $parent = Split-Path -Parent $destination
    if ($parent) { New-Item -ItemType Directory -Path $parent -Force | Out-Null }
    Copy-Item -LiteralPath $source -Destination $destination -Force
}

$readme = @'
# CoFrame R00.2-R1 Directed Repair Review Package

This package contains the first-party workbench source, tests, package manifests,
the required acceptance material, generated repair evidence, and a bounded
FreeCut bootstrap bundle.

## Reproduce first-party tests

```powershell
cd workbench
node --test tests/*.test.mjs
```

No third-party npm packages are declared by `workbench/package.json`. Real
FreeCut integration tests additionally require the fixed FreeCut commit, its
actual installed dependency tree, a built `dist/headless.html`, and Chrome.

## Reconstruct the audited FreeCut worktree

1. Obtain FreeCut at commit `5ceeeb388eef5423640b7db157706274bf1b8165`.
2. Apply `freecut-bootstrap/freecut-local-changes.patch`.
3. Copy files under `freecut-bootstrap/untracked/` into the same relative paths.
4. Compare with `freecut-bootstrap/worktree-manifest.json`.
5. Install dependencies using the upstream lockfile. No network install was
   performed or approved by the repair agent.

The complete FreeCut tree is intentionally not embedded because it is large and
already available in the audited local workspace. This package therefore does
not claim fully offline reproduction of FreeCut integration tests.

## Boundary

The package excludes API keys, tokens, private media, model weights, the full
FreeCut source tree and large MP4 artifacts. Real MP4 hashes and verification
evidence are retained; original files remain in the audited workspace.
'@
[System.IO.File]::WriteAllText((Join-Path $stage 'README-REPRODUCE.md'), $readme, [System.Text.UTF8Encoding]::new($false))

$forbidden = Get-ChildItem -LiteralPath $stage -Recurse -File | Where-Object {
    $_.Name -in @('.env', 'id_rsa', 'id_ed25519') -or $_.Extension -in @('.pem', '.key')
}
if ($forbidden.Count -gt 0) { throw "Sensitive file names found in package: $($forbidden.FullName -join ', ')" }

$files = Get-ChildItem -LiteralPath $stage -Recurse -File | Sort-Object FullName
$manifestRows = foreach ($file in $files) {
    $relative = $file.FullName.Substring($stage.Length + 1).Replace('\', '/')
    $hash = (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    "$hash  $relative"
}
[System.IO.File]::WriteAllLines(
    (Join-Path $stage 'SHA256SUMS.txt'),
    $manifestRows,
    [System.Text.UTF8Encoding]::new($false)
)

if (Test-Path -LiteralPath $zip) { throw "Review ZIP already exists and will not be overwritten: $zip" }
Add-Type -AssemblyName System.IO.Compression.FileSystem
[System.IO.Compression.ZipFile]::CreateFromDirectory($stage, $zip, [System.IO.Compression.CompressionLevel]::Optimal, $true)
$zipItem = Get-Item -LiteralPath $zip
$result = [ordered]@{
    zip = $zip
    bytes = $zipItem.Length
    sha256 = (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash.ToLowerInvariant()
    staged_files = $files.Count
    staged_files_with_manifest = $files.Count + 1
    staging_directory = $stage
}
$result | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $outputDir 'package-result.json') -Encoding utf8
$result | ConvertTo-Json
