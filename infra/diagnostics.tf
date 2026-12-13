resource "azurerm_mssql_server_extended_auditing_policy" "orders" {
  server_id              = azurerm_mssql_server.orders.id
  enabled                = true
  log_monitoring_enabled = true
}

resource "azurerm_monitor_diagnostic_setting" "sql" {
  name                       = "sql-audit"
  target_resource_id         = azurerm_mssql_database.orders.id
  log_analytics_workspace_id = azurerm_log_analytics_workspace.retail.id
  enabled_log { category = "SQLSecurityAuditEvents" }
  depends_on = [azurerm_mssql_server_extended_auditing_policy.orders]
}

resource "azurerm_monitor_diagnostic_setting" "vault" {
  name                       = "vault-audit"
  target_resource_id         = azurerm_key_vault.retail.id
  log_analytics_workspace_id = azurerm_log_analytics_workspace.retail.id
  enabled_log { category = "AuditEvent" }
}

resource "azurerm_monitor_diagnostic_setting" "blob" {
  name                           = "blob-audit"
  target_resource_id             = "${azurerm_storage_account.functions.id}/blobServices/default"
  log_analytics_workspace_id     = azurerm_log_analytics_workspace.retail.id
  log_analytics_destination_type = "Dedicated"
  enabled_log { category = "StorageRead" }
  enabled_log { category = "StorageWrite" }
  enabled_log { category = "StorageDelete" }
}
