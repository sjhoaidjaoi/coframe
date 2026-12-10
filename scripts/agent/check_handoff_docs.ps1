$ErrorActionPreference = "Stop"

$root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Set-Location $root

$errors = [System.Collections.Generic.List[string]]::new()
$warnings = [System.Collections.Generic.List[string]]::new()

$requiredFiles = @(
    "AGENTS.md",
    "docs/agent/PROJECT_CONTEXT.md",
    "docs/agent/DEVELOPMENT_RULES.md",
    "docs/agent/ARCHITECTURE.md",
    "docs/agent/ROADMAP.md",
    "docs/agent/CURRENT_STATE.md",
    "docs/agent/TASKS.md",
    "docs/agent/HANDOFF.md",
    "docs/agent/DECISIONS.md",
    "docs/agent/TEST_ACCEPTANCE.md",
    "docs/agent/KNOWN_ISSUES.md",
    "docs/agent/ENVIRONMENT.md",
    "docs/agent/VALIDATION.md",
    "docs/agent/history/README.md",
    "docs/acceptance/phase-03-1-2-4-deferred-issues.json",
    "docs/coframe-v2/acceptance/R00.1-R1-status.json"
)

foreach ($file in $requiredFiles) {
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) {
        $errors.Add("Missing required file: $file")
        continue
    }
    if ((Get-Item -LiteralPath $file).Length -eq 0) {
        $errors.Add("Required file is empty: $file")
    }
}

if (Test-Path -LiteralPath "AGENTS.md") {
    $agents = Get-Content -LiteralPath "AGENTS.md" -Raw -Encoding UTF8
    $agentTokens = @(
        "新 Agent 强制接手协议",
        "CURRENT_STATE.md",
        "HANDOFF.md",
        "TASKS.md",
        "DEVELOPMENT_RULES.md",
        "ROADMAP.md",
        "禁止伪造",
        "项目负责人"
    )
    foreach ($token in $agentTokens) {
        if (-not $agents.Contains($token)) {
            $errors.Add("AGENTS.md is missing required token: $token")
        }
    }
}

$jsonFiles = @(
    "docs/acceptance/phase-03-1-2-4-deferred-issues.json",
    "docs/coframe-v2/acceptance/R00.1-R1-status.json",
    "docs/coframe-v2/acceptance/R00.2-status.json"
)

foreach ($file in $jsonFiles) {
    if (-not (Test-Path -LiteralPath $file)) { continue }
    try {
        $null = Get-Content -LiteralPath $file -Raw -Encoding UTF8 | ConvertFrom-Json
    } catch {
        $errors.Add("Invalid JSON in ${file}: $($_.Exception.Message)")
    }
}

if (Test-Path -LiteralPath "docs/coframe-v2/acceptance/R00.1-R1-status.json") {
    $status = Get-Content -LiteralPath "docs/coframe-v2/acceptance/R00.1-R1-status.json" -Raw -Encoding UTF8 |
        ConvertFrom-Json
    # Baseline updated 2026-12-09: the owner completed manual acceptance and gave
    # written conditional authorization for the R00.2 scope. Any further change to
    # these fields requires a new owner authorization, so drift must fail here.
    if ($status.R00_1_STATUS -ne "PASS_WITH_APPROVED_SCOPE") {
        $errors.Add("R00_1_STATUS must stay PASS_WITH_APPROVED_SCOPE until the owner changes it.")
    }
    if ($status.R00_1_OWNER_MANUAL_ACCEPTANCE -ne "COMPLETED_BY_OWNER") {
        $errors.Add("R00_1_OWNER_MANUAL_ACCEPTANCE must stay COMPLETED_BY_OWNER.")
    }
    if ($status.R00_2_AUTHORIZATION -ne "APPROVED") {
        $errors.Add("R00_2_AUTHORIZATION must stay APPROVED for the current authorized scope.")
    }
    if ($status.R01_AUTHORIZATION -ne "NOT_GRANTED") {
        $errors.Add("R01_AUTHORIZATION unexpectedly changed.")
    }
}

if (Test-Path -LiteralPath "docs/coframe-v2/acceptance/R00.2-status.json") {
    $r002 = Get-Content -LiteralPath "docs/coframe-v2/acceptance/R00.2-status.json" -Raw -Encoding UTF8 |
        ConvertFrom-Json
    # An agent must never self-declare the R00.2 stage PASS.
    if ($r002.stage_status -ne "IN_PROGRESS_NOT_PASS") {
        $errors.Add("R00.2 stage_status must stay IN_PROGRESS_NOT_PASS until the owner signs off.")
    }
    if ($r002.authorization.r00_2_authorization -ne "APPROVED") {
        $errors.Add("R00.2 authorization record drifted from APPROVED.")
    }
    if ($r002.authorization.r01_authorization -ne "NOT_GRANTED") {
        $errors.Add("R00.2 status must keep r01_authorization NOT_GRANTED.")
    }
    if ($r002.owner_manual_acceptance -eq "PASS") {
        $errors.Add("owner_manual_acceptance must not be set by an agent.")
    }
}

$currentStatePath = "docs/agent/CURRENT_STATE.md"
if (Test-Path -LiteralPath $currentStatePath) {
    $currentState = Get-Content -LiteralPath $currentStatePath -Raw -Encoding UTF8
    foreach ($token in @(
        "R00.2",
        "PASS_WITH_APPROVED_SCOPE",
        "IN_PROGRESS_NOT_PASS",
        "R00.2.4",
        "3666415631fa69bd3626950915fa22d86ab11859",
        "5ceeeb388eef5423640b7db157706274bf1b8165"
    )) {
        if (-not $currentState.Contains($token)) {
            $errors.Add("CURRENT_STATE.md is missing baseline token: $token")
        }
    }
}

$rootHead = (& git rev-parse HEAD 2>$null)
$rootBranch = (& git branch --show-current 2>$null)
$rootStatus = @(& git status --short 2>$null)
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($rootHead)) {
    $errors.Add("Unable to read root Git HEAD.")
}

if (Test-Path -LiteralPath ".tools/freecut-upstream/.git") {
    $freecutHead = (& git -C ".tools/freecut-upstream" rev-parse HEAD 2>$null)
    $freecutBranch = (& git -C ".tools/freecut-upstream" branch --show-current 2>$null)
    $freecutStatus = @(& git -C ".tools/freecut-upstream" status --short 2>$null)
    if ($freecutHead -ne "5ceeeb388eef5423640b7db157706274bf1b8165") {
        $errors.Add("FreeCut HEAD changed from the fixed baseline: $freecutHead")
    }
} else {
    $warnings.Add("FreeCut isolated worktree is absent; current R00.1-R1 evidence cannot be reproduced in place.")
    $freecutHead = $null
    $freecutBranch = $null
    $freecutStatus = @()
}

$markdownFiles = @("AGENTS.md") + @(
    Get-ChildItem -LiteralPath "docs/agent" -Recurse -File -Filter "*.md" |
        Where-Object { $_.FullName -notmatch "[\\/]history[\\/]" } |
        ForEach-Object { $_.FullName.Substring($root.Length + 1).Replace("\", "/") }
)

$linkCount = 0
foreach ($relativeFile in $markdownFiles) {
    if (-not (Test-Path -LiteralPath $relativeFile)) { continue }
    $baseDir = Split-Path -Parent (Join-Path $root $relativeFile)
    $text = Get-Content -LiteralPath $relativeFile -Raw -Encoding UTF8
    foreach ($match in [regex]::Matches($text, "\]\(([^)]+)\)")) {
        $target = $match.Groups[1].Value.Trim()
        if ($target -match "^(https?:|mailto:|#)") { continue }
        $target = ($target -split "#", 2)[0]
        if ([string]::IsNullOrWhiteSpace($target)) { continue }
        $linkCount++
        $candidate = if ([System.IO.Path]::IsPathRooted($target)) {
            $target
        } else {
            Join-Path $baseDir $target
        }
        if (-not (Test-Path -LiteralPath $candidate)) {
            $errors.Add("Broken link in ${relativeFile}: $target")
        }
    }
}

$secretPatterns = @(
    "-----BEGIN (RSA |OPENSSH |EC |DSA )?PRIVATE KEY-----",
    "sk-[A-Za-z0-9]{20,}",
    "AKIA[0-9A-Z]{16}",
    "ghp_[A-Za-z0-9]{30,}",
    "xox[baprs]-[A-Za-z0-9-]+"
)
$scanFiles = @("AGENTS.md") + @(
    Get-ChildItem -LiteralPath "docs/agent" -Recurse -File |
        ForEach-Object { $_.FullName }
)
foreach ($file in $scanFiles) {
    $text = Get-Content -LiteralPath $file -Raw -Encoding UTF8
    foreach ($pattern in $secretPatterns) {
        if ($text -match $pattern) {
            $errors.Add("Potential secret pattern in ${file}: $pattern")
        }
    }
}

$historyCount = @(Get-ChildItem -LiteralPath "docs/agent/history" -File -ErrorAction SilentlyContinue).Count
if ($historyCount -lt 2) {
    $errors.Add("docs/agent/history should contain current archive snapshots.")
}

$result = [ordered]@{
    schema_version = "coframe.agent-handoff-check/v1"
    checked_at = (Get-Date).ToString("o")
    root = $root
    status = if ($errors.Count -eq 0) { "PASS" } else { "FAIL" }
    required_files = $requiredFiles.Count
    markdown_files_checked = $markdownFiles.Count
    local_links_checked = $linkCount
    history_snapshots = $historyCount
    root_git = [ordered]@{
        branch = ($rootBranch -join "").Trim()
        head = ($rootHead -join "").Trim()
        dirty = $rootStatus.Count -gt 0
        status_entry_count = $rootStatus.Count
    }
    freecut_git = [ordered]@{
        branch = if ($null -eq $freecutBranch) { $null } else { ($freecutBranch -join "").Trim() }
        head = if ($null -eq $freecutHead) { $null } else { ($freecutHead -join "").Trim() }
        dirty = $freecutStatus.Count -gt 0
        status_entry_count = $freecutStatus.Count
    }
    warnings = @($warnings)
    errors = @($errors)
}

$result | ConvertTo-Json -Depth 8
if ($errors.Count -gt 0) { exit 1 }
