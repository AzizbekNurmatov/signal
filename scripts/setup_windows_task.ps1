<#
.SYNOPSIS
    Optional Windows Task Scheduler setup for continuous Signal V4.1 live data collection.

.DESCRIPTION
    Registers (or removes) a Windows Scheduled Task that runs `yt schedule --once` every
    hour using the local virtual environment Python. Because `yt schedule --once` checks
    SQLite `scheduler_state` and `collection_locks`, jobs only execute when due
    (refresh every 6h, discover every 12h, cleanup every 24h) and never overlap.

.EXAMPLE
    .\scripts\setup_windows_task.ps1
    .\scripts\setup_windows_task.ps1 -Uninstall
#>

param(
    [string]$TaskName = "Signal-YouTube-Collector",
    [int]$IntervalMinutes = 60,
    [switch]$Uninstall
)

$ErrorActionPreference = "Stop"

if ($Uninstall) {
    if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
        Write-Host "Removed scheduled task '$TaskName'."
    } else {
        Write-Host "Scheduled task '$TaskName' does not exist."
    }
    exit 0
}

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$VenvCandidates = @(
    (Join-Path $ProjectRoot ".venv\Scripts\python.exe"),
    (Join-Path (Split-Path $ProjectRoot -Parent) ".venv\Scripts\python.exe")
)
$PythonExe = $VenvCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $PythonExe) {
    $PythonExe = (Get-Command python -ErrorAction Stop).Source
}

Write-Host "Project Root : $ProjectRoot"
Write-Host "Python Exe   : $PythonExe"
Write-Host "Task Name    : $TaskName"
Write-Host "Poll Interval: Every $IntervalMinutes minutes (jobs run only when due)"

$Action = New-ScheduledTaskAction `
    -Execute $PythonExe `
    -Argument "-m yt_analytics schedule --once" `
    -WorkingDirectory $ProjectRoot

$Trigger = New-ScheduledTaskTrigger `
    -Once `
    -At (Get-Date).AddMinutes(1) `
    -RepetitionInterval (New-TimeSpan -Minutes $IntervalMinutes) `
    -RepetitionDuration (New-TimeSpan -Days 3650)

$Settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -MultipleInstances IgnoreNew

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $Action `
    -Trigger $Trigger `
    -Settings $Settings `
    -Description "Signal V4.1 automated YouTube live collection (respects 6h refresh / 12h discover / 24h cleanup schedule and SQLite locks)." `
    -Force | Out-Null

Write-Host ""
Write-Host "Registered Windows Task Scheduler job '$TaskName'."
Write-Host "To inspect status:  yt status"
Write-Host "To remove task:     .\scripts\setup_windows_task.ps1 -Uninstall"
