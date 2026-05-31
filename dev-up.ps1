# One-shot local dev launcher.
#
# Starts:
#   1. Postgres   - via docker compose (infra/docker-compose.yml)
#   2. Backend    - uvicorn on 127.0.0.1:8000 (CUDA torch, lazy ML load)
#   3. Frontend   - vite dev server on 127.0.0.1:5173
#
# Backend + frontend run in their own console windows so you can watch logs
# and close them with the X button. PIDs are written to .dev-pids.json so
# dev-down.ps1 can stop everything cleanly.
#
# Flags:
#   -NoDocker    skip docker compose (Postgres already running)
#   -NoFrontend  start backend only
#   -Quiet       hide consoles; tee output to .dev-logs/*.log
[CmdletBinding()]
param(
    [switch]$NoDocker,
    [switch]$NoFrontend,
    [switch]$Quiet
)

$ErrorActionPreference = 'Stop'
$repo = $PSScriptRoot
$logDir = Join-Path $repo '.dev-logs'
$pidFile = Join-Path $repo '.dev-pids.json'
$backendHelper = Join-Path $repo 'scripts\_dev-backend.ps1'
$frontendHelper = Join-Path $repo 'scripts\_dev-frontend.ps1'
$warmupHelper = Join-Path $repo 'scripts\_dev-warmup.ps1'

# --- 1. Postgres via docker compose ----------------------------------------
if (-not $NoDocker) {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        Write-Warning "docker not on PATH - skipping Postgres start. Use -NoDocker to silence."
    } else {
        Write-Host "[postgres] docker compose up -d ..." -ForegroundColor Cyan
        & docker compose -f (Join-Path $repo 'infra\docker-compose.yml') up -d
        if ($LASTEXITCODE -ne 0) {
            Write-Warning "docker compose returned exit $LASTEXITCODE - continuing anyway"
        }
    }
}

# --- 2. Verify venv + node ---------------------------------------------------
$python = Join-Path $repo '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) {
    Write-Error "venv python not found at $python - run 'uv sync' first."
    exit 1
}
if (-not $NoFrontend) {
    $npmModules = Join-Path $repo 'frontend\node_modules'
    if (-not (Test-Path $npmModules)) {
        Write-Host "[frontend] npm install (first run) ..." -ForegroundColor Cyan
        Push-Location (Join-Path $repo 'frontend')
        try { & npm install } finally { Pop-Location }
    }
}

if ($Quiet) { New-Item -ItemType Directory -Path $logDir -Force | Out-Null }

# --- 3. Spawn backend --------------------------------------------------------
Write-Host "[backend] launching uvicorn on 127.0.0.1:8000 ..." -ForegroundColor Cyan
$backendArgs = @('-NoProfile', '-ExecutionPolicy', 'Bypass')
if (-not $Quiet) { $backendArgs += '-NoExit' }
$backendArgs += @('-File', $backendHelper, '-RepoRoot', $repo)

if ($Quiet) {
    $backend = Start-Process -PassThru -WindowStyle Hidden `
        -FilePath 'powershell.exe' -ArgumentList $backendArgs `
        -RedirectStandardOutput (Join-Path $logDir 'backend.out.log') `
        -RedirectStandardError  (Join-Path $logDir 'backend.err.log')
} else {
    $backend = Start-Process -PassThru -FilePath 'powershell.exe' -ArgumentList $backendArgs
}

# --- 4. Spawn frontend -------------------------------------------------------
$frontend = $null
if (-not $NoFrontend) {
    Write-Host "[frontend] launching vite dev on 127.0.0.1:5173 ..." -ForegroundColor Cyan
    $frontendArgs = @('-NoProfile', '-ExecutionPolicy', 'Bypass')
    if (-not $Quiet) { $frontendArgs += '-NoExit' }
    $frontendArgs += @('-File', $frontendHelper, '-RepoRoot', $repo)

    if ($Quiet) {
        $frontend = Start-Process -PassThru -WindowStyle Hidden `
            -FilePath 'powershell.exe' -ArgumentList $frontendArgs `
            -RedirectStandardOutput (Join-Path $logDir 'frontend.out.log') `
            -RedirectStandardError  (Join-Path $logDir 'frontend.err.log')
    } else {
        $frontend = Start-Process -PassThru -FilePath 'powershell.exe' -ArgumentList $frontendArgs
    }
}

# --- 5. Persist PIDs ---------------------------------------------------------
$state = @{
    started_at     = (Get-Date).ToString('o')
    backend_pid    = $backend.Id
    frontend_pid   = if ($frontend) { $frontend.Id } else { $null }
    docker_compose = -not $NoDocker
    quiet          = [bool]$Quiet
}
$state | ConvertTo-Json | Set-Content -Path $pidFile -Encoding utf8

# --- 6. Wait for health + print banner ---------------------------------------
Write-Host ""
Write-Host "waiting for backend health..." -NoNewline
$ready = $false
for ($i = 0; $i -lt 60; $i++) {
    Start-Sleep -Seconds 1
    try {
        $r = Invoke-WebRequest 'http://127.0.0.1:8000/v1/health' -UseBasicParsing -TimeoutSec 1
        if ($r.StatusCode -eq 200) { $ready = $true; break }
    } catch {
        Write-Host -NoNewline '.'
    }
}
Write-Host ""
if ($ready) {
    Write-Host "backend: ready  (PID $($backend.Id))" -ForegroundColor Green
} else {
    Write-Host "backend: not responding yet - check the backend window for errors" -ForegroundColor Yellow
}

# --- 6b. Fire ML warmup detached so it never blocks the banner --------------
# _dev-warmup.ps1 waits for /v1/health then POSTs /v1/ml/audit to force the
# lazy torch model load. It exits silently after 60s if backend is still cold.
if ($ready) {
    $warmupArgs = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-NonInteractive',
                    '-File', $warmupHelper)
    if ($Verbose) { $warmupArgs += '-Verbose' }
    Start-Process -WindowStyle Hidden -FilePath 'powershell.exe' -ArgumentList $warmupArgs
}

if ($frontend) {
    Write-Host "frontend: launching (PID $($frontend.Id)) - Vite prints its URL in its own window"
}

Write-Host ""
Write-Host "=== hagstrust local dev is up ===" -ForegroundColor Green
Write-Host "  app:    http://127.0.0.1:5173"
Write-Host "  api:    http://127.0.0.1:8000"
Write-Host "  docs:   http://127.0.0.1:8000/docs"
Write-Host ""
Write-Host "  embeddings atlas: http://127.0.0.1:5173/#embeddings"
Write-Host "  neighbor search:  http://127.0.0.1:5173/#neighbors"
Write-Host "  audit playground: http://127.0.0.1:5173/#audit"
Write-Host "  round identifier: http://127.0.0.1:5173/#identify"
Write-Host ""
Write-Host "to stop everything: .\dev-down.ps1"
