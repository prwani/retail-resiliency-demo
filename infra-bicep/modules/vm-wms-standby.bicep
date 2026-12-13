// WMS warm standby in the DR region (DR Tier 1): PostgreSQL physical streaming-replica VM + a running small app VM.
// Deploy into the DR resource group (scope: DR RG) after the primary exists and the DR VNet is peered with the primary VNet.
// The standby DB VM uses its own wms-standby identity (read of wms-db-replication-password only); the DR app VM reuses the primary's wms-app identity (Secrets User on the app vault + AcrPull). Identities and vault names come from vm-workloads.bicep outputs.
param name string
param location string
param tags object
param dbSubnetId string
param appSubnetId string
param identityId string
param identityClientId string
@description('wms-app UAMI (AcrPull + Secrets User on the WMS app vault) for the DR app VM.')
param appIdentityId string
param appIdentityClientId string
param adminGroupObjectId string
param sshPublicKey string
param zone string = ''
param dbSize string = 'Standard_D2s_v5'
param appSize string = 'Standard_B2s'
param primaryDbIp string = '10.40.13.100'
param standbyDbIp string = '10.41.13.100'
@description('WMS replication vault (the only vault the standby DB identity can read).')
param vaultName string
@description('WMS app-password vault read by the DR app VM.')
param appVaultName string
param acrName string
param wmsImage string = 'wms:1.0.0'
@description('Run the app VM warm (true) or deallocate it to save compute and start it at failover.')
param appRunning bool = true

var linuxImage = { publisher: 'Canonical', offer: '0001-com-ubuntu-server-jammy', sku: '22_04-lts-gen2', version: 'latest' }
var standbyInit = replace(replace(replace(
  loadTextContent('../../vm-workloads/scripts/wms-standby.cloud-init.yaml'),
  '__VAULT__', vaultName), '__PRIMARY_IP__', primaryDbIp), '__CLIENT_ID__', identityClientId)
var appInit = replace(replace(replace(replace(replace(
  loadTextContent('../../vm-workloads/scripts/wms-app.cloud-init.yaml'),
  '__ACR__', acrName), '__IMAGE__', wmsImage), '__DB_HOST__', standbyDbIp), '__VAULT__', appVaultName), '__CLIENT_ID__', appIdentityClientId)

module standbyDb 'vm-instance.bicep' = {
  name: '${name}-wms-standby-db'
  params: {
    vmName: '${name}-wmsdbs'
    location: location
    tags: union(tags, { 'dr-tier': '1', role: 'wms-db-standby' })
    os: 'linux'
    size: dbSize
    subnetId: dbSubnetId
    privateIp: standbyDbIp
    zone: zone
    image: linuxImage
    identityIds: [identityId]
    adminGroupObjectId: adminGroupObjectId
    sshPublicKey: sshPublicKey
    customDataB64: base64(standbyInit)
    dataDiskGb: 128
  }
}

module standbyApp 'vm-instance.bicep' = if (appRunning) {
  name: '${name}-wms-standby-app'
  dependsOn: [standbyDb]
  params: {
    vmName: '${name}-wmsapps'
    location: location
    tags: union(tags, { 'dr-tier': '1', role: 'wms-app-standby' })
    os: 'linux'
    size: appSize
    subnetId: appSubnetId
    zone: zone
    image: linuxImage
    identityIds: [appIdentityId]
    adminGroupObjectId: adminGroupObjectId
    sshPublicKey: sshPublicKey
    customDataB64: base64(appInit)
  }
}

output standby_db_ip string = standbyDbIp
