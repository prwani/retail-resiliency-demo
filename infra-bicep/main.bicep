// Retail deployment package, Bicep implementation. Parity with ..\infra (Terraform).
// Deploy at subscription scope:
//   az deployment sub what-if|create --location swedencentral --template-file main.bicep --parameters <file>
targetScope = 'subscription'

@description('User-designated intended target only, NOT permission to deploy; the gate also requires the deployment to target this subscription.')
param subscription_id string

@description('Entra tenant for all workload identities.')
param tenant_id string

@description('Globally unique lowercase alphanumeric resource prefix, 6-14 characters.')
@minLength(6)
@maxLength(14)
param name string

param location string = 'swedencentral'

@description('Private retail backends by default; public requires an explicit egress CIDR allowlist.')
@allowed(['private', 'public'])
param network_mode string = 'private'

@description('Public lab messaging: Standard uses Entra authorization without an IP firewall; Premium adds network ACLs. Private mode always uses Premium.')
@allowed(['Standard', 'Premium'])
param public_service_bus_sku string = 'Standard'

@description('Enable web/history only after reviewed images, secrets, database principals/schema and internal TLS are ready.')
param enable_application_runtime bool = false

@description('Start the Functions consumer only after package publication and application readiness.')
param enable_fulfillment bool = false

@description('Reviewed published Functions ZIP SHA256; empty when unset.')
param functions_package_sha256 string = ''

@description('Optional public PEM root certificate for internal orders HTTPS. Never a private key.')
param internal_ca_certificate string = ''

@description('Approved public IPv4 egress ranges for operators AND runtimes (/24 or narrower).')
param allowed_public_cidrs array = []

@description('Existing Entra administrator group object ID.')
param database_admin_object_id string

@description('Display name of the existing Entra database administrators group.')
param database_admin_name string

@description('Existing Entra groups for AKS administration; local accounts are disabled.')
@minLength(1)
param aks_admin_group_object_ids array

@description('Public AKS API administration allowlist. Private API has no public FQDN.')
param aks_api_allowed_cidrs array = []
@minValue(1)
@maxValue(5)
param aks_node_count int = 1

@description('Approved service-to-service Entra application audience.')
param api_audience string

@description('Existing internal API app-registration client ID for bearer-only history EasyAuth.')
param api_auth_client_id string

@description('Explicit internal API token scope (must end with /.default); empty derives <api_audience>/.default.')
param api_scope string = ''

@description('Existing customer OIDC app client ID.')
param customer_jwt_audience string

@description('Operator-provisioned Key Vault secret holding the customer app client secret; never its value.')
#disable-next-line secure-secrets-in-params
param customer_oidc_secret_name string = 'retail-bff-oidc-client-secret'

@description('Entra External ID (customers) tenant ID. Empty keeps workforce-Entra customer sign-in; set it to switch customer sign-in (email+password) to External ID.')
param customer_external_id_tenant_id string = ''

@description('Customer sign-in model. entra keeps EasyAuth/Entra (default); local enables app-native email+password accounts with signed cookie sessions and turns web EasyAuth off.')
@allowed(['entra', 'local'])
param customer_auth_mode string = 'entra'

@description('Key Vault secret (>=32 chars, provisioned by an operator) used to sign local session cookies. Only used when customer_auth_mode is local.')
@minLength(1)
@maxLength(127)
#disable-next-line secure-secrets-in-params
param customer_session_secret_name string = 'retail-session-signing-key'

@description('False for vault bootstrap; enable only after the two named secrets exist.')
param configure_secret_bindings bool = false

@description('Existing UAMI resource ID with approved Graph permissions for MySQL AAD auth. Required when provision_mysql_history is true.')
param mysql_directory_identity_id string = ''

@description('Defer MySQL/history when approved directory permissions are unavailable; never substitute database passwords.')
param provision_mysql_history bool = true

@description('Explicit S0 capacity ceiling in GiB.')
@minValue(1)
@maxValue(250)
param sql_max_size_gb int = 10

@description('Profiles storage capacity in GiB.')
@minValue(32)
@maxValue(1024)
param postgres_storage_gb int = 32

@description('History initial capacity in GiB; autogrow is not a cost cap.')
@minValue(32)
@maxValue(1024)
param mysql_storage_gb int = 32

@description('Planned internal AKS ingress HTTPS URL, e.g. https://orders.retail.internal.')
param catalog_order_base_url string

@description('Reviewed image digests already in ACR, keyed by role (web, orders, profile, payment, history).')
param image_digests object = {}

@description('Leave false during infrastructure preparation.')
param provision_application_containers bool = false

param support_enabled bool = false

@description('Existing approved saved PROMPT agent with microsoft_copilot_preview harness. {} disables.')
param foundry object = {}

@description('Separate approved private Foundry infrastructure stage; never enables support or publishes an agent.')
param provision_foundry_infrastructure bool = false

@description('{ preparation_accepted, model_sku, model_capacity }. Acceptance defaults false; no resources without it.')
param foundry_infrastructure object = {}

@description('Optional new public zone + Front Door hostname: { zone_name, host_name }. {} disables.')
param custom_domain object = {}

param tags object = {}

@description('app-only = application stack only (the current footprint minus Front Door and Service Bus Premium; public mode keeps Standard Service Bus). full = app-only plus Front Door Premium, Service Bus Premium, and the hub platform (Firewall, DNS resolver, Bastion, DDoS, Sentinel). See docs/production-architecture.md.')
@allowed(['app-only', 'full'])
param deployment_mode string = 'app-only'

@description('full mode only: DDoS protection for hub public IPs.')
@allowed(['None', 'IpProtection', 'Network'])
param hub_ddos_mode string = 'IpProtection'

@description('full mode only: Azure Firewall SKU.')
@allowed(['Standard', 'Premium'])
param hub_firewall_tier string = 'Premium'

@description('full mode only: hub address space; must not overlap 10.40.0.0/16 or the DR VNet.')
param hub_vnet_cidr string = '10.42.0.0/22'

param hub_deploy_bastion bool = true
param hub_deploy_dns_resolver bool = true
param hub_enable_sentinel bool = true

@description('full mode only: Defender for Cloud plans to enable at subscription scope, e.g. ["KeyVaults","Arm"]. Empty = none.')
param defender_plans array = []

@description('false = current single-zone configuration (default). true = zone-redundant configuration: 3-zone AKS pool on Standard tier, zone-redundant ACA/App Service/Flex/ACR, Redis HA, PostgreSQL/MySQL General Purpose + zone-redundant HA, Azure SQL vCore zone-redundant, ZRS storage, zonal/spread VMs. Mostly immutable on existing resources; see docs/zonal-resiliency/bicep-zone-redundancy.md.')
param zone_redundancy bool = false

@description('AKS system node VM size (zone-redundant pools need a size available in zones 1-3).')
param aks_node_vm_size string = 'Standard_D2as_v5'

@description('Only with zone_redundancy: make Cosmos zone-redundant. Set false while the subscription AZ migration capability is disabled for the existing account.')
param zone_redundant_cosmos bool = true
@description('Only used when zone_redundancy = true; set false when the subscription has no "P0v3 AZ App Service instances" quota (needs 2).')
param zone_redundant_web_plan bool = true
@description('Optional PostgreSQL primary availability zone (1-3); empty lets Azure choose. Use when a zone lacks capacity for the SKU.')
param postgres_availability_zone string = ''
@description('PostgreSQL Burstable SKU used when zone_redundancy is false; change when B1ms has no capacity in the region.')
param postgres_burstable_sku string = 'Standard_B1ms'
@description('''DR secondary region (all optional, off by default). Keys: enabled (bool), secondary_region, secondary_profile ('paired'|'nonpaired'),
vnet_cidr (default 10.41.0.0/16), cosmos_secondary (bool), sql_secondary (bool, default true), sql_failover_group (bool),
acr_replica (bool), service_bus_secondary (bool, Premium cost), dns_links (bool). See docs/dr/.''')
param dr object = {}

@description('Optional VM tiers for Azure Site Recovery (private mode only, off by default): { loyalty (bool), wms (bool), ssh_public_key (public key, required for wms), zone, loyalty_web_count, wms_image }. See docs/vm-workloads.md.')
param vm_workloads object = {}

@secure()
@description('One-time bootstrap credential for MySQL creation only; MySQL is Entra-only afterwards. Generated per deployment, never needs to be supplied.')
param mysql_bootstrap_password string = 'P${newGuid()}!x'

var isFull = deployment_mode == 'full'

module gates 'modules/gates.bicep' = {
  name: '${name}-gates'
  params: {
    subscription_id: subscription_id
    name: name
    network_mode: network_mode
    provision_mysql_history: provision_mysql_history
    mysql_directory_identity_id: mysql_directory_identity_id
    enable_application_runtime: enable_application_runtime
    enable_fulfillment: enable_fulfillment
    functions_package_sha256: functions_package_sha256
    provision_application_containers: provision_application_containers
    configure_secret_bindings: configure_secret_bindings
    image_digests: image_digests
    allowed_public_cidrs: allowed_public_cidrs
    aks_api_allowed_cidrs: aks_api_allowed_cidrs
    support_enabled: support_enabled
    foundry: foundry
    location: location
    provision_foundry_infrastructure: provision_foundry_infrastructure
    foundry_infrastructure: foundry_infrastructure
    internal_ca_certificate: internal_ca_certificate
    api_scope: api_scope
    api_auth_client_id: api_auth_client_id
    customer_jwt_audience: customer_jwt_audience
    customer_oidc_secret_name: customer_oidc_secret_name
    catalog_order_base_url: catalog_order_base_url
    vm_workloads: vm_workloads
  }
}

resource retailGroup 'Microsoft.Resources/resourceGroups@2024-03-01' = {
  name: '${name}-${network_mode}-rg'
  location: location
  tags: union({ environment: 'lab', workload: 'retail', 'managed-by': 'bicep' }, tags)
  dependsOn: [gates]
}

module workload 'modules/workload.bicep' = {
  name: '${name}-${network_mode}-workload'
  scope: retailGroup
  params: {
    name: name
    location: location
    tenant_id: tenant_id
    network_mode: network_mode
    public_service_bus_sku: public_service_bus_sku
    deploy_edge: isFull
    deploy_service_bus: isFull || (network_mode == 'public' && public_service_bus_sku == 'Standard')
    enable_application_runtime: enable_application_runtime
    enable_fulfillment: enable_fulfillment
    functions_package_sha256: functions_package_sha256
    internal_ca_certificate: internal_ca_certificate
    allowed_public_cidrs: allowed_public_cidrs
    database_admin_object_id: database_admin_object_id
    database_admin_name: database_admin_name
    aks_admin_group_object_ids: aks_admin_group_object_ids
    aks_api_allowed_cidrs: aks_api_allowed_cidrs
    aks_node_count: aks_node_count
    api_audience: api_audience
    api_auth_client_id: api_auth_client_id
    api_scope: api_scope
    customer_jwt_audience: customer_jwt_audience
    customer_oidc_secret_name: customer_oidc_secret_name
    customer_external_id_tenant_id: customer_external_id_tenant_id
    customer_auth_mode: customer_auth_mode
    customer_session_secret_name: customer_session_secret_name
    configure_secret_bindings: configure_secret_bindings
    mysql_directory_identity_id: mysql_directory_identity_id
    provision_mysql_history: provision_mysql_history
    sql_max_size_gb: sql_max_size_gb
    postgres_storage_gb: postgres_storage_gb
    mysql_storage_gb: mysql_storage_gb
    catalog_order_base_url: catalog_order_base_url
    image_digests: image_digests
    provision_application_containers: provision_application_containers
    support_enabled: support_enabled
    foundry: foundry
    provision_foundry_infrastructure: provision_foundry_infrastructure
    foundry_infrastructure: foundry_infrastructure
    custom_domain: custom_domain
    tags: tags
    zone_redundancy: zone_redundancy
    aks_node_vm_size: aks_node_vm_size
    zone_redundant_cosmos: zone_redundant_cosmos
    zone_redundant_web_plan: zone_redundant_web_plan
    postgres_availability_zone: postgres_availability_zone
    postgres_burstable_sku: postgres_burstable_sku
    vm_workloads: vm_workloads
    mysql_bootstrap_password: mysql_bootstrap_password
    dr_cosmos_secondary_location: drEnabled && (dr.?cosmos_secondary ?? false) ? drRegion : ''
    dr_secondary_web_origin: drEnabled && !empty(dr.?secondary_web_app_name ?? '') ? {
      host: '${dr.?secondary_web_app_name}.azurewebsites.net'
      id: '${subscription().id}/resourceGroups/${name}-dr-rg/providers/Microsoft.Web/sites/${dr.?secondary_web_app_name}'
      location: drRegion
    } : {}
  }
}

var drEnabled = (dr.?enabled ?? false) && network_mode == 'private'
var drRegion = dr.?secondary_region ?? ''
var drCidr = dr.?vnet_cidr ?? '10.41.0.0/16'
var drSql = dr.?sql_secondary ?? true
var drZoneNames = {
  sql: 'privatelink.database.windows.net'
  cosmos: 'privatelink.documents.azure.com'
  bus: 'privatelink.servicebus.windows.net'
  acr: 'privatelink.azurecr.io'
}
var drLinkedZones = [
  'privatelink.database.windows.net'
  'privatelink.documents.azure.com'
  'privatelink.redis.azure.net'
  'privatelink.servicebus.windows.net'
  'privatelink.vaultcore.azure.net'
  'privatelink.azurecr.io'
  'privatelink.blob.core.windows.net'
  'privatelink.table.core.windows.net'
  'privatelink.azurewebsites.net'
]

resource drGroup 'Microsoft.Resources/resourceGroups@2024-03-01' = if (drEnabled) {
  name: '${name}-dr-rg'
  location: drRegion
  tags: union({ environment: 'lab', workload: 'retail', 'managed-by': 'bicep', 'dr-role': 'secondary' }, tags)
  dependsOn: [gates]
}

var privateZoneNames = network_mode == 'private' ? [
  'privatelink.database.windows.net'
  'privatelink.documents.azure.com'
  'privatelink.redis.azure.net'
  'privatelink.servicebus.windows.net'
  'privatelink.vaultcore.azure.net'
  'privatelink.azurecr.io'
  'privatelink.blob.core.windows.net'
  'privatelink.table.core.windows.net'
  'privatelink.azurewebsites.net'
  '${name}.postgres.database.azure.com'
  '${name}.mysql.database.azure.com'
] : []

resource hubGroup 'Microsoft.Resources/resourceGroups@2024-03-01' = if (isFull) {
  name: '${name}-hub-rg'
  location: location
  tags: union({ environment: 'lab', workload: 'retail-hub', 'managed-by': 'bicep' }, tags)
  dependsOn: [gates]
}

module hubPlatform 'modules/production-platform.bicep' = if (isFull) {
  name: '${name}-hub-platform'
  scope: hubGroup
  dependsOn: [workload]
  params: {
    name: name
    location: location
    tags: tags
    hub_vnet_cidr: hub_vnet_cidr
    spoke_vnet_id: '${retailGroup.id}/providers/Microsoft.Network/virtualNetworks/${name}-vnet'
    log_workspace_id: '${retailGroup.id}/providers/Microsoft.OperationalInsights/workspaces/${name}-logs'
    zone_redundancy: zone_redundancy
    ddos_mode: hub_ddos_mode
    firewall_tier: hub_firewall_tier
    deploy_bastion: hub_deploy_bastion
    deploy_dns_resolver: hub_deploy_dns_resolver
  }
}

module hubLinks 'modules/hub-spoke-links.bicep' = if (isFull) {
  name: '${name}-hub-links'
  scope: retailGroup
  params: {
    name: name
    hub_vnet_id: isFull ? hubPlatform!.outputs.hub_vnet_id : ''
    private_zone_names: privateZoneNames
    enable_sentinel: hub_enable_sentinel
    tags: tags
  }
}

module defender 'modules/defender-plans.bicep' = if (isFull && !empty(defender_plans)) {
  name: '${name}-defender'
  params: { plans: defender_plans }
}

module drSecondary 'modules/dr-secondary.bicep' = if (drEnabled) {
  name: '${name}-dr-secondary'
  scope: drGroup
  dependsOn: [workload]
  params: {
    name: name
    location: drRegion
    tenant_id: tenant_id
    database_admin_object_id: database_admin_object_id
    database_admin_name: database_admin_name
    vnet_cidr: drCidr
    primary_vnet_id: '${retailGroup.id}/providers/Microsoft.Network/virtualNetworks/${name}-vnet'
    private_dns_zone_ids: toObject(items(drZoneNames), z => z.key, z => '${retailGroup.id}/providers/Microsoft.Network/privateDnsZones/${z.value}')
    cosmos_id: (dr.?cosmos_secondary ?? false) ? '${retailGroup.id}/providers/Microsoft.DocumentDB/databaseAccounts/${name}-catalog' : ''
    acr_id: (dr.?acr_private_endpoint ?? false) ? '${retailGroup.id}/providers/Microsoft.ContainerRegistry/registries/${name}acr' : ''
    provision_sql: drSql
    provision_service_bus: dr.?service_bus_secondary ?? false
    tags: tags
  }
}

module drPrimaryLinks 'modules/dr-primary-links.bicep' = if (drEnabled) {
  name: '${name}-dr-primary-links'
  scope: retailGroup
  params: {
    name: name
    primary_vnet_name: '${name}-vnet'
    secondary_vnet_id: drEnabled ? drSecondary!.outputs.vnet_id : ''
    secondary_location: drRegion
    private_zone_names: (dr.?dns_links ?? true) ? drLinkedZones : []
    acr_name: '${name}acr'
    sql_server_name: '${name}-sql'
    secondary_sql_server_id: drEnabled && drSql ? drSecondary!.outputs.sql_server_id : ''
    secondary_sql_server_name: drEnabled && drSql ? drSecondary!.outputs.sql_server_name : ''
    enable_acr_replica: dr.?acr_replica ?? false
    enable_sql_failover_group: drSql && (dr.?sql_failover_group ?? false)
    tags: tags
  }
}

output deployment_mode string = deployment_mode
output hub_platform object = isFull ? {
  resource_group: hubGroup.name
  firewall_private_ip: hubPlatform!.outputs.firewall_private_ip
  dns_resolver_inbound_ip: hubPlatform!.outputs.dns_resolver_inbound_ip
  spoke_route_table_id: hubPlatform!.outputs.spoke_route_table_id
} : {}
output network_mode string = workload.outputs.network_mode
output intended_subscription_id string = subscription_id
output resource_group_name string = retailGroup.name
output public_egress_ip string = workload.outputs.public_egress_ip
output service_bus_sku string = workload.outputs.service_bus_sku
output orders_ingress object = workload.outputs.orders_ingress
output endpoints object = workload.outputs.endpoints
output identity_contract object = workload.outputs.identity_contract
output image_contract object = workload.outputs.image_contract
output private_inventory object = workload.outputs.private_inventory
output foundry_infrastructure_configuration object = workload.outputs.foundry_infrastructure
output zone_redundancy_configuration object = workload.outputs.zone_redundancy
output vm_tier object = workload.outputs.vm_tier
output remaining_release_gates array = workload.outputs.remaining_release_gates

@secure()
output runtime_configuration object = workload.outputs.runtime_configuration

