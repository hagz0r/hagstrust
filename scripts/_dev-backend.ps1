# Helper invoked by dev-up.ps1 - runs uvicorn in this process.
#
# Loads deploy/.env.deploy (if present) into the environment so the backend
# sees OAuth credentials, SENTRY_DSN, SESSION_SECRET_KEY, HAGSTRUST_ENV, etc.
# Without this, auth_middleware refuses to start in non-dev mode.
[CmdletBinding()]
param([string]$RepoRoot)

if (-not $RepoRoot) {
    $RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
}

$Host.UI.RawUI.WindowTitle = 'hagstrust backend (uvicorn)'

# Load deploy/.env.deploy if it exists (gitignored, holds OAuth + Sentry creds).
$envFile = Join-Path $RepoRoot 'deploy\.env.deploy'
if (Test-Path $envFile) {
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
}

# Sane defaults if env file was missing or didn't set them.
if (-not $env:HAGSTRUST_ENV) { $env:HAGSTRUST_ENV = 'dev' }
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONPATH = (Join-Path $RepoRoot 'src')

$python = Join-Path $RepoRoot '.venv\Scripts\python.exe'
Set-Location $RepoRoot
& $python -m uvicorn hagstrust.api.fastapi_app:create_app --factory --host 127.0.0.1 --port 8000
