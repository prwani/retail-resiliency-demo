"""Verify lab infrastructure boundaries; retain every scanner finding for review."""
import json
from pathlib import Path

from private_plan_boundaries import private_boundaries

ROOT = Path("/opt/retail")
plan = json.loads((ROOT / "plan.json").read_text())
resources, require = private_boundaries(plan)

web_addresses = ["azurerm_linux_web_app.retail[0]", "azurerm_linux_web_app.history[0]"]
if not plan["variables"]["provision_web_tier"]["value"]:
    if any(address in resources for address in web_addresses + ["azurerm_service_plan.web[0]"]):
        raise SystemExit("Deferred App Service tier must not provision resources")
    web_addresses = []
for address in web_addresses:
    require(address, "enabled", False)
if "azurerm_cdn_frontdoor_origin.web[0]" in resources:
    require("azurerm_cdn_frontdoor_origin.web[0]", "enabled", False)
if "azurerm_cdn_frontdoor_route.web[0]" in resources:
    raise SystemExit("Infrastructure-only provisioning must defer the Front Door route until runtime release")

for name in ["enable_application_runtime", "enable_fulfillment",
             "provision_application_containers", "support_enabled", "provision_mysql_history"]:
    if plan["variables"][name]["value"] is not False:
        raise SystemExit(f"Unapproved activation: {name}")

report = json.loads((ROOT / "checkov.json").read_text())
print("Private/keyless/Entra-only/disabled-runtime boundaries verified.")
print("Scanner summary (not a clean scan):", report["summary"])
for failure in report["results"]["failed_checks"]:
    print(failure["check_id"], failure["resource"], failure["check_name"])
print("PRIVATE_INFRASTRUCTURE_BOUNDARIES_VERIFIED")
