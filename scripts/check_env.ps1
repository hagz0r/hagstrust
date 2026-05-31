# check_env.ps1 -- Validates deploy/.env.deploy before restarting the stack.
# Usage: pwsh -File scripts\check_env.ps1
#        (run from the repo root)
# Exit 0 = all required keys present and valid.
# Exit 1 = file missing, required key absent, or validation failed.

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$ENV_FILE = Join-Path $PSScriptRoot '..\deploy\.env.deploy'
$ENV_FILE = [System.IO.Path]::GetFullPath($ENV_FILE)

$REQUIRED_KEYS = @(
    'GOOGLE_OAUTH_CLIENT_ID',
    'GOOGLE_OAUTH_CLIENT_SECRET',
    'SESSION_SECRET_KEY',
    'ALLOWED_LOGIN_EMAILS',
    'HAGSTRUST_ENV'
)

$OPTIONAL_KEYS = @(
    'SENTRY_DSN',
    'SESSION_COOKIE_SECURE',
    'OAUTH_REDIRECT_BASE_URL',
    'HAGSTRUST_CORS_ORIGINS',
    'HAGSTRUST_DB_URL',
    'SENTRY_TRACES_SAMPLE_RATE'
)

# ------------------------------------------------------------------
# 1. File existence check
# ------------------------------------------------------------------
Write-Host ""
Write-Host "=== deploy/.env.deploy validator ==="
Write-Host ""

if (-not (Test-Path $ENV_FILE)) {
    Write-Host "[FAIL] deploy/.env.deploy does not exist (looked for: $ENV_FILE)"
    Write-Host ""
    Write-Host "Verdict: NEEDS_ATTENTION"
    exit 1
}

Write-Host "[OK]   File found: $ENV_FILE"
Write-Host ""

# ------------------------------------------------------------------
# 2. Parse the file (KEY=VALUE, skip comments and blank lines)
# ------------------------------------------------------------------
$parsed = @{}

foreach ($line in (Get-Content -Path $ENV_FILE -Encoding UTF8)) {
    $trimmed = $line.Trim()
    if ($trimmed -eq '' -or $trimmed.StartsWith('#')) { continue }

    $eqIdx = $trimmed.IndexOf('=')
    if ($eqIdx -lt 1) { continue }

    $key   = $trimmed.Substring(0, $eqIdx).Trim()
    $value = $trimmed.Substring($eqIdx + 1).Trim()
    $parsed[$key] = $value
}

# ------------------------------------------------------------------
# 3. Required keys
# ------------------------------------------------------------------
Write-Host "--- Required keys ---"
$requiredOk = $true

foreach ($key in $REQUIRED_KEYS) {
    if ($parsed.ContainsKey($key) -and $parsed[$key] -ne '') {
        Write-Host "[OK]     $key"
    } else {
        Write-Host "[MISSING] $key"
        $requiredOk = $false
    }
}

Write-Host ""

# ------------------------------------------------------------------
# 4. Optional keys
# ------------------------------------------------------------------
Write-Host "--- Optional keys ---"

foreach ($key in $OPTIONAL_KEYS) {
    if ($parsed.ContainsKey($key) -and $parsed[$key] -ne '') {
        Write-Host "[SET]     $key"
    } else {
        Write-Host "[not set] $key"
    }
}

Write-Host ""

# ------------------------------------------------------------------
# 5. Cross-checks (never print values)
# ------------------------------------------------------------------
Write-Host "--- Cross-checks ---"
$crossOk = $true

# 5a. GOOGLE_OAUTH_CLIENT_ID format
$clientIdKey = 'GOOGLE_OAUTH_CLIENT_ID'
if ($parsed.ContainsKey($clientIdKey) -and $parsed[$clientIdKey] -ne '') {
    $id = $parsed[$clientIdKey]
    if ($id -match 'googleusercontet') {
        Write-Host "[WARN]   $clientIdKey contains the common typo 'googleusercontet' (missing 'n') -- should end with '.apps.googleusercontent.com'"
        $crossOk = $false
    } elseif (-not $id.EndsWith('.apps.googleusercontent.com')) {
        Write-Host "[WARN]   $clientIdKey does not end with '.apps.googleusercontent.com'"
        $crossOk = $false
    } else {
        Write-Host "[OK]     $clientIdKey format looks correct"
    }
}

# 5b. SESSION_SECRET_KEY length >= 32
$ssk = 'SESSION_SECRET_KEY'
if ($parsed.ContainsKey($ssk) -and $parsed[$ssk] -ne '') {
    if ($parsed[$ssk].Length -ge 32) {
        Write-Host "[OK]     $ssk is >= 32 chars"
    } else {
        Write-Host "[FAIL]   $ssk is too short (must be >= 32 chars)"
        $crossOk = $false
    }
}

# 5c. SENTRY_DSN starts with https:// if set
$dsnKey = 'SENTRY_DSN'
if ($parsed.ContainsKey($dsnKey) -and $parsed[$dsnKey] -ne '') {
    if ($parsed[$dsnKey].StartsWith('https://')) {
        Write-Host "[OK]     $dsnKey starts with https://"
    } else {
        Write-Host "[FAIL]   $dsnKey must start with 'https://'"
        $crossOk = $false
    }
}

# 5d. HAGSTRUST_ENV must be 'dev' or 'prod'
$envKey = 'HAGSTRUST_ENV'
if ($parsed.ContainsKey($envKey) -and $parsed[$envKey] -ne '') {
    $envVal = $parsed[$envKey]
    if ($envVal -eq 'dev' -or $envVal -eq 'prod') {
        Write-Host "[OK]     $envKey is valid ('$envVal')"
    } else {
        Write-Host "[FAIL]   $envKey must be 'dev' or 'prod' (got: '$envVal')"
        $crossOk = $false
    }
}

Write-Host ""

# ------------------------------------------------------------------
# 6. Final verdict
# ------------------------------------------------------------------
if ($requiredOk -and $crossOk) {
    Write-Host "Verdict: OK"
    exit 0
} else {
    Write-Host "Verdict: NEEDS_ATTENTION"
    exit 1
}
