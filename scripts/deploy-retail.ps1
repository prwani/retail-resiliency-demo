[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateSet('public', 'private')][string]$NetworkMode,
    [Parameter(Mandatory)][ValidateSet('infrastructure', 'release')][string]$Stage,
    [Parameter(Mandatory)][string]$ConfigurationFile,
    [Parameter(Mandatory)][string]$ReleaseManifest,
    [Parameter(Mandatory)][string]$BackendResourceGroup,
    [Parameter(Mandatory)][string]$BackendStorageAccount,
    [Parameter(Mandatory)][string]$BackendContainer,
    [Parameter(Mandatory)][string]$BackendKey,
    [string]$FunctionsPackage,
    [string]$PlanFile,
    [switch]$Apply,
    [string]$ApprovedPlanSha256
)

$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$infra = Join-Path $root 'infra'
$planDocument = Join-Path $root '.azure\deployment-plan.md'
if (-not (Test-Path -LiteralPath $planDocument -PathType Leaf)) {
    throw 'The reviewed .azure\deployment-plan.md is required.'
}
$approval = Get-Content -LiteralPath $planDocument -Raw
if ($approval -notmatch '(?im)^Validation scope:\s*retail-infrastructure\s*$') {
    throw 'A different validation scope (such as state bootstrap) cannot authorize the retail plan/apply.'
}
if ($Apply) {
    if ($approval -notmatch '(?im)^(?:>\s*)?(?:\*\*)?Status:(?:\*\*)?\s*Validated\s*$' -or
        $approval -notmatch '(?im)^\*?\*?Validated by:.*azure-validate') {
        throw 'Apply requires actual azure-validate proof and an exactly Validated deployment plan.'
    }
    if ($ApprovedPlanSha256 -notmatch '^[a-f0-9]{64}$') {
        throw 'Apply requires the SHA256 of the separately reviewed saved Terraform plan.'
    }
} elseif ($approval -notmatch '(?im)^(?:>\s*)?(?:\*\*)?Status:(?:\*\*)?\s*(Ready for Validation|Validated)\s*$') {
    throw 'Finish the approved preparation plan and set Ready for Validation before a live Terraform plan.'
}

$config = Get-Content -LiteralPath $ConfigurationFile -Raw | ConvertFrom-Json
if ($config.network_mode -ne $NetworkMode -or $config.subscription_id -ne $env:HUB_SUBSCRIPTION_ID) {
    throw 'Configuration must match the explicitly selected network mode and subscription.'
}
if ($config.location -and $config.location -ne 'swedencentral') {
    throw 'Sweden Central is selected. Changing region requires a new reviewed plan.'
}
& (Join-Path $PSScriptRoot 'prepare-deployment.ps1') -Stage $Stage -NetworkMode $NetworkMode `
    -ConfigurationFile $ConfigurationFile -ReleaseManifest $ReleaseManifest -FunctionsPackage $FunctionsPackage
if ($LASTEXITCODE -ne 0) { throw 'Preparation failed; no live plan or apply attempted.' }

if (-not $PlanFile) { $PlanFile = Join-Path $root ".local\release\$NetworkMode-$Stage.tfplan" }
$PlanFile = [IO.Path]::GetFullPath($PlanFile)
$configurationPath = (Resolve-Path -LiteralPath $ConfigurationFile).Path
$subscription = $env:HUB_SUBSCRIPTION_ID
$context = az account show --subscription $subscription --query '{id:id,tenantId:tenantId,state:state}' -o json --only-show-errors | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or $context.id -ne $subscription -or $context.tenantId -ne $config.tenant_id -or $context.state -ne 'Enabled') {
    throw 'The authenticated subscription/tenant does not match the reviewed target.'
}

function Invoke-Terraform([string[]]$Arguments) {
    & terraform "-chdir=$infra" @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Terraform failed: $($Arguments[0])" }
}

function ConvertTo-NormalizedValue($Value) {
    if ($Value -is [PSCustomObject]) {
        $result = [ordered]@{}
        foreach ($property in ($Value.PSObject.Properties | Sort-Object Name)) {
            $result[$property.Name] = ConvertTo-NormalizedValue $property.Value
        }
        return $result
    }
    if ($Value -is [array]) {
        $result = [Collections.Generic.List[object]]::new()
        foreach ($item in $Value) { $result.Add((ConvertTo-NormalizedValue $item)) }
        return ,$result.ToArray()
    }
    return $Value
}

$previousSubscription, $previousTenant = $env:ARM_SUBSCRIPTION_ID, $env:ARM_TENANT_ID
try {
    $env:ARM_SUBSCRIPTION_ID = $subscription
    $env:ARM_TENANT_ID = $config.tenant_id
    Invoke-Terraform -Arguments @('init', '-input=false', '-no-color',
        "-backend-config=subscription_id=$subscription", "-backend-config=tenant_id=$($config.tenant_id)",
        "-backend-config=resource_group_name=$BackendResourceGroup",
        "-backend-config=storage_account_name=$BackendStorageAccount",
        "-backend-config=container_name=$BackendContainer", "-backend-config=key=$BackendKey",
        '-backend-config=use_azuread_auth=true')
    Invoke-Terraform -Arguments @('validate', '-no-color')
    if (-not $Apply) {
        [IO.Directory]::CreateDirectory((Split-Path $PlanFile -Parent)) | Out-Null
        Invoke-Terraform -Arguments @('plan', '-input=false', '-no-color', "-var-file=$configurationPath",
            "-var=network_mode=$NetworkMode", "-out=$PlanFile")
    } elseif (-not (Test-Path -LiteralPath $PlanFile -PathType Leaf)) {
        throw 'Apply never creates a replacement plan. Supply the reviewed saved plan.'
    }
    $checksum = (Get-FileHash -LiteralPath $PlanFile -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($Apply -and $checksum -ne $ApprovedPlanSha256) { throw 'Saved plan hash changed; review again.' }
    $saved = & terraform "-chdir=$infra" show -json $PlanFile | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0) { throw 'Cannot inspect the saved plan.' }
    if ($saved.variables.subscription_id.value -ne $subscription -or $saved.variables.network_mode.value -ne $NetworkMode -or
        $saved.variables.tenant_id.value -ne $config.tenant_id -or $saved.variables.name.value -ne $config.name) {
        throw 'Saved plan does not match the selected subscription/tenant/mode/resource prefix.'
    }
    foreach ($property in $config.PSObject.Properties) {
        $expected = ConvertTo-Json -Depth 100 -Compress -InputObject (ConvertTo-NormalizedValue $property.Value)
        $actual = ConvertTo-Json -Depth 100 -Compress -InputObject (ConvertTo-NormalizedValue $saved.variables.($property.Name).value)
        if ($expected -cne $actual) { throw "Saved plan differs from reviewed configuration: $($property.Name)" }
    }
    foreach ($flag in @('configure_secret_bindings', 'provision_application_containers',
                         'enable_application_runtime', 'enable_fulfillment', 'support_enabled')) {
        if ([bool]$saved.variables.$flag.value -ne [bool]$config.$flag) {
            throw "Saved plan has a different release flag: $flag"
        }
    }
    if (@($saved.resource_changes | Where-Object { 'delete' -in $_.change.actions }).Count -gt 0) {
        throw 'Deletion/replacement is not authorized by this public test workflow. Obtain separate destructive-action approval.'
    }
    if ($Apply) {
        Invoke-Terraform -Arguments @('apply', '-input=false', '-no-color', $PlanFile)
        Write-Output 'Saved plan applied. This is not application/business acceptance; run the next staged release and actual probes.'
    } else {
        Write-Output "Saved $Stage/$NetworkMode plan SHA256: $checksum"
        Write-Output 'No apply performed. Review the exact saved plan, cost, permissions and policy before passing -Apply -ApprovedPlanSha256.'
    }
} finally {
    $env:ARM_SUBSCRIPTION_ID, $env:ARM_TENANT_ID = $previousSubscription, $previousTenant
}
