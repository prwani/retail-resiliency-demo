"""Status viewer backend: read-only ARM lookups served as JSON plus a static UI.

Run:  python server.py [--host 127.0.0.1] [--port 8765]
"""
import argparse
import json
import mimetypes
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from azure_client import AzureReader, LookupFailure
import dr as DR
import hub as HUB
from components import COMPONENTS, EDGES

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE_SECONDS = 2.0
FORCE_MIN_SECONDS = 0.5


def load_deployments(path=None):
    # deployments.json is local-only (git-ignored); fall back to the placeholder example.
    default = os.path.join(HERE, "deployments.json")
    if not os.path.exists(default):
        default = os.path.join(HERE, "deployments.example.json")
    with open(path or default, encoding="utf-8") as f:
        return json.load(f)


def _fetch(reader, dep, path_tpl):
    path = path_tpl.format(sub=dep["subscription"], rg=dep["resourceGroup"], p=dep["prefix"],
                           region=dep["region"])
    try:
        return reader.get(dep["subscription"], path)
    except LookupFailure as exc:
        return exc


def _fetch_all(reader, dep, requests, io_pool):
    futures = {k: io_pool.submit(_fetch, reader, dep, v) for k, v in requests.items()}
    return {k: f.result() for k, f in futures.items()}


def collect(reader, dep, pool=None):
    """Return the full status document for one deployment."""
    own_pool = pool is None
    pool = pool or ThreadPoolExecutor(max_workers=16)
    io_pool = ThreadPoolExecutor(max_workers=24)
    try:
        # warm the token once so parallel lookups don't each spawn `az`
        try:
            reader._token(dep["subscription"])
        except LookupFailure:
            pass
        results_by_id = {}
        dr_future = ThreadPoolExecutor(max_workers=1).submit(DR.fetch_context, reader, dep, io_pool)

        def build(comp):
            base = {"id": comp["id"], "title": comp["title"],
                    "subtitle": comp["subtitle"].format(region=dep["region"].upper())}
            if comp.get("static"):
                return {**base, "state": "healthy", "status": "Shopping", "badges": [], "facts": []}
            try:
                results = _fetch_all(reader, dep, comp["requests"], io_pool)
                if comp.get("follow"):
                    results.update(_fetch_all(reader, dep, comp["follow"](results), io_pool))
                results_by_id[comp["id"]] = results
                return {**base, **comp["eval"](results)}
            except Exception as exc:  # unexpected payload shape must not break the page
                return {**base, "state": "unknown", "status": "Evaluation error",
                        "badges": [{"text": type(exc).__name__, "level": "unknown", "tip": None}],
                        "facts": []}
        cards = list(pool.map(build, COMPONENTS))
        ctx = dr_future.result()
    finally:
        io_pool.shutdown()
        if own_pool:
            pool.shutdown()
    views = {}
    for c in cards:
        try:
            views[c["id"]] = DR.dr_view(c["id"], results_by_id.get(c["id"], {}), ctx)
        except Exception:  # a surprising DR payload must not break the primary view
            pass
    doc = finish(dep, cards, views, DR.summarize(ctx, dep))
    try:
        doc["hub"] = HUB.collect_hub(reader, dep)
    except Exception:  # the hub section must never break the workload view
        doc["hub"] = None
    return doc


def finish(dep, cards, dr_views, dr_doc, mock=None):
    """Attach tier, DR counterpart and serving region to each card and build the document."""
    for card in cards:
        if card.get("status") == "Shopping":
            continue
        if card["id"] in DR.TIERS:
            n, rpo, rto = DR.TIERS[card["id"]]
            card["tier"] = {"n": n, "rpo": rpo, "rto": rto}
        card["dr"] = dr_views.get(card["id"]) or {"deployed": False, "state": "unknown", "text": "DR evaluation error",
                                                  "region": None, "running": False, "serving": None, "why": None}
        card["serving"] = DR.serving_of(card, card["dr"])
    dr_doc["deployed"] = dr_doc["deployed"] or any((c.get("dr") or {}).get("deployed") for c in cards)
    real = [c for c in cards if c.get("serving")]
    return {"deployment": {k: dep[k] for k in ("id", "label", "subscription", "resourceGroup", "region")},
            "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "mock": mock,
            "dr": dr_doc, "serving": DR.tier_summary(real, dr_doc["region"]),
            "components": cards,
            "edges": [{"from": a, "to": b, "label": l} for a, b, l in EDGES]}


def mock_doc(scenario, dep):
    """Build a document from status-viewer/fixtures/<scenario>.json without any Azure access."""
    with open(os.path.join(HERE, "fixtures", os.path.basename(scenario) + ".json"), encoding="utf-8") as f:
        fx = json.load(f)
    cards, views = [], {}
    for comp in COMPONENTS:
        o = fx.get("components", {}).get(comp["id"], {})
        card = {"id": comp["id"], "title": comp["title"], "subtitle": comp["subtitle"].format(region=dep["region"].upper()),
                "state": o.get("state", "healthy"), "status": o.get("status", "Running"),
                "badges": o.get("badges", []), "facts": o.get("facts", [])}
        if comp.get("static"):
            card.update(status="Shopping", state="healthy")
        cards.append(card)
        views[comp["id"]] = {"deployed": False, "state": "off", "text": "Not deployed", "region": None, "running": False,
                             "serving": None, "why": None, **fx.get("default_dr", {}), **o.get("dr", {})}
    dr_doc = {"deployed": fx.get("drDeployed", True), "lookupFailed": False, "region": fx.get("drRegion", "norwayeast"),
              "regionLive": True, "rg": "present", "asr": "Succeeded"}
    doc = finish(dep, cards, views, dr_doc, mock=scenario)
    doc["hub"] = mock_hub(fx.get("hub"), dep)
    return doc


def mock_hub(fx, dep):
    """Hub fixture: {"deployed": bool, "components": {id: overrides}}; placeholder names, no Azure access."""
    if fx is None:
        return None
    cfg = dep.get("hub") or {"resourceGroup": "<hub-prefix>-hub-rg", "prefix": "<hub-prefix>", "region": dep["region"]}
    if not fx.get("deployed", True):
        return HUB.hub_doc(cfg, dep, HUB.not_deployed_cards(), False)
    cards = []
    for comp in HUB.HUB_COMPONENTS:
        o = fx.get("components", {}).get(comp["id"], {})
        cards.append({"id": comp["id"], "title": comp["title"], "subtitle": comp["subtitle"],
                      "state": o.get("state", "healthy"), "status": o.get("status", "Running"),
                      "badges": o.get("badges", []), "facts": o.get("facts", [])})
    return HUB.hub_doc(cfg, dep, cards, True)


class App:
    def __init__(self, deployments, reader=None, mock=None):
        self.mock = mock
        self.deployments = {d["id"]: d for d in deployments}
        self.reader = reader or AzureReader()
        self.pool = ThreadPoolExecutor(max_workers=16)
        self._cache = {}
        self._locks = {d["id"]: threading.Lock() for d in deployments}

    def status(self, dep_id, force=False):
        dep = self.deployments[dep_id]
        with self._locks[dep_id]:
            cached = self._cache.get(dep_id)
            age = time.time() - cached[0] if cached else 1e9
            if cached and age < (FORCE_MIN_SECONDS if force else CACHE_SECONDS):
                return cached[1]
            doc = mock_doc(self.mock, dep) if self.mock else collect(self.reader, dep, self.pool)
            self._cache[dep_id] = (time.time(), doc)
            return doc


def make_handler(app):
    static_root = os.path.join(HERE, "static")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code, obj):
            self._send(code, json.dumps(obj).encode(), "application/json")

        def do_GET(self):
            url = urlparse(self.path)
            if url.path == "/api/health":
                return self._json(200, {"ok": True})
            if url.path == "/api/deployments":
                return self._json(200, [{k: d[k] for k in ("id", "label", "subscription", "resourceGroup", "region")}
                                        for d in app.deployments.values()])
            if url.path == "/api/status":
                q = parse_qs(url.query)
                dep_id = (q.get("deployment") or [""])[0]
                if dep_id not in app.deployments:
                    return self._json(404, {"error": "unknown deployment"})
                return self._json(200, app.status(dep_id, force=bool(q.get("force"))))
            rel = "index.html" if url.path in ("/", "") else url.path.lstrip("/")
            full = os.path.abspath(os.path.join(static_root, rel))
            if not full.startswith(static_root + os.sep) or not os.path.isfile(full):
                return self._json(404, {"error": "not found"})
            with open(full, "rb") as f:
                body = f.read()
            self._send(200, body, mimetypes.guess_type(full)[0] or "application/octet-stream")

        def do_POST(self):
            self._json(405, {"error": "read-only"})
        do_PUT = do_DELETE = do_PATCH = do_POST

    return Handler


def _warm(app, dep):
    try:
        app.reader._token(dep["subscription"])
    except LookupFailure:
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=os.environ.get("VIEWER_HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("VIEWER_PORT", "8765")))
    ap.add_argument("--deployments", default=os.environ.get("VIEWER_DEPLOYMENTS"))
    ap.add_argument("--mock", metavar="SCENARIO", help="serve fixtures/<SCENARIO>.json instead of live Azure data")
    args = ap.parse_args()
    app = App(load_deployments(args.deployments), mock=args.mock)
    for d in ([] if args.mock else app.deployments.values()):  # warm tokens so the first page load is fast
        threading.Thread(target=lambda d=d: _warm(app, d), daemon=True).start()
    srv = ThreadingHTTPServer((args.host, args.port), make_handler(app))
    print(f"Resiliency status viewer on http://{args.host}:{args.port}  (read-only; uses your az login)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
