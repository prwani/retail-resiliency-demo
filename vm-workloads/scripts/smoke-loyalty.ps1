# Loyalty in-guest smoke test. Run on a loyalty web VM, e.g.:
#   az vm run-command invoke -g <rg> -n <name>-lyw0 --command-id RunPowerShellScript --scripts @vm-workloads/scripts/smoke-loyalty.ps1
# Exits non-zero on any failure. Uses a throwaway customer id; the ledger insert is idempotent.
$ErrorActionPreference = 'Stop'
$fail = @()
function Check($name, [scriptblock]$test) {
  try { & $test | Out-Null; Write-Output "PASS $name" } catch { Write-Output "FAIL $name : $_"; $script:fail += $name }
}
Check 'IIS service running' { if ((Get-Service W3SVC).Status -ne 'Running') { throw 'W3SVC not running' } }
Check 'loyalty site started' { if ((Get-Website loyalty).State -ne 'Started') { throw 'site not started' } }
Check '/healthz (proves the API can log in to SQL with the Key Vault password)' {
  $r = Invoke-RestMethod http://localhost/healthz -TimeoutSec 20
  if ($r.status -ne 'ok') { throw 'unexpected body' }
}
Check 'real SQL login with Key Vault secret (managed-identity token -> Key Vault -> SQL auth)' {
  $cfg = (Get-Content C:\inetpub\loyalty\appsettings.Production.json -Raw | ConvertFrom-Json).Loyalty
  $tok = (Invoke-RestMethod -Headers @{Metadata='true'} "http://169.254.169.254/metadata/identity/oauth2/token?api-version=2018-02-01&client_id=$($cfg.ManagedIdentityClientId)&resource=https://vault.azure.net").access_token
  $vault = $cfg.KeyVaultName
  $pw = (Invoke-RestMethod -Headers @{Authorization="Bearer $tok"} "https://$vault.vault.azure.net/secrets/loyalty-sql-app-password?api-version=7.4").value
  $cs = "Server=$($cfg.SqlHost);Database=LoyaltyDb;User ID=$($cfg.SqlUser);Password=$pw;Encrypt=True;TrustServerCertificate=True"
  $c = New-Object System.Data.SqlClient.SqlConnection $cs
  $c.Open(); $cmd = $c.CreateCommand(); $cmd.CommandText = "SELECT SUSER_NAME()"; $who = $cmd.ExecuteScalar(); $c.Close()
  if ($who -ne $cfg.SqlUser) { throw "logged in as '$who'" }
}
$cust = "smoke-$([guid]::NewGuid().ToString('N').Substring(0,8))"
Check 'web identity cannot read the WMS vault or write to its own vault (least privilege)' {
  $cfg = (Get-Content C:\inetpub\loyalty\appsettings.Production.json -Raw | ConvertFrom-Json).Loyalty
  $h = @{ Authorization = "Bearer $((Invoke-RestMethod -Headers @{Metadata='true'} "http://169.254.169.254/metadata/identity/oauth2/token?api-version=2018-02-01&client_id=$($cfg.ManagedIdentityClientId)&resource=https://vault.azure.net").access_token)" }
  foreach ($probe in @(@{ M = 'Get'; N = 'wms-db-app-password'; V = ($cfg.KeyVaultName -replace 'lykv$', 'wmskv') }, @{ M = 'Put'; N = 'loyalty-smoke-denied-probe'; V = $cfg.KeyVaultName })) {
    $code = 0
    try { Invoke-RestMethod -Method $probe.M -Headers $h -Uri "https://$($probe.V).vault.azure.net/secrets/$($probe.N)?api-version=7.4" -ContentType 'application/json' -Body $(if ($probe.M -eq 'Put') { '{"value":"x"}' }) | Out-Null; $code = 200 }
    catch { $code = [int]$_.Exception.Response.StatusCode }
    if ($code -ne 403) { throw "$($probe.M) $($probe.N) returned $code, expected 403" }
  }
}
Check 'order event earns points (twice, idempotent)' {
  $body = @{ customerId = $cust; orderId = 'smoke-1'; total = 42.9 } | ConvertTo-Json
  $a = Invoke-RestMethod http://localhost/api/events/orders -Method Post -ContentType 'application/json' -Body $body
  $b = Invoke-RestMethod http://localhost/api/events/orders -Method Post -ContentType 'application/json' -Body $body
  if (-not $a.applied -or $b.applied) { throw "applied flags wrong: $($a.applied)/$($b.applied)" }
  $p = (Invoke-RestMethod "http://localhost/api/loyalty/$cust").points
  if ($p -ne 42) { throw "expected 42 points, got $p" }
}
Check 'portal page served' { if ((Invoke-WebRequest http://localhost/ -UseBasicParsing).StatusCode -ne 200) { throw 'not 200' } }
if ($fail.Count) { Write-Output "Smoke test FAILED: $($fail -join ', ')"; exit 1 }
Write-Output 'Loyalty smoke test passed.'
