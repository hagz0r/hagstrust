# Thin wrapper around dev.py - see dev.py for the actual logic.
[CmdletBinding()] param()
$repo = $PSScriptRoot
$py = Join-Path $repo '.venv\Scripts\python.exe'
& $py (Join-Path $repo 'dev.py') status
