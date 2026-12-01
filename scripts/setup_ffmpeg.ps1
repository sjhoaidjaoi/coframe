param(
    [switch]$ForceDownload
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$lockPath = Join-Path $repoRoot "infra/toolchains/ffmpeg.lock.json"
$toolsRoot = [System.IO.Path]::GetFullPath((Join-Path $repoRoot ".tools"))

function Get-Sha256 {
    param([string]$Path)
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Resolve-ToolPath {
    param([string]$RelativePath)

    $resolved = [System.IO.Path]::GetFullPath((Join-Path $repoRoot $RelativePath))
    $toolsPrefix = $toolsRoot.TrimEnd('\', '/') + [System.IO.Path]::DirectorySeparatorChar
    if (-not $resolved.StartsWith($toolsPrefix, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "Refusing a toolchain path outside .tools: $RelativePath"
    }
    return $resolved
}

function Test-LockedBinary {
    param(
        [string]$Path,
        [string]$ExpectedHash
    )

    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        return $false
    }
    return (Get-Sha256 -Path $Path) -eq $ExpectedHash.ToLowerInvariant()
}

function Test-SafeArchiveEntry {
    param([string]$Name)

    if ([string]::IsNullOrWhiteSpace($Name)) {
        return $false
    }
    if ($Name.StartsWith("/") -or $Name.StartsWith("\") -or $Name -match "^[A-Za-z]:") {
        return $false
    }
    if ($Name.Contains("\")) {
        return $false
    }
    $parts = $Name.Split("/")
    foreach ($part in $parts) {
        if ($part -eq "..") {
            return $false
        }
    }
    return $true
}

if (-not (Test-Path -LiteralPath $lockPath -PathType Leaf)) {
    throw "FFmpeg lock file is missing: $lockPath"
}

$lock = Get-Content -Raw -LiteralPath $lockPath | ConvertFrom-Json
$version = [string]$lock.version
$installRoot = Resolve-ToolPath -RelativePath ([string]$lock.install_path)
$downloadRoot = Resolve-ToolPath -RelativePath ".tools/downloads/ffmpeg-$version"
$archivePath = Join-Path $downloadRoot ([string]$lock.archive.filename)
$stagingPath = Resolve-ToolPath -RelativePath (Join-Path ".tools/ffmpeg" ".staging-$version")
$ffmpegPath = Join-Path $installRoot "bin/ffmpeg.exe"
$ffprobePath = Join-Path $installRoot "bin/ffprobe.exe"

$ffmpegLocked = Test-LockedBinary -Path $ffmpegPath -ExpectedHash ([string]$lock.binaries.ffmpeg.sha256)
$ffprobeLocked = Test-LockedBinary -Path $ffprobePath -ExpectedHash ([string]$lock.binaries.ffprobe.sha256)

if ($ffmpegLocked -and $ffprobeLocked) {
    [ordered]@{
        status = "PASS"
        action = "REUSED"
        version = $version
        install_path = [string]$lock.install_path
        ffmpeg_sha256 = (Get-Sha256 -Path $ffmpegPath)
        ffprobe_sha256 = (Get-Sha256 -Path $ffprobePath)
    } | ConvertTo-Json -Depth 5
    exit 0
}

if (Test-Path -LiteralPath $installRoot) {
    throw "Installed FFmpeg directory exists but does not match the lock file. No files were overwritten."
}

New-Item -ItemType Directory -Path $downloadRoot -Force | Out-Null
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$archiveValid = $false
if (-not $ForceDownload -and (Test-Path -LiteralPath $archivePath -PathType Leaf)) {
    $archiveValid = (Get-Sha256 -Path $archivePath) -eq ([string]$lock.archive.sha256).ToLowerInvariant()
}

if (-not $archiveValid) {
    if (Test-Path -LiteralPath $archivePath -PathType Leaf) {
        Remove-Item -LiteralPath $archivePath -Force
    }
    Invoke-WebRequest -UseBasicParsing -Uri ([string]$lock.archive.download_url) -OutFile $archivePath
}

$archiveHash = Get-Sha256 -Path $archivePath
if ($archiveHash -ne ([string]$lock.archive.sha256).ToLowerInvariant()) {
    throw "Downloaded FFmpeg archive SHA-256 does not match the lock file."
}

Add-Type -AssemblyName System.IO.Compression.FileSystem
$archive = [System.IO.Compression.ZipFile]::OpenRead($archivePath)
try {
    if ($archive.Entries.Count -eq 0) {
        throw "FFmpeg archive is empty."
    }
    foreach ($entry in $archive.Entries) {
        if (-not (Test-SafeArchiveEntry -Name $entry.FullName)) {
            throw "Unsafe archive entry rejected: $($entry.FullName)"
        }
    }
}
finally {
    $archive.Dispose()
}

if (Test-Path -LiteralPath $stagingPath) {
    Remove-Item -LiteralPath $stagingPath -Recurse -Force
}

try {
    Expand-Archive -LiteralPath $archivePath -DestinationPath $stagingPath
    $packageRoot = Join-Path $stagingPath ([string]$lock.archive.package_root)
    $stagedFfmpeg = Join-Path $packageRoot "bin/ffmpeg.exe"
    $stagedFfprobe = Join-Path $packageRoot "bin/ffprobe.exe"

    if (-not (Test-LockedBinary -Path $stagedFfmpeg -ExpectedHash ([string]$lock.binaries.ffmpeg.sha256))) {
        throw "Staged ffmpeg.exe does not match the lock file."
    }
    if (-not (Test-LockedBinary -Path $stagedFfprobe -ExpectedHash ([string]$lock.binaries.ffprobe.sha256))) {
        throw "Staged ffprobe.exe does not match the lock file."
    }
    if (-not (Test-Path -LiteralPath (Join-Path $packageRoot "README.txt") -PathType Leaf)) {
        throw "Staged FFmpeg package is missing README.txt."
    }
    if (-not (Test-Path -LiteralPath (Join-Path $packageRoot "LICENSE") -PathType Leaf)) {
        throw "Staged FFmpeg package is missing LICENSE."
    }

    New-Item -ItemType Directory -Path (Split-Path -Parent $installRoot) -Force | Out-Null
    Move-Item -LiteralPath $packageRoot -Destination $installRoot
}
finally {
    if (Test-Path -LiteralPath $stagingPath) {
        Remove-Item -LiteralPath $stagingPath -Recurse -Force
    }
}

[ordered]@{
    status = "PASS"
    action = "INSTALLED"
    version = $version
    archive_sha256 = $archiveHash
    install_path = [string]$lock.install_path
    ffmpeg_sha256 = (Get-Sha256 -Path $ffmpegPath)
    ffprobe_sha256 = (Get-Sha256 -Path $ffprobePath)
} | ConvertTo-Json -Depth 5
