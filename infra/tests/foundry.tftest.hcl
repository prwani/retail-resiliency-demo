mock_provider "azurerm" {
  mock_resource "azurerm_subnet" {
    override_during = plan
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/retail/providers/Microsoft.Network/virtualNetworks/retail/subnets/foundry-agent"
    }
  }
  mock_resource "azurerm_cognitive_account" {
    override_during = plan
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/retail/providers/Microsoft.CognitiveServices/accounts/retail-foundry"
    }
  }
  mock_resource "azurerm_cognitive_account_project" {
    override_during = plan
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/retail/providers/Microsoft.CognitiveServices/accounts/retail-foundry/projects/retail-support"
      identity = {
        principal_id = "00000000-0000-0000-0000-000000000003"
        tenant_id    = "00000000-0000-0000-0000-000000000004"
      }
    }
  }
  mock_resource "azurerm_private_dns_zone" {
    override_during = plan
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/retail/providers/Microsoft.Network/privateDnsZones/privatelink.services.ai.azure.com"
    }
  }
}

variables {
  name                    = "retail-foundry"
  location                = "swedencentral"
  resource_group_name     = "retail"
  network_mode            = "private"
  virtual_network_id      = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/retail/providers/Microsoft.Network/virtualNetworks/retail"
  endpoint_subnet_id      = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/retail/providers/Microsoft.Network/virtualNetworks/retail/subnets/endpoints"
  web_principal_id        = "00000000-0000-0000-0000-000000000002"
  governance_workspace_id = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/McapsGovernance/providers/Microsoft.OperationalInsights/workspaces/mcaps-test-la"
}

run "disabled_creates_nothing" {
  command = plan
  module {
    source = "./modules/foundry"
  }
  assert {
    condition = sum([
      length(azurerm_subnet.agent),
      length(azurerm_network_security_group.agent),
      length(azurerm_subnet_network_security_group_association.agent),
      length(azurerm_cognitive_account.foundry),
      length(azurerm_cognitive_account_project.support),
      length(azurerm_cognitive_deployment.support),
      length(azurerm_private_endpoint.foundry),
      length(azurerm_private_dns_zone.foundry),
      length(azurerm_private_dns_zone_virtual_network_link.workload),
      length(azurerm_private_dns_zone_virtual_network_link.runner),
      length(azurerm_role_assignment.web),
      length(azurerm_role_definition.runtime),
      length(azurerm_role_assignment.project_model),
      length(azurerm_monitor_diagnostic_setting.account),
      length(azurerm_monitor_diagnostic_setting.project),
    ]) == 0 && output.configuration == null
    error_message = "The default infrastructure proposal must create no resources and expose no active endpoint."
  }
}

run "enabled_private_infrastructure_only" {
  command = plan
  module {
    source = "./modules/foundry"
  }
  variables {
    enabled                   = true
    preparation_accepted      = true
    runner_virtual_network_id = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/runner/providers/Microsoft.Network/virtualNetworks/runner"
  }
  assert {
    condition = (
      azurerm_cognitive_account.foundry[0].kind == "AIServices" &&
      azurerm_cognitive_account.foundry[0].project_management_enabled &&
      !azurerm_cognitive_account.foundry[0].local_auth_enabled &&
      !azurerm_cognitive_account.foundry[0].public_network_access_enabled &&
      azurerm_cognitive_account.foundry[0].outbound_network_access_restricted &&
      one(azurerm_cognitive_account.foundry[0].network_acls).default_action == "Deny" &&
      one(azurerm_cognitive_account.foundry[0].network_acls).bypass == "None" &&
      one(azurerm_cognitive_account.foundry[0].network_injection).subnet_id == azurerm_subnet.agent[0].id
    )
    error_message = "Foundry must be Entra-only, deny public access/bypass and inject its dedicated subnet at creation."
  }
  assert {
    condition = (
      azurerm_subnet.agent[0].address_prefixes == tolist(["10.40.12.0/27"]) &&
      one(one(azurerm_subnet.agent[0].delegation).service_delegation).name == "Microsoft.App/environments" &&
      length(azurerm_private_endpoint.foundry) == 1 &&
      one(azurerm_private_endpoint.foundry[0].private_service_connection).subresource_names == tolist(["account"]) &&
      length(azurerm_private_dns_zone.foundry) == 3 &&
      length(azurerm_private_dns_zone_virtual_network_link.workload) == 3 &&
      length(azurerm_private_dns_zone_virtual_network_link.runner) == 3 &&
      length(one(azurerm_private_endpoint.foundry[0].private_dns_zone_group).private_dns_zone_ids) == 3
    )
    error_message = "Private ingress requires the delegated /27, account PE and all three DNS zones/links."
  }
  assert {
    condition = (
      one(azurerm_cognitive_deployment.support[0].model).name == "gpt-5.1" &&
      one(azurerm_cognitive_deployment.support[0].model).version == "2025-11-13" &&
      one(azurerm_cognitive_deployment.support[0].sku).name == "GlobalStandard" &&
      one(azurerm_cognitive_deployment.support[0].sku).capacity == 10 &&
      azurerm_cognitive_deployment.support[0].version_upgrade_option == "NoAutoUpgrade" &&
      azurerm_role_assignment.web[0].scope == azurerm_cognitive_account_project.support[0].id &&
      azurerm_role_assignment.web[0].principal_id == var.web_principal_id &&
      azurerm_role_assignment.project_model[0].scope == azurerm_cognitive_account.foundry[0].id &&
      azurerm_role_assignment.project_model[0].principal_id == one(azurerm_cognitive_account_project.support[0].identity).principal_id
    )
    error_message = "Pin the exact model/version/quota and keep identities bound to the intended project/inference scopes."
  }
  assert {
    condition = (
      azurerm_role_definition.runtime[0].role_definition_id == "24145a12-65ee-5dba-bd7d-df91a0f99961" &&
      one(azurerm_role_definition.runtime[0].assignable_scopes) == "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/retail" &&
      length(one(azurerm_role_definition.runtime[0].permissions).actions) == 0 &&
      toset(one(azurerm_role_definition.runtime[0].permissions).data_actions) == toset([
        "Microsoft.CognitiveServices/accounts/AIServices/agents/read",
        "Microsoft.CognitiveServices/accounts/AIServices/endpoints/interact/action",
        "Microsoft.CognitiveServices/accounts/AIServices/responses/read",
        "Microsoft.CognitiveServices/accounts/AIServices/responses/write",
        "Microsoft.CognitiveServices/accounts/AIServices/responses/delete",
      ])
    )
    error_message = "The narrow project runtime role ID must be known before apply so deployment ABAC can allow only that exact role."
  }
  assert {
    condition = alltrue([
      for setting in [azurerm_monitor_diagnostic_setting.account[0], azurerm_monitor_diagnostic_setting.project[0]] :
      setting.name == "setByPolicy-MCAPSGovernance" &&
      setting.log_analytics_workspace_id == var.governance_workspace_id &&
      one(setting.enabled_log).category_group == "allLogs" &&
      one(setting.enabled_metric).category == "AllMetrics"
    ]) && !output.configuration.agent_published && !output.configuration.support_enabled && !output.configuration.private_harness_verified
    error_message = "Preserve MCAPS diagnostics and never present infrastructure planning as agent activation/readiness."
  }
}

run "reject_public_network" {
  command = plan
  module {
    source = "./modules/foundry"
  }
  variables {
    enabled              = true
    preparation_accepted = true
    network_mode         = "public"
  }
  expect_failures = [var.network_mode]
}

run "reject_unaccepted_setup" {
  command = plan
  module {
    source = "./modules/foundry"
  }
  variables {
    enabled = true
  }
  expect_failures = [var.preparation_accepted]
}

run "reject_other_region" {
  command = plan
  module {
    source = "./modules/foundry"
  }
  variables {
    enabled              = true
    preparation_accepted = true
    location             = "westeurope"
  }
  expect_failures = [var.location]
}

run "reject_provisioned_capacity" {
  command = plan
  module {
    source = "./modules/foundry"
  }
  variables {
    model_sku = "ProvisionedManaged"
  }
  expect_failures = [var.model_sku]
}

run "reject_above_lab_capacity" {
  command = plan
  module {
    source = "./modules/foundry"
  }
  variables {
    model_capacity = 11
  }
  expect_failures = [var.model_capacity]
}

run "reject_fractional_capacity" {
  command = plan
  module {
    source = "./modules/foundry"
  }
  variables {
    model_capacity = 1.5
  }
  expect_failures = [var.model_capacity]
}
