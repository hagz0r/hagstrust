# Internal helper: wait for /v1/health, then POST one audit call to force
# the lazy model+tensor load. Detached by start-backend.ps1 so uvicorn stays
# foreground.
param([string]$Port = '8000')
$ErrorActionPreference = 'SilentlyContinue'
$base = "http://127.0.0.1:$Port"
for ($i = 0; $i -lt 60; $i++) {
    try {
        Invoke-WebRequest "$base/v1/health" -UseBasicParsing -TimeoutSec 2 | Out-Null
        break
    } catch {
        Start-Sleep -Seconds 1
    }
}
$body = '{"channels_keep":[0,1,2,3,4,5,6],"magnitude_removed":false,"ks":[5]}'
try {
    Invoke-WebRequest "$base/v1/ml/audit" -Method POST -Body $body `
        -ContentType 'application/json' -UseBasicParsing -TimeoutSec 120 | Out-Null
} catch {}
