"""Turn assessment findings plus a target catalog into hypothesis-driven experiments and DR drills."""
from __future__ import annotations

from .actions import BY_TARGET_TYPE, CATALOG

# Mirrors docs/dr/dr-plan.md tiers (minutes). RPO is informational text, verified by the drill where measurable.
TIER_TARGETS = {1: {"rtoMinutes": 15, "rpo": "<= 5 s SQL, seconds Cosmos"},
                2: {"rtoMinutes": 240, "rpo": "<= 5 min PostgreSQL"},
                3: {"rtoMinutes": 480, "rpo": "none"}}
SEVERITY_RANK = {"critical": 4, "high": 3, "medium": 2, "low": 1, "info": 0}


def _text(f: dict) -> str:
    return " ".join([f.get("title", ""), f.get("resource", "")] + f.get("evidence", []) + f.get("blast_radius", [])).lower()


def related_findings(target: dict, findings: list) -> list:
    short = target["type"].split("/")[-1].lower()
    name = target["name"].lower()
    return [f for f in findings if name in _text(f) or short in _text(f)]


def build(report: dict, config: dict, kind: str = "all") -> dict:
    findings = report.get("findings", [])
    out, unmatched = [], []
    for t in config.get("targets", []):
        specs = BY_TARGET_TYPE.get(t["type"].lower(), [])
        hits = related_findings(t, findings)
        if not specs:
            unmatched.append({"target": t["name"], "reason": "no catalogued action for this resource type"})
            continue
        if not hits:
            unmatched.append({"target": t["name"], "reason": "no assessment finding references it"})
            continue
        tier = min((f["tier"] for f in hits), default=t.get("tier", 2))
        top = max(hits, key=lambda f: f.get("priority", 0))
        for spec in specs:
            if kind != "all" and spec.kind != kind:
                continue
            tgt = TIER_TARGETS.get(tier, TIER_TARGETS[3])
            exp_id = f"{'CHX' if spec.kind == 'chaos' else 'DRL'}-{len(out) + 1:03d}"
            out.append({
                "id": exp_id, "kind": spec.kind, "action": spec.name, "description": spec.description,
                "target": {k: t[k] for k in ("name", "type", "resourceGroup") if k in t} | {"module": t.get("module", "workload"),
                                                                                           "params": t.get("params", {})},
                "tier": tier,
                "hypothesis": spec.hypothesis,
                "steadyState": {"minSuccessRatio": config.get("steadyStateMinSuccessRatio", 0.99), "samples": 5},
                "blastRadius": sorted({b for f in hits for b in f.get("blast_radius", [])} | {t["name"]}),
                "abortConditions": {"maxConsecutiveProbeFailures": config.get("abortAfterFailedProbes", 12),
                                    "maxSeconds": 2 * tgt["rtoMinutes"] * 60},
                "rtoTargetMinutes": tgt["rtoMinutes"], "rpoTarget": tgt["rpo"],
                "rollbackDescription": "re-run the inverse action" if spec.rollback else "none (non-destructive; see artifacts)",
                "manualSteps": list(spec.manual_steps), "leavesArtifacts": spec.leaves_artifacts,
                "derivedFrom": sorted({f["id"] for f in hits}),
                "priority": top.get("priority", 0), "severity": top["severity"],
            })
    out.sort(key=lambda e: (-e["priority"], e["id"]))
    for i, e in enumerate(out, 1):  # stable ids after prioritization
        e["id"] = f"{'CHX' if e['kind'] == 'chaos' else 'DRL'}-{i:03d}"
    return {"experiments": out, "unmatchedTargets": unmatched}


def commands_for(exp: dict, sub: str) -> tuple:
    spec = CATALOG[exp["action"]]
    inject = spec.inject(exp["target"], sub) if spec.inject else []
    rollback = spec.rollback(exp["target"], sub) if spec.rollback else []
    return inject, rollback
