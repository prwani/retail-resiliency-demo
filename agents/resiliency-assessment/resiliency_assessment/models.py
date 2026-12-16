"""Data model shared by every stage of the assessment."""
from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict
from typing import Any

SEVERITIES = ("critical", "high", "medium", "low", "info")
SEVERITY_WEIGHT = {"critical": 100, "high": 60, "medium": 30, "low": 10, "info": 1}

# Recovery targets from docs/dr/dr-plan.md (tiered strategy).
TIER_TARGETS = {
    1: {"rpo": "<= 5 s (SQL), seconds (Cosmos)", "rto": "<= 15 min", "weight": 3.0},
    2: {"rpo": "<= 5 min (PostgreSQL), 0 via SQL outbox", "rto": "<= 4 h", "weight": 2.0},
    3: {"rpo": "none", "rto": "<= 8 h", "weight": 1.0},
}

_GUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


def redact(text: str) -> str:
    """Mask GUIDs (subscription, tenant, principal IDs) in any rendered output."""
    return _GUID.sub("<GUID>", text)


def dig(obj: Any, path: str, default: Any = None) -> Any:
    """Case-insensitive dotted lookup, e.g. dig(props, 'a.b')."""
    cur = obj
    for part in path.split("."):
        if not isinstance(cur, dict):
            return default
        key = next((k for k in cur if k.lower() == part.lower()), None)
        if key is None:
            return default
        cur = cur[key]
    return cur


@dataclass
class Resource:
    id: str
    name: str
    type: str
    location: str = ""
    zones: list = field(default_factory=list)
    sku: Any = None
    kind: str = ""
    properties: dict = field(default_factory=dict)
    tags: dict = field(default_factory=dict)
    module: str = "workload"  # workload | hub

    @property
    def rtype(self) -> str:
        return self.type.lower()

    @classmethod
    def from_dict(cls, d: dict, module: str = "workload") -> "Resource":
        return cls(
            id=d["id"], name=d["name"], type=d["type"], location=(d.get("location") or "").lower(),
            zones=[str(z) for z in (d.get("zones") or [])], sku=d.get("sku"), kind=d.get("kind") or "",
            properties=d.get("properties") or {}, tags=d.get("tags") or {}, module=d.get("module", module),
        )


@dataclass
class Inventory:
    resources: list
    primary_region: str = "swedencentral"
    secondary_region: str = "norwayeast"

    def of_type(self, *types: str) -> list:
        wanted = {t.lower() for t in types}
        return [r for r in self.resources if r.rtype in wanted]

    def counterpart_exists(self, r: Resource) -> bool:
        """True when another resource of the same type lives in the secondary region."""
        return any(o.rtype == r.rtype and o.location == self.secondary_region for o in self.resources)

    @property
    def has_secondary(self) -> bool:
        return any(r.location == self.secondary_region for r in self.resources)


@dataclass
class Finding:
    id: str
    area: str  # compute | data | network-edge | identity-secrets | backup-dr | observability
    severity: str
    title: str
    resource: str
    tier: int
    scope: str  # zone | region | both | n/a
    evidence: list
    dr_effect: str = ""
    remediation: str = ""
    narrative: str = ""
    blast_radius: list = field(default_factory=list)
    priority: float = 0.0
    source: str = "agent"  # agent | azqr | wara
    sources: list = field(default_factory=list)  # tools that independently reported the same issue
    citations: list = field(default_factory=list)  # tool recommendation ids / links, cited rather than re-derived

    def to_dict(self) -> dict:
        d = asdict(self)
        d["targets"] = TIER_TARGETS[self.tier]
        return d
