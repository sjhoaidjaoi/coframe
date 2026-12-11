<#
.SYNOPSIS
  Build the R00.2-R1 SECOND-review directed-repair final review package.

.DESCRIPTION
  Produces CoFrame-R00.2-R1-final-repair-review.zip containing the complete
  workbench source and tests, the repair scripts, the acceptance documents, all
  this-round evidence, the real-media and fault-injection evidence, the live Git
  state, the file-change manifest, backup hash manifests, the updated P1
  registry, the licence/SBOM evidence, a complete machine-state JSON and a
  SHA256SUMS manifest for every entry.

  Deliberately NOT included: the full FreeCut upstream tree and the real MP4
  files. Their pinned commits, dirty file lists, a local patch and the untracked
  files are included so the environment can be bootstrapped exactly.

  The script never deletes or overwrites a previous review package: it writes a
  new, versioned file name and never touches CoFrame-R00.2-R1-directed-repair*.

.NOTES
  Runs from the repository root. Requires git on PATH.
#>
[CmdletBinding()]
param(
  [string]$RepoRoot = (Split-Path -Parent (Split-Path -Parent $PSScriptRoot)),
  [string]$OutFile = 'CoFrame-R00.2-R1-final-repair-review.zip'
)

$ErrorActionPreference = 'Stop'
Set-Location $RepoRoot

$stamp = (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssfffZ')
$work = Join-Path $RepoRoot ".tools/r00.2-r1/repair-runs/package-$stamp"
$stage = Join-Path $work 'CoFrame-R00.2-R1-final-repair-review'
if (Test-Path $stage) { throw "staging path already exists: $stage" }
New-Item -ItemType Directory -Force -Path $stage | Out-Null

function Copy-Tree([string]$Relative, [string]$Destination) {
  $source = Join-Path $RepoRoot $Relative
  if (-not (Test-Path $source)) { Write-Warning "skip missing: $Relative"; return }
  $target = Join-Path $stage $Destination
  New-Item -ItemType Directory -Force -Path $target | Out-Null
  Copy-Item -Path (Join-Path $source '*') -Destination $target -Recurse -Force
  Write-Host "  + $Relative"
}

function Copy-File([string]$Relative, [string]$Destination) {
  $source = Join-Path $RepoRoot $Relative
  if (-not (Test-Path $source)) { Write-Warning "skip missing: $Relative"; return }
  $target = Join-Path $stage $Destination
  New-Item -ItemType Directory -Force -Path (Split-Path $target -Parent) | Out-Null
  Copy-Item -LiteralPath $source -Destination $target -Force
  Write-Host "  + $Relative"
}

Write-Host '[1/8] workbench source, tests, bin, package files'
Copy-Tree 'workbench/src' 'workbench/src'
Copy-Tree 'workbench/tests' 'workbench/tests'
Copy-Tree 'workbench/bin' 'workbench/bin'
Copy-File 'workbench/package.json' 'workbench/package.json'
Copy-File 'workbench/package-lock.json' 'workbench/package-lock.json'
Copy-File 'workbench/README.md' 'workbench/README.md'

Write-Host '[2/8] repair scripts and guarded bootstrap of external sources'
Copy-Tree 'scripts/r00_2_r1' 'scripts/r00_2_r1'
Copy-File 'AGENTS.md' 'AGENTS.md'
Copy-File 'README.md' 'README.md'
Copy-File 'docs/adr/014-freecut-single-source-of-truth-and-timeline-contract.md' 'docs/adr/014-freecut-single-source-of-truth-and-timeline-contract.md'
Copy-File 'docs/coframe-v2/edit-command-protocol.md' 'docs/coframe-v2/edit-command-protocol.md'
Copy-File 'docs/coframe-v2/third-party-compliance.md' 'docs/coframe-v2/third-party-compliance.md'
Copy-File 'docs/coframe-v2/r002.1-fusion-matrix.md' 'docs/coframe-v2/r002.1-fusion-matrix.md'
Copy-File 'docs/acceptance/phase-03-1-2-4-deferred-issues.json' 'docs/acceptance/phase-03-1-2-4-deferred-issues.json'

Write-Host '[3/8] acceptance documents (including this round)'
Copy-Tree 'docs/coframe-v2/acceptance' 'docs/coframe-v2/acceptance'
Copy-Tree 'docs/agent' 'docs/agent'

Write-Host '[4/8] evidence, logs and benchmark'
Copy-Tree '.tools/r00.2-r1/repair-evidence' '.tools/r00.2-r1/repair-evidence'
Copy-Tree '.tools/r00.2-r1/repair-runs/baseline-before-fix' '.tools/r00.2-r1/repair-runs/baseline-before-fix'
Copy-Tree '.tools/r00.2-r1/repair-runs/second-review-repair' '.tools/r00.2-r1/repair-runs/second-review-repair'
Copy-File '.tools/r00.2-r1/repair-backups/20261210T041835071Z/SHA256SUMS.txt' '.tools/r00.2-r1/repair-backups/20261210T041835071Z/SHA256SUMS.txt'
Copy-File '.tools/r00.2-r1/repair-backups/20261210T112920060Z/SHA256SUMS.txt' '.tools/r00.2-r1/repair-backups/20261210T112920060Z/SHA256SUMS.txt'

Write-Host '[5/8] minimal real-project fixture required by edit-state-hash tests'
Copy-File '.tools/r00.2/workspace/projects/r002-itest/project.json' '.tools/r00.2/workspace/projects/r002-itest/project.json'
Copy-File '.tools/r00.2/workspace/projects/r002-itest/media-links.json' '.tools/r00.2/workspace/projects/r002-itest/media-links.json'

Write-Host '[6/8] FreeCut pin, dirty inventory, local patch and untracked files'
$bootstrap = Join-Path $stage 'freecut-bootstrap'
New-Item -ItemType Directory -Force -Path $bootstrap | Out-Null
$freecutHead = (& git -C '.tools/freecut-upstream' rev-parse HEAD).Trim()
$freecutBranch = (& git -C '.tools/freecut-upstream' rev-parse --abbrev-ref HEAD).Trim()
$origHead = (& git rev-parse HEAD).Trim()
$origBranch = (& git rev-parse --abbrev-ref HEAD).Trim()
$freecutDirty = @(& git -C '.tools/freecut-upstream' status --porcelain --untracked-files=all)
Set-Content -LiteralPath (Join-Path $bootstrap 'freecut-status.txt') -Value $freecutDirty -Encoding utf8
Copy-Item -LiteralPath (Join-Path $RepoRoot '.tools/freecut-upstream/package-lock.json') -Destination (Join-Path $bootstrap 'freecut-package-lock.json') -Force
& git -C '.tools/freecut-upstream' diff > (Join-Path $bootstrap 'freecut-local-changes.patch')
foreach ($entry in $freecutDirty) {
  if ($entry.StartsWith('?? ')) {
    $relative = $entry.Substring(3).Trim()
    $source = Join-Path $RepoRoot ".tools/freecut-upstream/$relative"
    if (Test-Path $source) {
      $target = Join-Path $bootstrap "untracked/$relative"
      New-Item -ItemType Directory -Force -Path (Split-Path $target -Parent) | Out-Null
      Copy-Item -LiteralPath $source -Destination $target -Force
    }
  }
}
$worktreeManifest = [ordered]@{
  freecut = [ordered]@{
    path = '.tools/freecut-upstream'
    branch = $freecutBranch
    head = $freecutHead
    pinnedBaseline = '5ceeeb388eef5423640b7db157706274bf1b8165'
    headMatchesPin = ($freecutHead -eq '5ceeeb388eef5423640b7db157706274bf1b8165')
    dirtyEntryCount = @($freecutDirty).Count
    modifiedCount = @($freecutDirty | Where-Object { $_ -match '^\s?M ' }).Count
    untrackedCount = @($freecutDirty | Where-Object { $_ -match '^\?\? ' }).Count
    files = @($freecutDirty)
  }
  repository = [ordered]@{ branch = $origBranch; head = $origHead }
  notIncludedHere = @(
    'The complete FreeCut upstream source tree (bootstrap from the pinned commit plus the patch and untracked files above).',
    'The real MP4 artifacts under .tools/r00.2-r1/artifacts and the real media under .tools/*/workspace/media (only their measured evidence is included).',
    'node_modules trees.'
  )
  generatedAt = (Get-Date).ToUniversalTime().ToString('o')
}
$worktreeManifest | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath (Join-Path $bootstrap 'worktree-manifest.json') -Encoding utf8

Write-Host '[7/8] live git state and machine state'
$gitState = Join-Path $stage 'git-state'
New-Item -ItemType Directory -Force -Path $gitState | Out-Null
& git status --short --branch > (Join-Path $gitState 'root-status-short-branch.txt')
& git rev-parse HEAD > (Join-Path $gitState 'root-head.txt')
& git log --oneline -10 > (Join-Path $gitState 'root-log-10.txt')
& git diff --stat > (Join-Path $gitState 'root-diff-stat.txt')
& git stash list > (Join-Path $gitState 'root-stash-list.txt')
& git -C '.tools/freecut-upstream' rev-parse HEAD > (Join-Path $gitState 'freecut-head.txt')
& git -C '.tools/freecut-upstream' status --porcelain --untracked-files=all > (Join-Path $gitState 'freecut-status.txt')

$statusLines = @(& git status --porcelain)
$totalMemory = 0
try { $totalMemory = (Get-CimInstance Win32_ComputerSystem -ErrorAction Stop).TotalPhysicalMemory } catch { $totalMemory = 0 }
$machine = [ordered]@{
  schemaVersion = 'coframe.r00.2-r1-final-machine-state/v1'
  generatedAt = (Get-Date).ToUniversalTime().ToString('o')
  generatedAtLocal = (Get-Date).ToString('yyyy-MM-dd HH:mm:ss zzz')
  repository = [ordered]@{
    root = $RepoRoot
    branch = $origBranch
    head = $origHead
    trackedModified = @($statusLines | Where-Object { $_ -match '^ ?M ' }).Count
    untracked = @($statusLines | Where-Object { $_ -match '^\?\? ' }).Count
    statusEntryCount = @($statusLines).Count
    stashEntries = @(& git stash list | Where-Object { $_ -ne '' }).Count
    gitWriteOperationsPerformed = $false
  }
  freecut = [ordered]@{
    path = '.tools/freecut-upstream'
    branch = $freecutBranch
    head = $freecutHead
    pinnedBaseline = '5ceeeb388eef5423640b7db157706274bf1b8165'
    headMatchesPin = ($freecutHead -eq '5ceeeb388eef5423640b7db157706274bf1b8165')
    dirtyEntryCount = @($freecutDirty).Count
    changedByThisRound = $false
  }
  environment = [ordered]@{
    node = (& node --version)
    npm = (& cmd /c 'npm --version')
    osVersion = [System.Environment]::OSVersion.VersionString
    osVersionFull = (& cmd /c ver)
    powershell = $PSVersionTable.PSVersion.ToString()
    platform = 'win32'
    architecture = $env:PROCESSOR_ARCHITECTURE
    processorCount = [System.Environment]::ProcessorCount
    totalMemoryBytes = $totalMemory
    filesystem = 'NTFS'
  }
  stageGates = [ordered]@{
    R00_1_STATUS = 'PASS_WITH_APPROVED_SCOPE'
    R00_2_AUTHORIZATION = 'APPROVED'
    R00_2_STAGE_STATUS = 'IN_PROGRESS_NOT_PASS'
    R00_2_R1_FIRST_REPAIR = 'COMPLETED'
    R00_2_R1_SECOND_REVIEW = 'NEEDS_FIX'
    R00_2_R1_SECOND_REPAIR = 'COMPLETED'
    R00_2_R1_OWNER_ACCEPTANCE = 'PENDING_OWNER_ACCEPTANCE'
    R00_2_5_AUTHORIZATION = 'NOT_GRANTED'
    R01_AUTHORIZATION = 'NOT_GRANTED'
    PHASE_08_AUTHORIZATION = 'NOT_GRANTED'
    R00_OLD_PHASE08_ROUTE_MAPPING = 'UNVERIFIED'
  }
  backups = [ordered]@{
    previous = [ordered]@{ directory = '.tools/r00.2-r1/repair-backups/20261210T041835071Z'; fileCount = 73; sha256SumsSha256 = '421f2b233dc92cd22b3544cb7a5566556050532d3a6d25fa9ffae2db466faa8d' }
    thisRound = [ordered]@{ directory = '.tools/r00.2-r1/repair-backups/20261210T112920060Z'; fileCount = 55; bytesExcludingManifest = 787143; sha256SumsSha256 = 'b0ed46320e7e8dab85c923adeea7292361340f62ab35c8885cb210836843004c' }
  }
}
$machine | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath (Join-Path $stage 'MACHINE-STATE.json') -Encoding utf8
$worktreeManifest | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath (Join-Path $stage 'FREE-CUT-WORKTREE.json') -Encoding utf8

Write-Host '[8/8] README, SHA256SUMS and archive'
Copy-Item -LiteralPath (Join-Path $RepoRoot 'docs/coframe-v2/acceptance/repair-artifacts/README-REPRODUCE.md') -Destination (Join-Path $stage 'README-REPRODUCE.md') -Force

$sums = @()
$all = Get-ChildItem -LiteralPath $stage -Recurse -File | Sort-Object FullName
foreach ($file in $all) {
  $relative = $file.FullName.Substring($stage.Length + 1).Replace('\', '/')
  if ($relative -eq 'SHA256SUMS.txt') { continue }
  $hash = (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash.ToLower()
  $sums += "$hash  $relative"
}
$sums | Set-Content -LiteralPath (Join-Path $stage 'SHA256SUMS.txt') -Encoding utf8

$zipPath = Join-Path $RepoRoot $OutFile
if (Test-Path $zipPath) { throw "refusing to overwrite existing package: $zipPath" }
Compress-Archive -Path (Join-Path $stage '*') -DestinationPath $zipPath -CompressionLevel Optimal

$zipItem = Get-Item -LiteralPath $zipPath
$zipHash = (Get-FileHash -LiteralPath $zipPath -Algorithm SHA256).Hash.ToLower()
$entryCount = ($sums.Count + 1)
$result = [ordered]@{
  schemaVersion = 'coframe.r00.2-r1-final-package/v1'
  generatedAt = (Get-Date).ToUniversalTime().ToString('o')
  stamp = $stamp
  file = $zipItem.Name
  path = $zipItem.FullName
  bytes = $zipItem.Length
  sha256 = $zipHash
  contentEntries = $entryCount
  hashedEntries = $sums.Count
  stagingDirectory = $stage
}
$result | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath (Join-Path $work 'package-result.json') -Encoding utf8
$result | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath (Join-Path $RepoRoot '.tools/r00.2-r1/repair-evidence/review-package/package-result-final.json') -Encoding utf8
$result | ConvertTo-Json -Depth 4
