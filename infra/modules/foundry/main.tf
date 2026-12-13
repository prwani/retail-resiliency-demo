locals {
  count = var.enabled ? 1 : 0
  zones = var.enabled ? toset([
    "privatelink.services.ai.azure.com",
    "privatelink.openai.azure.com",
    "privatelink.cognitiveservices.azure.com",
  ]) : toset([])
}

resource "azurerm_subnet" "agent" {
  count                = local.count
  name                 = "foundry-agent"
  resource_group_name  = split("/", var.virtual_network_id)[4]
  virtual_network_name = split("/", var.virtual_network_id)[8]
  address_prefixes     = ["10.40.12.0/27"]
  delegation {
    name = "foundry-agent"
    service_delegation {
      name    = "Microsoft.App/environments"
      actions = ["Microsoft.Network/virtualNetworks/subnets/join/action"]
    }
  }
}

resource "azurerm_network_security_group" "agent" {
  count               = local.count
  name                = "${var.name}-agent-nsg"
  resource_group_name = var.resource_group_name
  location            = var.location
  tags                = var.tags

  security_rule {
    name                       = "allow-entra-auth"
    priority                   = 100
    direction                  = "Outbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_range     = "443"
    source_address_prefix      = "VirtualNetwork"
    destination_address_prefix = "AzureActiveDirectory"
  }
  security_rule {
    name                       = "deny-internet-outbound"
    priority                   = 4000
    direction                  = "Outbound"
    access                     = "Deny"
    protocol                   = "*"
    source_port_range          = "*"
    destination_port_range     = "*"
    source_address_prefix      = "*"
    destination_address_prefix = "Internet"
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

resource "azurerm_subnet_network_security_group_association" "agent" {
  count                     = local.count
  subnet_id                 = azurerm_subnet.agent[0].id
  network_security_group_id = azurerm_network_security_group.agent[0].id
}

resource "azurerm_cognitive_account" "foundry" {
  count                              = local.count
  name                               = var.name
  location                           = var.location
  resource_group_name                = var.resource_group_name
  kind                               = "AIServices"
  sku_name                           = "S0"
  custom_subdomain_name              = var.name
  project_management_enabled         = true
  local_auth_enabled                 = false
  public_network_access_enabled      = false
  outbound_network_access_restricted = true
  tags                               = var.tags

  identity {
    type = "SystemAssigned"
  }
  network_acls {
    default_action = "Deny"
    bypass         = "None"
  }
  network_injection {
    scenario  = "agent"
    subnet_id = azurerm_subnet.agent[0].id
  }
  depends_on = [azurerm_subnet_network_security_group_association.agent]

  lifecycle {
    prevent_destroy      = true
    replace_triggered_by = [azurerm_subnet.agent[0].id]
  }
}

resource "azurerm_private_dns_zone" "foundry" {
  for_each            = local.zones
  name                = each.key
  resource_group_name = var.resource_group_name
  tags                = var.tags
}

resource "azurerm_private_dns_zone_virtual_network_link" "workload" {
  for_each              = local.zones
  name                  = "foundry-workload"
  resource_group_name   = var.resource_group_name
  private_dns_zone_name = azurerm_private_dns_zone.foundry[each.key].name
  virtual_network_id    = var.virtual_network_id
  registration_enabled  = false
}

resource "azurerm_private_dns_zone_virtual_network_link" "runner" {
  for_each              = var.runner_virtual_network_id == null ? toset([]) : local.zones
  name                  = "foundry-runner"
  resource_group_name   = var.resource_group_name
  private_dns_zone_name = azurerm_private_dns_zone.foundry[each.key].name
  virtual_network_id    = var.runner_virtual_network_id
  registration_enabled  = false
}

resource "azurerm_private_endpoint" "foundry" {
  count               = local.count
  name                = "${var.name}-pe"
  resource_group_name = var.resource_group_name
  location            = var.location
  subnet_id           = var.endpoint_subnet_id
  tags                = var.tags
  private_service_connection {
    name                           = "foundry-account"
    private_connection_resource_id = azurerm_cognitive_account.foundry[0].id
    subresource_names              = ["account"]
    is_manual_connection           = false
  }
  private_dns_zone_group {
    name                 = "foundry"
    private_dns_zone_ids = [for zone in azurerm_private_dns_zone.foundry : zone.id]
  }
  depends_on = [azurerm_private_dns_zone_virtual_network_link.workload]
}

resource "azurerm_cognitive_account_project" "support" {
  count                = local.count
  name                 = "retail-support"
  cognitive_account_id = azurerm_cognitive_account.foundry[0].id
  location             = var.location
  display_name         = "Northstar retail support"
  description          = "Basic managed-state private infrastructure; prompt/Copilot agent publication and runtime remain gated."
  tags                 = var.tags
  identity {
    type = "SystemAssigned"
  }
  depends_on = [azurerm_private_endpoint.foundry]
}

resource "azurerm_cognitive_deployment" "support" {
  count                  = local.count
  name                   = "retail-support-gpt51"
  cognitive_account_id   = azurerm_cognitive_account.foundry[0].id
  version_upgrade_option = "NoAutoUpgrade"
  model {
    format  = "OpenAI"
    name    = "gpt-5.1"
    version = "2025-11-13"
  }
  sku {
    name     = var.model_sku
    capacity = var.model_capacity
  }
}

resource "azurerm_role_definition" "runtime" {
  count              = local.count
  name               = "${var.name}-support-runtime"
  scope              = join("/", slice(split("/", var.virtual_network_id), 0, 5))
  role_definition_id = uuidv5("url", "${join("/", slice(split("/", var.virtual_network_id), 0, 5))}/${var.name}-support-runtime")
  description        = "Read saved agent definitions and invoke responses; no agent mutation, keys, connection secrets or impersonation."
  permissions {
    actions = []
    data_actions = [
      "Microsoft.CognitiveServices/accounts/AIServices/agents/read",
      "Microsoft.CognitiveServices/accounts/AIServices/endpoints/interact/action",
      "Microsoft.CognitiveServices/accounts/AIServices/responses/read",
      "Microsoft.CognitiveServices/accounts/AIServices/responses/write",
      "Microsoft.CognitiveServices/accounts/AIServices/responses/delete",
    ]
  }
  assignable_scopes = [join("/", slice(split("/", var.virtual_network_id), 0, 5))]
}

resource "azurerm_role_assignment" "web" {
  count                            = local.count
  scope                            = azurerm_cognitive_account_project.support[0].id
  role_definition_id               = azurerm_role_definition.runtime[0].role_definition_resource_id
  principal_id                     = var.web_principal_id
  principal_type                   = "ServicePrincipal"
  skip_service_principal_aad_check = true
}

resource "azurerm_role_assignment" "project_model" {
  count                            = local.count
  scope                            = azurerm_cognitive_account.foundry[0].id
  role_definition_name             = "Cognitive Services OpenAI User"
  principal_id                     = azurerm_cognitive_account_project.support[0].identity[0].principal_id
  principal_type                   = "ServicePrincipal"
  skip_service_principal_aad_check = true
}

resource "azurerm_monitor_diagnostic_setting" "account" {
  count                      = local.count
  name                       = "setByPolicy-MCAPSGovernance"
  target_resource_id         = azurerm_cognitive_account.foundry[0].id
  log_analytics_workspace_id = var.governance_workspace_id
  enabled_log {
    category_group = "allLogs"
  }
  enabled_metric {
    category = "AllMetrics"
  }
}

resource "azurerm_monitor_diagnostic_setting" "project" {
  count                      = local.count
  name                       = "setByPolicy-MCAPSGovernance"
  target_resource_id         = azurerm_cognitive_account_project.support[0].id
  log_analytics_workspace_id = var.governance_workspace_id
  enabled_log {
    category_group = "allLogs"
  }
  enabled_metric {
    category = "AllMetrics"
  }
}
