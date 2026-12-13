// Approval gates: Bicep equivalent of Terraform preconditions/variable validations. Failures are collected\r
// and passed to gate-check.bicep, whose parameter allows zero entries, so a violated gate fails the deployment.
targetScope = 'subscription'

import { isResourcePrefix, isSha256Hex, isImageDigest, isGuidLike, isSecretName, isInternalHttpsOrigin, isApprovedPublicCidr, isCidr24OrNarrower } from '../lib/validation.bicep'

param subscription_id string
param name string
param network_mode string
param provision_mysql_history bool
param mysql_directory_identity_id string
param enable_application_runtime bool
param enable_fulfillment bool
param functions_package_sha256 string
param provision_application_containers bool
param configure_secret_bindings bool
param image_digests object
param allowed_public_cidrs array
param aks_api_allowed_cidrs array
param support_enabled bool
param foundry object
param location string
param provision_foundry_infrastructure bool
param foundry_infrastructure object
param internal_ca_certificate string
param api_scope string
param api_auth_client_id string
param customer_jwt_audience string
#disable-next-line secure-secrets-in-params
param customer_oidc_secret_name string
param catalog_order_base_url string
param vm_workloads object = {}

var imageRoles = ['web', 'orders', 'profile', 'payment', 'history']
var isPrivate = network_mode == 'private'
var imagesReady = length(filter(imageRoles, r => contains(image_digests, r))) == length(imageRoles)
var foundryOk = (foundry.?preview_accepted ?? false) && (foundry.?builtins_disabled ?? false) && (foundry.?retention_approved ?? false) && startsWith(foundry.?project_endpoint ?? '', 'https://') && length(filter([foundry.?agent_name ?? '', foundry.?agent_version ?? '', foundry.?model_deployment ?? '', foundry.?model_name ?? '', foundry.?model_version ?? '', foundry.?model_sku ?? ''], x => empty(x))) == 0

var gateResults = [
  { name: 'vm_workloads_require_private_mode', ok: !((vm_workloads.?loyalty ?? false) || (vm_workloads.?wms ?? false)) || isPrivate, message: 'VM tiers (loyalty/wms) are supported in private mode only.' }
  { name: 'wms_requires_ssh_public_key', ok: !(vm_workloads.?wms ?? false) || startsWith(vm_workloads.?ssh_public_key ?? '', 'ssh-'), message: 'vm_workloads.wms requires vm_workloads.ssh_public_key (a PUBLIC key; never a private key).' }
  { name: 'only_intended_subscription_is_in_scope', ok: subscription().subscriptionId == subscription_id, message: 'The deployment must target the user-designated subscription_id. This is not deployment approval.' }
  { name: 'name_is_valid_resource_prefix', ok: isResourcePrefix(name), message: 'name must be 6-14 lowercase alphanumeric characters starting with a letter.' }
  { name: 'mysql_requires_directory_identity_or_is_deferred', ok: !provision_mysql_history || !empty(mysql_directory_identity_id), message: 'MySQL requires a directory identity with approved permissions; otherwise set provision_mysql_history=false.' }
  { name: 'runtime_requires_images_and_secret_bindings', ok: !enable_application_runtime || (provision_application_containers && configure_secret_bindings), message: 'Runtime enablement requires reviewed images and configured secret bindings.' }
  { name: 'fulfillment_requires_runtime_and_functions_package_hash', ok: !enable_fulfillment || (enable_application_runtime && !empty(functions_package_sha256)), message: 'Fulfillment requires enabled application APIs and the reviewed published Functions package hash.' }
  { name: 'functions_package_sha256_is_valid', ok: empty(functions_package_sha256) || isSha256Hex(functions_package_sha256), message: 'functions_package_sha256 must be a lowercase SHA256 when supplied.' }
  { name: 'containers_require_secret_bindings', ok: !provision_application_containers || configure_secret_bindings, message: 'Application release requires the customer OIDC and mock-payment secrets to exist and secret-scoped identity bindings to be enabled.' }
  { name: 'containers_require_reviewed_image_digests', ok: !provision_application_containers || imagesReady, message: 'Container release requires reviewed web/history/orders/profile/payment image digests already pushed to ACR.' }
  { name: 'image_digests_are_valid', ok: length(filter(items(image_digests), i => !isImageDigest(string(i.value)))) == 0, message: 'Every image digest must be a reviewed sha256:<64 hex> value.' }
  { name: 'public_mode_requires_cidr_allowlists', ok: isPrivate || (length(allowed_public_cidrs) > 0 && length(aks_api_allowed_cidrs) > 0), message: 'Public mode requires explicit runtime/operator egress and AKS API CIDR allowlists.' }
  { name: 'allowed_public_cidrs_are_approved', ok: length(filter(allowed_public_cidrs, c => !isApprovedPublicCidr(c))) == 0, message: 'allowed_public_cidrs must be public IPv4 CIDRs /24 or narrower; unrestricted/private ranges are forbidden.' }
  { name: 'aks_api_allowed_cidrs_are_narrow', ok: length(filter(aks_api_allowed_cidrs, c => !isCidr24OrNarrower(c))) == 0, message: 'aks_api_allowed_cidrs must be IPv4 CIDRs /24 or narrower.' }
  { name: 'support_requires_public_mode_and_approved_foundry_agent', ok: !support_enabled || (!isPrivate && foundryOk), message: 'Private mode MUST disable support. Public support needs an approved existing prompt/Copilot preview agent, exact model/version/SKU, disabled built-ins and approved retention.' }
  { name: 'foundry_infrastructure_requires_acceptance', ok: !provision_foundry_infrastructure || (foundry_infrastructure.?preparation_accepted ?? false), message: 'Enabled Foundry infrastructure requires explicit acceptance of the preview/basic managed-state design (foundry_infrastructure.preparation_accepted).' }
  { name: 'foundry_infrastructure_is_private_sweden_central', ok: !provision_foundry_infrastructure || (isPrivate && location == 'swedencentral'), message: 'This Foundry infrastructure stage supports private mode in Sweden Central only.' }
  { name: 'foundry_model_sku_is_consumption', ok: contains(['Standard', 'DataZoneStandard', 'GlobalStandard'], foundry_infrastructure.?model_sku ?? 'Standard'), message: 'Use an explicitly approved consumption deployment SKU; provisioned/batch capacity is outside this scope.' }
  { name: 'foundry_model_capacity_is_1_to_10', ok: (foundry_infrastructure.?model_capacity ?? 10) >= 1 && (foundry_infrastructure.?model_capacity ?? 10) <= 10, message: 'Initial GPT-5.1 capacity must be an integer between 1 and 10 (1,000-10,000 TPM).' }
  { name: 'internal_ca_certificate_is_public_pem', ok: empty(internal_ca_certificate) || (contains(internal_ca_certificate, '-----BEGIN CERTIFICATE-----') && !contains(internal_ca_certificate, 'PRIVATE KEY')), message: 'Use a public PEM certificate, never TLS private key material.' }
  { name: 'api_scope_is_default_scope', ok: empty(api_scope) || endsWith(api_scope, '/.default'), message: 'api_scope must end with /.default for managed-identity calls.' }
  { name: 'api_auth_client_id_is_guid', ok: isGuidLike(api_auth_client_id), message: 'api_auth_client_id must be the existing internal API application client ID.' }
  { name: 'customer_jwt_audience_is_guid', ok: isGuidLike(customer_jwt_audience), message: 'customer_jwt_audience must be the existing OIDC application client ID.' }
  { name: 'customer_oidc_secret_name_is_valid', ok: isSecretName(customer_oidc_secret_name) && customer_oidc_secret_name != 'mock-merchant-signing-key', message: 'Use a separate valid Key Vault secret name, not the payment signing secret.' }
  { name: 'catalog_order_base_url_is_internal_https_origin', ok: isInternalHttpsOrigin(catalog_order_base_url), message: 'catalog_order_base_url must be an exact lowercase internal HTTPS DNS origin without port, path, query or credentials.' }
]

module check 'gate-check.bicep' = {
  name: '${name}-gate-check'
  params: {
    failedGateCount: length(filter(gateResults, g => !g.ok))
    failedGates: join(map(filter(gateResults, g => !g.ok), g => '${g.name}: ${g.message}'), '; ')
  }
}







