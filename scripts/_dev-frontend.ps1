# Helper invoked by dev-up.ps1 - runs vite dev in this process.
[CmdletBinding()]
param([string]$RepoRoot)

if (-not $RepoRoot) {
    $RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
}

$Host.UI.RawUI.WindowTitle = 'hagstrust frontend (vite)'
Set-Location (Join-Path $RepoRoot 'frontend')
& npm run dev
