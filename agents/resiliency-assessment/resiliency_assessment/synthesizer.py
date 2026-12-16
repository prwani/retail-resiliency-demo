"""Synthesizer: merges tool findings with failure-path and plan-verification findings, ranks and renders."""
from __future__ import annotations

import json
from collections import Counter

from . import ingest, paths, plan as planmod
from .graph import Graph, annotate
from .models import SEVERITY_WEIGHT, TIER_TARGETS, Finding, Inventory, redact
from .tiers import tier_of


def prioritize(findings: list) -> None:
    for f in findings:
        blast = 1 + min(len(f.blast_radius), 5) * 0.2
        corroboration = 1.25 if len(set(f.sources)) > 1 else 1.0
        f.priority = round(SEVERITY_WEIGHT[f.severity] * TIER_TARGETS[f.tier]["weight"] * blast * corroboration, 1)


def assess(inv: Inventory, narrator, tool_rows: dict, plan_rows: list) -> dict:
    """tool_rows: {"azqr": [...], "wara": [...]} from tools.load_*; an empty list means the tool was not provided."""
    graph = Graph(inv)
    tool_findings = ingest.ingest([r for rows in tool_rows.values() for r in rows], inv)
    path_findings = paths.run(inv, graph)
    plan_findings, unverifiable = planmod.run(inv, plan_rows)
    gaps = []
    for tool in ("azqr", "wara"):
        if not tool_rows.get(tool):
            gaps.append(Finding(
                id=f"GAP-{tool.upper()}", area="gap", severity="medium", title=f"No {tool} results supplied", resource=tool,
                tier=1, scope="n/a", evidence=[f"no {tool} input provided"],
                dr_effect="Per-resource configuration and best-practice checks are not covered by this report.",
                remediation=f"Run {tool} (see README) and pass its output with --{tool}."))
    findings = tool_findings + path_findings + plan_findings + gaps
    annotate([f for f in findings if not f.blast_radius], graph)
    prioritize(findings)
    findings.sort(key=lambda f: (-f.priority, f.id))

    by_area: dict = {}
    for f in findings:
        by_area.setdefault(f.area, []).append(f)
    texts = {}
    for area, chunk in by_area.items():
        texts.update(narrator.narrate(area, [f.to_dict() for f in chunk]))
    for f in findings:
        f.narrative = texts.get(f.id, "")

    report = {
        "schemaVersion": 2,
        "mode": narrator.name,
        "regions": {"primary": inv.primary_region, "secondary": inv.secondary_region},
        "toolCoverage": {t: len(rows) for t, rows in tool_rows.items()},
        "inventory": {"resources": len(inv.resources), "byModule": dict(Counter(r.module for r in inv.resources)),
                      "byType": dict(sorted(Counter(r.type for r in inv.resources).items()))},
        "summary": {
            "total": len(findings),
            "by_severity": dict(Counter(f.severity for f in findings)),
            "by_scope": dict(Counter(f.scope for f in findings)),
            "by_area": dict(Counter(f.area for f in findings)),
            "by_source": dict(Counter(s for f in findings for s in (f.sources or [f.source]))),
            "by_tier": {str(k): v for k, v in sorted(Counter(f.tier for f in findings).items())},
        },
        "findings": [f.to_dict() for f in findings],
        "dependencyGraph": {"edges": graph.edges()},
        "singlePointsOfFailure": graph.single_points_of_failure(tier_of),
        "zoneImpact": [graph.zone_scope(z) for z in ("1", "2", "3")],
        "drillCandidates": {"unverifiablePlanRows": unverifiable, "journeyFindings": [f.id for f in path_findings]},
    }
    report["executiveSummary"] = narrator.summarize(report)
    return report


def to_markdown(report: dict) -> str:
    s = report["summary"]
    out = ["# Agentic resiliency assessment", "",
           f"Mode: `{report['mode']}`. Regions: {report['regions']['primary']} (primary), "
           f"{report['regions']['secondary']} (secondary). Resources: {report['inventory']['resources']}. "
           f"Tool rows ingested: {report['toolCoverage']}.", "",
           "Per-resource configuration findings come from azqr and WARA and are cited, not re-derived. "
           "This report adds journey and dependency reasoning, DR plan verification, prioritization and gaps.", "",
           "## Executive summary", "", report["executiveSummary"], "", "## Summary", "", "| Dimension | Counts |", "|---|---|"]
    for k, label in (("by_severity", "Severity"), ("by_source", "Source"), ("by_scope", "Scope (zone vs region)"),
                     ("by_area", "Area"), ("by_tier", "Tier")):
        out.append(f"| {label} | {', '.join(f'{a}: {b}' for a, b in s[k].items())} |")
    out += ["", "## Recovery-target gaps by tier", "", "| Tier | RPO target | RTO target | Findings |", "|---|---|---|---|"]
    for t, tg in TIER_TARGETS.items():
        n = sum(1 for f in report["findings"] if f["tier"] == t and f["severity"] != "info")
        out.append(f"| {t} | {tg['rpo']} | {tg['rto']} | {n} |")
    out += ["", "## Prioritized findings", ""]
    for i, f in enumerate(report["findings"], 1):
        out += [f"### {i}. [{f['severity'].upper()}] {f['title']} ({f['id']})", "",
                f"- Resource: `{f['resource']}`; tier {f['tier']}; scope: {f['scope']}; area: {f['area']}; "
                f"source: {', '.join(f['sources'] or [f['source']])}; priority {f['priority']}",
                f"- Evidence: {'; '.join(f['evidence'])}"]
        if f["citations"]:
            out.append(f"- Citations: {'; '.join(f['citations'])}")
        out += [f"- Recovery impact: {f['dr_effect'] or 'n/a'}",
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
    out += ["", "## Drill candidates (not verifiable statically)", ""]
    out += [f"- {r['service']} (tier {r['tier']}): {r['standby']}" for r in report["drillCandidates"]["unverifiablePlanRows"]] or ["- none"]
    out += ["", "_Read-only assessment. No Azure resources were changed._", ""]
    return "\n".join(out)


def render(report: dict, redact_ids: bool = True) -> tuple:
    js, md = json.dumps(report, indent=2), to_markdown(report)
    return (redact(js), redact(md)) if redact_ids else (js, md)
