# Run Command body for Windows VMs: installs the scheduled-events poller as a SYSTEM startup task and starts it.
# __POLLER_B64__ and __APPROVE__ are replaced by Bicep (vm-scheduled-events.bicep). Idempotent.
$ErrorActionPreference = 'Stop'
$dir = Join-Path $env:ProgramData 'ScheduledEvents'
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$poller = Join-Path $dir 'poller.ps1'
[IO.File]::WriteAllBytes($poller, [Convert]::FromBase64String('__POLLER_B64__'))
$taskName = 'AzScheduledEventsPoller'
$args = "-NoProfile -ExecutionPolicy Bypass -File `"$poller`"" + $(if ('__APPROVE__' -eq 'true') { ' -ApproveEarly' } else { '' })
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $args
$trigger = New-ScheduledTaskTrigger -AtStartup
$principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit (New-TimeSpan -Seconds 0) -StartWhenAvailable
Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings | Out-Null
Start-ScheduledTask -TaskName $taskName
Start-Sleep -Seconds 15
$state = (Get-ScheduledTask -TaskName $taskName).State
Write-Output "task=$taskName state=$state"
