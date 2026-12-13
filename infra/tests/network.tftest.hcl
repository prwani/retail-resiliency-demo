mock_provider "azurerm" {
  mock_resource "azurerm_public_ip" {
    override_during = plan
    defaults = {
      id         = "/subscriptions/00000000-0000-4000-8000-000000000001/resourceGroups/mock/providers/Microsoft.Network/publicIPAddresses/egress"
      ip_address = "203.0.113.42"
    }
  }
  mock_resource "azurerm_user_assigned_identity" {
    override_during = plan
    defaults = {
      id           = "/subscriptions/00000000-0000-4000-8000-000000000001/resourceGroups/mock/providers/Microsoft.ManagedIdentity/userAssignedIdentities/mock"
      principal_id = "11111111-1111-4111-8111-111111111111"
      client_id    = "22222222-2222-4222-8222-222222222222"
      tenant_id    = "33333333-3333-4333-8333-333333333333"
    }
  }
  mock_resource "azurerm_container_app_environment" {
    defaults = {
      default_domain    = "mock.swedencentral.azurecontainerapps.io"
      static_ip_address = "10.40.4.10"
    }
  }
  mock_resource "azurerm_kubernetes_cluster" {
    defaults = {
      oidc_issuer_url = "https://swedencentral.oic.prod-aks.azure.com/tenant/issuer/"
      kubelet_identity = [{
        client_id                 = "00000000-0000-4000-8000-000000000004"
        object_id                 = "00000000-0000-4000-8000-000000000005"
        user_assigned_identity_id = "/subscriptions/00000000-0000-4000-8000-000000000001/resourceGroups/mock/providers/Microsoft.ManagedIdentity/userAssignedIdentities/kubelet"
      }]
    }
  }
}

variables {
  subscription_id             = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
  tenant_id                   = "00000000-0000-4000-8000-000000000002"
  name                        = "retailtest01"
  database_admin_object_id    = "00000000-0000-4000-8000-000000000003"
  database_admin_name         = "retail-database-admins"
  aks_admin_group_object_ids  = ["00000000-0000-4000-8000-000000000003"]
  mysql_directory_identity_id = "/subscriptions/00000000-0000-4000-8000-000000000001/resourceGroups/existing/providers/Microsoft.ManagedIdentity/userAssignedIdentities/mysql-directory"
  api_audience                = "api://retail-internal"
  api_auth_client_id          = "00000000-0000-4000-8000-000000000006"
  customer_jwt_audience       = "00000000-0000-4000-8000-000000000007"
  catalog_order_base_url      = "https://orders.retail.internal"
}

run "approved_web_capacity_fallback" {
  command = plan
  variables {
    web_plan_sku = "S1"
  }
  assert {
    condition     = azurerm_service_plan.web[0].sku_name == "S1" && !azurerm_linux_web_app.retail[0].enabled && !azurerm_linux_web_app.history[0].enabled
    error_message = "Capacity fallback must select the requested shared plan without activating either application."
  }
  assert {
    condition     = !azurerm_cdn_frontdoor_origin.web[0].enabled && length(azurerm_cdn_frontdoor_route.web) == 0
    error_message = "Infrastructure-only provisioning must defer the route: Front Door rejects routes without an enabled origin."
  }
}

run "reject_unreviewed_web_sku" {
  command = plan
  variables {
    web_plan_sku = "P3v3"
  }
  expect_failures = [var.web_plan_sku]
}

run "defer_unavailable_web_tier" {
  command = plan
  variables {
    provision_web_tier = false
  }
  assert {
    condition     = length(azurerm_service_plan.web) == 0 && length(azurerm_linux_web_app.retail) == 0 && length(azurerm_linux_web_app.history) == 0 && length(azurerm_cdn_frontdoor_origin.web) == 0 && length(azurerm_cdn_frontdoor_route.web) == 0
    error_message = "Deferred App Service must not block on plan/apps/Front Door origin creation."
  }
  assert {
    condition     = length(azurerm_private_endpoint.retail) == 9 && !contains(keys(azurerm_private_endpoint.retail), "web") && !contains(keys(azurerm_private_endpoint.retail), "history") && !azurerm_mssql_server.orders.public_network_access_enabled
    error_message = "Available private backends must retain nine endpoints, including private Functions/SCM publication, with no public database fallback."
  }
}

run "private_retail" {
  command = plan
  assert {
    condition     = azurerm_mssql_server.orders.express_vulnerability_assessment_enabled && length(azurerm_storage_account.functions.network_rules[0].private_link_access) == 1 && one(azurerm_storage_account.functions.network_rules[0].private_link_access).endpoint_resource_id == "/subscriptions/${var.subscription_id}/providers/Microsoft.Security/datascanners/storageDataScanner" && one(azurerm_storage_account.functions.network_rules[0].private_link_access).endpoint_tenant_id == var.tenant_id
    error_message = "Private releases must retain the existing SQL assessment and tenant-bound Defender scanner access."
  }
  assert {
    condition     = length(azurerm_private_endpoint.retail) == 11 && length(azurerm_private_dns_zone.retail) == 11
    error_message = "Private mode needs eleven explicit PEs; AKS owns the twelfth. Functions/SCM and history reuse the web zone."
  }
  assert {
    condition     = !azurerm_mssql_server.orders.public_network_access_enabled && !azurerm_cosmosdb_account.catalog.public_network_access_enabled && !azurerm_storage_account.functions.public_network_access_enabled && !azurerm_key_vault.retail.public_network_access_enabled
    error_message = "Private data endpoints must not expose public network access."
  }
  assert {
    condition     = azurerm_kubernetes_cluster.retail.private_cluster_enabled && azurerm_container_app_environment.retail.internal_load_balancer_enabled
    error_message = "Private cluster and internal ACA environment are required."
  }
  assert {
    condition     = azurerm_servicebus_namespace.retail.sku == "Premium" && azurerm_container_registry.retail.sku == "Premium"
    error_message = "Private Link requires Premium Service Bus and ACR."
  }
  assert {
    condition     = azurerm_servicebus_namespace.retail.network_rule_set[0].default_action == "Allow" && !azurerm_servicebus_namespace.retail.network_rule_set[0].public_network_access_enabled && !azurerm_servicebus_namespace.retail.network_rule_set[0].trusted_services_allowed
    error_message = "Empty private Bus ACLs require Allow, but public access and trusted-service bypass must remain disabled."
  }
  assert {
    condition     = !azurerm_postgresql_flexible_server.profiles.public_network_access_enabled && azurerm_mysql_flexible_server.history[0].public_network_access == "Disabled" && !contains(keys(azurerm_private_endpoint.retail), "postgres") && !contains(keys(azurerm_private_endpoint.retail), "mysql")
    error_message = "Private Flexible databases must disable public access and must not receive duplicate private endpoints."
  }
  assert {
    condition     = !azurerm_function_app_flex_consumption.fulfillment.enabled && !azurerm_linux_web_app.retail[0].enabled && length(azurerm_container_app.service) == 0
    error_message = "Infrastructure preparation must not start an application release."
  }
  assert {
    condition     = azurerm_linux_web_app.retail[0].auth_settings_v2[0].auth_enabled && azurerm_linux_web_app.retail[0].auth_settings_v2[0].require_authentication && azurerm_linux_web_app.retail[0].auth_settings_v2[0].login[0].token_store_enabled && azurerm_linux_web_app.history[0].auth_settings_v2[0].unauthenticated_action == "Return401"
    error_message = "BFF browser login/token store and history bearer-only EasyAuth must actually be configured."
  }
  assert {
    condition     = azurerm_function_app_flex_consumption.fulfillment.app_settings["ServiceBusConnection__clientId"] == azurerm_function_app_flex_consumption.fulfillment.app_settings["AzureWebJobsStorage__clientId"] && azurerm_function_app_flex_consumption.fulfillment.app_settings["ServiceBusConnection__fullyQualifiedNamespace"] == azurerm_function_app_flex_consumption.fulfillment.app_settings["SERVICE_BUS_FQDN"]
    error_message = "Functions SDK and trigger binding must use the same namespace and attached managed identity."
  }
}

run "public_retail" {
  command = plan
  variables {
    network_mode          = "public"
    allowed_public_cidrs  = ["203.0.113.8/32"]
    aks_api_allowed_cidrs = ["203.0.113.8/32"]
  }
  assert {
    condition     = azurerm_mssql_server.orders.public_network_access_enabled && length(azurerm_mssql_firewall_rule.approved) == 2 && length(azurerm_mysql_flexible_server_firewall_rule.approved) == 2 && length(azurerm_postgresql_flexible_server_firewall_rule.approved) == 2
    error_message = "Public databases require both operator and computed runtime egress firewall rules."
  }
  assert {
    condition     = length(azurerm_private_endpoint.retail) == 1 && contains(keys(azurerm_private_endpoint.retail), "redis")
    error_message = "Managed Redis lacks a public CIDR firewall; retain its private endpoint even in public-data mode."
  }
  assert {
    condition     = azurerm_container_registry.retail.sku == "Basic" && !azurerm_kubernetes_cluster.retail.private_cluster_enabled
    error_message = "Public variant must select its intended registry/AKS control-plane configuration."
  }
  assert {
    condition     = length(azurerm_cdn_frontdoor_origin.web[0].private_link) == 0 && !azurerm_servicebus_namespace.retail.local_auth_enabled
    error_message = "Public edge origin uses Front Door restrictions; Service Bus stays identity-only."
  }
  assert {
    condition     = azurerm_servicebus_namespace.retail.sku == "Standard" && length(azurerm_servicebus_namespace.retail.network_rule_set) == 0
    error_message = "Selected public Standard messaging must not configure unsupported IP network rules."
  }
  assert {
    condition     = length(azurerm_nat_gateway.egress) == 1 && length(azurerm_subnet_nat_gateway_association.egress) == 4 && azurerm_kubernetes_cluster.retail.network_profile[0].outbound_type == "userAssignedNATGateway"
    error_message = "Public runtimes must share the fixed egress design; never guess their platform addresses."
  }
  assert {
    condition     = azurerm_linux_web_app.retail[0].site_config[0].vnet_route_all_enabled && azurerm_linux_web_app.history[0].site_config[0].vnet_route_all_enabled && contains(azurerm_linux_web_app.history[0].site_config[0].ip_restriction[*].ip_address, "203.0.113.42/32")
    error_message = "Both App Services must route outbound traffic through the VNet, and history must admit runtime egress."
  }
  assert {
    condition     = azurerm_cdn_frontdoor_origin_group.web.health_probe[0].path == "/healthz" && azurerm_linux_web_app.retail[0].site_config[0].health_check_path == "/healthz" && azurerm_linux_web_app.history[0].auth_settings_v2[0].excluded_paths == tolist(["/healthz"])
    error_message = "Edge, App Service and EasyAuth must agree with the implemented liveness route."
  }
}

run "public_premium_messaging" {
  command = plan
  variables {
    network_mode           = "public"
    public_service_bus_sku = "Premium"
    allowed_public_cidrs   = ["203.0.113.8/32"]
    aks_api_allowed_cidrs  = ["203.0.113.8/32"]
  }

  assert {
    condition     = azurerm_servicebus_namespace.retail.sku == "Premium" && length(azurerm_servicebus_namespace.retail.network_rule_set) == 1 && contains(azurerm_servicebus_namespace.retail.network_rule_set[0].ip_rules, "203.0.113.42/32")
    error_message = "Opt-in public Premium must restrict both operator and fixed runtime egress."
  }
}

run "reject_public_without_allowlist" {
  command = plan
  variables { network_mode = "public" }
  expect_failures = [terraform_data.approval_gates]
}

run "defer_mysql_without_password_fallback" {
  command = plan
  variables {
    network_mode                = "public"
    allowed_public_cidrs        = ["203.0.113.8/32"]
    aks_api_allowed_cidrs       = ["203.0.113.8/32"]
    provision_mysql_history     = false
    mysql_directory_identity_id = null
  }
  assert {
    condition     = length(azurerm_mysql_flexible_server.history) == 0 && length(azurerm_mysql_flexible_server_active_directory_administrator.history) == 0 && !azurerm_linux_web_app.history[0].enabled && local.history_environment.MYSQL_HOST == ""
    error_message = "Unapproved MySQL directory permissions must defer history rather than substitute passwords or expose a running app."
  }
}

run "private_publication_without_trigger_activation" {
  command = plan
  variables {
    provision_application_containers = true
    configure_secret_bindings        = true
    enable_application_runtime       = true
    enable_fulfillment               = false
    image_digests = {
      for role in ["orders", "web", "history", "profile", "payment"] :
      role => "sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    }
  }
  assert {
    condition = azurerm_function_app_flex_consumption.fulfillment.enabled && (
      azurerm_function_app_flex_consumption.fulfillment.app_settings["AzureWebJobs.publish_outbox.Disabled"] == "true" &&
      azurerm_function_app_flex_consumption.fulfillment.app_settings["AzureWebJobs.fulfill_order.Disabled"] == "true"
    )
    error_message = "Private publication needs an enabled host without starting the timer or Service Bus consumer."
  }
}

run "configured_container_release" {
  command = plan
  variables {
    provision_application_containers = true
    configure_secret_bindings        = true
    enable_application_runtime       = true
    enable_fulfillment               = true
    functions_package_sha256         = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    image_digests = {
      web     = "sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
      history = "sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
      orders  = "sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
      profile = "sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
      payment = "sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    }
  }
  assert {
    condition     = length(azurerm_role_assignment.payment_secrets) == 1 && length(azurerm_role_assignment.customer_oidc_secret) == 1
    error_message = "Release configuration requires both isolated secret identity bindings."
  }
  assert {
    condition     = length(azurerm_container_app.service) == 2 && azurerm_container_app.service["profile"].ingress[0].target_port == 8080
    error_message = "Approved release config needs two internal-environment retail containers using the actual 8080 runtime contract."
  }
  assert {
    condition = alltrue([
      for app in azurerm_container_app.service :
      app.template[0].min_replicas == 1 && app.template[0].max_replicas == 2
    ])
    error_message = "Synchronous profile/payment runtimes need a warm replica so cold starts do not exceed the caller deadline."
  }
  assert {
    condition     = startswith(azurerm_linux_web_app.retail[0].site_config[0].application_stack[0].docker_image_name, "retail-web@sha256:") && startswith(azurerm_linux_web_app.history[0].site_config[0].application_stack[0].docker_image_name, "retail-history@sha256:")
    error_message = "App Service release configuration must use digest-pinned images, not the inactive Python preparation stack."
  }
  assert {
    condition     = azurerm_linux_web_app.retail[0].enabled && azurerm_linux_web_app.history[0].enabled && azurerm_function_app_flex_consumption.fulfillment.enabled
    error_message = "Explicit reviewed enablement flags must start the runtime instead of leaving all apps unconditionally disabled."
  }
  assert {
    condition     = azurerm_cdn_frontdoor_origin.web[0].enabled && length(azurerm_cdn_frontdoor_route.web) == 1
    error_message = "Reviewed runtime release must enable its origin before provisioning the dependent route."
  }
}

run "reject_wide_public_firewall" {
  command = plan
  variables { allowed_public_cidrs = ["0.0.0.0/0"] }
  expect_failures = [var.allowed_public_cidrs]
}

run "reject_private_support" {
  command = plan
  variables { support_enabled = true }
  expect_failures = [terraform_data.approval_gates]
}

run "reject_release_without_images" {
  command = plan
  variables { provision_application_containers = true }
  expect_failures = [terraform_data.approval_gates]
}

run "reject_start_without_release" {
  command = plan
  variables { enable_application_runtime = true }
  expect_failures = [terraform_data.approval_gates]
}

run "reject_fulfillment_without_published_package" {
  command = plan
  variables { enable_fulfillment = true }
  expect_failures = [terraform_data.approval_gates]
}

run "foundry_infrastructure_does_not_activate_support" {
  command = plan
  variables {
    provision_foundry_infrastructure = true
    foundry_infrastructure = {
      preparation_accepted = true
    }
  }
  assert {
    condition = (
      output.proposed_foundry_configuration != null &&
      !output.proposed_foundry_configuration.support_enabled &&
      !output.proposed_foundry_configuration.agent_published &&
      !output.proposed_foundry_configuration.private_harness_verified &&
      !var.support_enabled && var.foundry == null && !var.enable_application_runtime &&
      output.private_inventory.foundry_endpoint == 1 &&
      output.private_inventory.dns_zones_including_aks == 17
    )
    error_message = "Root Foundry provisioning must stay separate from the existing runtime/agent activation contract."
  }
}

run "reject_other_subscription" {
  command = plan
  variables { subscription_id = "00000000-0000-4000-8000-000000000001" }
  expect_failures = [var.subscription_id]
}
