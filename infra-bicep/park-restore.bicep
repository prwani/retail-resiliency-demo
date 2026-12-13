// Unpark: recreates the Service Bus namespace and/or the Front Door profile that scripts/park-retail.ps1 deleted.
// Resource-group scope. Mirrors the definitions in modules/workload.bicep (private mode, Premium Service Bus,
// Premium Front Door + WAF, web origin over Private Link); keep the two in sync when those definitions change.
// Everything else (web app, VNet, private DNS zones, identities, WAF policy, Log Analytics) must already exist.
targetScope = 'resourceGroup'

@description('Deployment prefix, for example retailbcp01.')
param name string
param location string = resourceGroup().location
param tags object = {}
@description('Recreate the Service Bus namespace, queues, role assignments and private endpoint.')
param restore_service_bus bool = true
@description('Recreate the Front Door profile, endpoint, WAF association, web origin/route and diagnostics.')
param restore_edge bool = true
@description('Recreate the loyalty-events queue and its receiver role (VM loyalty tier enabled).')
param loyalty bool = false

var resourceTags = union({ environment: 'lab', workload: 'retail', 'managed-by': 'bicep' }, tags)
var roleBusSender = '69a216fc-b8fb-44d8-bc22-1f3c2cd27a39'
var roleBusReceiver = '4f6d3b9b-027b-4f4c-9142-0e5a2a2247e0'

resource vnet 'Microsoft.Network/virtualNetworks@2024-05-01' existing = { name: '${name}-vnet' }
resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' existing = { name: '${name}-logs' }
resource webApp 'Microsoft.Web/sites@2024-04-01' existing = { name: '${name}-web' }
resource waf 'Microsoft.Network/FrontDoorWebApplicationFirewallPolicies@2024-02-01' existing = { name: '${name}waf' }
resource idFulfillment 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' existing = { name: '${name}-fulfillment' }
resource idLoyalty 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' existing = if (loyalty) { name: '${name}-loyalty' }

// ───────────────────────── Service Bus ─────────────────────────
resource bus 'Microsoft.ServiceBus/namespaces@2024-01-01' = if (restore_service_bus) {
  name: '${name}-bus'
  location: location
  tags: resourceTags
  sku: { name: 'Premium', tier: 'Premium', capacity: 1 }
  properties: {
    minimumTlsVersion: '1.2'
    disableLocalAuth: true
    publicNetworkAccess: 'Disabled'
    premiumMessagingPartitions: 1
  }
}

resource busNetwork 'Microsoft.ServiceBus/namespaces/networkRuleSets@2024-01-01' = if (restore_service_bus) {
  parent: bus
  name: 'default'
  properties: {
    defaultAction: 'Deny'
    publicNetworkAccess: 'Disabled'
    trustedServiceAccessEnabled: false
    ipRules: []
  }
}

resource fulfillmentQueue 'Microsoft.ServiceBus/namespaces/queues@2024-01-01' = if (restore_service_bus) {
  parent: bus
  name: 'fulfillment'
  dependsOn: [busNetwork]
  properties: {
    requiresDuplicateDetection: true
    duplicateDetectionHistoryTimeWindow: 'PT10M'
    deadLetteringOnMessageExpiration: true
    defaultMessageTimeToLive: 'P7D'
    lockDuration: 'PT1M'
    maxDeliveryCount: 10
  }
}

resource fulfillmentBus 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for role in [roleBusSender, roleBusReceiver]: if (restore_service_bus) {
  name: guid(fulfillmentQueue.id, idFulfillment.id, role)
  scope: fulfillmentQueue
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', role)
    principalId: idFulfillment.properties.principalId
    principalType: 'ServicePrincipal'
  }
}]

resource loyaltyQueue 'Microsoft.ServiceBus/namespaces/queues@2024-01-01' = if (restore_service_bus && loyalty) {
  parent: bus
  name: 'loyalty-events'
  dependsOn: [fulfillmentQueue]
  properties: { lockDuration: 'PT1M', maxDeliveryCount: 10, deadLetteringOnMessageExpiration: true }
}

resource loyaltyBus 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (restore_service_bus && loyalty) {
  scope: bus
  name: guid(bus.id, 'loyalty', roleBusReceiver)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleBusReceiver)
    principalId: idLoyalty!.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource busEndpoint 'Microsoft.Network/privateEndpoints@2024-05-01' = if (restore_service_bus) {
  name: '${name}-bus-pe'
  location: location
  tags: resourceTags
  properties: {
    subnet: { id: '${vnet.id}/subnets/endpoints' }
    privateLinkServiceConnections: [
      { name: 'bus', properties: { privateLinkServiceId: bus.id, groupIds: ['namespace'] } }
    ]
  }
}

resource busEndpointDns 'Microsoft.Network/privateEndpoints/privateDnsZoneGroups@2024-05-01' = if (restore_service_bus) {
  parent: busEndpoint
  name: 'default'
  properties: {
    privateDnsZoneConfigs: [
      { name: 'bus', properties: { privateDnsZoneId: resourceId('Microsoft.Network/privateDnsZones', 'privatelink.servicebus.windows.net') } }
    ]
  }
}

// ───────────────────────── Front Door ─────────────────────────
resource edge 'Microsoft.Cdn/profiles@2024-02-01' = if (restore_edge) {
  name: '${name}-edge'
  location: 'global'
  tags: resourceTags
  sku: { name: 'Premium_AzureFrontDoor' }
}

resource edgeEndpoint 'Microsoft.Cdn/profiles/afdEndpoints@2024-02-01' = if (restore_edge) {
  parent: edge
  name: '${name}-edge'
  location: 'global'
  tags: resourceTags
  properties: { enabledState: 'Enabled' }
}

resource securityPolicy 'Microsoft.Cdn/profiles/securityPolicies@2024-02-01' = if (restore_edge) {
  parent: edge
  name: '${name}-security'
  properties: {
    parameters: {
      type: 'WebApplicationFirewall'
      wafPolicy: { id: waf.id }
      associations: [{ patternsToMatch: ['/*'], domains: [{ id: edgeEndpoint.id }] }]
    }
  }
}

resource originGroup 'Microsoft.Cdn/profiles/originGroups@2024-02-01' = if (restore_edge) {
  parent: edge
  name: 'web'
  properties: {
    sessionAffinityState: 'Disabled'
    loadBalancingSettings: { sampleSize: 4, successfulSamplesRequired: 3 }
    healthProbeSettings: {
      probeIntervalInSeconds: 60
      probePath: '/healthz'
      probeProtocol: 'Https'
      probeRequestType: 'GET'
    }
  }
}

// The private-link connection on the web app is created Pending; scripts/park-retail.ps1 approves it.
resource origin 'Microsoft.Cdn/profiles/originGroups/origins@2024-02-01' = if (restore_edge) {
  parent: originGroup
  name: 'web'
  properties: {
    hostName: webApp.properties.defaultHostName
    originHostHeader: webApp.properties.defaultHostName
    enforceCertificateNameCheck: true
    httpPort: 80
    httpsPort: 443
    priority: 1
    weight: 1000
    enabledState: 'Enabled'
    sharedPrivateLinkResource: {
      privateLink: { id: webApp.id }
      privateLinkLocation: location
      groupId: 'sites'
      requestMessage: 'Retail Front Door origin; operator approval required'
    }
  }
}

resource route 'Microsoft.Cdn/profiles/afdEndpoints/routes@2024-02-01' = if (restore_edge) {
  parent: edgeEndpoint
  name: 'web'
  dependsOn: [origin, securityPolicy]
  properties: {
    originGroup: { id: originGroup.id }
    customDomains: []
    supportedProtocols: ['Http', 'Https']
    patternsToMatch: ['/*']
    forwardingProtocol: 'HttpsOnly'
    httpsRedirect: 'Enabled'
    linkToDefaultDomain: 'Enabled'
  }
}

resource edgeDiagnostics 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = if (restore_edge) {
  name: 'edge-logs'
  scope: edge
  properties: {
    workspaceId: logs.id
    logs: [
      { category: 'FrontDoorAccessLog', enabled: true }
      { category: 'FrontDoorHealthProbeLog', enabled: true }
      { category: 'FrontDoorWebApplicationFirewallLog', enabled: true }
    ]
  }
}

output edge_host string = restore_edge ? edgeEndpoint!.properties.hostName : ''
output front_door_id string = restore_edge ? edge!.properties.frontDoorId : ''
output service_bus_fqdn string = restore_service_bus ? '${bus!.name}.servicebus.windows.net' : ''
