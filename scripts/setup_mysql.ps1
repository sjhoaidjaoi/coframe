param(
    [string]$AdminUser = "root",
    [string]$DatabaseHost = "127.0.0.1",
    [int]$Port = 3306,
    [switch]$ValidateOnly,
    [switch]$RepairCredentials
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$mysql = (Get-Command mysql -ErrorAction Stop).Source
$passwordModule = Join-Path $PSScriptRoot "lib/CoFrame.PasswordTools.psm1"
$mysqlToolsModule = Join-Path $PSScriptRoot "lib/CoFrame.MySqlTools.psm1"
Import-Module $passwordModule -Force
Import-Module $mysqlToolsModule -Force

function ConvertTo-PlainText {
    param([Security.SecureString]$Value)
    $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($Value)
    try {
        return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer)
    }
    finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer)
    }
}

function Read-DotEnv {
    param([Parameter(Mandatory = $true)][string]$Path)
    $values = @{}
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        return $values
    }
    foreach ($line in Get-Content -Encoding UTF8 -LiteralPath $Path) {
        if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$') {
            $values[$matches[1]] = $matches[2].Trim()
        }
    }
    return $values
}

function Write-Utf8NoBom {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)][string]$Content
    )
    $encoding = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($Path, $Content, $encoding)
}

function New-RestrictedClientOptions {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)][string]$User,
        [Parameter(Mandatory = $true)][string]$Password,
        [Parameter(Mandatory = $true)][string]$HostName,
        [Parameter(Mandatory = $true)][string]$CurrentIdentity
    )
    @"
[client]
host=$HostName
port=$Port
user=$User
password=$Password
"@ | Set-Content -LiteralPath $Path -Encoding ASCII
    & icacls $Path /inheritance:r /grant:r "${CurrentIdentity}:(F)" | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "Could not restrict access to a temporary MySQL credentials file."
    }
}

function Invoke-MySqlClient {
    param(
        [Parameter(Mandatory = $true)][string]$OptionsPath,
        [Parameter(Mandatory = $true)][string]$Query,
        [string]$DatabaseName,
        [string[]]$SensitiveValues = @()
    )

    $arguments = @(
        "--defaults-extra-file=$OptionsPath",
        "--protocol=TCP",
        "--batch",
        "--skip-column-names"
    )
    if (-not [string]::IsNullOrWhiteSpace($DatabaseName)) {
        $arguments += "--database=$DatabaseName"
    }
    $arguments += "--execute=$Query"

    $previousPreference = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $raw = @(& $mysql @arguments 2>&1)
        $exitCode = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $previousPreference
    }

    $lines = @()
    foreach ($item in $raw) {
        if ($item -is [System.Management.Automation.ErrorRecord]) {
            $lines += $item.Exception.Message
        }
        else {
            $lines += [string]$item
        }
    }
    $text = ($lines -join "`n").Trim()
    $failure = $null
    if ($exitCode -ne 0) {
        $failure = Get-CoFrameSafeMySqlFailure -Text $text -ExitCode $exitCode `
            -SensitiveValues $SensitiveValues
    }

    return [pscustomobject]@{
        ExitCode = $exitCode
        Output = $text
        ErrorCode = if ($failure) { $failure.ErrorCode } else { $null }
        ErrorCategory = if ($failure) { $failure.Category } else { $null }
        SafeError = if ($failure) { $failure.SafeMessage } else { $null }
        Hint = if ($failure) { $failure.Hint } else { $null }
    }
}

function Write-MySqlFailure {
    param(
        [Parameter(Mandatory = $true)][string]$Stage,
        [Parameter(Mandatory = $true)]$Result
    )
    $code = if ($null -eq $Result.ErrorCode) { "N/A" } else { $Result.ErrorCode }
    Write-Output ("{0}: FAIL; exit={1}; mysql_error={2}; category={3}; message={4}; hint={5}" -f `
        $Stage, $Result.ExitCode, $code, $Result.ErrorCategory, $Result.SafeError, $Result.Hint)
}

function Test-DedicatedConnection {
    param(
        [Parameter(Mandatory = $true)][string]$OptionsPath,
        [Parameter(Mandatory = $true)][string]$DatabaseName,
        [Parameter(Mandatory = $true)][string]$Password
    )
    $result = Invoke-MySqlClient -OptionsPath $OptionsPath -DatabaseName $DatabaseName `
        -Query "SELECT DATABASE(), CURRENT_USER(), VERSION();" `
        -SensitiveValues @($Password)
    if ($result.ExitCode -ne 0) {
        return $result
    }
    $columns = @(($result.Output -split "`t") | ForEach-Object { $_.Trim() })
    $success = $columns.Count -ge 3 -and $columns[0] -eq $DatabaseName
    if (-not $success) {
        $result.ExitCode = 1
        $result.ErrorCode = $null
        $result.ErrorCategory = "DATABASE_CONTEXT_MISMATCH"
        $result.SafeError = "MySQL login succeeded but DATABASE() did not equal the requested database."
        $result.Hint = "Check the --database argument and account default database."
    }
    return $result
}

function Get-RequiredConfigState {
    param([Parameter(Mandatory = $true)][hashtable]$Config)
    $requiredKeys = @("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD")
    foreach ($key in $requiredKeys) {
        if (-not $Config.ContainsKey($key) -or [string]::IsNullOrWhiteSpace($Config[$key])) {
            return $false
        }
    }
    return $true
}

$suffix = [guid]::NewGuid().ToString("N")
$workDir = Join-Path $env:TEMP "coframe-mysql-$suffix"
New-Item -ItemType Directory -Path $workDir | Out-Null
$adminOptions = Join-Path $workDir "admin.cnf"
$devOptions = Join-Path $workDir "dev.cnf"
$testOptions = Join-Path $workDir "test.cnf"
$sqlFile = Join-Path $workDir "setup.sql"
$temporaryDevEnv = Join-Path $repoRoot ".env.phase01-$suffix.tmp"
$temporaryTestEnv = Join-Path $repoRoot ".env.test.phase01-$suffix.tmp"
$previousDevEnv = Join-Path $workDir "previous.env"
$previousTestEnv = Join-Path $workDir "previous.env.test"
$currentIdentity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$adminSecure = $null

try {
    $devEnvPath = Join-Path $repoRoot ".env"
    $testEnvPath = Join-Path $repoRoot ".env.test"
    $devConfig = Read-DotEnv -Path $devEnvPath
    $testConfig = Read-DotEnv -Path $testEnvPath
    $devComplete = Get-RequiredConfigState -Config $devConfig
    $testComplete = Get-RequiredConfigState -Config $testConfig

    if ($devConfig["DB_NAME"] -ne "coframe_dev" -or $devConfig["DB_USER"] -ne "coframe_app") {
        $devComplete = $false
    }
    if ($testConfig["DB_NAME"] -ne "coframe_test" -or $testConfig["DB_USER"] -ne "coframe_test_app") {
        $testComplete = $false
    }

    if ($devComplete -and $testComplete) {
        New-RestrictedClientOptions -Path $devOptions -User $devConfig["DB_USER"] `
            -Password $devConfig["DB_PASSWORD"] -HostName $devConfig["DB_HOST"] `
            -CurrentIdentity $currentIdentity
        New-RestrictedClientOptions -Path $testOptions -User $testConfig["DB_USER"] `
            -Password $testConfig["DB_PASSWORD"] -HostName $testConfig["DB_HOST"] `
            -CurrentIdentity $currentIdentity
        $devResult = Test-DedicatedConnection -OptionsPath $devOptions -DatabaseName "coframe_dev" `
            -Password $devConfig["DB_PASSWORD"]
        $testResult = Test-DedicatedConnection -OptionsPath $testOptions -DatabaseName "coframe_test" `
            -Password $testConfig["DB_PASSWORD"]
        if ($devResult.ExitCode -eq 0 -and $testResult.ExitCode -eq 0) {
            Write-Output "CoFrame MySQL configuration already exists and both dedicated accounts are reachable. No changes were made."
            return
        }
        Write-MySqlFailure -Stage "development connection" -Result $devResult
        Write-MySqlFailure -Stage "test connection" -Result $testResult
        if ($ValidateOnly) {
            Write-Output "Validation failed. No database, account, or env file was changed."
            exit 1
        }
    }
    elseif ($ValidateOnly) {
        Write-Output "Local .env files are incomplete. No changes were made."
        exit 1
    }

    Write-Output "Existing .env configuration is incomplete or cannot be verified. No local env file has been changed."
    $adminSecure = Read-Host "MySQL admin password for '$AdminUser' (input hidden)" -AsSecureString
    $adminPassword = ConvertTo-PlainText $adminSecure
    New-RestrictedClientOptions -Path $adminOptions -User $AdminUser -Password $adminPassword `
        -HostName $DatabaseHost `
        -CurrentIdentity $currentIdentity

    $serverResult = Invoke-MySqlClient -OptionsPath $adminOptions `
        -Query "SELECT VERSION(), @@port, @@bind_address, @@skip_name_resolve;" `
        -SensitiveValues @($adminPassword)
    if ($serverResult.ExitCode -ne 0) {
        Write-MySqlFailure -Stage "admin connection" -Result $serverResult
        throw "MySQL admin connection failed. See sanitized diagnostics above."
    }
    Write-Output "MySQL server diagnostics (sanitized):"
    Write-Output $serverResult.Output
    $serverColumns = @(($serverResult.Output -split "`t") | ForEach-Object { $_.Trim() })
    $skipNameResolve = if ($serverColumns.Count -ge 4) { $serverColumns[3] } else { "unknown" }
    $defaultAccountHost = if ($skipNameResolve -eq "1") { "127.0.0.1" } else { "localhost" }
    Write-Output ("Resolved dedicated-account host strategy: {0} (skip_name_resolve={1})" -f `
        $defaultAccountHost, $skipNameResolve)

    $databaseResult = Invoke-MySqlClient -OptionsPath $adminOptions `
        -Query "SELECT SCHEMA_NAME FROM INFORMATION_SCHEMA.SCHEMATA WHERE SCHEMA_NAME IN ('coframe_dev','coframe_test') ORDER BY SCHEMA_NAME;" `
        -SensitiveValues @($adminPassword)
    if ($databaseResult.ExitCode -ne 0) {
        Write-MySqlFailure -Stage "database inspection" -Result $databaseResult
        throw "MySQL database inspection failed."
    }
    $existingDatabases = @($databaseResult.Output -split "`r?`n" | Where-Object { $_.Trim() } | ForEach-Object { $_.Trim() })

    $accountResult = Invoke-MySqlClient -OptionsPath $adminOptions `
        -Query "SELECT User, Host, plugin, account_locked FROM mysql.user WHERE User IN ('coframe_app','coframe_test_app') ORDER BY User, Host;" `
        -SensitiveValues @($adminPassword)
    if ($accountResult.ExitCode -ne 0) {
        Write-MySqlFailure -Stage "account inspection" -Result $accountResult
        throw "MySQL account inspection failed."
    }
    $existingAccounts = @($accountResult.Output -split "`r?`n" | Where-Object { $_.Trim() })
    Write-Output ("Existing CoFrame databases: {0}" -f $(if ($existingDatabases.Count) { $existingDatabases -join "," } else { "none" }))
    Write-Output ("Existing CoFrame accounts (User, Host, plugin, locked): {0}" -f $(if ($existingAccounts.Count) { $existingAccounts -join " | " } else { "none" }))

    $allowedAccountHosts = @("localhost", "127.0.0.1")
    $accountHosts = @{}
    $unexpectedHosts = @()
    foreach ($line in $existingAccounts) {
        $columns = @($line -split "`t")
        if ($columns.Count -lt 4) {
            continue
        }
        $userName = $columns[0].Trim()
        $hostName = $columns[1].Trim()
        $plugin = $columns[2].Trim()
        $locked = $columns[3].Trim()
        if ($allowedAccountHosts -notcontains $hostName) {
            $unexpectedHosts += "$userName@$hostName"
        }
        if (-not $accountHosts.ContainsKey($userName)) {
            $accountHosts[$userName] = @()
        }
        $accountHosts[$userName] += $hostName
        Write-Output ("Account inspection: user={0}; host={1}; plugin={2}; locked={3}" -f `
            $userName, $hostName, $plugin, $locked)
    }
    if ($unexpectedHosts.Count -gt 0) {
        throw ("CoFrame-named accounts use unexpected hosts ({0}). No changes were made." -f `
            ($unexpectedHosts -join ","))
    }

    $devConnectionHost = $defaultAccountHost
    $testConnectionHost = $defaultAccountHost

    $privilegeResult = Invoke-MySqlClient -OptionsPath $adminOptions `
        -Query "SELECT User, Host, Db, Select_priv, Insert_priv, Update_priv, Delete_priv, Create_priv, Drop_priv, Alter_priv, Index_priv, Grant_priv FROM mysql.db WHERE User IN ('coframe_app','coframe_test_app') ORDER BY User, Host, Db;" `
        -SensitiveValues @($adminPassword)
    if ($privilegeResult.ExitCode -ne 0) {
        Write-MySqlFailure -Stage "database privilege inspection" -Result $privilegeResult
        throw "MySQL database privilege inspection failed."
    }
    if ($privilegeResult.Output) {
        Write-Output "Existing CoFrame database grants (User,Host,Db,Select,Insert,Update,Delete,Create,Drop,Alter,Index,Grant):"
        Write-Output $privilegeResult.Output
    }
    else {
        Write-Output "Existing CoFrame database grants: none"
    }

    $existingResources = ($existingDatabases.Count -gt 0 -or $existingAccounts.Count -gt 0)
    if ($existingResources -and -not $RepairCredentials) {
        throw "Existing CoFrame-named resources were found. No changes were made. Re-run with -RepairCredentials and explicit ownership confirmation to repair only CoFrame accounts."
    }
    if ($existingResources -and $RepairCredentials) {
        Write-Output ("Credential repair will reset/unlock only CoFrame accounts on hosts {0}; it will also ensure the resolved host is available." -f `
            ($allowedAccountHosts -join ","))
        Write-Output "Databases will not be deleted. Other users and databases will not be modified."
        $confirmation = Read-Host "Type REPAIR COFRAME to continue"
        if ($confirmation -cne "REPAIR COFRAME") {
            throw "Ownership confirmation was not provided. No changes were made."
        }
    }

    $devPassword = New-CoFrameRandomPassword
    $testPassword = New-CoFrameRandomPassword
    $repairSql = ""
    $repairGrantSql = ""
    if ($existingResources -and $RepairCredentials) {
        $repairLines = @()
        $repairGrantLines = @()
        foreach ($userName in @("coframe_app", "coframe_test_app")) {
            if ($accountHosts.ContainsKey($userName)) {
                foreach ($hostName in $accountHosts[$userName]) {
                    $passwordForUser = if ($userName -eq "coframe_app") { $devPassword } else { $testPassword }
                    $databaseForUser = if ($userName -eq "coframe_app") { "coframe_dev" } else { "coframe_test" }
                    $repairLines += "ALTER USER '$userName'@'$hostName' IDENTIFIED BY '$passwordForUser' ACCOUNT UNLOCK;"
                    $repairGrantLines += "GRANT ALL PRIVILEGES ON $databaseForUser.* TO '$userName'@'$hostName';"
                }
            }
        }
        $repairSql = $repairLines -join "`n"
        $repairGrantSql = $repairGrantLines -join "`n"
    }
    @"
CREATE DATABASE IF NOT EXISTS coframe_dev CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
CREATE DATABASE IF NOT EXISTS coframe_test CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
CREATE USER IF NOT EXISTS 'coframe_app'@'$defaultAccountHost' IDENTIFIED BY '$devPassword';
CREATE USER IF NOT EXISTS 'coframe_test_app'@'$defaultAccountHost' IDENTIFIED BY '$testPassword';
$repairSql
GRANT ALL PRIVILEGES ON coframe_dev.* TO 'coframe_app'@'$defaultAccountHost';
GRANT ALL PRIVILEGES ON coframe_test.* TO 'coframe_test_app'@'$defaultAccountHost';
$repairGrantSql
FLUSH PRIVILEGES;
"@ | Set-Content -LiteralPath $sqlFile -Encoding ASCII
    $sqlRaw = @(Get-Content -Raw -Encoding ASCII -LiteralPath $sqlFile |
        & $mysql "--defaults-extra-file=$adminOptions" 2>&1)
    $sqlExitCode = $LASTEXITCODE
    if ($sqlExitCode -ne 0) {
        $sqlLines = foreach ($item in $sqlRaw) {
            if ($item -is [System.Management.Automation.ErrorRecord]) {
                $item.Exception.Message
            }
            else {
                [string]$item
            }
        }
        $sqlFailure = Get-CoFrameSafeMySqlFailure -Text ($sqlLines -join "`n") `
            -ExitCode $sqlExitCode -SensitiveValues @($devPassword, $testPassword)
        Write-MySqlFailure -Stage "database/account initialization SQL" -Result $sqlFailure
        throw "Database/account initialization SQL failed. No env file was changed."
    }

    New-RestrictedClientOptions -Path $devOptions -User "coframe_app" -Password $devPassword `
        -HostName $devConnectionHost `
        -CurrentIdentity $currentIdentity
    New-RestrictedClientOptions -Path $testOptions -User "coframe_test_app" -Password $testPassword `
        -HostName $testConnectionHost `
        -CurrentIdentity $currentIdentity
    $devResult = Test-DedicatedConnection -OptionsPath $devOptions -DatabaseName "coframe_dev" `
        -Password $devPassword
    $testResult = Test-DedicatedConnection -OptionsPath $testOptions -DatabaseName "coframe_test" `
        -Password $testPassword
    if ($devResult.ExitCode -ne 0) {
        Write-MySqlFailure -Stage "development account validation" -Result $devResult
        throw "Dedicated development account validation failed. See sanitized MySQL diagnostics above."
    }
    if ($testResult.ExitCode -ne 0) {
        Write-MySqlFailure -Stage "test account validation" -Result $testResult
        throw "Dedicated test account validation failed. See sanitized MySQL diagnostics above."
    }
    Write-Output "Dedicated connection validation: PASS for coframe_dev and coframe_test."

    $devEnvContent = @"
APP_ENV=development
APP_NAME=CoFrame API
APP_HOST=127.0.0.1
APP_PORT=8000
LOG_LEVEL=INFO
DB_HOST=$DatabaseHost
DB_PORT=$Port
DB_NAME=coframe_dev
DB_USER=coframe_app
DB_PASSWORD=$devPassword
DB_POOL_SIZE=5
DB_POOL_RECYCLE=1800
DB_CONNECT_TIMEOUT=5
CORS_ORIGINS=
MEDIA_ROOT=./media_data
WORKER_ID=
WORKER_POLL_INTERVAL=5
"@
    $testEnvContent = @"
APP_ENV=test
APP_NAME=CoFrame API
APP_HOST=127.0.0.1
APP_PORT=8001
LOG_LEVEL=WARNING
DB_HOST=$DatabaseHost
DB_PORT=$Port
DB_NAME=coframe_test
DB_USER=coframe_test_app
DB_PASSWORD=$testPassword
DB_POOL_SIZE=2
DB_POOL_RECYCLE=1800
DB_CONNECT_TIMEOUT=5
CORS_ORIGINS=
MEDIA_ROOT=./test-media
WORKER_ID=
WORKER_POLL_INTERVAL=0.5
"@
    Write-Utf8NoBom -Path $temporaryDevEnv -Content $devEnvContent
    Write-Utf8NoBom -Path $temporaryTestEnv -Content $testEnvContent

    $hadDevEnv = Test-Path -LiteralPath $devEnvPath -PathType Leaf
    $hadTestEnv = Test-Path -LiteralPath $testEnvPath -PathType Leaf
    if ($hadDevEnv) {
        Copy-Item -LiteralPath $devEnvPath -Destination $previousDevEnv -Force
    }
    if ($hadTestEnv) {
        Copy-Item -LiteralPath $testEnvPath -Destination $previousTestEnv -Force
    }
    try {
        Move-Item -LiteralPath $temporaryDevEnv -Destination $devEnvPath -Force
        Move-Item -LiteralPath $temporaryTestEnv -Destination $testEnvPath -Force
    }
    catch {
        if ($hadDevEnv) {
            Copy-Item -LiteralPath $previousDevEnv -Destination $devEnvPath -Force
        }
        else {
            Remove-Item -LiteralPath $devEnvPath -Force -ErrorAction SilentlyContinue
        }
        if ($hadTestEnv) {
            Copy-Item -LiteralPath $previousTestEnv -Destination $testEnvPath -Force
        }
        else {
            Remove-Item -LiteralPath $testEnvPath -Force -ErrorAction SilentlyContinue
        }
        throw
    }
    & icacls $devEnvPath /inheritance:r /grant:r "${currentIdentity}:(F)" | Out-Null
    & icacls $testEnvPath /inheritance:r /grant:r "${currentIdentity}:(F)" | Out-Null
    Write-Output "MySQL databases and isolated accounts are ready. Credentials are stored only in ignored .env files."
}
finally {
    Remove-Item -LiteralPath $adminOptions, $devOptions, $testOptions, $sqlFile, `
        $previousDevEnv, $previousTestEnv, $temporaryDevEnv, $temporaryTestEnv `
        -Force -ErrorAction SilentlyContinue
    $tempRoot = [System.IO.Path]::GetFullPath($env:TEMP).TrimEnd([System.IO.Path]::DirectorySeparatorChar)
    $workRoot = [System.IO.Path]::GetFullPath($workDir)
    $workLeaf = Split-Path -Leaf $workRoot
    if (
        $workRoot.StartsWith($tempRoot + [System.IO.Path]::DirectorySeparatorChar) -and
        $workLeaf.StartsWith("coframe-mysql-")
    ) {
        Remove-Item -LiteralPath $workRoot -Recurse -Force -ErrorAction SilentlyContinue
    }
    if ($null -ne $adminSecure) {
        $adminSecure.Dispose()
    }
    $adminPassword = $null
    $devPassword = $null
    $testPassword = $null
}
