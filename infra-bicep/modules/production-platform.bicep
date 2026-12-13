// Hub resources for deployment_mode = 'full' (docs/production-architecture.md). Deployed into a dedicated hub RG.
// Nothing here is attached to the spoke data path by default: the route table is created but not associated,
// so enabling 'full' cannot break AKS/ACA egress. Cut over per subnet in a later, reviewed change.
targetScope = 'resourceGroup'

param name string
param location string
param tags object = {}

@description('Hub address space. Must not overlap the workload (10.40.0.0/16) or DR (10.41.0.0/16) VNets.')
param hub_vnet_cidr string = '10.42.0.0/22'

@description('Spoke VNet resource ID to peer with.')
param spoke_vnet_id string

@description('Existing Log Analytics workspace resource ID for firewall/bastion diagnostics.')
param log_workspace_id string

@description('Spread Firewall, Bastion and public IPs over zones 1/2/3. Wired from zone_redundancy.')
param zone_redundancy bool = false

@description('DDoS protection for the hub public IPs: None, IpProtection (per IP, ~$199/month each) or Network (shared plan, ~$2,944/month).')
@allowed(['None', 'IpProtection', 'Network'])
param ddos_mode string = 'IpProtection'

@description('Firewall SKU. Premium adds TLS inspection and IDPS.')
@allowed(['Standard', 'Premium'])
param firewall_tier string = 'Premium'

param deploy_bastion bool = true
param deploy_dns_resolver bool = true

var zones = zone_redundancy ? ['1', '2', '3'] : []
var hubName = '${name}-hub'
var ddosIp = ddos_mode == 'IpProtection'
var ddosPlan = ddos_mode == 'Network'

resource plan 'Microsoft.Network/ddosProtectionPlans@2024-05-01' = if (ddosPlan) {
  name: '${hubName}-ddos'
  location: location
  tags: tags
}

resource hub 'Microsoft.Network/virtualNetworks@2024-05-01' = {
  name: '${hubName}-vnet'
  location: location
  tags: tags
  properties: {
    addressSpace: { addressPrefixes: [hub_vnet_cidr] }
    enableDdosProtection: ddosPlan
    ddosProtectionPlan: ddosPlan ? { id: plan.id } : null
    subnets: [
      { name: 'AzureFirewallSubnet', properties: { addressPrefix: cidrSubnet(hub_vnet_cidr, 26, 0) } }
      { name: 'AzureBastionSubnet', properties: { addressPrefix: cidrSubnet(hub_vnet_cidr, 26, 1) } }
      {
        name: 'dns-inbound'
        properties: {
          addressPrefix: cidrSubnet(hub_vnet_cidr, 28, 8)
          delegations: [{ name: 'dnsResolver', properties: { serviceName: 'Microsoft.Network/dnsResolvers' } }]
        }
      }
      // Reserved for a VPN/ExpressRoute gateway; no gateway (and no cost) is created here.
      { name: 'GatewaySubnet', properties: { addressPrefix: cidrSubnet(hub_vnet_cidr, 27, 5) } }
    ]
  }
}

resource spokePeer 'Microsoft.Network/virtualNetworks/virtualNetworkPeerings@2024-05-01' = {
  parent: hub
  name: 'to-spoke'
  properties: {
    remoteVirtualNetwork: { id: spoke_vnet_id }
    allowVirtualNetworkAccess: true
    allowForwardedTraffic: true
    allowGatewayTransit: true
    useRemoteGateways: false
  }
}

// ───────── Azure Firewall ─────────
resource fwPip 'Microsoft.Network/publicIPAddresses@2024-05-01' = {
  name: '${hubName}-fw-pip'
  location: location
  tags: tags
  sku: { name: 'Standard', tier: 'Regional' }
  zones: zones
  properties: {
    publicIPAllocationMethod: 'Static'
    ddosSettings: ddosIp ? { protectionMode: 'Enabled' } : null
  }
}

resource fwPolicy 'Microsoft.Network/firewallPolicies@2024-05-01' = {
  name: '${hubName}-fwp'
  location: location
  tags: tags
  properties: {
    sku: { tier: firewall_tier }
    threatIntelMode: 'Deny'
    dnsSettings: { enableProxy: true }
    intrusionDetection: firewall_tier == 'Premium' ? { mode: 'Alert' } : null
  }
}

resource ruleGroup 'Microsoft.Network/firewallPolicies/ruleCollectionGroups@2024-05-01' = {
  parent: fwPolicy
  name: 'spoke-egress'
  properties: {
    priority: 200
    ruleCollections: [
      {
        ruleCollectionType: 'FirewallPolicyFilterRuleCollection'
        name: 'allow-platform-egress'
        priority: 100
        action: { type: 'Allow' }
        rules: [
          {
            ruleType: 'ApplicationRule'
            name: 'azure-platform-fqdn-tags'
            sourceAddresses: ['10.40.0.0/16']
            protocols: [{ protocolType: 'Https', port: 443 }]
            fqdnTags: ['AzureKubernetesService', 'WindowsUpdate', 'MicrosoftActiveProtectionService']
          }
          {
            ruleType: 'ApplicationRule'
            name: 'container-registries'
            sourceAddresses: ['10.40.0.0/16']
            protocols: [{ protocolType: 'Https', port: 443 }]
            targetFqdns: ['*.azurecr.io', 'mcr.microsoft.com', '*.data.mcr.microsoft.com', 'login.microsoftonline.com']
          }
        ]
      }
    ]
  }
}

resource firewall 'Microsoft.Network/azureFirewalls@2024-05-01' = {
  name: '${hubName}-fw'
  location: location
  tags: tags
  zones: zones
  dependsOn: [ruleGroup]
  properties: {
    sku: { name: 'AZFW_VNet', tier: firewall_tier }
    firewallPolicy: { id: fwPolicy.id }
    ipConfigurations: [
      {
        name: 'ipconfig'
        properties: {
          subnet: { id: '${hub.id}/subnets/AzureFirewallSubnet' }
          publicIPAddress: { id: fwPip.id }
        }
      }
    ]
  }
}

resource fwDiag 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'to-logs'
  scope: firewall
  properties: {
    workspaceId: log_workspace_id
    logAnalyticsDestinationType: 'Dedicated'
    logs: [{ categoryGroup: 'allLogs', enabled: true }]
  }
}

// Created but intentionally NOT associated with any spoke subnet (staged cutover).
resource routeTable 'Microsoft.Network/routeTables@2024-05-01' = {
  name: '${hubName}-spoke-udr'
  location: location
  tags: tags
  properties: {
    disableBgpRoutePropagation: true
    routes: [
      {
        name: 'default-to-firewall'
        properties: {
          addressPrefix: '0.0.0.0/0'
          nextHopType: 'VirtualAppliance'
          nextHopIpAddress: firewall.properties.ipConfigurations[0].properties.privateIPAddress
        }
      }
    ]
  }
}

// ───────── Bastion (Basic) ─────────
resource bastionPip 'Microsoft.Network/publicIPAddresses@2024-05-01' = if (deploy_bastion) {
  name: '${hubName}-bastion-pip'
  location: location
  tags: tags
  sku: { name: 'Standard', tier: 'Regional' }
  zones: zones
  properties: {
    publicIPAllocationMethod: 'Static'
    ddosSettings: ddosIp ? { protectionMode: 'Enabled' } : null
  }
}

resource bastion 'Microsoft.Network/bastionHosts@2024-05-01' = if (deploy_bastion) {
  name: '${hubName}-bastion'
  location: location
  tags: tags
  sku: { name: 'Basic' }
  properties: {
    ipConfigurations: [
      {
        name: 'ipconfig'
        properties: {
          subnet: { id: '${hub.id}/subnets/AzureBastionSubnet' }
          publicIPAddress: { id: bastionPip.id }
        }
      }
    ]
  }
}

// ───────── DNS Private Resolver (inbound) ─────────
// Lets on-premises/VPN clients resolve privatelink zones linked to the hub and spoke.
resource resolver 'Microsoft.Network/dnsResolvers@2022-07-01' = if (deploy_dns_resolver) {
  name: '${hubName}-dnsr'
  location: location
  tags: tags
  properties: { virtualNetwork: { id: hub.id } }
}

resource resolverInbound 'Microsoft.Network/dnsResolvers/inboundEndpoints@2022-07-01' = if (deploy_dns_resolver) {
  parent: resolver
  name: 'inbound'
  location: location
  properties: {
    ipConfigurations: [{ privateIpAllocationMethod: 'Dynamic', subnet: { id: '${hub.id}/subnets/dns-inbound' } }]
  }
}

output hub_vnet_id string = hub.id
output hub_vnet_name string = hub.name
output firewall_private_ip string = firewall.properties.ipConfigurations[0].properties.privateIPAddress
output firewall_public_ip_id string = fwPip.id
output spoke_route_table_id string = routeTable.id
output bastion_name string = deploy_bastion ? bastion.name : ''
output dns_resolver_inbound_ip string = deploy_dns_resolver ? resolverInbound!.properties.ipConfigurations[0].privateIpAddress : ''
