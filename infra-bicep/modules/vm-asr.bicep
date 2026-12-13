// Azure Site Recovery (Azure-to-Azure) scaffolding in the DR region: vault, replication policy, fabrics, containers,
// container mapping and the ASR cache storage account. Per-VM replication items and the recovery plan are created by
// scripts after the primary VMs exist (disk lists are dynamic); see docs/vm-workloads.md section 6.
// Scope: DR resource group. Off by default; nothing here is deployed by this change.
param name string
param drLocation string
param sourceLocation string
param tags object
@description('Primary-region VM subnet resource IDs allowed (via Microsoft.Storage service endpoint) to write ASR cache data.')
param sourceSubnetIds array = []
param appConsistentMinutes int = 240
param recoveryPointHours int = 24

var vaultName = '${name}-asr-rsv'
var srcFabric = 'asr-a2a-default-${sourceLocation}'
var dstFabric = 'asr-a2a-default-${drLocation}'
var srcContainer = '${srcFabric}-container'
var dstContainer = '${dstFabric}-container'

resource rsv 'Microsoft.RecoveryServices/vaults@2024-10-01' = {
  name: vaultName
  location: drLocation
  tags: tags
  sku: { name: 'RS0', tier: 'Standard' }
  identity: { type: 'SystemAssigned' }
  properties: { publicNetworkAccess: 'Enabled' }
}

resource policy 'Microsoft.RecoveryServices/vaults/replicationPolicies@2024-10-01' = {
  parent: rsv
  name: 'a2a-24h-app-${appConsistentMinutes}m'
  properties: {
    providerSpecificInput: {
      instanceType: 'A2A'
      recoveryPointHistory: recoveryPointHours * 60
      appConsistentFrequencyInMinutes: appConsistentMinutes
      crashConsistentFrequencyInMinutes: 5
      multiVmSyncStatus: 'Enable'
    }
  }
}

resource src 'Microsoft.RecoveryServices/vaults/replicationFabrics@2024-10-01' = {
  parent: rsv
  name: srcFabric
  properties: { customDetails: { instanceType: 'Azure', location: sourceLocation } }
}
resource dst 'Microsoft.RecoveryServices/vaults/replicationFabrics@2024-10-01' = {
  parent: rsv
  name: dstFabric
  properties: { customDetails: { instanceType: 'Azure', location: drLocation } }
}
resource srcC 'Microsoft.RecoveryServices/vaults/replicationFabrics/replicationProtectionContainers@2024-10-01' = {
  parent: src
  name: srcContainer
  properties: { providerSpecificInput: [{ instanceType: 'A2A' }] }
}
resource dstC 'Microsoft.RecoveryServices/vaults/replicationFabrics/replicationProtectionContainers@2024-10-01' = {
  parent: dst
  name: dstContainer
  properties: { providerSpecificInput: [{ instanceType: 'A2A' }] }
}

// Forward (source->DR) and reverse (DR->source, for re-protect after failover) mappings.
resource forward 'Microsoft.RecoveryServices/vaults/replicationFabrics/replicationProtectionContainers/replicationProtectionContainerMappings@2024-10-01' = {
  parent: srcC
  name: 'src-to-dr'
  properties: {
    policyId: policy.id
    targetProtectionContainerId: dstC.id
    providerSpecificInput: { instanceType: 'A2A', agentAutoUpdateStatus: 'Disabled' }
  }
}
resource reverse 'Microsoft.RecoveryServices/vaults/replicationFabrics/replicationProtectionContainers/replicationProtectionContainerMappings@2024-10-01' = {
  parent: dstC
  name: 'dr-to-src'
  properties: {
    policyId: policy.id
    targetProtectionContainerId: srcC.id
    providerSpecificInput: { instanceType: 'A2A', agentAutoUpdateStatus: 'Disabled' }
  }
}

// ASR cache lives in the SOURCE region. The Mobility agent uploads over the Storage.<region> service tag, so it needs
// shared-key access and a reachable endpoint; this is a documented decision point (docs/vm-workloads.md).
resource cache 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: '${name}asrcache'
  location: sourceLocation
  tags: tags
  sku: { name: 'Standard_LRS' }
  kind: 'StorageV2'
  properties: {
    allowBlobPublicAccess: false
    minimumTlsVersion: 'TLS1_2'
    supportsHttpsTrafficOnly: true
    networkAcls: {
      defaultAction: 'Deny'
      bypass: 'AzureServices'
      virtualNetworkRules: [for id in sourceSubnetIds: { id: id, action: 'Allow' }]
    }
  }
}

output vault_name string = rsv.name
output cache_storage_id string = cache.id
output policy_id string = policy.id
