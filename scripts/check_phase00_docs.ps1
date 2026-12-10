param(
    [ValidateSet("Phase00", "Current")]
    [string]$Mode = "Phase00"
)

$ErrorActionPreference = "Stop"

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path

function Get-RelativePathCompat {
    param(
        [Parameter(Mandatory = $true)][string]$BasePath,
        [Parameter(Mandatory = $true)][string]$TargetPath
    )
    $baseFull = [System.IO.Path]::GetFullPath($BasePath)
    if (-not $baseFull.EndsWith([System.IO.Path]::DirectorySeparatorChar)) {
        $baseFull += [System.IO.Path]::DirectorySeparatorChar
    }
    $baseUri = New-Object -TypeName System.Uri -ArgumentList $baseFull
    $targetUri = New-Object -TypeName System.Uri -ArgumentList ([System.IO.Path]::GetFullPath($TargetPath))
    return [System.Uri]::UnescapeDataString($baseUri.MakeRelativeUri($targetUri).ToString()).Replace("/", "\")
}
$requiredFiles = @(
    "README.md",
    "AGENTS.md",
    ".gitignore",
    "docs/00-project-charter.md",
    "docs/01-competition-research.md",
    "docs/02-competitor-research.md",
    "docs/03-requirements.md",
    "docs/04-system-architecture.md",
    "docs/05-database-design.md",
    "docs/06-data-contracts.md",
    "docs/07-media-pipeline.md",
    "docs/08-technology-selection.md",
    "docs/09-privacy-and-licensing.md",
    "docs/10-risk-register.md",
    "docs/11-development-roadmap.md",
    "docs/12-testing-strategy.md",
    "docs/13-dataset-and-benchmark.md",
    "docs/14-requirements-traceability.md",
    "docs/algorithms/01-coalign-design.md",
    "docs/algorithms/02-eventgraph-design.md",
    "docs/algorithms/03-storyopt-design.md",
    "docs/algorithms/04-deltaedit-design.md",
    "docs/adr/001-system-architecture.md",
    "docs/adr/002-mysql-and-storage.md",
    "docs/adr/003-media-rendering.md",
    "docs/adr/004-model-adapters.md",
    "docs/references/README.md",
    "docs/references/bibliography.md",
    "docs/references/official/README.md",
    "docs/acceptance/phase-00-report.md",
    "docs/acceptance/phase-00-revision-01-report.md"
)

$failures = New-Object 'System.Collections.Generic.List[string]'
$warnings = New-Object 'System.Collections.Generic.List[string]'

foreach ($relativePath in $requiredFiles) {
    $absolutePath = Join-Path $repoRoot $relativePath
    if (-not (Test-Path -LiteralPath $absolutePath -PathType Leaf)) {
        $failures.Add("MISSING: $relativePath")
        continue
    }
    $item = Get-Item -LiteralPath $absolutePath
    $minimumBytes = if ($relativePath -eq ".gitignore") { 100 } else { 200 }
    if ($item.Length -lt $minimumBytes) {
        $failures.Add("EMPTY_OR_TOO_SMALL: $relativePath ($($item.Length) bytes)")
    }
}

$markdownFiles = if ($Mode -eq "Current") {
    $gitOptions = @("-C", $repoRoot, "-c", "core.quotepath=false")
    $previousEncoding = [Console]::OutputEncoding
    try {
        [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
        $paths = & git @gitOptions ls-files --cached --others --exclude-standard -- "*.md"
        if ($LASTEXITCODE -ne 0) {
            throw "Could not enumerate repository Markdown files."
        }
    }
    finally {
        [Console]::OutputEncoding = $previousEncoding
    }
    foreach ($relativePath in ($paths | Sort-Object -Unique)) {
        $path = Join-Path $repoRoot $relativePath
        if (Test-Path -LiteralPath $path -PathType Leaf) {
            Get-Item -LiteralPath $path
        }
    }
} else {
    Get-ChildItem -LiteralPath $repoRoot -Recurse -File -Filter "*.md"
}
$linkPattern = [regex]'\[[^\]]+\]\(([^)]+)\)'
foreach ($file in $markdownFiles) {
    $relativeSource = Get-RelativePathCompat -BasePath $repoRoot -TargetPath $file.FullName
    # Archived handoffs are immutable snapshots. Their links were written
    # relative to the original location and must not be rewritten or treated
    # as current navigation.
    if ($relativeSource -match '^docs[\\/]agent[\\/]history[\\/]') {
        continue
    }
    $content = Get-Content -Raw -Encoding UTF8 -LiteralPath $file.FullName
    foreach ($match in $linkPattern.Matches($content)) {
        $target = $match.Groups[1].Value.Trim()
        if ($target -match '^(https?://|mailto:|#)' -or [string]::IsNullOrWhiteSpace($target)) {
            continue
        }
        $target = $target.Trim('<', '>')
        $targetWithoutAnchor = ($target -split '#', 2)[0]
        if ([string]::IsNullOrWhiteSpace($targetWithoutAnchor)) {
            continue
        }
        $resolvedTarget = [System.IO.Path]::GetFullPath((Join-Path $file.DirectoryName $targetWithoutAnchor))
        if (-not (Test-Path -LiteralPath $resolvedTarget)) {
            $failures.Add("BROKEN_LINK: $relativeSource -> $target")
        }
    }
}

$requirementsPath = Join-Path $repoRoot "docs/03-requirements.md"
$tracePath = Join-Path $repoRoot "docs/14-requirements-traceability.md"
$idPattern = [regex]'REQ-[A-Z]+-[0-9]{3}'
$requirementsText = Get-Content -Raw -Encoding UTF8 -LiteralPath $requirementsPath
$traceText = Get-Content -Raw -Encoding UTF8 -LiteralPath $tracePath
$requirementsIds = @($idPattern.Matches($requirementsText) | ForEach-Object Value | Sort-Object -Unique)
$traceIds = @($idPattern.Matches($traceText) | ForEach-Object Value | Sort-Object -Unique)

$duplicateIds = $idPattern.Matches($requirementsText) |
    ForEach-Object Value |
    Group-Object |
    Where-Object Count -gt 1 |
    ForEach-Object Name
if ($duplicateIds.Count -gt 0) {
    $failures.Add("DUPLICATE_REQUIREMENT_ID: $($duplicateIds -join ', ')")
}

$missingFromTrace = $requirementsIds | Where-Object { $_ -notin $traceIds }
if ($missingFromTrace.Count -gt 0) {
    $failures.Add("REQUIREMENT_NOT_TRACED: $($missingFromTrace -join ', ')")
}

$undefinedInTrace = $traceIds | Where-Object { $_ -notin $requirementsIds }
if ($undefinedInTrace.Count -gt 0) {
    $failures.Add("UNDEFINED_TRACE_ID: $($undefinedInTrace -join ', ')")
}

if ($Mode -eq "Current") {
    $baseline = & git -C $repoRoot show e219811:docs/03-requirements.md
    if ($LASTEXITCODE -ne 0) {
        throw "Could not read the archived formal requirements baseline."
    }
    $baselineIds = @($idPattern.Matches(($baseline -join "`n")) |
        ForEach-Object Value | Sort-Object -Unique)
    if ($baselineIds.Count -ne 118) {
        $failures.Add("INVALID_BASELINE_COUNT: $($baselineIds.Count), expected 118")
    }
    $missingBaseline = @($baselineIds | Where-Object { $_ -notin $requirementsIds })
    if ($missingBaseline.Count -gt 0) {
        $failures.Add("FORMAL_REQUIREMENT_REMOVED: $($missingBaseline -join ', ')")
    }
}

$officialDirectory = Join-Path $repoRoot "docs/references/official"
$officialChecks = @(
    @{ Filter = "*.pdf"; Hash = "91ABBFC074D5D2E263668EA15C677EA8865773EE33DF428D3977BE0694E27AD5"; Label = "notice-pdf" },
    @{ Filter = "*.zip"; Hash = "75FED1EC427EA42FAACB2E1757EC35E26C55C8176937A054FC656CCA7A134A3D"; Label = "attachments-zip" }
)
foreach ($entry in $officialChecks) {
    $files = @(Get-ChildItem -LiteralPath $officialDirectory -File -Filter $entry.Filter -ErrorAction SilentlyContinue)
    if ($files.Count -ne 1) {
        $failures.Add("OFFICIAL_FILE_COUNT_INVALID: $($entry.Label) found $($files.Count)")
        continue
    }
    $actualHash = (Get-FileHash -Algorithm SHA256 -LiteralPath ($files[0].FullName)).Hash
    if ($actualHash -ne $entry.Hash) {
        $failures.Add("OFFICIAL_FILE_HASH_MISMATCH: $($entry.Label)")
    }
}

$semanticAnchors = @(
    @{ File = "docs/01-competition-research.md"; Pattern = 'OFFICIAL-005'; Label = "official-android-rule" },
    @{ File = "docs/01-competition-research.md"; Pattern = 'OFFICIAL-006'; Label = "oppo-optional" },
    @{ File = "docs/01-competition-research.md"; Pattern = 'OFFICIAL-016'; Label = "ai-record-optional" },
    @{ File = "docs/algorithms/01-coalign-design.md"; Pattern = 'b_r=0'; Label = "coalign-gauge" },
    @{ File = "docs/algorithms/01-coalign-design.md"; Pattern = 'D_ij'; Label = "coalign-direction" },
    @{ File = "docs/algorithms/02-eventgraph-design.md"; Pattern = 'relation_assessments'; Label = "event-unknown-assessment" },
    @{ File = "docs/algorithms/02-eventgraph-design.md"; Pattern = 'DIFFERENT_EVENT'; Label = "event-negative-evidence" },
    @{ File = "docs/algorithms/03-storyopt-design.md"; Pattern = 'p_ij'; Label = "storyopt-precedence" },
    @{ File = "docs/algorithms/03-storyopt-design.md"; Pattern = 'a_ij'; Label = "storyopt-adjacency" },
    @{ File = "docs/algorithms/03-storyopt-design.md"; Pattern = '18.5s'; Label = "storyopt-duration-case" },
    @{ File = "docs/algorithms/04-deltaedit-design.md"; Pattern = 'lexmin'; Label = "deltaedit-lexicographic" },
    @{ File = "docs/algorithms/04-deltaedit-design.md"; Pattern = 'AUTH_REVOKED'; Label = "deltaedit-auth-priority" },
    @{ File = "docs/08-technology-selection.md"; Pattern = 'uuid6'; Label = "python312-uuid7-scheme" },
    @{ File = "docs/08-technology-selection.md"; Pattern = 'Gradle Wrapper'; Label = "gradle-wrapper" }
)
foreach ($anchor in $semanticAnchors) {
    $path = Join-Path $repoRoot $anchor.File
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        continue
    }
    $content = Get-Content -Raw -Encoding UTF8 -LiteralPath $path
    if (-not [regex]::IsMatch($content, $anchor.Pattern)) {
        $failures.Add("SEMANTIC_ANCHOR_MISSING: $($anchor.File) -> $($anchor.Label)")
    }
}

$placeholderPattern = [regex]'(?i)\b(TODO|TBD|FIXME|XXX)\b'
foreach ($file in $markdownFiles) {
    $content = Get-Content -Raw -Encoding UTF8 -LiteralPath $file.FullName
    $relativeSource = Get-RelativePathCompat -BasePath $repoRoot -TargetPath $file.FullName
    # TASKS.md intentionally publishes TODO as one of the allowed task states.
    if ($placeholderPattern.IsMatch($content) -and $relativeSource -notmatch '^docs[\\/]agent[\\/]TASKS\.md$') {
        $failures.Add("UNDECLARED_PLACEHOLDER: $relativeSource")
    }
}

$mermaidCount = (Get-ChildItem -LiteralPath (Join-Path $repoRoot "docs") -Recurse -File -Filter "*.md" |
    ForEach-Object { [regex]::Matches((Get-Content -Raw -Encoding UTF8 -LiteralPath $_.FullName), '```mermaid').Count } |
    Measure-Object -Sum).Sum
if ($mermaidCount -lt 12) {
    $failures.Add("INSUFFICIENT_MERMAID_DIAGRAMS: found $mermaidCount, expected at least 12")
}

if ($Mode -eq "Phase00") {
    $forbiddenImplementationDirectories = @("android", "backend", "algorithms", "evaluation", "contracts", "infra")
    foreach ($directory in $forbiddenImplementationDirectories) {
        $path = Join-Path $repoRoot $directory
        if (Test-Path -LiteralPath $path) {
            $files = Get-ChildItem -LiteralPath $path -Recurse -File -ErrorAction SilentlyContinue
            if ($files.Count -gt 0) {
                $failures.Add("PHASE_BOUNDARY_VIOLATION: non-empty $directory/ exists in Phase 00")
            }
        }
    }
}

$expectedAlgorithmSections = @(
    @{ Label = "research-background"; Pattern = '\u7814\u7A76\u80CC\u666F' },
    @{ Label = "problem-definition"; Pattern = '\u95EE\u9898\u5B9A\u4E49' },
    @{ Label = "input-conditions"; Pattern = '\u8F93\u5165\u6761\u4EF6' },
    @{ Label = "output-definition"; Pattern = '\u8F93\u51FA\u5B9A\u4E49' },
    @{ Label = "scope-assumptions"; Pattern = '\u9002\u7528\u8303\u56F4' },
    @{ Label = "related-papers"; Pattern = '\u76F8\u5173(?:\u7814\u7A76|\u8BBA\u6587)' },
    @{ Label = "baselines"; Pattern = '\u57FA\u7EBF\u7B97\u6CD5' },
    @{ Label = "limitations"; Pattern = '\u5DF2\u6709\u65B9\u6CD5\u5C40\u9650' },
    @{ Label = "mathematical-model"; Pattern = '\u6570\u5B66\u6A21\u578B' },
    @{ Label = "data-structures"; Pattern = '\u6570\u636E\u7ED3\u6784' },
    @{ Label = "proposed-improvements"; Pattern = '\u62DF\u7814\u7A76\u7684\u81EA\u4E3B\u6539\u8FDB' },
    @{ Label = "pseudocode"; Pattern = '\u7B97\u6CD5\u4F2A\u4EE3\u7801' },
    @{ Label = "time-complexity"; Pattern = '\u65F6\u95F4\u590D\u6742\u5EA6' },
    @{ Label = "space-complexity"; Pattern = '\u7A7A\u95F4\u590D\u6742\u5EA6' },
    @{ Label = "parameters"; Pattern = '\u53C2\u6570\u53CA\u9608\u503C\u8BBE\u8BA1' },
    @{ Label = "edge-conditions"; Pattern = '\u8FB9\u754C\u6761\u4EF6' },
    @{ Label = "failure-cases"; Pattern = '\u5931\u8D25\u6848\u4F8B' },
    @{ Label = "rejection"; Pattern = '\u62D2\u7EDD' },
    @{ Label = "comparison-experiments"; Pattern = '\u5BF9\u7167\u5B9E\u9A8C\u65B9\u6848' },
    @{ Label = "ablations"; Pattern = '\u6D88\u878D\u5B9E\u9A8C' },
    @{ Label = "sensitivity"; Pattern = '\u53C2\u6570\u654F\u611F\u6027' },
    @{ Label = "explainability"; Pattern = '\u53EF\u89E3\u91CA\u6027' },
    @{ Label = "cpu-feasibility"; Pattern = 'CPU' },
    @{ Label = "implementation-test-plan"; Pattern = '\u5B9E\u9645\u5B9E\u73B0\u4E0E\u6D4B\u8BD5\u8BA1\u5212' },
    @{ Label = "product-integration"; Pattern = '\u4E0E\u6B63\u5F0F\u4EA7\u54C1\u96C6\u6210' },
    @{ Label = "open-questions"; Pattern = '\u5C1A\u672A\u89E3\u51B3\u7684\u95EE\u9898' }
)
$algorithmFiles = Get-ChildItem -LiteralPath (Join-Path $repoRoot "docs/algorithms") -File -Filter "*.md"
foreach ($algorithmFile in $algorithmFiles) {
    $content = Get-Content -Raw -Encoding UTF8 -LiteralPath $algorithmFile.FullName
    foreach ($section in $expectedAlgorithmSections) {
        if (-not [regex]::IsMatch($content, $section.Pattern)) {
            $failures.Add("ALGORITHM_SECTION_MISSING: $($algorithmFile.Name) -> $($section.Label)")
        }
    }
}

$result = [ordered]@{
    checked_at_utc = (Get-Date).ToUniversalTime().ToString("o")
    mode = $Mode
    required_files = $requiredFiles.Count
    markdown_files = $markdownFiles.Count
    requirement_ids = $requirementsIds.Count
    trace_ids = $traceIds.Count
    mermaid_diagrams = $mermaidCount
    warnings = @($warnings)
    failures = @($failures)
    status = if ($failures.Count -eq 0) { "PASS" } else { "FAIL" }
}

$result | ConvertTo-Json -Depth 6
if ($failures.Count -gt 0) {
    exit 1
}
exit 0
