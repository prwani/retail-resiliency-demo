output "configuration" {
  description = "Infrastructure configuration only, never private-harness, model or business readiness."
  value = var.enabled ? {
    account_id                = azurerm_cognitive_account.foundry[0].id
    project_resource_id       = azurerm_cognitive_account_project.support[0].id
    expected_project_endpoint = "https://${var.name}.services.ai.azure.com/api/projects/retail-support"
    model_deployment          = azurerm_cognitive_deployment.support[0].name
    model_name                = "gpt-5.1"
    model_version             = "2025-11-13"
    model_sku                 = var.model_sku
    model_capacity            = var.model_capacity
    agent_published           = false
    support_enabled           = false
    private_harness_verified  = false
  } : null
}
