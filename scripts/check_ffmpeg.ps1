$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$lockPath = Join-Path $repoRoot "infra/toolchains/ffmpeg.lock.json"
$failures = New-Object 'System.Collections.Generic.List[string]'
$commands = New-Object 'System.Collections.Generic.List[object]'

function Get-Sha256 {
    param([string]$Path)
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Invoke-CapturedTool {
    param(
        [string]$Name,
        [string]$Executable,
        [string[]]$Arguments
    )

    $watch = [System.Diagnostics.Stopwatch]::StartNew()
    $output = & $Executable @Arguments 2>&1
    $exitCode = $LASTEXITCODE
    $watch.Stop()
    $text = ($output | ForEach-Object { $_.ToString() }) -join [Environment]::NewLine

    $commands.Add([ordered]@{
        name = $Name
        executable = $Executable
        arguments = $Arguments
        exit_code = $exitCode
        duration_ms = $watch.ElapsedMilliseconds
    })

    return [pscustomobject]@{
        ExitCode = $exitCode
        Output = $text
    }
}

function Test-TableName {
    param(
        [string]$Text,
        [string]$Name
    )

    foreach ($line in ($Text -split "\r?\n")) {
        $parts = @($line.Trim() -split "\s+" | Where-Object { $_ })
        if ($parts.Count -ge 2 -and $parts[1] -eq $Name) {
            return $true
        }
    }
    return $false
}

function Test-ProtocolName {
    param(
        [string]$Text,
        [string]$Name
    )

    $tokens = $Text -split "[,\s]+" | Where-Object { $_ }
    return [bool]($tokens -contains $Name)
}

function Add-RequiredCapabilities {
    param(
        [string]$Category,
        [string]$Text,
        [string[]]$Names,
        [string]$Matcher
    )

    foreach ($name in $Names) {
        $found = if ($Matcher -eq "protocol") {
            Test-ProtocolName -Text $Text -Name $name
        }
        else {
            Test-TableName -Text $Text -Name $name
        }
        if (-not $found) {
            $failures.Add("MISSING_${Category}_$name")
        }
    }
}

if (-not (Test-Path -LiteralPath $lockPath -PathType Leaf)) {
    throw "FFmpeg lock file is missing: $lockPath"
}

$lock = Get-Content -Raw -LiteralPath $lockPath | ConvertFrom-Json
$ffmpeg = Join-Path $repoRoot ([string]$lock.binaries.ffmpeg.path)
$ffprobe = Join-Path $repoRoot ([string]$lock.binaries.ffprobe.path)

foreach ($binary in @(
    [pscustomobject]@{ Path = $ffmpeg; Expected = [string]$lock.binaries.ffmpeg.sha256 },
    [pscustomobject]@{ Path = $ffprobe; Expected = [string]$lock.binaries.ffprobe.sha256 }
)) {
    if (-not (Test-Path -LiteralPath $binary.Path -PathType Leaf)) {
        $failures.Add("MISSING_BINARY_$([System.IO.Path]::GetFileName($binary.Path))")
        continue
    }
    $actual = Get-Sha256 -Path $binary.Path
    if ($actual -ne $binary.Expected.ToLowerInvariant()) {
        $failures.Add("HASH_MISMATCH_$([System.IO.Path]::GetFileName($binary.Path))")
    }
}

if ($failures.Count -eq 0) {
    $ffmpegVersion = Invoke-CapturedTool -Name "ffmpeg_version" -Executable $ffmpeg -Arguments @("-hide_banner", "-version")
    $ffprobeVersion = Invoke-CapturedTool -Name "ffprobe_version" -Executable $ffprobe -Arguments @("-hide_banner", "-version")
    $buildConf = Invoke-CapturedTool -Name "ffmpeg_buildconf" -Executable $ffmpeg -Arguments @("-hide_banner", "-buildconf")
    $encoders = Invoke-CapturedTool -Name "ffmpeg_encoders" -Executable $ffmpeg -Arguments @("-hide_banner", "-encoders")
    $decoders = Invoke-CapturedTool -Name "ffmpeg_decoders" -Executable $ffmpeg -Arguments @("-hide_banner", "-decoders")
    $formats = Invoke-CapturedTool -Name "ffmpeg_formats" -Executable $ffmpeg -Arguments @("-hide_banner", "-formats")
    $filters = Invoke-CapturedTool -Name "ffmpeg_filters" -Executable $ffmpeg -Arguments @("-hide_banner", "-filters")
    $protocols = Invoke-CapturedTool -Name "ffmpeg_protocols" -Executable $ffmpeg -Arguments @("-hide_banner", "-protocols")

    foreach ($result in @($ffmpegVersion, $ffprobeVersion, $buildConf, $encoders, $decoders, $formats, $filters, $protocols)) {
        if ($result.ExitCode -ne 0) {
            $failures.Add("TOOL_COMMAND_FAILED")
        }
    }

    if ($ffmpegVersion.Output -notmatch "ffmpeg version $([regex]::Escape([string]$lock.version))-") {
        $failures.Add("FFMPEG_VERSION_MISMATCH")
    }
    if ($ffprobeVersion.Output -notmatch "ffprobe version $([regex]::Escape([string]$lock.version))-") {
        $failures.Add("FFPROBE_VERSION_MISMATCH")
    }

    foreach ($flag in $lock.build.required_configure_flags) {
        if ($buildConf.Output -notmatch ([regex]::Escape([string]$flag) + "(\s|$)")) {
            $failures.Add("MISSING_CONFIGURE_FLAG_$flag")
        }
    }

    Add-RequiredCapabilities -Category "ENCODER" -Text $encoders.Output -Names @("libx264", "aac", "mjpeg", "png") -Matcher "table"
    Add-RequiredCapabilities -Category "DECODER" -Text $decoders.Output -Names @("h264", "hevc", "aac") -Matcher "table"
    Add-RequiredCapabilities -Category "FORMAT" -Text $formats.Output -Names @("mp4", "mov") -Matcher "table"
    Add-RequiredCapabilities -Category "FILTER" -Text $filters.Output -Names @(
        "scale", "pad", "crop", "fps", "trim", "setpts", "atrim", "asetpts", "aresample", "concat", "transpose"
    ) -Matcher "table"
    Add-RequiredCapabilities -Category "PROTOCOL" -Text $protocols.Output -Names @("file") -Matcher "protocol"
}

$finalStatus = "FAIL"
if ($failures.Count -eq 0) {
    $finalStatus = "PASS"
}

$result = [pscustomobject]@{
    checked_at_utc = (Get-Date).ToUniversalTime().ToString("o")
    status = $finalStatus
    version = [string]$lock.version
    platform = [string]$lock.platform
    architecture = [string]$lock.architecture
    install_path = [string]$lock.install_path
    failures = $failures.ToArray()
    commands = $commands.ToArray()
}
$result | ConvertTo-Json -Depth 8

if ($failures.Count -gt 0) {
    exit 1
}
