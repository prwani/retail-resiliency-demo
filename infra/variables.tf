variable "subscription_id" {
  description = "User-designated intended target only, NOT permission to deploy; validation does not authenticate to Azure."
  type        = string
  validation {
    condition     = can(regex("^[0-9a-fA-F]{8}-([0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$", var.subscription_id))
    error_message = "Set subscription_id to the user-designated intended subscription GUID (supplied via local tfvars). This is not deployment approval."
  }
}

variable "tenant_id" {
  description = "Entra tenant for all workload identities."
  type        = string
}

variable "name" {
  description = "Globally unique lowercase alphanumeric resource prefix, 6-14 characters."
  type        = string
  validation {
    condition     = can(regex("^[a-z][a-z0-9]{5,13}$", var.name))
    error_message = "Use 6-14 lowercase alphanumeric characters starting with a letter."
  }
}

variable "location" {
  type    = string
  default = "swedencentral"
}

variable "network_mode" {
  description = "Private retail backends by default; public requires an explicit egress CIDR allowlist."
  type        = string
  default     = "private"
  validation {
    condition     = contains(["private", "public"], var.network_mode)
    error_message = "network_mode must be private or public."
  }
}

variable "public_service_bus_sku" {
  description = "Public lab messaging: Standard uses Entra authorization without an IP firewall; Premium adds network ACLs. Private mode always uses Premium."
  type        = string
  default     = "Standard"
  validation {
    condition     = contains(["Standard", "Premium"], var.public_service_bus_sku)
    error_message = "Public Service Bus must use Standard or Premium; Basic lacks the required duplicate detection."
  }
}

variable "web_plan_sku" {
  description = "App Service lab capacity choice; regional capacity fallback requires separate incremental cost approval."
  type        = string
  default     = "B1"
  validation {
    condition     = contains(["B1", "B2", "S1", "P0v3"], var.web_plan_sku)
    error_message = "Use the reviewed B1 baseline or an approved B2, S1 or P0v3 capacity fallback."
  }
}

variable "provision_web_tier" {
  description = "Defer App Service and its Front Door origin when regional capacity is unavailable; backend infrastructure remains deployable."
  type        = bool
  default     = true
}

variable "enable_application_runtime" {
  description = "Enable web/history only after reviewed images, secrets, database principals/schema and internal TLS are ready."
  type        = bool
  default     = false
}

variable "enable_fulfillment" {
  description = "Enable Functions triggers only after package publication and application readiness. The host can run for private publication with triggers disabled. Keep false during baseline dataset loads."
  type        = bool
  default     = false
}

variable "functions_package_sha256" {
  description = "Reviewed published Functions ZIP hash; not proof of publication by itself."
  type        = string
  default     = null
  validation {
    condition     = var.functions_package_sha256 == null ? true : can(regex("^[a-f0-9]{64}$", var.functions_package_sha256))
    error_message = "Supply a lowercase SHA256 for the reviewed Functions package."
  }
}

variable "internal_ca_certificate" {
  description = "Optional public PEM root certificate for internal orders HTTPS. Never a private key. System public roots remain trusted."
  type        = string
  default     = ""
  validation {
    condition     = var.internal_ca_certificate == "" || (strcontains(var.internal_ca_certificate, "-----BEGIN CERTIFICATE-----") && !strcontains(var.internal_ca_certificate, "PRIVATE KEY"))
    error_message = "Use a public PEM certificate, never TLS private key material."
  }
}

variable "allowed_public_cidrs" {
  description = "Approved public IPv4 egress ranges for operators AND runtimes. No AzureServices/0.0.0.0 bypass."
  type        = set(string)
  default     = []
  validation {
    condition = alltrue([for cidr in var.allowed_public_cidrs :
      can(cidrnetmask(cidr)) && try(tonumber(split("/", cidr)[1]) >= 24, false) &&
      !startswith(cidr, "0.") && !startswith(cidr, "10.") && !startswith(cidr, "127.") &&
      !startswith(cidr, "192.168.") && !can(regex("^172\\.(1[6-9]|2[0-9]|3[01])\\.", cidr))
    ])
    error_message = "Supply explicit public IPv4 CIDRs /24 or narrower; unrestricted/private ranges are forbidden."
  }
}

variable "database_admin_object_id" {
  description = "Existing Entra administrator group object ID, not a password or application client ID."
  type        = string
}

variable "database_admin_name" {
  description = "Display name of the existing Entra database administrators group."
  type        = string
}

variable "aks_admin_group_object_ids" {
  description = "Existing Entra groups for AKS administration; local accounts are disabled."
  type        = set(string)
  validation {
    condition     = length(var.aks_admin_group_object_ids) > 0
    error_message = "At least one explicit AKS administration group is required."
  }
}

variable "aks_api_allowed_cidrs" {
  description = "Public AKS API administration allowlist. Private API has no public FQDN."
  type        = set(string)
  default     = []
  validation {
    condition     = alltrue([for cidr in var.aks_api_allowed_cidrs : can(cidrnetmask(cidr)) && try(tonumber(split("/", cidr)[1]) >= 24, false)])
    error_message = "Use IPv4 CIDRs /24 or narrower."
  }
}

variable "api_audience" {
  description = "Approved service-to-service Entra application audience; customer OIDC is a separate gate."
  type        = string
}

variable "api_auth_client_id" {
  description = "Existing internal API app-registration client ID for bearer-only history EasyAuth."
  type        = string
  validation {
    condition     = can(regex("^[0-9a-fA-F-]{36}$", var.api_auth_client_id))
    error_message = "Supply the existing internal API application client ID."
  }
}

variable "api_scope" {
  description = "Explicit internal API token scope when its application URI differs from the JWT audience."
  type        = string
  default     = null
  validation {
    condition     = var.api_scope == null ? true : endswith(var.api_scope, "/.default")
    error_message = "Managed-identity calls require the approved API application /.default scope."
  }
}

variable "customer_jwt_audience" {
  description = "Existing customer OIDC app client ID; browser consumes its ID token. Issuer is the explicit Entra tenant v2 endpoint."
  type        = string
  validation {
    condition     = can(regex("^[0-9a-fA-F-]{36}$", var.customer_jwt_audience))
    error_message = "The BFF ID-token audience must be the existing OIDC application client ID."
  }
}

variable "customer_oidc_secret_name" {
  description = "Operator-provisioned Key Vault secret holding the existing customer app registration's client secret; never its value."
  type        = string
  default     = "retail-bff-oidc-client-secret"
  validation {
    condition     = can(regex("^[a-zA-Z0-9-]{1,127}$", var.customer_oidc_secret_name)) && var.customer_oidc_secret_name != "mock-merchant-signing-key"
    error_message = "Use a separate valid Key Vault secret name, not the payment signing secret."
  }
}

variable "customer_external_id_tenant_id" {
  description = "Entra External ID (customers) tenant ID. Null keeps workforce-Entra customer sign-in; set it to switch customer sign-in (email+password) to External ID."
  type        = string
  default     = null
  validation {
    condition     = var.customer_external_id_tenant_id == null || can(regex("^[0-9a-fA-F-]{36}$", var.customer_external_id_tenant_id))
    error_message = "Use the External ID tenant GUID."
  }
}

variable "customer_auth_mode" {
  description = "entra (default) keeps EasyAuth/Entra customer sign-in; local enables app-native email+password accounts with signed cookie sessions and removes web EasyAuth."
  type        = string
  default     = "entra"
  validation {
    condition     = contains(["entra", "local"], var.customer_auth_mode)
    error_message = "customer_auth_mode must be entra or local."
  }
}

variable "customer_session_secret_name" {
  description = "Operator-provisioned Key Vault secret (>=32 chars) that signs local session cookies; never its value. Used only when customer_auth_mode is local."
  type        = string
  default     = "retail-session-signing-key"
  validation {
    condition     = can(regex("^[a-zA-Z0-9-]{1,127}$", var.customer_session_secret_name)) && !contains(["mock-merchant-signing-key", var.customer_oidc_secret_name], var.customer_session_secret_name)
    error_message = "Use a separate valid Key Vault secret name."
  }
}

variable "configure_secret_bindings" {
  description = "False for vault bootstrap; enable only after the two named secrets exist, to create secret-scoped RBAC."
  type        = bool
  default     = false
}

variable "mysql_directory_identity_id" {
  description = "Existing UAMI with approved Graph User.Read.All, GroupMember.Read.All, Application.Read.All permissions. Not granted by this stack."
  type        = string
  default     = null
}

variable "provision_mysql_history" {
  description = "Defer MySQL/history when approved directory permissions are unavailable; never substitute database passwords."
  type        = bool
  default     = true
}

variable "runner_virtual_network_id" {
  description = "Optional private deployment runner VNet to peer and link to workload private DNS."
  type        = string
  default     = null
}

variable "sql_max_size_gb" {
  description = "Explicit S0 capacity ceiling, not a measured dataset fit. Reassess storage/backup costs before bulk loads."
  type        = number
  default     = 10
  validation {
    condition     = var.sql_max_size_gb >= 1 && var.sql_max_size_gb <= 250 && floor(var.sql_max_size_gb) == var.sql_max_size_gb
    error_message = "The selected S0 ceiling must be an integer from 1 to 250 GiB."
  }
}

variable "postgres_storage_gb" {
  description = "Profiles storage capacity; changing the 32 GiB baseline requires revised sizing/cost approval."
  type        = number
  default     = 32
  validation {
    condition     = var.postgres_storage_gb >= 32 && var.postgres_storage_gb <= 1024 && floor(var.postgres_storage_gb) == var.postgres_storage_gb
    error_message = "Use an explicit integer capacity between 32 and 1024 GiB; larger SKUs need separate review."
  }
}

variable "mysql_storage_gb" {
  description = "History initial capacity; Azure storage autogrow can increase usage/cost and cannot be treated as a fixed-cost cap."
  type        = number
  default     = 32
  validation {
    condition     = var.mysql_storage_gb >= 32 && var.mysql_storage_gb <= 1024 && floor(var.mysql_storage_gb) == var.mysql_storage_gb
    error_message = "Use an explicit integer capacity between 32 and 1024 GiB; larger SKUs need separate review."
  }
}

variable "catalog_order_base_url" {
  description = "Planned internal AKS ingress HTTPS URL with a resolvable private DNS name and trusted TLS certificate."
  type        = string
  validation {
    condition     = can(regex("^https://[a-z0-9]+([.-][a-z0-9]+)+$", var.catalog_order_base_url))
    error_message = "Use an exact lowercase internal HTTPS DNS origin, without a port, path, query or credentials."
  }

}

variable "image_digests" {
  description = "Prebuilt reviewed image digests already present in ACR; bootstrap images are never substituted."
  type        = map(string)
  default     = {}
  validation {
    condition     = alltrue([for digest in values(var.image_digests) : can(regex("^sha256:[a-f0-9]{64}$", digest))])
    error_message = "Supply a reviewed sha256 digest for every container role."
  }
}

variable "provision_application_containers" {
  description = "Leave false during infrastructure preparation. True requires a separately approved application release."
  type        = bool
  default     = false
}

variable "support_enabled" {
  type    = bool
  default = false
}

variable "provision_foundry_infrastructure" {
  description = "Separate approved infrastructure stage only; never enables support or publishes an agent."
  type        = bool
  default     = false
}

variable "foundry_infrastructure" {
  description = "Unapproved Sweden Central basic BYOVNet proposal. Explicit acceptance is required before planning creation."
  type = object({
    preparation_accepted = optional(bool, false)
    model_sku            = optional(string, "GlobalStandard")
    model_capacity       = optional(number, 10)
  })
  default = {}
}

variable "foundry" {
  description = "Existing approved saved PROMPT agent with microsoft_copilot_preview harness; no agent/model is created."
  type = object({
    project_endpoint    = string
    project_resource_id = string
    agent_name          = string
    agent_version       = string
    model_deployment    = string
    model_name          = string
    model_version       = string
    model_sku           = string
    preview_accepted    = bool
    builtins_disabled   = bool
    retention_approved  = bool
  })
  default = null
}

variable "custom_domain" {
  description = "Optional new public zone + Front Door hostname; registration/delegation and validation remain manual."
  type = object({
    zone_name = string
    host_name = string
  })
  default = null
}

variable "dr_cosmos_secondary_location" {
  description = "DR: second Cosmos region (Tier 1, enables automatic failover). Empty disables DR. Mirrors Bicep dr.cosmos_secondary_location."
  type        = string
  default     = ""
}

variable "tags" {
  type    = map(string)
  default = {}
}

variable "loyalty_events_queue" {
  description = "Service Bus queue that the outbox relay also publishes order events to (the loyalty-events queue from vm_workloads). Empty disables it."
  type        = string
  default     = ""
}

variable "vm_workloads" {
  description = "Optional VM tiers for Azure Site Recovery (private mode only, off by default): Loyalty (Windows web + SQL VMs) and WMS (Linux app + PostgreSQL VMs), plus an optional DR region (WMS warm standby + ASR scaffolding). Mirrors the Bicep vm_workloads parameter."
  type = object({
    loyalty           = optional(bool, false)
    wms               = optional(bool, false)
    ssh_public_key    = optional(string, "")
    zone              = optional(string, "")
    loyalty_web_size  = optional(string, "Standard_D2s_v5")
    loyalty_sql_size  = optional(string, "Standard_D4s_v5")
    wms_app_size      = optional(string, "Standard_D2s_v5")
    wms_db_size       = optional(string, "Standard_D4s_v5")
    loyalty_web_count = optional(number, 1)
    wms_image         = optional(string, "wms:1.0.0")
    standby_cidr      = optional(string, "10.41.13.96/27")
    dr = optional(object({
      enabled                = optional(bool, false)
      location               = optional(string, "")
      app_running            = optional(bool, true)
      db_size                = optional(string, "Standard_D2s_v5")
      app_size               = optional(string, "Standard_B2s")
      asr                    = optional(bool, true)
      app_consistent_minutes = optional(number, 240)
      recovery_point_hours   = optional(number, 24)
    }), {})
  })
  default = {}
  validation {
    condition     = var.network_mode == "private" || !(var.vm_workloads.loyalty || var.vm_workloads.wms)
    error_message = "VM workloads are supported in private network mode only."
  }
  validation {
    condition     = !var.vm_workloads.wms || length(var.vm_workloads.ssh_public_key) > 0
    error_message = "WMS VMs require ssh_public_key (a public key, never a private key)."
  }
  validation {
    condition     = contains(["", "1", "2", "3"], var.vm_workloads.zone) && var.vm_workloads.loyalty_web_count >= 1
    error_message = "zone must be empty or 1-3 and loyalty_web_count at least 1."
  }
  validation {
    condition     = !var.vm_workloads.dr.enabled || length(var.vm_workloads.dr.location) > 0
    error_message = "vm_workloads.dr.location is required when dr.enabled is true."
  }
}
