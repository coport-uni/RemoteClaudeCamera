<#
.SYNOPSIS
    Start the wincam server at logon, without a console window.

.DESCRIPTION
    Spec stage 8. Registers a Task Scheduler task for the current user
    that runs "<repo>\.venv\Scripts\pythonw.exe -m wincam" in the
    repository folder at logon, so .env and logs\ are found. pythonw has
    no console window; the server logs to logs\wincam.log.

    The task runs only while the user is logged on, because the webcam
    belongs to the interactive session. It is restarted every minute if
    it fails, runs on battery as well, and has no time limit. Running
    the script again replaces the task with the same settings.

    Run "uv sync" first, so .venv exists.

.PARAMETER TaskName
    Name of the task. Default "wincam".

.PARAMETER StartNow
    Also start the task right away instead of waiting for the next
    logon.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File utils\scripts\install_task.ps1 -StartNow
#>
param(
    [string]$TaskName = 'wincam',
    [switch]$StartNow
)

$ErrorActionPreference = 'Stop'

$repository = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$pythonw = Join-Path $repository '.venv\Scripts\pythonw.exe'
if (-not (Test-Path $pythonw)) {
    Write-Error "No $pythonw. Run 'uv sync' in $repository first."
}
if (-not (Test-Path (Join-Path $repository '.env'))) {
    Write-Error ("No .env in $repository. Run " +
        "'uv run python -m wincam.make_token' first.")
}

$user = "$env:USERDOMAIN\$env:USERNAME"
$action = New-ScheduledTaskAction -Execute $pythonw -Argument '-m wincam' `
    -WorkingDirectory $repository
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
$principal = New-ScheduledTaskPrincipal -UserId $user `
    -LogonType Interactive -RunLevel Limited
# RestartCount is the largest value Task Scheduler accepts.
$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
    -MultipleInstances IgnoreNew -StartWhenAvailable
Register-ScheduledTask -TaskName $TaskName -Action $action `
    -Trigger $trigger -Principal $principal -Settings $settings `
    -Description 'wincam webcam server (RemoteClaudeCamera)' -Force |
    Out-Null

$task = Get-ScheduledTask -TaskName $TaskName
Write-Output ("Registered task '{0}' for {1}: {2} {3} in {4}" -f
    $TaskName, $user, $task.Actions[0].Execute,
    $task.Actions[0].Arguments, $task.Actions[0].WorkingDirectory)

if ($StartNow) {
    Start-ScheduledTask -TaskName $TaskName
    Write-Output "Started '$TaskName'; the log is logs\wincam.log"
}
