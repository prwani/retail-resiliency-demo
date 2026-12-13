// NSGs and subnet definitions for the optional VM-based Loyalty (Windows) and WMS (Linux) tiers.
// Returns ready-to-use subnet objects so workload.bicep can add them to the VNet's inline subnet list
// (child-created subnets would be removed by the next VNet PUT).
param name string
param location string
param tags object
param loyalty bool
param wms bool
param natGatewayId string
param asrRegionTag string = location

var vnetCidr = '10.40.0.0/16'
var cidrs = {
  loyaltyWeb: '10.40.13.0/27'
  loyaltySql: '10.40.13.32/27'
  wmsApp: '10.40.13.64/27'
  wmsDb: '10.40.13.96/27'
}

// Outbound Internet 443/80 leaves through the existing NAT gateway for first-boot package installs and Azure Site Recovery
// (Mobility agent -> Storage/EventHub/Site Recovery service tags). Everything else outbound is VNet-local.
var asrOutbound = [
  { name: 'allow-entra', priority: 100, port: '443', dest: 'AzureActiveDirectory' }
  { name: 'allow-site-recovery', priority: 110, port: '443', dest: 'AzureSiteRecovery' }
  { name: 'allow-storage-region', priority: 120, port: '443', dest: 'Storage.${asrRegionTag}' }
  { name: 'allow-eventhub-region', priority: 130, port: '443', dest: 'EventHub.${asrRegionTag}' }
  { name: 'allow-monitor', priority: 140, port: '443', dest: 'AzureMonitor' }
  { name: 'allow-keyvault', priority: 150, port: '443', dest: 'AzureKeyVault' }
]

func rule(ruleName string, priority int, direction string, access string, port string, source string, dest string) object => {
  name: ruleName
  properties: {
    priority: priority
    direction: direction
    access: access
    protocol: 'Tcp'
    sourcePortRange: '*'
    destinationPortRange: port
    sourceAddressPrefix: source
    destinationAddressPrefix: dest
  }
}

var common = concat(
  map(asrOutbound, r => rule(r.name, r.priority, 'Outbound', 'Allow', r.port, 'VirtualNetwork', r.dest)),
  [
    rule('allow-vnet-out', 200, 'Outbound', 'Allow', '*', 'VirtualNetwork', 'VirtualNetwork')
    rule('allow-package-bootstrap', 300, 'Outbound', 'Allow', '443', 'VirtualNetwork', 'Internet')
    rule('allow-package-bootstrap-http', 310, 'Outbound', 'Allow', '80', 'VirtualNetwork', 'Internet')
    rule('deny-internet-out', 4000, 'Outbound', 'Deny', '*', '*', 'Internet')
    rule('deny-internet-in', 4000, 'Inbound', 'Deny', '*', 'Internet', '*')
  ]
)

var defs = concat(
  loyalty ? [
    {
      key: 'loyalty-web'
      cidr: cidrs.loyaltyWeb
      rules: concat([
        rule('allow-http-in', 100, 'Inbound', 'Allow', '80', vnetCidr, '*')
        rule('allow-lb-probe', 110, 'Inbound', 'Allow', '80', 'AzureLoadBalancer', '*')
      ], common)
    }
    {
      key: 'loyalty-sql'
      cidr: cidrs.loyaltySql
      rules: concat([
        rule('allow-sql-from-web', 100, 'Inbound', 'Allow', '1433', cidrs.loyaltyWeb, '*')
      ], common)
    }
  ] : [],
  wms ? [
    {
      key: 'wms-app'
      cidr: cidrs.wmsApp
      rules: concat([
        rule('allow-ui-in', 100, 'Inbound', 'Allow', '8080', vnetCidr, '*')
      ], common)
    }
    {
      key: 'wms-db'
      cidr: cidrs.wmsDb
      rules: concat([
        rule('allow-postgres-from-app', 100, 'Inbound', 'Allow', '5432', cidrs.wmsApp, '*')
      ], common)
    }
  ] : []
)

resource nsgs 'Microsoft.Network/networkSecurityGroups@2024-05-01' = [for d in defs: {
  name: '${name}-${d.key}-nsg'
  location: location
  tags: tags
  properties: { securityRules: d.rules }
}]

output subnets array = [for (d, i) in defs: {
  name: 'vm-${d.key}'
  properties: {
    addressPrefix: d.cidr
    networkSecurityGroup: { id: nsgs[i].id }
    natGateway: empty(natGatewayId) ? null : { id: natGatewayId }
    defaultOutboundAccess: false
    privateLinkServiceNetworkPolicies: d.key == 'loyalty-web' ? 'Disabled' : 'Enabled'
    serviceEndpoints: [{ service: 'Microsoft.Storage' }]
  }
}]
output cidrs object = cidrs
