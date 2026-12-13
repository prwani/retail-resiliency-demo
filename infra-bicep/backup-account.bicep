// Durable backup storage for the retail data (db-native dumps and engine-neutral CSV).
// Deployed into its OWN resource group so it survives a teardown of <name>-private-rg.
// Entra-only, no public network access, ZRS, soft delete, and a CanNotDelete lock.
targetScope = 'resourceGroup'

param location string = resourceGroup().location
@description('Storage account name (3-24 lowercase letters/digits).')
param accountName string = 'retailbcp01bkp'
@description('Principals that may read and write blobs (for example the in-VNet runner managed identity).')
param writerPrincipalIds array = []
param tags object = {
  workload: 'retail'
  'managed-by': 'bicep'
  purpose: 'data-backup'
}

var blobDataContributor = 'ba92f5b4-2d11-453d-a403-e96b0029c9fe'

resource account 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: accountName
  location: location
  tags: tags
  sku: { name: 'Standard_ZRS' }
  kind: 'StorageV2'
  properties: {
    allowBlobPublicAccess: false
    allowSharedKeyAccess: false
    minimumTlsVersion: 'TLS1_2'
    publicNetworkAccess: 'Disabled'
    supportsHttpsTrafficOnly: true
    networkAcls: { defaultAction: 'Deny', bypass: 'None' }
  }
}

resource blob 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' = {
  parent: account
  name: 'default'
  properties: {
    deleteRetentionPolicy: { enabled: true, days: 14 }
    containerDeleteRetentionPolicy: { enabled: true, days: 14 }
  }
}

resource dbNative 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: blob
  name: 'db-native'
}

resource csv 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: blob
  name: 'csv'
}

resource writers 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for id in writerPrincipalIds: {
  scope: account
  name: guid(account.id, id, blobDataContributor)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', blobDataContributor)
    principalId: id
    principalType: 'ServicePrincipal'
  }
}]

resource lock 'Microsoft.Authorization/locks@2020-05-01' = {
  scope: account
  name: 'do-not-delete-backups'
  properties: { level: 'CanNotDelete', notes: 'Retail data backups must survive teardown of the workload resource group.' }
}

output accountId string = account.id
output accountName string = account.name
