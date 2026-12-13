#requires -Version 7
<#
.SYNOPSIS
Bicep counterpart of deploy-retail.ps1. Default action is a read-only `az deployment sub what-if`.
`-Apply` (a billable create) additionally requires the reviewed what-if hash and rejects deletions.

.PARAMETER ParametersFile
A .bicepparam file (copy of public/private.bicepparam.example).
.PARAMETER SubscriptionId
The one subscription this deployment may target; it must equal subscription_id in the parameter file and the active az account.
.PARAMETER ApiAudience
Optional appId of the API app registration; fails fast unless it issues v2 access tokens.
.PARAMETER Apply
Create the deployment. Requires -ApprovedPlanSha256 matching the hash printed by the last what-if run.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$ParametersFile,
    [Parameter(Mandatory)][string]$SubscriptionId,
    [string]$Location = 'swedencentral',
    [switch]$Apply,
    [string]$ApprovedPlanSha256,
    [string]$ApiAudience
)
$ErrorActionPreference = 'Stop'
$intended = $SubscriptionId
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$template = Join-Path $root 'infra-bicep\main.bicep'
if ($Location -ne 'swedencentral') { throw 'Location must be swedencentral.' }

$account = az account show -o json | ConvertFrom-Json
if ($account.id -ne $intended) { throw "Azure CLI targets $($account.id); run 'az account set --subscription $intended' (device login if needed)." }

if ($ApiAudience) {
    $ver = az ad app list --filter "appId eq '$ApiAudience'" --query '[0].api.requestedAccessTokenVersion' -o tsv
    if ($ver -ne '2') { throw 'API app registration must set api.requestedAccessTokenVersion=2 (see scripts\lab-api-registration.json); orders expects the v2 issuer.' }
}

$plan = Join-Path $root '.azure\deployment-plan.md'
if (-not (Test-Path $plan)) { throw 'Missing .azure\deployment-plan.md.' }
$planText = Get-Content $plan -Raw
if ($planText -notmatch 'Validation scope:\s*retail-infrastructure') { throw 'Plan must state "Validation scope: retail-infrastructure".' }
if ($planText -notmatch 'Status:\s*(Ready for Validation|Validated)') { throw 'Plan Status must be Ready for Validation or Validated.' }

$deployName = 'retail-bicep'
$common = @('--name', $deployName, '--location', $Location, '--template-file', $template, '--parameters', $ParametersFile)
$whatIf = az deployment sub what-if @common --no-pretty-print -o json | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { throw 'what-if failed.' }
$changes = @($whatIf.changes | ForEach-Object { '{0} {1}' -f $_.changeType, $_.resourceId } | Sort-Object)
$hash = (Get-FileHash -InputStream ([IO.MemoryStream]::new([Text.Encoding]::UTF8.GetBytes(($changes -join "`n") + (Get-FileHash $ParametersFile -Algorithm SHA256).Hash + (Get-FileHash $template -Algorithm SHA256).Hash))) -Algorithm SHA256).Hash.ToLowerInvariant()
$changes | ForEach-Object { Write-Host $_ }
Write-Host "Reviewed plan SHA256: $hash"

if (-not $Apply) { Write-Host 'what-if only; nothing deployed.'; return }
if ($planText -notmatch 'Status:\s*Validated') { throw '-Apply requires plan Status: Validated.' }
if ($ApprovedPlanSha256 -ne $hash) { throw 'ApprovedPlanSha256 does not match the reviewed what-if.' }
if ($changes | Where-Object { $_ -like 'Delete *' }) { throw 'Deletions are not permitted.' }
az deployment sub create @common | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Deployment failed.' }
