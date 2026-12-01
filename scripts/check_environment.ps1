$ErrorActionPreference = "Continue"

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$jdk = Join-Path $repoRoot ".tools/jdk17/jdk-17.0.21.1+2"
$androidSdk = Join-Path $repoRoot ".tools/android-sdk"
$python = Join-Path $repoRoot ".venv/Scripts/python.exe"
$projectFfmpeg = Join-Path $repoRoot ".tools/ffmpeg/9.1/bin/ffmpeg.exe"
$projectFfprobe = Join-Path $repoRoot ".tools/ffmpeg/9.1/bin/ffprobe.exe"

$result = [ordered]@{
    checked_at_utc = (Get-Date).ToUniversalTime().ToString("o")
    project_root = $repoRoot
    os = [Environment]::OSVersion.VersionString
    powershell = $PSVersionTable.PSVersion.ToString()
    git = if (Get-Command git -ErrorAction SilentlyContinue) { (& git --version) } else { $null }
    system_python = if (Get-Command python -ErrorAction SilentlyContinue) { (& python --version 2>&1 | Out-String).Trim() } else { $null }
    python_launcher = if (Get-Command py -ErrorAction SilentlyContinue) { (& py -0p 2>&1 | Out-String).Trim() } else { $null }
    project_python = if (Test-Path $python) { (& $python --version 2>&1 | Out-String).Trim() } else { $null }
    uv = if (Test-Path (Join-Path $repoRoot ".tools/bin/uv.exe")) { (& (Join-Path $repoRoot ".tools/bin/uv.exe") --version) } else { $null }
    system_java = if (Get-Command java -ErrorAction SilentlyContinue) { (& cmd.exe /c "java -version 2>&1" | Out-String).Trim() } else { $null }
    project_java = if (Test-Path (Join-Path $jdk "bin/java.exe")) { (& cmd.exe /c "`"$(Join-Path $jdk 'bin/java.exe')`" -version 2>&1" | Out-String).Trim() } else { $null }
    android_sdk = $androidSdk
    adb = if (Test-Path (Join-Path $androidSdk "platform-tools/adb.exe")) { Join-Path $androidSdk "platform-tools/adb.exe" } else { $null }
    android_platforms = if (Test-Path (Join-Path $androidSdk "platforms")) { Get-ChildItem -LiteralPath (Join-Path $androidSdk "platforms") -Directory | ForEach-Object Name } else { @() }
    android_build_tools = if (Test-Path (Join-Path $androidSdk "build-tools")) { Get-ChildItem -LiteralPath (Join-Path $androidSdk "build-tools") -Directory | ForEach-Object Name } else { @() }
    android_studio = @(
        "C:\Program Files\Android\Android Studio\bin\studio64.exe",
        "D:\Android Studio\bin\studio64.exe"
    ) | Where-Object { Test-Path -LiteralPath $_ }
    gradle_wrapper = Test-Path (Join-Path $repoRoot "android/gradlew.bat")
    ffmpeg = if (Get-Command ffmpeg -ErrorAction SilentlyContinue) { (Get-Command ffmpeg).Source } else { $null }
    ffprobe = if (Get-Command ffprobe -ErrorAction SilentlyContinue) { (Get-Command ffprobe).Source } else { $null }
    project_ffmpeg = if (Test-Path -LiteralPath $projectFfmpeg) { $projectFfmpeg } else { $null }
    project_ffprobe = if (Test-Path -LiteralPath $projectFfprobe) { $projectFfprobe } else { $null }
    docker = if (Get-Command docker -ErrorAction SilentlyContinue) { (& docker --version) } else { $null }
    mysql_client = if (Get-Command mysql -ErrorAction SilentlyContinue) { (& mysql --version) } else { $null }
    mysql_service = Get-Service | Where-Object { $_.Name -match "mysql" } | ForEach-Object {
        [pscustomobject]@{ Status = $_.Status.ToString(); Name = $_.Name; DisplayName = $_.DisplayName }
    }
    mysql_port_3306 = [bool](Test-NetConnection -ComputerName 127.0.0.1 -Port 3306 -InformationLevel Quiet -WarningAction SilentlyContinue)
}

$result | ConvertTo-Json -Depth 6
