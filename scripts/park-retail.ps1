<#
.SYNOPSIS
  Park or unpark the Bicep retail environment's always-on edge services (Service Bus Premium, Front Door Premium).
.DESCRIPTION
  Park   : deletes the Service Bus namespace (+ its private endpoint) and the Front Door profile. The WAF policy,
           private DNS, identities and everything else stay. Nothing is purged (neither service has soft delete
           that needs purging). Messages in the namespace are lost, so Park refuses to run when the fulfillment
           queue holds active messages unless -Force is given.
  Unpark : redeploys infra-bicep/park-restore.bicep, approves the Front Door Private Link connection on the web
           app, updates the web app's Front Door header restriction, allowed hosts/origins and sign-in redirect
           URLs, and prints the storefront URL. The Service Bus FQDN does not change (same namespace name), so no
           other app setting changes. Start the web app (see docs/bicep-pause-restart.md) before expecting HTTP 200.
  -Target ServiceBus|Edge|All (default All) selects which service Park/Unpark touches; the two are independent of each\r
  each other and of compute pause/resume. Does not stop/start compute: see the runbook.
#>
[CmdletBinding()]
param(
  [Parameter(Mandatory)][ValidateSet('Park', 'Unpark', 'Status')][string]$Action,
  [string]$Subscription = $env:WORKLOAD_SUBSCRIPTION_ID,
  [string]$Prefix = 'retailbcp01',
  [string]$ResourceGroup = "$Prefix-private-rg",
  [ValidateSet('All', 'ServiceBus', 'Edge')][string]$Target = 'All',
  [switch]$Loyalty,
  [switch]$Force,
  [string]$CustomerAppId = ''
)
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$template = Join-Path $here '..\infra-bicep\park-restore.bicep'
$base = "https://management.azure.com/subscriptions/$Subscription/resourceGroups/$ResourceGroup/providers"
$doBus = $Target -in 'All','ServiceBus'; $doEdge = $Target -in 'All','Edge'
$bus = "$Prefix-bus"; $edge = "$Prefix-edge"; $web = "$Prefix-web"

function Invoke-Az { $o = & az @args; if ($LASTEXITCODE -ne 0) { throw "az $($args -join ' ') failed" }; $o }
function Test-Exists($cmd) { & az @cmd 2>$null | Out-Null; $LASTEXITCODE -eq 0 }

function Get-State {
  $busUp = Test-Exists @('servicebus', 'namespace', 'show', '--subscription', $Subscription, '-g', $ResourceGroup, '-n', $bus, '-o', 'none')
  $edgeUp = Test-Exists @('afd', 'profile', 'show', '--subscription', $Subscription, '-g', $ResourceGroup, '--profile-name', $edge, '-o', 'none')
  [pscustomobject]@{ ServiceBus = $busUp; FrontDoor = $edgeUp }
}

switch ($Action) {
  'Status' { Get-State | Format-List }

  'Park' {
    $s = Get-State
    if ($s.ServiceBus -and $doBus) {
      $q = Invoke-Az servicebus queue list --subscription $Subscription -g $ResourceGroup --namespace-name $bus --query "[].{n:name,a:countDetails.activeMessageCount,d:countDetails.deadLetterMessageCount}" -o json | ConvertFrom-Json
      $q | Format-Table | Out-String | Write-Host
      if (-not $Force -and ($q | Where-Object { $_.a -gt 0 })) { throw 'Active messages in Service Bus; drain them or use -Force (messages are lost).' }
      if ($q | Where-Object { $_.d -gt 0 }) { Write-Warning 'Dead-letter messages exist and will be lost with the namespace.' }
      & az network private-endpoint delete --subscription $Subscription -g $ResourceGroup -n "$Prefix-bus-pe" 2>$null
      Invoke-Az servicebus namespace delete --subscription $Subscription -g $ResourceGroup -n $bus | Out-Null
      Write-Host "Deleted Service Bus namespace $bus"
    }
    if ($s.FrontDoor -and $doEdge) {
      Invoke-Az afd profile delete --subscription $Subscription -g $ResourceGroup --profile-name $edge | Out-Null
      Write-Host "Deleted Front Door profile $edge"
    }
    Get-State | Format-List
  }

  'Unpark' {
    $s = Get-State
    $params = @("name=$Prefix", "restore_service_bus=$(($doBus -and -not $s.ServiceBus).ToString().ToLower())", "restore_edge=$(($doEdge -and -not $s.FrontDoor).ToString().ToLower())", "loyalty=$($Loyalty.IsPresent.ToString().ToLower())")
    $out = Invoke-Az deployment group create --subscription $Subscription -g $ResourceGroup -n "$Prefix-unpark" --template-file $template --parameters @params --query properties.outputs -o json | ConvertFrom-Json
    if ($doEdge -and -not $s.FrontDoor) {
      # Approve the pending Front Door managed Private Link connection on the web app.
      $conns = Invoke-Az rest --method get --url "$base/Microsoft.Web/sites/$web/privateEndpointConnections?api-version=2024-04-01" --query "value[?properties.privateLinkServiceConnectionState.status=='Pending'].id" -o json | ConvertFrom-Json
      foreach ($id in $conns) {
        Invoke-Az network private-endpoint-connection approve --id $id --description 'Retail Front Door origin; approved by park-retail.ps1' | Out-Null
        Write-Host "Approved private link connection $id"
      }
      $newHost = $out.edge_host.value; $newId = $out.front_door_id.value
      $site = "$base/Microsoft.Web/sites/$web"

      # App settings: replace the old *.azurefd.net host in the two settings that carry it.
      $settings = Invoke-Az webapp config appsettings list --subscription $Subscription -g $ResourceGroup -n $web -o json | ConvertFrom-Json
      $oldHosts = @()
      $updates = @()
      foreach ($key in 'RETAIL_ALLOWED_HOSTS', 'RETAIL_PUBLIC_ORIGINS') {
        $cur = ($settings | Where-Object name -eq $key).value
        if (-not $cur) { continue }
        $oldHosts += [regex]::Matches($cur, '[a-z0-9.-]+\.azurefd\.net') | ForEach-Object Value
        $updates += "$key=$([regex]::Replace($cur, '[a-z0-9.-]+\.azurefd\.net', $newHost))"
      }
      if ($updates) { Invoke-Az webapp config appsettings set --subscription $Subscription -g $ResourceGroup -n $web --settings @updates -o none }

      # Header restriction on the Front Door profile ID.
      $cfg = Invoke-Az rest --method get --url "$site/config/web?api-version=2024-04-01" -o json | ConvertFrom-Json
      $rules = @($cfg.properties.ipSecurityRestrictions)
      foreach ($r in $rules) { if ($r.name -eq 'front-door-only') { $r.headers = @{ 'x-azure-fdid' = @($newId) } } }
      $body = @{ properties = @{ ipSecurityRestrictions = $rules } } | ConvertTo-Json -Depth 10 -Compress
      $tmp = New-TemporaryFile; Set-Content $tmp $body
      Invoke-Az rest --method patch --url "$site/config/web?api-version=2024-04-01" --body "@$tmp" -o none; Remove-Item $tmp

      # Sign-in redirect allow-list.
      $auth = Invoke-Az rest --method get --url "$site/config/authsettingsV2/list?api-version=2024-04-01" -o json 2>$null | ConvertFrom-Json
      if ($auth -and $auth.properties.login.allowedExternalRedirectUrls) {
        $auth.properties.login.allowedExternalRedirectUrls = @($auth.properties.login.allowedExternalRedirectUrls | ForEach-Object { [regex]::Replace($_, '[a-z0-9.-]+\.azurefd\.net', $newHost) })
        $tmp = New-TemporaryFile; Set-Content $tmp ($auth | ConvertTo-Json -Depth 20 -Compress)
        Invoke-Az rest --method put --url "$site/config/authsettingsV2?api-version=2024-04-01" --body "@$tmp" -o none; Remove-Item $tmp
      }

      # Entra customer app redirect URIs (only needed when the host changed).
      $oldHosts = @($oldHosts | Sort-Object -Unique)
      if ($CustomerAppId -and ($oldHosts -notcontains $newHost)) {
        $uris = @(Invoke-Az ad app show --id $CustomerAppId --query web.redirectUris -o json | ConvertFrom-Json)
        $uris = @($uris | Where-Object { $_ -notmatch 'azurefd\.net' }) + "https://$newHost/.auth/login/aad/callback"
        Invoke-Az ad app update --id $CustomerAppId --web-redirect-uris @uris | Out-Null
        Write-Host 'Updated customer app redirect URIs.'
      }
      elseif (-not $CustomerAppId -and ($oldHosts -notcontains $newHost)) {
        Write-Warning "Front Door host changed ($($oldHosts -join ',') -> $newHost). Add https://$newHost/.auth/login/aad/callback to the customer app registration redirect URIs (or pass -CustomerAppId)."
      }
      # A recreated Front Door can keep returning 404 until the route is re-saved after the origin approval.
      $edgeName = "$Prefix-edge"
      Invoke-Az afd route update --subscription $Subscription -g $ResourceGroup --profile-name $edgeName --endpoint-name $edgeName --route-name web --https-redirect Enabled -o none
      $ok = $false
      for ($i = 0; $i -lt 30 -and -not $ok; $i++) {
        try { $ok = (Invoke-WebRequest "https://$newHost/healthz" -UseBasicParsing -TimeoutSec 20).StatusCode -eq 200 } catch { Start-Sleep 30 }
      }
      Write-Host "Storefront /healthz reachable: $ok"
      Write-Host "Storefront URL: https://$newHost"
    }
    Get-State | Format-List
  }
}
