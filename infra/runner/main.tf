terraform {
  required_version = ">= 1.11, < 2.0"
  backend "local" {}
  required_providers {
    azurerm = { source = "hashicorp/azurerm", version = "~> 4.0" }
  }
}

provider "azurerm" {
  features {}
  subscription_id                 = var.subscription_id
  tenant_id                       = var.tenant_id
  resource_provider_registrations = "none"
}

variable "subscription_id" { type = string }
variable "tenant_id" { type = string }
variable "ssh_public_key" { type = string }
variable "vm_size" {
  type    = string
  default = "Standard_D2as_v5"
}
variable "image_version" { type = string }
variable "enable_deployment_access" {
  type        = bool
  default     = false
  description = "Temporary operator deployment access; enable only for an approved maintenance window and revoke afterwards."
}

locals {
  tags = { environment = "lab", workload = "retail", purpose = "private-deployment-runner", managed-by = "terraform" }
}

data "azurerm_storage_account" "state" {
  name                = "nsretailb8fa09state"
  resource_group_name = "nsretailb8fa09-state-rg"
}

resource "azurerm_resource_group" "runner" {
  name     = "nsretailb8fa09-runner-rg"
  location = "swedencentral"
  tags     = local.tags
}

resource "azurerm_resource_group" "workload" {
  name     = "nsretailb8fa09-private-rg"
  location = "swedencentral"
  tags     = merge(local.tags, { purpose = "synthetic-retail-test" })
}

resource "azurerm_virtual_network" "runner" {
  name                = "retail-runner-vnet"
  resource_group_name = azurerm_resource_group.runner.name
  location            = azurerm_resource_group.runner.location
  address_space       = ["10.41.0.0/16"]
  tags                = local.tags
}

resource "azurerm_subnet" "runner" {
  name                            = "runner"
  resource_group_name             = azurerm_resource_group.runner.name
  virtual_network_name            = azurerm_virtual_network.runner.name
  address_prefixes                = ["10.41.0.0/24"]
  default_outbound_access_enabled = false
}

resource "azurerm_network_security_group" "runner" {
  name                = "retail-runner-nsg"
  resource_group_name = azurerm_resource_group.runner.name
  location            = azurerm_resource_group.runner.location
  tags                = local.tags
  security_rule {
    name                       = "deny-all-inbound"
    priority                   = 100
    direction                  = "Inbound"
    access                     = "Deny"
    protocol                   = "*"
    source_port_range          = "*"
    destination_port_range     = "*"
    source_address_prefix      = "*"
    destination_address_prefix = "*"
  }
}

resource "azurerm_subnet_network_security_group_association" "runner" {
  subnet_id                 = azurerm_subnet.runner.id
  network_security_group_id = azurerm_network_security_group.runner.id
}

resource "azurerm_public_ip" "egress" {
  name                = "retail-runner-egress"
  resource_group_name = azurerm_resource_group.runner.name
  location            = azurerm_resource_group.runner.location
  allocation_method   = "Static"
  sku                 = "Standard"
  ip_tags             = { FirstPartyUsage = "/Unprivileged" }
  tags                = local.tags
}

resource "azurerm_nat_gateway" "runner" {
  name                = "retail-runner-egress"
  resource_group_name = azurerm_resource_group.runner.name
  location            = azurerm_resource_group.runner.location
  sku_name            = "Standard"
  tags                = local.tags
}

resource "azurerm_nat_gateway_public_ip_association" "runner" {
  nat_gateway_id       = azurerm_nat_gateway.runner.id
  public_ip_address_id = azurerm_public_ip.egress.id
}

resource "azurerm_subnet_nat_gateway_association" "runner" {
  subnet_id      = azurerm_subnet.runner.id
  nat_gateway_id = azurerm_nat_gateway.runner.id
  depends_on     = [azurerm_nat_gateway_public_ip_association.runner]
}

resource "azurerm_private_dns_zone" "state" {
  name                = "privatelink.blob.core.windows.net"
  resource_group_name = azurerm_resource_group.runner.name
  tags                = local.tags
}

resource "azurerm_private_dns_zone_virtual_network_link" "state" {
  name                  = "runner-state"
  resource_group_name   = azurerm_resource_group.runner.name
  private_dns_zone_name = azurerm_private_dns_zone.state.name
  virtual_network_id    = azurerm_virtual_network.runner.id
  registration_enabled  = false
}

resource "azurerm_private_endpoint" "state" {
  name                = "retail-state-pe"
  resource_group_name = azurerm_resource_group.runner.name
  location            = azurerm_resource_group.runner.location
  subnet_id           = azurerm_subnet.runner.id
  tags                = local.tags
  private_service_connection {
    name                           = "state"
    private_connection_resource_id = data.azurerm_storage_account.state.id
    subresource_names              = ["blob"]
    is_manual_connection           = false
  }
  private_dns_zone_group {
    name                 = "state"
    private_dns_zone_ids = [azurerm_private_dns_zone.state.id]
  }
}

resource "azurerm_network_interface" "runner" {
  name                = "retail-runner-nic"
  resource_group_name = azurerm_resource_group.runner.name
  location            = azurerm_resource_group.runner.location
  tags                = local.tags
  ip_configuration {
    name                          = "private"
    subnet_id                     = azurerm_subnet.runner.id
    private_ip_address_allocation = "Dynamic"
  }
}

resource "azurerm_linux_virtual_machine" "runner" {
  name                            = "retail-runner"
  resource_group_name             = azurerm_resource_group.runner.name
  location                        = azurerm_resource_group.runner.location
  size                            = var.vm_size
  admin_username                  = "retailrunner"
  network_interface_ids           = [azurerm_network_interface.runner.id]
  disable_password_authentication = true
  secure_boot_enabled             = true
  vtpm_enabled                    = true
  tags                            = local.tags
  identity { type = "SystemAssigned" }
  admin_ssh_key {
    username   = "retailrunner"
    public_key = var.ssh_public_key
  }
  os_disk {
    caching              = "ReadWrite"
    storage_account_type = "StandardSSD_LRS"
    disk_size_gb         = 32
  }
  source_image_reference {
    publisher = "Canonical"
    offer     = "ubuntu-24_04-lts"
    sku       = "server"
    version   = var.image_version
  }
  depends_on = [azurerm_subnet_nat_gateway_association.runner]
}

resource "azurerm_role_assignment" "state" {
  count                = var.enable_deployment_access ? 1 : 0
  scope                = data.azurerm_storage_account.state.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = azurerm_linux_virtual_machine.runner.identity[0].principal_id
}

resource "azurerm_role_assignment" "workload" {
  count                = var.enable_deployment_access ? 1 : 0
  scope                = azurerm_resource_group.workload.id
  role_definition_name = "Owner"
  principal_id         = azurerm_linux_virtual_machine.runner.identity[0].principal_id
}

resource "azurerm_role_assignment" "network" {
  count                = var.enable_deployment_access ? 1 : 0
  scope                = azurerm_virtual_network.runner.id
  role_definition_name = "Network Contributor"
  principal_id         = azurerm_linux_virtual_machine.runner.identity[0].principal_id
}

resource "azurerm_role_assignment" "dns" {
  count                = var.enable_deployment_access ? 1 : 0
  scope                = azurerm_private_dns_zone.state.id
  role_definition_name = "Private DNS Zone Contributor"
  principal_id         = azurerm_linux_virtual_machine.runner.identity[0].principal_id
}

output "runner_identity" { value = azurerm_linux_virtual_machine.runner.identity[0].principal_id }
output "runner_vnet_id" { value = azurerm_virtual_network.runner.id }
output "workload_group_id" { value = azurerm_resource_group.workload.id }
