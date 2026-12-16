"""Command line: python -m resiliency_assessment --offline | --config assessment.json"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .discovery import discover_fixture, discover_live
from .llm import pick_narrator
from .synthesizer import assess, render

HERE = Path(__file__).resolve().parent.parent
DEFAULT_FIXTURE = HERE / "fixtures" / "inventory.json"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Read-only agentic resiliency assessment")
    ap.add_argument("--offline", action="store_true", help="use fixture inventory and the deterministic narrator")
    ap.add_argument("--fixture", type=Path, default=DEFAULT_FIXTURE)
    ap.add_argument("--config", type=Path, help="live discovery config (git-ignored, contains subscription IDs)")
    ap.add_argument("--out", type=Path, default=HERE / "reports", help="output directory (git-ignored)")
    ap.add_argument("--no-redact", action="store_true", help="keep GUIDs in reports (local use only)")
    args = ap.parse_args(argv)

    if args.offline or not args.config:
        inv = discover_fixture(args.fixture)
        narrator = pick_narrator(offline=args.offline)
    else:
        inv = discover_live(json.loads(args.config.read_text(encoding="utf-8")))
        narrator = pick_narrator(offline=False)

    report = assess(inv, narrator)
    js, md = render(report, redact_ids=not args.no_redact)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "assessment.json").write_text(js, encoding="utf-8")
    (args.out / "assessment.md").write_text(md, encoding="utf-8")
    print(f"{report['summary']['total']} findings -> {args.out} (mode: {report['mode']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
