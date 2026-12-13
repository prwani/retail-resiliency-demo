locals {
  local_customer_auth = var.customer_auth_mode == "local"
  web_local_auth_environment = local.local_customer_auth ? {
    RETAIL_AUTH_MODE      = "local"
    RETAIL_SESSION_SECRET = "@Microsoft.KeyVault(VaultName=${azurerm_key_vault.retail.name};SecretName=${var.customer_session_secret_name})"
  } : {}
  external_id_customers = var.customer_external_id_tenant_id != null
  customer_issuer       = local.external_id_customers ? "https://${var.customer_external_id_tenant_id}.ciamlogin.com/${var.customer_external_id_tenant_id}/v2.0" : "https://login.microsoftonline.com/${var.tenant_id}/v2.0"
  customer_identity_environment = local.external_id_customers ? {
    RETAIL_CUSTOMER_ISSUER   = local.customer_issuer
    RETAIL_CUSTOMER_JWKS_URI = "https://${var.customer_external_id_tenant_id}.ciamlogin.com/${var.customer_external_id_tenant_id}/discovery/v2.0/keys"
  } : {}
  common_environment = merge(local.customer_identity_environment, {
    RETAIL_ENV                            = "azure"
    PORT                                  = "8080"
    AZURE_TENANT_ID                       = var.tenant_id
    RETAIL_API_AUDIENCE                   = var.api_audience
    RETAIL_TOKEN_ISSUER                   = "https://login.microsoftonline.com/${var.tenant_id}/v2.0"
    RETAIL_CUSTOMER_AUDIENCE              = var.customer_jwt_audience
    RETAIL_API_SCOPE                      = coalesce(var.api_scope, "${var.api_audience}/.default")
    RETAIL_CALLER_WEB_OIDS                = azurerm_user_assigned_identity.service["web"].principal_id
    RETAIL_CALLER_ORDERS_OIDS             = azurerm_user_assigned_identity.service["orders"].principal_id
    RETAIL_CALLER_WORKER_OIDS             = azurerm_user_assigned_identity.service["fulfillment"].principal_id
    RETAIL_SIMULATIONS                    = "0"
    PYTHONDONTWRITEBYTECODE               = "1"
    RETAIL_NETWORK_MODE                   = var.network_mode
    RETAIL_INTERNAL_CA_CERT               = var.internal_ca_certificate
    APPLICATIONINSIGHTS_CONNECTION_STRING = azurerm_application_insights.retail.connection_string
  })
  sql_environment = {
    SQL_SERVER   = azurerm_mssql_server.orders.fully_qualified_domain_name
    SQL_DATABASE = azurerm_mssql_database.orders.name
  }
  profile_environment = {
    POSTGRES_HOST          = azurerm_postgresql_flexible_server.profiles.fqdn
    POSTGRES_DATABASE      = azurerm_postgresql_flexible_server_database.profiles.name
    POSTGRES_USER          = azurerm_user_assigned_identity.service["profile"].name
    POSTGRES_SSLMODE       = "verify-full"
    POSTGRES_SSL_ROOT_CERT = "/etc/ssl/certs/ca-certificates.crt"
  }
  payment_environment = merge(local.sql_environment, {
    KEY_VAULT_URI = azurerm_key_vault.retail.vault_uri
  })
  redis_environment = {
    REDIS_HOST = azurerm_managed_redis.cart.hostname
    REDIS_PORT = tostring(azurerm_managed_redis.cart.default_database[0].port)
    REDIS_SSL  = "true"
  }
  history_environment = {
    MYSQL_HOST                = var.provision_mysql_history ? azurerm_mysql_flexible_server.history[0].fqdn : ""
    MYSQL_DATABASE            = var.provision_mysql_history ? azurerm_mysql_flexible_database.history[0].name : ""
    MYSQL_USER                = azurerm_user_assigned_identity.service["history"].name
    MYSQL_SSL_VERIFY_IDENTITY = "true"
    RETAIL_ALLOWED_HOSTS      = "${var.name}-history.azurewebsites.net"
  }
  orders_environment = merge(local.common_environment, local.sql_environment, local.role_environment["orders"], {
    AZURE_CLIENT_ID      = azurerm_user_assigned_identity.service["orders"].client_id
    COSMOS_ENDPOINT      = azurerm_cosmosdb_account.catalog.endpoint
    COSMOS_DATABASE      = azurerm_cosmosdb_sql_database.catalog.name
    COSMOS_CONTAINER     = azurerm_cosmosdb_sql_container.catalog.name
    RETAIL_PAYMENT_URL   = "https://${var.name}-payment.${azurerm_container_app_environment.retail.default_domain}"
    RETAIL_ALLOWED_HOSTS = split("/", trimprefix(var.catalog_order_base_url, "https://"))[0]
  })
  web_environment = {
    RETAIL_ORDERS_URL                  = var.catalog_order_base_url
    RETAIL_PROFILE_URL                 = "https://${var.name}-profile.${azurerm_container_app_environment.retail.default_domain}"
    RETAIL_HISTORY_URL                 = "https://${var.name}-history.azurewebsites.net"
    RETAIL_ALLOWED_HOSTS               = join(",", compact(["${var.name}-web.azurewebsites.net", azurerm_cdn_frontdoor_endpoint.retail.host_name, var.custom_domain == null ? "" : "${var.custom_domain.host_name}.${var.custom_domain.zone_name}"]))
    RETAIL_PUBLIC_ORIGINS              = join(",", compact(["https://${azurerm_cdn_frontdoor_endpoint.retail.host_name}", var.custom_domain == null ? "" : "https://${var.custom_domain.host_name}.${var.custom_domain.zone_name}"]))
    AZURE_CLIENT_OBJECT_ID             = azurerm_user_assigned_identity.service["web"].principal_id
    RETAIL_SUPPORT_ENABLED             = tostring(var.support_enabled)
    FOUNDRY_PROJECT_ENDPOINT           = try(var.foundry.project_endpoint, "")
    FOUNDRY_AGENT_NAME                 = try(var.foundry.agent_name, "")
    FOUNDRY_AGENT_VERSION              = try(var.foundry.agent_version, "")
    FOUNDRY_MODEL_DEPLOYMENT           = try(var.foundry.model_deployment, "")
    FOUNDRY_HARNESS                    = "microsoft_copilot_preview"
    RETAIL_CUSTOMER_AUTH_CLIENT_SECRET = "@Microsoft.KeyVault(VaultName=${azurerm_key_vault.retail.name};SecretName=${var.customer_oidc_secret_name})"
  }
  role_environment = {
    for role in local.roles : role => {
      AZURE_CLIENT_ID                           = azurerm_user_assigned_identity.service[role].client_id
      APPLICATIONINSIGHTS_AUTHENTICATION_STRING = "ClientId=${azurerm_user_assigned_identity.service[role].client_id};Authorization=AAD"
    }
  }
}

resource "azurerm_role_assignment" "foundry" {
  count                = var.support_enabled && !local.private && var.foundry != null ? 1 : 0
  scope                = var.foundry.project_resource_id
  role_definition_name = "Azure AI User"
  principal_id         = azurerm_user_assigned_identity.service["web"].principal_id
}
