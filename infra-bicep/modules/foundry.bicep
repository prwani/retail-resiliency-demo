// Private Foundry support infrastructure (Bicep mirror of infra/modules/foundry). Deployed only when
// provision_foundry_infrastructure=true AND the design is accepted. Never enables support or publishes an agent.
param name string
param location string
param tags object
param virtualNetworkId string
param endpointSubnetId string
param agentSubnetId string
param webPrincipalId string
param governanceWorkspaceId string
param modelSku string
param modelCapacity int

var zones = [
  'privatelink.services.ai.azure.com'
  'privatelink.openai.azure.com'
  'privatelink.cognitiveservices.azure.com'
]

resource account 'Microsoft.CognitiveServices/accounts@2025-06-01' = {
  name: name
  location: location
  tags: tags
  kind: 'AIServices'
  sku: { name: 'S0' }
  identity: { type: 'SystemAssigned' }
  properties: {
    customSubDomainName: name
    allowProjectManagement: true
    disableLocalAuth: true
    publicNetworkAccess: 'Disabled'
    restrictOutboundNetworkAccess: true
    networkAcls: {
      defaultAction: 'Deny'
      bypass: 'None'
      ipRules: []
      virtualNetworkRules: []
    }
    networkInjections: [
      {
        scenario: 'agent'
        subnetArmId: agentSubnetId
        useMicrosoftManagedNetwork: false
      }
    ]
  }
}

resource dnsZones 'Microsoft.Network/privateDnsZones@2024-06-01' = [for z in zones: {
  name: z
  location: 'global'
  tags: tags
}]

resource dnsLinks 'Microsoft.Network/privateDnsZones/virtualNetworkLinks@2024-06-01' = [for (z, i) in zones: {
  parent: dnsZones[i]
  name: 'foundry-workload'
  location: 'global'
  tags: tags
  properties: {
    registrationEnabled: false
    virtualNetwork: { id: virtualNetworkId }
  }
}]

resource pe 'Microsoft.Network/privateEndpoints@2024-05-01' = {
  name: '${name}-pe'
  location: location
  tags: tags
  properties: {
    subnet: { id: endpointSubnetId }
    privateLinkServiceConnections: [
      {
        name: 'foundry-account'
        properties: {
          privateLinkServiceId: account.id
          groupIds: ['account']
        }
      }
    ]
  }
  dependsOn: [dnsLinks]
}

resource peDns 'Microsoft.Network/privateEndpoints/privateDnsZoneGroups@2024-05-01' = {
  parent: pe
  name: 'foundry'
  properties: {
    privateDnsZoneConfigs: [for (z, i) in zones: {
      name: replace(z, '.', '-')
      properties: { privateDnsZoneId: dnsZones[i].id }
    }]
  }
}

resource project 'Microsoft.CognitiveServices/accounts/projects@2025-06-01' = {
  parent: account
  name: 'retail-support'
  location: location
  tags: tags
  identity: { type: 'SystemAssigned' }
  properties: {
    displayName: 'Northstar retail support'
    description: 'Basic managed-state private infrastructure; prompt/Copilot agent publication and runtime remain gated.'
  }
  dependsOn: [pe]
}

resource model 'Microsoft.CognitiveServices/accounts/deployments@2025-06-01' = {
  parent: account
  name: 'retail-support-gpt51'
  sku: { name: modelSku, capacity: modelCapacity }
  properties: {
    versionUpgradeOption: 'NoAutoUpgrade'
    model: { format: 'OpenAI', name: 'gpt-5.1', version: '2025-11-13' }
  }
  dependsOn: [project]
}

// Narrow custom runtime role (RG assignable scope, no control-plane actions) assigned to the BFF identity at the
// project only, plus Cognitive Services OpenAI User for the project identity on the account. Mirrors infra/modules/foundry.
var roleOpenAiUser = '5e0bd9bd-7b93-4f28-af87-19fc36ad61bd'

resource runtimeRole 'Microsoft.Authorization/roleDefinitions@2022-04-01' = {
  name: guid(resourceGroup().id, '${name}-support-runtime')
  properties: {
    roleName: '${name}-support-runtime'
    description: 'Read saved agent definitions and invoke responses; no agent mutation, keys, connection secrets or impersonation.'
    type: 'CustomRole'
    permissions: [
      {
        actions: []
        dataActions: [
          'Microsoft.CognitiveServices/accounts/AIServices/agents/read'
          'Microsoft.CognitiveServices/accounts/AIServices/endpoints/interact/action'
          'Microsoft.CognitiveServices/accounts/AIServices/responses/read'
          'Microsoft.CognitiveServices/accounts/AIServices/responses/write'
          'Microsoft.CognitiveServices/accounts/AIServices/responses/delete'
        ]
      }
    ]
    assignableScopes: [resourceGroup().id]
  }
}

resource webAccess 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(project.id, webPrincipalId, runtimeRole.id)
  scope: project
  properties: {
    roleDefinitionId: runtimeRole.id
    principalId: webPrincipalId
    principalType: 'ServicePrincipal'
  }
}

resource projectModelAccess 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(account.id, project.id, roleOpenAiUser)
  scope: account
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleOpenAiUser)
    principalId: project.identity.principalId
    principalType: 'ServicePrincipal'
  }
}

// Governance diagnostics use the policy-owned name and the existing MCAPS workspace; never substituted or exempted.
resource accountDiag 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'setByPolicy-MCAPSGovernance'
  scope: account
  properties: {
    workspaceId: governanceWorkspaceId
    logs: [{ categoryGroup: 'allLogs', enabled: true }]
    metrics: [{ category: 'AllMetrics', enabled: true }]
  }
}

resource projectDiag 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'setByPolicy-MCAPSGovernance'
  scope: project
  properties: {
    workspaceId: governanceWorkspaceId
    logs: [{ categoryGroup: 'allLogs', enabled: true }]
    metrics: [{ category: 'AllMetrics', enabled: true }]
  }
}

output configuration object = {
  account_id: account.id
  project_resource_id: project.id
  expected_project_endpoint: 'https://${name}.services.ai.azure.com/api/projects/retail-support'
  model_deployment: model.name
  model_name: 'gpt-5.1'
  model_version: '2025-11-13'
  model_sku: modelSku
  model_capacity: modelCapacity
  agent_published: false
  support_enabled: false
  private_harness_verified: false
}
