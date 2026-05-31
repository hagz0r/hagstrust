# Stop the local dev stack started by dev-up.ps1.
# Kills backend + frontend processes by PID (recorded in .dev-pids.json) and
# optionally docker compose. Safe to re-run.
[CmdletBinding()]
param(
    [switch]$KeepDocker  # leave Postgres running
)

$ErrorActionPreference = 'Continue'
$repo = $PSScriptRoot
$pidFile = Join-Path $repo '.dev-pids.json'

if (-not (Test-Path $pidFile)) {
    Write-Warning "no $pidFile - nothing to stop. If processes are still around, kill them by window title."
} else {
    $state = Get-Content $pidFile -Raw | ConvertFrom-Json
    foreach ($entry in @(
        @{ name = 'backend';  pid = $state.backend_pid },
        @{ name = 'frontend'; pid = $state.frontend_pid }
    )) {
        $procId = $entry.pid
        if ($null -eq $procId) { continue }
        $proc = Get-Process -Id $procId -ErrorAction SilentlyContinue
        if ($proc) {
            # Kill the whole process tree - vite/uvicorn live as children of pwsh.
            Write-Host "[$($entry.name)] stopping PID $procId ($($proc.ProcessName))" -ForegroundColor Cyan
            try {
                & taskkill /PID $procId /T /F 2>&1 | Out-Null
            } catch {
                Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
            }
        } else {
            Write-Host "[$($entry.name)] PID $procId not running" -ForegroundColor DarkGray
        }
    }
    Remove-Item $pidFile -Force -ErrorAction SilentlyContinue
}

if (-not $KeepDocker -and (Get-Command docker -ErrorAction SilentlyContinue)) {
    Write-Host "[postgres] docker compose down ..." -ForegroundColor Cyan
    & docker compose -f (Join-Path $repo 'infra\docker-compose.yml') down
}

Write-Host ""
Write-Host "stopped." -ForegroundColor Green
