"""Per-tier analysis agents.

Each analyzer inspects the inventory and returns evidence-bearing findings. The rules are deterministic so
they can run offline; an optional narrator (LLM) adds explanation but never changes severity or evidence.
"""
from __future__ import annotations

from .models import Finding, Inventory, Resource, dig

TIER1_HINTS = ("cosmos", "sql", "redis", "acr", "registry", "frontdoor", "orders", "web", "payment", "wms")
TIER2_HINTS = ("postgres", "mysql", "servicebus", "func", "profile", "history", "loyalty")
TIER1_TYPES = {
    "microsoft.documentdb/databaseaccounts", "microsoft.sql/servers", "microsoft.sql/servers/databases",
    "microsoft.cache/redisenterprise", "microsoft.cache/redis", "microsoft.containerregistry/registries",
    "microsoft.cdn/profiles", "microsoft.containerservice/managedclusters", "microsoft.network/azurefirewalls",
}
TIER2_TYPES = {
    "microsoft.dbforpostgresql/flexibleservers", "microsoft.dbformysql/flexibleservers",
    "microsoft.servicebus/namespaces",
}
TIER3_TYPES = {"microsoft.cognitiveservices/accounts", "microsoft.machinelearningservices/workspaces"}


def tier_of(r: Resource) -> int:
    """Map a resource to the recovery tier defined in docs/dr/dr-plan.md."""
    name = r.name.lower()
    if r.rtype in TIER3_TYPES or "foundry" in name or "support" in name:
        return 3
    if r.rtype in TIER2_TYPES or any(h in name for h in ("profile", "history", "loyalty", "fulfil")):
        return 2
    if r.rtype in TIER1_TYPES or any(h in name for h in ("orders", "payment", "web", "wms", "bff")):
        return 1
    return 2


class Analyzer:
    area = ""

    def __init__(self, inv: Inventory):
        self.inv = inv
        self.findings: list = []
        self._n = 0

    def add(self, r: Resource, severity: str, title: str, evidence: list, scope: str,
            dr_effect: str = "", remediation: str = "", tier: int | None = None) -> None:
        self._n += 1
        self.findings.append(Finding(
            id=f"{self.area[:4].upper()}-{self._n:03d}", area=self.area, severity=severity, title=title,
            resource=r.name, tier=tier or tier_of(r), scope=scope, evidence=evidence,
            dr_effect=dr_effect, remediation=remediation))

    def run(self) -> list:
        raise NotImplementedError

    def zonal_gap(self, r: Resource, what: str, remediation: str, severity: str = "high") -> None:
        self.add(r, severity, f"{what} is not zone redundant", [f"zones={r.zones or 'none'}", f"type={r.type}"],
                 "zone", "A single zone outage takes the component down; RTO is bounded by manual rebuild, not failover.",
                 remediation)

    def regional_gap(self, r: Resource, what: str, remediation: str, severity: str = "high") -> None:
        self.add(r, severity, f"{what} has no cross-region counterpart",
                 [f"location={r.location}", f"secondary region={self.inv.secondary_region}: none found"], "region",
                 "Regional loss means rebuild from IaC or backups; the tier RTO/RPO target is not met by design.",
                 remediation)


class ComputeAnalyzer(Analyzer):
    area = "compute"

    def run(self):
        inv = self.inv
        for r in inv.of_type("microsoft.containerservice/managedclusters"):
            pools = r.properties.get("agentPoolProfiles", [])
            nonzonal = [p.get("name") for p in pools if not p.get("availabilityZones")]
            if nonzonal:
                self.add(r, "high", "AKS node pools are not spread across zones",
                         [f"pools without zones: {', '.join(map(str, nonzonal))}"], "zone",
                         "Zone loss removes all nodes of the pool; orders API unavailable until nodes are replaced.",
                         "Recreate pools with availabilityZones 1,2,3 (pool zone settings are immutable).")
            if not inv.counterpart_exists(r):
                self.regional_gap(r, "AKS cluster", "Deploy a secondary cluster from IaC at 0 or 1 nodes and federate "
                                  "workload identity to its OIDC issuer.")
        for r in inv.of_type("microsoft.web/serverfarms"):
            if not dig(r.properties, "zoneRedundant", False):
                self.zonal_gap(r, f"App Service plan {r.name}", "Move to a zone-redundant plan (Premium v3, 2+ instances).",
                               "medium")
            if not inv.counterpart_exists(r):
                self.regional_gap(r, f"App Service plan {r.name}", "Provision a small plan in the secondary region and "
                                  "add it as Front Door origin priority 2.", "medium")
        for r in inv.of_type("microsoft.app/managedenvironments"):
            if not dig(r.properties, "zoneRedundant", False):
                self.zonal_gap(r, f"Container Apps environment {r.name}", "Recreate the environment with zoneRedundant=true.",
                               "medium")
        for r in inv.of_type("microsoft.compute/virtualmachines"):
            if not r.zones:
                self.zonal_gap(r, f"VM {r.name}", "Use Site Recovery zone-to-zone replication or redeploy into a zone.",
                               "medium")
        return self.findings


class DataAnalyzer(Analyzer):
    area = "data"

    def run(self):
        inv = self.inv
        for r in inv.of_type("microsoft.documentdb/databaseaccounts"):
            locs = r.properties.get("locations", [])
            if len(locs) < 2:
                self.add(r, "critical", "Cosmos DB has a single region", [f"regions={len(locs)}"], "region",
                         "Catalog reads and writes stop on regional loss; RPO depends on continuous backup restore time.",
                         "Add the secondary region and enable automatic failover.")
            elif not r.properties.get("enableAutomaticFailover"):
                self.add(r, "medium", "Cosmos DB automatic failover is disabled", ["enableAutomaticFailover=false"],
                         "region", "Failover needs a manual priority change, adding minutes to RTO.",
                         "Set enableAutomaticFailover=true.")
            if not any(l.get("isZoneRedundant") for l in locs):
                self.add(r, "medium", "Cosmos DB regions are not zone redundant",
                         [f"isZoneRedundant flags: {[l.get('isZoneRedundant') for l in locs]}"], "zone",
                         "Zone loss may reduce availability of the primary region.",
                         "Enable zone redundancy on the primary region (needs region add or recreation).")
        for r in inv.of_type("microsoft.sql/servers/databases"):
            if not dig(r.properties, "zoneRedundant", False):
                self.zonal_gap(r, f"SQL database {r.name}", "Enable zone redundancy on the service tier that supports it.",
                               "medium")
        if inv.of_type("microsoft.sql/servers") and not inv.of_type("microsoft.sql/servers/failovergroups"):
            for r in inv.of_type("microsoft.sql/servers"):
                self.add(r, "critical", "No SQL failover group", ["no failovergroups child resources"], "region",
                         "Tier 1 orders RPO <= 5 s and RTO <= 15 min cannot be met; only geo-restore is available.",
                         "Create a secondary server and an auto-failover group with private endpoints and DNS pre-checked.")
        for r in inv.of_type("microsoft.dbforpostgresql/flexibleservers"):
            if dig(r.properties, "highAvailability.mode", "Disabled") in ("Disabled", None):
                self.add(r, "medium", "PostgreSQL has no high availability", ["highAvailability.mode=Disabled"], "zone",
                         "Zone or node failure causes downtime until the platform recovers the server.",
                         "Enable zone-redundant HA (needs General Purpose or above).")
            if str(dig(r.sku, "tier", "")).lower() == "burstable":
                self.add(r, "high", "PostgreSQL is Burstable so cross-region replicas are unavailable",
                         [f"sku.tier={dig(r.sku, 'tier')}"], "region",
                         "Profile RPO <= 5 min cannot be met; only logical dump or geo-restore remains.",
                         "Move to General Purpose and create a cross-region read replica.")
            elif not inv.counterpart_exists(r):
                self.regional_gap(r, "PostgreSQL", "Create a cross-region read replica and rehearse promotion.")
        for r in inv.of_type("microsoft.dbformysql/flexibleservers"):
            if not inv.counterpart_exists(r):
                self.add(r, "info", "MySQL history has no replica (by design)", [f"location={r.location}"], "region",
                         "Accepted: rebuilt from the versioned dataset; RTO hours fits Tier 2/3.",
                         "Keep the dataset reload runbook current.", tier=2)
        for r in inv.of_type("microsoft.cache/redis", "microsoft.cache/redisenterprise"):
            if not r.zones and not dig(r.properties, "zones"):
                self.zonal_gap(r, f"Redis {r.name}", "Use a zone-redundant SKU; cart loss on failover is accepted.", "low")
        for r in inv.of_type("microsoft.servicebus/namespaces"):
            if str(dig(r.sku, "name", "")).lower() == "premium" and not r.properties.get("zoneRedundant"):
                self.zonal_gap(r, "Service Bus namespace", "Premium namespaces are zone redundant on creation in "
                               "supported regions; recreate if needed.", "low")
        return self.findings


class NetworkEdgeAnalyzer(Analyzer):
    area = "network-edge"

    def run(self):
        inv = self.inv
        for r in inv.of_type("microsoft.cdn/profiles"):
            origins = [o for o in r.properties.get("origins", [])]
            regions = {o.get("region") for o in origins if o.get("region")}
            if len(origins) < 2 or len(regions) < 2:
                self.add(r, "high", "Front Door has no second-region origin",
                         [f"origins={len(origins)}", f"regions={sorted(regions)}"], "region",
                         "Web failover below 2 min needs a priority-2 origin in the secondary region.",
                         "Add a secondary origin group member and 30 s health probes.")
            if not r.properties.get("wafPolicyAttached", True):
                self.add(r, "medium", "Front Door has no WAF policy", ["wafPolicyAttached=false"], "n/a",
                         "Not a resiliency gap per se but exposes the edge to layer 7 attacks.",
                         "Attach a WAF policy in prevention mode.")
        for r in inv.of_type("microsoft.network/azurefirewalls"):
            if not r.zones or len(r.zones) < 2:
                self.zonal_gap(r, "Azure Firewall", "Redeploy the firewall with zones 1,2,3.")
            if not inv.counterpart_exists(r):
                self.regional_gap(r, "Hub firewall", "Deploy a hub in the secondary region or document the rebuild.",
                                  "medium")
        for r in inv.of_type("microsoft.network/publicipaddresses"):
            if not r.zones:
                self.zonal_gap(r, f"Public IP {r.name}", "Recreate as zone-redundant Standard IP.", "low")
            if dig(r.properties, "ddosSettings.protectionMode", "Disabled") != "Enabled" and r.module == "hub":
                self.add(r, "low", "Hub public IP lacks DDoS IP protection", ["ddosSettings.protectionMode != Enabled"],
                         "n/a", "Availability under volumetric attack is not guaranteed.", "Enable DDoS IP protection.")
        for r in inv.of_type("microsoft.network/virtualnetworks"):
            for p in r.properties.get("virtualNetworkPeerings", []):
                state = p.get("peeringState")
                if state != "Connected":
                    self.add(r, "high", f"VNet peering {p.get('name')} is {state}",
                             [f"peeringState={state}", f"vnet={r.name}"], "region",
                             "Hub services (DNS resolver, firewall routing) are unreachable from the spoke.",
                             "Recreate the reverse peering and verify the private DNS zone links.")
        return self.findings


class IdentitySecretsAnalyzer(Analyzer):
    area = "identity-secrets"

    def run(self):
        inv = self.inv
        for r in inv.of_type("microsoft.keyvault/vaults"):
            if not r.properties.get("enableSoftDelete", True) or not r.properties.get("enablePurgeProtection"):
                self.add(r, "medium", "Key Vault lacks purge protection", [
                    f"softDelete={r.properties.get('enableSoftDelete', True)}",
                    f"purgeProtection={r.properties.get('enablePurgeProtection')}"], "n/a",
                    "Accidental delete or purge makes secrets unrecoverable, extending any recovery.",
                    "Enable purge protection (irreversible).", tier=1)
            if r.properties.get("publicNetworkAccess", "Disabled").lower() == "enabled":
                self.add(r, "medium", "Key Vault allows public network access", ["publicNetworkAccess=Enabled"], "n/a",
                         "Policy deviation; not a resiliency gap.", "Disable public access and use private endpoints.", tier=1)
            if not inv.counterpart_exists(r):
                self.add(r, "low", "Key Vault is regional only", [f"location={r.location}"], "region",
                         "Paired-region read-only failover covers the vault only for outages of the platform pair; secondary "
                         "workloads need their own vault or a documented recovery.",
                         "Create a vault per region with the same secret names.", tier=1)
        for r in inv.of_type("microsoft.documentdb/databaseaccounts"):
            if not r.properties.get("disableLocalAuth"):
                self.add(r, "medium", "Cosmos DB allows key authentication", ["disableLocalAuth=false"], "n/a",
                         "Policy deviation; key rotation becomes a recovery dependency.", "Set disableLocalAuth=true.")
        for r in inv.of_type("microsoft.servicebus/namespaces"):
            if not r.properties.get("disableLocalAuth"):
                self.add(r, "medium", "Service Bus allows SAS keys", ["disableLocalAuth=false"], "n/a",
                         "Policy deviation; failover must redistribute keys.", "Set disableLocalAuth=true.")
        for r in inv.of_type("microsoft.containerservice/managedclusters"):
            if not dig(r.properties, "oidcIssuerProfile.enabled", False):
                self.add(r, "high", "AKS has no OIDC issuer (workload identity unavailable)", ["oidcIssuerProfile.enabled=false"],
                         "n/a", "A secondary cluster cannot federate identities to restore access to data.",
                         "Enable the OIDC issuer and workload identity.")
        return self.findings


class BackupDrAnalyzer(Analyzer):
    area = "backup-dr"

    def run(self):
        inv = self.inv
        vaults = inv.of_type("microsoft.recoveryservices/vaults")
        vms = inv.of_type("microsoft.compute/virtualmachines")
        if vms and not any(v.location == inv.secondary_region for v in vaults):
            self.add(vms[0], "high", "VMs have no Site Recovery vault in the secondary region",
                     [f"VMs={len(vms)}", "no recovery services vault in secondary"], "region",
                     "Warehouse (Tier 1) and loyalty (Tier 2) VMs cannot be failed over; rebuild only.",
                     "Create the target-region vault, replicate VMs and pre-create the target network.", tier=1)
        for v in vaults:
            red = dig(v.properties, "redundancySettings.standardTierStorageRedundancy")
            if red and red.lower() == "locallyredundant":
                self.add(v, "medium", "Backup vault uses locally redundant storage", [f"redundancy={red}"], "region",
                         "Regional loss destroys backups with the data.", "Use GeoRedundant storage with cross-region restore.",
                         tier=2)
        for r in inv.of_type("microsoft.documentdb/databaseaccounts"):
            if str(dig(r.properties, "backupPolicy.type", "")).lower() != "continuous":
                self.add(r, "medium", "Cosmos DB is not on continuous backup", [f"backupPolicy={dig(r.properties, 'backupPolicy.type')}"],
                         "region", "Point-in-time restore is unavailable; RPO equals the periodic backup interval.",
                         "Migrate to Continuous7Days or 30Days.")
        for r in inv.of_type("microsoft.sql/servers/databases"):
            red = str(r.properties.get("currentBackupStorageRedundancy", "")).lower()
            if red and red != "geo":
                self.add(r, "medium", "SQL backup storage is not geo-redundant", [f"currentBackupStorageRedundancy={red}"], "region",
                         "Geo-restore is not available if the region is lost.", "Set backup storage redundancy to Geo.")
        if not inv.has_secondary:
            for_r = (inv.of_type("microsoft.resources/resourcegroups") or inv.resources)[0]
            self.add(for_r, "critical", "No resources exist in the secondary region", [f"secondary={inv.secondary_region}"],
                     "region", "The documented DR plan has not been implemented; every tier relies on rebuild.",
                     "Deploy the DR resource group per docs/dr/implementation-backlog.md.", tier=1)
        return self.findings


class ObservabilityAnalyzer(Analyzer):
    area = "observability"

    def run(self):
        inv = self.inv
        ws = inv.of_type("microsoft.operationalinsights/workspaces")
        if not ws:
            self.add(inv.resources[0], "high", "No Log Analytics workspace", ["no workspace in inventory"], "n/a",
                     "Failures cannot be detected or diagnosed during an incident.",
                     "Deploy a workspace and route diagnostics to it.", tier=1)
        if not inv.of_type("microsoft.insights/components"):
            self.add(inv.resources[0], "medium", "No Application Insights component", ["none found"], "n/a",
                     "No request-level availability signal for failover decisions.", "Add Application Insights.", tier=1)
        if not inv.of_type("microsoft.insights/metricalerts", "microsoft.insights/scheduledqueryrules"):
            self.add(inv.resources[0], "high", "No alert rules", ["no metric or log alert rules"], "n/a",
                     "The scripted near-automatic failover (alert-triggered) has no trigger.",
                     "Create availability and replication-lag alerts routed to an action group.", tier=1)
        for w in ws:
            if not inv.counterpart_exists(w):
                self.add(w, "low", "Log Analytics workspace is regional only", [f"location={w.location}"], "region",
                         "Telemetry for the primary is lost with the region during the incident.",
                         "Enable workspace replication or ship a copy to the secondary region.", tier=2)
        return self.findings


ANALYZERS = [ComputeAnalyzer, DataAnalyzer, NetworkEdgeAnalyzer, IdentitySecretsAnalyzer, BackupDrAnalyzer,
             ObservabilityAnalyzer]
