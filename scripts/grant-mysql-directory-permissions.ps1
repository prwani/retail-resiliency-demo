<#
.SYNOPSIS
  Grants ONLY User.Read.All, GroupMember.Read.All and Application.Read.All (Microsoft Graph
  application roles) to the MySQL directory-lookup managed identity. Idempotent.

.DESCRIPTION
  Must be run by a Privileged Role Administrator / Global Administrator (tenant admin consent).
  It is NOT run by the deployment automation. Nothing else is granted.

  Identity : retail-mysql-directory (rg retail-shared-identity-rg, sub <WORKLOAD_SUBSCRIPTION_ID>; shared by Bicep and Terraform)
  Principal: <PRINCIPAL_ID> (MYSQL_DIRECTORY_PRINCIPAL_ID)
  Tenant   : <TENANT_ID>

  Defaults match the current Bicep environment; override for other environments.
#>
[CmdletBinding()]
param(
  [string]$PrincipalId = $env:MYSQL_DIRECTORY_PRINCIPAL_ID,
  [string]$TenantId = $env:AZURE_TENANT_ID
)
$ErrorActionPreference = 'Stop'
$graphAppId = '00000003-0000-0000-c000-000000000000'
$roles = 'User.Read.All', 'GroupMember.Read.All', 'Application.Read.All'

$account = az account show -o json | ConvertFrom-Json
if ($account.tenantId -ne $TenantId) { throw "Signed in to tenant $($account.tenantId); expected $TenantId. Run: az login --tenant $TenantId" }

$graph = az rest --method GET --url "https://graph.microsoft.com/v1.0/servicePrincipals?`$filter=appId eq '$graphAppId'" -o json | ConvertFrom-Json
$graphSp = $graph.value[0]
$assigned = (az rest --method GET --url "https://graph.microsoft.com/v1.0/servicePrincipals/$PrincipalId/appRoleAssignments" -o json | ConvertFrom-Json).value

foreach ($name in $roles) {
  $role = $graphSp.appRoles | Where-Object { $_.value -eq $name -and $_.allowedMemberTypes -contains 'Application' }
  if (-not $role) { throw "Graph app role $name not found" }
  if ($assigned | Where-Object { $_.appRoleId -eq $role.id -and $_.resourceId -eq $graphSp.id }) { Write-Host "present  $name"; continue }
  $body = @{ principalId = $PrincipalId; resourceId = $graphSp.id; appRoleId = $role.id } | ConvertTo-Json -Compress
  $file = New-TemporaryFile
  try {
    Set-Content -Path $file -Value $body -NoNewline
    az rest --method POST --url "https://graph.microsoft.com/v1.0/servicePrincipals/$PrincipalId/appRoleAssignments" --headers 'Content-Type=application/json' --body "@$file" -o none
  } finally { Remove-Item $file -Force }
  Write-Host "granted  $name"
}

# Read-back verification: exactly the three roles, nothing else on Graph.
$after = (az rest --method GET --url "https://graph.microsoft.com/v1.0/servicePrincipals/$PrincipalId/appRoleAssignments" -o json | ConvertFrom-Json).value
$names = $after | Where-Object { $_.resourceId -eq $graphSp.id } | ForEach-Object {
  $id = $_.appRoleId; ($graphSp.appRoles | Where-Object { $_.id -eq $id }).value
}
$missing = $roles | Where-Object { $_ -notin $names }
$extra = $names | Where-Object { $_ -notin $roles }
if ($missing) { throw "Missing roles: $($missing -join ', ')" }
if ($extra) { Write-Warning "Additional Graph roles present (not granted by this script): $($extra -join ', ')" }
Write-Host "VERIFIED: $PrincipalId holds $($roles -join ', ')"
