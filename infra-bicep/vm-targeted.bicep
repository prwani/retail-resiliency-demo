// Targeted, resource-group-scope deployment of ONLY the optional VM tiers (NSGs, four child subnets, vm-workloads.bicep).
// It never re-PUTs the VNet, so paused/other workload resources are not updated. Equivalent to main.bicep with vm_workloads set;
// use it when a full what-if is unavailable. Private mode only; the base stack must already exist.
targetScope = 'resourceGroup'

param name string = 'retailbcp01'
param location string = 'swedencentral'
param adminGroupObjectId string
@description('PUBLIC ssh key only (never a private key).')
param sshPublicKey string
param loyalty bool = true
param wms bool = true
param zone string = ''
param loyaltyWebCount int = 1
param wmsImage string = 'wms:1.0.0'
@secure()
@description('Nobody logs in with it (Entra login). Supply the same value on every staged run: Azure rejects a changed osProfile.adminPassword.')
param adminPassword string = 'P${newGuid()}!x'
param tags object = {
  environment: 'lab'
  'managed-by': 'bicep'
  workload: 'retail'
}

resource vnet 'Microsoft.Network/virtualNetworks@2024-05-01' existing = {
  name: '${name}-vnet'
}
resource nat 'Microsoft.Network/natGateways@2024-05-01' existing = {
  name: '${name}-runner-nat'
}

module vmNet 'modules/vm-network.bicep' = {
  name: '${name}-vm-network'
  params: {
    name: name
    location: location
    tags: tags
    loyalty: loyalty
    wms: wms
    natGatewayId: nat.id
  }
}

var keys = concat(loyalty ? ['loyalty-web', 'loyalty-sql'] : [], wms ? ['wms-app', 'wms-db'] : [])
var cidrKey = {
  'loyalty-web': 'loyaltyWeb'
  'loyalty-sql': 'loyaltySql'
  'wms-app': 'wmsApp'
  'wms-db': 'wmsDb'
}

@batchSize(1)
resource subnets 'Microsoft.Network/virtualNetworks/subnets@2024-05-01' = [for k in keys: {
  parent: vnet
  name: 'vm-${k}'
  properties: {
    addressPrefix: vmNet.outputs.cidrs[cidrKey[k]]
    networkSecurityGroup: { id: resourceId('Microsoft.Network/networkSecurityGroups', '${name}-${k}-nsg') }
    natGateway: { id: nat.id }
    defaultOutboundAccess: false
    privateLinkServiceNetworkPolicies: k == 'loyalty-web' ? 'Disabled' : 'Enabled'
    serviceEndpoints: [{ service: 'Microsoft.Storage' }]
  }
}]

module vmTier 'modules/vm-workloads.bicep' = {
  name: '${name}-vm-workloads'
  dependsOn: [subnets]
  params: {
    name: name
    location: location
    tags: tags
    loyalty: loyalty
    wms: wms
    vnetName: vnet.name
    adminGroupObjectId: adminGroupObjectId
    sshPublicKey: sshPublicKey
    zone: zone
    loyaltyWebCount: loyaltyWebCount
    wmsImage: wmsImage
    adminPassword: adminPassword
    acrName: '${name}acr'
    busName: '${name}-bus'
    vaultZoneId: resourceId('Microsoft.Network/privateDnsZones', 'privatelink.vaultcore.azure.net')
    logsName: '${name}-logs'
    blobZoneId: resourceId('Microsoft.Network/privateDnsZones', 'privatelink.blob.core.windows.net')
    endpointsSubnetId: resourceId('Microsoft.Network/virtualNetworks/subnets', '${name}-vnet', 'endpoints')
  }
}

output vm_tier object = vmTier.outputs.vm_tier
