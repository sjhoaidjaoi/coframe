param(
    [switch]$SkipTests
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$android = Join-Path $repoRoot "android"
$jdk = Join-Path $repoRoot ".tools/jdk17/jdk-17.0.21.1+2"
$sdk = Join-Path $repoRoot ".tools/android-sdk"

if (-not (Test-Path (Join-Path $android "gradlew.bat"))) {
    throw "Android Gradle Wrapper is missing."
}
if (-not (Test-Path (Join-Path $jdk "bin/java.exe"))) {
    throw "Project JDK 17 is missing."
}
if (-not (Test-Path (Join-Path $sdk "platform-tools/adb.exe"))) {
    throw "Project Android SDK is missing."
}

$env:JAVA_HOME = $jdk
$env:ANDROID_HOME = $sdk
$env:ANDROID_SDK_ROOT = $sdk

Push-Location $android
try {
    & .\gradlew.bat assembleDebug
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & .\gradlew.bat lintDebug
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    if (-not $SkipTests) {
        & .\gradlew.bat testDebugUnitTest
        exit $LASTEXITCODE
    }
}
finally {
    Pop-Location
}
