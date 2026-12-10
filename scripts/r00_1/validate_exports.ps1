param(
    [string]$Artifacts = ".tools/r00.1/artifacts",
    [string]$Output = "docs/coframe-v2/evidence/export-validation.json",
    [string]$FFmpegRoot = ".tools/ffmpeg/9.1/bin"
)

$ErrorActionPreference = "Stop"
$ffmpeg = (Resolve-Path (Join-Path $FFmpegRoot "ffmpeg.exe")).Path
$ffprobe = (Resolve-Path (Join-Path $FFmpegRoot "ffprobe.exe")).Path
$artifactsRoot = (Resolve-Path $Artifacts).Path
$outputPath = [System.IO.Path]::GetFullPath((Join-Path (Get-Location) $Output))

function Invoke-FfmpegVolumeDetect {
    param([string]$Path)

    $previousErrorAction = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $lines = & $ffmpeg -hide_banner -i $Path -map "0:a:0" -af "volumedetect" -f null NUL 2>&1
    } finally {
        $ErrorActionPreference = $previousErrorAction
    }
    if ($LASTEXITCODE -ne 0) {
        throw "Audio analysis failed for $Path"
    }
    $mean = $lines | Select-String -Pattern "mean_volume:\s+(-?[0-9.]+) dB" | Select-Object -First 1
    $max = $lines | Select-String -Pattern "max_volume:\s+(-?[0-9.]+) dB" | Select-Object -First 1
    return [ordered]@{
        mean_dbfs = if ($mean) { [double]$mean.Matches[0].Groups[1].Value } else { $null }
        max_dbfs = if ($max) { [double]$max.Matches[0].Groups[1].Value } else { $null }
    }
}

$results = @()
foreach ($file in Get-ChildItem -LiteralPath $artifactsRoot -Filter "*.mp4" -File | Sort-Object Name) {
    $probeText = & $ffprobe -v error -show_entries "format=duration,size:stream=index,codec_name,codec_type,width,height,pix_fmt,color_range,color_space,color_transfer,color_primaries,avg_frame_rate,sample_rate,channels,nb_frames,duration" -of json -- $file.FullName
    if ($LASTEXITCODE -ne 0) {
        throw "FFprobe failed for $($file.FullName)"
    }
    $probe = $probeText | ConvertFrom-Json
    $video = $probe.streams | Where-Object { $_.codec_type -eq "video" } | Select-Object -First 1
    $audio = $probe.streams | Where-Object { $_.codec_type -eq "audio" } | Select-Object -First 1
    $previousErrorAction = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $decode = & $ffmpeg -v error -xerror -i $file.FullName -map "0:v:0" -map "0:a:0" -f null NUL 2>&1
    } finally {
        $ErrorActionPreference = $previousErrorAction
    }
    $decodeExit = $LASTEXITCODE
    $audioLevels = Invoke-FfmpegVolumeDetect -Path $file.FullName
    $hash = (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    $videoDuration = if ($null -ne $video.duration) { [double]$video.duration } else { $null }
    $audioDuration = if ($null -ne $audio.duration) { [double]$audio.duration } else { $null }
    $formatDuration = [double]$probe.format.duration

    $passed =
        $decodeExit -eq 0 -and
        $null -ne $video -and
        $null -ne $audio -and
        $video.codec_name -eq "h264" -and
        $video.pix_fmt -in @("yuv420p", "yuvj420p") -and
        -not [string]::IsNullOrWhiteSpace([string]$video.color_range) -and
        -not [string]::IsNullOrWhiteSpace([string]$video.color_space) -and
        -not [string]::IsNullOrWhiteSpace([string]$video.color_transfer) -and
        -not [string]::IsNullOrWhiteSpace([string]$video.color_primaries) -and
        $audio.codec_name -eq "aac" -and
        $audioLevels.max_dbfs -gt -90

    $results += [ordered]@{
        file_name = $file.Name
        sha256 = $hash
        byte_size = [long]$probe.format.size
        duration_seconds = $formatDuration
        video = [ordered]@{
            codec = $video.codec_name
            width = [int]$video.width
            height = [int]$video.height
            pixel_format = $video.pix_fmt
            color_range = $video.color_range
            color_space = $video.color_space
            color_transfer = $video.color_transfer
            color_primaries = $video.color_primaries
            average_frame_rate = $video.avg_frame_rate
            frames = if ($null -ne $video.nb_frames) { [int]$video.nb_frames } else { $null }
            duration_seconds = $videoDuration
        }
        audio = [ordered]@{
            codec = $audio.codec_name
            sample_rate_hz = [int]$audio.sample_rate
            channels = [int]$audio.channels
            duration_seconds = $audioDuration
            mean_dbfs = $audioLevels.mean_dbfs
            max_dbfs = $audioLevels.max_dbfs
            non_silent = $audioLevels.max_dbfs -gt -90
        }
        av_duration_delta_ms = if ($null -ne $videoDuration -and $null -ne $audioDuration) {
            [math]::Round([math]::Abs($audioDuration - $videoDuration) * 1000, 3)
        } else {
            $null
        }
        full_decode_exit_code = $decodeExit
        full_decode_stderr = ($decode -join "`n")
        result = if ($passed) { "PASS" } else { "FAIL" }
    }
}

$report = [ordered]@{
    schema_version = "coframe.r001-export-validation/v1"
    generated_at_utc = [DateTime]::UtcNow.ToString("o")
    ffmpeg_root = $FFmpegRoot
    artifacts_root = $Artifacts
    files = $results
    summary = [ordered]@{
        total = @($results).Count
        passed = @($results | Where-Object { $_.result -eq "PASS" }).Count
        failed = @($results | Where-Object { $_.result -eq "FAIL" }).Count
        max_av_duration_delta_ms = if (@($results).Count -gt 0) {
            ($results | ForEach-Object { [double]$_["av_duration_delta_ms"] } | Measure-Object -Maximum).Maximum
        } else {
            $null
        }
    }
}

$parent = Split-Path -Parent $outputPath
New-Item -ItemType Directory -Force -Path $parent | Out-Null
$report | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath $outputPath -Encoding utf8
Write-Output ($report | ConvertTo-Json -Depth 10)
