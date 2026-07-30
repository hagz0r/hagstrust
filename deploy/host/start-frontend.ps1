# Serve the production frontend build via `vite preview` bound to loopback.
#
# Builds first if frontend/dist/ doesn't exist. After that, subsequent
# launches skip the build (re-run start-frontend.ps1 with -ForceBuild after
# code changes).
[CmdletBinding()]
param(
    [string]$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path,
    [switch]$ForceBuild
)

$ErrorActionPreference = 'Stop'

$envFile = Join-Path $RepoRoot 'deploy\.env.deploy'
if (Test-Path $envFile) {
    Get-Content $envFile | ForEach-Object {
        $line = $_.Trim()
        if (-not $line -or $line.StartsWith('#')) { return }
        $kv = $line -split '=', 2
        if ($kv.Count -ne 2) { return }
        Set-Item -Path "Env:$($kv[0].Trim())" -Value $kv[1].Trim().Trim('"').Trim("'")
    }
}

$port = if ($env:HAGSTRUST_FRONTEND_PORT) { $env:HAGSTRUST_FRONTEND_PORT } else { '4173' }

Set-Location (Join-Path $RepoRoot 'frontend')

$distExists = Test-Path (Join-Path (Get-Location) 'dist\index.html')
if ($ForceBuild -or -not $distExists) {
    Write-Host "Building frontend production bundle..."
    & npm run build
    if ($LASTEXITCODE -ne 0) {
        Write-Error "npm run build failed (exit $LASTEXITCODE)"
        exit $LASTEXITCODE
    }
}

# vite preview serves dist/ on the requested port, loopback only.
& npm run preview -- --host 127.0.0.1 --port $port
