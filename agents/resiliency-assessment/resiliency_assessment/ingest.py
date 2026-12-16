"""Evidence agent: turns azqr/WARA rows into findings (cited, not re-derived) and merges corroborating reports."""
from __future__ import annotations

import re

from .models import Finding, Inventory, Resource
from .tiers import area_of_type, tier_of

IMPACT_SEVERITY = {"High": "high", "Medium": "medium", "Low": "low"}
TOPICS = [("zone", r"zone"), ("region", r"geo|replica|cross-region|secondary|failover|paired"),
          ("backup", r"backup|restore|retention"), ("monitoring", r"diagnostic|log|alert|monitor"),
          ("network", r"private|public network|firewall|nsg|vnet"), ("sku", r"\bsku\b|tier|premium|standard")]


def topic_of(text: str) -> str:
    for name, pat in TOPICS:
        if re.search(pat, text, re.I):
            return name
    return "other"


def scope_of(topic: str) -> str:
    return {"zone": "zone", "region": "region", "backup": "region"}.get(topic, "n/a")


def ingest(rows: list, inv: Inventory) -> list:
    by_name = {r.name.lower(): r for r in inv.resources}
    merged: dict = {}
    n = 0
    for row in rows:
        res = by_name.get(row["resource_name"].lower()) or Resource(
            id=row["resource_id"], name=row["resource_name"] or "unknown", type=row["type"] or "unknown")
        topic = topic_of(row["recommendation"])
        key = (res.name.lower(), topic) if topic != "other" else (res.name.lower(), row["rec_id"] or row["recommendation"][:60])
        cite = f"{row['source']}:{row['rec_id']}" + (f" ({row['link']})" if row["link"] else "")
        if key in merged:
            f = merged[key]
            if row["source"] not in f.sources:
                f.sources.append(row["source"])
            f.citations.append(cite)
            f.evidence.append(f"{row['source']}: {row['recommendation']}")
            if IMPACT_SEVERITY.get(row["impact"], "medium") == "high":
                f.severity = "high"
            continue
        n += 1
        merged[key] = Finding(
            id=f"{row['source'].upper()[:4]}-{n:03d}", area=area_of_type(res.type), severity=IMPACT_SEVERITY.get(row["impact"], "medium"),
            title=row["recommendation"][:140], resource=res.name, tier=tier_of(res), scope=scope_of(topic),
            evidence=[f"{row['source']}: {row['recommendation']}"], remediation=row["link"] or "See tool recommendation.",
            source=row["source"], sources=[row["source"]], citations=[cite])
    return list(merged.values())
