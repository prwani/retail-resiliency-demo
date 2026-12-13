mock_provider "azurerm" {
  mock_resource "azurerm_public_ip" {
    override_during = plan
    defaults = {
      id         = "/subscriptions/00000000-0000-4000-8000-000000000001/resourceGroups/mock/providers/Microsoft.Network/publicIPAddresses/egress"
      ip_address = "203.0.113.42"
    }
  }
  mock_resource "azurerm_user_assigned_identity" {
    override_during = plan
    defaults = {
      id           = "/subscriptions/00000000-0000-4000-8000-000000000001/resourceGroups/mock/providers/Microsoft.ManagedIdentity/userAssignedIdentities/mock"
      principal_id = "11111111-1111-4111-8111-111111111111"
      client_id    = "22222222-2222-4222-8222-222222222222"
      tenant_id    = "33333333-3333-4333-8333-333333333333"
    }
  }
  mock_resource "azurerm_container_app_environment" {
    defaults = {
      default_domain    = "mock.swedencentral.azurecontainerapps.io"
      static_ip_address = "10.40.4.10"
    }
  }
  mock_resource "azurerm_kubernetes_cluster" {
    defaults = {
      oidc_issuer_url = "https://swedencentral.oic.prod-aks.azure.com/tenant/issuer/"
      kubelet_identity = [{
        client_id                 = "00000000-0000-4000-8000-000000000004"
        object_id                 = "00000000-0000-4000-8000-000000000005"
        user_assigned_identity_id = "/subscriptions/00000000-0000-4000-8000-000000000001/resourceGroups/mock/providers/Microsoft.ManagedIdentity/userAssignedIdentities/kubelet"
      }]
    }
  }
}

variables {
  subscription_id             = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
  tenant_id                   = "00000000-0000-4000-8000-000000000002"
  name                        = "retailtest01"
  database_admin_object_id    = "00000000-0000-4000-8000-000000000003"
  database_admin_name         = "retail-database-admins"
  aks_admin_group_object_ids  = ["00000000-0000-4000-8000-000000000003"]
  mysql_directory_identity_id = "/subscriptions/00000000-0000-4000-8000-000000000001/resourceGroups/existing/providers/Microsoft.ManagedIdentity/userAssignedIdentities/mysql-directory"
  api_audience                = "api://retail-internal"
  api_auth_client_id          = "00000000-0000-4000-8000-000000000006"
  customer_jwt_audience       = "00000000-0000-4000-8000-000000000007"
  catalog_order_base_url      = "https://orders.retail.internal"
}


run "vm_workloads_disabled_by_default" {
  command = plan
  assert {
    condition     = length(azurerm_subnet.vm) == 0 && length(azurerm_nat_gateway.vm) == 0 && output.vm_tier.backup_vault == ""
    error_message = "The optional VM tier must create nothing unless vm_workloads enables it."
  }
}

run "vm_workloads_full_tier" {
  command = plan
  variables {
    vm_workloads = {
      loyalty           = true
      wms               = true
      ssh_public_key    = "ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAABAQDLFfprmKEA5LICyY+WwvoD3PHqePVz5IPkXHA2yESFASzPKJGOmhr1MCq4s5kxYnHfPVRbKQZZXBWJY6ROGW/qBntO6dHRzte9OVvt4TAgm4ZQPoG2U6hg1xJxUS4XZQ4q4H/QFrSZHQ91sV5U5efNxjax9uu7k/6pyybVOEBiAaZ5JA48yt/T93imDNWyO+eIHNBIqZCkcNlP3CuQ+/Jhm7TTOZKVkVDmarFcWzHlznC0YfPWaw4YpTD2k+2GFTPBbQ2AtTBXL6S50yaklCvBirJU5rkrUQqfp1WPEuDFSqnneioHtFL59vkhM1ulSGknJjSIHVOYlTDcdtQPlcX5"
      loyalty_web_count = 2
      dr                = { enabled = true, location = "norwayeast" }
    }
  }
  assert {
    condition     = length(azurerm_subnet.vm) == 6 && length(azurerm_windows_virtual_machine.vm) == 3 && length(azurerm_linux_virtual_machine.vm) == 4 && length(azurerm_backup_protected_vm.vm) == 5
    error_message = "Expected 6 VM subnets, 3 Windows (2 web + SQL), 4 Linux VMs and backup for the five primary VMs."
  }
}

run "vm_names_real_prefix_nsretailb8fa09" {
  command = plan
  variables {
    name = "nsretailb8fa09"
    vm_workloads = {
      loyalty           = true
      wms               = true
      ssh_public_key    = "ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAABAQDLFfprmKEA5LICyY+WwvoD3PHqePVz5IPkXHA2yESFASzPKJGOmhr1MCq4s5kxYnHfPVRbKQZZXBWJY6ROGW/qBntO6dHRzte9OVvt4TAgm4ZQPoG2U6hg1xJxUS4XZQ4q4H/QFrSZHQ91sV5U5efNxjax9uu7k/6pyybVOEBiAaZ5JA48yt/T93imDNWyO+eIHNBIqZCkcNlP3CuQ+/Jhm7TTOZKVkVDmarFcWzHlznC0YfPWaw4YpTD2k+2GFTPBbQ2AtTBXL6S50yaklCvBirJU5rkrUQqfp1WPEuDFSqnneioHtFL59vkhM1ulSGknJjSIHVOYlTDcdtQPlcX5"
      loyalty_web_count = 2
      dr                = { enabled = true, location = "norwayeast" }
    }
  }
  assert {
    condition     = alltrue([for k, v in azurerm_windows_virtual_machine.vm : length(v.computer_name) <= 15 && !endswith(v.computer_name, "-")]) && length(distinct([for k, v in azurerm_windows_virtual_machine.vm : v.computer_name])) == 3
    error_message = "Windows computer names must be <=15 chars, not end with a dash, and be unique."
  }
  assert {
    condition     = alltrue([for k, v in azurerm_linux_virtual_machine.vm : length(v.computer_name) <= 63 && !endswith(v.computer_name, "-")]) && alltrue([for k, v in azurerm_key_vault.vm : length(v.name) <= 24])
    error_message = "Linux hostnames must be <=63 chars and vault names <=24 chars."
  }
}

run "vm_names_real_prefix_retailbcp01" {
  command = plan
  variables {
    name = "retailbcp01"
    vm_workloads = {
      loyalty           = true
      wms               = true
      ssh_public_key    = "ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAABAQDLFfprmKEA5LICyY+WwvoD3PHqePVz5IPkXHA2yESFASzPKJGOmhr1MCq4s5kxYnHfPVRbKQZZXBWJY6ROGW/qBntO6dHRzte9OVvt4TAgm4ZQPoG2U6hg1xJxUS4XZQ4q4H/QFrSZHQ91sV5U5efNxjax9uu7k/6pyybVOEBiAaZ5JA48yt/T93imDNWyO+eIHNBIqZCkcNlP3CuQ+/Jhm7TTOZKVkVDmarFcWzHlznC0YfPWaw4YpTD2k+2GFTPBbQ2AtTBXL6S50yaklCvBirJU5rkrUQqfp1WPEuDFSqnneioHtFL59vkhM1ulSGknJjSIHVOYlTDcdtQPlcX5"
      loyalty_web_count = 2
      dr                = { enabled = true, location = "norwayeast" }
    }
  }
  assert {
    condition     = alltrue([for k, v in azurerm_windows_virtual_machine.vm : length(v.computer_name) <= 15 && !endswith(v.computer_name, "-")]) && length(distinct([for k, v in azurerm_windows_virtual_machine.vm : v.computer_name])) == 3
    error_message = "Windows computer names must be <=15 chars, not end with a dash, and be unique."
  }
  assert {
    condition     = alltrue([for k, v in azurerm_key_vault.vm : length(v.name) <= 24])
    error_message = "Vault names must be <=24 chars."
  }
  assert {
    condition     = azurerm_windows_virtual_machine.vm["lyw0"].computer_name == "retailbcp01-lyw" && azurerm_windows_virtual_machine.vm["lysql"].computer_name == "retailbcp01-lys" && azurerm_windows_virtual_machine.vm["lyw1"].computer_name == "retailbcp01lyw1"
    error_message = "Existing Bicep-deployed VMs keep their immutable computerName; replicas use the compact form."
  }
  assert {
    condition     = alltrue([for k, v in azurerm_windows_virtual_machine.vm : v.identity[0].type == "SystemAssigned, UserAssigned"])
    error_message = "Windows VMs need a system identity for AADLoginForWindows."
  }
}

run "vm_workloads_reject_public_mode" {
  command = plan
  variables {
    network_mode          = "public"
    allowed_public_cidrs  = ["203.0.113.0/24"]
    aks_api_allowed_cidrs = ["203.0.113.0/24"]
    vm_workloads          = { loyalty = true }
  }
  expect_failures = [var.vm_workloads]
}
