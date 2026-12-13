targetScope = 'subscription'

param location string = 'swedencentral'
param resourceGroupName string
param storageAccountName string
param operatorObjectId string
param operatorIp string

resource stateGroup 'Microsoft.Resources/resourceGroups@2024-03-01' = {
  name: resourceGroupName
  location: location
  tags: {
    environment: 'lab'
    workload: 'retail'
    purpose: 'terraform-state'
    'managed-by': 'bicep-bootstrap'
  }
}

module storage './storage.bicep' = {
  name: 'retail-state-storage'
  scope: stateGroup
  params: {
    location: location
    storageAccountName: storageAccountName
    operatorObjectId: operatorObjectId
    operatorIp: operatorIp
  }
}

output stateStorageId string = storage.outputs.storageId
