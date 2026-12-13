// Copy to local.bicepparam (git-ignored) and replace every placeholder. Mirrors infra\private.tfvars.example.
using './main.bicep'

param network_mode = 'private'
param location = 'swedencentral'
param name = 'replaceunique'
param subscription_id = '<HUB_SUBSCRIPTION_ID>'
param tenant_id = '00000000-0000-0000-0000-000000000000'
param database_admin_object_id = '00000000-0000-0000-0000-000000000000'
param database_admin_name = 'REPLACE-existing-database-admins-group'
param aks_admin_group_object_ids = ['00000000-0000-0000-0000-000000000000']
param mysql_directory_identity_id = '/subscriptions/REPLACE/resourceGroups/REPLACE/providers/Microsoft.ManagedIdentity/userAssignedIdentities/REPLACE'
param provision_mysql_history = true
param api_audience = '00000000-0000-0000-0000-000000000000'
param api_scope = 'api://REPLACE-approved-internal-api/.default'
param api_auth_client_id = '00000000-0000-0000-0000-000000000000'
param customer_jwt_audience = '00000000-0000-0000-0000-000000000000'
param catalog_order_base_url = 'https://orders.retail.internal'
param support_enabled = false
// Foundry infrastructure (private, Sweden Central only). Disabled by default; see docs/bicep-foundry-infrastructure.md.
param provision_foundry_infrastructure = false
param foundry_infrastructure = {}
param provision_application_containers = false
param configure_secret_bindings = false
// DR secondary region (docs/dr/). Off by default; flip enabled only after the approval gates in docs/dr/dr-drill-sop.md.
param dr = {
  enabled: false
  secondary_region: 'norwayeast'
  secondary_profile: 'nonpaired'
  vnet_cidr: '10.41.0.0/16'
  cosmos_secondary: false
  sql_secondary: true
  sql_failover_group: false
  acr_replica: false
  acr_private_endpoint: false
  service_bus_secondary: false
  secondary_web_app_name: ''
  dns_links: true
}


// Optional VM tiers for Azure Site Recovery. Off by default; see docs/vm-workloads.md. Costs real money when enabled.
param vm_workloads = {}
// param vm_workloads = { loyalty: true, wms: true, ssh_public_key: 'ssh-ed25519 AAAA...PUBLIC-KEY-ONLY', zone: '' }

// Zone redundancy: false = single-zone (default); true = zone-redundant everywhere feasible. See docs/zonal-resiliency/bicep-zone-redundancy.md.
param zone_redundancy = false
param aks_node_vm_size = 'Standard_D2as_v5'
// Only used when zone_redundancy = true; set false while Cosmos AZ migration is disabled on the subscription.
param zone_redundant_cosmos = true
// app-only (default) = application stack only; full = + Front Door Premium, Service Bus Premium, hub firewall/DNS/Bastion/DDoS/Sentinel. See docs/production-architecture.md.
param deployment_mode = 'app-only'
