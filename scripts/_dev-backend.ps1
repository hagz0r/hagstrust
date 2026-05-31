# Helper invoked by dev-up.ps1 - runs uvicorn in this process.
[CmdletBinding()]
param([string]$RepoRoot)

if (-not $RepoRoot) {
    $RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
}

$Host.UI.RawUI.WindowTitle = 'hagstrust backend (uvicorn)'
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONPATH = (Join-Path $RepoRoot 'src')

$python = Join-Path $RepoRoot '.venv\Scripts\python.exe'
Set-Location $RepoRoot
& $python -m uvicorn hagstrust.api.fastapi_app:create_app --factory --host 127.0.0.1 --port 8000
