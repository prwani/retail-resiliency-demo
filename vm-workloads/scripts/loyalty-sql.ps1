# Loyalty SQL VM bootstrap (Run Command, runs as SYSTEM). The SQL Server marketplace image is already installed.
# Creates LoyaltyDb from the sample schema and a least-privilege SQL login/user for the API.
# Authentication is SQL auth, not Entra: Entra auth on SQL Server VMs needs tenant-wide Microsoft Graph permissions
# (or Directory Readers), which this deployment does not allow. The generated password goes straight to Key Vault
# (written with the loyalty managed identity) and is never stored in the repo, the template or the Run Command parameters.
# Fails loudly (non-zero exit) and verifies a real SQL-auth login, so a half-configured tier is never reported healthy.
param(
  [string]$SchemaB64,
  [string]$VaultName,
  [string]$ClientId,
  [string]$WebCidr = '10.40.13.0/27'
)
$ErrorActionPreference = 'Stop'
$login = 'loyalty_app'
$secretName = 'loyalty-sql-app-password'

function Invoke-Sql([string[]]$SqlArgs) {
  $out = & sqlcmd -S localhost -E -b -I @SqlArgs 2>&1
  if ($LASTEXITCODE -ne 0) { throw "sqlcmd failed ($LASTEXITCODE): $out" }
  $out
}
function Wait-Sql {
  for ($i = 0; $i -lt 30; $i++) {
    & sqlcmd -S localhost -E -b -Q 'SELECT 1' *> $null
    if ($LASTEXITCODE -eq 0) { return }
    Start-Sleep 10
  }
  throw 'SQL Server did not accept connections within 5 minutes.'
}
function Get-KvToken {
  (Invoke-RestMethod -Headers @{ Metadata = 'true' } -Uri "http://169.254.169.254/metadata/identity/oauth2/token?api-version=2018-02-01&resource=https%3A%2F%2Fvault.azure.net&client_id=$ClientId").access_token
}

Wait-Sql

# Mixed mode (SQL + Windows auth) is needed for the app login; changing it requires a service restart.
$instKey = (Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Microsoft SQL Server\Instance Names\SQL').MSSQLSERVER
$regPath = "HKLM:\SOFTWARE\Microsoft\Microsoft SQL Server\$instKey\MSSQLServer"
if ((Get-ItemProperty $regPath).LoginMode -ne 2) {
  Set-ItemProperty $regPath -Name LoginMode -Value 2
  Restart-Service MSSQLSERVER -Force
  Wait-Sql
}

# The image's Windows firewall blocks 1433 by default; allow only the loyalty web subnet (the NSG enforces the same).
if (-not (Get-NetFirewallRule -DisplayName 'loyalty-sql-from-web' -ErrorAction SilentlyContinue)) {
  New-NetFirewallRule -DisplayName 'loyalty-sql-from-web' -Direction Inbound -Protocol TCP -LocalPort 1433 -RemoteAddress $WebCidr -Action Allow | Out-Null
}

# The marketplace image without sysadmin for NT AUTHORITY\SYSTEM (Run Command identity). Grant it locally through
# single-user-mode recovery (no network, no Entra/Graph): only done when the check below shows SYSTEM is not sysadmin.
$isSa = (& sqlcmd -S localhost -E -h -1 -W -Q "SET NOCOUNT ON; SELECT IS_SRVROLEMEMBER('sysadmin')" 2>&1 | Select-Object -First 1).ToString().Trim()
if ($isSa -ne '1') {
  Stop-Service MSSQLSERVER -Force
  & net start MSSQLSERVER /m"SQLCMD" | Out-Null
  & sqlcmd -S localhost -E -b -Q "IF SUSER_ID(N'NT AUTHORITY\SYSTEM') IS NULL CREATE LOGIN [NT AUTHORITY\SYSTEM] FROM WINDOWS; ALTER SERVER ROLE sysadmin ADD MEMBER [NT AUTHORITY\SYSTEM];"
  $rc = $LASTEXITCODE
  Stop-Service MSSQLSERVER -Force
  Start-Service MSSQLSERVER
  if ($rc -ne 0) { throw "Could not grant sysadmin to NT AUTHORITY\SYSTEM in single-user mode (exit $rc)." }
  Wait-Sql
}

$file = "$env:TEMP\loyalty-schema.sql"
[IO.File]::WriteAllText($file, [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($SchemaB64)))
Invoke-Sql @('-i', $file) | Out-Null

# Reuse the password from Key Vault on re-runs so web VMs keep working; otherwise generate one.
$uri = "https://$VaultName.vault.azure.net/secrets/${secretName}?api-version=7.4"
$hdr = @{ Authorization = "Bearer $(Get-KvToken)" }
$password = $null
try { $password = (Invoke-RestMethod -Headers $hdr -Uri $uri).value }
catch {
  # Only "secret not found" is expected on first run; any other failure (403, network) must stop the bootstrap.
  if ($_.Exception.Response -and [int]$_.Exception.Response.StatusCode -eq 404) { $password = $null }
  elseif ($_.Exception.Response -and [int]$_.Exception.Response.StatusCode -eq 403) { Start-Sleep 30; $hdr = @{ Authorization = "Bearer $(Get-KvToken)" }; try { $password = (Invoke-RestMethod -Headers $hdr -Uri $uri).value } catch { if ([int]$_.Exception.Response.StatusCode -ne 404) { throw "Cannot read secret '$secretName' (RBAC not propagated or condition mismatch): $_" } } }
  else { throw "Cannot read secret '$secretName' from Key Vault '$VaultName': $_" }
}
if (-not $password) {
  $bytes = New-Object byte[] 32
  [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
  $password = 'Lp1!' + ([Convert]::ToBase64String($bytes) -replace '[^A-Za-z0-9]', 'x')
  $stored = $false
  for ($i = 0; $i -lt 12 -and -not $stored; $i++) {
    try {
      Invoke-RestMethod -Method Put -Headers $hdr -Uri $uri -ContentType 'application/json' -Body (@{ value = $password } | ConvertTo-Json) | Out-Null
      $stored = $true
    } catch { Start-Sleep 20; $hdr = @{ Authorization = "Bearer $(Get-KvToken)" } }
  }
  if (-not $stored) { throw "Could not write secret '$secretName' to Key Vault '$VaultName' (RBAC propagation or network?)." }
}

$sql = @"
IF NOT EXISTS (SELECT 1 FROM sys.sql_logins WHERE name = N'$login')
  CREATE LOGIN [$login] WITH PASSWORD = N'$($password.Replace("'", "''"))', CHECK_POLICY = ON, DEFAULT_DATABASE = [LoyaltyDb];
ELSE
  ALTER LOGIN [$login] WITH PASSWORD = N'$($password.Replace("'", "''"))';
USE LoyaltyDb;
IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name = N'$login')
  CREATE USER [$login] FOR LOGIN [$login];
IF IS_ROLEMEMBER('db_datareader', N'$login') = 0 ALTER ROLE db_datareader ADD MEMBER [$login];
IF IS_ROLEMEMBER('db_datawriter', N'$login') = 0 ALTER ROLE db_datawriter ADD MEMBER [$login];
"@
Invoke-Sql @('-Q', $sql) | Out-Null

# Real SQL-auth login (not Windows auth) using the secret read back from Key Vault.
$kvPassword = (Invoke-RestMethod -Headers @{ Authorization = "Bearer $(Get-KvToken)" } -Uri $uri).value
$env:SQLCMDPASSWORD = $kvPassword
$who = & sqlcmd -S localhost -U $login -d LoyaltyDb -h -1 -W -b -Q "SET NOCOUNT ON; SELECT SUSER_NAME() + '|' + CAST(IS_ROLEMEMBER('db_datawriter') AS varchar(1))" 2>&1
Remove-Item Env:\SQLCMDPASSWORD
if ($LASTEXITCODE -ne 0 -or ($who | Select-Object -First 1).ToString().Trim() -ne "$login|1") { throw "Verification failed: SQL login '$login' could not connect with the Key Vault password or lacks db_datawriter. $who" }
Write-Output "LoyaltyDb ready; SQL login '$login' verified with the Key Vault secret '$secretName'."
