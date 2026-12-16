"""DR plan verification agent: compares the standby posture promised by docs/dr/dr-plan.md with the inventory.

The plan's service/tier table is parsed, so tiers and wording come from the document. The checks only verify that
the promised standby artifact exists (a topology question); how well it is configured is left to azqr and WARA.
"""
from __future__ import annotations

import re
from pathlib import Path

from .models import Finding, Inventory


def load_plan(path: Path) -> list:
    """Rows of the 'Service / datastore | Tier | Standby' table."""
    rows, in_table = [], False
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if re.match(r"\|\s*Service\s*/\s*datastore", line, re.I):
            in_table = True
            continue
        if in_table:
            if not line.startswith("|"):
                break
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) >= 3 and not set(cells[0]) <= {"-", ":"}:
                tier = re.search(r"[123]", cells[1])
                rows.append({"service": cells[0], "tier": int(tier.group()) if tier else 2, "standby": cells[2]})
    return rows


def _in_secondary(inv, *types):
    return any(r.rtype in types and r.location == inv.secondary_region for r in inv.resources)


def _cosmos(inv):
    c = inv.of_type("microsoft.documentdb/databaseaccounts")
    return (bool(c) and any(len(r.properties.get("locations", [])) >= 2 for r in c), "Cosmos account with 2+ regions")


def _fd(inv):
    c = inv.of_type("microsoft.cdn/profiles")
    return (bool(c) and any(len({o.get("region") for o in r.properties.get("origins", [])}) >= 2 for r in c),
            "Front Door origins in 2+ regions")


CHECKS = [  # (keyword in plan service name, verifier(inv) -> (ok, what was expected))
    ("cosmos", _cosmos),
    ("sql", lambda i: (bool(i.of_type("microsoft.sql/servers/failovergroups")), "SQL failover group")),
    ("web bff", lambda i: (_in_secondary(i, "microsoft.web/sites", "microsoft.web/serverfarms"), "web plan/site in secondary")),
    ("aks", lambda i: (_in_secondary(i, "microsoft.containerservice/managedclusters"), "AKS cluster in secondary")),
    ("payment", lambda i: (_in_secondary(i, "microsoft.app/managedenvironments", "microsoft.app/containerapps"),
                            "Container Apps in secondary")),
    ("redis", lambda i: (_in_secondary(i, "microsoft.cache/redis", "microsoft.cache/redisenterprise"), "Redis in secondary")),
    ("acr", lambda i: (any(len(r.properties.get("replications", [])) >= 1 for r in i.of_type("microsoft.containerregistry/registries"))
                       or _in_secondary(i, "microsoft.containerregistry/registries"), "ACR geo-replica")),
    ("front door", _fd),
    ("postgresql", lambda i: (_in_secondary(i, "microsoft.dbforpostgresql/flexibleservers"), "PostgreSQL replica in secondary")),
    ("warehouse", lambda i: (_in_secondary(i, "microsoft.recoveryservices/vaults"), "Site Recovery vault in secondary")),
    ("loyalty", lambda i: (_in_secondary(i, "microsoft.recoveryservices/vaults"), "Site Recovery vault in secondary")),
]


def run(inv: Inventory, plan: list) -> tuple:
    """Returns (findings, unverifiable plan rows). Unverifiable rows are candidates for a later drill."""
    out, unverifiable, n = [], [], 0
    for row in plan:
        name = row["service"].lower()
        check = next((c for k, c in CHECKS if re.search(r"\b" + re.escape(k), name)), None)
        if check is None:
            unverifiable.append(row)
            continue
        ok, expected = check(inv)
        if ok:
            continue
        n += 1
        out.append(Finding(
            id=f"PLAN-{n:03d}", area="dr-plan", severity="high" if row["tier"] == 1 else "medium",
            title=f"DR plan standby not present for {row['service']}", resource=row["service"], tier=row["tier"], scope="region",
            evidence=[f"plan standby: {row['standby']}", f"expected in inventory: {expected}", "not found"],
            dr_effect="The tier RTO/RPO in the plan is unachievable until the standby exists; recovery falls back to rebuild or restore.",
            remediation="Implement the standby per docs/dr/implementation-backlog.md, then verify with a drill."))
    return out, unverifiable
