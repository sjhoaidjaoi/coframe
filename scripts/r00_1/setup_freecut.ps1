param(
    [string]$Commit = "5ceeeb388eef5423640b7db157706274bf1b8165",
    [string]$Directory = ".tools/freecut-upstream",
    [ValidateSet("coframe", "upstream")]
    [string]$BuildMode = "coframe"
)

$ErrorActionPreference = "Stop"
$target = [System.IO.Path]::GetFullPath((Join-Path (Get-Location) $Directory))
$parent = Split-Path -Parent $target
New-Item -ItemType Directory -Force -Path $parent | Out-Null

if (-not (Test-Path -LiteralPath $target)) {
    git clone https://github.com/walterlow/freecut.git $target
}

Push-Location $target
try {
    $actual = (git rev-parse HEAD).Trim()
    if ($actual -ne $Commit) {
        git fetch origin $Commit
        git checkout --detach $Commit
    }
    $actual = (git rev-parse HEAD).Trim()
    if ($actual -ne $Commit) {
        throw "FreeCut commit mismatch: expected $Commit, got $actual"
    }
    npm ci --no-audit --no-fund
    if ($BuildMode -eq "coframe") {
        npm run build:coframe
    } else {
        npm run build
    }
} finally {
    Pop-Location
}

Write-Output "FreeCut ready at $target ($Commit)"
