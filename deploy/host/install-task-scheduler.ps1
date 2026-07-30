# Register the backend + frontend launchers as Task Scheduler tasks that
# run "At log on" of the current user. Run this script ONCE from an
# elevated PowerShell (Right-click → Run as administrator).
#
# Idempotent — re-running replaces the existing tasks with current settings.
#
# To remove later:
#   Unregister-ScheduledTask -TaskName HagstrustBackend  -Confirm:$false
#   Unregister-ScheduledTask -TaskName HagstrustFrontend -Confirm:$false
[CmdletBinding()]
param(
    [string]$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
)

if (-not ([Security.Principal.WindowsPrincipal] `
        [Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
            [Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Error "Run this script from an elevated PowerShell (Run as administrator)."
    exit 1
}

function Register-LaunchTask {
    param([string]$Name, [string]$ScriptPath)

    $action = New-ScheduledTaskAction `
        -Execute 'powershell.exe' `
        -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$ScriptPath`"" `
        -WorkingDirectory $RepoRoot

    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME

    $settings = New-ScheduledTaskSettingsSet `
        -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries `
        -StartWhenAvailable `
        -RestartCount 5 `
        -RestartInterval (New-TimeSpan -Minutes 1) `
        -ExecutionTimeLimit (New-TimeSpan -Seconds 0)

    # Run as the current user with their on-logon credentials so PATH / npm
    # / docker are available. LogonType:Interactive keeps it simple.
    $principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive

    Register-ScheduledTask -TaskName $Name `
        -Action $action -Trigger $trigger -Settings $settings -Principal $principal `
        -Force | Out-Null

    Write-Host "Registered: $Name"
}

$backendScript = Join-Path $PSScriptRoot 'start-backend.ps1'
$frontendScript = Join-Path $PSScriptRoot 'start-frontend.ps1'

if (-not (Test-Path $backendScript))  { Write-Error "missing $backendScript";  exit 1 }
if (-not (Test-Path $frontendScript)) { Write-Error "missing $frontendScript"; exit 1 }

Register-LaunchTask -Name 'HagstrustBackend'  -ScriptPath $backendScript
Register-LaunchTask -Name 'HagstrustFrontend' -ScriptPath $frontendScript

Write-Host ""
Write-Host "Done. Both tasks will run at log-on. To start them right now without re-login:"
Write-Host "  Start-ScheduledTask -TaskName HagstrustBackend"
Write-Host "  Start-ScheduledTask -TaskName HagstrustFrontend"
