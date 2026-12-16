"""Failure-path agent: cross-resource and cross-region reasoning over user journeys.

It does not check per-resource configuration (azqr and WARA do that). It asks: for each journey, does every hop
exist, does every hop have a secondary-region twin, are zones a shared fate, and are the links between hub and spoke up.
"""
from __future__ import annotations

from .graph import Graph
from .models import Finding, Inventory
from .tiers import tier_of

JOURNEYS = [
    ("Browse catalog", 1, ["microsoft.cdn/profiles", "microsoft.web/sites", "microsoft.documentdb/databaseaccounts"]),
    ("Place order", 1, ["microsoft.cdn/profiles", "microsoft.web/sites", "microsoft.containerservice/managedclusters",
                        "microsoft.sql/servers"]),
    ("Cart", 1, ["microsoft.web/sites", "microsoft.cache/redis"]),
    ("Profile", 2, ["microsoft.web/sites", "microsoft.app/containerapps", "microsoft.dbforpostgresql/flexibleservers"]),
    ("Fulfillment", 2, ["microsoft.sql/servers", "microsoft.servicebus/namespaces", "microsoft.web/sites"]),
]


def run(inv: Inventory, graph: Graph) -> list:
    out, n = [], 0

    def add(severity, title, res, tier, scope, evidence, effect, fix):
        nonlocal n
        n += 1
        out.append(Finding(id=f"PATH-{n:03d}", area="failure-path", severity=severity, title=title, resource=res, tier=tier,
                           scope=scope, evidence=evidence, dr_effect=effect, remediation=fix))

    for name, tier, hops in JOURNEYS:
        present = [(h, [r for r in inv.resources if r.rtype == h]) for h in hops]
        missing = [h.split("/")[-1] for h, rs in present if not rs]
        if missing:
            add("high" if tier == 1 else "medium", f"Journey '{name}' has missing hops", name, tier, "n/a",
                [f"absent from inventory: {', '.join(missing)}"],
                "The journey cannot work in the primary region as inventoried (parked, deleted or out of scope).",
                "Confirm the workload is unparked or widen the discovery scope.")
            continue
        no_twin = [h.split("/")[-1] for h, rs in present if not any(r.location == inv.secondary_region or r.location == "global" for r in inv.resources if r.rtype == h)]
        if no_twin:
            add("critical" if tier == 1 else "high", f"Journey '{name}' cannot fail over to {inv.secondary_region}", name, tier,
                "region", [f"hops without a secondary-region twin: {', '.join(no_twin)}"],
                f"Weakest-link reasoning: one missing hop stops the whole journey; tier {tier} targets are unreachable.",
                "Fix the weakest hop first (see the DR plan verification findings).")
        zonal = [r.name for h, rs in present for r in rs if len(r.zones) == 1]
        if zonal:
            add("medium", f"Journey '{name}' depends on single-zone resources", name, tier, "zone",
                [f"pinned to one zone: {', '.join(zonal)}"], "Loss of that zone interrupts the journey.",
                "Spread or replicate the pinned hop across zones.")
    for r in inv.of_type("microsoft.network/virtualnetworks"):
        for p in r.properties.get("virtualNetworkPeerings", []):
            if p.get("peeringState") not in (None, "Connected"):
                add("high", f"Hub/spoke link {p.get('name')} on {r.name} is {p.get('peeringState')}", r.name, 1, "region",
                    [f"peeringState={p.get('peeringState')}"], "Shared services (DNS, egress) are unreachable; dependents stall.",
                    "Recreate the reverse peering and verify private DNS zone links.")
                out[-1].blast_radius = graph.blast_radius(r.name)
    return out
