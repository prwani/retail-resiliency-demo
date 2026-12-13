// Optional VM tiers for Azure Site Recovery (ASR) coverage. Off by default (see vm_workloads in main.bicep).
//   Loyalty (Windows): IIS + .NET API VM(s) behind an internal LB/Private Link Service, SQL Server VM. DR Tier 2 (higher RTO).
//   WMS (Linux): app VM (container from ACR) + PostgreSQL VM. DR Tier 1 (warm standby, see vm-wms-standby.bicep).
// Private mode only. Runs inside the retail resource group; subnets/NSGs come from vm-network.bicep through workload.bicep.
param name string
param location string
param tags object
param loyalty bool
param wms bool
param vnetName string
param adminGroupObjectId string
param sshPublicKey string = ''
param zone string = ''
param zoneRedundancy bool = false
param loyaltyWebSize string = 'Standard_D2s_v5'
param loyaltySqlSize string = 'Standard_D4s_v5'
param wmsAppSize string = 'Standard_D2s_v5'
param wmsDbSize string = 'Standard_D4s_v5'
param loyaltyWebCount int = 1
@description('ACR repository@digest or repository:tag already built with az acr build, e.g. wms:1.0.0.')
param wmsImage string = 'wms:1.0.0'
param acrName string
param busName string
param deploy_service_bus bool = true
param vaultZoneId string
param logsName string
param blobZoneId string
param endpointsSubnetId string
param standbyCidr string = '10.41.13.96/27'

// Generated per deployment; nobody logs in with it (Entra login), so it is never needed again.
@secure()
param adminPassword string = 'P${newGuid()}!x'

var roleServiceBusReceiver = '4f6d3b9b-027b-4f4c-9142-0e5a2a2247e0'
var roleBlobReader = '2a2b9908-6ea1-4ae2-8e65-a410df84e7d1'
var roleAcrPull = '7f951dda-4ed3-4680-a7ca-43fe172d538d'
var roleKvSecretsUser = '4633458b-17de-408a-b874-0445c86b69e6'
var roleKvSecretsOfficer = 'b86a8fe4-44ce-4948-aee5-eccb2c155cd7'

func sub(vnet string, subnet string) string => resourceId('Microsoft.Network/virtualNetworks/subnets', vnet, subnet)

var webSubnet = sub(vnetName, 'vm-loyalty-web')
var sqlSubnet = sub(vnetName, 'vm-loyalty-sql')
var wmsAppSubnet = sub(vnetName, 'vm-wms-app')
var wmsDbSubnet = sub(vnetName, 'vm-wms-db')
var sqlIp = '10.40.13.36'
var dbIp = '10.40.13.100'
var vmTags = union(tags, { workload: 'vm-tier' })

resource acr 'Microsoft.ContainerRegistry/registries@2025-04-01' existing = { name: acrName }
resource bus 'Microsoft.ServiceBus/namespaces@2024-01-01' existing = if (deploy_service_bus) { name: busName }
resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' existing = { name: logsName }

// ───────── dedicated Key Vaults (RBAC, private endpoint only, existing vaultcore zone); the retail vault is not used ─────────
// Three vaults so each reader can only reach the secrets it needs: loyalty (SQL secret), wms (app DB password), wms-repl (replication password).
var kvDefs = [
  { key: 'loyalty', enabled: loyalty, vaultName: '${name}-lykv' }
  { key: 'wms', enabled: wms, vaultName: '${name}-wmskv' }
  { key: 'wmsrepl', enabled: wms, vaultName: '${name}-wmsrk' }
]
resource kvs 'Microsoft.KeyVault/vaults@2023-07-01' = [for d in kvDefs: if (d.enabled) {
  name: d.vaultName
  location: location
  tags: tags
  properties: {
    tenantId: tenant().tenantId
    sku: { family: 'A', name: 'standard' }
    enableRbacAuthorization: true
    enablePurgeProtection: true
    softDeleteRetentionInDays: 7
    publicNetworkAccess: 'Disabled'
    networkAcls: { bypass: 'None', defaultAction: 'Deny' }
  }
}]
resource kvEndpoints 'Microsoft.Network/privateEndpoints@2024-05-01' = [for (d, i) in kvDefs: if (d.enabled) {
  name: '${d.vaultName}-pe'
  location: location
  tags: tags
  properties: {
    subnet: { id: endpointsSubnetId }
    privateLinkServiceConnections: [
      { name: 'vault', properties: { privateLinkServiceId: kvs[i].id, groupIds: ['vault'] } }
    ]
  }
}]
resource kvDns 'Microsoft.Network/privateEndpoints/privateDnsZoneGroups@2024-05-01' = [for (d, i) in kvDefs: if (d.enabled) {
  parent: kvEndpoints[i]
  name: 'default'
  properties: { privateDnsZoneConfigs: [{ name: 'vault', properties: { privateDnsZoneId: vaultZoneId } }] }
}]
// ───────── identities ─────────
resource idLoyalty 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = if (loyalty) {
  name: '${name}-loyalty'
  location: location
  tags: tags
}
resource idLoyaltySql 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = if (loyalty) {
  name: '${name}-loyalty-sql'
  location: location
  tags: tags
}
resource idWmsStandby 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = if (wms) {
  name: '${name}-wms-standby'
  location: location
  tags: tags
}
resource idWmsApp 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = if (wms) {
  name: '${name}-wms-app'
  location: location
  tags: tags
}
resource idWmsDb 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = if (wms) {
  name: '${name}-wms-db'
  location: location
  tags: tags
}

// ───────── Loyalty package storage (private, Entra-only) ─────────
resource pkg 'Microsoft.Storage/storageAccounts@2023-05-01' = if (loyalty) {
  name: '${name}vmpkg'
  location: location
  tags: tags
  // ZRS in both modes: the live account was already converted (see docs/zonal-resiliency/recommendations.md).
  sku: { name: 'Standard_ZRS' }
  kind: 'StorageV2'
  properties: {
    allowBlobPublicAccess: false
    allowSharedKeyAccess: false
    minimumTlsVersion: 'TLS1_2'
    publicNetworkAccess: 'Disabled'
    supportsHttpsTrafficOnly: true
  }
}
resource pkgBlob 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' = if (loyalty) {
  parent: pkg
  name: 'default'
}
resource pkgContainer 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = if (loyalty) {
  parent: pkgBlob
  name: 'releases'
}
resource pkgEndpoint 'Microsoft.Network/privateEndpoints@2024-05-01' = if (loyalty) {
  name: '${name}-vmpkg-blob-pe'
  location: location
  tags: tags
  properties: {
    subnet: { id: endpointsSubnetId }
    privateLinkServiceConnections: [
      { name: 'blob', properties: { privateLinkServiceId: pkg.id, groupIds: ['blob'] } }
    ]
  }
}
resource pkgDns 'Microsoft.Network/privateEndpoints/privateDnsZoneGroups@2024-05-01' = if (loyalty) {
  parent: pkgEndpoint
  name: 'default'
  properties: { privateDnsZoneConfigs: [{ name: 'blob', properties: { privateDnsZoneId: blobZoneId } }] }
}
resource pkgRead 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (loyalty) {
  scope: pkg
  name: guid(pkg.id, 'loyalty', roleBlobReader)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleBlobReader)
    principalId: idLoyalty.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

// ───────── integration: events, ACR, Key Vault ─────────
resource loyaltyQueue 'Microsoft.ServiceBus/namespaces/queues@2024-01-01' = if (loyalty && deploy_service_bus) {
  parent: bus
  name: 'loyalty-events'
  properties: { lockDuration: 'PT1M', maxDeliveryCount: 10, deadLetteringOnMessageExpiration: true }
}
resource loyaltyBus 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (loyalty && deploy_service_bus) {
  scope: bus
  name: guid(bus.id, 'loyalty', roleServiceBusReceiver)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleServiceBusReceiver)
    principalId: idLoyalty.properties.principalId
    principalType: 'ServicePrincipal'
  }
}
resource wmsAcrPull 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (wms) {
  scope: acr
  name: guid(acr.id, 'wms-app', roleAcrPull)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleAcrPull)
    principalId: idWmsApp.properties.principalId
    principalType: 'ServicePrincipal'
  }
}
// Vault-scope roles on dedicated vaults: one writer (the bootstrap/DB identity), read-only Secrets User for each reader.
resource wmsAppSecrets 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (wms) {
  scope: kvs[1]
  name: guid(kvs[1].id, 'wms-app', roleKvSecretsUser)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleKvSecretsUser)
    principalId: idWmsApp.properties.principalId
    principalType: 'ServicePrincipal'
  }
}
resource wmsDbAppSecrets 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (wms) {
  scope: kvs[1]
  name: guid(kvs[1].id, 'wms-db', roleKvSecretsOfficer)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleKvSecretsOfficer)
    principalId: idWmsDb.properties.principalId
    principalType: 'ServicePrincipal'
  }
}
// The standby reads only the replication-password vault, so it cannot read the app DB password.
resource wmsStandbySecrets 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (wms) {
  scope: kvs[2]
  name: guid(kvs[2].id, 'wms-standby', roleKvSecretsUser)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleKvSecretsUser)
    principalId: idWmsStandby.properties.principalId
    principalType: 'ServicePrincipal'
  }
}
resource wmsDbReplSecrets 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (wms) {
  scope: kvs[2]
  name: guid(kvs[2].id, 'wms-db', roleKvSecretsOfficer)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleKvSecretsOfficer)
    principalId: idWmsDb.properties.principalId
    principalType: 'ServicePrincipal'
  }
}
// Loyalty: the SQL VM identity writes the SQL secret; the web identity only reads it.
resource loyaltySqlSecretWrite 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (loyalty) {
  scope: kvs[0]
  name: guid(kvs[0].id, 'loyalty-sql', roleKvSecretsOfficer)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleKvSecretsOfficer)
    principalId: idLoyaltySql.properties.principalId
    principalType: 'ServicePrincipal'
  }
}
resource loyaltySqlSecretRead 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (loyalty) {
  scope: kvs[0]
  name: guid(kvs[0].id, 'loyalty', roleKvSecretsUser)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleKvSecretsUser)
    principalId: idLoyalty.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

// ───────── monitoring: data collection rules ─────────
resource dcrWindows 'Microsoft.Insights/dataCollectionRules@2023-03-11' = if (loyalty) {
  name: '${name}-vm-windows-dcr'
  location: location
  tags: tags
  kind: 'Windows'
  properties: {
    destinations: { logAnalytics: [{ name: 'law', workspaceResourceId: logs.id }] }
    dataSources: {
      performanceCounters: [
        {
          name: 'perf'
          streams: ['Microsoft-Perf']
          samplingFrequencyInSeconds: 60
          counterSpecifiers: ['\\Processor(_Total)\\% Processor Time', '\\Memory\\Available MBytes', '\\LogicalDisk(_Total)\\% Free Space']
        }
      ]
      windowsEventLogs: [
        { name: 'events', streams: ['Microsoft-Event'], xPathQueries: ['Application!*[System[(Level=1 or Level=2)]]', 'System!*[System[(Level=1 or Level=2)]]'] }
      ]
    }
    dataFlows: [{ streams: ['Microsoft-Perf', 'Microsoft-Event'], destinations: ['law'] }]
  }
}
resource dcrLinux 'Microsoft.Insights/dataCollectionRules@2023-03-11' = if (wms) {
  name: '${name}-vm-linux-dcr'
  location: location
  tags: tags
  kind: 'Linux'
  properties: {
    destinations: { logAnalytics: [{ name: 'law', workspaceResourceId: logs.id }] }
    dataSources: {
      performanceCounters: [
        { name: 'perf', streams: ['Microsoft-Perf'], samplingFrequencyInSeconds: 60, counterSpecifiers: ['Processor(*)\\% Processor Time', 'Memory(*)\\% Used Memory', 'Logical Disk(*)\\% Used Space'] }
      ]
      syslog: [
        { name: 'syslog', streams: ['Microsoft-Syslog'], facilityNames: ['daemon', 'syslog', 'user'], logLevels: ['Warning', 'Error', 'Critical', 'Alert', 'Emergency'] }
      ]
    }
    dataFlows: [{ streams: ['Microsoft-Perf', 'Microsoft-Syslog'], destinations: ['law'] }]
  }
}

// ───────── backup vault and policy (primary region; ASR vault lives in the DR region, see vm-asr.bicep) ─────────
resource rsv 'Microsoft.RecoveryServices/vaults@2024-10-01' = {
  name: '${name}-vm-rsv'
  location: location
  tags: tags
  sku: { name: 'RS0', tier: 'Standard' }
  properties: {
    publicNetworkAccess: 'Enabled'
    securitySettings: { immutabilitySettings: { state: 'Unlocked' } }
  }
}
resource backupPolicy 'Microsoft.RecoveryServices/vaults/backupPolicies@2024-10-01' = {
  parent: rsv
  name: 'daily-14d'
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
      dailySchedule: { retentionTimes: ['2026-01-01T01:00:00Z'], retentionDuration: { count: 14, durationType: 'Days' } }
    }
    timeZone: 'UTC'
  }
}

// ───────── Loyalty: internal LB + Private Link Service for the web tier ─────────
resource lb 'Microsoft.Network/loadBalancers@2024-05-01' = if (loyalty) {
  name: '${name}-loyalty-ilb'
  location: location
  tags: tags
  sku: { name: 'Standard' }
  properties: {
    frontendIPConfigurations: [{ name: 'fe', zones: zoneRedundancy ? ['1', '2', '3'] : null, properties: { subnet: { id: webSubnet }, privateIPAllocationMethod: 'Dynamic' } }]
    backendAddressPools: [{ name: 'web' }]
    probes: [{ name: 'health', properties: { protocol: 'Http', port: 80, requestPath: '/healthz', intervalInSeconds: 15, numberOfProbes: 2 } }]
    loadBalancingRules: [
      {
        name: 'http'
        properties: {
          frontendIPConfiguration: { id: resourceId('Microsoft.Network/loadBalancers/frontendIPConfigurations', '${name}-loyalty-ilb', 'fe') }
          backendAddressPool: { id: resourceId('Microsoft.Network/loadBalancers/backendAddressPools', '${name}-loyalty-ilb', 'web') }
          probe: { id: resourceId('Microsoft.Network/loadBalancers/probes', '${name}-loyalty-ilb', 'health') }
          protocol: 'Tcp'
          frontendPort: 80
          backendPort: 80
        }
      }
    ]
  }
}
resource pls 'Microsoft.Network/privateLinkServices@2024-05-01' = if (loyalty) {
  name: '${name}-loyalty-pls'
  location: location
  tags: tags
  properties: {
    loadBalancerFrontendIpConfigurations: [{ id: lb!.properties.frontendIPConfigurations[0].id }]
    ipConfigurations: [{ name: 'pls', properties: { subnet: { id: webSubnet }, primary: true, privateIPAllocationMethod: 'Dynamic' } }]
    enableProxyProtocol: false
  }
}

// ───────── Loyalty VMs ─────────
// An explicit zone wins; otherwise zoneRedundancy spreads the web tier and pins single-instance VMs to zone 1.
var singleZone = !empty(zone) ? zone : (zoneRedundancy ? '1' : '')
func zoneFor(zone string, zr bool, i int) string => !empty(zone) ? zone : (zr ? string(1 + i % 3) : '')
var winImage = { publisher: 'MicrosoftWindowsServer', offer: 'WindowsServer', sku: '2022-datacenter-g2', version: 'latest' }
var sqlImage = { publisher: 'MicrosoftSQLServer', offer: 'sql2022-ws2022', sku: 'standard-gen2', version: 'latest' }
var pkgUrl = 'https://${name}vmpkg.blob.${environment().suffixes.storage}/releases/loyalty.zip'

module loyaltyWeb 'vm-instance.bicep' = [for i in range(0, loyaltyWebCount): if (loyalty) {
  name: '${name}-loyalty-web-${i}'
  params: {
    vmName: '${name}-lyw${i}'
    location: location
    tags: union(vmTags, { 'dr-tier': '2', role: 'loyalty-web' })
    os: 'windows'
    size: loyaltyWebSize
    subnetId: webSubnet
    zone: zoneFor(zone, zoneRedundancy, i)
    image: winImage
    identityIds: [idLoyalty.id]
    adminGroupObjectId: adminGroupObjectId
    adminPassword: adminPassword
    dcrId: dcrWindows.id
    backupVaultName: rsv.name
    backupPolicyName: backupPolicy.name
    lbPoolId: '${lb.id}/backendAddressPools/web'
  }
}]

module loyaltySql 'vm-instance.bicep' = if (loyalty) {
  name: '${name}-loyalty-sql'
  params: {
    vmName: '${name}-lysql'
    location: location
    tags: union(vmTags, { 'dr-tier': '2', role: 'loyalty-sql' })
    os: 'windows'
    size: loyaltySqlSize
    subnetId: sqlSubnet
    privateIp: sqlIp
    zone: singleZone
    image: sqlImage
    identityIds: [idLoyaltySql.id]
    adminGroupObjectId: adminGroupObjectId
    adminPassword: adminPassword
    dataDiskGb: 128
    dcrId: dcrWindows.id
    backupVaultName: rsv.name
    backupPolicyName: backupPolicy.name
  }
}

resource sqlVm 'Microsoft.SqlVirtualMachine/sqlVirtualMachines@2023-10-01' = if (loyalty) {
  name: '${name}-lysql'
  location: location
  tags: tags
  properties: {
    virtualMachineResourceId: loyaltySql!.outputs.id
    sqlServerLicenseType: 'AHUB'
    sqlManagement: 'Full'
  }
}

resource sqlBootstrap 'Microsoft.Compute/virtualMachines/runCommands@2024-07-01' = if (loyalty) {
  name: '${name}-lysql/bootstrap-sql'
  location: location
  dependsOn: [loyaltySql, sqlVm, loyaltySqlSecretWrite, kvDns]
  properties: {
    source: { script: loadTextContent('../../vm-workloads/scripts/loyalty-sql.ps1') }
    parameters: [
      { name: 'SchemaB64', value: base64(loadTextContent('../../vm-workloads/apps/loyalty/schema.sql')) }
      { name: 'VaultName', value: kvDefs[0].vaultName }
      { name: 'ClientId', value: idLoyaltySql!.properties.clientId }
    ]
    timeoutInSeconds: 900
  }
}

resource webBootstrap 'Microsoft.Compute/virtualMachines/runCommands@2024-07-01' = [for i in range(0, loyaltyWebCount): if (loyalty) {
  name: '${name}-lyw${i}/bootstrap-web'
  location: location
  dependsOn: [loyaltyWeb[i]]
  properties: {
    source: { script: loadTextContent('../../vm-workloads/scripts/loyalty-web.ps1') }
    parameters: [
      { name: 'PackageUrl', value: pkgUrl }
      { name: 'SqlHost', value: sqlIp }
      { name: 'ClientId', value: idLoyalty!.properties.clientId }
      { name: 'ServiceBusNamespace', value: busName }
    ]
    timeoutInSeconds: 1800
  }
}]

// ───────── WMS VMs ─────────
var linuxImage = { publisher: 'Canonical', offer: '0001-com-ubuntu-server-jammy', sku: '22_04-lts-gen2', version: 'latest' }

var dbCloudInit = replace(replace(replace(replace(replace(replace(replace(replace(
  loadTextContent('../../vm-workloads/scripts/wms-db.cloud-init.yaml'),
  '__CLIENT_ID__', wms ? idWmsDb!.properties.clientId : ''),
  '__VAULT__', kvDefs[1].vaultName),
  '__REPL_VAULT__', kvDefs[2].vaultName),
  '__APP_CIDR__', '10.40.13.64/27'),
  '__STANDBY_CIDR__', standbyCidr),
  '__SCHEMA_B64__', base64(loadTextContent('../../vm-workloads/apps/wms/schema.sql'))),
  '__ASR_PRE_B64__', base64(loadTextContent('../../vm-workloads/scripts/asr-pre.sh'))),
  '__ASR_POST_B64__', base64(loadTextContent('../../vm-workloads/scripts/asr-post.sh')))

module wmsDb 'vm-instance.bicep' = if (wms) {
  name: '${name}-wms-db'
  params: {
    vmName: '${name}-wmsdb'
    location: location
    tags: union(vmTags, { 'dr-tier': '1', role: 'wms-db' })
    os: 'linux'
    size: wmsDbSize
    subnetId: wmsDbSubnet
    privateIp: dbIp
    zone: singleZone
    image: linuxImage
    identityIds: [idWmsDb!.id]
    adminGroupObjectId: adminGroupObjectId
    sshPublicKey: sshPublicKey
    customDataB64: base64(dbCloudInit)
    dataDiskGb: 128
    dcrId: dcrLinux.id
    backupVaultName: rsv.name
    backupPolicyName: backupPolicy.name
  }
}

var appCloudInit = replace(replace(replace(replace(replace(
  loadTextContent('../../vm-workloads/scripts/wms-app.cloud-init.yaml'),
  '__ACR__', acrName),
  '__IMAGE__', wmsImage),
  '__DB_HOST__', dbIp),
  '__VAULT__', kvDefs[1].vaultName),
  '__CLIENT_ID__', wms ? idWmsApp!.properties.clientId : '')

module wmsApp 'vm-instance.bicep' = if (wms) {
  name: '${name}-wms-app'
  dependsOn: [wmsDb]
  params: {
    vmName: '${name}-wmsapp'
    location: location
    tags: union(vmTags, { 'dr-tier': '1', role: 'wms-app' })
    os: 'linux'
    size: wmsAppSize
    subnetId: wmsAppSubnet
    zone: singleZone
    image: linuxImage
    identityIds: [idWmsApp!.id]
    adminGroupObjectId: adminGroupObjectId
    sshPublicKey: sshPublicKey
    customDataB64: base64(appCloudInit)
    dcrId: dcrLinux.id
    backupVaultName: rsv.name
    backupPolicyName: backupPolicy.name
  }
}

output vm_tier object = {
  loyalty_web_vms: loyalty ? map(range(0, loyaltyWebCount), i => '${name}-lyw${i}') : []
  loyalty_sql_vm: loyalty ? '${name}-lysql' : ''
  loyalty_private_link_service_id: loyalty ? pls.id : ''
  loyalty_package_url: loyalty ? pkgUrl : ''
  loyalty_events_queue: loyalty ? 'loyalty-events' : ''
  wms_app_vm: wms ? '${name}-wmsapp' : ''
  wms_db_vm: wms ? '${name}-wmsdb' : ''
  wms_db_ip: wms ? dbIp : ''
  wms_standby_identity_id: wms ? idWmsStandby.id : ''
  wms_standby_identity_client_id: wms ? idWmsStandby!.properties.clientId : ''
  wms_app_identity_id: wms ? idWmsApp.id : ''
  wms_app_identity_client_id: wms ? idWmsApp!.properties.clientId : ''
  loyalty_key_vault: loyalty ? kvDefs[0].vaultName : ''
  wms_key_vault: wms ? kvDefs[1].vaultName : ''
  wms_replication_key_vault: wms ? kvDefs[2].vaultName : ''
  backup_vault: rsv.name
}
