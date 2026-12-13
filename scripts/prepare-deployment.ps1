[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [ValidateSet('public', 'private')]
    [string]$NetworkMode,
    [Parameter(Mandatory)]
    [string]$ConfigurationFile,
    [Parameter(Mandatory)]
    [string]$ReleaseManifest,
    [ValidateSet('infrastructure', 'release', 'acceptance')]
    [string]$Stage = 'release',
    [string]$FunctionsPackage,
    [switch]$Deploy
)

$ErrorActionPreference = 'Stop'
if ($Deploy) {
    throw 'This is a validation-only command, never an apply, upload or rollout. Deployment requires a separately reviewed plan and execution step.'
}

foreach ($file in @($ConfigurationFile, $ReleaseManifest)) {
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { throw "Missing prerequisite file: $file" }
}
$config = Get-Content -LiteralPath $ConfigurationFile -Raw | ConvertFrom-Json
$release = Get-Content -LiteralPath $ReleaseManifest -Raw | ConvertFrom-Json
if ($config.subscription_id -ne $env:HUB_SUBSCRIPTION_ID) {
    throw 'Only the user-designated subscription (HUB_SUBSCRIPTION_ID) is in scope. Its designation is not deployment authorization.'
}
if ($config.network_mode -ne $NetworkMode) { throw 'NetworkMode must match the Terraform JSON configuration.' }
$text = Get-Content -LiteralPath $ConfigurationFile -Raw
if ($text -match 'REPLACE|00000000-0000-0000-0000-000000000000|203\.0\.113\.|198\.51\.100\.|192\.0\.2\.') {
    throw 'Example placeholders/documentation addresses are not deployable inputs.'
}

$required = @(
    'architecture_approved', 'resource_list_approved', 'budget_reapproved',
    'customer_identity_approved', 'entra_api_registration_ready',
    'security_scan_passed'
)
if ($config.provision_mysql_history -ne $false) { $required += 'mysql_directory_permissions_verified' }
if ($Stage -ne 'infrastructure') {
    $required += @(
        'customer_oidc_secret_ready', 'database_principals_granted', 'synthetic_schemas_initialized',
        'mock_signing_key_provisioned', 'runtime_native_dependencies_verified',
        'digests_verified_in_registry', 'functions_package_verified',
        'aks_internal_ingress_dns_tls_verified', 'runtime_egress_allowlist_verified'
    )
}
if ($Stage -eq 'acceptance') {
    $required += @('easyauth_probe_passed', 'purchase_fulfillment_probe_passed')
}
if ($NetworkMode -eq 'private') {
    $required += 'private_runner_reachable'
    if ($Stage -ne 'infrastructure') {
        $required += @('private_dns_verified', 'frontdoor_private_connection_approved')
    }
    if ($config.support_enabled -eq $true) {
        throw 'Private Copilot-harness isolation is unverified; support_enabled must be false.'
    }
}
foreach ($gate in $required) {
    if ($release.$gate -isnot [bool] -or $release.$gate -ne $true) { throw "Unmet release gate: $gate" }
}
if ($release.network_mode -ne $NetworkMode) { throw 'Release evidence belongs to a different network mode.' }
if (-not $release.evidence_reference) { throw 'Supply a reviewable release-evidence reference; booleans alone are not evidence.' }
if ($Stage -eq 'infrastructure') {
    foreach ($flag in @('configure_secret_bindings', 'provision_application_containers',
                         'enable_application_runtime', 'enable_fulfillment', 'support_enabled')) {
        if ($config.$flag -eq $true) { throw "Infrastructure-only stage must not enable $flag." }
    }
} else {
    if ($release.functions_package_sha256 -notmatch '^[a-f0-9]{64}$') {
        throw 'A reviewed Functions artifact SHA256 is required.'
    }
    if (-not $FunctionsPackage -or -not (Test-Path -LiteralPath $FunctionsPackage -PathType Leaf)) {
        throw 'Supply the actual reviewed FunctionsPackage ZIP, not an attestation alone.'
    }
    if ((Get-FileHash -LiteralPath $FunctionsPackage -Algorithm SHA256).Hash.ToLowerInvariant() -ne $release.functions_package_sha256) {
        throw 'Functions package bytes do not match the reviewed release hash.'
    }
    if ($config.functions_package_sha256 -ne $release.functions_package_sha256) {
        throw 'Terraform configuration must identify the same reviewed Functions package.'
    }
    foreach ($role in @('web', 'history', 'orders', 'profile', 'payment')) {
        if ($config.image_digests.$role -notmatch '^sha256:[a-f0-9]{64}$') { throw "Missing immutable $role image digest." }
    }
    if ($config.configure_secret_bindings -ne $true -or $config.provision_application_containers -ne $true) {
        throw 'Application release requires isolated secret bindings and reviewed container configuration.'
    }
    if ($Stage -eq 'acceptance' -and ($config.enable_application_runtime -ne $true -or $config.enable_fulfillment -ne $true)) {
        throw 'Business acceptance requires both application and fulfillment runtimes to be enabled.'
    }
}
if ($NetworkMode -eq 'public' -and (-not $config.allowed_public_cidrs -or -not $config.aks_api_allowed_cidrs)) {
    throw 'Public deployment requires approved runtime/operator egress CIDRs.'
}
foreach ($key in @('subscription_id', 'tenant_id', 'database_admin_object_id', 'api_auth_client_id', 'customer_jwt_audience')) {
    $parsed = [guid]::Empty
    if (-not [guid]::TryParse($config.$key, [ref]$parsed) -or $parsed -eq [guid]::Empty) {
        throw "Explicit non-placeholder identity required: $key"
    }
}
$requiredConfiguration = @('database_admin_name', 'api_audience', 'customer_jwt_audience', 'catalog_order_base_url')
if ($config.provision_mysql_history -ne $false) { $requiredConfiguration += 'mysql_directory_identity_id' }
foreach ($key in $requiredConfiguration) {
    if (-not $config.$key) { throw "Missing application/identity configuration: $key" }
}
if ($config.catalog_order_base_url -notmatch '^https://[^/]+') { throw 'Orders ingress must use HTTPS.' }
if (-not $config.aks_admin_group_object_ids) { throw 'Existing AKS administrator group IDs are required.' }
& (Join-Path $PSScriptRoot 'validate-infra.ps1') -RequireSecurityScan
if ($LASTEXITCODE -ne 0) { throw 'Local validation failed.' }
Write-Output "$Stage evidence accepted. This command has not deployed or proved live recovery."
Write-Output 'Next: obtain separate risk-acknowledged Azure deployment approval, configure an existing Entra-authenticated remote backend, and review an authenticated plan with the exact tenant/subscription scope.'
