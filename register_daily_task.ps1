# (Re)creates the "Country Hopper fetch" scheduled task. Run once in PowerShell:
#   powershell -ExecutionPolicy Bypass -File register_daily_task.ps1
#
# - Runs daily_task.py with pythonw.exe: no window appears.
# - Daily at 06:00, and wakes the PC to do it (needs "Allow wake timers" on in the power plan).
# - Also starts at logon: if the 06:00 run was missed or interrupted, it runs then
#   (daily_task.py does nothing if today's run already finished).
# - If missed (PC off), it starts as soon as possible; it keeps going on battery.
# - Up to 3 hours per run; daily_task.py retries a failed run 3 times, 15 minutes apart.
# Remove it: Unregister-ScheduledTask "Country Hopper fetch"

$dir    = $PSScriptRoot
$python = Join-Path $dir ".venv\Scripts\pythonw.exe"
$script = Join-Path $dir "daily_task.py"

$action   = New-ScheduledTaskAction -Execute $python -Argument "`"$script`"" -WorkingDirectory $dir
$triggers = @(
    (New-ScheduledTaskTrigger -Daily -At 6:00am),
    (New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME")
)
$settings = New-ScheduledTaskSettingsSet -WakeToRun -StartWhenAvailable `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Hours 3) `
    -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 15) `
    -MultipleInstances IgnoreNew

Register-ScheduledTask -TaskName "Country Hopper fetch" -Action $action -Trigger $triggers `
    -Settings $settings -Force | Out-Null
Write-Host "Registered 'Country Hopper fetch': daily 06:00 (wakes the PC) and at logon, no window."
