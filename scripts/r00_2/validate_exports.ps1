# R00.2 export validation: probe the command-produced MP4, check container/codec/
# resolution/frame rate/duration/audio presence, decode every frame, and write a
# machine-readable evidence file.
#
# Usage:
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts/r00_2/validate_exports.ps1
[CmdletBinding()]
param(
  [string]$Artifact = ".tools/r00.2/artifacts/r002-command-demo-1080p.mp4",
  [string]$Evidence = ".tools/r00.2/evidence/export-validation.json",
  [int]$ExpectedWidth = 1920,
  [int]$ExpectedHeight = 1080,
  [double]$ExpectedFps = 30,
  [double]$ExpectedDuration = 5.67,
  [double]$DurationTolerance = 0.08
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
Set-Location $repoRoot

$ffprobe = Join-Path $repoRoot ".tools/ffmpeg/9.1/bin/ffprobe.exe"
$ffmpeg = Join-Path $repoRoot ".tools/ffmpeg/9.1/bin/ffmpeg.exe"
if (-not (Test-Path $ffprobe)) { throw "ffprobe not found at $ffprobe" }
if (-not (Test-Path $ffmpeg)) { throw "ffmpeg not found at $ffmpeg" }
if (-not (Test-Path $Artifact)) { throw "artifact not found at $Artifact" }

$probeJson = & $ffprobe -v error -print_format json -show_format -show_streams $Artifact
if ($LASTEXITCODE -ne 0) { throw "ffprobe failed with exit code $LASTEXITCODE" }
$probe = $probeJson | ConvertFrom-Json

$video = $probe.streams | Where-Object { $_.codec_type -eq "video" } | Select-Object -First 1
$audio = $probe.streams | Where-Object { $_.codec_type -eq "audio" } | Select-Object -First 1
if (-not $video) { throw "no video stream in $Artifact" }

$fpsParts = ($video.r_frame_rate -split "/")
$fps = [double]$fpsParts[0] / [double]$fpsParts[1]
$videoDuration = [double]$video.duration
$audioDuration = if ($audio) { [double]$audio.duration } else { 0 }
$avDeltaMs = if ($audio) { [Math]::Abs($videoDuration - $audioDuration) * 1000 } else { 0 }

# Decode every frame; any decode error fails the check.
$decodeOutput = & $ffmpeg -v error -i $Artifact -f null - 2>&1
$decodeExit = $LASTEXITCODE
$decodeErrors = @($decodeOutput | Where-Object { "$_".Trim().Length -gt 0 })

$checks = [ordered]@{
  container_is_mp4        = ($probe.format.format_name -match "mp4")
  video_codec_h264        = ($video.codec_name -eq "h264")
  audio_stream_present    = [bool]$audio
  audio_codec_aac         = ($audio -and $audio.codec_name -eq "aac")
  width_matches           = ([int]$video.width -eq $ExpectedWidth)
  height_matches          = ([int]$video.height -eq $ExpectedHeight)
  fps_matches             = ([Math]::Abs($fps - $ExpectedFps) -lt 0.01)
  duration_within_tolerance = ([Math]::Abs($videoDuration - $ExpectedDuration) -le $DurationTolerance)
  av_duration_delta_bounded = ($avDeltaMs -le 40)
  full_decode_clean       = ($decodeExit -eq 0 -and $decodeErrors.Count -eq 0)
}

$failed = @($checks.Keys | Where-Object { -not $checks[$_] })
$result = if ($failed.Count -eq 0) { "PASS" } else { "FAIL" }

$summary = [ordered]@{
  schema_version = "coframe.r002-export-validation/v1"
  generated_at_utc = (Get-Date).ToUniversalTime().ToString("o")
  artifact = $Artifact
  artifact_bytes = (Get-Item $Artifact).Length
  artifact_sha256 = (Get-FileHash -Algorithm SHA256 $Artifact).Hash.ToLowerInvariant()
  format = $probe.format.format_name
  video = [ordered]@{
    codec = $video.codec_name
    profile = $video.profile
    width = [int]$video.width
    height = [int]$video.height
    fps = $fps
    pix_fmt = $video.pix_fmt
    color_range = $video.color_range
    duration_seconds = $videoDuration
  }
  audio = if ($audio) { [ordered]@{
    codec = $audio.codec_name
    sample_rate = [int]$audio.sample_rate
    channels = [int]$audio.channels
    duration_seconds = $audioDuration
  } } else { $null }
  av_duration_delta_ms = [Math]::Round($avDeltaMs, 3)
  decode = [ordered]@{
    exit_code = $decodeExit
    error_lines = $decodeErrors.Count
  }
  checks = $checks
  failed_checks = $failed
  result = $result
}

$evidenceDir = Split-Path -Parent $Evidence
if (-not (Test-Path $evidenceDir)) { New-Item -ItemType Directory -Path $evidenceDir -Force | Out-Null }
$summary | ConvertTo-Json -Depth 6 | Set-Content -Path $Evidence -Encoding utf8

$summary | ConvertTo-Json -Depth 6
if ($result -ne "PASS") {
  Write-Error "export validation FAILED: $($failed -join ', ')"
  exit 1
}
exit 0
