resource "azurerm_container_registry" "retail" {
  name                          = "${var.name}acr"
  resource_group_name           = azurerm_resource_group.retail.name
  location                      = var.location
  sku                           = local.private ? "Premium" : "Basic"
  admin_enabled                 = false
  anonymous_pull_enabled        = false
  data_endpoint_enabled         = local.private
  public_network_access_enabled = !local.private
  network_rule_bypass_option    = "None"
  tags                          = local.tags
}

resource "azurerm_servicebus_namespace" "retail" {
  name                          = "${var.name}-bus"
  resource_group_name           = azurerm_resource_group.retail.name
  location                      = var.location
  sku                           = local.premium_bus ? "Premium" : "Standard"
  capacity                      = local.premium_bus ? 1 : 0
  premium_messaging_partitions  = local.premium_bus ? 1 : null
  minimum_tls_version           = "1.2"
  local_auth_enabled            = false
  public_network_access_enabled = !local.private
  tags                          = local.tags
  dynamic "network_rule_set" {
    for_each = local.premium_bus ? [true] : []
    content {
      default_action                = local.private ? "Allow" : "Deny"
      public_network_access_enabled = !local.private
      trusted_services_allowed      = false
      ip_rules                      = local.public_data_cidrs
    }
  }
}

resource "azurerm_servicebus_queue" "fulfillment" {
  name                                    = "fulfillment"
  namespace_id                            = azurerm_servicebus_namespace.retail.id
  requires_duplicate_detection            = true
  duplicate_detection_history_time_window = "PT10M"
  dead_lettering_on_message_expiration    = true
  default_message_ttl                     = "P7D"
  lock_duration                           = "PT1M"
  max_delivery_count                      = 10
}

resource "azurerm_role_assignment" "fulfillment_bus" {
  for_each             = toset(["Azure Service Bus Data Sender", "Azure Service Bus Data Receiver"])
  scope                = azurerm_servicebus_queue.fulfillment.id
  role_definition_name = each.value
  principal_id         = azurerm_user_assigned_identity.service["fulfillment"].principal_id
}

resource "azurerm_storage_account" "functions" {
  name                            = "${var.name}func"
  resource_group_name             = azurerm_resource_group.retail.name
  location                        = var.location
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  account_kind                    = "StorageV2"
  min_tls_version                 = "TLS1_2"
  shared_access_key_enabled       = false
  local_user_enabled              = false
  default_to_oauth_authentication = true
  allow_nested_items_to_be_public = false
  public_network_access_enabled   = !local.private
  tags                            = local.tags
  network_rules {
    default_action             = "Deny"
    bypass                     = ["None"]
    ip_rules                   = local.private ? [] : local.storage_ip_rules
    virtual_network_subnet_ids = local.private ? [] : [azurerm_subnet.retail["functions"].id]
    dynamic "private_link_access" {
      for_each = local.private ? [true] : []
      content {
        endpoint_resource_id = "/subscriptions/${var.subscription_id}/providers/Microsoft.Security/datascanners/storageDataScanner"
        endpoint_tenant_id   = var.tenant_id
      }
    }
  }
  blob_properties {
    delete_retention_policy { days = 7 }
    container_delete_retention_policy { days = 7 }
  }
}

resource "azurerm_storage_container" "deployment" {
  name                  = "function-releases"
  storage_account_id    = azurerm_storage_account.functions.id
  container_access_type = "private"
}

resource "azurerm_role_assignment" "function_blob" {
  scope                = azurerm_storage_account.functions.id
  role_definition_name = "Storage Blob Data Owner"
  principal_id         = azurerm_user_assigned_identity.service["fulfillment"].principal_id
}

resource "azurerm_role_assignment" "function_table" {
  scope                = azurerm_storage_account.functions.id
  role_definition_name = "Storage Table Data Contributor"
  principal_id         = azurerm_user_assigned_identity.service["fulfillment"].principal_id
}

resource "azurerm_role_assignment" "telemetry" {
  for_each             = local.roles
  scope                = azurerm_application_insights.retail.id
  role_definition_name = "Monitoring Metrics Publisher"
  principal_id         = azurerm_user_assigned_identity.service[each.key].principal_id
}
