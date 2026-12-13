// Primary-side DR links, deployed into the PRIMARY resource group: peering, DNS zone links, ACR geo-replica, SQL failover group.
targetScope = 'resourceGroup'

param name string
param primary_vnet_name string
param secondary_vnet_id string
param secondary_location string
@description('Global private DNS zone names in this RG to link to the secondary VNet.')
param private_zone_names array
param acr_name string
param sql_server_name string
param secondary_sql_server_id string = ''
param secondary_sql_server_name string = ''
param sql_database_names array = ['orders']
param enable_acr_replica bool = true
param enable_sql_failover_group bool = false
param tags object = {}

var resourceTags = union({ environment: 'lab', workload: 'retail', 'managed-by': 'bicep' }, tags)

resource primaryVnet 'Microsoft.Network/virtualNetworks@2024-05-01' existing = {
  name: primary_vnet_name
}

resource peeringToSecondary 'Microsoft.Network/virtualNetworks/virtualNetworkPeerings@2024-05-01' = {
  parent: primaryVnet
  name: 'to-secondary'
  properties: {
    remoteVirtualNetwork: { id: secondary_vnet_id }
    allowVirtualNetworkAccess: true
    allowForwardedTraffic: true
    allowGatewayTransit: false
    useRemoteGateways: false
  }
}

resource zones 'Microsoft.Network/privateDnsZones@2024-06-01' existing = [for z in private_zone_names: {
  name: z
}]

resource zoneLinks 'Microsoft.Network/privateDnsZones/virtualNetworkLinks@2024-06-01' = [for (z, i) in private_zone_names: {
  parent: zones[i]
  name: '${name}-dr-${i}'
  location: 'global'
  tags: resourceTags
  properties: {
    registrationEnabled: false
    virtualNetwork: { id: secondary_vnet_id }
  }
}]

// The orders internal zone is intentionally NOT linked here: DR uses its own per-region zone with the same name.

resource acr 'Microsoft.ContainerRegistry/registries@2025-04-01' existing = {
  name: acr_name
}

resource acrReplica 'Microsoft.ContainerRegistry/registries/replications@2025-04-01' = if (enable_acr_replica) {
  parent: acr
  name: secondary_location
  location: secondary_location
  tags: resourceTags
  properties: {
    regionEndpointEnabled: true
    zoneRedundancy: 'Disabled'
  }
}

resource sqlPrimary 'Microsoft.Sql/servers@2023-08-01' existing = {
  name: sql_server_name
}

resource failoverGroup 'Microsoft.Sql/servers/failoverGroups@2023-08-01' = if (enable_sql_failover_group) {
  parent: sqlPrimary
  name: '${name}-orders-fg'
  properties: {
    readWriteEndpoint: {
      failoverPolicy: 'Manual'
    }
    readOnlyEndpoint: { failoverPolicy: 'Disabled' }
    partnerServers: [{ id: secondary_sql_server_id }]
    databases: [for d in sql_database_names: resourceId('Microsoft.Sql/servers/databases', sql_server_name, d)]
  }
}

output failover_group_name string = enable_sql_failover_group ? failoverGroup.name : ''
output secondary_sql_server_name string = secondary_sql_server_name
