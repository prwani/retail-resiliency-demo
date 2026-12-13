// Spoke-side pieces for deployment_mode = 'full': spoke->hub peering, hub links on the private DNS zones, Sentinel onboarding.
targetScope = 'resourceGroup'

param name string
param hub_vnet_id string
param private_zone_names array = []
param enable_sentinel bool = true
param tags object = {}

resource spoke 'Microsoft.Network/virtualNetworks@2024-05-01' existing = {
  name: '${name}-vnet'
}

resource toHub 'Microsoft.Network/virtualNetworks/virtualNetworkPeerings@2024-05-01' = {
  parent: spoke
  name: 'to-hub'
  properties: {
    remoteVirtualNetwork: { id: hub_vnet_id }
    allowVirtualNetworkAccess: true
    allowForwardedTraffic: true
    useRemoteGateways: false
  }
}

resource zones 'Microsoft.Network/privateDnsZones@2024-06-01' existing = [for z in private_zone_names: {
  name: z
}]

resource hubLinks 'Microsoft.Network/privateDnsZones/virtualNetworkLinks@2024-06-01' = [for (z, i) in private_zone_names: {
  parent: zones[i]
  name: '${name}-hub-link'
  location: 'global'
  tags: tags
  properties: {
    registrationEnabled: false
    virtualNetwork: { id: hub_vnet_id }
  }
}]

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' existing = {
  name: '${name}-logs'
}

resource sentinel 'Microsoft.SecurityInsights/onboardingStates@2024-03-01' = if (enable_sentinel) {
  scope: logs
  name: 'default'
  properties: {}
}
