param(
    [string]$OutputRoot
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$lockPath = Join-Path $repoRoot "infra/toolchains/ffmpeg.lock.json"
$lock = Get-Content -Raw -LiteralPath $lockPath | ConvertFrom-Json
$ffmpeg = Join-Path $repoRoot ([string]$lock.binaries.ffmpeg.path)
$ffprobe = Join-Path $repoRoot ([string]$lock.binaries.ffprobe.path)

if (-not (Test-Path -LiteralPath $ffmpeg -PathType Leaf) -or -not (Test-Path -LiteralPath $ffprobe -PathType Leaf)) {
    throw "Project FFmpeg or FFprobe is missing. Run scripts/setup_ffmpeg.ps1 first."
}

$stamp = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ")
if ([string]::IsNullOrWhiteSpace($OutputRoot)) {
    $outputRoot = Join-Path $repoRoot ".tools/media-smoke"
}
else {
    $outputRoot = [System.IO.Path]::GetFullPath($OutputRoot)
}

$dirName = "Coframe " + [char]0x4E2D + [char]0x6587 + " " + [char]0x7A7A + [char]0x683C + " " + $stamp
$workDir = Join-Path $outputRoot $dirName
New-Item -ItemType Directory -Path $workDir -Force | Out-Null

$results = New-Object 'System.Collections.Generic.List[object]'
$failures = New-Object 'System.Collections.Generic.List[string]'
$reportPath = Join-Path $workDir "smoke-report.json"

function Add-Result {
    param(
        [string]$Name,
        [string]$Status,
        [string]$Detail,
        [string]$Artifact
    )

    $results.Add([ordered]@{
        name = $Name
        status = $Status
        detail = $Detail
        artifact = $Artifact
    })
    if ($Status -eq "FAIL") {
        $failures.Add($Name)
    }
}

function Invoke-NativeCommand {
    param(
        [string]$Name,
        [string]$Executable,
        [string[]]$Arguments,
        [bool]$AllowFailure = $false,
        [bool]$ExpectedFailure = $false
    )

    $safeName = $Name -replace "[^A-Za-z0-9_.-]", "_"
    $logPath = Join-Path $workDir "$safeName.log"
    $watch = [System.Diagnostics.Stopwatch]::StartNew()
    $previousErrorAction = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $output = & $Executable @Arguments 2>&1
    }
    finally {
        $ErrorActionPreference = $previousErrorAction
    }
    $exitCode = $LASTEXITCODE
    $watch.Stop()
    $text = ($output | ForEach-Object { $_.ToString() }) -join [Environment]::NewLine
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($logPath, $text, $utf8)

    if ($ExpectedFailure) {
        $status = if ($exitCode -ne 0) { "PASS" } else { "FAIL" }
    }
    else {
        $status = if ($exitCode -eq 0) { "PASS" } else { "FAIL" }
    }
    $results.Add([ordered]@{
        name = $Name
        type = "command"
        executable = $Executable
        arguments = $Arguments
        exit_code = $exitCode
        duration_ms = $watch.ElapsedMilliseconds
        log = $logPath
        status = $status
    })

    if (-not $AllowFailure -and $exitCode -ne 0) {
        throw "$Name failed with exit code $exitCode. See $logPath"
    }

    return [pscustomobject]@{
        ExitCode = $exitCode
        Output = $text
        LogPath = $logPath
    }
}

function Assert-Smoke {
    param(
        [string]$Name,
        [bool]$Condition,
        [string]$Detail,
        [string]$Artifact
    )

    $status = if ($Condition) { "PASS" } else { "FAIL" }
    Add-Result -Name $Name -Status $status -Detail $Detail -Artifact $Artifact
}

function Get-ProbeInfo {
    param(
        [string]$Name,
        [string]$InputPath
    )

    $probe = Invoke-NativeCommand -Name $Name -Executable $ffprobe -Arguments @(
        "-v", "error",
        "-print_format", "json",
        "-show_format",
        "-show_streams",
        $InputPath
    )
    return $probe.Output | ConvertFrom-Json
}

function Add-ArtifactHashes {
    param([string[]]$Paths)

    foreach ($path in $Paths) {
        if (Test-Path -LiteralPath $path -PathType Leaf) {
            $item = Get-Item -LiteralPath $path
            $results.Add([ordered]@{
                name = "artifact_$($item.BaseName)"
                type = "artifact"
                path = $item.FullName
                size_bytes = $item.Length
                sha256 = (Get-FileHash -LiteralPath $item.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
                status = "INFO"
            })
        }
    }
}

function Close-Resource {
    param($Value)
    if ($null -ne $Value) {
        $Value.Dispose()
    }
}

try {
    $main = Join-Path $workDir "A_h264_aac.mp4"
    $noAudio = Join-Path $workDir "C_no_audio.mp4"
    $thumbnail = Join-Path $workDir "D_thumbnail.jpg"
    $proxy = Join-Path $workDir "E_proxy.mp4"
    $clip = Join-Path $workDir "F_clip.mp4"
    $segmentOne = Join-Path $workDir "G_segment_1.mp4"
    $segmentTwo = Join-Path $workDir "G_segment_2.mp4"
    $concat = Join-Path $workDir "G_concat.mp4"
    $corrupt = Join-Path $workDir "H_truncated.mp4"
    $filterGraph = Join-Path $workDir "K_filter_graph.mp4"
    $movContainer = Join-Path $workDir "L_container.mov"
    $hevc = Join-Path $workDir "M_hevc.mp4"

    Invoke-NativeCommand -Name "A_generate_h264_aac" -Executable $ffmpeg -Arguments @(
        "-hide_banner", "-y",
        "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30:duration=5",
        "-f", "lavfi", "-i", "sine=frequency=1000:sample_rate=48000:duration=5",
        "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart",
        $main
    ) | Out-Null
    Assert-Smoke -Name "A_output_exists" -Condition (Test-Path -LiteralPath $main -PathType Leaf) -Detail "5-second H.264/AAC MP4 generated" -Artifact $main

    $mainInfo = Get-ProbeInfo -Name "B_ffprobe_main" -InputPath $main
    $mainVideo = @($mainInfo.streams | Where-Object codec_type -eq "video")
    $mainAudio = @($mainInfo.streams | Where-Object codec_type -eq "audio")
    $mainDuration = [double]$mainInfo.format.duration
    Assert-Smoke -Name "B_video_h264" -Condition ($mainVideo.Count -eq 1 -and $mainVideo[0].codec_name -eq "h264") -Detail "Video codec is H.264" -Artifact $main
    Assert-Smoke -Name "B_audio_aac" -Condition ($mainAudio.Count -eq 1 -and $mainAudio[0].codec_name -eq "aac") -Detail "Audio codec is AAC" -Artifact $main
    Assert-Smoke -Name "B_resolution" -Condition ($mainVideo.Count -eq 1 -and [int]$mainVideo[0].width -eq 1280 -and [int]$mainVideo[0].height -eq 720) -Detail "Resolution is 1280x720" -Artifact $main
    Assert-Smoke -Name "B_pixel_format" -Condition ($mainVideo.Count -eq 1 -and $mainVideo[0].pix_fmt -eq "yuv420p") -Detail "Pixel format is yuv420p" -Artifact $main
    Assert-Smoke -Name "B_duration" -Condition ($mainDuration -ge 4.8 -and $mainDuration -le 5.2) -Detail "Duration is $mainDuration seconds" -Artifact $main
    Assert-Smoke -Name "B_time_base" -Condition ($mainVideo.Count -eq 1 -and -not [string]::IsNullOrWhiteSpace([string]$mainVideo[0].time_base)) -Detail "Video time_base is present" -Artifact $main

    Invoke-NativeCommand -Name "C_generate_no_audio" -Executable $ffmpeg -Arguments @(
        "-hide_banner", "-y",
        "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=2",
        "-an", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
        $noAudio
    ) | Out-Null
    $noAudioInfo = Get-ProbeInfo -Name "C_ffprobe_no_audio" -InputPath $noAudio
    $noAudioVideo = @($noAudioInfo.streams | Where-Object codec_type -eq "video")
    $noAudioTracks = @($noAudioInfo.streams | Where-Object codec_type -eq "audio")
    Assert-Smoke -Name "C_audio_absent" -Condition ($noAudioVideo.Count -eq 1 -and $noAudioTracks.Count -eq 0) -Detail "No audio stream is reported" -Artifact $noAudio

    Invoke-NativeCommand -Name "K_filter_graph" -Executable $ffmpeg -Arguments @(
        "-hide_banner", "-y",
        "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=2",
        "-f", "lavfi", "-i", "sine=frequency=880:sample_rate=48000:duration=2",
        "-vf", "trim=duration=1,setpts=PTS-STARTPTS,fps=30,scale=480:270,crop=320:240,pad=360:240:20:0,transpose=1",
        "-af", "atrim=duration=1,asetpts=PTS-STARTPTS,aresample=44100",
        "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-shortest", $filterGraph
    ) | Out-Null
    $filterInfo = Get-ProbeInfo -Name "K_ffprobe_filter_graph" -InputPath $filterGraph
    $filterVideo = @($filterInfo.streams | Where-Object codec_type -eq "video")
    $filterAudio = @($filterInfo.streams | Where-Object codec_type -eq "audio")
    Assert-Smoke -Name "K_filter_chain_valid" -Condition (
        $filterVideo.Count -eq 1 -and
        [int]$filterVideo[0].width -eq 240 -and
        [int]$filterVideo[0].height -eq 360 -and
        $filterAudio.Count -eq 1 -and
        [int]$filterAudio[0].sample_rate -eq 44100
    ) -Detail "trim/setpts/fps/scale/crop/pad/transpose and atrim/asetpts/aresample executed" -Artifact $filterGraph

    Invoke-NativeCommand -Name "L_mov_remux" -Executable $ffmpeg -Arguments @(
        "-hide_banner", "-y", "-i", $main, "-t", "1", "-map", "0", "-c", "copy", $movContainer
    ) | Out-Null
    $movInfo = Get-ProbeInfo -Name "L_ffprobe_mov" -InputPath $movContainer
    Assert-Smoke -Name "L_mov_valid" -Condition ($movInfo.format.format_name -match "mov") -Detail "MOV container was produced and recognized" -Artifact $movContainer

    Invoke-NativeCommand -Name "M_generate_hevc" -Executable $ffmpeg -Arguments @(
        "-hide_banner", "-y",
        "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=24:duration=1",
        "-c:v", "libx265", "-preset", "ultrafast", "-x265-params", "log-level=error",
        "-pix_fmt", "yuv420p", "-an", $hevc
    ) | Out-Null
    $hevcInfo = Get-ProbeInfo -Name "M_ffprobe_hevc" -InputPath $hevc
    $hevcVideo = @($hevcInfo.streams | Where-Object codec_type -eq "video")
    Invoke-NativeCommand -Name "M_decode_hevc" -Executable $ffmpeg -Arguments @(
        "-hide_banner", "-v", "error", "-xerror", "-i", $hevc, "-f", "null", "-"
    ) | Out-Null
    Assert-Smoke -Name "M_hevc_decode_valid" -Condition ($hevcVideo.Count -eq 1 -and $hevcVideo[0].codec_name -eq "hevc") -Detail "HEVC sample was probed and fully decoded" -Artifact $hevc

    Invoke-NativeCommand -Name "D_thumbnail" -Executable $ffmpeg -Arguments @(
        "-hide_banner", "-y", "-ss", "2.0", "-i", $main,
        "-frames:v", "1", "-q:v", "2", $thumbnail
    ) | Out-Null
    $thumbnailInfo = Get-ProbeInfo -Name "D_ffprobe_thumbnail" -InputPath $thumbnail
    $thumbnailVideo = @($thumbnailInfo.streams | Where-Object codec_type -eq "video")
    Invoke-NativeCommand -Name "D_decode_thumbnail" -Executable $ffmpeg -Arguments @(
        "-hide_banner", "-v", "error", "-i", $thumbnail, "-f", "null", "-"
    ) | Out-Null
    Assert-Smoke -Name "D_thumbnail_valid" -Condition ((Test-Path -LiteralPath $thumbnail -PathType Leaf) -and $thumbnailVideo.Count -eq 1) -Detail "JPEG thumbnail exists and decodes" -Artifact $thumbnail

    Invoke-NativeCommand -Name "E_proxy" -Executable $ffmpeg -Arguments @(
        "-hide_banner", "-y", "-i", $main,
        "-vf", "scale=640:360",
        "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "96k", $proxy
    ) | Out-Null
    $proxyInfo = Get-ProbeInfo -Name "E_ffprobe_proxy" -InputPath $proxy
    $proxyVideo = @($proxyInfo.streams | Where-Object codec_type -eq "video")
    $proxyAudio = @($proxyInfo.streams | Where-Object codec_type -eq "audio")
    $proxyDuration = [double]$proxyInfo.format.duration
    Assert-Smoke -Name "E_proxy_valid" -Condition (
        $proxyVideo.Count -eq 1 -and
        $proxyVideo[0].codec_name -eq "h264" -and
        [int]$proxyVideo[0].width -eq 640 -and
        [int]$proxyVideo[0].height -eq 360 -and
        $proxyAudio.Count -eq 1 -and
        $proxyDuration -ge 4.8 -and
        $proxyDuration -le 5.2
    ) -Detail "Proxy is 640x360 H.264/AAC with duration $proxyDuration" -Artifact $proxy

    Invoke-NativeCommand -Name "F_clip" -Executable $ffmpeg -Arguments @(
        "-hide_banner", "-y", "-ss", "1.0", "-t", "2.0", "-i", $main,
        "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", $clip
    ) | Out-Null
    $clipInfo = Get-ProbeInfo -Name "F_ffprobe_clip" -InputPath $clip
    $clipDuration = [double]$clipInfo.format.duration
    Assert-Smoke -Name "F_clip_valid" -Condition ($clipDuration -ge 1.75 -and $clipDuration -le 2.25) -Detail "Trimmed clip duration is $clipDuration seconds" -Artifact $clip

    foreach ($segment in @(
        [pscustomobject]@{ Path = $segmentOne; Color = "red" },
        [pscustomobject]@{ Path = $segmentTwo; Color = "blue" }
    )) {
        Invoke-NativeCommand -Name "G_generate_$($segment.Color)" -Executable $ffmpeg -Arguments @(
            "-hide_banner", "-y",
            "-f", "lavfi", "-i", "color=c=$($segment.Color):size=640x360:rate=30:duration=2",
            "-f", "lavfi", "-i", "sine=frequency=600:sample_rate=48000:duration=2",
            "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-shortest", $segment.Path
        ) | Out-Null
    }
    Invoke-NativeCommand -Name "G_concat" -Executable $ffmpeg -Arguments @(
        "-hide_banner", "-y", "-i", $segmentOne, "-i", $segmentTwo,
        "-filter_complex", "[0:v:0][0:a:0][1:v:0][1:a:0]concat=n=2:v=1:a=1[v][a]",
        "-map", "[v]", "-map", "[a]",
        "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", $concat
    ) | Out-Null
    $concatInfo = Get-ProbeInfo -Name "G_ffprobe_concat" -InputPath $concat
    $concatDuration = [double]$concatInfo.format.duration
    Assert-Smoke -Name "G_concat_duration" -Condition ($concatDuration -ge 3.75 -and $concatDuration -le 4.25) -Detail "Concatenated duration is $concatDuration seconds" -Artifact $concat

    $inputStream = $null
    $outputStream = $null
    try {
        $inputStream = [System.IO.File]::OpenRead($main)
        $outputStream = [System.IO.File]::Create($corrupt)
        $buffer = New-Object byte[] 65536
        $read = $inputStream.Read($buffer, 0, $buffer.Length)
        if ($read -gt 0) {
            $outputStream.Write($buffer, 0, $read)
        }
    }
    finally {
        Close-Resource -Value $outputStream
        Close-Resource -Value $inputStream
    }
    $corruptProbe = Invoke-NativeCommand -Name "H_probe_truncated" -Executable $ffprobe -Arguments @(
        "-v", "error", "-print_format", "json", "-show_format", "-show_streams", $corrupt
    ) -AllowFailure $true
    $corruptValid = $false
    if ($corruptProbe.ExitCode -eq 0) {
        try {
            $corruptInfo = $corruptProbe.Output | ConvertFrom-Json
            $corruptStreams = @($corruptInfo.streams | Where-Object codec_type -eq "video")
            $corruptValid = $corruptStreams.Count -gt 0 -and -not [string]::IsNullOrWhiteSpace([string]$corruptInfo.format.duration)
        }
        catch {
            $corruptValid = $false
        }
    }
    $corruptDecode = Invoke-NativeCommand -Name "H_decode_truncated" -Executable $ffmpeg -Arguments @(
        "-hide_banner", "-v", "error", "-xerror", "-i", $corrupt,
        "-map", "0", "-f", "null", "-"
    ) -AllowFailure $true -ExpectedFailure $true
    Assert-Smoke -Name "H_truncated_rejected" -Condition ((-not $corruptValid) -or $corruptDecode.ExitCode -ne 0) -Detail "Truncated file was rejected by probe validation or full decode" -Artifact $corrupt

    Invoke-NativeCommand -Name "J_decode_concat" -Executable $ffmpeg -Arguments @(
        "-hide_banner", "-v", "error", "-i", $concat,
        "-map", "0:v:0", "-map", "0:a:0", "-f", "null", "-"
    ) | Out-Null
    Assert-Smoke -Name "I_unicode_space_path" -Condition ($workDir.Contains(" ") -and $workDir -match "[\u4E00-\u9FFF]") -Detail "All operations used a directory with Chinese characters and spaces" -Artifact $workDir
    Assert-Smoke -Name "J_decode_integrity" -Condition ((Test-Path -LiteralPath $concat -PathType Leaf) -and $concatDuration -gt 0) -Detail "Final MP4 was fully decoded by FFmpeg" -Artifact $concat
}
finally {
    Add-ArtifactHashes -Paths @(
        $main, $noAudio, $thumbnail, $proxy, $clip, $segmentOne, $segmentTwo,
        $concat, $corrupt, $filterGraph, $movContainer, $hevc
    )
    $status = if ($failures.Count -eq 0) { "PASS" } else { "FAIL" }
    $report = [ordered]@{
        schema_version = 1
        checked_at_utc = (Get-Date).ToUniversalTime().ToString("o")
        status = $status
        ffmpeg_version = [string]$lock.version
        synthetic_only = $true
        work_directory = $workDir
        failures = $failures.ToArray()
        results = $results.ToArray()
    }
    $json = $report | ConvertTo-Json -Depth 10
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($reportPath, $json, $utf8)
    Write-Output $json
    if ($status -ne "PASS") {
        exit 1
    }
}
