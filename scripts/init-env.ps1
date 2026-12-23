$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$path = Join-Path $root ".env"
if (Test-Path -LiteralPath $path) { Write-Output ".env already exists; left unchanged."; exit 0 }
function New-RandomSecret {
    $bytes = New-Object byte[] 32
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    return ([BitConverter]::ToString($bytes)).Replace("-", "").ToLowerInvariant()
}
$content = @(
    "POSTGRES_PASSWORD=$(New-RandomSecret)"
    "FAULTLINE_SECRET=$(New-RandomSecret)"
    "INGEST_KEY=$(New-RandomSecret)"
    "SANDBOX_KEY=$(New-RandomSecret)"
    "ADMIN_EMAIL=admin@example.test"
    "ADMIN_PASSWORD=$(New-RandomSecret)"
)
[System.IO.File]::WriteAllLines($path, $content)
Write-Output "Created .env with random local credentials. Keep this file private."
