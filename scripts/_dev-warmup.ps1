# Internal helper: wait for /v1/health then POST one audit call to warm
# the lazy ML load. Spawned detached by dev-up.ps1 so the launcher banner
# is never blocked. Silently exits after 60s if the backend is still cold.
param(
    [string]$Port    = '8000',
    [switch]$Verbose
)

$ErrorActionPreference = 'SilentlyContinue'
$base = "http://127.0.0.1:$Port"

# Wait up to 60s for health to become available.
$healthOk = $false
for ($i = 0; $i -lt 60; $i++) {
    try {
        Invoke-WebRequest "$base/v1/health" -UseBasicParsing -TimeoutSec 2 | Out-Null
        $healthOk = $true
        break
    } catch {
        Start-Sleep -Seconds 1
    }
}

if (-not $healthOk) { exit 0 }

if ($Verbose) { Write-Host "[warmup] backend healthy - warming ML audit service..." -ForegroundColor DarkCyan }

$body = '{"channels_keep":[0,1,2,3,4,5,6],"magnitude_removed":false,"ks":[5]}'
try {
    Invoke-WebRequest "$base/v1/ml/audit" -Method POST -Body $body `
        -ContentType 'application/json' -UseBasicParsing -TimeoutSec 60 | Out-Null
    if ($Verbose) { Write-Host "[warmup] ML audit service ready." -ForegroundColor DarkCyan }
} catch {
    # Fire-and-forget; any error is intentionally swallowed.
}
