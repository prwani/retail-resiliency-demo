# Optional VM tiers for Azure Site Recovery coverage. Mirrors infra-bicep/modules/vm-*.bicep. Off unless var.vm_workloads enables it.
#   Loyalty (Windows): IIS/.NET web VM(s) behind an internal LB + Private Link Service, SQL Server VM. DR tier 2.
#   WMS (Linux): app VM (container from ACR) + PostgreSQL VM, optional warm standby in a DR region. DR tier 1.
# Private network mode only (enforced by the variable validation).

locals {
  vm_loyalty = local.private && var.vm_workloads.loyalty
  vm_wms     = local.private && var.vm_workloads.wms
  vm_on      = local.vm_loyalty || local.vm_wms
  vm_dr      = local.vm_on && var.vm_workloads.dr.enabled
  vm_standby = local.vm_wms && var.vm_workloads.dr.enabled

  # Dedicated RBAC Key Vaults per workload (the retail vault is not used): loyalty SQL secret, WMS app DB password, WMS replication password.
  vm_kv_names = { loyalty = "${var.name}-lykv", wms = "${var.name}-wmskv", wmsrepl = "${var.name}-wmsrk" }
  vm_kvs = merge(
    local.vm_loyalty ? { loyalty = local.vm_kv_names.loyalty } : {},
    local.vm_wms ? { wms = local.vm_kv_names.wms, wmsrepl = local.vm_kv_names.wmsrepl } : {}
  )
  vm_asr    = local.vm_dr && var.vm_workloads.dr.asr
  vm_tags   = merge(local.tags, { workload = "vm-tier" })
  vm_zone   = var.vm_workloads.zone == "" ? null : var.vm_workloads.zone
  vm_dr_loc = var.vm_workloads.dr.location

  vm_vnet_cidr = "10.40.0.0/16"
  vm_cidrs = {
    loyalty-web = "10.40.13.0/27"
    loyalty-sql = "10.40.13.32/27"
    wms-app     = "10.40.13.64/27"
    wms-db      = "10.40.13.96/27"
    dr-wms-app  = "10.41.13.64/27"
    dr-wms-db   = var.vm_workloads.standby_cidr
  }
  vm_sql_ip        = cidrhost(local.vm_cidrs["loyalty-sql"], 4)
  vm_db_ip         = cidrhost(local.vm_cidrs["wms-db"], 4)
  vm_standby_db_ip = cidrhost(local.vm_cidrs["dr-wms-db"], 4)

  # Outbound 443/80 leaves through NAT for first-boot installs and Site Recovery; everything else outbound is VNet-local.
  vm_common_rules = { for region, tag in { primary = var.location, dr = local.vm_dr_loc } : region => concat(
    [for r in [
      { name = "allow-entra", priority = 100, port = "443", dest = "AzureActiveDirectory" },
      { name = "allow-site-recovery", priority = 110, port = "443", dest = "AzureSiteRecovery" },
      { name = "allow-storage-region", priority = 120, port = "443", dest = "Storage.${tag}" },
      { name = "allow-eventhub-region", priority = 130, port = "443", dest = "EventHub.${tag}" },
      { name = "allow-monitor", priority = 140, port = "443", dest = "AzureMonitor" },
      { name = "allow-keyvault", priority = 150, port = "443", dest = "AzureKeyVault" },
      ] : { name = r.name, priority = r.priority, direction = "Outbound", access = "Allow", port = r.port, source = "VirtualNetwork", dest = r.dest }
    ],
    [
      { name = "allow-vnet-out", priority = 200, direction = "Outbound", access = "Allow", port = "*", source = "VirtualNetwork", dest = "VirtualNetwork" },
      { name = "allow-package-bootstrap", priority = 300, direction = "Outbound", access = "Allow", port = "443", source = "VirtualNetwork", dest = "Internet" },
      { name = "allow-package-bootstrap-http", priority = 310, direction = "Outbound", access = "Allow", port = "80", source = "VirtualNetwork", dest = "Internet" },
      { name = "deny-internet-out", priority = 4000, direction = "Outbound", access = "Deny", port = "*", source = "*", dest = "Internet" },
      { name = "deny-internet-in", priority = 4000, direction = "Inbound", access = "Deny", port = "*", source = "Internet", dest = "*" },
    ]
  ) }

  vm_subnets = merge(
    local.vm_loyalty ? {
      loyalty-web = {
        region = "primary"
        rules = [
          { name = "allow-http-in", priority = 100, direction = "Inbound", access = "Allow", port = "80", source = local.vm_vnet_cidr, dest = "*" },
          { name = "allow-lb-probe", priority = 110, direction = "Inbound", access = "Allow", port = "80", source = "AzureLoadBalancer", dest = "*" },
        ]
      }
      loyalty-sql = {
        region = "primary"
        rules  = [{ name = "allow-sql-from-web", priority = 100, direction = "Inbound", access = "Allow", port = "1433", source = local.vm_cidrs["loyalty-web"], dest = "*" }]
      }
    } : {},
    local.vm_wms ? {
      wms-app = {
        region = "primary"
        rules  = [{ name = "allow-ui-in", priority = 100, direction = "Inbound", access = "Allow", port = "8080", source = local.vm_vnet_cidr, dest = "*" }]
      }
      wms-db = {
        region = "primary"
        rules  = [{ name = "allow-postgres-from-app", priority = 100, direction = "Inbound", access = "Allow", port = "5432", source = local.vm_cidrs["wms-app"], dest = "*" }]
      }
    } : {},
    local.vm_standby ? {
      dr-wms-app = {
        region = "dr"
        rules  = [{ name = "allow-ui-in", priority = 100, direction = "Inbound", access = "Allow", port = "8080", source = "VirtualNetwork", dest = "*" }]
      }
      dr-wms-db = {
        region = "dr"
        rules  = [{ name = "allow-postgres-from-app", priority = 100, direction = "Inbound", access = "Allow", port = "5432", source = local.vm_cidrs["dr-wms-app"], dest = "*" }]
      }
    } : {},
  )
  vm_regions = merge(
    local.vm_on ? { primary = { location = var.location, rg = azurerm_resource_group.retail.name } } : {},
    local.vm_dr ? { dr = { location = local.vm_dr_loc, rg = azurerm_resource_group.vm_dr[0].name } } : {},
  )

  vm_win_image   = { publisher = "MicrosoftWindowsServer", offer = "WindowsServer", sku = "2022-datacenter-g2" }
  vm_sql_image   = { publisher = "MicrosoftSQLServer", offer = "sql2022-ws2022", sku = "standard-gen2" }
  vm_linux_image = { publisher = "Canonical", offer = "0001-com-ubuntu-server-jammy", sku = "22_04-lts-gen2" }

  vm_scripts = "${path.module}/../vm-workloads/scripts"
  vm_pkg_url = local.vm_loyalty ? "${azurerm_storage_account.vm_pkg[0].primary_blob_endpoint}releases/loyalty.zip" : ""
  vm_db_cloud_init = replace(replace(replace(replace(replace(replace(replace(replace(file("${local.vm_scripts}/wms-db.cloud-init.yaml"),
    "__VAULT__", local.vm_kv_names.wms),
    "__REPL_VAULT__", local.vm_kv_names.wmsrepl),
    "__CLIENT_ID__", local.vm_wms ? azurerm_user_assigned_identity.vm_wms_db[0].client_id : ""),
    "__APP_CIDR__", local.vm_cidrs["wms-app"]),
    "__STANDBY_CIDR__", var.vm_workloads.standby_cidr),
    "__SCHEMA_B64__", base64encode(file("${path.module}/../vm-workloads/apps/wms/schema.sql"))),
    "__ASR_PRE_B64__", base64encode(file("${local.vm_scripts}/asr-pre.sh"))),
  "__ASR_POST_B64__", base64encode(file("${local.vm_scripts}/asr-post.sh")))
  vm_app_cloud_init = { for target, db_host in { primary = local.vm_db_ip, dr = local.vm_standby_db_ip } : target => replace(replace(replace(replace(replace(
    file("${local.vm_scripts}/wms-app.cloud-init.yaml"),
    "__ACR__", azurerm_container_registry.retail.name),
    "__IMAGE__", var.vm_workloads.wms_image),
    "__DB_HOST__", db_host),
    "__VAULT__", local.vm_kv_names.wms),
  "__CLIENT_ID__", local.vm_wms ? azurerm_user_assigned_identity.vm_wms_app[0].client_id : "") }
  vm_standby_cloud_init = replace(replace(replace(file("${local.vm_scripts}/wms-standby.cloud-init.yaml"),
    "__VAULT__", local.vm_kv_names.wmsrepl), "__PRIMARY_IP__", local.vm_db_ip),
  "__CLIENT_ID__", local.vm_standby ? azurerm_user_assigned_identity.vm_wms_standby[0].client_id : "")

  # One entry per VM. monitor/backup mean DCR association and Azure Backup protection (primary region only).
  vms = merge(
    local.vm_loyalty ? { for i in range(var.vm_workloads.loyalty_web_count) : "lyw${i}" => {
      os      = "windows", size = var.vm_workloads.loyalty_web_size, region = "primary", subnet = "loyalty-web", ip = null
      image   = local.vm_win_image, identity = azurerm_user_assigned_identity.vm_loyalty[0].id, data_gb = 0, custom_data = null
      monitor = true, backup = true, lb = true, tags = { "dr-tier" = "2", role = "loyalty-web" }
    } } : {},
    local.vm_loyalty ? { lysql = {
      os      = "windows", size = var.vm_workloads.loyalty_sql_size, region = "primary", subnet = "loyalty-sql", ip = local.vm_sql_ip
      image   = local.vm_sql_image, identity = azurerm_user_assigned_identity.vm_loyalty_sql[0].id, data_gb = 128, custom_data = null
      monitor = true, backup = true, lb = false, tags = { "dr-tier" = "2", role = "loyalty-sql" }
    } } : {},
    local.vm_wms ? { wmsdb = {
      os          = "linux", size = var.vm_workloads.wms_db_size, region = "primary", subnet = "wms-db", ip = local.vm_db_ip
      image       = local.vm_linux_image, identity = azurerm_user_assigned_identity.vm_wms_db[0].id, data_gb = 128
      custom_data = base64encode(local.vm_db_cloud_init)
      monitor     = true, backup = true, lb = false, tags = { "dr-tier" = "1", role = "wms-db" }
    } } : {},
    local.vm_wms ? { wmsapp = {
      os          = "linux", size = var.vm_workloads.wms_app_size, region = "primary", subnet = "wms-app", ip = null
      image       = local.vm_linux_image, identity = azurerm_user_assigned_identity.vm_wms_app[0].id, data_gb = 0
      custom_data = base64encode(local.vm_app_cloud_init["primary"])
      monitor     = true, backup = true, lb = false, tags = { "dr-tier" = "1", role = "wms-app" }
    } } : {},
    local.vm_standby ? { wmsdbs = {
      os          = "linux", size = var.vm_workloads.dr.db_size, region = "dr", subnet = "dr-wms-db", ip = local.vm_standby_db_ip
      image       = local.vm_linux_image, identity = azurerm_user_assigned_identity.vm_wms_standby[0].id, data_gb = 128
      custom_data = base64encode(local.vm_standby_cloud_init)
      monitor     = false, backup = false, lb = false, tags = { "dr-tier" = "1", role = "wms-db-standby" }
    } } : {},
    local.vm_standby && var.vm_workloads.dr.app_running ? { wmsapps = {
      os          = "linux", size = var.vm_workloads.dr.app_size, region = "dr", subnet = "dr-wms-app", ip = null
      image       = local.vm_linux_image, identity = azurerm_user_assigned_identity.vm_wms_app[0].id, data_gb = 0
      custom_data = base64encode(local.vm_app_cloud_init["dr"])
      monitor     = false, backup = false, lb = false, tags = { "dr-tier" = "1", role = "wms-app-standby" }
    } } : {},
  )
  vm_names = { for k, v in local.vms : k => "${var.name}-${k}" }
  # Windows NetBIOS names: <=15 chars, no trailing dash; keep role key (lyw0, lysql) and truncate the prefix.
  # computerName is immutable, so keep the first-15-chars rule that existing VMs (retailbcp01-lyw, retailbcp01-lys) were created with
  # and only switch to the compact prefix+role form when that rule would end in a dash or collide (replica index 1-9).
  vm_computer_names = { for k, v in local.vms : k => (
    endswith(substr("${var.name}-${k}", 0, 15), "-") || can(regex("[1-9]$", k))
    ? "${substr(replace(var.name, "-", ""), 0, max(0, 15 - length(k)))}${k}"
    : substr("${var.name}-${k}", 0, 15)
  ) }
  vm_ids = merge(
    { for k, v in azurerm_windows_virtual_machine.vm : k => v.id },
    { for k, v in azurerm_linux_virtual_machine.vm : k => v.id },
  )
}

resource "random_password" "vm_admin" {
  count            = local.vm_loyalty ? 1 : 0
  length           = 32
  special          = true
  override_special = "!#%*-_"
  min_lower        = 2
  min_upper        = 2
  min_numeric      = 2
  min_special      = 2
}

# ───────── network ─────────
resource "azurerm_public_ip" "vm_nat" {
  for_each            = local.vm_regions
  name                = "${var.name}-vm-nat-${each.key}"
  resource_group_name = each.value.rg
  location            = each.value.location
  allocation_method   = "Static"
  sku                 = "Standard"
  tags                = local.vm_tags
}

resource "azurerm_nat_gateway" "vm" {
  for_each            = local.vm_regions
  name                = "${var.name}-vm-nat-${each.key}"
  resource_group_name = each.value.rg
  location            = each.value.location
  sku_name            = "Standard"
  tags                = local.vm_tags
}

resource "azurerm_nat_gateway_public_ip_association" "vm" {
  for_each             = local.vm_regions
  nat_gateway_id       = azurerm_nat_gateway.vm[each.key].id
  public_ip_address_id = azurerm_public_ip.vm_nat[each.key].id
}

resource "azurerm_resource_group" "vm_dr" {
  count    = local.vm_dr ? 1 : 0
  name     = "${var.name}-dr-rg"
  location = local.vm_dr_loc
  tags     = local.vm_tags
}

resource "azurerm_virtual_network" "vm_dr" {
  count               = local.vm_standby ? 1 : 0
  name                = "${var.name}-dr-vnet"
  resource_group_name = azurerm_resource_group.vm_dr[0].name
  location            = local.vm_dr_loc
  address_space       = ["10.41.0.0/16"]
  tags                = local.vm_tags
}

resource "azurerm_virtual_network_peering" "vm_primary_to_dr" {
  count                        = local.vm_standby ? 1 : 0
  name                         = "primary-to-dr"
  resource_group_name          = azurerm_resource_group.retail.name
  virtual_network_name         = azurerm_virtual_network.retail.name
  remote_virtual_network_id    = azurerm_virtual_network.vm_dr[0].id
  allow_virtual_network_access = true
  allow_forwarded_traffic      = true
}

resource "azurerm_virtual_network_peering" "vm_dr_to_primary" {
  count                        = local.vm_standby ? 1 : 0
  name                         = "dr-to-primary"
  resource_group_name          = azurerm_resource_group.vm_dr[0].name
  virtual_network_name         = azurerm_virtual_network.vm_dr[0].name
  remote_virtual_network_id    = azurerm_virtual_network.retail.id
  allow_virtual_network_access = true
  allow_forwarded_traffic      = true
}

resource "azurerm_network_security_group" "vm" {
  for_each            = local.vm_subnets
  name                = "${var.name}-${each.key}-nsg"
  resource_group_name = local.vm_regions[each.value.region].rg
  location            = local.vm_regions[each.value.region].location
  tags                = local.tags
  dynamic "security_rule" {
    for_each = concat(each.value.rules, local.vm_common_rules[each.value.region])
    content {
      name                       = security_rule.value.name
      priority                   = security_rule.value.priority
      direction                  = security_rule.value.direction
      access                     = security_rule.value.access
      protocol                   = "Tcp"
      source_port_range          = "*"
      destination_port_range     = security_rule.value.port
      source_address_prefix      = security_rule.value.source
      destination_address_prefix = security_rule.value.dest
    }
  }
}

resource "azurerm_subnet" "vm" {
  for_each                        = local.vm_subnets
  name                            = "vm-${each.key}"
  resource_group_name             = local.vm_regions[each.value.region].rg
  virtual_network_name            = each.value.region == "primary" ? azurerm_virtual_network.retail.name : azurerm_virtual_network.vm_dr[0].name
  address_prefixes                = [local.vm_cidrs[each.key]]
  default_outbound_access_enabled = false
  # The ASR cache account admits the primary VM subnets through this endpoint; the Private Link Service NAT IP needs policies off.
  service_endpoints                             = local.vm_asr && each.value.region == "primary" ? ["Microsoft.Storage"] : []
  private_link_service_network_policies_enabled = each.key != "loyalty-web"
}

resource "azurerm_subnet_network_security_group_association" "vm" {
  for_each                  = local.vm_subnets
  subnet_id                 = azurerm_subnet.vm[each.key].id
  network_security_group_id = azurerm_network_security_group.vm[each.key].id
}

resource "azurerm_subnet_nat_gateway_association" "vm" {
  for_each       = local.vm_subnets
  subnet_id      = azurerm_subnet.vm[each.key].id
  nat_gateway_id = azurerm_nat_gateway.vm[each.value.region].id
  depends_on     = [azurerm_nat_gateway_public_ip_association.vm]
}

# ───────── identities ─────────
resource "azurerm_user_assigned_identity" "vm_loyalty" {
  count               = local.vm_loyalty ? 1 : 0
  name                = "${var.name}-loyalty"
  resource_group_name = azurerm_resource_group.retail.name
  location            = var.location
  tags                = local.tags
}

resource "azurerm_user_assigned_identity" "vm_loyalty_sql" {
  count               = local.vm_loyalty ? 1 : 0
  name                = "${var.name}-loyalty-sql"
  resource_group_name = azurerm_resource_group.retail.name
  location            = var.location
  tags                = local.tags
}

resource "azurerm_user_assigned_identity" "vm_wms_standby" {
  count               = local.vm_standby ? 1 : 0
  name                = "${var.name}-wms-standby"
  resource_group_name = azurerm_resource_group.retail.name
  location            = var.location
  tags                = local.tags
}

resource "azurerm_user_assigned_identity" "vm_wms_app" {
  count               = local.vm_wms ? 1 : 0
  name                = "${var.name}-wms-app"
  resource_group_name = azurerm_resource_group.retail.name
  location            = var.location
  tags                = local.tags
}

resource "azurerm_user_assigned_identity" "vm_wms_db" {
  count               = local.vm_wms ? 1 : 0
  name                = "${var.name}-wms-db"
  resource_group_name = azurerm_resource_group.retail.name
  location            = var.location
  tags                = local.tags
}

# ───────── Loyalty package storage (private, Entra-only) ─────────
resource "azurerm_storage_account" "vm_pkg" {
  count                           = local.vm_loyalty ? 1 : 0
  name                            = "${var.name}vmpkg"
  resource_group_name             = azurerm_resource_group.retail.name
  location                        = var.location
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  account_kind                    = "StorageV2"
  allow_nested_items_to_be_public = false
  shared_access_key_enabled       = false
  min_tls_version                 = "TLS1_2"
  public_network_access_enabled   = false
  https_traffic_only_enabled      = true
  tags                            = local.tags
}

resource "azurerm_storage_container" "vm_pkg" {
  count              = local.vm_loyalty ? 1 : 0
  name               = "releases"
  storage_account_id = azurerm_storage_account.vm_pkg[0].id
}

resource "azurerm_private_endpoint" "vm_pkg" {
  count               = local.vm_loyalty ? 1 : 0
  name                = "${var.name}-vmpkg-blob-pe"
  resource_group_name = azurerm_resource_group.retail.name
  location            = var.location
  subnet_id           = azurerm_subnet.retail["endpoints"].id
  tags                = local.tags
  private_service_connection {
    name                           = "blob"
    private_connection_resource_id = azurerm_storage_account.vm_pkg[0].id
    subresource_names              = ["blob"]
    is_manual_connection           = false
  }
  private_dns_zone_group {
    name                 = "default"
    private_dns_zone_ids = [azurerm_private_dns_zone.retail["blob"].id]
  }
}

# ───────── integration: events, ACR, Key Vault ─────────
resource "azurerm_role_assignment" "vm_pkg_read" {
  count                = local.vm_loyalty ? 1 : 0
  scope                = azurerm_storage_account.vm_pkg[0].id
  role_definition_name = "Storage Blob Data Reader"
  principal_id         = azurerm_user_assigned_identity.vm_loyalty[0].principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_servicebus_queue" "loyalty_events" {
  count                                = local.vm_loyalty ? 1 : 0
  name                                 = "loyalty-events"
  namespace_id                         = azurerm_servicebus_namespace.retail.id
  lock_duration                        = "PT1M"
  max_delivery_count                   = 10
  dead_lettering_on_message_expiration = true
}

resource "azurerm_role_assignment" "vm_loyalty_bus" {
  count                = local.vm_loyalty ? 1 : 0
  scope                = azurerm_servicebus_namespace.retail.id
  role_definition_name = "Azure Service Bus Data Receiver"
  principal_id         = azurerm_user_assigned_identity.vm_loyalty[0].principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_role_assignment" "vm_wms_acr_pull" {
  count                = local.vm_wms ? 1 : 0
  scope                = azurerm_container_registry.retail.id
  role_definition_name = "AcrPull"
  principal_id         = azurerm_user_assigned_identity.vm_wms_app[0].principal_id
  principal_type       = "ServicePrincipal"
}

# ───────── dedicated Key Vaults (RBAC, private endpoint only, existing vaultcore zone) ─────────
# Three vaults so each reader reaches only the secrets it needs. One writer identity per vault, Secrets User for readers.
resource "azurerm_key_vault" "vm" {
  for_each                      = local.vm_kvs
  name                          = each.value
  resource_group_name           = azurerm_resource_group.retail.name
  location                      = var.location
  tenant_id                     = var.tenant_id
  sku_name                      = "standard"
  rbac_authorization_enabled    = true
  purge_protection_enabled      = true
  soft_delete_retention_days    = 7
  public_network_access_enabled = false
  tags                          = local.tags
  network_acls {
    bypass         = "None"
    default_action = "Deny"
  }
}

resource "azurerm_private_endpoint" "vm_kv" {
  for_each            = local.vm_kvs
  name                = "${each.value}-pe"
  resource_group_name = azurerm_resource_group.retail.name
  location            = var.location
  subnet_id           = azurerm_subnet.retail["endpoints"].id
  tags                = local.tags
  private_service_connection {
    name                           = "vault"
    private_connection_resource_id = azurerm_key_vault.vm[each.key].id
    subresource_names              = ["vault"]
    is_manual_connection           = false
  }
  private_dns_zone_group {
    name                 = "default"
    private_dns_zone_ids = [azurerm_private_dns_zone.retail["vault"].id]
  }
}
# Vault-scope roles on the dedicated vaults: wms-db writes both WMS vaults; wms-app reads the app vault; wms-standby reads only the replication vault.
resource "azurerm_role_assignment" "vm_wms_app_secrets" {
  count                = local.vm_wms ? 1 : 0
  scope                = azurerm_key_vault.vm["wms"].id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.vm_wms_app[0].principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_role_assignment" "vm_wms_db_secrets" {
  count                = local.vm_wms ? 1 : 0
  scope                = azurerm_key_vault.vm["wms"].id
  role_definition_name = "Key Vault Secrets Officer"
  principal_id         = azurerm_user_assigned_identity.vm_wms_db[0].principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_role_assignment" "vm_wms_db_repl_secrets" {
  count                = local.vm_wms ? 1 : 0
  scope                = azurerm_key_vault.vm["wmsrepl"].id
  role_definition_name = "Key Vault Secrets Officer"
  principal_id         = azurerm_user_assigned_identity.vm_wms_db[0].principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_role_assignment" "vm_wms_standby_secrets" {
  count                = local.vm_standby ? 1 : 0
  scope                = azurerm_key_vault.vm["wmsrepl"].id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.vm_wms_standby[0].principal_id
  principal_type       = "ServicePrincipal"
}

# ───────── monitoring: data collection rules ─────────
resource "azurerm_monitor_data_collection_rule" "vm_windows" {
  count               = local.vm_loyalty ? 1 : 0
  name                = "${var.name}-vm-windows-dcr"
  resource_group_name = azurerm_resource_group.retail.name
  location            = var.location
  kind                = "Windows"
  tags                = local.tags
  destinations {
    log_analytics {
      name                  = "law"
      workspace_resource_id = azurerm_log_analytics_workspace.retail.id
    }
  }
  data_sources {
    performance_counter {
      name                          = "perf"
      streams                       = ["Microsoft-Perf"]
      sampling_frequency_in_seconds = 60
      counter_specifiers            = ["\\Processor(_Total)\\% Processor Time", "\\Memory\\Available MBytes", "\\LogicalDisk(_Total)\\% Free Space"]
    }
    windows_event_log {
      name           = "events"
      streams        = ["Microsoft-Event"]
      x_path_queries = ["Application!*[System[(Level=1 or Level=2)]]", "System!*[System[(Level=1 or Level=2)]]"]
    }
  }
  data_flow {
    streams      = ["Microsoft-Perf", "Microsoft-Event"]
    destinations = ["law"]
  }
}

resource "azurerm_monitor_data_collection_rule" "vm_linux" {
  count               = local.vm_wms ? 1 : 0
  name                = "${var.name}-vm-linux-dcr"
  resource_group_name = azurerm_resource_group.retail.name
  location            = var.location
  kind                = "Linux"
  tags                = local.tags
  destinations {
    log_analytics {
      name                  = "law"
      workspace_resource_id = azurerm_log_analytics_workspace.retail.id
    }
  }
  data_sources {
    performance_counter {
      name                          = "perf"
      streams                       = ["Microsoft-Perf"]
      sampling_frequency_in_seconds = 60
      counter_specifiers            = ["Processor(*)\\% Processor Time", "Memory(*)\\% Used Memory", "Logical Disk(*)\\% Used Space"]
    }
    syslog {
      name           = "syslog"
      streams        = ["Microsoft-Syslog"]
      facility_names = ["daemon", "syslog", "user"]
      log_levels     = ["Warning", "Error", "Critical", "Alert", "Emergency"]
    }
  }
  data_flow {
    streams      = ["Microsoft-Perf", "Microsoft-Syslog"]
    destinations = ["law"]
  }
}

# ───────── backup vault and policy (primary region; the ASR vault lives in the DR region) ─────────
resource "azurerm_recovery_services_vault" "vm" {
  count                         = local.vm_on ? 1 : 0
  name                          = "${var.name}-vm-rsv"
  resource_group_name           = azurerm_resource_group.retail.name
  location                      = var.location
  sku                           = "Standard"
  public_network_access_enabled = true
  immutability                  = "Unlocked"
  tags                          = local.tags
}

resource "azurerm_backup_policy_vm" "daily" {
  count                          = local.vm_on ? 1 : 0
  name                           = "daily-14d"
  resource_group_name            = azurerm_resource_group.retail.name
  recovery_vault_name            = azurerm_recovery_services_vault.vm[0].name
  policy_type                    = "V2"
  timezone                       = "UTC"
  instant_restore_retention_days = 2
  backup {
    frequency = "Daily"
    time      = "01:00"
  }
  retention_daily {
    count = 14
  }
}

# ───────── Loyalty: internal LB + Private Link Service for the web tier ─────────
resource "azurerm_lb" "loyalty" {
  count               = local.vm_loyalty ? 1 : 0
  name                = "${var.name}-loyalty-ilb"
  resource_group_name = azurerm_resource_group.retail.name
  location            = var.location
  sku                 = "Standard"
  tags                = local.tags
  frontend_ip_configuration {
    name                          = "fe"
    subnet_id                     = azurerm_subnet.vm["loyalty-web"].id
    private_ip_address_allocation = "Dynamic"
  }
}

resource "azurerm_lb_backend_address_pool" "loyalty_web" {
  count           = local.vm_loyalty ? 1 : 0
  name            = "web"
  loadbalancer_id = azurerm_lb.loyalty[0].id
}

resource "azurerm_lb_probe" "loyalty_health" {
  count               = local.vm_loyalty ? 1 : 0
  name                = "health"
  loadbalancer_id     = azurerm_lb.loyalty[0].id
  protocol            = "Http"
  port                = 80
  request_path        = "/healthz"
  interval_in_seconds = 15
  probe_threshold     = 2
}

resource "azurerm_lb_rule" "loyalty_http" {
  count                          = local.vm_loyalty ? 1 : 0
  name                           = "http"
  loadbalancer_id                = azurerm_lb.loyalty[0].id
  frontend_ip_configuration_name = "fe"
  backend_address_pool_ids       = [azurerm_lb_backend_address_pool.loyalty_web[0].id]
  probe_id                       = azurerm_lb_probe.loyalty_health[0].id
  protocol                       = "Tcp"
  frontend_port                  = 80
  backend_port                   = 80
}

resource "azurerm_private_link_service" "loyalty" {
  count                                       = local.vm_loyalty ? 1 : 0
  name                                        = "${var.name}-loyalty-pls"
  resource_group_name                         = azurerm_resource_group.retail.name
  location                                    = var.location
  load_balancer_frontend_ip_configuration_ids = [azurerm_lb.loyalty[0].frontend_ip_configuration[0].id]
  proxy_protocol_enabled                      = false
  tags                                        = local.tags
  nat_ip_configuration {
    name      = "pls"
    primary   = true
    subnet_id = azurerm_subnet.vm["loyalty-web"].id
  }
}

# ───────── generic VM: NIC, VM, Entra login, AMA, DCR association, data disk, backup, admin login role ─────────
resource "azurerm_network_interface" "vm" {
  for_each            = local.vms
  name                = "${local.vm_names[each.key]}-nic"
  resource_group_name = local.vm_regions[each.value.region].rg
  location            = local.vm_regions[each.value.region].location
  tags                = merge(local.vm_tags, each.value.tags)
  ip_configuration {
    name                          = "ipconfig1"
    subnet_id                     = azurerm_subnet.vm[each.value.subnet].id
    private_ip_address_allocation = each.value.ip == null ? "Dynamic" : "Static"
    private_ip_address            = each.value.ip
  }
}

resource "azurerm_network_interface_backend_address_pool_association" "vm" {
  for_each                = { for k, v in local.vms : k => v if v.lb }
  network_interface_id    = azurerm_network_interface.vm[each.key].id
  ip_configuration_name   = "ipconfig1"
  backend_address_pool_id = azurerm_lb_backend_address_pool.loyalty_web[0].id
}

resource "azurerm_windows_virtual_machine" "vm" {
  for_each                  = { for k, v in local.vms : k => v if v.os == "windows" }
  name                      = local.vm_names[each.key]
  computer_name             = local.vm_computer_names[each.key]
  resource_group_name       = local.vm_regions[each.value.region].rg
  location                  = local.vm_regions[each.value.region].location
  size                      = each.value.size
  zone                      = local.vm_zone
  license_type              = "Windows_Server"
  admin_username            = "retailadmin"
  admin_password            = random_password.vm_admin[0].result
  network_interface_ids     = [azurerm_network_interface.vm[each.key].id]
  provision_vm_agent        = true
  automatic_updates_enabled = true
  secure_boot_enabled       = true
  vtpm_enabled              = true
  tags                      = merge(local.vm_tags, each.value.tags)
  identity {
    type         = "SystemAssigned, UserAssigned"
    identity_ids = [each.value.identity]
  }
  os_disk {
    caching              = "ReadWrite"
    storage_account_type = "Premium_LRS"
  }
  source_image_reference {
    publisher = each.value.image.publisher
    offer     = each.value.image.offer
    sku       = each.value.image.sku
    version   = "latest"
  }
  boot_diagnostics {}
}

resource "azurerm_linux_virtual_machine" "vm" {
  for_each                        = { for k, v in local.vms : k => v if v.os == "linux" }
  name                            = local.vm_names[each.key]
  computer_name                   = substr(local.vm_names[each.key], 0, 63)
  resource_group_name             = local.vm_regions[each.value.region].rg
  location                        = local.vm_regions[each.value.region].location
  size                            = each.value.size
  zone                            = local.vm_zone
  admin_username                  = "retailadmin"
  disable_password_authentication = true
  network_interface_ids           = [azurerm_network_interface.vm[each.key].id]
  provision_vm_agent              = true
  custom_data                     = each.value.custom_data
  secure_boot_enabled             = true
  vtpm_enabled                    = true
  tags                            = merge(local.vm_tags, each.value.tags)
  admin_ssh_key {
    username   = "retailadmin"
    public_key = var.vm_workloads.ssh_public_key
  }
  identity {
    type         = "SystemAssigned, UserAssigned"
    identity_ids = [each.value.identity]
  }
  os_disk {
    caching              = "ReadWrite"
    storage_account_type = "Premium_LRS"
  }
  source_image_reference {
    publisher = each.value.image.publisher
    offer     = each.value.image.offer
    sku       = each.value.image.sku
    version   = "latest"
  }
  boot_diagnostics {}
}

resource "azurerm_managed_disk" "vm_data" {
  for_each             = { for k, v in local.vms : k => v if v.data_gb > 0 }
  name                 = "${local.vm_names[each.key]}-data"
  resource_group_name  = local.vm_regions[each.value.region].rg
  location             = local.vm_regions[each.value.region].location
  zone                 = local.vm_zone
  storage_account_type = "Premium_LRS"
  create_option        = "Empty"
  disk_size_gb         = each.value.data_gb
  tags                 = merge(local.vm_tags, each.value.tags)
}

resource "azurerm_virtual_machine_data_disk_attachment" "vm" {
  for_each           = azurerm_managed_disk.vm_data
  managed_disk_id    = each.value.id
  virtual_machine_id = local.vm_ids[each.key]
  lun                = 0
  caching            = "None"
}

resource "azurerm_virtual_machine_extension" "login" {
  for_each                   = local.vms
  name                       = each.value.os == "windows" ? "AADLoginForWindows" : "AADSSHLoginForLinux"
  virtual_machine_id         = local.vm_ids[each.key]
  publisher                  = "Microsoft.Azure.ActiveDirectory"
  type                       = each.value.os == "windows" ? "AADLoginForWindows" : "AADSSHLoginForLinux"
  type_handler_version       = each.value.os == "windows" ? "2.0" : "1.0"
  auto_upgrade_minor_version = true
  tags                       = merge(local.vm_tags, each.value.tags)
}

resource "azurerm_virtual_machine_extension" "ama" {
  for_each                   = local.vms
  name                       = each.value.os == "windows" ? "AzureMonitorWindowsAgent" : "AzureMonitorLinuxAgent"
  virtual_machine_id         = local.vm_ids[each.key]
  publisher                  = "Microsoft.Azure.Monitor"
  type                       = each.value.os == "windows" ? "AzureMonitorWindowsAgent" : "AzureMonitorLinuxAgent"
  type_handler_version       = "1.0"
  auto_upgrade_minor_version = true
  automatic_upgrade_enabled  = true
  tags                       = merge(local.vm_tags, each.value.tags)
  # Pin AMA to the UAMI; the system identity exists only so AADLogin installs and has no role assignments (ASR does not carry it).
  settings = jsonencode({
    authentication = { managedIdentity = { "identifier-name" = "mi_res_id", "identifier-value" = each.value.identity } }
  })
  depends_on = [azurerm_virtual_machine_extension.login]
}

resource "azurerm_monitor_data_collection_rule_association" "vm" {
  for_each                = { for k, v in local.vms : k => v if v.monitor }
  name                    = "dcr-${local.vm_names[each.key]}"
  target_resource_id      = local.vm_ids[each.key]
  data_collection_rule_id = each.value.os == "windows" ? azurerm_monitor_data_collection_rule.vm_windows[0].id : azurerm_monitor_data_collection_rule.vm_linux[0].id
  depends_on              = [azurerm_virtual_machine_extension.ama]
}

resource "azurerm_role_assignment" "vm_admin_login" {
  for_each             = local.vms
  scope                = local.vm_ids[each.key]
  role_definition_name = "Virtual Machine Administrator Login"
  principal_id         = var.database_admin_object_id
  principal_type       = "Group"
}

resource "azurerm_backup_protected_vm" "vm" {
  for_each            = { for k, v in local.vms : k => v if v.backup }
  resource_group_name = azurerm_resource_group.retail.name
  recovery_vault_name = azurerm_recovery_services_vault.vm[0].name
  source_vm_id        = local.vm_ids[each.key]
  backup_policy_id    = azurerm_backup_policy_vm.daily[0].id
}

# ───────── Loyalty SQL VM + bootstrap run commands ─────────
# SQL authentication is used for the loyalty API (Entra auth on SQL Server VMs requires tenant-wide Graph permissions, which are not allowed here).
# The SQL VM bootstrap generates the password and writes it to Key Vault with this identity; web VMs only read it.
resource "azurerm_mssql_virtual_machine" "loyalty" {
  count              = local.vm_loyalty ? 1 : 0
  virtual_machine_id = azurerm_windows_virtual_machine.vm["lysql"].id
  sql_license_type   = "AHUB"
  tags               = local.tags
}

# The SQL VM identity writes the SQL secret; the web identity only reads it.
resource "azurerm_role_assignment" "vm_loyalty_sql_secret_write" {
  count                = local.vm_loyalty ? 1 : 0
  scope                = azurerm_key_vault.vm["loyalty"].id
  role_definition_name = "Key Vault Secrets Officer"
  principal_id         = azurerm_user_assigned_identity.vm_loyalty_sql[0].principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_role_assignment" "vm_loyalty_sql_secret_read" {
  count                = local.vm_loyalty ? 1 : 0
  scope                = azurerm_key_vault.vm["loyalty"].id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.vm_loyalty[0].principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_virtual_machine_run_command" "sql_bootstrap" {
  count              = local.vm_loyalty ? 1 : 0
  name               = "bootstrap-sql"
  location           = var.location
  virtual_machine_id = azurerm_windows_virtual_machine.vm["lysql"].id
  source {
    script = file("${local.vm_scripts}/loyalty-sql.ps1")
  }
  parameter {
    name  = "SchemaB64"
    value = base64encode(file("${path.module}/../vm-workloads/apps/loyalty/schema.sql"))
  }
  parameter {
    name  = "VaultName"
    value = local.vm_kv_names.loyalty
  }
  parameter {
    name  = "ClientId"
    value = azurerm_user_assigned_identity.vm_loyalty_sql[0].client_id
  }
  parameter {
    name  = "WebCidr"
    value = local.vm_cidrs["loyalty-web"]
  }
  depends_on = [azurerm_mssql_virtual_machine.loyalty, azurerm_role_assignment.vm_loyalty_sql_secret_write, azurerm_private_endpoint.vm_kv]
}

resource "azurerm_virtual_machine_run_command" "web_bootstrap" {
  for_each           = { for k, v in local.vms : k => v if v.lb }
  name               = "bootstrap-web"
  location           = var.location
  virtual_machine_id = azurerm_windows_virtual_machine.vm[each.key].id
  source {
    script = file("${local.vm_scripts}/loyalty-web.ps1")
  }
  parameter {
    name  = "PackageUrl"
    value = local.vm_pkg_url
  }
  parameter {
    name  = "SqlHost"
    value = local.vm_sql_ip
  }
  parameter {
    name  = "ClientId"
    value = azurerm_user_assigned_identity.vm_loyalty[0].client_id
  }
  parameter {
    name  = "ServiceBusNamespace"
    value = azurerm_servicebus_namespace.retail.name
  }
  parameter {
    name  = "VaultName"
    value = local.vm_kv_names.loyalty
  }
  depends_on = [azurerm_role_assignment.vm_loyalty_sql_secret_read, azurerm_private_endpoint.vm_kv]
}

# ───────── Azure Site Recovery scaffolding (DR region vault, policy, fabrics, containers, mappings, cache) ─────────
# Per-VM replication items and the recovery plan are created by scripts after the primary VMs exist.
resource "azurerm_recovery_services_vault" "asr" {
  count                         = local.vm_asr ? 1 : 0
  name                          = "${var.name}-asr-rsv"
  resource_group_name           = azurerm_resource_group.vm_dr[0].name
  location                      = local.vm_dr_loc
  sku                           = "Standard"
  public_network_access_enabled = true
  tags                          = local.vm_tags
  identity {
    type = "SystemAssigned"
  }
}

resource "azurerm_site_recovery_replication_policy" "asr" {
  count                                                = local.vm_asr ? 1 : 0
  name                                                 = "a2a-24h-app-${var.vm_workloads.dr.app_consistent_minutes}m"
  resource_group_name                                  = azurerm_resource_group.vm_dr[0].name
  recovery_vault_name                                  = azurerm_recovery_services_vault.asr[0].name
  recovery_point_retention_in_minutes                  = var.vm_workloads.dr.recovery_point_hours * 60
  application_consistent_snapshot_frequency_in_minutes = var.vm_workloads.dr.app_consistent_minutes
}

resource "azurerm_site_recovery_fabric" "asr" {
  for_each            = local.vm_asr ? { src = var.location, dst = local.vm_dr_loc } : {}
  name                = "asr-a2a-default-${each.value}"
  resource_group_name = azurerm_resource_group.vm_dr[0].name
  recovery_vault_name = azurerm_recovery_services_vault.asr[0].name
  location            = each.value
}

resource "azurerm_site_recovery_protection_container" "asr" {
  for_each             = azurerm_site_recovery_fabric.asr
  name                 = "${each.value.name}-container"
  resource_group_name  = azurerm_resource_group.vm_dr[0].name
  recovery_vault_name  = azurerm_recovery_services_vault.asr[0].name
  recovery_fabric_name = each.value.name
}

# Forward (source->DR) and reverse (DR->source, for re-protect after failover) mappings.
resource "azurerm_site_recovery_protection_container_mapping" "asr" {
  for_each                                  = local.vm_asr ? { src-to-dr = ["src", "dst"], dr-to-src = ["dst", "src"] } : {}
  name                                      = each.key
  resource_group_name                       = azurerm_resource_group.vm_dr[0].name
  recovery_vault_name                       = azurerm_recovery_services_vault.asr[0].name
  recovery_fabric_name                      = azurerm_site_recovery_fabric.asr[each.value[0]].name
  recovery_replication_policy_id            = azurerm_site_recovery_replication_policy.asr[0].id
  recovery_source_protection_container_name = azurerm_site_recovery_protection_container.asr[each.value[0]].name
  recovery_target_protection_container_id   = azurerm_site_recovery_protection_container.asr[each.value[1]].id
  automatic_update {
    enabled = true
  }
}

# The ASR cache lives in the source region. The Mobility agent uploads over the Storage.<region> service tag, so it
# needs shared-key access and a reachable endpoint; a documented decision point (docs/vm-workloads.md).
resource "azurerm_storage_account" "asr_cache" {
  count                           = local.vm_asr ? 1 : 0
  name                            = "${var.name}asrcache"
  resource_group_name             = azurerm_resource_group.retail.name
  location                        = var.location
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  account_kind                    = "StorageV2"
  allow_nested_items_to_be_public = false
  min_tls_version                 = "TLS1_2"
  https_traffic_only_enabled      = true
  tags                            = local.tags
  network_rules {
    default_action             = "Deny"
    bypass                     = ["AzureServices"]
    virtual_network_subnet_ids = [for k, s in azurerm_subnet.vm : s.id if local.vm_subnets[k].region == "primary"]
  }
}
