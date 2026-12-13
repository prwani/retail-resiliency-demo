// Targeted, resource-group-scope deployment of ONLY the Foundry additions (agent NSG, agent subnet,
// foundry.bicep). It never re-PUTs the VNet, so paused/other workload resources are not updated.
// Equivalent to main.bicep with provision_foundry_infrastructure=true; use when a full what-if is unavailable.
targetScope = 'resourceGroup'

param name string = 'retailbcp01'
param location string = 'swedencentral'
param modelSku string = 'GlobalStandard'
@minValue(1)
@maxValue(10)
param modelCapacity int = 10
param agentSubnetCidr string = '10.40.12.32/27'
param tags object = {
  environment: 'lab'
  'managed-by': 'bicep'
  workload: 'retail'
}

var foundryName = '${name}-foundry'
var agentSubnetName = 'foundry-agent'

resource vnet 'Microsoft.Network/virtualNetworks@2024-05-01' existing = {
  name: '${name}-vnet'
}

resource idWeb 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' existing = {
  name: '${name}-web'
}

resource agentNsg 'Microsoft.Network/networkSecurityGroups@2024-05-01' = {
  name: '${foundryName}-agent-nsg'
  location: location
  tags: tags
  properties: {
    securityRules: [
      {
        name: 'allow-entra-auth'
        properties: {
          priority: 100
          direction: 'Outbound'
          access: 'Allow'
          protocol: 'Tcp'
          sourcePortRange: '*'
          destinationPortRange: '443'
          sourceAddressPrefix: 'VirtualNetwork'
          destinationAddressPrefix: 'AzureActiveDirectory'
        }
      }
      {
        name: 'deny-internet-outbound'
        properties: {
          priority: 4000
          direction: 'Outbound'
          access: 'Deny'
          protocol: '*'
          sourcePortRange: '*'
          destinationPortRange: '*'
          sourceAddressPrefix: '*'
          destinationAddressPrefix: 'Internet'
        }
      }
      {
        name: 'deny-internet-inbound'
        properties: {
          priority: 4000
          direction: 'Inbound'
          access: 'Deny'
          protocol: '*'
          sourcePortRange: '*'
          destinationPortRange: '*'
          sourceAddressPrefix: 'Internet'
          destinationAddressPrefix: '*'
        }
      }
    ]
  }
}

resource agentSubnet 'Microsoft.Network/virtualNetworks/subnets@2024-05-01' = {
  parent: vnet
  name: agentSubnetName
  properties: {
    addressPrefix: agentSubnetCidr
    networkSecurityGroup: { id: agentNsg.id }
    delegations: [
      {
        name: agentSubnetName
        properties: { serviceName: 'Microsoft.App/environments' }
      }
    ]
  }
}

module foundry 'modules/foundry.bicep' = {
  name: '${name}-foundry-infra'
  dependsOn: [agentSubnet]
  params: {
    name: foundryName
    location: location
    tags: tags
    virtualNetworkId: vnet.id
    endpointSubnetId: '${vnet.id}/subnets/endpoints'
    agentSubnetId: '${vnet.id}/subnets/${agentSubnetName}'
    webPrincipalId: idWeb.properties.principalId
    governanceWorkspaceId: '/subscriptions/${subscription().subscriptionId}/resourceGroups/McapsGovernance/providers/Microsoft.OperationalInsights/workspaces/mcaps${substring(replace(subscription().subscriptionId, '-', ''), 12, 20)}-la'
    modelSku: modelSku
    modelCapacity: modelCapacity
  }
}

output configuration object = foundry.outputs.configuration
