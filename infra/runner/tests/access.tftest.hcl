mock_provider "azurerm" {
  mock_data "azurerm_storage_account" {
    defaults = { id = "/subscriptions/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa/resourceGroups/state/providers/Microsoft.Storage/storageAccounts/retailstate" }
  }
  mock_resource "azurerm_resource_group" {
    defaults = { id = "/subscriptions/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa/resourceGroups/runner" }
  }
  mock_resource "azurerm_virtual_network" {
    defaults = { id = "/subscriptions/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa/resourceGroups/runner/providers/Microsoft.Network/virtualNetworks/runner" }
  }
  mock_resource "azurerm_subnet" {
    defaults = { id = "/subscriptions/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa/resourceGroups/runner/providers/Microsoft.Network/virtualNetworks/runner/subnets/runner" }
  }
  mock_resource "azurerm_network_security_group" {
    defaults = { id = "/subscriptions/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa/resourceGroups/runner/providers/Microsoft.Network/networkSecurityGroups/runner" }
  }
  mock_resource "azurerm_public_ip" {
    defaults = { id = "/subscriptions/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa/resourceGroups/runner/providers/Microsoft.Network/publicIPAddresses/egress" }
  }
  mock_resource "azurerm_nat_gateway" {
    defaults = { id = "/subscriptions/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa/resourceGroups/runner/providers/Microsoft.Network/natGateways/egress" }
  }
  mock_resource "azurerm_private_dns_zone" {
    defaults = { id = "/subscriptions/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa/resourceGroups/runner/providers/Microsoft.Network/privateDnsZones/privatelink.blob.core.windows.net" }
  }
  mock_resource "azurerm_network_interface" {
    defaults = { id = "/subscriptions/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa/resourceGroups/runner/providers/Microsoft.Network/networkInterfaces/runner" }
  }
  mock_resource "azurerm_linux_virtual_machine" {
    defaults = {
      identity = [{
        type         = "SystemAssigned"
        principal_id = "00000000-0000-4000-8000-000000000003"
        tenant_id    = "00000000-0000-4000-8000-000000000002"
        identity_ids = []
      }]
    }
  }
}

variables {
  subscription_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
  tenant_id       = "00000000-0000-4000-8000-000000000002"
  ssh_public_key  = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIMx0oaOYG4v0MRKQl4BZMVVJ05SbUiHUbPOi9EbMg8tp"
  image_version   = "24.04.202611010"
}

run "idle_runner_has_no_deployment_roles" {
  command = plan
  assert {
    condition     = length(azurerm_role_assignment.state) == 0 && length(azurerm_role_assignment.workload) == 0 && length(azurerm_role_assignment.network) == 0 && length(azurerm_role_assignment.dns) == 0
    error_message = "Idle runners must not recreate temporary deployment permissions."
  }
}

run "approved_maintenance_requires_explicit_opt_in" {
  command = plan
  variables {
    enable_deployment_access = true
  }
  assert {
    condition     = length(azurerm_role_assignment.state) == 1 && length(azurerm_role_assignment.workload) == 1 && length(azurerm_role_assignment.network) == 1 && length(azurerm_role_assignment.dns) == 1
    error_message = "Approved maintenance must explicitly select all four bounded operator roles."
  }
}
