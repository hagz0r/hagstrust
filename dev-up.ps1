# Thin wrapper around dev.py - see dev.py for the actual logic.
# Kept so existing muscle-memory (`.\dev-up.ps1`) still works on Windows.
[CmdletBinding()]
param(
    [switch]$NoDocker,
    [switch]$NoFrontend
)
$repo = $PSScriptRoot
$py = Join-Path $repo '.venv\Scripts\python.exe'
$pyArgs = @('dev.py', 'up')
if ($NoDocker) { $pyArgs += '--no-docker' }
if ($NoFrontend) { $pyArgs += '--no-frontend' }
& $py @pyArgs
