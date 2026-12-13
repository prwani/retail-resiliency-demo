# DR drill client simulator runner (ACI + Azure Files), Terraform parity with ../../infra-bicep/simulator-runner.bicep.
# Standalone root module; NOT applied by any script. Use a local or approved remote backend of your choice.
terraform {
  required_version = ">= 1.11, < 2.0"
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = ">= 4.81, < 5.0"
    }
  }
}

provider "azurerm" {
  features {}
  subscription_id                 = var.subscription_id
  resource_provider_registrations = "none"
}

variable "subscription_id" { type = string }
variable "resource_group_name" { type = string }
variable "name" {
  type        = string
  description = "Lowercase alphanumeric prefix, 6-14 chars."
  validation {
    condition     = can(regex("^[a-z0-9]{6,14}$", var.name))
    error_message = "name must be 6-14 lowercase alphanumeric characters."
  }
}
variable "location" {
  type        = string
  default     = "norwayeast"
  description = "Runner region; must differ from the region being failed over."
}
variable "acr_name" { type = string }
variable "acr_resource_group" { type = string }
variable "image_tag" {
  type    = string
  default = "retail-sim:1"
}
variable "base_url" { type = string }
variable "run_id" { type = string }
variable "phase" {
  type    = string
  default = "baseline"
  validation {
    condition     = contains(["baseline", "during-drill", "post-failback"], var.phase)
    error_message = "phase must be baseline, during-drill or post-failback."
  }
}
variable "users" {
  type    = number
  default = 5
}
variable "duration_seconds" {
  type    = number
  default = 86400
}
variable "think_seconds" {
  type    = number
  default = 20
}
variable "ramp_seconds" {
  type    = number
  default = 120
}
variable "browser" {
  type    = string
  default = "firefox"
  validation {
    condition     = contains(["chromium", "firefox"], var.browser)
    error_message = "browser must be chromium or firefox."
  }
}
variable "storage_state_users" {
  type    = number
  default = 0
}
variable "appinsights_connection_string" {
  type      = string
  default   = ""
  sensitive = true
}

data "azurerm_container_registry" "acr" {
  name                = var.acr_name
  resource_group_name = var.acr_resource_group
}

resource "azurerm_user_assigned_identity" "sim" {
  name                = "${var.name}-sim-id"
  resource_group_name = var.resource_group_name
  location            = var.location
}

resource "azurerm_role_assignment" "acr_pull" {
  scope                = data.azurerm_container_registry.acr.id
  role_definition_name = "AcrPull"
  principal_id         = azurerm_user_assigned_identity.sim.principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_storage_account" "sim" {
  name                     = "${var.name}sim"
  resource_group_name      = var.resource_group_name
  location                 = var.location
  account_tier             = "Standard"
  account_replication_type = "LRS"
  min_tls_version          = "TLS1_2"
  # ACI Azure Files volumes can only mount with the account key (read from state at apply time, never in source).
  shared_access_key_enabled       = true
  allow_nested_items_to_be_public = false
}

resource "azurerm_storage_share" "data" {
  name               = "data"
  storage_account_id = azurerm_storage_account.sim.id
  quota              = 5
}

resource "azurerm_storage_share" "secrets" {
  name               = "secrets"
  storage_account_id = azurerm_storage_account.sim.id
  quota              = 1
}

locals {
  base_env = {
    SIM_BASE_URL   = var.base_url
    SIM_RUN_ID     = var.run_id
    SIM_PHASE      = var.phase
    SIM_USERS      = tostring(var.users)
    SIM_DURATION   = tostring(var.duration_seconds)
    SIM_THINK      = tostring(var.think_seconds)
    SIM_RAMP       = tostring(var.ramp_seconds)
    SIM_BROWSER    = var.browser
    SIM_OUT        = "/data/runs"
    SIM_USERS_FILE = "/secrets/users.json"
  }
  storage_state_env = { for i in range(var.storage_state_users) : "SIM_USER_${i + 1}_STORAGE_STATE" => "/secrets/user${i + 1}.json" }
  insights_env      = var.appinsights_connection_string == "" ? {} : { SIM_APPINSIGHTS = "true" }
  insights_secret   = var.appinsights_connection_string == "" ? {} : { SIM_APPINSIGHTS_CONNECTION_STRING = var.appinsights_connection_string }
}

resource "azurerm_container_group" "sim" {
  name                = "${var.name}-sim"
  resource_group_name = var.resource_group_name
  location            = var.location
  os_type             = "Linux"
  restart_policy      = "OnFailure"

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.sim.id]
  }

  image_registry_credential {
    server                    = data.azurerm_container_registry.acr.login_server
    user_assigned_identity_id = azurerm_user_assigned_identity.sim.id
  }

  container {
    name   = "simulator"
    image  = "${data.azurerm_container_registry.acr.login_server}/${var.image_tag}"
    cpu    = max(2, var.users)
    memory = max(4, var.users * 1.5 + 1)

    environment_variables        = merge(local.base_env, local.storage_state_env, local.insights_env)
    secure_environment_variables = local.insights_secret

    volume {
      name                 = "data"
      mount_path           = "/data"
      share_name           = azurerm_storage_share.data.name
      storage_account_name = azurerm_storage_account.sim.name
      storage_account_key  = azurerm_storage_account.sim.primary_access_key
    }
    volume {
      name                 = "secrets"
      mount_path           = "/secrets"
      read_only            = true
      share_name           = azurerm_storage_share.secrets.name
      storage_account_name = azurerm_storage_account.sim.name
      storage_account_key  = azurerm_storage_account.sim.primary_access_key
    }
  }

  depends_on = [azurerm_role_assignment.acr_pull]
}

output "container_group" { value = azurerm_container_group.sim.name }
output "storage_account" { value = azurerm_storage_account.sim.name }
