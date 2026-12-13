output "network_mode" {
  value = var.network_mode
}

output "public_egress_ip" {
  description = "Public-mode fixed runtime egress. Verify the actual route before releasing data-plane traffic."
  value       = local.private ? null : azurerm_public_ip.egress[0].ip_address
}

output "service_bus_sku" {
  value = azurerm_servicebus_namespace.retail.sku
}

output "orders_ingress" {
  description = "Internal TLS Service contract, not live routing evidence. A dedicated frontend subnet avoids endpoint/node IP collisions."
  value = {
    hostname    = trimprefix(var.catalog_order_base_url, "https://")
    private_ip  = cidrhost(local.subnets["ingress"].cidr, 10)
    subnet_name = azurerm_subnet.retail["ingress"].name
    tls_secret  = "orders-ingress-tls"
  }
}

output "intended_subscription_id" {
  description = "User-designated target only; no Azure discovery or deployment authorization is implied."
  value       = var.subscription_id
}

output "resource_group_name" {
  value = azurerm_resource_group.retail.name
}

output "endpoints" {
  description = "Configuration targets only, NOT application deployment or readiness evidence."
  value = {
    storefront = var.provision_web_tier ? "https://${azurerm_cdn_frontdoor_endpoint.retail.host_name}" : null
    registry   = azurerm_container_registry.retail.login_server
    aks_name   = azurerm_kubernetes_cluster.retail.name
    orders     = var.catalog_order_base_url
    profile    = local.web_environment.RETAIL_PROFILE_URL
    payment    = local.orders_environment.RETAIL_PAYMENT_URL
    history    = local.web_environment.RETAIL_HISTORY_URL
    vault      = azurerm_key_vault.retail.vault_uri
  }
}

output "runtime_configuration" {
  description = "Non-password configuration; validate against the application's Azure adapter before release."
  sensitive   = true
  value = {
    web     = merge(local.common_environment, local.redis_environment, local.web_environment, local.role_environment["web"])
    orders  = local.orders_environment
    profile = merge(local.common_environment, local.profile_environment, local.role_environment["profile"], { RETAIL_ALLOWED_HOSTS = "${var.name}-profile.${azurerm_container_app_environment.retail.default_domain}" })
    payment = merge(local.common_environment, local.payment_environment, local.role_environment["payment"], { RETAIL_ALLOWED_HOSTS = "${var.name}-payment.${azurerm_container_app_environment.retail.default_domain}" })
    history = merge(local.common_environment, local.history_environment, local.role_environment["history"])
    worker = merge(local.common_environment, local.role_environment["fulfillment"], {
      AZURE_CLIENT_ID   = azurerm_user_assigned_identity.service["fulfillment"].client_id
      SERVICE_BUS_FQDN  = "${azurerm_servicebus_namespace.retail.name}.servicebus.windows.net"
      SERVICE_BUS_QUEUE = azurerm_servicebus_queue.fulfillment.name
      RETAIL_ORDERS_URL = var.catalog_order_base_url
    })
  }
}

output "identity_contract" {
  value = { for role, identity in azurerm_user_assigned_identity.service : role => {
    client_id    = identity.client_id
    principal_id = identity.principal_id
    name         = identity.name
    resource_id  = identity.id
  } }
}

output "image_contract" {
  value = { for role, digest in var.image_digests : role => "${azurerm_container_registry.retail.login_server}/retail-${role}@${digest}" }
}

output "vm_tier" {
  value = {
    loyalty_web_vms                 = local.vm_loyalty ? [for k, v in local.vms : local.vm_names[k] if v.lb] : []
    loyalty_sql_vm                  = local.vm_loyalty ? local.vm_names["lysql"] : ""
    loyalty_private_link_service_id = local.vm_loyalty ? azurerm_private_link_service.loyalty[0].id : ""
    loyalty_package_url             = local.vm_pkg_url
    loyalty_events_queue            = local.vm_loyalty ? "loyalty-events" : ""
    wms_app_vm                      = local.vm_wms ? local.vm_names["wmsapp"] : ""
    wms_db_vm                       = local.vm_wms ? local.vm_names["wmsdb"] : ""
    wms_db_ip                       = local.vm_wms ? local.vm_db_ip : ""
    loyalty_key_vault               = local.vm_loyalty ? local.vm_kv_names.loyalty : ""
    wms_key_vault                   = local.vm_wms ? local.vm_kv_names.wms : ""
    wms_replication_key_vault       = local.vm_wms ? local.vm_kv_names.wmsrepl : ""
    wms_standby_db_ip               = local.vm_standby ? local.vm_standby_db_ip : ""
    backup_vault                    = local.vm_on ? azurerm_recovery_services_vault.vm[0].name : ""
    asr_vault                       = local.vm_asr ? azurerm_recovery_services_vault.asr[0].name : ""
  }
}

output "private_inventory" {
  description = "AKS owns its system PE + DNS zone. Front Door managed PE is separate/included, not a second customer PE."
  value = {
    explicit_endpoint_resources = (local.private ? length(local.endpoint_targets) : 1) + (var.provision_foundry_infrastructure ? 1 : 0)
    aks_managed_endpoint        = local.private ? 1 : 0
    dns_zones_including_aks     = (local.private ? 14 : 3) + (var.provision_foundry_infrastructure ? 3 : 0)
    postgres_mysql_endpoints    = 0
    aca_endpoint                = 0
    foundry_endpoint            = var.provision_foundry_infrastructure ? 1 : 0
  }
}

output "proposed_foundry_configuration" {
  value = module.foundry_infrastructure.configuration
}

output "remaining_release_gates" {
  value = [
    "No application release, migrations, seeds or synthetic purchase probes have run.",
    "Runtime start flags default false. Explicit enablement is not proof of package publication, authentication or business recovery.",
    "Bootstrap ACR artifacts before ACA creation using a separately approved staged release; private ACR/SCM/AKS require a reachable private runner.",
    "Provision least-privilege database principals/schemas using the Entra admin group, and verify MySQL Graph permissions.",
    "Create the OIDC and mock-payment Key Vault secrets outside Terraform, then enable configure_secret_bindings for isolated secret-scoped RBAC.",
    "Approve Front Door managed private endpoint connection in private mode; verify origin TLS/health and DNS.",
    "Publish the orders TLS Secret for the internal LoadBalancer, render actual configuration, and verify DNS/TLS and MI-caller authorization from runtime subnets.",
    "Private support remains disabled. Foundry infrastructure has a separate default-false flag; basic managed state, model costs, private harness proof and agent publication need separate approval.",
    "Public Standard Service Bus is Entra-only without an IP firewall; optional public Premium adds CIDR ACLs. Redis stays private.",
    "Public runtimes share a NAT egress address automatically included in data firewalls. Verify actual routes and same-region Storage service endpoint access.",
  ]
}
