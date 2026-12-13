"""Append-only JSONL event log and reading helpers."""
import csv
import json
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

FIELDS = ["ts", "epoch", "run_id", "phase", "user", "action", "status", "latency_ms", "http_status",
          "order_id", "checkout_key", "error_class", "detail"]
# ok/fail count towards availability; degraded/skipped/info do not.
STATUSES = {"ok", "fail", "degraded", "skipped", "info"}


def make_event(run_id, phase, user, action, status, latency_ms=None, http_status=None, order_id=None,
               checkout_key=None, error_class=None, detail=None, now=None, **extra):
    if status not in STATUSES:
        raise ValueError(f"bad status {status}")
    epoch = time.time() if now is None else now
    event = {"ts": datetime.fromtimestamp(epoch, timezone.utc).isoformat(timespec="milliseconds"),
             "epoch": round(epoch, 3), "run_id": run_id, "phase": phase, "user": user, "action": action,
             "status": status, "latency_ms": None if latency_ms is None else round(latency_ms, 1),
             "http_status": http_status, "order_id": order_id, "checkout_key": checkout_key,
             "error_class": error_class, "detail": detail}
    event.update(extra)
    return event


class EventLog:
    def __init__(self, path, sinks=()):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.sinks = list(sinks)
        self.lock = threading.Lock()

    def write(self, event):
        line = json.dumps(event, separators=(",", ":"), default=str)
        with self.lock, self.path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
        for sink in self.sinks:
            sink(event)


def read_events(path):
    """Tolerates a truncated final line left by a crash or kill."""
    events = []
    path = Path(path)
    if not path.exists():
        return events
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return events


def write_csv(events, path):
    with Path(path).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(events)
