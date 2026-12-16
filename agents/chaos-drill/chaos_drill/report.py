"""Report rendering (JSON + Markdown). GUIDs are masked."""
from __future__ import annotations

import json
import re

_GUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


def redact(text: str) -> str:
    return _GUID.sub("<GUID>", text)


def build(mode: str, plan: dict, results: list, readiness: dict | None = None) -> dict:
    drills = [r for r in results if r["kind"] == "drill" and r["status"] in ("executed", "aborted")]
    return {"schemaVersion": 2, "mode": mode, "readiness": readiness or {"verdict": "unknown", "runnable": 0, "blocked": 0, "items": []},
            "unmatchedTargets": plan["unmatchedTargets"], "results": results,
            "summary": {"total": len(results), "byStatus": _count(results, "status"),
                        "byVerdict": _count([r for r in results if "verdict" in r], "verdict"),
                        "rtoMeasured": [{"id": r["id"], "target": r["target"], "measuredSeconds": r.get("measuredRtoSeconds"),
                                         "targetSeconds": r.get("rtoTargetSeconds")} for r in drills]}}


def _count(rows, key):
    out: dict = {}
    for r in rows:
        out[r[key]] = out.get(r[key], 0) + 1
    return out


def to_markdown(report: dict) -> str:
    rd = report["readiness"]
    out = ["# Chaos and DR drill report", "", f"Mode: **{report['mode']}**. " + (
        "Nothing was executed against Azure." if report["mode"] in ("dry-run", "simulation") else "Executed with per-experiment approval."),
        "", "## DR readiness", "", f"Verdict: **{rd['verdict']}** ({rd['runnable']} runnable, {rd['blocked']} blocked)", ""]
    if rd["verdict"] in ("none", "unknown"):
        out += ["**STOPPED: no experiment is runnable because the required DR capability does not exist (or could not be "
                "verified). Nothing was run. Fix the items below, re-run the assessment, then retry.**", ""]
    for it in rd["items"]:
        out.append(f"- {it['id']} {it['action']} on {it['target']}: **{it['status']}**" +
                   (f" - {it['reason']}. Remediation: {it['remediation']}" if it["status"] != "ready" else ""))
    out += ["", f"Status counts: {report['summary']['byStatus']}; verdicts: {report['summary']['byVerdict']}", "",
        "| ID | Kind | Action | Target | Tier | Status | Verdict | Measured RTO / target | Success ratio |", "|---|---|---|---|---|---|---|---|---|"]
    for r in report["results"]:
        rto = f"{r['measuredRtoSeconds']}s / {r['rtoTargetSeconds']}s" if r.get("measuredRtoSeconds") is not None else "n/a"
        out.append(f"| {r['id']} | {r['kind']} | {r['action']} | {r['target']} | {r['tier']} | {r['status']} | "
                   f"{r.get('verdict', '-')} | {rto} | {r.get('successRatio', '-')} |")
    out += [""]
    for r in report["results"]:
        out += [f"## {r['id']}: {r['action']} on {r['target']}", "", f"- Hypothesis: {r['hypothesis']}", f"- Status: {r['status']}"]
        for k in ("reason", "remediation", "note", "aborted", "rollbackError", "artifacts", "rpoEvidence"):
            if r.get(k):
                out.append(f"- {k}: {r[k]}")
        if r.get("steps"):
            out += [f"- Manual step: {s}" for s in r["steps"]]
        if r.get("rolledBack") is not None and "rolledBack" in r:
            out.append(f"- Rolled back: {r['rolledBack']}; recovery after rollback: {r.get('recoverySecondsAfterRollback')}s")
        out.append("")
    if report["unmatchedTargets"]:
        out += ["## Targets without an experiment", ""] + [f"- {u['target']}: {u['reason']}" for u in report["unmatchedTargets"]] + [""]
    return "\n".join(out)


def render(report: dict) -> tuple:
    return redact(json.dumps(report, indent=2, default=str)), redact(to_markdown(report))
