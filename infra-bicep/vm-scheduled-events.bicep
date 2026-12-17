// Azure Scheduled Events monitoring for the optional VM tiers. Resource-group scope; does not touch the VMs themselves.
//   - in-guest poller (Windows scheduled task / Linux systemd service) installed with Run Command; it reads IMDS
//     (169.254.169.254/metadata/scheduledevents) and writes each event to the Windows Application event log
//     (source AzScheduledEvents) or syslog (local4, tag azscheduledevents). Early approval is off by default.
//   - a data collection rule per OS (Azure Monitor Agent is already installed by vm-instance.bicep) to the existing Log Analytics workspace
//   - a scheduled-query alert on any scheduled event. Add an action group id to notify; no keys or local auth are used.
// Deploy standalone (what-if first), or through vm-targeted.bicep.
targetScope = 'resourceGroup'

param name string = 'retailbcp01'
param location string = 'swedencentral'
param windowsVmNames array = ['${name}-lysql', '${name}-lyw0']
param linuxVmNames array = ['${name}-wmsapp', '${name}-wmsdb']
@description('Approve Reboot/Redeploy events early from inside the guest. Off by default: approval skips the notice window.')
param approveEarly bool = false
@description('Optional action group resource id for the alert.')
param actionGroupId string = ''
param tags object = {
  environment: 'lab'
  'managed-by': 'bicep'
  workload: 'retail'
  project: 'retail-resiliency'
}

var logsName = '${name}-logs'
var approve = approveEarly ? 'true' : 'false'
var psInstall = replace(replace(loadTextContent('../vm-workloads/scripts/scheduled-events-install.ps1'),
  '__POLLER_B64__', base64(loadTextContent('../vm-workloads/scripts/scheduled-events-poller.ps1'))), '__APPROVE__', approve)
var shInstall = replace(replace(loadTextContent('../vm-workloads/scripts/scheduled-events-install.sh'),
  '__POLLER_B64__', base64(loadTextContent('../vm-workloads/scripts/scheduled-events-poller.py'))), '__APPROVE__', approve)

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' existing = { name: logsName }
resource winVms 'Microsoft.Compute/virtualMachines@2024-07-01' existing = [for n in windowsVmNames: { name: n }]
resource linVms 'Microsoft.Compute/virtualMachines@2024-07-01' existing = [for n in linuxVmNames: { name: n }]

resource dcrWin 'Microsoft.Insights/dataCollectionRules@2023-03-11' = if (!empty(windowsVmNames)) {
  name: '${name}-vm-schedevents-win-dcr'
  location: location
  tags: tags
  kind: 'Windows'
  properties: {
    destinations: { logAnalytics: [{ name: 'law', workspaceResourceId: logs.id }] }
    dataSources: {
      windowsEventLogs: [
        { name: 'schedEvents', streams: ['Microsoft-Event'], xPathQueries: ['Application!*[System[Provider[@Name=\'AzScheduledEvents\']]]'] }
      ]
    }
    dataFlows: [{ streams: ['Microsoft-Event'], destinations: ['law'] }]
  }
}

resource dcrLin 'Microsoft.Insights/dataCollectionRules@2023-03-11' = if (!empty(linuxVmNames)) {
  name: '${name}-vm-schedevents-lin-dcr'
  location: location
  tags: tags
  kind: 'Linux'
  properties: {
    destinations: { logAnalytics: [{ name: 'law', workspaceResourceId: logs.id }] }
    dataSources: {
      syslog: [
        { name: 'schedEvents', streams: ['Microsoft-Syslog'], facilityNames: ['local4'], logLevels: ['Debug', 'Info', 'Notice', 'Warning', 'Error', 'Critical', 'Alert', 'Emergency'] }
      ]
    }
    dataFlows: [{ streams: ['Microsoft-Syslog'], destinations: ['law'] }]
  }
}

resource assocWin 'Microsoft.Insights/dataCollectionRuleAssociations@2023-03-11' = [for (n, i) in windowsVmNames: {
  scope: winVms[i]
  name: 'dcr-schedevents-${n}'
  properties: { dataCollectionRuleId: dcrWin.id }
}]
resource assocLin 'Microsoft.Insights/dataCollectionRuleAssociations@2023-03-11' = [for (n, i) in linuxVmNames: {
  scope: linVms[i]
  name: 'dcr-schedevents-${n}'
  properties: { dataCollectionRuleId: dcrLin.id }
}]

resource installWin 'Microsoft.Compute/virtualMachines/runCommands@2024-07-01' = [for (n, i) in windowsVmNames: {
  parent: winVms[i]
  name: 'install-scheduled-events'
  location: location
  tags: tags
  properties: {
    source: { script: psInstall }
    timeoutInSeconds: 300
  }
}]
resource installLin 'Microsoft.Compute/virtualMachines/runCommands@2024-07-01' = [for (n, i) in linuxVmNames: {
  parent: linVms[i]
  name: 'install-scheduled-events'
  location: location
  tags: tags
  properties: {
    source: { script: shInstall }
    timeoutInSeconds: 300
  }
}]

resource alert 'Microsoft.Insights/scheduledQueryRules@2022-06-15' = {
  name: '${name}-vm-scheduled-events-alert'
  location: location
  tags: tags
  properties: {
    displayName: 'VM scheduled event announced (reboot, redeploy, freeze, preempt, terminate)'
    description: 'Fires when the in-guest poller reports an Azure Scheduled Event for any VM.'
    severity: 2
    enabled: true
    scopes: [logs.id]
    evaluationFrequency: 'PT5M'
    windowSize: 'PT5M'
    criteria: {
      allOf: [
        {
          query: 'union isfuzzy=true (Event | where Source == "AzScheduledEvents" and EventID == 4101 | project TimeGenerated, Computer, Detail = RenderedDescription), (Syslog | where ProcessName == "azscheduledevents" and SyslogMessage startswith "ScheduledEvent" | project TimeGenerated, Computer, Detail = SyslogMessage)'
          timeAggregation: 'Count'
          operator: 'GreaterThan'
          threshold: 0
          failingPeriods: { numberOfEvaluationPeriods: 1, minFailingPeriodsToAlert: 1 }
        }
      ]
    }
    actions: { actionGroups: empty(actionGroupId) ? [] : [actionGroupId] }
    autoMitigate: true
  }
}

output windowsDcr string = !empty(windowsVmNames) ? dcrWin.id : ''
output linuxDcr string = !empty(linuxVmNames) ? dcrLin.id : ''
