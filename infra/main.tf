locals {
  private              = var.network_mode == "private"
  premium_bus          = local.private || var.public_service_bus_sku == "Premium"
  tags                 = merge({ environment = "lab", workload = "retail", "managed-by" = "terraform" }, var.tags)
  roles                = toset(["web", "orders", "profile", "payment", "history", "fulfillment"])
  image_roles          = toset(["web", "orders", "profile", "payment", "history"])
  release_images_ready = alltrue([for role in local.image_roles : contains(keys(var.image_digests), role)])
  storage_ip_rules = toset(flatten([for cidr in var.allowed_public_cidrs :
    tonumber(split("/", cidr)[1]) >= 31 ? [for host in range(pow(2, 32 - tonumber(split("/", cidr)[1]))) : cidrhost(cidr, host)] : [cidr]
  ]))
  public_data_cidrs = local.private ? [] : concat(sort(tolist(var.allowed_public_cidrs)), ["${azurerm_public_ip.egress[0].ip_address}/32"])
  cidrs = merge({ for cidr in var.allowed_public_cidrs : replace(replace(cidr, "/", "-"), ".", "-") => {
    start = cidrhost(cidr, 0)
    end   = cidrhost(cidr, -1)
    } }, local.private ? {} : {
    runtime-egress = { start = azurerm_public_ip.egress[0].ip_address, end = azurerm_public_ip.egress[0].ip_address }
  })
  web_access_rules = merge({ for index, cidr in sort(tolist(var.allowed_public_cidrs)) :
    "operator-${index}" => { cidr = cidr, priority = 100 + index }
    }, local.private ? {} : {
    runtime-egress = { cidr = "${azurerm_public_ip.egress[0].ip_address}/32", priority = 10 }
  })
}

moved {
  from = azurerm_service_plan.web
  to   = azurerm_service_plan.web[0]
}

moved {
  from = azurerm_linux_web_app.retail
  to   = azurerm_linux_web_app.retail[0]
}

moved {
  from = azurerm_linux_web_app.history
  to   = azurerm_linux_web_app.history[0]
}

moved {
  from = azurerm_cdn_frontdoor_origin.web
  to   = azurerm_cdn_frontdoor_origin.web[0]
}

moved {
  from = azurerm_cdn_frontdoor_route.web
  to   = azurerm_cdn_frontdoor_route.web[0]
}

resource "terraform_data" "approval_gates" {
  input = var.network_mode
  lifecycle {
    precondition {
      condition     = !var.provision_mysql_history || var.mysql_directory_identity_id != null
      error_message = "MySQL requires a directory identity with approved permissions; otherwise explicitly defer MySQL/history."
    }
    precondition {
      condition     = !var.enable_application_runtime || (var.provision_application_containers && var.configure_secret_bindings)
      error_message = "Runtime enablement requires reviewed images and configured secret bindings."
    }
    precondition {
      condition     = !var.enable_fulfillment || (var.enable_application_runtime && var.functions_package_sha256 != null)
      error_message = "Fulfillment requires enabled application APIs and the reviewed published Functions package hash."
    }
    precondition {
      condition     = !var.provision_application_containers || var.configure_secret_bindings
      error_message = "Application release requires the customer OIDC and mock-payment secrets to exist and their secret-scoped identity bindings to be enabled."
    }
    precondition {
      condition     = !var.provision_application_containers || local.release_images_ready
      error_message = "Container release requires reviewed web/history/orders/profile/payment image digests already pushed to ACR."
    }
    precondition {
      condition     = local.private || (length(var.allowed_public_cidrs) > 0 && length(var.aks_api_allowed_cidrs) > 0)
      error_message = "Public mode requires explicit runtime/operator egress and AKS API CIDR allowlists."
    }
    precondition {
      condition     = !var.support_enabled || (!local.private && try(var.foundry.preview_accepted && var.foundry.builtins_disabled && var.foundry.retention_approved && startswith(var.foundry.project_endpoint, "https://") && alltrue([for x in [var.foundry.agent_name, var.foundry.agent_version, var.foundry.model_deployment, var.foundry.model_name, var.foundry.model_version, var.foundry.model_sku] : length(x) > 0]), false))
      error_message = "Private mode MUST disable support until harness isolation is verified. Public support needs approved existing prompt/Copilot preview agent, exact model/version/SKU, disabled built-ins and approved retention."
    }
  }
}

resource "azurerm_resource_group" "retail" {
  name     = "${var.name}-${var.network_mode}-rg"
  location = var.location
  tags     = local.tags
}

resource "azurerm_user_assigned_identity" "service" {
  for_each            = local.roles
  name                = "${var.name}-${each.key}"
  resource_group_name = azurerm_resource_group.retail.name
  location            = var.location
  tags                = local.tags
}

resource "azurerm_log_analytics_workspace" "retail" {
  name                = "${var.name}-logs"
  resource_group_name = azurerm_resource_group.retail.name
  location            = var.location
  sku                 = "PerGB2018"
  retention_in_days   = 30
  daily_quota_gb      = 1
  tags                = local.tags
}

resource "azurerm_application_insights" "retail" {
  name                         = "${var.name}-insights"
  resource_group_name          = azurerm_resource_group.retail.name
  location                     = var.location
  workspace_id                 = azurerm_log_analytics_workspace.retail.id
  application_type             = "web"
  local_authentication_enabled = false
  tags                         = local.tags
}
