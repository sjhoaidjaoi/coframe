$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "../..")).Path
$scriptRoot = Join-Path $repoRoot "scripts"

Import-Module (Join-Path $scriptRoot "lib/CoFrame.PasswordTools.psm1") -Force
Import-Module (Join-Path $scriptRoot "lib/CoFrame.MySqlTools.psm1") -Force

$results = [ordered]@{
    powershell = $PSVersionTable.PSVersion.ToString()
    files_parsed = 0
    syntax_errors = @()
    password_samples = 0
    password_unique = 0
    password_lengths = @()
    password_format_valid = $false
    diagnostic_categories_valid = $false
    sensitive_error_redaction_valid = $false
    setup_database_argument_present = $false
    setup_has_forbidden_drop_sql = $false
    setup_has_obsolete_random_fill = $false
    repair_confirmation_present = $false
}

$files = Get-ChildItem -LiteralPath $scriptRoot -Recurse -File |
    Where-Object { $_.Extension -in @(".ps1", ".psm1") }
foreach ($file in $files) {
    $tokens = $null
    $parseErrors = $null
    [System.Management.Automation.Language.Parser]::ParseFile(
        $file.FullName,
        [ref]$tokens,
        [ref]$parseErrors
    ) | Out-Null
    foreach ($parseError in $parseErrors) {
        $results.syntax_errors += [pscustomobject]@{
            file = $file.Name
            line = $parseError.Extent.StartLineNumber
            message = $parseError.Message
        }
    }
}
$results.files_parsed = $files.Count

$samples = @(1..500 | ForEach-Object { New-CoFrameRandomPassword })
$results.password_samples = $samples.Count
$results.password_unique = @($samples | Sort-Object -Unique).Count
$results.password_lengths = @($samples | ForEach-Object Length | Sort-Object -Unique)
$results.password_format_valid = -not ($samples |
    Where-Object { $_ -notmatch '^[A-Za-z0-9_-]{43}$' })

$diagnosticCases = @(
    @{ code = 1045; category = "AUTHENTICATION_FAILED" },
    @{ code = 1044; category = "DATABASE_PERMISSION_DENIED" },
    @{ code = 1049; category = "DATABASE_NOT_FOUND" },
    @{ code = 2003; category = "SERVER_UNREACHABLE" },
    @{ code = 2059; category = "AUTH_PLUGIN_INCOMPATIBLE" },
    @{ code = 1130; category = "ACCOUNT_HOST_NOT_ALLOWED" },
    @{ code = 3118; category = "ACCOUNT_LOCKED" }
)
$diagnosticPass = $true
foreach ($case in $diagnosticCases) {
    $safe = Get-CoFrameSafeMySqlFailure `
        -Text ("ERROR {0} (HY000): synthetic diagnostic" -f $case.code) `
        -ExitCode 1
    if ($safe.ErrorCode -ne $case.code -or $safe.Category -ne $case.category) {
        $diagnosticPass = $false
    }
}
$results.diagnostic_categories_valid = $diagnosticPass
$sensitiveSentinel = "SyntheticSecretForRedaction123"
$safeSensitiveError = Get-CoFrameSafeMySqlFailure `
    -Text ("ERROR 1064 (42000): IDENTIFIED BY '{0}' at C:\private\setup.sql" -f $sensitiveSentinel) `
    -ExitCode 1 `
    -SensitiveValues @($sensitiveSentinel)
$results.sensitive_error_redaction_valid = (
    -not $safeSensitiveError.SafeMessage.Contains($sensitiveSentinel) -and
    -not $safeSensitiveError.SafeMessage.Contains("C:\private")
)

$setupText = Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $scriptRoot "setup_mysql.ps1")
$results.setup_database_argument_present = $setupText.Contains('--database=$DatabaseName')
$results.setup_has_forbidden_drop_sql = ($setupText -match '(?i)\bDROP\s+(DATABASE|USER)\b')
$results.setup_has_obsolete_random_fill = ($setupText -match 'RandomNumberGenerator\]::Fill')
$results.repair_confirmation_present = (
    $setupText.Contains('-RepairCredentials') -and
    $setupText.Contains('REPAIR COFRAME')
)

$results | ConvertTo-Json -Depth 6

$failed = (
    $results.syntax_errors.Count -gt 0 -or
    $results.password_unique -ne $results.password_samples -or
    $results.password_lengths.Count -ne 1 -or
    $results.password_lengths[0] -ne 43 -or
    -not $results.password_format_valid -or
    -not $results.diagnostic_categories_valid -or
    -not $results.sensitive_error_redaction_valid -or
    -not $results.setup_database_argument_present -or
    $results.setup_has_forbidden_drop_sql -or
    $results.setup_has_obsolete_random_fill -or
    -not $results.repair_confirmation_present
)
if ($failed) {
    exit 1
}
