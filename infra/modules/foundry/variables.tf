terraform {
  required_version = ">= 1.11, < 2.0"
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = ">= 4.81, < 5.0"
    }
  }
}

variable "enabled" {
  type    = bool
  default = false
}

variable "preparation_accepted" {
  description = "Acceptance of the preview/basic managed-state infrastructure design, not runtime or apply authorization."
  type        = bool
  default     = false
  validation {
    condition     = !var.enabled || var.preparation_accepted
    error_message = "Enabled Foundry infrastructure requires explicit acceptance of the preview/basic managed-state design."
  }
}

variable "network_mode" {
  type = string
  validation {
    condition     = !var.enabled || var.network_mode == "private"
    error_message = "This Foundry infrastructure stage supports private mode only."
  }
}

variable "name" {
  type = string
}

variable "location" {
  type = string
  validation {
    condition     = !var.enabled || var.location == "swedencentral"
    error_message = "Only the reviewed Sweden Central region is supported by this proposal."
  }
}

variable "resource_group_name" {
  type = string
}

variable "virtual_network_id" {
  type = string
}

variable "endpoint_subnet_id" {
  type = string
}

variable "runner_virtual_network_id" {
  type    = string
  default = null
}

variable "web_principal_id" {
  type = string
}

variable "governance_workspace_id" {
  description = "Existing MCAPS workspace required by account/project diagnostic policies; do not redirect or exempt."
  type        = string
}

variable "model_sku" {
  type    = string
  default = "GlobalStandard"
  validation {
    condition     = contains(["Standard", "DataZoneStandard", "GlobalStandard"], var.model_sku)
    error_message = "Use an explicitly approved consumption deployment SKU; provisioned/batch capacity is outside this scope."
  }
}

variable "model_capacity" {
  description = "GPT-5.1 units of 1,000 TPM. Keep the initial lab proposal between 1 and 10 units."
  type        = number
  default     = 10
  validation {
    condition     = var.model_capacity >= 1 && var.model_capacity <= 10 && floor(var.model_capacity) == var.model_capacity
    error_message = "Initial GPT-5.1 capacity must be an integer between 1 and 10 (1,000-10,000 TPM)."
  }
}

variable "tags" {
  type    = map(string)
  default = {}
}
