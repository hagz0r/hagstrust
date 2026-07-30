# Launch the Hagstrust backend with deploy-time env applied.
#
# Reads deploy/.env.deploy (KEY=VALUE per line, # comments allowed) and runs
# uvicorn bound to loopback. After uvicorn comes up, fires one POST to
# /v1/ml/audit (via _warmup-backend.ps1) to force the lazy model+tensor
# load so the first browser click is instant rather than waiting ~25 s.
#
# Designed to be launched by Task Scheduler "At log on" (see
# install-task-scheduler.ps1). Safe to run from a plain PowerShell too.
[CmdletBinding()]
param(
    [string]$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
)

$ErrorActionPreference = 'Stop'
$envFile = Join-Path $RepoRoot 'deploy\.env.deploy'

if (-not (Test-Path $envFile)) {
    Write-Error "Missing $envFile - copy deploy\.env.deploy.example and fill it in."
    exit 1
}

# Parse KEY=VALUE lines, set as process env vars.
Get-Content $envFile | ForEach-Object {
    $line = $_.Trim()
    if (-not $line -or $line.StartsWith('#')) { return }
    $kv = $line -split '=', 2
    if ($kv.Count -ne 2) { return }
    $key = $kv[0].Trim()
    $value = $kv[1].Trim()
    if (($value.StartsWith('"') -and $value.EndsWith('"')) -or
        ($value.StartsWith("'") -and $value.EndsWith("'"))) {
        $value = $value.Substring(1, $value.Length - 2)
    }
    Set-Item -Path "Env:$key" -Value $value
}

$bindHost = if ($env:HAGSTRUST_HOST) { $env:HAGSTRUST_HOST } else { '127.0.0.1' }
$bindPort = if ($env:HAGSTRUST_PORT) { $env:HAGSTRUST_PORT } else { '8000' }

$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONPATH = Join-Path $RepoRoot 'src'

$python = Join-Path $RepoRoot '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) {
    Write-Error "venv python not found at $python"
    exit 1
}

# Fire-and-forget warmup so uvicorn stays foreground.
$warmup = Join-Path $PSScriptRoot '_warmup-backend.ps1'
if (Test-Path $warmup) {
    Start-Process -WindowStyle Hidden -FilePath 'powershell.exe' `
        -ArgumentList @('-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
                        '-File', $warmup, '-Port', $bindPort)
}

Set-Location $RepoRoot
& $python -m uvicorn hagstrust.api.fastapi_app:create_app --factory `
    --host $bindHost --port $bindPort --log-level info
