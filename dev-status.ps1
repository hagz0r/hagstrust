# Quick health snapshot of the local dev stack.
[CmdletBinding()] param()

$ErrorActionPreference = 'Continue'
$repo = $PSScriptRoot

function Check-Url($label, $url) {
    try {
        $r = Invoke-WebRequest $url -UseBasicParsing -TimeoutSec 2
        Write-Host ("  {0,-12} {1,3}  {2}" -f $label, $r.StatusCode, $url) -ForegroundColor Green
    } catch {
        Write-Host ("  {0,-12} DOWN {1}" -f $label, $url) -ForegroundColor Red
    }
}

Write-Host "=== hagstrust local dev status ==="

Check-Url 'backend'  'http://127.0.0.1:8000/v1/health'
Check-Url 'frontend' 'http://127.0.0.1:5173/'
Check-Url 'ml.atlas' 'http://127.0.0.1:8000/v1/ml/atlas'

if (Get-Command docker -ErrorAction SilentlyContinue) {
    Write-Host ""
    Write-Host "docker compose services:"
    & docker compose -f (Join-Path $repo 'infra\docker-compose.yml') ps
}

$pidFile = Join-Path $repo '.dev-pids.json'
if (Test-Path $pidFile) {
    $state = Get-Content $pidFile -Raw | ConvertFrom-Json
    Write-Host ""
    Write-Host "tracked PIDs: backend=$($state.backend_pid) frontend=$($state.frontend_pid)"
}
