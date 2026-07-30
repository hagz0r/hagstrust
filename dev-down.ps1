# Thin wrapper around dev.py - see dev.py for the actual logic.
[CmdletBinding()]
param([switch]$KeepDocker)
$repo = $PSScriptRoot
$py = Join-Path $repo '.venv\Scripts\python.exe'
$pyArgs = @('dev.py', 'down')
if ($KeepDocker) { $pyArgs += '--keep-docker' }
& $py @pyArgs
