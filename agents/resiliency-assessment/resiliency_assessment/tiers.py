"""Tier and area routing. Maps resources to the recovery tier in docs/dr/dr-plan.md and to a report area."""
from __future__ import annotations

from .models import Resource

TIER1_TYPES = {
    "microsoft.documentdb/databaseaccounts", "microsoft.sql/servers", "microsoft.sql/servers/databases",
    "microsoft.cache/redisenterprise", "microsoft.cache/redis", "microsoft.containerregistry/registries",
    "microsoft.cdn/profiles", "microsoft.containerservice/managedclusters", "microsoft.network/azurefirewalls",
}
TIER2_TYPES = {
    "microsoft.dbforpostgresql/flexibleservers", "microsoft.dbformysql/flexibleservers", "microsoft.servicebus/namespaces",
}
TIER3_TYPES = {"microsoft.cognitiveservices/accounts", "microsoft.machinelearningservices/workspaces"}

AREA_PREFIXES = [
    ("compute", ("microsoft.containerservice", "microsoft.web", "microsoft.app", "microsoft.compute",
                 "microsoft.containerregistry")),
    ("data", ("microsoft.documentdb", "microsoft.sql", "microsoft.dbfor", "microsoft.cache", "microsoft.servicebus",
              "microsoft.storage")),
    ("network-edge", ("microsoft.network", "microsoft.cdn")),
    ("identity-secrets", ("microsoft.keyvault", "microsoft.managedidentity", "microsoft.authorization")),
    ("backup-dr", ("microsoft.recoveryservices", "microsoft.dataprotection")),
    ("observability", ("microsoft.insights", "microsoft.operationalinsights", "microsoft.operationsmanagement")),
]


def tier_of(r: Resource) -> int:
    name = r.name.lower()
    if r.rtype in TIER3_TYPES or "foundry" in name or "support" in name:
        return 3
    if r.rtype in TIER2_TYPES or any(h in name for h in ("profile", "history", "loyalty", "fulfil")):
        return 2
    if r.rtype in TIER1_TYPES or any(h in name for h in ("orders", "payment", "web", "wms", "bff")):
        return 1
    return 2


def area_of_type(rtype: str) -> str:
    t = (rtype or "").lower()
    for area, prefixes in AREA_PREFIXES:
        if t.startswith(prefixes):
            return area
    return "other"
