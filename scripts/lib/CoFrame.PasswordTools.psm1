$ErrorActionPreference = "Stop"

function New-CoFrameRandomPassword {
    [CmdletBinding()]
    [OutputType([string])]
    param()

    $bytes = New-Object byte[] 32
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $rng.GetBytes($bytes)
    }
    finally {
        $rng.Dispose()
    }

    return [Convert]::ToBase64String($bytes).Replace("/", "_").Replace("+", "-").TrimEnd([char]'=')
}

Export-ModuleMember -Function New-CoFrameRandomPassword
