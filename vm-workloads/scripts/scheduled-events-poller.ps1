# In-guest poller for Azure Scheduled Events (IMDS). Based on the Microsoft Learn "scheduled-event-service" sample.
# Runs as a SYSTEM scheduled task. Each new event is written to the Application event log (source AzScheduledEvents,
# event id 4101) so Azure Monitor Agent can forward it. Optional early approval is OFF unless -ApproveEarly is passed.
param([switch]$ApproveEarly, [int]$IntervalSeconds = 10)
$ErrorActionPreference = 'Continue'
$source = 'AzScheduledEvents'
$uri = 'http://169.254.169.254/metadata/scheduledevents?api-version=2020-07-01'
$headers = @{ Metadata = 'true' }
$stateFile = Join-Path $env:ProgramData 'ScheduledEvents\seen.txt'
if (-not [System.Diagnostics.EventLog]::SourceExists($source)) { New-EventLog -LogName Application -Source $source }
Write-EventLog -LogName Application -Source $source -EventId 4100 -EntryType Information -Message "Scheduled events poller started (approveEarly=$($ApproveEarly.IsPresent))"
$seen = @{}
if (Test-Path $stateFile) { Get-Content $stateFile | ForEach-Object { $seen[$_] = $true } }
$heartbeat = Get-Date
while ($true) {
  try {
    $doc = Invoke-RestMethod -Uri $uri -Headers $headers -TimeoutSec 10
    foreach ($e in $doc.Events) {
      $key = "$($e.EventId):$($e.EventStatus)"
      if ($seen.ContainsKey($key)) { continue }
      $seen[$key] = $true
      Add-Content -Path $stateFile -Value $key
      $msg = "ScheduledEvent type=$($e.EventType) status=$($e.EventStatus) id=$($e.EventId) notBefore=$($e.NotBefore) resources=$($e.Resources -join ',') source=$($e.EventSource) description=$($e.Description)"
      $level = if ($e.EventType -in 'Preempt', 'Terminate', 'Redeploy') { 'Error' } else { 'Warning' }
      Write-EventLog -LogName Application -Source $source -EventId 4101 -EntryType $level -Message $msg
      if ($ApproveEarly -and $e.EventStatus -eq 'Scheduled' -and $e.EventType -in 'Reboot', 'Redeploy') {
        $body = @{ StartRequests = @(@{ EventId = $e.EventId }) } | ConvertTo-Json -Depth 4
        Invoke-RestMethod -Uri $uri -Headers $headers -Method Post -Body $body -ContentType 'application/json' -TimeoutSec 10 | Out-Null
        Write-EventLog -LogName Application -Source $source -EventId 4102 -EntryType Information -Message "Approved early: $($e.EventId)"
      }
    }
    if (((Get-Date) - $heartbeat).TotalMinutes -ge 5) {
      Write-EventLog -LogName Application -Source $source -EventId 4100 -EntryType Information -Message "Scheduled events poller heartbeat (pending=$(@($doc.Events).Count))"
      $heartbeat = Get-Date
    }
  } catch {
    Write-EventLog -LogName Application -Source $source -EventId 4199 -EntryType Warning -Message "Poll failed: $($_.Exception.Message)"
    Start-Sleep -Seconds 50
  }
  Start-Sleep -Seconds $IntervalSeconds
}
