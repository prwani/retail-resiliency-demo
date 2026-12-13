// Private endpoint that lets the workload VNet reach the backup account. Lives in the workload resource
// group (it is recreated with the VNet on every redeploy); the account itself stays in the backup RG.
targetScope = 'resourceGroup'

param location string = resourceGroup().location
param name string = 'retailbcp01'
@description('Resource ID of the backup storage account (output of backup-account.bicep).')
param backupAccountId string
param endpointsSubnetId string = resourceId('Microsoft.Network/virtualNetworks/subnets', '${name}-vnet', 'endpoints')
param blobZoneId string = resourceId('Microsoft.Network/privateDnsZones', 'privatelink.blob.${environment().suffixes.storage}')
param tags object = {
  workload: 'retail'
  'managed-by': 'bicep'
}

resource endpoint 'Microsoft.Network/privateEndpoints@2024-05-01' = {
  name: '${name}-backup-blob-pe'
  location: location
  tags: tags
  properties: {
    subnet: { id: endpointsSubnetId }
    privateLinkServiceConnections: [
      { name: 'blob', properties: { privateLinkServiceId: backupAccountId, groupIds: ['blob'] } }
    ]
  }
}

resource dns 'Microsoft.Network/privateEndpoints/privateDnsZoneGroups@2024-05-01' = {
  parent: endpoint
  name: 'default'
  properties: { privateDnsZoneConfigs: [{ name: 'blob', properties: { privateDnsZoneId: blobZoneId } }] }
}
