// DR secondary-region foundation (network + data-plane shells). Deployed into its own resource group.
// Compute (AKS, web, Functions, Container Apps, Foundry) is intentionally NOT here; see docs/dr/implementation-backlog.md B12.
targetScope = 'resourceGroup'

param name string
param location string
param tenant_id string
param database_admin_object_id string
param database_admin_name string
@description('Secondary VNet /16. Must not overlap the primary 10.40.0.0/16.')
param vnet_cidr string = '10.41.0.0/16'
param primary_vnet_id string
@description('Private DNS zone resource IDs (global privatelink zones owned by the primary RG), keyed sql, bus, cosmos, acr.')
param private_dns_zone_ids object
param cosmos_id string = ''
param acr_id string = ''
param provision_sql bool = true
@description('Creates a Premium Service Bus namespace (about USD 680/month). Off unless approved.')
param provision_service_bus bool = false
param tags object = {}

var resourceTags = union({ environment: 'lab', workload: 'retail', 'managed-by': 'bicep', 'dr-role': 'secondary' }, tags)
var octets = split(vnet_cidr, '.')
var prefix = '${octets[0]}.${octets[1]}'

var subnets = [
  { name: 'aks', cidr: '${prefix}.0.0/22', delegation: '' }
  { name: 'aca', cidr: '${prefix}.4.0/23', delegation: 'Microsoft.App/environments' }
  { name: 'web', cidr: '${prefix}.6.0/26', delegation: 'Microsoft.Web/serverFarms' }
  { name: 'functions', cidr: '${prefix}.7.0/26', delegation: 'Microsoft.App/environments' }
  { name: 'postgres', cidr: '${prefix}.8.0/27', delegation: 'Microsoft.DBforPostgreSQL/flexibleServers' }
  { name: 'mysql', cidr: '${prefix}.9.0/27', delegation: 'Microsoft.DBforMySQL/flexibleServers' }
  { name: 'endpoints', cidr: '${prefix}.10.0/24', delegation: '' }
  { name: 'ingress', cidr: '${prefix}.11.0/27', delegation: '' }
  { name: 'runner', cidr: '${prefix}.12.0/27', delegation: '' }
]

resource nsgs 'Microsoft.Network/networkSecurityGroups@2024-05-01' = [for s in subnets: {
  name: '${name}-dr-${s.name}-nsg'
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

resource vnet 'Microsoft.Network/virtualNetworks@2024-05-01' = {
  name: '${name}-dr-vnet'
  location: location
  tags: resourceTags
  properties: {
    addressSpace: { addressPrefixes: [vnet_cidr] }
    subnets: [for (s, i) in subnets: {
      name: s.name
      properties: {
        addressPrefix: s.cidr
        networkSecurityGroup: { id: nsgs[i].id }
        delegations: empty(s.delegation) ? [] : [
          {
            name: s.name
            properties: { serviceName: s.delegation }
          }
        ]
      }
    }]
  }
}

resource peeringToPrimary 'Microsoft.Network/virtualNetworks/virtualNetworkPeerings@2024-05-01' = {
  parent: vnet
  name: 'to-primary'
  properties: {
    remoteVirtualNetwork: { id: primary_vnet_id }
    allowVirtualNetworkAccess: true
    allowForwardedTraffic: true
    allowGatewayTransit: false
    useRemoteGateways: false
  }
}

var endpointSubnetId = '${vnet.id}/subnets/endpoints'

resource sql 'Microsoft.Sql/servers@2023-08-01' = if (provision_sql) {
  name: '${name}-dr-sql'
  location: location
  tags: resourceTags
  properties: {
    version: '12.0'
    minimalTlsVersion: '1.2'
    publicNetworkAccess: 'Disabled'
    administrators: {
      administratorType: 'ActiveDirectory'
      login: database_admin_name
      sid: database_admin_object_id
      tenantId: tenant_id
      azureADOnlyAuthentication: true
    }
  }
}

resource bus 'Microsoft.ServiceBus/namespaces@2024-01-01' = if (provision_service_bus) {
  name: '${name}-dr-bus'
  location: location
  tags: resourceTags
  sku: { name: 'Premium', tier: 'Premium', capacity: 1 }
  properties: {
    minimumTlsVersion: '1.2'
    disableLocalAuth: true
    publicNetworkAccess: 'Disabled'
    premiumMessagingPartitions: 1
  }
}

var endpointTargets = concat(
  provision_sql ? [{ key: 'sql', id: sql.id, group: 'sqlServer' }] : [],
  provision_service_bus ? [{ key: 'bus', id: bus.id, group: 'namespace' }] : [],
  empty(cosmos_id) ? [] : [{ key: 'cosmos', id: cosmos_id, group: 'Sql' }],
  empty(acr_id) ? [] : [{ key: 'acr', id: acr_id, group: 'registry' }]
)

resource privateEndpoints 'Microsoft.Network/privateEndpoints@2024-05-01' = [for t in endpointTargets: {
  name: '${name}-dr-${t.key}-pe'
  location: location
  tags: resourceTags
  properties: {
    subnet: { id: endpointSubnetId }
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

resource privateEndpointDns 'Microsoft.Network/privateEndpoints/privateDnsZoneGroups@2024-05-01' = [for (t, i) in endpointTargets: {
  parent: privateEndpoints[i]
  name: 'default'
  properties: {
    privateDnsZoneConfigs: [
      {
        name: t.key
        properties: { privateDnsZoneId: private_dns_zone_ids[t.key] }
      }
    ]
  }
}]

output vnet_id string = vnet.id
output vnet_name string = vnet.name
output sql_server_id string = provision_sql ? sql.id : ''
output sql_server_name string = provision_sql ? sql.name : ''
output service_bus_id string = provision_service_bus ? bus.id : ''
