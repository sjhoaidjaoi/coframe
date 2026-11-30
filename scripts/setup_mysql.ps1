param(
    [string]$AdminUser = "root",
    [string]$DatabaseHost = "127.0.0.1",
    [int]$Port = 3306,
    [switch]$ValidateOnly
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$mysql = (Get-Command mysql -ErrorAction Stop).Source
$passwordModule = Join-Path $PSScriptRoot "lib/CoFrame.PasswordTools.psm1"
Import-Module $passwordModule -Force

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

function New-RestrictedClientOptions {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)][string]$User,
        [Parameter(Mandatory = $true)][string]$Password,
        [Parameter(Mandatory = $true)][string]$CurrentIdentity
    )
    @"
[client]
host=$DatabaseHost
port=$Port
user=$User
password=$Password
"@ | Set-Content -LiteralPath $Path -Encoding ASCII
    & icacls $Path /inheritance:r /grant:r "${CurrentIdentity}:(F)" | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "Could not restrict access to a temporary MySQL credentials file."
    }
}

function Test-MySqlCredentials {
    param(
        [Parameter(Mandatory = $true)][string]$OptionsPath,
        [Parameter(Mandatory = $true)][string]$DatabaseName
    )
    $previousPreference = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $result = & $mysql "--defaults-extra-file=$OptionsPath" --batch --skip-column-names --execute="SELECT DATABASE();" 2>$null
        $exitCode = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $previousPreference
    }
    return ($exitCode -eq 0 -and (($result | Out-String).Trim() -eq $DatabaseName))
}

$suffix = [guid]::NewGuid().ToString("N")
$workDir = Join-Path $env:TEMP "coframe-mysql-$suffix"
New-Item -ItemType Directory -Path $workDir | Out-Null
$adminOptions = Join-Path $workDir "admin.cnf"
$devOptions = Join-Path $workDir "dev.cnf"
$testOptions = Join-Path $workDir "test.cnf"
$sqlFile = Join-Path $workDir "setup.sql"
$temporaryDevEnv = Join-Path $workDir ".env"
$temporaryTestEnv = Join-Path $workDir ".env.test"
$currentIdentity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$adminSecure = $null

try {
    $devEnvPath = Join-Path $repoRoot ".env"
    $testEnvPath = Join-Path $repoRoot ".env.test"
    $devConfig = Read-DotEnv -Path $devEnvPath
    $testConfig = Read-DotEnv -Path $testEnvPath

    $requiredKeys = @("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD")
    $devComplete = $true
    $testComplete = $true
    foreach ($key in $requiredKeys) {
        if (-not $devConfig.ContainsKey($key) -or [string]::IsNullOrWhiteSpace($devConfig[$key])) {
            $devComplete = $false
        }
        if (-not $testConfig.ContainsKey($key) -or [string]::IsNullOrWhiteSpace($testConfig[$key])) {
            $testComplete = $false
        }
    }
    if (
        $devConfig["DB_NAME"] -ne "coframe_dev" -or
        $devConfig["DB_USER"] -ne "coframe_app"
    ) {
        $devComplete = $false
    }
    if (
        $testConfig["DB_NAME"] -ne "coframe_test" -or
        $testConfig["DB_USER"] -ne "coframe_test_app"
    ) {
        $testComplete = $false
    }

    if ($devComplete -and $testComplete) {
        New-RestrictedClientOptions -Path $devOptions -User $devConfig["DB_USER"] -Password $devConfig["DB_PASSWORD"] -CurrentIdentity $currentIdentity
        New-RestrictedClientOptions -Path $testOptions -User $testConfig["DB_USER"] -Password $testConfig["DB_PASSWORD"] -CurrentIdentity $currentIdentity
        $devConnected = Test-MySqlCredentials -OptionsPath $devOptions -DatabaseName $devConfig["DB_NAME"]
        $testConnected = Test-MySqlCredentials -OptionsPath $testOptions -DatabaseName $testConfig["DB_NAME"]
        if ($devConnected -and $testConnected) {
            Write-Output "CoFrame MySQL configuration already exists and both dedicated accounts are reachable. No changes were made."
            return
        }
        if ($ValidateOnly) {
            Write-Output "Existing .env files are complete but one or both dedicated accounts cannot connect. No changes were made."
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
    New-RestrictedClientOptions -Path $adminOptions -User $AdminUser -Password $adminPassword -CurrentIdentity $currentIdentity

    $existing = & $mysql "--defaults-extra-file=$adminOptions" --batch --skip-column-names --execute="SELECT SCHEMA_NAME FROM INFORMATION_SCHEMA.SCHEMATA WHERE SCHEMA_NAME IN ('coframe_dev','coframe_test');"
    if ($LASTEXITCODE -ne 0) {
        throw "MySQL admin connection failed."
    }
    $existingUsers = & $mysql "--defaults-extra-file=$adminOptions" --batch --skip-column-names --execute="SELECT CONCAT(User, '@', Host) FROM mysql.user WHERE User IN ('coframe_app','coframe_test_app');"
    if ($LASTEXITCODE -ne 0) {
        throw "MySQL account inspection failed."
    }
    if ($existing -or $existingUsers) {
        throw "Existing CoFrame-named database/account resources were found, but current .env files cannot verify them. No database or account password was changed."
    }

    $devPassword = New-CoFrameRandomPassword
    $testPassword = New-CoFrameRandomPassword
    @"
CREATE DATABASE IF NOT EXISTS coframe_dev CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
CREATE DATABASE IF NOT EXISTS coframe_test CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
CREATE USER IF NOT EXISTS 'coframe_app'@'localhost' IDENTIFIED BY '$devPassword';
CREATE USER IF NOT EXISTS 'coframe_test_app'@'localhost' IDENTIFIED BY '$testPassword';
GRANT ALL PRIVILEGES ON coframe_dev.* TO 'coframe_app'@'localhost';
GRANT ALL PRIVILEGES ON coframe_test.* TO 'coframe_test_app'@'localhost';
FLUSH PRIVILEGES;
"@ | Set-Content -LiteralPath $sqlFile -Encoding utf8
    Get-Content -Raw -LiteralPath $sqlFile | & $mysql "--defaults-extra-file=$adminOptions"
    if ($LASTEXITCODE -ne 0) {
        throw "Database initialization failed."
    }

    New-RestrictedClientOptions -Path $devOptions -User "coframe_app" -Password $devPassword -CurrentIdentity $currentIdentity
    New-RestrictedClientOptions -Path $testOptions -User "coframe_test_app" -Password $testPassword -CurrentIdentity $currentIdentity
    if (-not (Test-MySqlCredentials -OptionsPath $devOptions -DatabaseName "coframe_dev")) {
        throw "Dedicated development account validation failed."
    }
    if (-not (Test-MySqlCredentials -OptionsPath $testOptions -DatabaseName "coframe_test")) {
        throw "Dedicated test account validation failed."
    }

    @"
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
"@ | Set-Content -LiteralPath $temporaryDevEnv -Encoding utf8

    @"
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
"@ | Set-Content -LiteralPath $temporaryTestEnv -Encoding utf8

    Move-Item -LiteralPath $temporaryDevEnv -Destination $devEnvPath -Force
    Move-Item -LiteralPath $temporaryTestEnv -Destination $testEnvPath -Force

    & icacls $devEnvPath /inheritance:r /grant:r "${currentIdentity}:(F)" | Out-Null
    & icacls $testEnvPath /inheritance:r /grant:r "${currentIdentity}:(F)" | Out-Null

    Write-Output "MySQL databases and isolated accounts are ready. Credentials are stored only in ignored .env files."
}
finally {
    Remove-Item -LiteralPath $adminOptions, $devOptions, $testOptions, $sqlFile, $temporaryDevEnv, $temporaryTestEnv -Force -ErrorAction SilentlyContinue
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
