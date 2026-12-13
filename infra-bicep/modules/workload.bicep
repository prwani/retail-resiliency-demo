// Retail workload, resource-group scope. Mirrors infra\*.tf (network, data, messaging, compute, edge, config).
targetScope = 'resourceGroup'

import { cidrStart, cidrEnd, storageIpRules, ruleKey } from '../lib/cidr.bicep'

param name string
param location string
param tenant_id string
param network_mode string
param public_service_bus_sku string
param enable_application_runtime bool
param enable_fulfillment bool
param functions_package_sha256 string
param internal_ca_certificate string
param allowed_public_cidrs array
param database_admin_object_id string
param database_admin_name string
param aks_admin_group_object_ids array
param aks_api_allowed_cidrs array
param aks_node_count int
param api_audience string
param api_auth_client_id string
param api_scope string
param customer_jwt_audience string
#disable-next-line secure-secrets-in-params
param customer_oidc_secret_name string
param customer_external_id_tenant_id string = ''
@allowed(['entra', 'local'])
param customer_auth_mode string = 'entra'
#disable-next-line secure-secrets-in-params
param customer_session_secret_name string = 'retail-session-signing-key'
param configure_secret_bindings bool
param mysql_directory_identity_id string
param provision_mysql_history bool
param sql_max_size_gb int
param postgres_storage_gb int
param mysql_storage_gb int
param catalog_order_base_url string
param image_digests object
param provision_application_containers bool
param support_enabled bool
param foundry object
@description('Separate approved private Foundry infrastructure stage; never enables support or publishes an agent.')
param provision_foundry_infrastructure bool = false
param foundry_infrastructure object = {}
param custom_domain object
param tags object
@description('Deploy the Front Door Premium profile, endpoint, origin and route. main.bicep sets this from deployment_mode (full only).')
param deploy_edge bool = true
@description('Deploy the Service Bus namespace, queues and private endpoint. main.bicep sets this from deployment_mode (Premium is full only).')
param deploy_service_bus bool = true
param zone_redundancy bool = false
param aks_node_vm_size string = 'Standard_D2as_v5'
param zone_redundant_cosmos bool = true
param zone_redundant_web_plan bool = true
param postgres_availability_zone string = ''
param postgres_burstable_sku string = 'Standard_B1ms'
@description('DR: when set, adds this region to the Cosmos account (failover priority 1). Empty keeps single-region.')
param dr_cosmos_secondary_location string = ''
@description('DR Tier 1: secondary web origin {host, id, location}. Empty disables the second Front Door origin.')
param dr_secondary_web_origin object = {}


@description('Optional VM tiers (private mode only): { loyalty, wms, ssh_public_key, zone, loyalty_web_count, wms_image }. {} disables. See docs/vm-workloads.md.')
param vm_workloads object = {}
@secure()
param mysql_bootstrap_password string

// ───────────────────────── locals ─────────────────────────
var isPrivate = network_mode == 'private'
var zr = zone_redundancy
// Zone settings are mostly immutable on existing resources (AKS pool zones, ACA env, ACR, App Service plans, Redis HA,
// VM zones); moving an existing single-zone deployment to zr=true means recreating those resources. See docs/zonal-resiliency/bicep-zone-redundancy.md.
var zrCosmos = zr && zone_redundant_cosmos
var zrWeb = zr && zone_redundant_web_plan
var premiumBus = isPrivate || public_service_bus_sku == 'Premium'
var resourceTags = union({ environment: 'lab', workload: 'retail', 'managed-by': 'bicep' }, tags)
var roles = ['web', 'orders', 'profile', 'payment', 'history', 'fulfillment']
var imageRoles = ['web', 'orders', 'profile', 'payment', 'history']
var releaseImagesReady = length(filter(imageRoles, r => contains(image_digests, r))) == length(imageRoles)
var deployContainerApps = provision_application_containers && releaseImagesReady
var operatorCidrs = sort(allowed_public_cidrs, (a, b) => a < b)
var hasDomain = !empty(custom_domain)
var domainZone = custom_domain.?zone_name ?? 'unused.invalid'
var domainHost = custom_domain.?host_name ?? 'unused'
var customFqdn = hasDomain ? '${domainHost}.${domainZone}' : ''
var ordersHostname = replace(catalog_order_base_url, 'https://', '')
var ordersIngressIp = '10.40.11.10'

var subnets = [
  { name: 'aks', cidr: '10.40.0.0/22', delegation: '' }
  { name: 'aca', cidr: '10.40.4.0/23', delegation: 'Microsoft.App/environments' }
  { name: 'web', cidr: '10.40.6.0/26', delegation: 'Microsoft.Web/serverFarms' }
  { name: 'functions', cidr: '10.40.7.0/26', delegation: 'Microsoft.App/environments' }
  { name: 'postgres', cidr: '10.40.8.0/27', delegation: 'Microsoft.DBforPostgreSQL/flexibleServers' }
  { name: 'mysql', cidr: '10.40.9.0/27', delegation: 'Microsoft.DBforMySQL/flexibleServers' }
  { name: 'endpoints', cidr: '10.40.10.0/24', delegation: '' }
  { name: 'ingress', cidr: '10.40.11.0/27', delegation: '' }
  { name: 'runner', cidr: '10.40.12.0/27', delegation: '' }
]
var natSubnets = ['aks', 'aca', 'web', 'functions']

// Foundry agent subnet. Bicep keeps the runner in this VNet at 10.40.12.0/27, so the agent subnet is the next free /27.
var foundryEnabled = provision_foundry_infrastructure && isPrivate && (foundry_infrastructure.?preparation_accepted ?? false)
var foundryName = '${name}-foundry'
var agentSubnetName = 'foundry-agent'
var agentSubnetCidr = '10.40.12.32/27'

var privateZones = isPrivate ? [
  { key: 'sql', zone: 'privatelink.database.windows.net' }
  { key: 'cosmos', zone: 'privatelink.documents.azure.com' }
  { key: 'redis', zone: 'privatelink.redis.azure.net' }
  { key: 'bus', zone: 'privatelink.servicebus.windows.net' }
  { key: 'vault', zone: 'privatelink.vaultcore.azure.net' }
  { key: 'acr', zone: 'privatelink.azurecr.io' }
  { key: 'blob', zone: 'privatelink.blob.core.windows.net' }
  { key: 'table', zone: 'privatelink.table.core.windows.net' }
  { key: 'web', zone: 'privatelink.azurewebsites.net' }
  { key: 'postgres', zone: '${name}.postgres.database.azure.com' }
  { key: 'mysql', zone: '${name}.mysql.database.azure.com' }
] : [
  { key: 'redis', zone: 'privatelink.redis.azure.net' }
]

func subnetId(vnetId string, subnet string) string => '${vnetId}/subnets/${subnet}'

// Built-in role definition IDs
var roleNetworkContributor = '4d97b98b-1d4f-4787-a291-c67834d212e7'
var roleManagedIdentityOperator = 'f1a07417-d97a-45cb-824c-7a7467783830'
var roleAcrPull = '7f951dda-4ed3-4680-a7ca-43fe172d538d'
var roleKeyVaultSecretsUser = '4633458b-17de-408a-b874-0445c86b69e6'
// Optional second queue the outbox relay publishes order events to (the VM-workloads loyalty queue). Empty disables it.
param loyaltyEventsQueue string = ''
var roleBusSender = '69a216fc-b8fb-44d8-bc22-1f3c2cd27a39'
var roleBusReceiver = '4f6d3b9b-027b-4f4c-9142-0e5a2a2247e0'
var roleBlobOwner = 'b7e6dc6d-f1e8-4753-8033-0f276bb0955b'
var roleTableContributor = '0a9a7e1f-b9d0-4cc4-a60d-0319b160aaa3'
var roleMetricsPublisher = '3913510d-42f4-4e42-8a64-420c390055eb'

// ───────────────────────── identities & monitoring ─────────────────────────
resource idWeb 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: '${name}-web'
  location: location
  tags: resourceTags
}
resource idOrders 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: '${name}-orders'
  location: location
  tags: resourceTags
}
resource idProfile 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: '${name}-profile'
  location: location
  tags: resourceTags
}
resource idPayment 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: '${name}-payment'
  location: location
  tags: resourceTags
}
resource idHistory 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: '${name}-history'
  location: location
  tags: resourceTags
}
resource idFulfillment 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: '${name}-fulfillment'
  location: location
  tags: resourceTags
}

var identId = toObject(roles, r => r, r => resourceId('Microsoft.ManagedIdentity/userAssignedIdentities', '${name}-${r}'))

var ident = {
  web: { id: idWeb.id, name: idWeb.name, clientId: idWeb.properties.clientId, principalId: idWeb.properties.principalId }
  orders: { id: idOrders.id, name: idOrders.name, clientId: idOrders.properties.clientId, principalId: idOrders.properties.principalId }
  profile: { id: idProfile.id, name: idProfile.name, clientId: idProfile.properties.clientId, principalId: idProfile.properties.principalId }
  payment: { id: idPayment.id, name: idPayment.name, clientId: idPayment.properties.clientId, principalId: idPayment.properties.principalId }
  history: { id: idHistory.id, name: idHistory.name, clientId: idHistory.properties.clientId, principalId: idHistory.properties.principalId }
  fulfillment: { id: idFulfillment.id, name: idFulfillment.name, clientId: idFulfillment.properties.clientId, principalId: idFulfillment.properties.principalId }
}

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: '${name}-logs'
  location: location
  tags: resourceTags
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
    workspaceCapping: { dailyQuotaGb: 1 }
  }
}

resource appInsights 'Microsoft.Insights/components@2020-02-02' = {
  name: '${name}-insights'
  location: location
  kind: 'web'
  tags: resourceTags
  properties: {
    Application_Type: 'web'
    WorkspaceResourceId: logs.id
    DisableLocalAuth: true
  }
}

resource telemetry 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for r in roles: {
  name: guid(appInsights.id, identId[r], roleMetricsPublisher)
  scope: appInsights
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleMetricsPublisher)
    principalId: ident[r].principalId
    principalType: 'ServicePrincipal'
  }
}]

// ───────────────────────── network ─────────────────────────
resource egressIp 'Microsoft.Network/publicIPAddresses@2024-05-01' = if (!isPrivate) {
  name: '${name}-egress'
  location: location
  tags: resourceTags
  sku: { name: 'Standard' }
  properties: { publicIPAllocationMethod: 'Static' }
}

resource natGateway 'Microsoft.Network/natGateways@2024-05-01' = if (!isPrivate) {
  name: '${name}-egress'
  location: location
  tags: resourceTags
  sku: { name: 'Standard' }
  properties: {
    publicIpAddresses: [{ id: egressIp.id }]
  }
}

// Private mode: egress-only subnet for an in-VNet runner (no public IP/inbound) that builds images and loads data.
resource runnerEgressIp 'Microsoft.Network/publicIPAddresses@2024-05-01' = if (isPrivate) {
  name: '${name}-runner-nat-pip'
  location: location
  tags: resourceTags
  sku: { name: 'Standard' }
  properties: { publicIPAllocationMethod: 'Static' }
}

resource runnerNat 'Microsoft.Network/natGateways@2024-05-01' = if (isPrivate) {
  name: '${name}-runner-nat'
  location: location
  tags: resourceTags
  sku: { name: 'Standard' }
  properties: { publicIpAddresses: [{ id: runnerEgressIp.id }] }
}

resource nsgs 'Microsoft.Network/networkSecurityGroups@2024-05-01' = [for s in subnets: {
  name: '${name}-${s.name}-nsg'
  location: location
  tags: resourceTags
  properties: {
    securityRules: [
      {
        name: 'allow-platform-load-balancer'
        properties: {
          priority: 100
          direction: 'Inbound'
          access: 'Allow'
          protocol: 'Tcp'
          sourcePortRange: '*'
          destinationPortRange: '*'
          sourceAddressPrefix: 'AzureLoadBalancer'
          destinationAddressPrefix: 'VirtualNetwork'
        }
      }
      {
        name: 'deny-internet-inbound'
        properties: {
          priority: 4000
          direction: 'Inbound'
          access: 'Deny'
          protocol: '*'
          sourcePortRange: '*'
          destinationPortRange: '*'
          sourceAddressPrefix: 'Internet'
          destinationAddressPrefix: '*'
        }
      }
    ]
  }
}]

// Mirrors infra/modules/foundry: deny Internet in/out, with an explicit TCP 443 Entra exception.
resource agentNsg 'Microsoft.Network/networkSecurityGroups@2024-05-01' = if (foundryEnabled) {
  name: '${foundryName}-agent-nsg'
  location: location
  tags: resourceTags
  properties: {
    securityRules: [
      {
        name: 'allow-entra-auth'
        properties: {
          priority: 100
          direction: 'Outbound'
          access: 'Allow'
          protocol: 'Tcp'
          sourcePortRange: '*'
          destinationPortRange: '443'
          sourceAddressPrefix: 'VirtualNetwork'
          destinationAddressPrefix: 'AzureActiveDirectory'
        }
      }
      {
        name: 'deny-internet-outbound'
        properties: {
          priority: 4000
          direction: 'Outbound'
          access: 'Deny'
          protocol: '*'
          sourcePortRange: '*'
          destinationPortRange: '*'
          sourceAddressPrefix: '*'
          destinationAddressPrefix: 'Internet'
        }
      }
      {
        name: 'deny-internet-inbound'
        properties: {
          priority: 4000
          direction: 'Inbound'
          access: 'Deny'
          protocol: '*'
          sourcePortRange: '*'
          destinationPortRange: '*'
          sourceAddressPrefix: 'Internet'
          destinationAddressPrefix: '*'
        }
      }
    ]
  }
}

var baseSubnets = [for (s, i) in subnets: {
  name: s.name
  properties: {
    addressPrefix: s.cidr
    networkSecurityGroup: { id: nsgs[i].id }
    natGateway: !isPrivate && contains(natSubnets, s.name) ? { id: natGateway.id } : (isPrivate && s.name == 'runner' ? { id: runnerNat.id } : null)
    serviceEndpoints: s.name == 'functions' && !isPrivate ? [{ service: 'Microsoft.Storage' }] : []
    delegations: empty(s.delegation) ? [] : [
      {
        name: s.name
        properties: { serviceName: s.delegation }
      }
    ]
  }
}]

var agentSubnet = {
  name: agentSubnetName
  properties: {
    addressPrefix: agentSubnetCidr
    networkSecurityGroup: { id: foundryEnabled ? agentNsg.id : '' }
    delegations: [
      {
        name: agentSubnetName
        properties: { serviceName: 'Microsoft.App/environments' }
      }
    ]
  }
}

resource vnet 'Microsoft.Network/virtualNetworks@2024-05-01' = {
  name: '${name}-vnet'
  location: location
  tags: resourceTags
  properties: {
    addressSpace: { addressPrefixes: ['10.40.0.0/16'] }
    subnets: concat(baseSubnets, foundryEnabled ? [agentSubnet] : [], vmEnabled ? vmNet!.outputs.subnets : [])
  }
}

// Optional VM tiers (Loyalty on Windows, WMS on Linux) for Azure Site Recovery coverage.
var vmLoyalty = isPrivate && (vm_workloads.?loyalty ?? false)
var vmWms = isPrivate && (vm_workloads.?wms ?? false)
var vmEnabled = vmLoyalty || vmWms

module vmNet 'vm-network.bicep' = if (vmEnabled) {
  name: '${name}-vm-network'
  params: {
    name: name
    location: location
    tags: resourceTags
    loyalty: vmLoyalty
    wms: vmWms
    natGatewayId: runnerNat.id
  }
}

module vmTier 'vm-workloads.bicep' = if (vmEnabled) {
  name: '${name}-vm-workloads'
  dependsOn: [vnet, zones]
  params: {
    name: name
    location: location
    tags: resourceTags
    loyalty: vmLoyalty
    wms: vmWms
    vnetName: vnet.name
    adminGroupObjectId: database_admin_object_id
    sshPublicKey: vm_workloads.?ssh_public_key ?? ''
    zone: vm_workloads.?zone ?? ''
    zoneRedundancy: zr
    loyaltyWebCount: vm_workloads.?loyalty_web_count ?? 1
    wmsImage: vm_workloads.?wms_image ?? 'wms:1.0.0'
    acrName: acr.name
    busName: '${name}-bus'
    deploy_service_bus: deploy_service_bus
    logsName: logs.name
    vaultZoneId: resourceId('Microsoft.Network/privateDnsZones', 'privatelink.vaultcore.azure.net')
    blobZoneId: resourceId('Microsoft.Network/privateDnsZones', 'privatelink.blob.core.windows.net')
    endpointsSubnetId: subnetId(vnet.id, 'endpoints')
  }
}

resource zones 'Microsoft.Network/privateDnsZones@2024-06-01' = [for z in privateZones: {
  name: z.zone
  location: 'global'
  tags: resourceTags
}]

resource zoneLinks 'Microsoft.Network/privateDnsZones/virtualNetworkLinks@2024-06-01' = [for (z, i) in privateZones: {
  parent: zones[i]
  name: '${name}-${z.key}'
  location: 'global'
  tags: resourceTags
  properties: {
    registrationEnabled: false
    virtualNetwork: { id: vnet.id }
  }
}]

resource ordersZone 'Microsoft.Network/privateDnsZones@2024-06-01' = {
  name: ordersHostname
  location: 'global'
  tags: resourceTags
}

resource ordersZoneLink 'Microsoft.Network/privateDnsZones/virtualNetworkLinks@2024-06-01' = {
  parent: ordersZone
  name: '${name}-orders'
  location: 'global'
  properties: {
    registrationEnabled: false
    virtualNetwork: { id: vnet.id }
  }
}

resource ordersRecord 'Microsoft.Network/privateDnsZones/A@2024-06-01' = {
  parent: ordersZone
  name: '@'
  properties: {
    ttl: 60
    aRecords: [{ ipv4Address: ordersIngressIp }]
  }
}

func zoneId(zone string) string => resourceId('Microsoft.Network/privateDnsZones', zone)

var egressCidr = isPrivate ? '' : '${egressIp!.properties.ipAddress}/32'
var publicDataCidrs = isPrivate ? [] : concat(operatorCidrs, [egressCidr])

// ───────────────────────── databases ─────────────────────────
resource sql 'Microsoft.Sql/servers@2023-08-01' = {
  name: '${name}-sql'
  location: location
  tags: resourceTags
  properties: {
    version: '12.0'
    minimalTlsVersion: '1.2'
    publicNetworkAccess: isPrivate ? 'Disabled' : 'Enabled'
    administrators: {
      administratorType: 'ActiveDirectory'
      login: database_admin_name
      sid: database_admin_object_id
      tenantId: tenant_id
      azureADOnlyAuthentication: true
    }
  }
}

resource sqlDb 'Microsoft.Sql/servers/databases@2023-08-01' = {
  parent: sql
  name: 'orders'
  location: location
  tags: resourceTags
  // DTU S0 is rejected for zone redundancy on this subscription (ProvisioningDisabled); zr uses vCore General Purpose.
  sku: zr ? { name: 'GP_Gen5', tier: 'GeneralPurpose', family: 'Gen5', capacity: 2 } : { name: 'S0', tier: 'Standard' }
  properties: {
    maxSizeBytes: sql_max_size_gb * 1073741824
    requestedBackupStorageRedundancy: zr ? 'Zone' : 'Local'
    ...(zr ? { zoneRedundant: true } : {})
  }
}

resource sqlRetention 'Microsoft.Sql/servers/databases/backupShortTermRetentionPolicies@2023-08-01' = {
  parent: sqlDb
  name: 'default'
  properties: { retentionDays: 7 }
}

@batchSize(1)
resource sqlFirewall 'Microsoft.Sql/servers/firewallRules@2023-08-01' = [for c in (isPrivate ? [] : operatorCidrs): {
  parent: sql
  name: 'approved-${ruleKey(c)}'
  properties: {
    startIpAddress: cidrStart(c)
    endIpAddress: cidrEnd(c)
  }
}]

resource sqlFirewallEgress 'Microsoft.Sql/servers/firewallRules@2023-08-01' = if (!isPrivate) {
  parent: sql
  name: 'approved-runtime-egress'
  dependsOn: [sqlFirewall]
  properties: {
    startIpAddress: egressIp!.properties.ipAddress
    endIpAddress: egressIp!.properties.ipAddress
  }
}

resource sqlAudit 'Microsoft.Sql/servers/auditingSettings@2023-08-01' = {
  parent: sql
  name: 'default'
  properties: {
    state: 'Enabled'
    isAzureMonitorTargetEnabled: true
  }
}

resource cosmos 'Microsoft.DocumentDB/databaseAccounts@2025-04-15' = {
  name: '${name}-catalog'
  location: location
  kind: 'GlobalDocumentDB'
  tags: resourceTags
  properties: {
    databaseAccountOfferType: 'Standard'
    publicNetworkAccess: isPrivate ? 'Disabled' : 'Enabled'
    disableLocalAuth: true
    disableKeyBasedMetadataWriteAccess: true
    ipRules: map(publicDataCidrs, c => { ipAddressOrRange: c })
    networkAclBypass: 'None'
    consistencyPolicy: { defaultConsistencyLevel: 'Session' }
    enableAutomaticFailover: !empty(dr_cosmos_secondary_location)
    locations: concat(
      [zrCosmos ? { locationName: location, failoverPriority: 0, isZoneRedundant: true } : { locationName: location, failoverPriority: 0 }],
      empty(dr_cosmos_secondary_location) ? [] : [{ locationName: dr_cosmos_secondary_location, failoverPriority: 1, isZoneRedundant: false }]
    )
    backupPolicy: {
      type: 'Continuous'
      continuousModeProperties: { tier: 'Continuous7Days' }
    }
  }
}

resource cosmosDb 'Microsoft.DocumentDB/databaseAccounts/sqlDatabases@2025-04-15' = {
  parent: cosmos
  name: 'retail'
  properties: {
    resource: { id: 'retail' }
    options: { throughput: 400 }
  }
}

resource cosmosContainer 'Microsoft.DocumentDB/databaseAccounts/sqlDatabases/containers@2025-04-15' = {
  parent: cosmosDb
  name: 'products'
  properties: {
    resource: {
      id: 'products'
      partitionKey: { paths: ['/category'], kind: 'Hash', version: 2 }
    }
  }
}

// Built-in "Cosmos DB Built-in Data Reader" as in the Terraform stack (…0001).
resource cosmosOrdersRole 'Microsoft.DocumentDB/databaseAccounts/sqlRoleAssignments@2025-04-15' = {
  parent: cosmos
  name: guid(cosmos.id, identId.orders, 'products-reader')
  properties: {
    roleDefinitionId: '${cosmos.id}/sqlRoleDefinitions/00000000-0000-0000-0000-000000000001'
    principalId: ident.orders.principalId
    scope: '${cosmos.id}/dbs/${cosmosDb.name}/colls/${cosmosContainer.name}'
  }
}

resource postgres 'Microsoft.DBforPostgreSQL/flexibleServers@2025-01-01-preview' = {
  name: '${name}-profiles'
  location: location
  tags: resourceTags
  // HA is unsupported on Burstable; zr uses General Purpose.
  sku: zr ? { name: 'Standard_D2ds_v5', tier: 'GeneralPurpose' } : { name: postgres_burstable_sku, tier: startsWith(postgres_burstable_sku, 'Standard_B') ? 'Burstable' : 'GeneralPurpose' }
  dependsOn: [zoneLinks]
  properties: {
    version: '16'
    ...(empty(postgres_availability_zone) ? {} : { availabilityZone: postgres_availability_zone })
    storage: { storageSizeGB: postgres_storage_gb }
    backup: { backupRetentionDays: 7 }
    highAvailability: zr ? { mode: 'ZoneRedundant' } : null
    authConfig: {
      activeDirectoryAuth: 'Enabled'
      passwordAuth: 'Disabled'
      tenantId: tenant_id
    }
    network: isPrivate ? {
      publicNetworkAccess: 'Disabled'
      delegatedSubnetResourceId: subnetId(vnet.id, 'postgres')
      privateDnsZoneArmResourceId: zoneId('${name}.postgres.database.azure.com')
    } : {
      publicNetworkAccess: 'Enabled'
    }
  }
}

resource postgresAdmin 'Microsoft.DBforPostgreSQL/flexibleServers/administrators@2025-01-01-preview' = {
  parent: postgres
  name: database_admin_object_id
  properties: {
    principalType: 'Group'
    principalName: database_admin_name
    tenantId: tenant_id
  }
}

resource postgresDb 'Microsoft.DBforPostgreSQL/flexibleServers/databases@2025-01-01-preview' = {
  parent: postgres
  name: 'profiles'
  dependsOn: [postgresAdmin]
  properties: {
    charset: 'UTF8'
    collation: 'en_US.utf8'
  }
}

resource postgresTls 'Microsoft.DBforPostgreSQL/flexibleServers/configurations@2025-01-01-preview' = {
  parent: postgres
  name: 'require_secure_transport'
  dependsOn: [postgresDb]
  properties: {
    value: 'ON'
    source: 'user-override'
  }
}

@batchSize(1)
resource postgresFirewall 'Microsoft.DBforPostgreSQL/flexibleServers/firewallRules@2025-01-01-preview' = [for c in (isPrivate ? [] : operatorCidrs): {
  parent: postgres
  name: 'approved-${ruleKey(c)}'
  dependsOn: [postgresTls]
  properties: {
    startIpAddress: cidrStart(c)
    endIpAddress: cidrEnd(c)
  }
}]

resource postgresFirewallEgress 'Microsoft.DBforPostgreSQL/flexibleServers/firewallRules@2025-01-01-preview' = if (!isPrivate) {
  parent: postgres
  name: 'approved-runtime-egress'
  dependsOn: [postgresFirewall]
  properties: {
    startIpAddress: egressIp!.properties.ipAddress
    endIpAddress: egressIp!.properties.ipAddress
  }
}

resource mysql 'Microsoft.DBforMySQL/flexibleServers@2024-12-30' = if (provision_mysql_history) {
  name: '${name}-history'
  location: location
  tags: resourceTags
  sku: zr ? { name: 'Standard_D2ds_v4', tier: 'GeneralPurpose' } : { name: 'Standard_B1ms', tier: 'Burstable' }
  dependsOn: [zoneLinks]
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${mysql_directory_identity_id}': {} }
  }
  properties: {
    version: '8.4'
    administratorLogin: 'bootstrapadmin'
    administratorLoginPassword: mysql_bootstrap_password
    storage: { storageSizeGB: mysql_storage_gb, autoGrow: 'Enabled' }
    backup: { backupRetentionDays: 7 }
    highAvailability: zr ? { mode: 'ZoneRedundant' } : null
    network: isPrivate ? {
      publicNetworkAccess: 'Disabled'
      delegatedSubnetResourceId: subnetId(vnet.id, 'mysql')
      privateDnsZoneResourceId: zoneId('${name}.mysql.database.azure.com')
    } : {
      publicNetworkAccess: 'Enabled'
    }
  }
}

resource mysqlAdmin 'Microsoft.DBforMySQL/flexibleServers/administrators@2024-12-30' = if (provision_mysql_history) {
  parent: mysql
  name: 'ActiveDirectory'
  properties: {
    administratorType: 'ActiveDirectory'
    login: database_admin_name
    sid: database_admin_object_id
    tenantId: tenant_id
    identityResourceId: mysql_directory_identity_id
  }
}

resource mysqlDb 'Microsoft.DBforMySQL/flexibleServers/databases@2024-12-30' = if (provision_mysql_history) {
  parent: mysql
  name: 'history'
  dependsOn: [mysqlAdmin]
  properties: {
    charset: 'utf8mb4'
    collation: 'utf8mb4_unicode_ci'
  }
}

var mysqlConfigs = [
  { key: 'require_secure_transport', value: 'ON' }
  { key: 'tls_version', value: 'TLSv1.2' }
  { key: 'aad_auth_only', value: 'ON' }
]

@batchSize(1)
resource mysqlTls 'Microsoft.DBforMySQL/flexibleServers/configurations@2024-12-30' = [for c in mysqlConfigs: if (provision_mysql_history) {
  parent: mysql
  name: c.key
  dependsOn: [mysqlDb]
  properties: {
    value: c.value
    source: 'user-override'
  }
}]

@batchSize(1)
resource mysqlFirewall 'Microsoft.DBforMySQL/flexibleServers/firewallRules@2024-12-30' = [for c in (isPrivate || !provision_mysql_history ? [] : operatorCidrs): {
  parent: mysql
  name: 'approved-${ruleKey(c)}'
  dependsOn: [mysqlTls]
  properties: {
    startIpAddress: cidrStart(c)
    endIpAddress: cidrEnd(c)
  }
}]

resource mysqlFirewallEgress 'Microsoft.DBforMySQL/flexibleServers/firewallRules@2024-12-30' = if (!isPrivate && provision_mysql_history) {
  parent: mysql
  name: 'approved-runtime-egress'
  dependsOn: [mysqlFirewall]
  properties: {
    startIpAddress: egressIp!.properties.ipAddress
    endIpAddress: egressIp!.properties.ipAddress
  }
}

resource redis 'Microsoft.Cache/redisEnterprise@2025-07-01' = {
  name: '${name}-cart'
  location: location
  tags: resourceTags
  sku: { name: 'Balanced_B1' }
  properties: {
    // HA is set at creation; an existing instance may need recreation (cache data is lost).
    highAvailability: zr ? 'Enabled' : 'Disabled'
    #disable-next-line BCP037
    publicNetworkAccess: 'Disabled'
    minimumTlsVersion: '1.2'
  }
}

resource redisDb 'Microsoft.Cache/redisEnterprise/databases@2025-07-01' = {
  parent: redis
  name: 'default'
  properties: {
    accessKeysAuthentication: 'Disabled'
    clientProtocol: 'Encrypted'
    clusteringPolicy: 'NoCluster'
    evictionPolicy: 'AllKeysLRU'
    port: 10000
  }
}

resource redisWebAccess 'Microsoft.Cache/redisEnterprise/databases/accessPolicyAssignments@2025-07-01' = {
  parent: redisDb
  name: 'web'
  properties: {
    accessPolicyName: 'default'
    user: { objectId: ident.web.principalId }
  }
}

resource vault 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: '${name}-vault'
  location: location
  tags: resourceTags
  properties: {
    tenantId: tenant_id
    sku: { family: 'A', name: 'standard' }
    enableRbacAuthorization: true
    enablePurgeProtection: true
    softDeleteRetentionInDays: 90
    publicNetworkAccess: isPrivate ? 'Disabled' : 'Enabled'
    networkAcls: {
      bypass: 'None'
      defaultAction: 'Deny'
      ipRules: map(publicDataCidrs, c => { value: c })
    }
  }
}

// Secret-scoped RBAC: the secrets are provisioned by an operator outside this template.
resource paymentSecret 'Microsoft.KeyVault/vaults/secrets@2023-07-01' existing = {
  parent: vault
  name: 'mock-merchant-signing-key'
}

resource oidcSecret 'Microsoft.KeyVault/vaults/secrets@2023-07-01' existing = {
  parent: vault
  name: customer_oidc_secret_name
}

resource sessionSecret 'Microsoft.KeyVault/vaults/secrets@2023-07-01' existing = if (localCustomerAuth) {
  parent: vault
  name: customer_session_secret_name
}

resource sessionSecretAccess 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (configure_secret_bindings && localCustomerAuth) {
  name: guid(sessionSecret.id, identId.web, roleKeyVaultSecretsUser)
  scope: sessionSecret
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleKeyVaultSecretsUser)
    principalId: ident.web.principalId
    principalType: 'ServicePrincipal'
  }
}

resource paymentSecretAccess 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (configure_secret_bindings) {
  name: guid(paymentSecret.id, identId.payment, roleKeyVaultSecretsUser)
  scope: paymentSecret
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleKeyVaultSecretsUser)
    principalId: ident.payment.principalId
    principalType: 'ServicePrincipal'
  }
}

resource oidcSecretAccess 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (configure_secret_bindings) {
  name: guid(oidcSecret.id, identId.web, roleKeyVaultSecretsUser)
  scope: oidcSecret
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleKeyVaultSecretsUser)
    principalId: ident.web.principalId
    principalType: 'ServicePrincipal'
  }
}

// ───────────────────────── registry, messaging, function storage ─────────────────────────
resource acr 'Microsoft.ContainerRegistry/registries@2025-04-01' = {
  name: '${name}acr'
  location: location
  tags: resourceTags
  sku: { name: isPrivate ? 'Premium' : 'Basic' }
  properties: {
    adminUserEnabled: false
    anonymousPullEnabled: false
    dataEndpointEnabled: isPrivate
    publicNetworkAccess: isPrivate ? 'Disabled' : 'Enabled'
    networkRuleBypassOptions: 'None'
    // Premium only (private mode); immutable on an existing registry.
    ...(zr && isPrivate ? { zoneRedundancy: 'Enabled' } : {})
  }
}

resource bus 'Microsoft.ServiceBus/namespaces@2024-01-01' = if (deploy_service_bus) {
  name: '${name}-bus'
  location: location
  tags: resourceTags
  sku: premiumBus ? { name: 'Premium', tier: 'Premium', capacity: 1 } : { name: 'Standard', tier: 'Standard' }
  properties: {
    minimumTlsVersion: '1.2'
    disableLocalAuth: true
    publicNetworkAccess: isPrivate ? 'Disabled' : 'Enabled'
    premiumMessagingPartitions: premiumBus ? 1 : null
  }
}

resource busNetwork 'Microsoft.ServiceBus/namespaces/networkRuleSets@2024-01-01' = if (deploy_service_bus && premiumBus) {
  parent: bus
  name: 'default'
  properties: {
    defaultAction: 'Deny'
    publicNetworkAccess: isPrivate ? 'Disabled' : 'Enabled'
    trustedServiceAccessEnabled: false
    ipRules: map(publicDataCidrs, c => { ipMask: c, action: 'Allow' })
  }
}

resource fulfillmentQueue 'Microsoft.ServiceBus/namespaces/queues@2024-01-01' = if (deploy_service_bus) {
  parent: bus
  name: 'fulfillment'
  properties: {
    requiresDuplicateDetection: true
    duplicateDetectionHistoryTimeWindow: 'PT10M'
    deadLetteringOnMessageExpiration: true
    defaultMessageTimeToLive: 'P7D'
    lockDuration: 'PT1M'
    maxDeliveryCount: 10
  }
}

resource fulfillmentBus 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for role in (deploy_service_bus ? [roleBusSender, roleBusReceiver] : []): {
  name: guid(resourceId('Microsoft.ServiceBus/namespaces/queues', '${name}-bus', 'fulfillment'), identId.fulfillment, role)
  scope: fulfillmentQueue
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', role)
    principalId: ident.fulfillment.principalId
    principalType: 'ServicePrincipal'
  }
}]

resource functionStorage 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: '${name}func'
  location: location
  tags: resourceTags
  kind: 'StorageV2'
  sku: { name: 'Standard_ZRS' }
  properties: {
    minimumTlsVersion: 'TLS1_2'
    allowSharedKeyAccess: false
    defaultToOAuthAuthentication: true
    allowBlobPublicAccess: false
    publicNetworkAccess: isPrivate ? 'Disabled' : 'Enabled'
    networkAcls: {
      defaultAction: 'Deny'
      bypass: 'None'
      ipRules: isPrivate ? [] : map(flatten(map(operatorCidrs, c => storageIpRules(c))), x => { value: x, action: 'Allow' })
      virtualNetworkRules: isPrivate ? [] : [{ id: subnetId(vnet.id, 'functions'), action: 'Allow' }]
    }
  }
}

resource blobService 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' = {
  parent: functionStorage
  name: 'default'
  properties: {
    deleteRetentionPolicy: { enabled: true, days: 7 }
    containerDeleteRetentionPolicy: { enabled: true, days: 7 }
  }
}

resource deploymentContainer 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: blobService
  name: 'function-releases'
  properties: { publicAccess: 'None' }
}

resource functionBlob 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(functionStorage.id, identId.fulfillment, roleBlobOwner)
  scope: functionStorage
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleBlobOwner)
    principalId: ident.fulfillment.principalId
    principalType: 'ServicePrincipal'
  }
}

resource functionTable 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(functionStorage.id, identId.fulfillment, roleTableContributor)
  scope: functionStorage
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleTableContributor)
    principalId: ident.fulfillment.principalId
    principalType: 'ServicePrincipal'
  }
}

// ───────────────────────── edge: Front Door profile/endpoint/WAF ─────────────────────────
resource edge 'Microsoft.Cdn/profiles@2024-02-01' = if (deploy_edge) {
  name: '${name}-edge'
  location: 'global'
  tags: resourceTags
  sku: { name: 'Premium_AzureFrontDoor' }
}

resource edgeEndpoint 'Microsoft.Cdn/profiles/afdEndpoints@2024-02-01' = if (deploy_edge) {
  parent: edge
  name: '${name}-edge'
  location: 'global'
  tags: resourceTags
  properties: { enabledState: 'Enabled' }
}

resource waf 'Microsoft.Network/FrontDoorWebApplicationFirewallPolicies@2024-02-01' = {
  name: '${name}waf'
  location: 'global'
  tags: resourceTags
  sku: { name: 'Premium_AzureFrontDoor' }
  properties: {
    policySettings: {
      enabledState: 'Enabled'
      mode: 'Prevention'
      requestBodyCheck: 'Enabled'
    }
    managedRules: {
      managedRuleSets: [
        { ruleSetType: 'Microsoft_DefaultRuleSet', ruleSetVersion: '2.1', ruleSetAction: 'Block' }
        { ruleSetType: 'Microsoft_BotManagerRuleSet', ruleSetVersion: '1.1', ruleSetAction: 'Block' }
      ]
    }
  }
}

resource dnsZone 'Microsoft.Network/dnsZones@2018-05-01' = if (hasDomain) {
  name: domainZone
  location: 'global'
  tags: resourceTags
}

resource customDomain 'Microsoft.Cdn/profiles/customDomains@2024-02-01' = if (deploy_edge && hasDomain) {
  parent: edge
  name: '${name}-domain'
  properties: {
    hostName: customFqdn
    azureDnsZone: { id: dnsZone.id }
    tlsSettings: {
      certificateType: 'ManagedCertificate'
      minimumTlsVersion: 'TLS12'
    }
  }
}

resource domainCname 'Microsoft.Network/dnsZones/CNAME@2018-05-01' = if (deploy_edge && hasDomain) {
  parent: dnsZone
  name: domainHost
  properties: {
    TTL: 300
    CNAMERecord: { cname: edgeEndpoint!.properties.hostName }
  }
}

resource domainValidation 'Microsoft.Network/dnsZones/TXT@2018-05-01' = if (deploy_edge && hasDomain) {
  parent: dnsZone
  name: '_dnsauth.${domainHost}'
  properties: {
    TTL: 300
    TXTRecords: [{ value: [customDomain!.properties.validationProperties.validationToken] }]
  }
}

resource securityPolicy 'Microsoft.Cdn/profiles/securityPolicies@2024-02-01' = if (deploy_edge) {
  parent: edge
  name: '${name}-security'
  properties: {
    parameters: {
      type: 'WebApplicationFirewall'
      wafPolicy: { id: waf.id }
      associations: [
        {
          patternsToMatch: ['/*']
          domains: hasDomain ? [{ id: edgeEndpoint!.id }, { id: customDomain!.id }] : [{ id: edgeEndpoint!.id }]
        }
      ]
    }
  }
}

// ───────────────────────── configuration contract ─────────────────────────
var edgeHost = deploy_edge ? edgeEndpoint!.properties.hostName : ''
var webRedirects = filter([empty(edgeHost) ? '' : 'https://${edgeHost}', empty(customFqdn) || !deploy_edge ? '' : 'https://${customFqdn}'], x => !empty(x))
var tokenIssuer = 'https://login.microsoftonline.com/${tenant_id}/v2.0'
var localCustomerAuth = customer_auth_mode == 'local'
var externalIdCustomers = !empty(customer_external_id_tenant_id)
var customerIssuer = externalIdCustomers ? 'https://${customer_external_id_tenant_id}.ciamlogin.com/${customer_external_id_tenant_id}/v2.0' : tokenIssuer
var customerIdentityEnvironment = externalIdCustomers ? {
  RETAIL_CUSTOMER_ISSUER: customerIssuer
  RETAIL_CUSTOMER_JWKS_URI: 'https://${customer_external_id_tenant_id}.ciamlogin.com/${customer_external_id_tenant_id}/discovery/v2.0/keys'
} : {}
var ordersAllowedHost = split(ordersHostname, '/')[0]

var commonEnvironment = union({
  RETAIL_ENV: 'azure'
  PORT: '8080'
  AZURE_TENANT_ID: tenant_id
  RETAIL_API_AUDIENCE: api_audience
  RETAIL_TOKEN_ISSUER: tokenIssuer
  RETAIL_CUSTOMER_AUDIENCE: customer_jwt_audience
  RETAIL_API_SCOPE: empty(api_scope) ? '${api_audience}/.default' : api_scope
  RETAIL_CALLER_WEB_OIDS: ident.web.principalId
  RETAIL_CALLER_ORDERS_OIDS: ident.orders.principalId
  RETAIL_CALLER_WORKER_OIDS: ident.fulfillment.principalId
  RETAIL_SIMULATIONS: '0'
  PYTHONDONTWRITEBYTECODE: '1'
  RETAIL_NETWORK_MODE: network_mode
  RETAIL_INTERNAL_CA_CERT: internal_ca_certificate
  APPLICATIONINSIGHTS_CONNECTION_STRING: appInsights.properties.ConnectionString
}, customerIdentityEnvironment)

var sqlEnvironment = {
  SQL_SERVER: sql.properties.fullyQualifiedDomainName
  SQL_DATABASE: sqlDb.name
}

var profileEnvironment = {
  POSTGRES_HOST: postgres.properties.fullyQualifiedDomainName
  POSTGRES_DATABASE: postgresDb.name
  POSTGRES_USER: ident.profile.name
  POSTGRES_SSLMODE: 'verify-full'
  POSTGRES_SSL_ROOT_CERT: '/etc/ssl/certs/ca-certificates.crt'
}

var paymentEnvironment = union(sqlEnvironment, {
  KEY_VAULT_URI: vault.properties.vaultUri
})

var redisEnvironment = {
  REDIS_HOST: redis.properties.hostName
  REDIS_PORT: string(redisDb.properties.port)
  REDIS_SSL: 'true'
}

var historyEnvironment = {
  MYSQL_HOST: provision_mysql_history ? mysql!.properties.fullyQualifiedDomainName : ''
  MYSQL_DATABASE: provision_mysql_history ? mysqlDb.name : ''
  MYSQL_USER: ident.history.name
  MYSQL_SSL_VERIFY_IDENTITY: 'true'
  RETAIL_ALLOWED_HOSTS: '${name}-history.azurewebsites.net'
}

var roleEnvironment = toObject(roles, r => r, r => {
  AZURE_CLIENT_ID: ident[r].clientId
  APPLICATIONINSIGHTS_AUTHENTICATION_STRING: 'ClientId=${ident[r].clientId};Authorization=AAD'
})

var acaDomain = acaEnvironment.properties.defaultDomain
var profileUrl = 'https://${name}-profile.${acaDomain}'
var paymentUrl = 'https://${name}-payment.${acaDomain}'
var historyUrl = 'https://${name}-history.azurewebsites.net'

var webEnvironment = {
  RETAIL_ORDERS_URL: catalog_order_base_url
  RETAIL_PROFILE_URL: profileUrl
  RETAIL_HISTORY_URL: historyUrl
  RETAIL_ALLOWED_HOSTS: join(filter(['${name}-web.azurewebsites.net', edgeHost, customFqdn], x => !empty(x)), ',')
  RETAIL_PUBLIC_ORIGINS: join(webRedirects, ',')
  AZURE_CLIENT_OBJECT_ID: ident.web.principalId
  RETAIL_SUPPORT_ENABLED: toLower(string(support_enabled))
  FOUNDRY_PROJECT_ENDPOINT: foundry.?project_endpoint ?? ''
  FOUNDRY_AGENT_NAME: foundry.?agent_name ?? ''
  FOUNDRY_AGENT_VERSION: foundry.?agent_version ?? ''
  FOUNDRY_MODEL_DEPLOYMENT: foundry.?model_deployment ?? ''
  FOUNDRY_HARNESS: 'microsoft_copilot_preview'
  RETAIL_CUSTOMER_AUTH_CLIENT_SECRET: '@Microsoft.KeyVault(VaultName=${vault.name};SecretName=${customer_oidc_secret_name})'
}

var webLocalAuthEnvironment = localCustomerAuth ? {
  RETAIL_AUTH_MODE: 'local'
  RETAIL_SESSION_SECRET: '@Microsoft.KeyVault(VaultName=${vault.name};SecretName=${customer_session_secret_name})'
} : {}

var ordersEnvironment = union(commonEnvironment, sqlEnvironment, roleEnvironment.orders, {
  AZURE_CLIENT_ID: ident.orders.clientId
  COSMOS_ENDPOINT: cosmos.properties.documentEndpoint
  COSMOS_DATABASE: cosmosDb.name
  COSMOS_CONTAINER: cosmosContainer.name
  RETAIL_PAYMENT_URL: paymentUrl
  RETAIL_ALLOWED_HOSTS: ordersAllowedHost
})

var webSettings = union(commonEnvironment, redisEnvironment, webEnvironment, webLocalAuthEnvironment, roleEnvironment.web, { WEBSITES_PORT: '8080' })
var historySettings = union(commonEnvironment, historyEnvironment, roleEnvironment.history, { WEBSITES_PORT: '8080' })

func toSettings(settings object) array => map(items(settings), e => { name: e.key, value: e.value })

// ───────────────────────── AKS ─────────────────────────
resource aksControlPlane 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: '${name}-aks-controlplane'
  location: location
  tags: resourceTags
}

resource aksKubelet 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: '${name}-aks-kubelet'
  location: location
  tags: resourceTags
}

resource aksNetwork 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(vnet.id, aksControlPlane.id, roleNetworkContributor)
  scope: vnet
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleNetworkContributor)
    principalId: aksControlPlane.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource aksKubeletOperator 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(aksKubelet.id, aksControlPlane.id, roleManagedIdentityOperator)
  scope: aksKubelet
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleManagedIdentityOperator)
    principalId: aksControlPlane.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource aks 'Microsoft.ContainerService/managedClusters@2025-05-01' = {
  name: '${name}-aks'
  location: location
  tags: resourceTags
  sku: { name: 'Base', tier: zr ? 'Standard' : 'Free' }
  dependsOn: [aksNetwork, aksKubeletOperator]
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${aksControlPlane.id}': {} }
  }
  properties: {
    dnsPrefix: '${name}-aks'
    disableLocalAccounts: true
    enableRBAC: true
    oidcIssuerProfile: { enabled: true }
    securityProfile: { workloadIdentity: { enabled: true } }
    autoUpgradeProfile: { upgradeChannel: 'patch', nodeOSUpgradeChannel: 'NodeImage' }
    identityProfile: {
      kubeletidentity: {
        resourceId: aksKubelet.id
        clientId: aksKubelet.properties.clientId
        objectId: aksKubelet.properties.principalId
      }
    }
    aadProfile: {
      managed: true
      enableAzureRBAC: true
      tenantID: tenant_id
      adminGroupObjectIDs: aks_admin_group_object_ids
    }
    agentPoolProfiles: [
      {
        name: 'system'
        mode: 'System'
        type: 'VirtualMachineScaleSets'
        // Pool zones are immutable; one node per zone minimum.
        ...(zr ? { availabilityZones: ['1', '2', '3'] } : {})
        count: zr ? max(aks_node_count, 3) : aks_node_count
        vmSize: aks_node_vm_size
        osDiskSizeGB: 64
        osDiskType: 'Managed'
        enableEncryptionAtHost: true
        vnetSubnetID: subnetId(vnet.id, 'aks')
        maxPods: 50
        upgradeSettings: { maxSurge: '1' }
      }
    ]
    apiServerAccessProfile: isPrivate ? {
      enablePrivateCluster: true
      enablePrivateClusterPublicFQDN: false
      privateDNSZone: 'system'
    } : {
      enablePrivateCluster: false
      authorizedIPRanges: aks_api_allowed_cidrs
    }
    networkProfile: {
      networkPlugin: 'azure'
      networkPluginMode: 'overlay'
      networkPolicy: 'calico'
      podCidr: '10.244.0.0/16'
      serviceCidr: '10.250.0.0/16'
      dnsServiceIP: '10.250.0.10'
      loadBalancerSku: 'standard'
      outboundType: isPrivate ? 'loadBalancer' : 'userAssignedNATGateway'
    }
    addonProfiles: {
      omsagent: {
        enabled: true
        config: {
          logAnalyticsWorkspaceResourceID: logs.id
          useAADAuth: 'true'
        }
      }
    }
  }
}

resource ordersFederation 'Microsoft.ManagedIdentity/userAssignedIdentities/federatedIdentityCredentials@2023-01-31' = {
  parent: idOrders
  name: 'aks-retail-orders'
  properties: {
    audiences: ['api://AzureADTokenExchange']
    issuer: aks.properties.oidcIssuerProfile.issuerURL
    subject: 'system:serviceaccount:retail:orders'
  }
}

resource aksPull 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(acr.id, aksKubelet.id, roleAcrPull)
  scope: acr
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleAcrPull)
    principalId: aksKubelet.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource runtimePull 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for r in ['web', 'history', 'profile', 'payment']: {
  name: guid(acr.id, identId[r], roleAcrPull)
  scope: acr
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleAcrPull)
    principalId: ident[r].principalId
    principalType: 'ServicePrincipal'
  }
}]

// ───────────────────────── App Service (web + history) ─────────────────────────
resource webPlan 'Microsoft.Web/serverfarms@2024-04-01' = {
  name: '${name}-web-plan'
  location: location
  tags: resourceTags
  kind: 'linux'
  sku: zrWeb ? { name: 'P0v3', tier: 'Premium0V3', capacity: 2 } : { name: 'P0v3', tier: 'Premium0V3' }
  properties: { reserved: true, ...(zrWeb ? { zoneRedundant: true } : {}) }
}

var scmRestrictions = isPrivate ? [] : map(operatorCidrs, c => {
  name: 'approved-${replace(c, '/', '-')}'
  ipAddress: c
  action: 'Allow'
  priority: 100 + indexOf(operatorCidrs, c)
})

var historyRestrictions = isPrivate ? [] : concat([
  {
    name: 'runtime-egress'
    ipAddress: egressCidr
    action: 'Allow'
    priority: 10
  }
], map(operatorCidrs, c => {
  name: 'operator-${indexOf(operatorCidrs, c)}'
  ipAddress: c
  action: 'Allow'
  priority: 100 + indexOf(operatorCidrs, c)
}))

var webImage = 'DOCKER|${acr.properties.loginServer}/retail-web@${image_digests[?'web'] ?? ''}'
var historyImage = 'DOCKER|${acr.properties.loginServer}/retail-history@${image_digests[?'history'] ?? ''}'

resource webApp 'Microsoft.Web/sites@2024-04-01' = {
  name: '${name}-web'
  location: location
  kind: provision_application_containers ? 'app,linux,container' : 'app,linux'
  tags: resourceTags
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${identId.web}': {} }
  }
  properties: {
    serverFarmId: webPlan.id
    httpsOnly: true
    enabled: enable_application_runtime
    publicNetworkAccess: isPrivate ? 'Disabled' : 'Enabled'
    virtualNetworkSubnetId: subnetId(vnet.id, 'web')
    vnetImagePullEnabled: isPrivate
    vnetRouteAllEnabled: true
    keyVaultReferenceIdentity: identId.web
    siteConfig: {
      alwaysOn: true
      minTlsVersion: '1.2'
      scmMinTlsVersion: '1.2'
      ftpsState: 'Disabled'
      http20Enabled: true
      remoteDebuggingEnabled: false
      healthCheckPath: '/healthz'
      vnetRouteAllEnabled: true
      appCommandLine: 'python -m retail.service web'
      linuxFxVersion: provision_application_containers ? webImage : 'PYTHON|3.12'
      acrUseManagedIdentityCreds: provision_application_containers
      acrUserManagedIdentityID: provision_application_containers ? ident.web.clientId : null
      ipSecurityRestrictionsDefaultAction: 'Deny'
      scmIpSecurityRestrictionsDefaultAction: 'Deny'
      // Without Front Door (app-only) the app is reachable only through its private endpoint, plus operator CIDRs in public mode.
      ipSecurityRestrictions: deploy_edge ? [
        {
          name: 'front-door-only'
          priority: 100
          action: 'Allow'
          tag: 'ServiceTag'
          ipAddress: 'AzureFrontDoor.Backend'
          headers: { 'x-azure-fdid': [edge!.properties.frontDoorId] }
        }
      ] : scmRestrictions
      scmIpSecurityRestrictions: scmRestrictions
      appSettings: concat(toSettings(webSettings), [{ name: 'WEBSITE_HEALTHCHECK_MAXPINGFAILURES', value: '2' }])
    }
  }
}

resource webAuth 'Microsoft.Web/sites/config@2024-04-01' = {
  parent: webApp
  name: 'authsettingsV2'
  properties: {
    platform: { enabled: !localCustomerAuth }
    globalValidation: {
      requireAuthentication: !localCustomerAuth
      unauthenticatedClientAction: 'RedirectToLoginPage'
      redirectToProvider: 'azureactivedirectory'
      excludedPaths: ['/healthz']
    }
    identityProviders: {
      azureActiveDirectory: {
        enabled: true
        registration: {
          openIdIssuer: customerIssuer
          clientId: customer_jwt_audience
          clientSecretSettingName: 'RETAIL_CUSTOMER_AUTH_CLIENT_SECRET'
        }
        validation: { allowedAudiences: [customer_jwt_audience] }
        login: { loginParameters: ['scope=openid profile offline_access'] }
      }
    }
    login: {
      tokenStore: { enabled: true }
      allowedExternalRedirectUrls: webRedirects
    }
    httpSettings: {
      requireHttps: true
      forwardProxy: { convention: 'Standard' }
    }
  }
}

resource webLogs 'Microsoft.Web/sites/config@2024-04-01' = {
  parent: webApp
  name: 'logs'
  properties: {
    detailedErrorMessages: { enabled: false }
    failedRequestsTracing: { enabled: false }
    httpLogs: { fileSystem: { enabled: true, retentionInDays: 3, retentionInMb: 25 } }
  }
}

resource webFtp 'Microsoft.Web/sites/basicPublishingCredentialsPolicies@2024-04-01' = {
  parent: webApp
  name: 'ftp'
  properties: { allow: false }
}

resource webScm 'Microsoft.Web/sites/basicPublishingCredentialsPolicies@2024-04-01' = {
  parent: webApp
  name: 'scm'
  properties: { allow: false }
}

resource historyApp 'Microsoft.Web/sites@2024-04-01' = {
  name: '${name}-history'
  location: location
  kind: provision_application_containers ? 'app,linux,container' : 'app,linux'
  tags: resourceTags
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${identId.history}': {} }
  }
  properties: {
    serverFarmId: webPlan.id
    httpsOnly: true
    enabled: enable_application_runtime && provision_mysql_history
    publicNetworkAccess: isPrivate ? 'Disabled' : 'Enabled'
    virtualNetworkSubnetId: subnetId(vnet.id, 'web')
    vnetImagePullEnabled: isPrivate
    vnetRouteAllEnabled: true
    siteConfig: {
      alwaysOn: true
      minTlsVersion: '1.2'
      scmMinTlsVersion: '1.2'
      ftpsState: 'Disabled'
      http20Enabled: true
      remoteDebuggingEnabled: false
      healthCheckPath: '/healthz'
      vnetRouteAllEnabled: true
      appCommandLine: 'python -m retail.service history'
      linuxFxVersion: provision_application_containers ? historyImage : 'PYTHON|3.12'
      acrUseManagedIdentityCreds: provision_application_containers
      acrUserManagedIdentityID: provision_application_containers ? ident.history.clientId : null
      ipSecurityRestrictionsDefaultAction: 'Deny'
      scmIpSecurityRestrictionsDefaultAction: 'Deny'
      ipSecurityRestrictions: historyRestrictions
      scmIpSecurityRestrictions: scmRestrictions
      appSettings: concat(toSettings(historySettings), [{ name: 'WEBSITE_HEALTHCHECK_MAXPINGFAILURES', value: '2' }])
    }
  }
}

resource historyAuth 'Microsoft.Web/sites/config@2024-04-01' = {
  parent: historyApp
  name: 'authsettingsV2'
  properties: {
    platform: { enabled: true }
    globalValidation: {
      requireAuthentication: true
      unauthenticatedClientAction: 'Return401'
      redirectToProvider: 'azureactivedirectory'
      excludedPaths: ['/healthz']
    }
    identityProviders: {
      azureActiveDirectory: {
        enabled: true
        registration: {
          openIdIssuer: tokenIssuer
          clientId: api_auth_client_id
        }
        validation: {
          allowedAudiences: [api_audience]
          defaultAuthorizationPolicy: {
            allowedApplications: [ident.web.clientId]
            allowedPrincipals: { identities: [ident.web.principalId] }
          }
        }
      }
    }
    login: { tokenStore: { enabled: false } }
    httpSettings: { requireHttps: true }
  }
}

resource historyLogs 'Microsoft.Web/sites/config@2024-04-01' = {
  parent: historyApp
  name: 'logs'
  properties: {
    detailedErrorMessages: { enabled: false }
    failedRequestsTracing: { enabled: false }
    httpLogs: { fileSystem: { enabled: true, retentionInDays: 3, retentionInMb: 25 } }
  }
}

resource historyFtp 'Microsoft.Web/sites/basicPublishingCredentialsPolicies@2024-04-01' = {
  parent: historyApp
  name: 'ftp'
  properties: { allow: false }
}

resource historyScm 'Microsoft.Web/sites/basicPublishingCredentialsPolicies@2024-04-01' = {
  parent: historyApp
  name: 'scm'
  properties: { allow: false }
}

// Front Door origin → web app (managed Private Link in private mode; operator approval required)
resource originGroup 'Microsoft.Cdn/profiles/originGroups@2024-02-01' = if (deploy_edge) {
  parent: edge
  name: 'web'
  properties: {
    sessionAffinityState: 'Disabled'
    loadBalancingSettings: { sampleSize: 4, successfulSamplesRequired: 3 }
    healthProbeSettings: {
      probeIntervalInSeconds: empty(dr_secondary_web_origin) ? 60 : 30
      probePath: '/healthz'
      probeProtocol: 'Https'
      probeRequestType: 'GET'
    }
  }
}

resource origin 'Microsoft.Cdn/profiles/originGroups/origins@2024-02-01' = if (deploy_edge) {
  parent: originGroup
  name: 'web'
  properties: {
    hostName: webApp.properties.defaultHostName
    originHostHeader: webApp.properties.defaultHostName
    enforceCertificateNameCheck: true
    httpPort: 80
    httpsPort: 443
    priority: 1
    weight: 1000
    enabledState: 'Enabled'
    sharedPrivateLinkResource: isPrivate ? {
      privateLink: { id: webApp.id }
      privateLinkLocation: location
      groupId: 'sites'
      requestMessage: 'Retail Front Door origin; operator approval required'
    } : null
  }
}

// DR Tier 1: warm secondary web origin (priority 2). Front Door fails over automatically when the primary /healthz probe fails.
resource drOrigin 'Microsoft.Cdn/profiles/originGroups/origins@2024-02-01' = if (deploy_edge && !empty(dr_secondary_web_origin)) {
  parent: originGroup
  name: 'web-dr'
  properties: {
    hostName: dr_secondary_web_origin.?host ?? ''
    originHostHeader: dr_secondary_web_origin.?host ?? ''
    enforceCertificateNameCheck: true
    httpPort: 80
    httpsPort: 443
    priority: 2
    weight: 1000
    enabledState: 'Enabled'
    sharedPrivateLinkResource: {
      privateLink: { id: dr_secondary_web_origin.?id ?? '' }
      privateLinkLocation: dr_secondary_web_origin.?location ?? ''
      groupId: 'sites'
      requestMessage: 'Retail Front Door DR origin; operator approval required'
    }
  }
}

resource route 'Microsoft.Cdn/profiles/afdEndpoints/routes@2024-02-01' = if (deploy_edge) {
  parent: edgeEndpoint
  name: 'web'
  dependsOn: [origin]
  properties: {
    originGroup: { id: originGroup!.id }
    customDomains: hasDomain ? [{ id: customDomain!.id }] : []
    supportedProtocols: ['Http', 'Https']
    patternsToMatch: ['/*']
    forwardingProtocol: 'HttpsOnly'
    httpsRedirect: 'Enabled'
    linkToDefaultDomain: 'Enabled'
  }
}

// ───────────────────────── Container Apps (profile, payment) ─────────────────────────
resource acaEnvironment 'Microsoft.App/managedEnvironments@2024-10-02-preview' = {
  name: '${name}-aca'
  location: location
  tags: resourceTags
  properties: {
    vnetConfiguration: {
      infrastructureSubnetId: subnetId(vnet.id, 'aca')
      internal: true
    }
    publicNetworkAccess: 'Disabled'
    ...(zr ? { zoneRedundant: true } : {})
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logs.properties.customerId
        sharedKey: logs.listKeys().primarySharedKey
      }
    }
    workloadProfiles: [{ name: 'Consumption', workloadProfileType: 'Consumption' }]
  }
}

module acaDns 'aca-dns.bicep' = {
  name: '${name}-aca-dns'
  params: {
    defaultDomain: acaEnvironment.properties.defaultDomain
    staticIp: acaEnvironment.properties.staticIp
    virtualNetworkId: vnet.id
    linkName: '${name}-aca'
    tags: resourceTags
  }
}

resource containerApps 'Microsoft.App/containerApps@2024-03-01' = [for r in ['profile', 'payment']: if (deployContainerApps) {
  name: '${name}-${r}'
  location: location
  tags: resourceTags
  dependsOn: [runtimePull]
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${identId[r]}': {} }
  }
  properties: {
    managedEnvironmentId: acaEnvironment.id
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      registries: [{ server: acr.properties.loginServer, identity: identId[r] }]
      ingress: {
        external: true
        allowInsecure: false
        targetPort: 8080
        transport: 'http'
        traffic: [{ latestRevision: true, weight: 100 }]
      }
    }
    template: {
      scale: { minReplicas: enable_application_runtime ? 1 : 0, maxReplicas: 2 }
      containers: [
        {
          name: r
          image: '${acr.properties.loginServer}/retail-${r}@${image_digests[?r] ?? ''}'
          command: ['python', '-m', 'retail.service']
          args: [r]
          resources: { cpu: json('0.25'), memory: '0.5Gi' }
          env: toSettings(union(commonEnvironment, r == 'profile' ? profileEnvironment : paymentEnvironment, roleEnvironment[r], { RETAIL_ALLOWED_HOSTS: '${name}-${r}.${acaDomain}' }))
          probes: [
            { type: 'Liveness', tcpSocket: { port: 8080 } }
            { type: 'Readiness', tcpSocket: { port: 8080 } }
          ]
        }
      ]
    }
  }
}]

// ───────────────────────── Functions (Flex Consumption) ─────────────────────────
resource functionsPlan 'Microsoft.Web/serverfarms@2024-04-01' = {
  name: '${name}-flex-plan'
  location: location
  tags: resourceTags
  kind: 'functionapp'
  sku: { name: 'FC1', tier: 'FlexConsumption' }
  properties: { reserved: true, ...(zr ? { zoneRedundant: true } : {}) }
}

var busFqdn = '${name}-bus.servicebus.windows.net'

resource fulfillmentApp 'Microsoft.Web/sites@2024-04-01' = {
  name: '${name}-fulfillment'
  location: location
  kind: 'functionapp,linux'
  tags: resourceTags
  dependsOn: [functionBlob, functionTable]
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${identId.fulfillment}': {} }
  }
  properties: {
    serverFarmId: functionsPlan.id
    httpsOnly: true
    enabled: enable_fulfillment
    publicNetworkAccess: 'Disabled'
    virtualNetworkSubnetId: subnetId(vnet.id, 'functions')
    siteConfig: {
      minTlsVersion: '1.2'
      scmMinTlsVersion: '1.2'
      remoteDebuggingEnabled: false
      appSettings: toSettings(union(commonEnvironment, {
        AZURE_CLIENT_ID: ident.fulfillment.clientId
        AzureWebJobsStorage__accountName: functionStorage.name
        AzureWebJobsStorage__credential: 'managedidentity'
        AzureWebJobsStorage__clientId: ident.fulfillment.clientId
        ServiceBusConnection__fullyQualifiedNamespace: busFqdn
        ServiceBusConnection__credential: 'managedidentity'
        ServiceBusConnection__clientId: ident.fulfillment.clientId
        SERVICE_BUS_FQDN: busFqdn
        SERVICE_BUS_QUEUE: 'fulfillment'
        LOYALTY_EVENTS_QUEUE: loyaltyEventsQueue
        RETAIL_ORDERS_URL: catalog_order_base_url
        RETAIL_ALLOWED_HOSTS: '${name}-fulfillment.azurewebsites.net'
        APPLICATIONINSIGHTS_AUTHENTICATION_STRING: 'ClientId=${ident.fulfillment.clientId};Authorization=AAD'
      }))
    }
    functionAppConfig: {
      deployment: {
        storage: {
          type: 'blobContainer'
          value: '${functionStorage.properties.primaryEndpoints.blob}${deploymentContainer.name}'
          authentication: {
            type: 'UserAssignedIdentity'
            userAssignedIdentityResourceId: identId.fulfillment
          }
        }
      }
      runtime: { name: 'python', version: '3.12' }
      scaleAndConcurrency: { maximumInstanceCount: 40, instanceMemoryMB: 512 }
    }
  }
}

resource fulfillmentScm 'Microsoft.Web/sites/basicPublishingCredentialsPolicies@2024-04-01' = {
  parent: fulfillmentApp
  name: 'scm'
  properties: { allow: false }
}

// ───────────────────────── Private Foundry infrastructure (disabled by default; private mode only) ─────────────────────────
module foundryInfra 'foundry.bicep' = if (foundryEnabled) {
  name: '${name}-foundry-infra'
  params: {
    name: foundryName
    location: location
    tags: resourceTags
    virtualNetworkId: vnet.id
    endpointSubnetId: subnetId(vnet.id, 'endpoints')
    agentSubnetId: subnetId(vnet.id, agentSubnetName)
    webPrincipalId: idWeb.properties.principalId
    governanceWorkspaceId: '/subscriptions/${subscription().subscriptionId}/resourceGroups/McapsGovernance/providers/Microsoft.OperationalInsights/workspaces/mcaps${substring(replace(subscription().subscriptionId, '-', ''), 12, 20)}-la'
    modelSku: foundry_infrastructure.?model_sku ?? 'GlobalStandard'
    modelCapacity: foundry_infrastructure.?model_capacity ?? 10
  }
}

// ───────────────────────── Foundry access (optional, public mode only) ─────────────────────────
module foundryAccess 'foundry-access.bicep' = if (support_enabled && !isPrivate && !empty(foundry)) {
  name: '${name}-foundry-access'
  scope: resourceGroup(split(foundry.?project_resource_id ?? '/subscriptions/x/resourceGroups/x', '/')[2], split(foundry.?project_resource_id ?? '/subscriptions/x/resourceGroups/x', '/')[4])
  params: {
    projectResourceId: foundry.?project_resource_id ?? ''
    principalId: ident.web.principalId
  }
}

// ───────────────────────── private endpoints ─────────────────────────
var allEndpointTargetsAll = [
  { key: 'sql', id: sql.id, group: 'sqlServer', zone: 'sql' }
  { key: 'cosmos', id: cosmos.id, group: 'Sql', zone: 'cosmos' }
  { key: 'redis', id: redis.id, group: 'redisEnterprise', zone: 'redis' }
  { key: 'bus', id: deploy_service_bus ? bus.id : '', group: 'namespace', zone: 'bus' }
  { key: 'vault', id: vault.id, group: 'vault', zone: 'vault' }
  { key: 'acr', id: acr.id, group: 'registry', zone: 'acr' }
  { key: 'blob', id: functionStorage.id, group: 'blob', zone: 'blob' }
  { key: 'table', id: functionStorage.id, group: 'table', zone: 'table' }
  { key: 'web', id: webApp.id, group: 'sites', zone: 'web' }
  { key: 'history', id: historyApp.id, group: 'sites', zone: 'web' }
  { key: 'functions', id: fulfillmentApp.id, group: 'sites', zone: 'web' }
]

var allEndpointTargets = filter(allEndpointTargetsAll, t => deploy_service_bus || t.key != 'bus')
// Redis is always private, even in public mode.
resource privateEndpoints 'Microsoft.Network/privateEndpoints@2024-05-01' = [for t in (isPrivate ? allEndpointTargets : [allEndpointTargets[2]]): {
  name: '${name}-${t.key}-pe'
  location: location
  tags: resourceTags
  dependsOn: [zones]
  properties: {
    subnet: { id: subnetId(vnet.id, 'endpoints') }
    privateLinkServiceConnections: [
      {
        name: t.key
        properties: {
          privateLinkServiceId: t.id
          groupIds: [t.group]
        }
      }
    ]
  }
}]

resource privateEndpointDns 'Microsoft.Network/privateEndpoints/privateDnsZoneGroups@2024-05-01' = [for (t, i) in (isPrivate ? allEndpointTargets : [allEndpointTargets[2]]): {
  parent: privateEndpoints[i]
  name: 'default'
  properties: {
    privateDnsZoneConfigs: [
      {
        name: t.zone
        properties: { privateDnsZoneId: resourceId('Microsoft.Network/privateDnsZones', privateZones[indexOf(map(privateZones, z => z.key), t.zone)].zone) }
      }
    ]
  }
}]

// ───────────────────────── diagnostics ─────────────────────────
resource sqlDiagnostics 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'sql-audit'
  scope: sqlDb
  dependsOn: [sqlAudit]
  properties: {
    workspaceId: logs.id
    logs: [{ category: 'SQLSecurityAuditEvents', enabled: true }]
  }
}

resource vaultDiagnostics 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'vault-audit'
  scope: vault
  properties: {
    workspaceId: logs.id
    logs: [{ category: 'AuditEvent', enabled: true }]
  }
}

resource blobDiagnostics 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'blob-audit'
  scope: blobService
  properties: {
    workspaceId: logs.id
    logAnalyticsDestinationType: 'Dedicated'
    logs: [
      { category: 'StorageRead', enabled: true }
      { category: 'StorageWrite', enabled: true }
      { category: 'StorageDelete', enabled: true }
    ]
  }
}

resource edgeDiagnostics 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = if (deploy_edge) {
  name: 'edge-logs'
  scope: edge
  properties: {
    workspaceId: logs.id
    logs: [
      { category: 'FrontDoorAccessLog', enabled: true }
      { category: 'FrontDoorHealthProbeLog', enabled: true }
      { category: 'FrontDoorWebApplicationFirewallLog', enabled: true }
    ]
  }
}

// ───────────────────────── outputs ─────────────────────────
output network_mode string = network_mode
output public_egress_ip string = isPrivate ? '' : egressIp!.properties.ipAddress
output service_bus_sku string = deploy_service_bus ? (premiumBus ? 'Premium' : 'Standard') : 'None'
output zone_redundancy object = {
  enabled: zr
  cosmos: zrCosmos
  web_plan: zrWeb
  aks_zones: zr ? ['1', '2', '3'] : []
  aks_node_vm_size: aks_node_vm_size
}
output orders_ingress object = {
  hostname: ordersHostname
  private_ip: ordersIngressIp
  subnet_name: 'ingress'
  tls_secret: 'orders-ingress-tls'
}
output endpoints object = {
  storefront: deploy_edge ? 'https://${edgeHost}' : ''
  registry: acr.properties.loginServer
  aks_name: aks.name
  orders: catalog_order_base_url
  profile: profileUrl
  payment: paymentUrl
  history: historyUrl
  vault: vault.properties.vaultUri
}

@secure()
output runtime_configuration object = {
  web: webSettings
  orders: ordersEnvironment
  profile: union(commonEnvironment, profileEnvironment, roleEnvironment.profile, { RETAIL_ALLOWED_HOSTS: '${name}-profile.${acaDomain}' })
  payment: union(commonEnvironment, paymentEnvironment, roleEnvironment.payment, { RETAIL_ALLOWED_HOSTS: '${name}-payment.${acaDomain}' })
  history: union(commonEnvironment, historyEnvironment, roleEnvironment.history)
  worker: union(commonEnvironment, roleEnvironment.fulfillment, {
    AZURE_CLIENT_ID: ident.fulfillment.clientId
    SERVICE_BUS_FQDN: busFqdn
    SERVICE_BUS_QUEUE: 'fulfillment'
    LOYALTY_EVENTS_QUEUE: loyaltyEventsQueue
    RETAIL_ORDERS_URL: catalog_order_base_url
  })
}

output identity_contract object = toObject(roles, r => r, r => {
  client_id: ident[r].clientId
  principal_id: ident[r].principalId
  name: ident[r].name
  resource_id: identId[r]
})
output image_contract object = toObject(items(image_digests), i => i.key, i => '${acr.properties.loginServer}/retail-${i.key}@${i.value}')
output vm_tier object = vmEnabled ? vmTier!.outputs.vm_tier : {}
output private_inventory object = {
  explicit_endpoint_resources: isPrivate ? 10 : 1
  aks_managed_endpoint: isPrivate ? 1 : 0
  dns_zones_including_aks: isPrivate ? 14 : 3
  postgres_mysql_endpoints: 0
  aca_endpoint: 0
  foundry_endpoint: foundryEnabled ? 1 : 0
}
output foundry_infrastructure object = foundryEnabled ? foundryInfra!.outputs.configuration : {}
output remaining_release_gates array = [
  'No application release, migrations, seeds or synthetic purchase probes have run.'
  'Runtime start flags default false. Explicit enablement is not proof of package publication, authentication or business recovery.'
  'Bootstrap ACR artifacts before ACA creation using a separately approved staged release; private ACR/SCM/AKS require a reachable private runner.'
  'Provision least-privilege database principals/schemas using the Entra admin group, and verify MySQL Graph permissions.'
  'Create the OIDC and mock-payment Key Vault secrets outside the IaC deployment, then enable configure_secret_bindings for isolated secret-scoped RBAC.'
  'Approve Front Door managed private endpoint connection in private mode; verify origin TLS/health and DNS.'
  'Publish the orders TLS Secret for the internal LoadBalancer, render actual configuration, and verify DNS/TLS and MI-caller authorization from runtime subnets.'
  'Private mode support is disabled: harness inbound/outbound/state isolation and extra Standard setup resources remain unapproved.'
  'Public Standard Service Bus is Entra-only without an IP firewall; optional public Premium adds CIDR ACLs. Redis stays private.'
  'Public runtimes share a NAT egress address automatically included in data firewalls. Verify actual routes and same-region Storage service endpoint access.'
]








