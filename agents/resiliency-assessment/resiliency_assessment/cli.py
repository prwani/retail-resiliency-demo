"""Command line: python -m resiliency_assessment --offline | --config assessment.config.json [--azqr PATH] [--wara PATH]"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .discovery import discover_fixture, discover_live
from .llm import pick_narrator
from .plan import load_plan
from .synthesizer import assess, render
from .tools import load_azqr, load_wara, run_azqr

HERE = Path(__file__).resolve().parent.parent
FIXTURES = HERE / "fixtures"
DEFAULT_FIXTURE = FIXTURES / "inventory.json"
REAL_PLAN = HERE.parent.parent / "docs" / "dr" / "dr-plan.md"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Read-only agentic resiliency assessment")
    ap.add_argument("--offline", action="store_true", help="sanitized fixtures (inventory, azqr, WARA, plan) and template narrator")
    ap.add_argument("--fixture", type=Path, default=DEFAULT_FIXTURE)
    ap.add_argument("--config", type=Path, help="live discovery config (git-ignored, contains subscription IDs)")
    ap.add_argument("--azqr", type=Path, default=os.environ.get("AZQR_OUTPUT"), help="azqr JSON file/dir (env AZQR_OUTPUT)")
    ap.add_argument("--wara", type=Path, default=os.environ.get("WARA_OUTPUT"), help="WARA collector JSON / analyzer XLSX (env WARA_OUTPUT)")
    ap.add_argument("--run-azqr", action="store_true", help="run `azqr scan` (read-only) for the config's resource groups")
    ap.add_argument("--plan", type=Path, default=REAL_PLAN)
    ap.add_argument("--out", type=Path, default=HERE / "reports", help="output directory (git-ignored)")
    ap.add_argument("--no-redact", action="store_true", help="keep GUIDs in reports (local use only)")
    args = ap.parse_args(argv)

    live = bool(args.config) and not args.offline
    if live:
        cfg = json.loads(args.config.read_text(encoding="utf-8"))
        inv = discover_live(cfg)
        if args.run_azqr:
            wl = cfg["workload"]
            args.azqr = run_azqr(wl["subscription"], wl["resourceGroups"], args.out / "azqr")
        plan_path = args.plan
    else:
        inv = discover_fixture(args.fixture)
        if args.offline:
            args.azqr, args.wara = FIXTURES / "azqr-sample.json", FIXTURES / "wara-sample.json"
        plan_path = FIXTURES / "dr-plan-sample.md" if args.offline else args.plan

    tool_rows = {"azqr": load_azqr(args.azqr) if args.azqr else [], "wara": load_wara(args.wara) if args.wara else []}
    plan_rows = load_plan(plan_path) if Path(plan_path).exists() else []
    report = assess(inv, pick_narrator(offline=args.offline or not live), tool_rows, plan_rows)
    js, md = render(report, redact_ids=not args.no_redact)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "assessment.json").write_text(js, encoding="utf-8")
    (args.out / "assessment.md").write_text(md, encoding="utf-8")
    print(f"{report['summary']['total']} findings -> {args.out} (mode: {report['mode']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
