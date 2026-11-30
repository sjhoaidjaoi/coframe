param(
    [string]$AdminUser = "root",
    [string]$DatabaseHost = "127.0.0.1",
    [int]$Port = 3306,
    [switch]$Force
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$mysql = (Get-Command mysql -ErrorAction Stop).Source

function New-RandomPassword {
    $bytes = [byte[]]::new(32)
    [System.Security.Cryptography.RandomNumberGenerator]::Fill($bytes)
    return [Convert]::ToBase64String($bytes).Replace("/", "_").Replace("+", "-").TrimEnd("=")
}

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

$adminSecure = Read-Host "MySQL admin password for '$AdminUser' (input hidden)" -AsSecureString
$adminPassword = ConvertTo-PlainText $adminSecure
$suffix = [guid]::NewGuid().ToString("N")
$workDir = Join-Path $env:TEMP "coframe-mysql-$suffix"
New-Item -ItemType Directory -Path $workDir | Out-Null
$adminOptions = Join-Path $workDir "admin.cnf"
$sqlFile = Join-Path $workDir "setup.sql"

try {
    @"
[client]
host=$DatabaseHost
port=$Port
user=$AdminUser
password=$adminPassword
"@ | Set-Content -LiteralPath $adminOptions -Encoding ASCII
    $currentIdentity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
    & icacls $adminOptions /inheritance:r /grant:r "${currentIdentity}:(F)" | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "Could not restrict access to the temporary MySQL credentials."
    }

    $existing = & $mysql "--defaults-extra-file=$adminOptions" --batch --skip-column-names --execute="SELECT SCHEMA_NAME FROM INFORMATION_SCHEMA.SCHEMATA WHERE SCHEMA_NAME IN ('coframe_dev','coframe_test');"
    if ($LASTEXITCODE -ne 0) {
        throw "MySQL admin connection failed."
    }
    if ($existing -and -not $Force) {
        throw "coframe_dev or coframe_test already exists. Inspect ownership first, then rerun with -Force only if it belongs to CoFrame."
    }

    $devPassword = New-RandomPassword
    $testPassword = New-RandomPassword
    @"
CREATE DATABASE IF NOT EXISTS coframe_dev CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
CREATE DATABASE IF NOT EXISTS coframe_test CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
CREATE USER IF NOT EXISTS 'coframe_app'@'localhost' IDENTIFIED BY '$devPassword';
ALTER USER 'coframe_app'@'localhost' IDENTIFIED BY '$devPassword';
CREATE USER IF NOT EXISTS 'coframe_test_app'@'localhost' IDENTIFIED BY '$testPassword';
ALTER USER 'coframe_test_app'@'localhost' IDENTIFIED BY '$testPassword';
GRANT ALL PRIVILEGES ON coframe_dev.* TO 'coframe_app'@'localhost';
GRANT ALL PRIVILEGES ON coframe_test.* TO 'coframe_test_app'@'localhost';
REVOKE ALL PRIVILEGES, GRANT OPTION FROM 'coframe_app'@'localhost';
GRANT ALL PRIVILEGES ON coframe_dev.* TO 'coframe_app'@'localhost';
REVOKE ALL PRIVILEGES, GRANT OPTION FROM 'coframe_test_app'@'localhost';
GRANT ALL PRIVILEGES ON coframe_test.* TO 'coframe_test_app'@'localhost';
FLUSH PRIVILEGES;
"@ | Set-Content -LiteralPath $sqlFile -Encoding utf8
    Get-Content -Raw -LiteralPath $sqlFile | & $mysql "--defaults-extra-file=$adminOptions"
    if ($LASTEXITCODE -ne 0) {
        throw "Database initialization failed."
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
"@ | Set-Content -LiteralPath (Join-Path $repoRoot ".env") -Encoding utf8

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
"@ | Set-Content -LiteralPath (Join-Path $repoRoot ".env.test") -Encoding utf8

    & icacls (Join-Path $repoRoot ".env") /inheritance:r /grant:r "${currentIdentity}:(F)" | Out-Null
    & icacls (Join-Path $repoRoot ".env.test") /inheritance:r /grant:r "${currentIdentity}:(F)" | Out-Null

    Write-Output "MySQL databases and isolated accounts are ready. Credentials are stored only in ignored .env files."
}
finally {
    Remove-Item -LiteralPath $adminOptions, $sqlFile -Force -ErrorAction SilentlyContinue
    $tempRoot = [System.IO.Path]::GetFullPath($env:TEMP).TrimEnd([System.IO.Path]::DirectorySeparatorChar)
    $workRoot = [System.IO.Path]::GetFullPath($workDir)
    $workLeaf = Split-Path -Leaf $workRoot
    if (
        $workRoot.StartsWith($tempRoot + [System.IO.Path]::DirectorySeparatorChar) -and
        $workLeaf.StartsWith("coframe-mysql-")
    ) {
        Remove-Item -LiteralPath $workRoot -Recurse -Force -ErrorAction SilentlyContinue
    }
    $adminPassword = $null
    $adminSecure.Dispose()
}
