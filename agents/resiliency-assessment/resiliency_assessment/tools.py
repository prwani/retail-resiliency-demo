"""Adapters for external assessment tools. Their findings are ingested and cited, never re-derived.

- azqr: Azure Quick Review (official release binary). We run `azqr scan` and read its JSON output.
- WARA: Well-Architected Reliability Assessment collector/analyzer. We only read outputs the user produced
  (collector JSON or analyzer XLSX); real outputs stay local and git-ignored.

Field names differ between tool versions, so rows are read through tolerant, case-insensitive aliases.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path




class ToolRunViolation(Exception):
    pass


def _norm(k: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(k).lower())


def pick(row: dict, *aliases: str, default=""):
    lookup = {_norm(k): v for k, v in row.items()}
    for a in aliases:
        v = lookup.get(_norm(a))
        if v not in (None, ""):
            return v
    return default


def _row(source: str, row: dict, rec: dict | None = None) -> dict | None:
    rec = rec or {}
    rid = str(pick(row, "resourceId", "ResourceID", "id", "impactedResourceId"))
    rec_id = str(pick(row, "recommendationId", "recommendationTypeId", "ruleId", "checkId") or "")
    if not rid and not rec_id:
        return None
    text = pick(row, "recommendation", "recommendationTitle", "description", "shortDescription", "problem") or \
        pick(rec, "recommendation", "description", "shortDescription", "problem") or rec_id
    return {
        "source": source,
        "rec_id": rec_id,
        "resource_id": rid,
        "resource_name": rid.rstrip("/").rsplit("/", 1)[-1] if rid else str(pick(row, "name")),
        "type": str(pick(row, "type", "resourceType", "Resource Type") or pick(rec, "resourceType", "type")),
        "impact": str(pick(row, "impact") or pick(rec, "impact") or "Medium").capitalize(),
        "category": str(pick(row, "recommendationControl", "category", "pillar") or pick(rec, "category", "pillar")),
        "recommendation": str(text),
        "link": str(pick(row, "learnMore", "learnMoreLink") or pick(rec, "learnMore", "learnMoreLink")),
    }


def _rows_from_doc(doc, keys: tuple) -> list:
    if isinstance(doc, list):
        return [r for r in doc if isinstance(r, dict)]
    if isinstance(doc, dict):
        for k in doc:
            if _norm(k) in keys and isinstance(doc[k], list):
                return [r for r in doc[k] if isinstance(r, dict)]
    return []


def load_azqr(path: Path) -> list:
    """`path` is an azqr JSON file or a directory of per-table JSON files (`*impacted*.json`)."""
    path = Path(path)
    files = sorted(path.glob("*.json")) if path.is_dir() else [path]
    out = []
    for f in files:
        if path.is_dir() and "impacted" not in f.name.lower() and len(files) > 1:
            continue
        doc = json.loads(f.read_text(encoding="utf-8"))
        for row in _rows_from_doc(doc, ("impacted", "impactedresources", "recommendationsimpacted")):
            r = _row("azqr", row)
            if r:
                out.append(r)
    return out


def _xlsx_rows(path: Path) -> dict:
    try:
        import openpyxl  # optional: only needed for WARA analyzer workbooks
    except ImportError as e:
        raise RuntimeError("reading WARA .xlsx needs openpyxl (pip install openpyxl) or pass the collector JSON") from e
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    sheets = {}
    for ws in wb.worksheets:
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            continue
        # analyzer sheets carry banner rows above the real header
        hi = next((i for i, r in enumerate(rows[:40]) if {"id", "name"} <= {_norm(c) for c in r if c is not None}), 0)
        head = [str(h) if h is not None else "" for h in rows[hi]]
        sheets[ws.title] = [dict(zip(head, r)) for r in rows[hi + 1:] if any(c is not None for c in r)]
    wb.close()
    return sheets


def load_wara(path: Path) -> list:
    """`path` is a WARA collector JSON, analyzer XLSX, or a directory holding either."""
    path = Path(path)
    files = [f for f in sorted(path.iterdir()) if f.suffix.lower() in (".json", ".xlsx")] if path.is_dir() else [path]
    out = []
    for f in files:
        if f.suffix.lower() == ".xlsx":
            sheets = _xlsx_rows(f)
            impacted = next((v for k, v in sheets.items() if "impacted" in k.lower()), [])
            recs_rows = next((v for k, v in sheets.items() if "recommend" in k.lower() or "action" in k.lower()), [])
        else:
            doc = json.loads(f.read_text(encoding="utf-8"))
            impacted = _rows_from_doc(doc, ("impactedresources",))
            recs_rows = _rows_from_doc(doc, ("recommendationobject", "recommendations"))
        recs = {str(pick(r, "recommendationId", "recommendationTypeId", "aprlGuid")): r for r in recs_rows}
        for row in impacted:
            key = str(pick(row, "recommendationId", "recommendationTypeId", "aprlGuid"))
            r = _row("wara", row, recs.get(key))
            if r:
                out.append(r)
    return out


def _resolve(cmd: list) -> list:
    # Windows az/azqr shims (.cmd) are not found by CreateProcess without an explicit path
    exe = shutil.which(cmd[0])
    return [exe, *cmd[1:]] if exe else cmd


def run_azqr(subscription: str, resource_groups: list, out_dir: Path, runner=None) -> Path:
    """Run the official azqr binary (`azqr scan`) to produce JSON. Only `azqr scan` is permitted; it is read-only."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = ["azqr", "scan", "--subscription-id", subscription, "--json", "--output-name", str(out_dir / "azqr")]
    for g in resource_groups:
        cmd += ["--resource-group", g]
    if cmd[:2] != ["azqr", "scan"]:
        raise ToolRunViolation("only `azqr scan` may be invoked")
    (runner or (lambda c: subprocess.run(_resolve(c), check=True, shell=False)))(cmd)
    return out_dir
