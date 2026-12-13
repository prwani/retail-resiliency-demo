// One VM with NIC, Entra login, Azure Monitor agent + DCR association, optional data disk, optional Azure Backup protection.
// Used by vm-workloads.bicep (primary region) and vm-wms-standby.bicep (DR region).
param vmName string
param location string
param tags object
@allowed(['windows', 'linux'])
param os string
param size string
param subnetId string
param privateIp string = ''
param zone string = ''
param image object
param identityIds array
param adminGroupObjectId string
@secure()
param adminPassword string = ''
param sshPublicKey string = ''
param customDataB64 string = ''
param dataDiskGb int = 0
param dcrId string = ''
param backupVaultName string = ''
param backupPolicyName string = ''
param lbPoolId string = ''
param osDiskType string = 'Premium_LRS'

var isWindows = os == 'windows'
// Windows NetBIOS names: <=15 chars, no trailing dash. computerName is immutable, so keep the first-15-chars rule that existing VMs were
// created with and switch to compact prefix+role only when it would end in a dash or collide (replica index 1-9). Mirrors infra/vm_workloads.tf.
var roleSuffix = last(split(vmName, '-'))
var namePrefix = replace(substring(vmName, 0, length(vmName) - length(roleSuffix) - 1), '-', '')
var legacyName = take(vmName, 15)
var useCompact = endsWith(legacyName, '-') || contains(['1', '2', '3', '4', '5', '6', '7', '8', '9'], last(roleSuffix))
var windowsComputerName = useCompact ? '${take(namePrefix, 15 - length(roleSuffix))}${roleSuffix}' : legacyName
var roleVmAdminLogin = '1c0163c0-47e6-4577-8991-ea5c82e286e4'

resource nic 'Microsoft.Network/networkInterfaces@2024-05-01' = {
  name: '${vmName}-nic'
  location: location
  tags: tags
  properties: {
    ipConfigurations: [
      {
        name: 'ipconfig1'
        properties: {
          subnet: { id: subnetId }
          privateIPAllocationMethod: empty(privateIp) ? 'Dynamic' : 'Static'
          privateIPAddress: empty(privateIp) ? null : privateIp
          loadBalancerBackendAddressPools: empty(lbPoolId) ? [] : [{ id: lbPoolId }]
        }
      }
    ]
  }
}

resource vm 'Microsoft.Compute/virtualMachines@2024-07-01' = {
  name: vmName
  location: location
  tags: tags
  zones: empty(zone) ? null : [zone]
  identity: {
    type: 'SystemAssigned, UserAssigned' // system identity only lets AADLogin install; it has no role assignments (ASR does not carry it)
    userAssignedIdentities: toObject(identityIds, id => id, id => {})
  }
  properties: {
    licenseType: isWindows ? 'Windows_Server' : null
    hardwareProfile: { vmSize: size }
    storageProfile: {
      imageReference: image
      osDisk: {
        createOption: 'FromImage'
        managedDisk: { storageAccountType: osDiskType }
        deleteOption: 'Delete'
      }
      dataDisks: dataDiskGb > 0 ? [
        {
          lun: 0
          createOption: 'Empty'
          diskSizeGB: dataDiskGb
          managedDisk: { storageAccountType: osDiskType }
          deleteOption: 'Delete'
        }
      ] : []
    }
    osProfile: {
      computerName: isWindows ? windowsComputerName : take(vmName, 63)
      adminUsername: 'retailadmin'
      adminPassword: isWindows ? adminPassword : null
      customData: empty(customDataB64) ? null : customDataB64
      windowsConfiguration: isWindows ? { enableAutomaticUpdates: true, provisionVMAgent: true } : null
      linuxConfiguration: isWindows ? null : {
        disablePasswordAuthentication: true
        provisionVMAgent: true
        ssh: { publicKeys: [{ path: '/home/retailadmin/.ssh/authorized_keys', keyData: sshPublicKey }] }
      }
    }
    networkProfile: { networkInterfaces: [{ id: nic.id, properties: { deleteOption: 'Delete' } }] }
    securityProfile: { securityType: 'TrustedLaunch', uefiSettings: { secureBootEnabled: true, vTpmEnabled: true } }
    diagnosticsProfile: { bootDiagnostics: { enabled: true } }
  }
}

resource loginExt 'Microsoft.Compute/virtualMachines/extensions@2024-07-01' = {
  parent: vm
  name: isWindows ? 'AADLoginForWindows' : 'AADSSHLoginForLinux'
  location: location
  properties: {
    publisher: 'Microsoft.Azure.ActiveDirectory'
    type: isWindows ? 'AADLoginForWindows' : 'AADSSHLoginForLinux'
    typeHandlerVersion: isWindows ? '2.0' : '1.0'
    autoUpgradeMinorVersion: true
  }
}

resource ama 'Microsoft.Compute/virtualMachines/extensions@2024-07-01' = {
  parent: vm
  name: isWindows ? 'AzureMonitorWindowsAgent' : 'AzureMonitorLinuxAgent'
  location: location
  dependsOn: [loginExt]
  properties: {
    publisher: 'Microsoft.Azure.Monitor'
    type: isWindows ? 'AzureMonitorWindowsAgent' : 'AzureMonitorLinuxAgent'
    typeHandlerVersion: isWindows ? '1.0' : '1.0'
    autoUpgradeMinorVersion: true
    enableAutomaticUpgrade: true
    settings: {
      authentication: { managedIdentity: { 'identifier-name': 'mi_res_id', 'identifier-value': identityIds[0] } }
    }
  }
}

resource dcrAssociation 'Microsoft.Insights/dataCollectionRuleAssociations@2023-03-11' = if (!empty(dcrId)) {
  scope: vm
  name: 'dcr-${vmName}'
  dependsOn: [ama]
  properties: { dataCollectionRuleId: dcrId }
}

resource adminLogin 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: vm
  name: guid(vm.id, adminGroupObjectId, roleVmAdminLogin)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleVmAdminLogin)
    principalId: adminGroupObjectId
    principalType: 'Group'
  }
}

resource backup 'Microsoft.RecoveryServices/vaults/backupFabrics/protectionContainers/protectedItems@2024-10-01' = if (!empty(backupVaultName)) {
  name: '${backupVaultName}/Azure/iaasvmcontainer;iaasvmcontainerv2;${resourceGroup().name};${vmName}/vm;iaasvmcontainerv2;${resourceGroup().name};${vmName}'
  properties: {
    protectedItemType: 'Microsoft.Compute/virtualMachines'
    sourceResourceId: vm.id
    policyId: resourceId('Microsoft.RecoveryServices/vaults/backupPolicies', backupVaultName, backupPolicyName)
  }
}

output id string = vm.id
output name string = vm.name
output nicId string = nic.id
