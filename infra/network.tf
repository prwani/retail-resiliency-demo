resource "azurerm_virtual_network" "retail" {
  name                = "${var.name}-vnet"
  resource_group_name = azurerm_resource_group.retail.name
  location            = var.location
  address_space       = ["10.40.0.0/16"]
  tags                = local.tags
}

resource "azurerm_public_ip" "egress" {
  count               = local.private ? 0 : 1
  name                = "${var.name}-egress"
  resource_group_name = azurerm_resource_group.retail.name
  location            = var.location
  allocation_method   = "Static"
  sku                 = "Standard"
  tags                = local.tags
}

resource "azurerm_nat_gateway" "egress" {
  count               = local.private ? 0 : 1
  name                = "${var.name}-egress"
  resource_group_name = azurerm_resource_group.retail.name
  location            = var.location
  sku_name            = "Standard"
  tags                = local.tags
}

resource "azurerm_nat_gateway_public_ip_association" "egress" {
  count                = local.private ? 0 : 1
  nat_gateway_id       = azurerm_nat_gateway.egress[0].id
  public_ip_address_id = azurerm_public_ip.egress[0].id
}

resource "azurerm_subnet_nat_gateway_association" "egress" {
  for_each       = local.private ? toset([]) : toset(["aks", "aca", "web", "functions"])
  subnet_id      = azurerm_subnet.retail[each.key].id
  nat_gateway_id = azurerm_nat_gateway.egress[0].id
  depends_on     = [azurerm_nat_gateway_public_ip_association.egress]
}

locals {
  subnets = {
    aks       = { cidr = "10.40.0.0/22", delegation = null }
    aca       = { cidr = "10.40.4.0/23", delegation = "Microsoft.App/environments" }
    web       = { cidr = "10.40.6.0/26", delegation = "Microsoft.Web/serverFarms" }
    functions = { cidr = "10.40.7.0/26", delegation = "Microsoft.App/environments" }
    postgres  = { cidr = "10.40.8.0/27", delegation = "Microsoft.DBforPostgreSQL/flexibleServers" }
    mysql     = { cidr = "10.40.9.0/27", delegation = "Microsoft.DBforMySQL/flexibleServers" }
    endpoints = { cidr = "10.40.10.0/24", delegation = null }
    ingress   = { cidr = "10.40.11.0/27", delegation = null }
  }
  private_zones = merge({ redis = "privatelink.redis.azure.net" }, local.private ? {
    sql      = "privatelink.database.windows.net"
    cosmos   = "privatelink.documents.azure.com"
    redis    = "privatelink.redis.azure.net"
    bus      = "privatelink.servicebus.windows.net"
    vault    = "privatelink.vaultcore.azure.net"
    acr      = "privatelink.azurecr.io"
    blob     = "privatelink.blob.core.windows.net"
    table    = "privatelink.table.core.windows.net"
    web      = "privatelink.azurewebsites.net"
    postgres = "${var.name}.postgres.database.azure.com"
    mysql    = "${var.name}.mysql.database.azure.com"
  } : {})
}

resource "azurerm_private_dns_zone" "orders" {
  name                = trimprefix(var.catalog_order_base_url, "https://")
  resource_group_name = azurerm_resource_group.retail.name
  tags                = local.tags
}

resource "azurerm_private_dns_zone_virtual_network_link" "orders" {
  name                  = "${var.name}-orders"
  private_dns_zone_name = azurerm_private_dns_zone.orders.name
  resource_group_name   = azurerm_resource_group.retail.name
  virtual_network_id    = azurerm_virtual_network.retail.id
  registration_enabled  = false
}

resource "azurerm_virtual_network_peering" "workload_to_runner" {
  count                        = var.runner_virtual_network_id == null ? 0 : 1
  name                         = "workload-to-runner"
  resource_group_name          = azurerm_resource_group.retail.name
  virtual_network_name         = azurerm_virtual_network.retail.name
  remote_virtual_network_id    = var.runner_virtual_network_id
  allow_virtual_network_access = true
}

resource "azurerm_virtual_network_peering" "runner_to_workload" {
  count                        = var.runner_virtual_network_id == null ? 0 : 1
  name                         = "runner-to-workload"
  resource_group_name          = split("/", var.runner_virtual_network_id)[4]
  virtual_network_name         = split("/", var.runner_virtual_network_id)[8]
  remote_virtual_network_id    = azurerm_virtual_network.retail.id
  allow_virtual_network_access = true
}

resource "azurerm_private_dns_zone_virtual_network_link" "runner" {
  for_each              = var.runner_virtual_network_id == null ? {} : { for key, zone in local.private_zones : key => zone if key != "blob" }
  name                  = "private-runner"
  resource_group_name   = azurerm_resource_group.retail.name
  private_dns_zone_name = azurerm_private_dns_zone.retail[each.key].name
  virtual_network_id    = var.runner_virtual_network_id
  registration_enabled  = false
}

resource "azurerm_private_dns_zone_virtual_network_link" "orders_runner" {
  count                 = var.runner_virtual_network_id == null ? 0 : 1
  name                  = "orders-runner"
  resource_group_name   = azurerm_resource_group.retail.name
  private_dns_zone_name = azurerm_private_dns_zone.orders.name
  virtual_network_id    = var.runner_virtual_network_id
  registration_enabled  = false
}

resource "azurerm_private_dns_a_record" "functions_runner_blob" {
  count               = local.private && var.runner_virtual_network_id != null ? 1 : 0
  name                = azurerm_storage_account.functions.name
  zone_name           = "privatelink.blob.core.windows.net"
  resource_group_name = split("/", var.runner_virtual_network_id)[4]
  ttl                 = 60
  records             = [azurerm_private_endpoint.retail["blob"].private_service_connection[0].private_ip_address]
}

resource "azurerm_private_dns_a_record" "orders" {
  name                = "@"
  zone_name           = azurerm_private_dns_zone.orders.name
  resource_group_name = azurerm_resource_group.retail.name
  ttl                 = 60
  records             = [cidrhost(local.subnets["ingress"].cidr, 10)]
}

resource "azurerm_subnet" "retail" {
  for_each             = local.subnets
  name                 = each.key
  resource_group_name  = azurerm_resource_group.retail.name
  virtual_network_name = azurerm_virtual_network.retail.name
  address_prefixes     = [each.value.cidr]
  service_endpoints    = each.key == "postgres" || (each.key == "functions" && !local.private) ? ["Microsoft.Storage"] : []
  dynamic "delegation" {
    for_each = each.value.delegation == null ? [] : [each.value.delegation]
    content {
      name = each.key
      service_delegation {
        name    = delegation.value
        actions = [each.key == "web" ? "Microsoft.Network/virtualNetworks/subnets/action" : "Microsoft.Network/virtualNetworks/subnets/join/action"]
      }
    }
  }
}

resource "azurerm_network_security_group" "subnet" {
  for_each            = local.subnets
  name                = "${var.name}-${each.key}-nsg"
  resource_group_name = azurerm_resource_group.retail.name
  location            = var.location
  tags                = local.tags
  security_rule {
    name                       = "allow-platform-load-balancer"
    priority                   = 100
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_range     = "*"
    source_address_prefix      = "AzureLoadBalancer"
    destination_address_prefix = "VirtualNetwork"
  }
  security_rule {
    name                       = "deny-internet-inbound"
    priority                   = 4000
    direction                  = "Inbound"
    access                     = "Deny"
    protocol                   = "*"
    source_port_range          = "*"
    destination_port_range     = "*"
    source_address_prefix      = "Internet"
    destination_address_prefix = "*"
  }
}

resource "azurerm_subnet_network_security_group_association" "retail" {
  for_each                  = local.subnets
  subnet_id                 = azurerm_subnet.retail[each.key].id
  network_security_group_id = azurerm_network_security_group.subnet[each.key].id
}

resource "azurerm_private_dns_zone" "retail" {
  for_each            = local.private_zones
  name                = each.value
  resource_group_name = azurerm_resource_group.retail.name
  tags                = local.tags
}

resource "azurerm_private_dns_zone_virtual_network_link" "retail" {
  for_each              = local.private_zones
  name                  = "${var.name}-${each.key}"
  resource_group_name   = azurerm_resource_group.retail.name
  private_dns_zone_name = azurerm_private_dns_zone.retail[each.key].name
  virtual_network_id    = azurerm_virtual_network.retail.id
  registration_enabled  = false
  tags                  = local.tags
}

locals {
  endpoint_targets = merge({
    sql       = { id = azurerm_mssql_server.orders.id, group = "sqlServer", zone = "sql" }
    cosmos    = { id = azurerm_cosmosdb_account.catalog.id, group = "Sql", zone = "cosmos" }
    redis     = { id = azurerm_managed_redis.cart.id, group = "redisEnterprise", zone = "redis" }
    bus       = { id = azurerm_servicebus_namespace.retail.id, group = "namespace", zone = "bus" }
    vault     = { id = azurerm_key_vault.retail.id, group = "vault", zone = "vault" }
    acr       = { id = azurerm_container_registry.retail.id, group = "registry", zone = "acr" }
    blob      = { id = azurerm_storage_account.functions.id, group = "blob", zone = "blob" }
    table     = { id = azurerm_storage_account.functions.id, group = "table", zone = "table" }
    functions = { id = azurerm_function_app_flex_consumption.fulfillment.id, group = "sites", zone = "web" }
    }, var.provision_web_tier ? {
    web     = { id = azurerm_linux_web_app.retail[0].id, group = "sites", zone = "web" }
    history = { id = azurerm_linux_web_app.history[0].id, group = "sites", zone = "web" }
  } : {})
}

resource "azurerm_private_endpoint" "retail" {
  for_each            = local.private ? local.endpoint_targets : { redis = local.endpoint_targets.redis }
  name                = "${var.name}-${each.key}-pe"
  resource_group_name = azurerm_resource_group.retail.name
  location            = var.location
  subnet_id           = azurerm_subnet.retail["endpoints"].id
  tags                = local.tags
  private_service_connection {
    name                           = each.key
    private_connection_resource_id = each.value.id
    subresource_names              = [each.value.group]
    is_manual_connection           = false
  }
  private_dns_zone_group {
    name                 = "default"
    private_dns_zone_ids = [azurerm_private_dns_zone.retail[each.value.zone].id]
  }
}
