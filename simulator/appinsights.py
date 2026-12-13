"""Best-effort Application Insights emit using only the public ingestion endpoint.

Enabled only with --appinsights and SIM_APPINSIGHTS_CONNECTION_STRING. The instrumentation key is a write-only
telemetry identifier, not an access credential; if the resource enforces Entra-only ingestion the posts are
rejected and silently dropped. Local files remain the system of record. Never raises into the run.
"""
import json
import os
import queue
import threading
import urllib.request
from datetime import datetime, timezone

CONNECTION_ENV = "SIM_APPINSIGHTS_CONNECTION_STRING"


def parse_connection_string(text):
    parts = dict(item.split("=", 1) for item in (text or "").split(";") if "=" in item)
    key = parts.get("InstrumentationKey")
    endpoint = (parts.get("IngestionEndpoint") or "https://dc.services.visualstudio.com").rstrip("/")
    if not key or not endpoint.startswith("https://"):
        return None
    return key, endpoint + "/v2/track"


def to_envelope(event, key):
    properties = {k: str(v) for k, v in event.items()
                  if v is not None and k not in {"latency_ms", "server_orders", "items"}}
    measurements = {} if event.get("latency_ms") is None else {"latency_ms": float(event["latency_ms"])}
    return {"name": "Microsoft.ApplicationInsights.Event", "time": datetime.fromtimestamp(
        event["epoch"], timezone.utc).isoformat(), "iKey": key,
        "data": {"baseType": "EventData", "baseData": {
            "ver": 2, "name": f"sim.{event['action']}", "properties": properties, "measurements": measurements}}}


class AppInsightsSink:
    def __init__(self, connection_string=None, opener=None):
        parsed = parse_connection_string(connection_string or os.environ.get(CONNECTION_ENV))
        self.enabled = parsed is not None
        self.key, self.url = parsed or (None, None)
        self.queue = queue.Queue(maxsize=5000)
        self.opener = opener or urllib.request.urlopen
        self.dropped = 0
        if self.enabled:
            threading.Thread(target=self._worker, daemon=True).start()

    def __call__(self, event):
        if not self.enabled or event.get("action") == "reconcile":
            return
        try:
            self.queue.put_nowait(to_envelope(event, self.key))
        except queue.Full:
            self.dropped += 1

    def _worker(self):
        while True:
            batch = [self.queue.get()]
            while len(batch) < 50:
                try:
                    batch.append(self.queue.get(timeout=2))
                except queue.Empty:
                    break
            try:
                request = urllib.request.Request(self.url, json.dumps(batch).encode(),
                                                 {"Content-Type": "application/json"})
                self.opener(request, timeout=10).close()
            except Exception:
                self.dropped += len(batch)
