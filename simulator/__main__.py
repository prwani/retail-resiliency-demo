"""CLI: python -m simulator {run,report,phase,login} ..."""
import argparse
import asyncio
import sys
from pathlib import Path

from simulator import PHASES
from simulator.appinsights import AppInsightsSink
from simulator.config import RunConfig, load_credentials, parse_outage, validate_base_url
from simulator.report import build_report
from simulator.runner import Simulator, set_phase


def build_parser():
    parser = argparse.ArgumentParser(prog="python -m simulator", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="generate load and record events")
    run.add_argument("--base-url", default="http://127.0.0.1:4173")
    run.add_argument("--run-id", required=True)
    run.add_argument("--phase", choices=PHASES, default="baseline",
                     help="default phase; overridden live by `phase` command (phase.txt)")
    run.add_argument("--users", type=int, default=3)
    run.add_argument("--duration", type=float, default=120, help="seconds (use 86400+ for soak)")
    run.add_argument("--ramp", type=float, default=10, help="seconds over which users start")
    run.add_argument("--think", type=float, default=3, help="mean think time seconds")
    run.add_argument("--browser", choices=["chromium", "firefox", "webkit"], default="chromium")
    run.add_argument("--headed", action="store_true")
    run.add_argument("--auth", choices=["auto", "none", "app", "entra", "storage-state"], default="auto")
    run.add_argument("--out", type=Path, default=Path("simulator") / "runs")
    run.add_argument("--resume", action="store_true", help="continue an existing run dir; --duration adds time from now")
    run.add_argument("--confirm-timeout", type=float, default=60)
    run.add_argument("--reconcile-every", type=float, default=300)
    run.add_argument("--seed", type=int)
    run.add_argument("--appinsights", action="store_true",
                     help=f"optional best-effort emit; needs SIM_APPINSIGHTS_CONNECTION_STRING")
    run.add_argument("--mock", action="store_true", help="dry run against an in-process fake storefront")
    run.add_argument("--mock-outage", help="START-END seconds of scripted outage (mock only)")
    run.add_argument("--mock-lose", type=int, default=0, help="orders dropped at outage end (mock only)")
    report = sub.add_parser("report", help="(re)build summary.json/summary.md/events.csv")
    report.add_argument("run_dir", type=Path)
    phase = sub.add_parser("phase", help="switch the phase stamped on events of a running run")
    phase.add_argument("run_dir", type=Path)
    phase.add_argument("phase", choices=PHASES)
    login = sub.add_parser("login", help="interactive sign-in that saves a Playwright storage-state file (no password stored)")
    login.add_argument("--base-url", required=True)
    login.add_argument("--browser", choices=["chromium", "firefox", "webkit"], default="firefox")
    login.add_argument("--out", type=Path, required=True, help="e.g. simulator/.secrets/user1.json (git-ignored)")
    return parser


def cmd_run(args):
    base = validate_base_url(args.base_url)
    if args.mock_outage and not args.mock:
        raise SystemExit("--mock-outage requires --mock")
    config = RunConfig(
        base_url=base, run_id=args.run_id, out_dir=args.out, users=args.users, duration_s=args.duration,
        ramp_s=args.ramp, think_s=args.think, phase=args.phase, browser=args.browser, headless=not args.headed,
        auth=args.auth, confirm_timeout_s=args.confirm_timeout, reconcile_every_s=args.reconcile_every,
        resume=args.resume, mock=args.mock, mock_outage=parse_outage(args.mock_outage) if args.mock_outage else (),
        mock_lose=args.mock_lose, seed=args.seed, appinsights=args.appinsights)
    if not args.mock and config.resolved_auth() != "none":
        config.credentials = load_credentials(args.users)
        if len(config.credentials) < args.users:
            raise SystemExit(f"auth={config.resolved_auth()} needs {args.users} test users via SIM_USER_<n>_NAME/"
                             "PASSWORD or STORAGE_STATE, or SIM_USERS_FILE; found "
                             f"{len(config.credentials)}. See simulator/README.md.")
    sinks = []
    if args.appinsights:
        sink = AppInsightsSink()
        if not sink.enabled:
            raise SystemExit("--appinsights needs a valid SIM_APPINSIGHTS_CONNECTION_STRING")
        sinks.append(sink)
    simulator = Simulator(config, sinks)
    try:
        asyncio.run(simulator.run())
    except KeyboardInterrupt:
        print("Interrupted; events are saved. Resume with --resume.", file=sys.stderr)
    summary = build_report(config.run_dir)
    o = summary["overall"]
    print(f"{summary['events']} events | availability {o['availability_pct']}% | error rate {o['error_rate_pct']}% | "
          f"orders placed/confirmed/lost/dup {summary['orders']['orders_placed']}/"
          f"{summary['orders']['orders_confirmed_fulfilled']}/{summary['orders']['orders_lost']}/"
          f"{summary['orders']['duplicate_orders']}\nReport: {config.run_dir / 'summary.md'}")


def cmd_login(args):
    from playwright.sync_api import sync_playwright
    base = validate_base_url(args.base_url)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = getattr(pw, args.browser).launch(headless=False)
        context = browser.new_context()
        page = context.new_page()
        page.goto(base + "/.auth/login/aad?post_login_redirect_uri=/")
        print("Sign in as the test user in the opened browser (complete MFA if required); waiting for the storefront...")
        page.wait_for_url(lambda url: url.startswith(base) and "/.auth/login" not in url, timeout=300_000)
        page.locator(".product").first.wait_for(timeout=60_000)
        context.storage_state(path=str(args.out))
        browser.close()
    print(f"Saved session to {args.out}. Treat it like a password: it is git-ignored; do not share it.")


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.command == "run":
        cmd_run(args)
    elif args.command == "report":
        build_report(args.run_dir)
        print(f"Report: {args.run_dir / 'summary.md'}")
    elif args.command == "phase":
        set_phase(args.run_dir, args.phase)
        print(f"Phase for {args.run_dir} is now {args.phase}")
    elif args.command == "login":
        cmd_login(args)


if __name__ == "__main__":
    main()
