# Loyalty web VM bootstrap (Run Command, runs as SYSTEM). Installs IIS + .NET 8 hosting bundle, downloads the reviewed
# release zip from the private package storage account with the VM's managed identity, and configures the site.
# Parameters are non-secret. Safe to re-run: re-run after publishing a new zip to roll the portal/API forward.
param(
  [string]$PackageUrl,
  [string]$SqlHost,
  [string]$ClientId,
  [string]$ServiceBusNamespace,
  [string]$VaultName
)
$ErrorActionPreference = 'Stop'
Install-WindowsFeature Web-Server, Web-Asp-Net45, Web-Mgmt-Tools | Out-Null
if (-not (Test-Path 'C:\Program Files\dotnet\shared\Microsoft.AspNetCore.App\8.*')) {
  $exe = "$env:TEMP\dotnet-hosting.exe"
  Invoke-WebRequest 'https://aka.ms/dotnet/8.0/dotnet-hosting-win.exe' -OutFile $exe
  Start-Process $exe '/quiet /norestart' -Wait
}
$tok = (Invoke-RestMethod -Headers @{Metadata='true'} "http://169.254.169.254/metadata/identity/oauth2/token?api-version=2018-02-01&client_id=$ClientId&resource=https://storage.azure.com/").access_token
$zip = "$env:TEMP\loyalty.zip"
try {
  Invoke-WebRequest $PackageUrl -Headers @{Authorization="Bearer $tok"; 'x-ms-version'='2022-11-02'} -OutFile $zip
} catch {
  throw "Could not download the release package from $PackageUrl (not published yet, or Storage Blob Data Reader/private DNS not ready): $_. Publish the zip and re-run this command."
}
$site = 'C:\inetpub\loyalty'
Import-Module WebAdministration
if (Test-Path IIS:\AppPools\loyalty) { Stop-WebAppPool -Name loyalty }
New-Item $site -ItemType Directory -Force | Out-Null
Expand-Archive $zip $site -Force
# SQL password lives in Key Vault (written by the SQL VM bootstrap). Wait for it, then keep it only in a locked-down settings file.
$kvTok = (Invoke-RestMethod -Headers @{Metadata='true'} "http://169.254.169.254/metadata/identity/oauth2/token?api-version=2018-02-01&client_id=$ClientId&resource=https://vault.azure.net").access_token
$sqlPassword = $null
for ($i = 0; $i -lt 60 -and -not $sqlPassword; $i++) {
  try { $sqlPassword = (Invoke-RestMethod -Headers @{Authorization="Bearer $kvTok"} "https://$VaultName.vault.azure.net/secrets/loyalty-sql-app-password?api-version=7.4").value } catch { Start-Sleep 20 }
}
if (-not $sqlPassword) { throw "Secret loyalty-sql-app-password not available in Key Vault '$VaultName'; the SQL VM bootstrap must succeed first." }
@{ Loyalty = @{ SqlHost = $SqlHost; SqlUser = 'loyalty_app'; KeyVaultName = $VaultName; SqlPassword = $sqlPassword; ManagedIdentityClientId = $ClientId; ServiceBusNamespace = $ServiceBusNamespace } } |
  ConvertTo-Json | Set-Content "$site\appsettings.Production.json"
if (-not (Test-Path IIS:\AppPools\loyalty)) { New-WebAppPool loyalty; Set-ItemProperty IIS:\AppPools\loyalty managedRuntimeVersion '' }
icacls "$site\appsettings.Production.json" /inheritance:r /grant "SYSTEM:(R,W)" "Administrators:(R,W)" "IIS AppPool\loyalty:(R)" | Out-Null
Get-Website 'Default Web Site' -ErrorAction SilentlyContinue | Stop-Website
if (-not (Get-Website loyalty -ErrorAction SilentlyContinue)) { New-Website loyalty -PhysicalPath $site -ApplicationPool loyalty -Port 80 | Out-Null }
Start-WebAppPool loyalty
