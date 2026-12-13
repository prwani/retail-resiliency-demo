resource "azurerm_linux_web_app" "history" {
  count                                          = var.provision_web_tier ? 1 : 0
  name                                           = "${var.name}-history"
  resource_group_name                            = azurerm_resource_group.retail.name
  location                                       = var.location
  service_plan_id                                = azurerm_service_plan.web[0].id
  enabled                                        = var.enable_application_runtime && var.provision_mysql_history
  https_only                                     = true
  public_network_access_enabled                  = !local.private
  virtual_network_subnet_id                      = azurerm_subnet.retail["web"].id
  vnet_image_pull_enabled                        = local.private
  ftp_publish_basic_authentication_enabled       = false
  webdeploy_publish_basic_authentication_enabled = false
  app_settings                                   = merge(local.common_environment, local.history_environment, local.role_environment["history"], { WEBSITES_PORT = "8080" })
  tags                                           = local.tags
  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.service["history"].id]
  }
  auth_settings_v2 {
    auth_enabled           = true
    require_authentication = true
    require_https          = true
    default_provider       = "azureactivedirectory"
    unauthenticated_action = "Return401"
    excluded_paths         = ["/healthz"]
    active_directory_v2 {
      client_id            = var.api_auth_client_id
      tenant_auth_endpoint = "https://login.microsoftonline.com/${var.tenant_id}/v2.0"
      allowed_audiences    = [var.api_audience]
      allowed_applications = [azurerm_user_assigned_identity.service["web"].client_id]
      allowed_identities   = [azurerm_user_assigned_identity.service["web"].principal_id]
    }
    login { token_store_enabled = false }
  }
  logs {
    detailed_error_messages = false
    failed_request_tracing  = false
    http_logs {
      file_system {
        retention_in_days = 3
        retention_in_mb   = 25
      }
    }
  }
  site_config {
    always_on                                     = true
    minimum_tls_version                           = "1.2"
    scm_minimum_tls_version                       = "1.2"
    ftps_state                                    = "Disabled"
    http2_enabled                                 = true
    remote_debugging_enabled                      = false
    health_check_path                             = "/healthz"
    vnet_route_all_enabled                        = true
    health_check_eviction_time_in_min             = 2
    ip_restriction_default_action                 = "Deny"
    scm_ip_restriction_default_action             = "Deny"
    app_command_line                              = "python -m retail.service history"
    container_registry_use_managed_identity       = var.provision_application_containers
    container_registry_managed_identity_client_id = var.provision_application_containers ? azurerm_user_assigned_identity.service["history"].client_id : null
    application_stack {
      python_version      = var.provision_application_containers ? null : "3.12"
      docker_image_name   = var.provision_application_containers ? "retail-history@${lookup(var.image_digests, "history", "")}" : null
      docker_registry_url = var.provision_application_containers ? "https://${azurerm_container_registry.retail.login_server}" : null
    }
    dynamic "ip_restriction" {
      for_each = local.private ? {} : local.web_access_rules
      content {
        name       = ip_restriction.key
        ip_address = ip_restriction.value.cidr
        action     = "Allow"
        priority   = ip_restriction.value.priority
      }
    }
    dynamic "scm_ip_restriction" {
      for_each = local.private ? [] : var.allowed_public_cidrs
      content {
        name       = "approved-${replace(scm_ip_restriction.value, "/", "-")}"
        ip_address = scm_ip_restriction.value
        action     = "Allow"
        priority   = 100 + index(sort(tolist(var.allowed_public_cidrs)), scm_ip_restriction.value)
      }
    }
  }
}
