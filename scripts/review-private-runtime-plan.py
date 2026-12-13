"""Review only the explicitly approved, immutable private runtime release."""
import os
import hashlib
import json
import argparse
from pathlib import Path

from private_plan_boundaries import private_boundaries
from review_private_artifacts import APPROVED_DIGEST, APPROVED_WEB_DIGEST

root = Path("/opt/retail")
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--enable-mysql-history", action="store_true")
args = parser.parse_args()
plan = json.loads((root / "plan.json").read_text())
resources, require = private_boundaries(plan, history_activation=args.enable_mysql_history)
variables = {name: item["value"] for name, item in plan["variables"].items()}
for name, expected in {
    "enable_application_runtime": True, "provision_application_containers": True,
    "configure_secret_bindings": True, "provision_web_tier": True,
    "support_enabled": False, "provision_mysql_history": args.enable_mysql_history,
}.items():
    if variables[name] is not expected:
        raise ValueError(f"Unapproved runtime flag: {name}")
if variables["image_digests"] != {
    role: APPROVED_WEB_DIGEST if role == "web" else APPROVED_DIGEST
    for role in ["orders", "web", "history", "profile", "payment"]
}:
    raise ValueError("Runtime release requires the individually approved image digest for every role")
if variables["internal_ca_certificate"].strip() != (root / "tls" / "ca.crt").read_text().strip():
    raise ValueError("Runtime CA does not match the private orders TLS issuer")
package_hash = hashlib.sha256((root / "retail-functions.zip").read_bytes()).hexdigest()
if variables["functions_package_sha256"] != package_hash:
    raise ValueError("Functions artifact hash does not match the reviewed ZIP")
if variables["enable_fulfillment"]:
    publication = json.loads((root / "functions-publication.json").read_text())
    if publication["sha256"] != package_hash or publication["status"] != "Succeeded":
        raise ValueError("Fulfillment cannot start before successful package publication")
require("azurerm_linux_web_app.history[0]", "enabled", variables["provision_mysql_history"])
require("azurerm_service_plan.web[0]", "sku_name", "P0v3")
if not args.enable_mysql_history:
    require("azurerm_linux_web_app.retail[0]", "enabled", True)
    require("azurerm_cdn_frontdoor_origin.web[0]", "enabled", True)
    require("azurerm_function_app_flex_consumption.fulfillment", "enabled", True)
    settings = resources["azurerm_function_app_flex_consumption.fulfillment"]["app_settings"]
    for name in ["publish_outbox", "fulfill_order"]:
        if settings[f"AzureWebJobs.{name}.Disabled"] != str(not variables["enable_fulfillment"]).lower():
            raise ValueError(f"Unexpected Functions trigger activation: {name}")
    require("azurerm_mssql_server.orders", "express_vulnerability_assessment_enabled", True)
    scanner_access = resources["azurerm_storage_account.functions"]["network_rules"][0]["private_link_access"]
    if scanner_access != [{
        "endpoint_resource_id": f'/subscriptions/{variables["subscription_id"]}/providers/Microsoft.Security/datascanners/storageDataScanner',
        "endpoint_tenant_id": variables["tenant_id"],
    }]:
        raise ValueError("Release must preserve the existing governance-owned Defender scanner access")
    web_stack = resources["azurerm_linux_web_app.retail[0]"]["site_config"][0]["application_stack"][0]
    if web_stack["docker_image_name"] != "retail-web@" + APPROVED_WEB_DIGEST:
        raise ValueError("Storefront does not use the reviewed web-only digest")
    for role in ["profile", "payment"]:
        app = resources[f'azurerm_container_app.service["{role}"]']
        if app["template"][0]["min_replicas"] != 1 or app["template"][0]["max_replicas"] != 2:
            raise ValueError("Synchronous Container Apps require the approved warm replica floor and scale ceiling")
        if app["template"][0]["container"][0]["image"] != (
            f"nsretailb8fa09acr.azurecr.io/retail-{role}@{APPROVED_DIGEST}"
        ):
            raise ValueError("Unreviewed Container Apps image")
    if "azurerm_cdn_frontdoor_route.web[0]" not in resources:
        raise ValueError("Approved runtime route is missing")
if args.enable_mysql_history:
    web_identity = resources['azurerm_user_assigned_identity.service["web"]']
    history_auth = resources["azurerm_linux_web_app.history[0]"]["auth_settings_v2"][0]["active_directory_v2"][0]
    if history_auth["allowed_applications"] != [web_identity["client_id"]] or (
        history_auth["allowed_identities"] != [web_identity["principal_id"]]
    ):
        raise ValueError("History EasyAuth must authorize only the existing BFF identity")
    history_stack = resources["azurerm_linux_web_app.history[0]"]["site_config"][0]["application_stack"][0]
    if history_stack["docker_image_name"] != "retail-history@" + APPROVED_DIGEST:
        raise ValueError("History does not use the reviewed immutable image")
    server = "azurerm_mysql_flexible_server.history[0]"
    for field, value in {"version": "8.4", "sku_name": "B_Standard_B1ms",
                         "public_network_access": "Disabled", "backup_retention_days": 7}.items():
        require(server, field, value)
    mysql = resources[server]
    history_settings = resources["azurerm_linux_web_app.history[0]"]["app_settings"]
    if history_settings["MYSQL_HOST"] != mysql["fqdn"] or history_settings["MYSQL_DATABASE"] != "history":
        raise ValueError("History must use the approved populated MySQL endpoint/database")
    identity = f"/subscriptions/{os.environ['WORKLOAD_SUBSCRIPTION_ID']}/resourceGroups/retail-shared-identity-rg/providers/Microsoft.ManagedIdentity/userAssignedIdentities/retail-mysql-directory"
    if [value.lower() for value in mysql["identity"][0]["identity_ids"]] != [identity.lower()] or mysql["storage"][0]["size_gb"] != 32:
        raise ValueError("MySQL shared identity/storage contract differs")
    if not mysql["delegated_subnet_id"] or not mysql["private_dns_zone_id"]:
        raise ValueError("MySQL must retain private delegated networking")
    require("azurerm_mysql_flexible_server_active_directory_administrator.history[0]",
            "object_id", os.environ["MYSQL_ADMIN_OBJECT_ID"])
    for name, value in {"aad_auth_only": "ON", "tls_version": "TLSv1.2", "require_secure_transport": "ON"}.items():
        require(f'azurerm_mysql_flexible_server_configuration.tls["{name}"]', "value", value)
    if (root / "dataset-load-history.log").read_text().splitlines()[-1] != "PRIVATE_AZURE_DATASET_ROLE_VERIFIED:history":
        raise ValueError("History activation requires completed historical data readback")
print("PRIVATE_RUNTIME_BOUNDARIES_VERIFIED; private/keyless, exact artifacts, no deletes")
