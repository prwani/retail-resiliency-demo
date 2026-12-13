resource "azurerm_mssql_server" "orders" {
  name                                     = "${var.name}-sql"
  resource_group_name                      = azurerm_resource_group.retail.name
  location                                 = var.location
  version                                  = "12.0"
  minimum_tls_version                      = "1.2"
  public_network_access_enabled            = !local.private
  express_vulnerability_assessment_enabled = local.private
  tags                                     = local.tags
  azuread_administrator {
    login_username              = var.database_admin_name
    object_id                   = var.database_admin_object_id
    tenant_id                   = var.tenant_id
    azuread_authentication_only = true
  }
}

resource "azurerm_mssql_database" "orders" {
  name                 = "orders"
  server_id            = azurerm_mssql_server.orders.id
  sku_name             = "S0"
  max_size_gb          = var.sql_max_size_gb
  storage_account_type = "Local"
  tags                 = local.tags
  short_term_retention_policy { retention_days = 7 }
}

resource "azurerm_mssql_firewall_rule" "approved" {
  for_each         = local.private ? {} : local.cidrs
  name             = "approved-${each.key}"
  server_id        = azurerm_mssql_server.orders.id
  start_ip_address = each.value.start
  end_ip_address   = each.value.end
}

resource "azurerm_cosmosdb_account" "catalog" {
  name                                  = "${var.name}-catalog"
  resource_group_name                   = azurerm_resource_group.retail.name
  location                              = var.location
  offer_type                            = "Standard"
  kind                                  = "GlobalDocumentDB"
  public_network_access_enabled         = !local.private
  local_authentication_enabled          = false
  access_key_metadata_writes_enabled    = false
  ip_range_filter                       = local.public_data_cidrs
  network_acl_bypass_for_azure_services = false
  tags                                  = local.tags
  automatic_failover_enabled            = var.dr_cosmos_secondary_location != ""
  consistency_policy { consistency_level = "Session" }
  geo_location {
    location          = var.location
    failover_priority = 0
  }
  dynamic "geo_location" {
    for_each = var.dr_cosmos_secondary_location != "" ? [var.dr_cosmos_secondary_location] : []
    content {
      location          = geo_location.value
      failover_priority = 1
    }
  }
  backup {
    type = "Continuous"
    tier = "Continuous7Days"
  }
}

resource "azurerm_cosmosdb_sql_database" "catalog" {
  name                = "retail"
  resource_group_name = azurerm_resource_group.retail.name
  account_name        = azurerm_cosmosdb_account.catalog.name
  throughput          = 400
}

resource "azurerm_cosmosdb_sql_container" "catalog" {
  name                  = "products"
  resource_group_name   = azurerm_resource_group.retail.name
  account_name          = azurerm_cosmosdb_account.catalog.name
  database_name         = azurerm_cosmosdb_sql_database.catalog.name
  partition_key_paths   = ["/category"]
  partition_key_version = 2
}

resource "azurerm_cosmosdb_sql_role_assignment" "orders" {
  resource_group_name = azurerm_resource_group.retail.name
  account_name        = azurerm_cosmosdb_account.catalog.name
  role_definition_id  = "${azurerm_cosmosdb_account.catalog.id}/sqlRoleDefinitions/00000000-0000-0000-0000-000000000001"
  principal_id        = azurerm_user_assigned_identity.service["orders"].principal_id
  scope               = "${azurerm_cosmosdb_account.catalog.id}/dbs/${azurerm_cosmosdb_sql_database.catalog.name}/colls/${azurerm_cosmosdb_sql_container.catalog.name}"
}

resource "azurerm_postgresql_flexible_server" "profiles" {
  name                          = "${var.name}-profiles"
  resource_group_name           = azurerm_resource_group.retail.name
  location                      = var.location
  version                       = "16"
  sku_name                      = "B_Standard_B1ms"
  storage_mb                    = var.postgres_storage_gb * 1024
  backup_retention_days         = 7
  public_network_access_enabled = !local.private
  delegated_subnet_id           = local.private ? azurerm_subnet.retail["postgres"].id : null
  private_dns_zone_id           = local.private ? azurerm_private_dns_zone.retail["postgres"].id : null
  tags                          = local.tags
  authentication {
    active_directory_auth_enabled = true
    password_auth_enabled         = false
    tenant_id                     = var.tenant_id
  }
  lifecycle {
    # Retain the zone Azure assigned; this lab does not request a zone migration.
    ignore_changes = [zone]
  }
  depends_on = [azurerm_private_dns_zone_virtual_network_link.retail]
}

resource "azurerm_postgresql_flexible_server_active_directory_administrator" "profiles" {
  server_name         = azurerm_postgresql_flexible_server.profiles.name
  resource_group_name = azurerm_resource_group.retail.name
  tenant_id           = var.tenant_id
  object_id           = var.database_admin_object_id
  principal_name      = var.database_admin_name
  principal_type      = "Group"
}

resource "azurerm_postgresql_flexible_server_database" "profiles" {
  name      = "profiles"
  server_id = azurerm_postgresql_flexible_server.profiles.id
  charset   = "UTF8"
  collation = "en_US.utf8"
}

resource "azurerm_postgresql_flexible_server_configuration" "tls" {
  name      = "require_secure_transport"
  server_id = azurerm_postgresql_flexible_server.profiles.id
  value     = "ON"
}

resource "azurerm_postgresql_flexible_server_firewall_rule" "approved" {
  for_each         = local.private ? {} : local.cidrs
  name             = "approved-${each.key}"
  server_id        = azurerm_postgresql_flexible_server.profiles.id
  start_ip_address = each.value.start
  end_ip_address   = each.value.end
}

ephemeral "random_password" "mysql_bootstrap" {
  count            = var.provision_mysql_history ? 1 : 0
  length           = 32
  special          = true
  override_special = "!#$%&*()-_=+[]{}?"
}

resource "azurerm_mysql_flexible_server" "history" {
  count                             = var.provision_mysql_history ? 1 : 0
  name                              = "${var.name}-history"
  resource_group_name               = azurerm_resource_group.retail.name
  location                          = var.location
  version                           = "8.4"
  sku_name                          = "B_Standard_B1ms"
  administrator_login               = "bootstrapadmin"
  administrator_password_wo         = ephemeral.random_password.mysql_bootstrap[0].result
  administrator_password_wo_version = 1
  backup_retention_days             = 7
  public_network_access             = local.private ? "Disabled" : "Enabled"
  delegated_subnet_id               = local.private ? azurerm_subnet.retail["mysql"].id : null
  private_dns_zone_id               = local.private ? azurerm_private_dns_zone.retail["mysql"].id : null
  tags                              = local.tags
  identity {
    type         = "UserAssigned"
    identity_ids = [var.mysql_directory_identity_id]
  }
  storage {
    size_gb           = var.mysql_storage_gb
    auto_grow_enabled = true
  }
  depends_on = [azurerm_private_dns_zone_virtual_network_link.retail]
}

resource "azurerm_mysql_flexible_server_active_directory_administrator" "history" {
  count       = var.provision_mysql_history ? 1 : 0
  server_id   = azurerm_mysql_flexible_server.history[0].id
  identity_id = var.mysql_directory_identity_id
  login       = var.database_admin_name
  object_id   = var.database_admin_object_id
  tenant_id   = var.tenant_id
}

resource "azurerm_mysql_flexible_database" "history" {
  count               = var.provision_mysql_history ? 1 : 0
  name                = "history"
  resource_group_name = azurerm_resource_group.retail.name
  server_name         = azurerm_mysql_flexible_server.history[0].name
  charset             = "utf8mb4"
  collation           = "utf8mb4_unicode_ci"
}

resource "azurerm_mysql_flexible_server_configuration" "tls" {
  for_each            = var.provision_mysql_history ? { require_secure_transport = "ON", tls_version = "TLSv1.2", aad_auth_only = "ON" } : {}
  name                = each.key
  resource_group_name = azurerm_resource_group.retail.name
  server_name         = azurerm_mysql_flexible_server.history[0].name
  value               = each.value
  depends_on          = [azurerm_mysql_flexible_server_active_directory_administrator.history]
}

resource "azurerm_mysql_flexible_server_firewall_rule" "approved" {
  for_each            = local.private || !var.provision_mysql_history ? {} : local.cidrs
  name                = "approved-${each.key}"
  resource_group_name = azurerm_resource_group.retail.name
  server_name         = azurerm_mysql_flexible_server.history[0].name
  start_ip_address    = each.value.start
  end_ip_address      = each.value.end
}

resource "azurerm_managed_redis" "cart" {
  name                      = "${var.name}-cart"
  resource_group_name       = azurerm_resource_group.retail.name
  location                  = var.location
  sku_name                  = "Balanced_B1"
  high_availability_enabled = false
  public_network_access     = "Disabled"
  tags                      = local.tags
  default_database {
    access_keys_authentication_enabled = false
    client_protocol                    = "Encrypted"
    clustering_policy                  = "NoCluster"
    eviction_policy                    = "AllKeysLRU"
  }
}

resource "azurerm_managed_redis_access_policy_assignment" "web" {
  managed_redis_id = azurerm_managed_redis.cart.id
  object_id        = azurerm_user_assigned_identity.service["web"].principal_id
}

resource "azurerm_key_vault" "retail" {
  name                          = "${var.name}-vault"
  resource_group_name           = azurerm_resource_group.retail.name
  location                      = var.location
  tenant_id                     = var.tenant_id
  sku_name                      = "standard"
  rbac_authorization_enabled    = true
  purge_protection_enabled      = true
  soft_delete_retention_days    = 90
  public_network_access_enabled = !local.private
  tags                          = local.tags
  network_acls {
    bypass         = "None"
    default_action = "Deny"
    ip_rules       = local.public_data_cidrs
  }
}

resource "azurerm_role_assignment" "payment_secrets" {
  count                = var.configure_secret_bindings ? 1 : 0
  scope                = "${azurerm_key_vault.retail.id}/secrets/mock-merchant-signing-key"
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.service["payment"].principal_id
}

resource "azurerm_role_assignment" "customer_session_secret" {
  count                = var.configure_secret_bindings && local.local_customer_auth ? 1 : 0
  scope                = "${azurerm_key_vault.retail.id}/secrets/${var.customer_session_secret_name}"
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.service["web"].principal_id
}

resource "azurerm_role_assignment" "customer_oidc_secret" {
  count                = var.configure_secret_bindings ? 1 : 0
  scope                = "${azurerm_key_vault.retail.id}/secrets/${var.customer_oidc_secret_name}"
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.service["web"].principal_id
}
