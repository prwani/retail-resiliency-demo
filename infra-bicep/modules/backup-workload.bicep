// Workload-RG half of backup-protection.bicep: Backup vault role assignments on PostgreSQL, extended
// Recovery Services policy for the VMs, and Azure SQL long-term retention. All targets already exist.
targetScope = 'resourceGroup'

param vaultPrincipalId string
param postgresServerName string
param rsvName string
param sqlServerName string
param sqlDatabaseName string
param protectSql bool = true
param protectPostgres bool = true

var pgLtrBackupRole = 'c088a766-074b-43ba-90d4-1fb21feae531'
var readerRole = 'acdd72a7-3385-48ef-bd42-f606fba81ae7'

resource postgres 'Microsoft.DBforPostgreSQL/flexibleServers@2025-01-01-preview' existing = if (protectPostgres) {
  name: postgresServerName
}

resource pgRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (protectPostgres) {
  scope: postgres
  name: guid(postgres.id, vaultPrincipalId, pgLtrBackupRole)
  properties: {
    principalId: vaultPrincipalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', pgLtrBackupRole)
  }
}

resource rgReader 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(resourceGroup().id, vaultPrincipalId, readerRole)
  properties: {
    principalId: vaultPrincipalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', readerRole)
  }
}

// VM policy with longer retention: daily 30 days, weekly 12 weeks, monthly 6 months.
resource rsv 'Microsoft.RecoveryServices/vaults@2024-10-01' existing = {
  name: rsvName
}

resource vmPolicy 'Microsoft.RecoveryServices/vaults/backupPolicies@2024-10-01' = {
  parent: rsv
  name: 'daily-30d-weekly-12w'
  properties: {
    backupManagementType: 'AzureIaasVM'
    policyType: 'V2'
    instantRpRetentionRangeInDays: 2
    schedulePolicy: {
      schedulePolicyType: 'SimpleSchedulePolicyV2'
      scheduleRunFrequency: 'Daily'
      dailySchedule: { scheduleRunTimes: ['2026-01-01T01:00:00Z'] }
    }
    retentionPolicy: {
      retentionPolicyType: 'LongTermRetentionPolicy'
      dailySchedule: { retentionTimes: ['2026-01-01T01:00:00Z'], retentionDuration: { count: 30, durationType: 'Days' } }
      weeklySchedule: {
        daysOfTheWeek: ['Sunday']
        retentionTimes: ['2026-01-01T01:00:00Z']
        retentionDuration: { count: 12, durationType: 'Weeks' }
      }
      monthlySchedule: {
        retentionScheduleFormatType: 'Weekly'
        retentionScheduleWeekly: { daysOfTheWeek: ['Sunday'], weeksOfTheMonth: ['First'] }
        retentionTimes: ['2026-01-01T01:00:00Z']
        retentionDuration: { count: 6, durationType: 'Months' }
      }
    }
    timeZone: 'UTC'
  }
}

// Azure SQL: 14-day PITR, long-term retention weekly 4 / monthly 12 / yearly 1.
resource sql 'Microsoft.Sql/servers@2023-08-01' existing = if (protectSql) {
  name: sqlServerName
}

resource sqlDb 'Microsoft.Sql/servers/databases@2023-08-01' existing = if (protectSql) {
  parent: sql
  name: sqlDatabaseName
}

resource sqlPitr 'Microsoft.Sql/servers/databases/backupShortTermRetentionPolicies@2023-08-01' = if (protectSql) {
  parent: sqlDb
  name: 'default'
  properties: { retentionDays: 14, diffBackupIntervalInHours: 12 }
}

resource sqlLtr 'Microsoft.Sql/servers/databases/backupLongTermRetentionPolicies@2023-08-01' = if (protectSql) {
  parent: sqlDb
  name: 'default'
  properties: { weeklyRetention: 'P4W', monthlyRetention: 'P12M', yearlyRetention: 'P1Y', weekOfYear: 1 }
}
