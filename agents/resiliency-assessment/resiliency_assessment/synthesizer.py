"""Orchestration and synthesis: run analysis agents, build the graph, rank, and render the report."""
from __future__ import annotations

from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from .analyzers import ANALYZERS, tier_of
from .graph import Graph, annotate
from .models import SEVERITY_WEIGHT, TIER_TARGETS, Inventory, redact


def prioritize(findings: list) -> None:
    for f in findings:
        blast = 1 + min(len(f.blast_radius), 5) * 0.2
        f.priority = round(SEVERITY_WEIGHT[f.severity] * TIER_TARGETS[f.tier]["weight"] * blast, 1)


def assess(inv: Inventory, narrator) -> dict:
    with ThreadPoolExecutor(max_workers=len(ANALYZERS)) as pool:
        per_area = list(pool.map(lambda cls: cls(inv).run(), ANALYZERS))
    findings = [f for chunk in per_area for f in chunk]
    graph = Graph(inv)
    annotate(findings, graph)
    prioritize(findings)
    findings.sort(key=lambda f: (-f.priority, f.id))

    # narration is per area so each "agent" sees only its own evidence
    texts = {}
    for chunk in per_area:
        if chunk:
            texts.update(narrator.narrate(chunk[0].area, [f.to_dict() for f in chunk]))
    for f in findings:
        f.narrative = texts.get(f.id, "")

    report = {
        "schemaVersion": 1,
        "mode": narrator.name,
        "regions": {"primary": inv.primary_region, "secondary": inv.secondary_region},
        "inventory": {"resources": len(inv.resources),
                      "byModule": dict(Counter(r.module for r in inv.resources)),
                      "byType": dict(sorted(Counter(r.type for r in inv.resources).items()))},
        "summary": {
            "total": len(findings),
            "by_severity": dict(Counter(f.severity for f in findings)),
            "by_scope": dict(Counter(f.scope for f in findings)),
            "by_area": dict(Counter(f.area for f in findings)),
            "by_tier": {str(k): v for k, v in sorted(Counter(f.tier for f in findings).items())},
        },
        "findings": [f.to_dict() for f in findings],
        "dependencyGraph": {"edges": graph.edges()},
        "singlePointsOfFailure": graph.single_points_of_failure(tier_of),
        "zoneImpact": [graph.zone_scope(z) for z in ("1", "2", "3")],
    }
    report["executiveSummary"] = narrator.summarize(report)
    return report


def to_markdown(report: dict) -> str:
    s = report["summary"]
    out = ["# Agentic resiliency assessment", "",
           f"Mode: `{report['mode']}`. Regions: {report['regions']['primary']} (primary), "
           f"{report['regions']['secondary']} (secondary). Resources assessed: {report['inventory']['resources']}.", "",
           "## Executive summary", "", report["executiveSummary"], "",
           "## Summary", "", "| Dimension | Counts |", "|---|---|"]
    for k, label in (("by_severity", "Severity"), ("by_scope", "Scope (zone vs region)"), ("by_area", "Area"),
                     ("by_tier", "Tier")):
        out.append(f"| {label} | {', '.join(f'{a}: {b}' for a, b in s[k].items())} |")
    out += ["", "## Recovery-target gaps by tier", "", "| Tier | RPO target | RTO target | Findings |", "|---|---|---|---|"]
    for t, tg in TIER_TARGETS.items():
        n = sum(1 for f in report["findings"] if f["tier"] == t and f["severity"] != "info")
        out.append(f"| {t} | {tg['rpo']} | {tg['rto']} | {n} |")
    out += ["", "## Prioritized findings", ""]
    for i, f in enumerate(report["findings"], 1):
        out += [f"### {i}. [{f['severity'].upper()}] {f['title']} ({f['id']})", "",
                f"- Resource: `{f['resource']}`; tier {f['tier']}; scope: {f['scope']}; area: {f['area']}; priority {f['priority']}",
                f"- Evidence: {'; '.join(f['evidence'])}",
                f"- Recovery impact: {f['dr_effect'] or 'n/a'}",
                f"- Blast radius: {', '.join(f['blast_radius']) or 'none'}",
                f"- Remediation: {f['remediation'] or 'n/a'}"]
        if f["narrative"]:
            out.append(f"- Analysis: {f['narrative']}")
        out.append("")
    out += ["## Single points of failure (no secondary-region twin)", ""]
    out += [f"- `{x['resource']}` (tier {x['tier']}) is needed by: {', '.join(x['dependents'])}"
            for x in report["singlePointsOfFailure"]] or ["- none"]
    out += ["", "## Zone impact (resources pinned to one zone)", ""]
    out += [f"- Zone {z['zone']}: pinned {', '.join(z['pinned']) or 'none'}; affected {', '.join(z['affected']) or 'none'}"
            for z in report["zoneImpact"]]
    out += ["", "_Read-only assessment. No Azure resources were changed._", ""]
    return "\n".join(out)


def render(report: dict, redact_ids: bool = True) -> tuple:
    import json
    js, md = json.dumps(report, indent=2), to_markdown(report)
    return (redact(js), redact(md)) if redact_ids else (js, md)
