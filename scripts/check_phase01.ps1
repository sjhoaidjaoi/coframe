param(
    [switch]$RequireDatabase
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$failures = New-Object 'System.Collections.Generic.List[string]'
$blockers = New-Object 'System.Collections.Generic.List[string]'
$notes = New-Object 'System.Collections.Generic.List[string]'

function Invoke-Checked {
    param(
        [string]$Name,
        [scriptblock]$Command
    )
    & $Command
    if ($LASTEXITCODE -ne 0) {
        $failures.Add("$Name failed with exit code $LASTEXITCODE")
    }
}

Push-Location $repoRoot
try {
    Invoke-Checked "ruff" { & ".venv/Scripts/ruff.exe" check . }
    Invoke-Checked "mypy" { & ".venv/Scripts/mypy.exe" }
    Invoke-Checked "pytest" { & ".venv/Scripts/python.exe" -m pytest -q }
    Invoke-Checked "android" { & "scripts/build_android.ps1" }

    if ($RequireDatabase) {
        if (-not (Test-Path ".env.test")) {
            $failures.Add("Database integration requested but .env.test is absent")
        }
        else {
            Invoke-Checked "mysql-integration" { & "scripts/run_backend_tests.ps1" -Integration }
        }
    }

    if (-not (Test-Path ".env.test")) {
        $blockers.Add("MYSQL_INTEGRATION_NOT_RUN: .env.test is absent")
    }
    $adb = Join-Path $repoRoot ".tools/android-sdk/platform-tools/adb.exe"
    if (Test-Path $adb) {
        $deviceLines = @(& $adb devices | Select-Object -Skip 1 | Where-Object { $_.Trim() })
        if ($deviceLines.Count -eq 0) {
            $blockers.Add("ANDROID_DEVICE_NOT_RUN: adb has no connected device")
        }
    }
    else {
        $blockers.Add("ANDROID_DEVICE_NOT_RUN: adb is absent")
    }
    $remote = @(& git remote)
    if ($remote.Count -eq 0) {
        $notes.Add("REMOTE_CI_NOT_RUN: repository has no remote")
    }

    $result = [ordered]@{
        checked_at_utc = (Get-Date).ToUniversalTime().ToString("o")
        failures = @($failures)
        blockers = @($blockers)
        notes = @($notes)
        check_status = if ($failures.Count -eq 0) { "PASS" } else { "FAIL" }
        stage_status = if ($failures.Count -gt 0) { "FAIL" } elseif ($blockers.Count -gt 0) { "BLOCKED" } else { "PASS" }
    }
    $result | ConvertTo-Json -Depth 4
    if ($failures.Count -gt 0) {
        exit 1
    }
}
finally {
    Pop-Location
}
