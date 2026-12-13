resource "azurerm_cdn_frontdoor_profile" "retail" {
  name                = "${var.name}-edge"
  resource_group_name = azurerm_resource_group.retail.name
  sku_name            = "Premium_AzureFrontDoor"
  tags                = local.tags
}

resource "azurerm_cdn_frontdoor_endpoint" "retail" {
  name                     = "${var.name}-edge"
  cdn_frontdoor_profile_id = azurerm_cdn_frontdoor_profile.retail.id
  tags                     = local.tags
}

resource "azurerm_cdn_frontdoor_origin_group" "web" {
  name                     = "web"
  cdn_frontdoor_profile_id = azurerm_cdn_frontdoor_profile.retail.id
  session_affinity_enabled = false
  load_balancing {
    sample_size                 = 4
    successful_samples_required = 3
  }
  health_probe {
    interval_in_seconds = 60
    path                = "/healthz"
    protocol            = "Https"
    request_type        = "GET"
  }
}

resource "azurerm_cdn_frontdoor_origin" "web" {
  count                          = var.provision_web_tier ? 1 : 0
  name                           = "web"
  cdn_frontdoor_origin_group_id  = azurerm_cdn_frontdoor_origin_group.web.id
  host_name                      = azurerm_linux_web_app.retail[0].default_hostname
  origin_host_header             = azurerm_linux_web_app.retail[0].default_hostname
  certificate_name_check_enabled = true
  http_port                      = 80
  https_port                     = 443
  priority                       = 1
  weight                         = 1000
  enabled                        = var.enable_application_runtime
  dynamic "private_link" {
    for_each = local.private ? [true] : []
    content {
      location               = var.location
      private_link_target_id = azurerm_linux_web_app.retail[0].id
      target_type            = "sites"
      request_message        = "Retail Front Door origin; operator approval required"
    }
  }
}

resource "azurerm_cdn_frontdoor_route" "web" {
  count                           = var.provision_web_tier && var.enable_application_runtime ? 1 : 0
  name                            = "web"
  cdn_frontdoor_endpoint_id       = azurerm_cdn_frontdoor_endpoint.retail.id
  cdn_frontdoor_origin_group_id   = azurerm_cdn_frontdoor_origin_group.web.id
  cdn_frontdoor_origin_ids        = [azurerm_cdn_frontdoor_origin.web[0].id]
  cdn_frontdoor_custom_domain_ids = var.custom_domain == null ? [] : [azurerm_cdn_frontdoor_custom_domain.retail[0].id]
  supported_protocols             = ["Http", "Https"]
  patterns_to_match               = ["/*"]
  forwarding_protocol             = "HttpsOnly"
  https_redirect_enabled          = true
  link_to_default_domain          = true
}

resource "azurerm_cdn_frontdoor_firewall_policy" "retail" {
  name                       = "${var.name}waf"
  resource_group_name        = azurerm_resource_group.retail.name
  sku_name                   = azurerm_cdn_frontdoor_profile.retail.sku_name
  enabled                    = true
  mode                       = "Prevention"
  request_body_check_enabled = true
  tags                       = local.tags
  managed_rule {
    type    = "Microsoft_DefaultRuleSet"
    version = "2.1"
    action  = "Block"
  }
  managed_rule {
    type    = "Microsoft_BotManagerRuleSet"
    version = "1.1"
    action  = "Block"
  }
}

resource "azurerm_cdn_frontdoor_security_policy" "retail" {
  name                     = "${var.name}-security"
  cdn_frontdoor_profile_id = azurerm_cdn_frontdoor_profile.retail.id
  security_policies {
    firewall {
      cdn_frontdoor_firewall_policy_id = azurerm_cdn_frontdoor_firewall_policy.retail.id
      association {
        patterns_to_match = ["/*"]
        domain {
          cdn_frontdoor_domain_id = azurerm_cdn_frontdoor_endpoint.retail.id
        }
        dynamic "domain" {
          for_each = var.custom_domain == null ? [] : [true]
          content {
            cdn_frontdoor_domain_id = azurerm_cdn_frontdoor_custom_domain.retail[0].id
          }
        }
      }
    }
  }
}

resource "azurerm_dns_zone" "retail" {
  count               = var.custom_domain == null ? 0 : 1
  name                = var.custom_domain.zone_name
  resource_group_name = azurerm_resource_group.retail.name
  tags                = local.tags
}

resource "azurerm_cdn_frontdoor_custom_domain" "retail" {
  count                    = var.custom_domain == null ? 0 : 1
  name                     = "${var.name}-domain"
  cdn_frontdoor_profile_id = azurerm_cdn_frontdoor_profile.retail.id
  dns_zone_id              = azurerm_dns_zone.retail[0].id
  host_name                = "${var.custom_domain.host_name}.${var.custom_domain.zone_name}"
  tls {
    certificate_type = "ManagedCertificate"
    minimum_version  = "TLS12"
  }
}

resource "azurerm_dns_cname_record" "retail" {
  count               = var.custom_domain == null ? 0 : 1
  name                = var.custom_domain.host_name
  zone_name           = azurerm_dns_zone.retail[0].name
  resource_group_name = azurerm_resource_group.retail.name
  ttl                 = 300
  record              = azurerm_cdn_frontdoor_endpoint.retail.host_name
}

resource "azurerm_dns_txt_record" "validation" {
  count               = var.custom_domain == null ? 0 : 1
  name                = "_dnsauth.${var.custom_domain.host_name}"
  zone_name           = azurerm_dns_zone.retail[0].name
  resource_group_name = azurerm_resource_group.retail.name
  ttl                 = 300
  record { value = azurerm_cdn_frontdoor_custom_domain.retail[0].validation_token }
}

resource "azurerm_monitor_diagnostic_setting" "edge" {
  name                       = "edge-logs"
  target_resource_id         = azurerm_cdn_frontdoor_profile.retail.id
  log_analytics_workspace_id = azurerm_log_analytics_workspace.retail.id
  enabled_log { category = "FrontDoorAccessLog" }
  enabled_log { category = "FrontDoorHealthProbeLog" }
  enabled_log { category = "FrontDoorWebApplicationFirewallLog" }
}
