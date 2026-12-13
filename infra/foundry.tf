module "foundry_infrastructure" {
  source = "./modules/foundry"

  enabled                   = var.provision_foundry_infrastructure
  preparation_accepted      = var.foundry_infrastructure.preparation_accepted
  network_mode              = var.network_mode
  name                      = "${var.name}-foundry"
  location                  = var.location
  resource_group_name       = azurerm_resource_group.retail.name
  virtual_network_id        = azurerm_virtual_network.retail.id
  endpoint_subnet_id        = azurerm_subnet.retail["endpoints"].id
  runner_virtual_network_id = var.runner_virtual_network_id
  web_principal_id          = azurerm_user_assigned_identity.service["web"].principal_id
  model_sku                 = var.foundry_infrastructure.model_sku
  model_capacity            = var.foundry_infrastructure.model_capacity
  tags                      = local.tags
  governance_workspace_id   = "/subscriptions/${var.subscription_id}/resourceGroups/McapsGovernance/providers/Microsoft.OperationalInsights/workspaces/mcaps${substr(replace(var.subscription_id, "-", ""), 12, 20)}-la"
}
