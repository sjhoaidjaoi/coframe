$ErrorActionPreference = "Stop"

function Get-CoFrameSafeMySqlFailure {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][AllowEmptyString()][string]$Text,
        [Parameter(Mandatory = $true)][int]$ExitCode,
        [AllowEmptyCollection()][string[]]$SensitiveValues = @()
    )

    $errorCode = $null
    $safeMessage = "MySQL client exited with code $ExitCode"
    $match = [regex]::Match($Text, 'ERROR\s+(\d{3,5})(?:\s+\([^)]+\))?\s*:\s*([^\r\n]+)')
    if ($match.Success) {
        $errorCode = [int]$match.Groups[1].Value
        $safeMessage = $match.Value.Trim()
    }
    else {
        $fallback = ($Text -split "`r?`n" | Where-Object {
            $_.Trim() -and
            $_ -notmatch '^\s*\+ CategoryInfo' -and
            $_ -notmatch '^\s*\+ FullyQualifiedErrorId'
        } | Select-Object -First 1)
        if ($fallback) {
            $safeMessage = ([string]$fallback).Trim()
        }
    }

    $safeMessage = $safeMessage -replace '[A-Za-z]:\\[^\s]+', '<local-path>'
    $safeMessage = $safeMessage -replace '(?i)(IDENTIFIED\s+BY\s+)''[^'']*''', '$1<redacted>'
    $safeMessage = $safeMessage -replace '(?i)(password\s*=\s*)\S+', '$1<redacted>'
    foreach ($sensitiveValue in $SensitiveValues) {
        if (-not [string]::IsNullOrEmpty($sensitiveValue)) {
            $safeMessage = $safeMessage.Replace($sensitiveValue, '<redacted>')
        }
    }
    $safeMessage = $safeMessage.Substring(0, [Math]::Min(500, $safeMessage.Length))

    $category = switch ($errorCode) {
        1045 { "AUTHENTICATION_FAILED" }
        1044 { "DATABASE_PERMISSION_DENIED" }
        1049 { "DATABASE_NOT_FOUND" }
        2002 { "SERVER_UNREACHABLE" }
        2003 { "SERVER_UNREACHABLE" }
        2059 { "AUTH_PLUGIN_INCOMPATIBLE" }
        1130 { "ACCOUNT_HOST_NOT_ALLOWED" }
        3118 { "ACCOUNT_LOCKED" }
        default { "MYSQL_CLIENT_ERROR" }
    }
    $hint = switch ($category) {
        "AUTHENTICATION_FAILED" { "Check account host, password and authentication plugin; do not print the password." }
        "DATABASE_PERMISSION_DENIED" { "Check grants for this exact user@host and database." }
        "DATABASE_NOT_FOUND" { "Check DB_NAME and database creation state." }
        "SERVER_UNREACHABLE" { "Check MySQL80 service, host, port and TCP listening state." }
        "AUTH_PLUGIN_INCOMPATIBLE" { "Check the account authentication plugin and client compatibility." }
        "ACCOUNT_HOST_NOT_ALLOWED" { "Check localhost versus 127.0.0.1 account host matching." }
        "ACCOUNT_LOCKED" { "The account is locked; use the explicit CoFrame credential repair flow if appropriate." }
        default { "Inspect the sanitized MySQL client error and current account grants." }
    }

    return [pscustomobject]@{
        ErrorCode = $errorCode
        Category = $category
        SafeMessage = $safeMessage
        Hint = $hint
    }
}

Export-ModuleMember -Function Get-CoFrameSafeMySqlFailure
