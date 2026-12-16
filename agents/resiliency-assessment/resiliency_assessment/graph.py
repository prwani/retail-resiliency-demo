"""Dependency graph and blast-radius step."""
from __future__ import annotations

from collections import defaultdict, deque

from .models import Inventory, Resource, dig

# Logical runtime dependencies by type: (consumer type, provider type, reason)
TOPOLOGY = [
    ("microsoft.cdn/profiles", "microsoft.web/sites", "Front Door origin"),
    ("microsoft.web/sites", "microsoft.containerservice/managedclusters", "BFF calls orders API"),
    ("microsoft.web/sites", "microsoft.documentdb/databaseaccounts", "catalog reads"),
    ("microsoft.web/sites", "microsoft.cache/redis", "cart"),
    ("microsoft.web/sites", "microsoft.cache/redisenterprise", "cart"),
    ("microsoft.containerservice/managedclusters", "microsoft.sql/servers", "orders data"),
    ("microsoft.containerservice/managedclusters", "microsoft.containerregistry/registries", "image pull"),
    ("microsoft.app/containerapps", "microsoft.dbforpostgresql/flexibleservers", "profile data"),
    ("microsoft.web/sites", "microsoft.dbformysql/flexibleservers", "order history"),
    ("microsoft.web/sites", "microsoft.servicebus/namespaces", "fulfillment messages"),
    ("microsoft.servicebus/namespaces", "microsoft.sql/servers", "outbox source of truth"),
    ("microsoft.web/sites", "microsoft.keyvault/vaults", "secrets"),
    ("microsoft.containerservice/managedclusters", "microsoft.keyvault/vaults", "secrets"),
    ("microsoft.web/sites", "microsoft.network/virtualnetworks", "VNet integration"),
    ("microsoft.containerservice/managedclusters", "microsoft.network/virtualnetworks", "node networking"),
    ("microsoft.network/virtualnetworks", "microsoft.network/azurefirewalls", "egress / DNS via hub"),
]


class Graph:
    def __init__(self, inv: Inventory):
        self.inv = inv
        self.nodes = {r.name: r for r in inv.resources}
        self.deps = defaultdict(set)      # consumer -> providers
        self.rdeps = defaultdict(set)     # provider -> consumers
        self.reasons = {}
        by_type = defaultdict(list)
        for r in inv.resources:
            by_type[r.rtype].append(r)
        for consumer, provider, why in TOPOLOGY:
            for c in by_type.get(consumer, []):
                for p in by_type.get(provider, []):
                    if c.location == p.location:
                        self._edge(c.name, p.name, why)
        for pe in by_type.get("microsoft.network/privateendpoints", []):
            for conn in dig(pe.properties, "privateLinkServiceConnections", []) or []:
                target = (dig(conn, "properties.privateLinkServiceId") or "").rsplit("/", 1)[-1]
                if target in self.nodes:
                    self._edge(pe.name, target, "private endpoint")
                    self._edge(target, pe.name, "reachable only via private endpoint")

    def _edge(self, c: str, p: str, why: str) -> None:
        self.deps[c].add(p)
        self.rdeps[p].add(c)
        self.reasons[(c, p)] = why

    def edges(self) -> list:
        return [{"from": c, "to": p, "reason": self.reasons[(c, p)]} for c in sorted(self.deps) for p in sorted(self.deps[c])]

    def blast_radius(self, name: str) -> list:
        """Everything that transitively consumes `name` (what breaks if it fails)."""
        seen, queue = set(), deque([name])
        while queue:
            for consumer in self.rdeps.get(queue.popleft(), ()):
                if consumer not in seen and consumer != name:
                    seen.add(consumer)
                    queue.append(consumer)
        return sorted(seen)

    def single_points_of_failure(self, tier_of) -> list:
        """Resources whose failure impacts >= 2 consumers and that have no secondary-region twin."""
        out = []
        for name, r in self.nodes.items():
            radius = self.blast_radius(name)
            if len(radius) >= 2 and not self.inv.counterpart_exists(r):
                out.append({"resource": name, "tier": tier_of(r), "dependents": radius})
        return sorted(out, key=lambda x: (x["tier"], -len(x["dependents"])))

    def zone_scope(self, zone: str) -> dict:
        """Resources pinned to `zone` and the consumers they take down (non-zonal resources are unplaced)."""
        pinned = [r.name for r in self.inv.resources if r.zones == [zone]]
        hit = sorted({d for n in pinned for d in self.blast_radius(n)} | set(pinned))
        return {"zone": zone, "pinned": pinned, "affected": hit}


def annotate(findings: list, graph: Graph) -> None:
    for f in findings:
        f.blast_radius = graph.blast_radius(f.resource)
