// Copy to local.bicepparam (git-ignored) and replace every placeholder. Mirrors infra\public.tfvars.example.
using './main.bicep'

param network_mode = 'public'
param public_service_bus_sku = 'Standard'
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
// Replace with actual operator egress addresses. Runtime NAT egress is added by the template.
param allowed_public_cidrs = ['203.0.113.8/32']
param aks_api_allowed_cidrs = ['203.0.113.8/32']
param support_enabled = false
param provision_application_containers = false
param configure_secret_bindings = false
param enable_application_runtime = false
param enable_fulfillment = false

// Zone redundancy (see docs/zonal-resiliency/bicep-zone-redundancy.md). ACR zone redundancy applies to private mode only.
param zone_redundancy = false
param aks_node_vm_size = 'Standard_D2as_v5'
param zone_redundant_cosmos = true
// app-only (default) = application stack only; full = + Front Door Premium, Service Bus Premium, hub firewall/DNS/Bastion/DDoS/Sentinel. See docs/production-architecture.md.
param deployment_mode = 'app-only'
