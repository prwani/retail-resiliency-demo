"""Summary report generation (JSON + Markdown + CSV) from a run directory."""
import json
from datetime import datetime, timezone
from pathlib import Path

from simulator.events import read_events, write_csv
from simulator.metrics import summarize


def _t(epoch):
    return "-" if epoch is None else datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _n(value, suffix=""):
    return "-" if value is None else f"{value}{suffix}"


def render_markdown(summary, title="Client simulator report"):
    o = summary["overall"]
    lines = [f"# {title}", "",
             f"Events: {summary['events']} | {_t(summary['start_epoch'])} -> {_t(summary['end_epoch'])}", "",
             "## Overall", "",
             f"- Availability: {_n(o['availability_pct'], '%')}  Error rate: {_n(o['error_rate_pct'], '%')}",
             f"- Latency ms p50/p95/p99/max: {o['latency_ms']['p50']}/{o['latency_ms']['p95']}/"
             f"{o['latency_ms']['p99']}/{o['latency_ms']['max']}",
             f"- Degraded (expected, e.g. support disabled): {o['degraded']}  Skipped: {o['skipped']}", "",
             "## By phase", "",
             "| Phase | Actions | Avail % | Err % | p50 | p95 | p99 | First failure | First success after | TTR s |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for phase, p in summary["by_phase"].items():
        lat = p["latency_ms"]
        lines.append(f"| {phase} | {p['actions']} | {_n(p['availability_pct'])} | {_n(p['error_rate_pct'])} | "
                     f"{_n(lat['p50'])} | {_n(lat['p95'])} | {_n(lat['p99'])} | {_t(p['first_failure_epoch'])} | "
                     f"{_t(p['first_success_after_epoch'])} | {_n(p['time_to_first_success_s'])} |")
    lines += ["", "## Orders (RPO / data-loss evidence)", ""]
    lines += ["| Scope | Placed | Acked | Fulfilled | Lost | Unresolved | Late-resolved | Duplicates | Unattributed |",
              "|---|---|---|---|---|---|---|---|---|"]
    for scope, ord_ in [("all", summary["orders"])] + [(p, v["orders"]) for p, v in summary["by_phase"].items() if v["orders"]]:
        lines.append(f"| {scope} | {ord_['orders_placed']} | {ord_['orders_acknowledged']} | "
                     f"{ord_['orders_confirmed_fulfilled']} | {ord_['orders_lost']} | {ord_['orders_unresolved_after_retry']} | "
                     f"{ord_['orders_resolved_late']} | {ord_['duplicate_orders']} | {ord_['unattributed_server_orders']} |")
    orders = summary["orders"]
    lines += ["", f"Server read-back users: {', '.join(orders['reconciled_users']) or 'NONE - loss cannot be assessed'}. "
              f"Window spanned by lost acknowledgements: {orders['lost_ack_window_s']}s.", ""]
    lines += ["## Incidents (>= 3 failures; recovered after 3 consecutive successes)", ""]
    if summary["incidents"]:
        lines += ["| Start | Phase | Failures | TTR s | Recovered | Error classes |", "|---|---|---|---|---|---|"]
        for i in summary["incidents"]:
            lines.append(f"| {_t(i['start_epoch'])} | {i['phase_at_start']} | {i['failures']} | "
                         f"{_n(i['time_to_recover_s'])} | {i['recovered']} | {i['error_classes']} |")
    else:
        lines.append("None.")
    lines += ["", "## By action", "", "| Action | Actions | Avail % | p50 | p95 | Failed | Error classes |", "|---|---|---|---|---|---|---|"]
    for action, a in summary["by_action"].items():
        if a["actions"] or a["degraded"] or a["skipped"]:
            lines.append(f"| {action} | {a['actions']} | {_n(a['availability_pct'])} | {_n(a['latency_ms']['p50'])} | "
                         f"{_n(a['latency_ms']['p95'])} | {a['failed']} | {a['error_classes']} |")
    return "\n".join(lines) + "\n"


def build_report(run_dir):
    run_dir = Path(run_dir)
    events = read_events(run_dir / "events.jsonl")
    summary = summarize(events)
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    (run_dir / "summary.md").write_text(render_markdown(summary, f"Client simulator report: {run_dir.name}"), encoding="utf-8")
    write_csv(events, run_dir / "events.csv")
    return summary
