resource "azurerm_user_assigned_identity" "aks" {
  for_each            = toset(["controlplane", "kubelet"])
  name                = "${var.name}-aks-${each.key}"
  resource_group_name = azurerm_resource_group.retail.name
  location            = var.location
  tags                = local.tags
}

resource "azurerm_role_assignment" "aks_network" {
  scope                = azurerm_virtual_network.retail.id
  role_definition_name = "Network Contributor"
  principal_id         = azurerm_user_assigned_identity.aks["controlplane"].principal_id
}

resource "azurerm_role_assignment" "aks_kubelet_operator" {
  scope                = azurerm_user_assigned_identity.aks["kubelet"].id
  role_definition_name = "Managed Identity Operator"
  principal_id         = azurerm_user_assigned_identity.aks["controlplane"].principal_id
}

resource "azurerm_kubernetes_cluster" "retail" {
  lifecycle {
    # Preserve Defender configured by inherited governance instead of disabling it.
    ignore_changes = [microsoft_defender]
  }
  name                                = "${var.name}-aks"
  resource_group_name                 = azurerm_resource_group.retail.name
  location                            = var.location
  dns_prefix                          = "${var.name}-aks"
  sku_tier                            = "Free"
  private_cluster_enabled             = local.private
  private_cluster_public_fqdn_enabled = false
  private_dns_zone_id                 = local.private ? "System" : null
  local_account_disabled              = true
  role_based_access_control_enabled   = true
  oidc_issuer_enabled                 = true
  workload_identity_enabled           = true
  automatic_upgrade_channel           = "patch"
  node_os_upgrade_channel             = "NodeImage"
  tags                                = local.tags
  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.aks["controlplane"].id]
  }
  kubelet_identity {
    client_id                 = azurerm_user_assigned_identity.aks["kubelet"].client_id
    object_id                 = azurerm_user_assigned_identity.aks["kubelet"].principal_id
    user_assigned_identity_id = azurerm_user_assigned_identity.aks["kubelet"].id
  }
  azure_active_directory_role_based_access_control {
    tenant_id              = var.tenant_id
    azure_rbac_enabled     = true
    admin_group_object_ids = var.aks_admin_group_object_ids
  }
  default_node_pool {
    name                         = "system"
    node_count                   = 1
    vm_size                      = "Standard_D2as_v5"
    os_disk_size_gb              = 64
    os_disk_type                 = "Managed"
    host_encryption_enabled      = true
    vnet_subnet_id               = azurerm_subnet.retail["aks"].id
    only_critical_addons_enabled = false
    max_pods                     = 50
    upgrade_settings { max_surge = "1" }
  }
  dynamic "api_server_access_profile" {
    for_each = local.private ? [] : [true]
    content {
      authorized_ip_ranges = var.aks_api_allowed_cidrs
    }
  }
  network_profile {
    network_plugin      = "azure"
    network_plugin_mode = "overlay"
    network_policy      = "calico"
    pod_cidr            = "10.244.0.0/16"
    service_cidr        = "10.250.0.0/16"
    dns_service_ip      = "10.250.0.10"
    load_balancer_sku   = "standard"
    outbound_type       = local.private ? "loadBalancer" : "userAssignedNATGateway"
  }
  oms_agent {
    log_analytics_workspace_id      = azurerm_log_analytics_workspace.retail.id
    msi_auth_for_monitoring_enabled = true
  }
  depends_on = [azurerm_role_assignment.aks_network, azurerm_role_assignment.aks_kubelet_operator, azurerm_subnet_nat_gateway_association.egress]
}

resource "azurerm_federated_identity_credential" "orders" {
  name                      = "aks-retail-orders"
  user_assigned_identity_id = azurerm_user_assigned_identity.service["orders"].id
  audience                  = ["api://AzureADTokenExchange"]
  issuer                    = azurerm_kubernetes_cluster.retail.oidc_issuer_url
  subject                   = "system:serviceaccount:retail:orders"
}

resource "azurerm_role_assignment" "aks_pull" {
  scope                = azurerm_container_registry.retail.id
  role_definition_name = "AcrPull"
  principal_id         = azurerm_user_assigned_identity.aks["kubelet"].principal_id
}

resource "azurerm_role_assignment" "runtime_pull" {
  for_each             = toset(["web", "history", "profile", "payment"])
  scope                = azurerm_container_registry.retail.id
  role_definition_name = "AcrPull"
  principal_id         = azurerm_user_assigned_identity.service[each.key].principal_id
}

resource "azurerm_service_plan" "web" {
  count               = var.provision_web_tier ? 1 : 0
  name                = "${var.name}-web-plan"
  resource_group_name = azurerm_resource_group.retail.name
  location            = var.location
  os_type             = "Linux"
  sku_name            = var.web_plan_sku
  tags                = local.tags
}

resource "azurerm_linux_web_app" "retail" {
  count                                          = var.provision_web_tier ? 1 : 0
  name                                           = "${var.name}-web"
  resource_group_name                            = azurerm_resource_group.retail.name
  location                                       = var.location
  service_plan_id                                = azurerm_service_plan.web[0].id
  https_only                                     = true
  enabled                                        = var.enable_application_runtime
  public_network_access_enabled                  = !local.private
  virtual_network_subnet_id                      = azurerm_subnet.retail["web"].id
  vnet_image_pull_enabled                        = local.private
  key_vault_reference_identity_id                = azurerm_user_assigned_identity.service["web"].id
  ftp_publish_basic_authentication_enabled       = false
  webdeploy_publish_basic_authentication_enabled = false
  app_settings                                   = merge(local.common_environment, local.redis_environment, local.web_environment, local.web_local_auth_environment, local.role_environment["web"], { WEBSITES_PORT = "8080" })
  tags                                           = local.tags
  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.service["web"].id]
  }
  dynamic "auth_settings_v2" {
    for_each = local.local_customer_auth ? [] : [1]
    content {
      auth_enabled             = true
      require_authentication   = true
      require_https            = true
      default_provider         = "azureactivedirectory"
      unauthenticated_action   = "RedirectToLoginPage"
      excluded_paths           = ["/healthz"]
      forward_proxy_convention = "Standard"
      active_directory_v2 {
        client_id                  = var.customer_jwt_audience
        tenant_auth_endpoint       = local.customer_issuer
        client_secret_setting_name = "RETAIL_CUSTOMER_AUTH_CLIENT_SECRET"
        allowed_audiences          = [var.customer_jwt_audience]
        login_parameters           = { scope = "openid profile offline_access" }
      }
      login {
        token_store_enabled = true
        allowed_external_redirect_urls = compact([
          "https://${azurerm_cdn_frontdoor_endpoint.retail.host_name}",
          var.custom_domain == null ? "" : "https://${var.custom_domain.host_name}.${var.custom_domain.zone_name}"
        ])
      }
    }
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
    vnet_route_all_enabled                        = true
    health_check_path                             = "/healthz"
    health_check_eviction_time_in_min             = 2
    ip_restriction_default_action                 = "Deny"
    scm_ip_restriction_default_action             = "Deny"
    app_command_line                              = "python -m retail.service web"
    container_registry_use_managed_identity       = var.provision_application_containers
    container_registry_managed_identity_client_id = var.provision_application_containers ? azurerm_user_assigned_identity.service["web"].client_id : null
    application_stack {
      python_version      = var.provision_application_containers ? null : "3.12"
      docker_image_name   = var.provision_application_containers ? "retail-web@${lookup(var.image_digests, "web", "")}" : null
      docker_registry_url = var.provision_application_containers ? "https://${azurerm_container_registry.retail.login_server}" : null
    }
    ip_restriction {
      name        = "front-door-only"
      priority    = 100
      action      = "Allow"
      service_tag = "AzureFrontDoor.Backend"
      headers {
        x_azure_fdid = [azurerm_cdn_frontdoor_profile.retail.resource_guid]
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

resource "azurerm_container_app_environment" "retail" {
  name                           = "${var.name}-aca"
  resource_group_name            = azurerm_resource_group.retail.name
  location                       = var.location
  infrastructure_subnet_id       = azurerm_subnet.retail["aca"].id
  internal_load_balancer_enabled = true
  public_network_access          = "Disabled"
  log_analytics_workspace_id     = azurerm_log_analytics_workspace.retail.id
  tags                           = local.tags
  workload_profile {
    name                  = "Consumption"
    workload_profile_type = "Consumption"
  }
}

resource "azurerm_private_dns_zone" "aca" {
  name                = azurerm_container_app_environment.retail.default_domain
  resource_group_name = azurerm_resource_group.retail.name
  tags                = local.tags
}

resource "azurerm_private_dns_zone_virtual_network_link" "aca" {
  name                  = "${var.name}-aca"
  private_dns_zone_name = azurerm_private_dns_zone.aca.name
  resource_group_name   = azurerm_resource_group.retail.name
  virtual_network_id    = azurerm_virtual_network.retail.id
  registration_enabled  = false
}

resource "azurerm_private_dns_zone_virtual_network_link" "aca_runner" {
  count                 = var.runner_virtual_network_id == null ? 0 : 1
  name                  = "aca-runner"
  private_dns_zone_name = azurerm_private_dns_zone.aca.name
  resource_group_name   = azurerm_resource_group.retail.name
  virtual_network_id    = var.runner_virtual_network_id
  registration_enabled  = false
}

resource "azurerm_private_dns_a_record" "aca" {
  name                = "*"
  zone_name           = azurerm_private_dns_zone.aca.name
  resource_group_name = azurerm_resource_group.retail.name
  ttl                 = 60
  records             = [azurerm_container_app_environment.retail.static_ip_address]
}

resource "azurerm_container_app" "service" {
  for_each                     = var.provision_application_containers && local.release_images_ready ? toset(["profile", "payment"]) : toset([])
  name                         = "${var.name}-${each.key}"
  resource_group_name          = azurerm_resource_group.retail.name
  container_app_environment_id = azurerm_container_app_environment.retail.id
  revision_mode                = "Single"
  workload_profile_name        = "Consumption"
  tags                         = local.tags
  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.service[each.key].id]
  }
  registry {
    server   = azurerm_container_registry.retail.login_server
    identity = azurerm_user_assigned_identity.service[each.key].id
  }
  ingress {
    external_enabled           = true
    allow_insecure_connections = false
    target_port                = 8080
    transport                  = "http"
    traffic_weight {
      latest_revision = true
      percentage      = 100
    }
  }
  template {
    min_replicas = var.enable_application_runtime ? 1 : 0
    max_replicas = 2
    container {
      name    = each.key
      image   = "${azurerm_container_registry.retail.login_server}/retail-${each.key}@${var.image_digests[each.key]}"
      cpu     = 0.25
      memory  = "0.5Gi"
      command = ["python", "-m", "retail.service"]
      args    = [each.key]
      dynamic "env" {
        for_each = merge(local.common_environment, each.key == "profile" ? local.profile_environment : local.payment_environment, local.role_environment[each.key], { RETAIL_ALLOWED_HOSTS = "${var.name}-${each.key}.${azurerm_container_app_environment.retail.default_domain}" })
        content {
          name  = env.key
          value = env.value
        }
      }
      liveness_probe {
        transport = "TCP"
        port      = 8080
      }
      readiness_probe {
        transport = "TCP"
        port      = 8080
      }
    }
  }
  depends_on = [azurerm_role_assignment.runtime_pull, terraform_data.approval_gates]
}

resource "azurerm_service_plan" "functions" {
  name                = "${var.name}-flex-plan"
  resource_group_name = azurerm_resource_group.retail.name
  location            = var.location
  os_type             = "Linux"
  sku_name            = "FC1"
  tags                = local.tags
}

resource "azurerm_function_app_flex_consumption" "fulfillment" {
  name                                           = "${var.name}-fulfillment"
  resource_group_name                            = azurerm_resource_group.retail.name
  location                                       = var.location
  service_plan_id                                = azurerm_service_plan.functions.id
  enabled                                        = var.enable_application_runtime
  https_only                                     = true
  public_network_access_enabled                  = false
  virtual_network_subnet_id                      = azurerm_subnet.retail["functions"].id
  runtime_name                                   = "python"
  runtime_version                                = "3.12"
  instance_memory_in_mb                          = 512
  maximum_instance_count                         = 40
  storage_container_type                         = "blobContainer"
  storage_container_endpoint                     = "${azurerm_storage_account.functions.primary_blob_endpoint}${azurerm_storage_container.deployment.name}"
  storage_authentication_type                    = "UserAssignedIdentity"
  storage_user_assigned_identity_id              = azurerm_user_assigned_identity.service["fulfillment"].id
  webdeploy_publish_basic_authentication_enabled = false
  tags                                           = local.tags
  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.service["fulfillment"].id]
  }
  app_settings = merge(local.common_environment, {
    "AzureWebJobs.publish_outbox.Disabled"        = tostring(!var.enable_fulfillment)
    "AzureWebJobs.fulfill_order.Disabled"         = tostring(!var.enable_fulfillment)
    AZURE_CLIENT_ID                               = azurerm_user_assigned_identity.service["fulfillment"].client_id
    AzureWebJobsStorage__accountName              = azurerm_storage_account.functions.name
    AzureWebJobsStorage__credential               = "managedidentity"
    AzureWebJobsStorage__clientId                 = azurerm_user_assigned_identity.service["fulfillment"].client_id
    ServiceBusConnection__fullyQualifiedNamespace = "${azurerm_servicebus_namespace.retail.name}.servicebus.windows.net"
    ServiceBusConnection__credential              = "managedidentity"
    ServiceBusConnection__clientId                = azurerm_user_assigned_identity.service["fulfillment"].client_id
    SERVICE_BUS_FQDN                              = "${azurerm_servicebus_namespace.retail.name}.servicebus.windows.net"
    SERVICE_BUS_QUEUE                             = azurerm_servicebus_queue.fulfillment.name
    LOYALTY_EVENTS_QUEUE                          = var.loyalty_events_queue
    RETAIL_ORDERS_URL                             = var.catalog_order_base_url
    RETAIL_ALLOWED_HOSTS                          = "${var.name}-fulfillment.azurewebsites.net"
    APPLICATIONINSIGHTS_AUTHENTICATION_STRING     = "ClientId=${azurerm_user_assigned_identity.service["fulfillment"].client_id};Authorization=AAD"
  })
  site_config {
    minimum_tls_version                    = "1.2"
    scm_minimum_tls_version                = "1.2"
    remote_debugging_enabled               = false
    application_insights_connection_string = azurerm_application_insights.retail.connection_string
  }
  depends_on = [azurerm_role_assignment.function_blob, azurerm_role_assignment.function_table]
}
