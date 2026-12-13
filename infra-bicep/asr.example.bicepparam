using 'modules/vm-asr.bicep'

// Standalone ASR scaffold: deploy into the DR resource group (see docs/backup-azure.md).
param name = 'retailbcp01'
param drLocation = 'germanywestcentral'
param sourceLocation = 'swedencentral'
param tags = {
  workload: 'retail'
  'managed-by': 'bicep'
  purpose: 'asr'
}
