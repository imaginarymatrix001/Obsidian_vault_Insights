$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$name = 'Obsidian-Insights-Local'
$python = Join-Path $PSScriptRoot 'runtime\venv\Scripts\pythonw.exe'
if (!(Test-Path -LiteralPath $python)) {throw 'Missing venv'}
$old = Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
if ($old -and $old.Actions.Execute -ne $python) {throw 'Existing task belongs to another project'}
$action = New-ScheduledTaskAction -Execute $python -Argument ('-X utf8 "' + $PSScriptRoot + '\insights.py" tick') -WorkingDirectory $root
$interval = [int]((Select-String -Path "$PSScriptRoot\config\settings.yaml" -Pattern 'queue_check_minutes: (\d+)').Matches.Groups[1].Value)
$trigger = New-ScheduledTaskTrigger -Once -At ((Get-Date).Date.AddMinutes(([math]::Floor((Get-Date).TimeOfDay.TotalMinutes/$interval)+1)*$interval)) -RepetitionInterval (New-TimeSpan -Minutes $interval)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 12)
$user = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Description 'Personal Obsidian feed and selected local jobs' -Force
Get-ScheduledTaskInfo -TaskName $name
