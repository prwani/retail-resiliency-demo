"""python -m chaos_drill {plan|run} --report assessment.json --config chaos-drill.config.json [options]

Default is a dry run. Live execution needs --execute and an interactive 'yes' per experiment.
--simulate uses the offline world (no Azure) and cannot be combined with --execute.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import planning, report as reporting
from .engine import Context, run_all
from .probes import FakeClock, HttpProbe, RealClock, SimWorld
from .safety import Policy, SafetyViolation, command_violations, interactive_approver

HERE = Path(__file__).resolve().parent.parent
FIX = HERE / "fixtures"


def _resolve(cmd: list) -> list:
    # Windows az/azqr shims (.cmd) are not found by CreateProcess without an explicit path
    exe = shutil.which(cmd[0])
    return [exe, *cmd[1:]] if exe else cmd


def _live_runner(cmd: list):
    subprocess.run(_resolve(cmd), check=True, shell=False)


def _lag_fn(cfg: dict):
    cmd = cfg.get("rpoCommand")
    if not cmd:
        return None
    if command_violations(cmd) or not any(v in cmd for v in ("show", "list", "query")):
        raise SafetyViolation("rpoCommand must be a read-only az command")
    return lambda: float(subprocess.run(_resolve(cmd), check=True, capture_output=True, text=True, shell=False).stdout.strip())


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Chaos and DR drill agents (dry-run by default)")
    ap.add_argument("command", choices=["plan", "run"])
    ap.add_argument("--kind", choices=["all", "chaos", "drill"], default="all")
    ap.add_argument("--report", type=Path, help="assessment JSON report (schemaVersion 2)")
    ap.add_argument("--config", type=Path, help="git-ignored config: subscription, allow-list, targets")
    ap.add_argument("--only", help="comma-separated experiment IDs")
    ap.add_argument("--simulate", action="store_true", help="offline simulation with sanitized fixtures")
    ap.add_argument("--execute", action="store_true", help="really run against Azure (asks approval per experiment)")
    ap.add_argument("--out", type=Path, default=HERE / "reports")
    args = ap.parse_args(argv)

    if args.simulate and args.execute:
        ap.error("--simulate and --execute are mutually exclusive")
    if args.simulate:
        args.report = args.report or FIX / "assessment-report-sample.json"
        args.config = args.config or FIX / "config-sample.json"
    if not (args.report and args.config):
        ap.error("--report and --config are required (or use --simulate)")
    rep = json.loads(args.report.read_text(encoding="utf-8"))
    cfg = json.loads(args.config.read_text(encoding="utf-8"))
    plan = planning.build(rep, cfg, args.kind)
    if args.only:
        wanted = set(args.only.split(","))
        plan["experiments"] = [e for e in plan["experiments"] if e["id"] in wanted]

    policy = Policy.from_config(cfg)
    sub = os.environ.get("CHAOS_DRILL_SUBSCRIPTION") or cfg.get("subscription", "")
    if args.execute and (not sub or not policy.allowed_resource_groups):
        ap.error("--execute needs a subscription and a non-empty allowedResourceGroups list")

    if args.simulate:
        clock = FakeClock()
        world = SimWorld(json.loads((FIX / "simulation.json").read_text(encoding="utf-8")), clock, lag_seconds=2.0)
        ctx = Context(policy, world.run, world, clock, lambda e: True, sub, simulate=True, interval=5.0,
                      observe_seconds=cfg.get("observeSeconds", 120), lag_fn=world.replication_lag_seconds, arm=world.arm)
        mode = "simulation"
    else:
        urls = [u for u in [os.environ.get("STOREFRONT_URL")] if u] or cfg.get("storefrontUrls", [])
        if args.execute and not urls:
            ap.error("--execute needs STOREFRONT_URL or storefrontUrls for steady-state probes")
        ctx = Context(policy, _live_runner, HttpProbe(urls), RealClock(), interactive_approver, sub, execute=args.execute,
                      observe_seconds=cfg.get("observeSeconds", 120), lag_fn=_lag_fn(cfg) if args.execute else None)
        mode = "live" if args.execute else "dry-run"

    results = [{"id": e["id"], "kind": e["kind"], "action": e["action"], "target": e["target"]["name"], "tier": e["tier"],
                "hypothesis": e["hypothesis"], "status": "planned", "note": "plan only"} for e in plan["experiments"]] \
        if args.command == "plan" else run_all(plan["experiments"], ctx)
    rep_out = reporting.build("dry-run" if args.command == "plan" else mode, plan, results)
    js, md = reporting.render(rep_out)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "drill-report.json").write_text(js, encoding="utf-8")
    (args.out / "drill-report.md").write_text(md, encoding="utf-8")
    print(f"{len(results)} experiments ({rep_out['mode']}) -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
