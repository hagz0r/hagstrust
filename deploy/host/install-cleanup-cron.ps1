# Register a daily Task Scheduler entry that runs cleanup_uploads.py at 03:00.
#
# Run from an elevated PowerShell (Right-click -> Run as administrator).
# Idempotent — re-running replaces the existing task with current settings.
#
# Optional overrides via parameters:
#   -MaxAgeDays  N    Delete terminal jobs older than N days (default 7)
#   -MaxSizeGb   G    Evict oldest jobs when uploads/ exceeds G GB (default none)
#   -DryRun           Pass --dry-run to the script (for testing the task)
#
# To remove later:
#   Unregister-ScheduledTask -TaskName HagstrustCleanupUploads -Confirm:$false
[CmdletBinding()]
param(
    [string]$RepoRoot   = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path,
    [int]$MaxAgeDays    = 7,
    [double]$MaxSizeGb  = 0,
    [switch]$DryRun
)

if (-not ([Security.Principal.WindowsPrincipal] `
        [Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
            [Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Error "Run this script from an elevated PowerShell (Run as administrator)."
    exit 1
}

$TaskName   = 'HagstrustCleanupUploads'
$PythonExe  = Join-Path $RepoRoot '.venv\Scripts\python.exe'
$ScriptPath = Join-Path $RepoRoot 'scripts\cleanup_uploads.py'

if (-not (Test-Path $PythonExe)) {
    Write-Error "Python venv not found at $PythonExe. Run 'uv sync' first."
    exit 1
}
if (-not (Test-Path $ScriptPath)) {
    Write-Error "Cleanup script not found at $ScriptPath."
    exit 1
}

# Build argument list
$ScriptArgs = "--max-age-days $MaxAgeDays"
if ($MaxSizeGb -gt 0) {
    $ScriptArgs += " --max-size-gb $MaxSizeGb"
}
if ($DryRun) {
    $ScriptArgs += " --dry-run"
}

$action = New-ScheduledTaskAction `
    -Execute $PythonExe `
    -Argument "$ScriptPath $ScriptArgs" `
    -WorkingDirectory $RepoRoot

# Daily at 03:00 local time
$trigger = New-ScheduledTaskTrigger -Daily -At '03:00'

$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 30) `
    -MultipleInstances IgnoreNew

$principal = New-ScheduledTaskPrincipal `
    -UserId $env:USERNAME `
    -LogonType S4U `
    -RunLevel Highest

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Principal $principal `
    -Force | Out-Null

Write-Host "Registered: $TaskName"
Write-Host ""
Write-Host "  Schedule : daily at 03:00"
Write-Host "  Script   : $ScriptPath"
Write-Host "  Python   : $PythonExe"
Write-Host "  Args     : $ScriptArgs"
Write-Host ""
Write-Host "To run immediately:"
Write-Host "  Start-ScheduledTask -TaskName $TaskName"
Write-Host ""
Write-Host "To remove:"
Write-Host "  Unregister-ScheduledTask -TaskName $TaskName -Confirm:`$false"
