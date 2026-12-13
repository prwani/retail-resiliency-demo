// Azure Backup for the retail landscape: Backup vault (vaulted PostgreSQL + blob backups) and the
// workload-RG pieces (role assignments, Recovery Services policy, SQL long-term retention).
// Deployed to its OWN resource group (survives a teardown of <name>-private-rg). Multi-user authorization
// is intentionally NOT enabled (future hardening). Standalone: it does not touch main.bicep or workload.bicep.
targetScope = 'resourceGroup'

param location string = resourceGroup().location
param name string = 'retailbcp01'
param workloadResourceGroup string = '${name}-private-rg'
@description('Backup vault name.')
param vaultName string = '${name}-bvault'
@description('ZoneRedundant is supported in Sweden Central; use GeoRedundant if cross-region restore is required.')
@allowed(['ZoneRedundant', 'LocallyRedundant', 'GeoRedundant'])
param vaultRedundancy string = 'ZoneRedundant'
param postgresServerName string = '${name}-profiles'
@description('Set false while the PostgreSQL server is parked or absent.')
param protectPostgres bool = true
param backupAccountName string = '${name}bkp'
@description('Set false to skip vaulted backup of the blob backup account.')
param protectBackupAccount bool = true
param backupContainers array = ['db-native', 'csv']
param sqlServerName string = '${name}-sql'
param sqlDatabaseName string = 'orders'
param protectSql bool = true
param rsvName string = '${name}-vm-rsv'
param tags object = {
  workload: 'retail'
  'managed-by': 'bicep'
  purpose: 'backup'
}

resource vault 'Microsoft.DataProtection/backupVaults@2024-04-01' = {
  name: vaultName
  location: location
  tags: tags
  identity: { type: 'SystemAssigned' }
  properties: {
    storageSettings: [{ datastoreType: 'VaultStore', type: vaultRedundancy }]
    securitySettings: {
      softDeleteSettings: { state: 'On', retentionDurationInDays: 14 }
      immutabilitySettings: { state: 'Disabled' }
    }
    featureSettings: vaultRedundancy == 'GeoRedundant' ? { crossRegionRestoreSettings: { state: 'Enabled' } } : null
  }
}

// ───────── PostgreSQL flexible server: weekly logical (vaulted) backup, 12 weeks ─────────
resource pgPolicy 'Microsoft.DataProtection/backupVaults/backupPolicies@2024-04-01' = {
  parent: vault
  name: 'postgres-weekly-12w'
  properties: {
    objectType: 'BackupPolicy'
    datasourceTypes: ['Microsoft.DBforPostgreSQL/flexibleServers']
    policyRules: [
      {
        objectType: 'AzureBackupRule'
        name: 'BackupWeekly'
        backupParameters: { objectType: 'AzureBackupParams', backupType: 'Full' }
        trigger: {
          objectType: 'ScheduleBasedTriggerContext'
          schedule: { repeatingTimeIntervals: ['R/2026-01-04T02:00:00+00:00/P1W'], timeZone: 'UTC' }
          taggingCriteria: [{ isDefault: true, taggingPriority: 99, tagInfo: { tagName: 'Default' } }]
        }
        dataStore: { objectType: 'DataStoreInfoBase', dataStoreType: 'VaultStore' }
      }
      {
        objectType: 'AzureRetentionRule'
        name: 'Default'
        isDefault: true
        lifecycles: [
          {
            deleteAfter: { objectType: 'AbsoluteDeleteOption', duration: 'P12W' }
            sourceDataStore: { objectType: 'DataStoreInfoBase', dataStoreType: 'VaultStore' }
          }
        ]
      }
    ]
  }
}

module pgAccess 'modules/backup-workload.bicep' = {
  name: 'backup-workload-access'
  scope: resourceGroup(workloadResourceGroup)
  params: {
    vaultPrincipalId: vault.identity.principalId
    protectPostgres: protectPostgres
    postgresServerName: postgresServerName
    rsvName: rsvName
    sqlServerName: sqlServerName
    sqlDatabaseName: sqlDatabaseName
    protectSql: protectSql
  }
}

resource pgInstance 'Microsoft.DataProtection/backupVaults/backupInstances@2024-04-01' = if (protectPostgres) {
  parent: vault
  name: postgresServerName
  properties: {
    objectType: 'BackupInstance'
    friendlyName: postgresServerName
    dataSourceInfo: {
      objectType: 'Datasource'
      resourceID: resourceId(workloadResourceGroup, 'Microsoft.DBforPostgreSQL/flexibleServers', postgresServerName)
      resourceName: postgresServerName
      resourceType: 'Microsoft.DBforPostgreSQL/flexibleServers'
      resourceLocation: location
      datasourceType: 'Microsoft.DBforPostgreSQL/flexibleServers'
    }
    policyInfo: { policyId: pgPolicy.id }
  }
  dependsOn: [pgAccess]
}

// ───────── Blob backup account (csv + db-native): daily vaulted backup, 30 days ─────────
var storageBackupContributor = 'e5e2a7ff-d759-4cd2-bb51-3152d37e2eb1'

resource backupAccount 'Microsoft.Storage/storageAccounts@2023-05-01' existing = {
  name: backupAccountName
}

resource blobRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (protectBackupAccount) {
  scope: backupAccount
  name: guid(backupAccount.id, vault.id, storageBackupContributor)
  properties: {
    principalId: vault.identity.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', storageBackupContributor)
  }
}

resource blobPolicy 'Microsoft.DataProtection/backupVaults/backupPolicies@2024-04-01' = {
  parent: vault
  name: 'blob-daily-30d'
  properties: {
    objectType: 'BackupPolicy'
    datasourceTypes: ['Microsoft.Storage/storageAccounts/blobServices']
    policyRules: [
      {
        objectType: 'AzureBackupRule'
        name: 'BackupDaily'
        backupParameters: { objectType: 'AzureBackupParams', backupType: 'Discrete' }
        trigger: {
          objectType: 'ScheduleBasedTriggerContext'
          schedule: { repeatingTimeIntervals: ['R/2026-01-01T03:00:00+00:00/P1D'], timeZone: 'UTC' }
          taggingCriteria: [{ isDefault: true, taggingPriority: 99, tagInfo: { tagName: 'Default' } }]
        }
        dataStore: { objectType: 'DataStoreInfoBase', dataStoreType: 'VaultStore' }
      }
      {
        objectType: 'AzureRetentionRule'
        name: 'Default'
        isDefault: true
        lifecycles: [
          {
            deleteAfter: { objectType: 'AbsoluteDeleteOption', duration: 'P30D' }
            sourceDataStore: { objectType: 'DataStoreInfoBase', dataStoreType: 'VaultStore' }
          }
        ]
      }
    ]
  }
}

resource blobInstance 'Microsoft.DataProtection/backupVaults/backupInstances@2024-04-01' = if (protectBackupAccount) {
  parent: vault
  name: backupAccountName
  properties: {
    objectType: 'BackupInstance'
    friendlyName: backupAccountName
    dataSourceInfo: {
      objectType: 'Datasource'
      resourceID: backupAccount.id
      resourceName: backupAccountName
      resourceType: 'Microsoft.Storage/storageAccounts'
      resourceLocation: location
      datasourceType: 'Microsoft.Storage/storageAccounts/blobServices'
    }
    policyInfo: {
      policyId: blobPolicy.id
      policyParameters: {
        backupDatasourceParametersList: [{ objectType: 'BlobBackupDatasourceParameters', containersList: backupContainers }]
      }
    }
  }
  dependsOn: [blobRole]
}

output backupVaultId string = vault.id
output backupVaultPrincipalId string = vault.identity.principalId
