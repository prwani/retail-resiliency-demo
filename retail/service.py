"""Retail service entrypoint: real local business paths, explicit Azure adapters."""
import argparse
import base64
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import signal
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from opentelemetry import propagate, trace as telemetry

from retail.database import Store
from retail.storage import Problem
from retail.support import Support


ROOT = Path(__file__).resolve().parent.parent
ROLES = {"web", "orders", "payment", "profile", "history", "platform", "worker"}
FAULTS = {"none", "dns", "identity", "vault", "cache", "payment", "messaging", "catalog", "profile", "history", "support"}
LOG = logging.getLogger("retail")


def server_tls_context(certificate, private_key):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(certificate, private_key)
    return context


class Runtime:
    def __init__(self, role, data, ports, key="", simulations=False, azure=False):
        self.role, self.ports, self.key, self.azure = role, ports, key, azure
        self.simulations = simulations and not azure
        self.local_auth = os.environ.get("RETAIL_AUTH_MODE", "entra") == "local" and role == "web"
        self.sessions = self.throttle = None
        if self.local_auth:
            from retail.accounts import Sessions, Throttle
            self.sessions, self.throttle = Sessions(os.environ.get("RETAIL_SESSION_SECRET", "")), Throttle()
            self.operator_emails = {e.strip().lower() for e in os.environ.get(
                "RETAIL_OPERATOR_EMAILS", "").split(",") if e.strip()}
        self.simulation_token = secrets.token_urlsafe(32)
        self.cache, self.lock = {}, threading.Lock()
        self.stopping = threading.Event()
        self.cloud = self.auth = None
        self.public_origins = set()
        self.internal_tls_context = None
        if azure:
            if role == "platform":
                raise ValueError("Azure uses managed dependencies, not the local platform substitute.")
            if role == "web":
                self.public_origins = {value.strip() for value in os.environ.get(
                    "RETAIL_PUBLIC_ORIGINS", "").split(",") if value.strip()}
                for origin in self.public_origins:
                    parsed = urllib.parse.urlsplit(origin)
                    if (parsed.scheme != "https" or not parsed.hostname or "*" in parsed.netloc
                            or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment):
                        raise ValueError("RETAIL_PUBLIC_ORIGINS must contain exact HTTPS origins without paths.")
                if not self.public_origins:
                    raise ValueError("RETAIL_PUBLIC_ORIGINS is required for the Azure storefront.")
            if certificate := os.environ.get("RETAIL_INTERNAL_CA_CERT"):
                self.internal_tls_context = ssl.create_default_context()
                self.internal_tls_context.load_verify_locations(cadata=certificate)
            from retail.auth import Entra
            from retail.cloud import AzureServices
            self.cloud, self.auth = AzureServices(role), Entra()
            self.store, self.state = self.cloud.store, None
        else:
            self.state = Store(data / "platform-v2.db")
            self.store = Store(data / f"{role}-v2.db")
        self.support = Support(self) if role == "web" else None

    def cached(self, kind, name, ttl, loader):
        with self.lock:
            entry = self.cache.get((kind, name))
            if entry and entry[0] > time.time():
                return entry[1]
        value = loader()
        with self.lock:
            self.cache[(kind, name)] = (time.time() + ttl, value)
        return value

    def token(self, role=None):
        payload = base64.urlsafe_b64encode(json.dumps({"role": role or self.role, "exp": time.time() + 30}).encode()).decode()
        return payload + "." + hmac.new(self.key.encode(), payload.encode(), hashlib.sha256).hexdigest()

    def verify(self, token, roles):
        if self.azure:
            return self.auth.service(token, roles)
        try:
            payload, signature = token.removeprefix("Bearer ").split(".")
            expected = hmac.new(self.key.encode(), payload.encode(), hashlib.sha256).hexdigest()
            value = json.loads(base64.urlsafe_b64decode(payload))
            if not hmac.compare_digest(signature, expected) or value["exp"] <= time.time() or value["role"] not in roles:
                raise ValueError("invalid identity")
        except (ValueError, KeyError, TypeError):
            raise Problem(401, "identity_rejected", "A valid internal service identity is required.") from None

    def call(self, service, path, body=None, trace=None, customer=None):
        if service not in ROLES - {"web", "worker"}:
            raise Problem(400, "unknown_service", "Unknown logical service.")
        if self.azure:
            if service == "platform":
                raise RuntimeError("The local platform substitute cannot be called in Azure.")
            url = os.environ[f"RETAIL_{service.upper()}_URL"].rstrip("/")
            if urllib.parse.urlsplit(url).scheme != "https":
                raise RuntimeError("Azure service URLs must use HTTPS.")
            token = self.cached("identity", self.role, 60, lambda: self.cloud.identity.get_token(
                os.environ["RETAIL_API_SCOPE"]).token)
        else:
            if service == "platform":
                url = f"http://127.0.0.1:{self.ports['platform']}"
            else:
                url = self.cached("dns", service, 10, lambda: self.call(
                    "platform", f"/resolve?service={service}", trace=trace))["url"]
            token = self.key if service == "platform" and path == "/token" else self.cached(
                "identity", self.role, 20, lambda: self.call("platform", "/token", {}, trace)["token"])
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                   "X-Trace-Id": trace or secrets.token_hex(16), "X-Caller-Role": self.role}
        if customer:
            headers["X-Customer-Session"] = customer
        request = urllib.request.Request(url + path, data=json.dumps(body).encode() if body is not None else None,
                                         headers=headers)
        start = time.monotonic()
        try:
            with telemetry.get_tracer("retail").start_as_current_span(
                    f"{service} {path.split('?')[0]}", kind=telemetry.SpanKind.CLIENT):
                propagated = {}
                propagate.inject(propagated)
                for name, value in propagated.items():
                    request.add_header(name, value)
                with urllib.request.urlopen(request, timeout=8, context=self.internal_tls_context) as response:
                    value = json.load(response)
            LOG.info(json.dumps({"event": "dependency_call", "service": self.role, "target": service,
                                "path": path.split("?")[0], "trace_id": headers["X-Trace-Id"],
                                "elapsed_ms": round((time.monotonic() - start) * 1000), "status": 200}))
            return value
        except urllib.error.HTTPError as error:
            try:
                value = json.load(error)
            except ValueError:
                raise Problem(502, "invalid_upstream", f"{service} returned an invalid response.") from error
            raise Problem(error.code, value.get("code", "dependency_error"), value.get("message", "Dependency failed.")) from error
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as error:
            LOG.warning("Dependency unavailable: %s %s", service, error)
            raise Problem(503, f"{service}_unavailable", f"{service.title()} is unavailable. Retry with the same checkout key.") from error

    def require_available(self, name):
        if self.simulations and self.state.fault(name):
            raise Problem(503, f"simulated_{name}_outage", f"LOCAL SIMULATION: {name} is unavailable.")

    def checkout(self, body, customer, trace):
        order = self.store.reserve(customer, body.get("key"), body.get("items"), body.get("decline", False))
        if order["status"] == "payment_pending":
            try:
                paid = self.call("payment", "/payments", {"order_id": order["id"], "amount": order["total_cents"],
                                                         "decline": body.get("decline", False)}, trace)
            except Problem as error:
                if error.status >= 500 or error.status == 401:
                    return {"order": order, "warning": error.message, "retryable": True,
                            "message": "Stock is reserved. Retry this same checkout key; do not start a new payment."}
                raise
            self.store.finalize(order["id"], paid["outcome"], paid["receipt"])
        return {"order": self.store.order(order["id"], customer), "retryable": False}

    def worker_once(self):
        delivery = self.call("orders", "/internal/claim", {}).get("delivery")
        if delivery:
            self.call("platform", "/broker/send", delivery)
            self.call("orders", "/internal/published", delivery)
        received = self.call("platform", "/broker/receive", {}).get("delivery")
        if received:
            self.call("orders", "/internal/fulfill", received)
            self.call("platform", "/broker/complete", received)

    def worker(self):
        while not self.stopping.is_set():
            try:
                self.worker_once()
                self.state.set_runtime("worker", {"at": time.time(), "state": "running"})
            except Problem as error:
                LOG.warning("Fulfillment deferred: %s", error.message)
                self.state.set_runtime("worker", {"at": time.time(), "state": "degraded", "detail": error.message})
            self.stopping.wait(1)

    def operator(self, trace):
        def probe(name):
            start = time.monotonic()
            try:
                value = self.call(name, "/ready", trace=trace)
                return name, {"status": "healthy", "latency_ms": round((time.monotonic() - start) * 1000), **value}
            except Problem as error:
                return name, {"status": "unavailable", "detail": error.message}
        names = ["orders", "payment", "profile", "history"] + ([] if self.azure else ["platform"])
        with ThreadPoolExecutor(max_workers=5) as pool:
            nodes = dict(pool.map(probe, names))
        if not self.azure:
            try:
                nodes.update(self.call("platform", "/dependencies", trace=trace)["nodes"])
            except Problem as error:
                nodes["dependencies"] = {"status": "unknown", "detail": error.message}
            worker = self.state.runtime("worker", {})
            nodes["worker"] = {"status": "unknown", "detail": "No recent worker heartbeat."}
            if worker and time.time() - worker["at"] < 6:
                nodes["worker"] = {"status": "healthy" if worker["state"] == "running" else "degraded", **worker}
        else:
            nodes["worker"] = {"status": "unknown", "detail": "Check Functions telemetry and order fulfillment; no heartbeat instrumented."}
            for name in ["dns", "identity", "vault", "cache", "messaging"]:
                nodes[name] = {"status": "unknown", "detail": "No independent probe; downstream operations are the evidence."}
        return {"nodes": nodes, "fault": {} if self.azure else self.state.runtime("fault", {"name": "none"}),
                "simulations_enabled": self.simulations, "timestamp": time.time(),
                "mode": "AZURE - not a resiliency certification" if self.azure else "LOCAL SIMULATION",
                "azure_profile": self.azure}


class Handler(BaseHTTPRequestHandler):
    server_version = "Northstar/1.0"

    def setup(self):
        self.request.settimeout(10)
        super().setup()

    def handle(self):
        try:
            super().handle()
        except ssl.SSLError as error:
            LOG.warning("TLS connection rejected: %s", error.reason)

    @property
    def app(self):
        return self.server.app

    def log_message(self, fmt, *args):
        LOG.info("%s %s", self.app.role, fmt % args)

    def do_GET(self):
        self.dispatch()

    def do_POST(self):
        self.dispatch()

    def common_headers(self, content_type):
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("X-Trace-Id", self.trace)
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")

    def send_json(self, status, value):
        content = json.dumps(value).encode()
        self.send_response(status)
        self.common_headers("application/json")
        if getattr(self, "new_session", False):
            self.send_header("Set-Cookie", f"retail_session={self.session}; HttpOnly; SameSite=Strict; Path=/")
        for cookie in getattr(self, "extra_cookies", []):
            self.send_header("Set-Cookie", cookie)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def dispatch(self):
        with telemetry.get_tracer("retail").start_as_current_span(
                f"{self.command} {urllib.parse.urlsplit(self.path).path}",
                context=propagate.extract({name.lower(): value for name, value in self.headers.items()}),
                kind=telemetry.SpanKind.SERVER):
            self.dispatch_request()

    def dispatch_request(self):
        trace = self.headers.get("X-Trace-Id", "")
        self.trace = trace if re.fullmatch(r"[a-f0-9]{32}", trace) else secrets.token_hex(16)
        self.new_session = False
        self.extra_cookies = []
        try:
            port = self.server.server_port
            host = self.headers.get("Host", "")
            allowed = set(os.environ.get("RETAIL_ALLOWED_HOSTS", "").split(",")) if self.app.azure else {
                f"127.0.0.1:{port}", f"localhost:{port}"}
            if host not in allowed:
                raise Problem(403, "host_rejected", "The request Host is not configured for this service.")
            self.path_only = urllib.parse.urlsplit(self.path).path
            self.query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            self.body = {}
            if self.command == "POST":
                try:
                    length = int(self.headers.get("Content-Length", 0))
                except ValueError:
                    raise Problem(400, "invalid_length", "Invalid request length.") from None
                if not 0 < length <= 16384:
                    raise Problem(413, "body_size", "A JSON request of at most 16 KB is required.")
                # Consume the bounded body so an early rejection is not lost to a TCP reset.
                payload = self.rfile.read(length)
                scheme = "https" if self.app.azure else "http"
                origins = (self.app.public_origins if self.app.azure and self.app.role == "web"
                           else {f"{scheme}://{host}"})
                if self.headers.get("Origin") and self.headers["Origin"] not in origins:
                    raise Problem(403, "origin_rejected", "Cross-origin mutation requests are not accepted.")
                if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                    raise Problem(415, "json_required", "Send application/json.")
                try:
                    self.body = json.loads(payload)
                except (ValueError, UnicodeDecodeError):
                    raise Problem(400, "invalid_json", "Send a valid JSON object.") from None
                if not isinstance(self.body, dict):
                    raise Problem(400, "invalid_json", "Send a JSON object.")
            if self.path_only == "/healthz" and self.command == "GET":
                result = {"status": "live", "role": self.app.role}
            else:
                result = self.web() if self.app.role == "web" else self.internal()
            if result is not None:
                self.send_json(200, result)
        except Problem as error:
            self.send_json(error.status, {"code": error.code, "message": error.message, "trace_id": self.trace})
        except TimeoutError:
            LOG.warning("Request body timed out trace=%s", self.trace)
            self.send_json(408, {"code": "request_timeout", "message": "Request timed out.", "trace_id": self.trace})
        except (BrokenPipeError, ConnectionResetError):
            LOG.warning("Client disconnected trace=%s", self.trace)
        except Exception:
            LOG.exception("Unhandled request trace=%s role=%s", self.trace, self.app.role)
            self.send_json(500, {"code": "internal_error", "message": "Dependency or application error. Retry safely; consult service logs.",
                                 "trace_id": self.trace})

    def identity(self, roles):
        return self.app.verify(self.headers.get("Authorization", ""), roles)

    def customer(self):
        self.identity({"web"})
        customer = self.headers.get("X-Customer-Session", "")
        if not re.fullmatch(r"[a-f0-9]{32,64}", customer):
            raise Problem(401, "customer_required", "The BFF must supply authenticated customer context.")
        return customer

    def internal(self):
        a, path, body = self.app, self.path_only, self.body
        if a.role == "platform" and path == "/token" and self.command == "POST":
            if not hmac.compare_digest(self.headers.get("Authorization", ""), "Bearer " + a.key):
                raise Problem(401, "invalid_bootstrap", "Internal bootstrap authentication failed.")
            a.require_available("identity")
            role = self.headers.get("X-Caller-Role")
            if role not in ROLES:
                raise Problem(401, "identity_rejected", "Unknown local service role.")
            return {"token": a.token(role)}
        self.identity(ROLES - {"platform"})
        if a.role == "orders":
            if path == "/internal/support-expired" and self.command == "GET":
                self.identity({"web"})
                return {"customers": a.store.expired_support()}
            if path == "/support-state":
                return {"state": a.store.support_state(self.customer(), body if self.command == "POST" else None)}
        if path == "/ready" and self.command == "GET":
            a.store.ping()
            if a.role == "orders":
                a.require_available("catalog")
                if a.azure:
                    a.cloud.catalog.descriptions()
                return {"detail": "Order database query and catalog dependency", "metrics": a.store.metrics()}
            if a.role in {"payment", "profile", "history"}:
                a.require_available(a.role)
            return {"detail": f"{a.role} process + actual database query"}
        if a.role == "platform":
            if path == "/resolve" and self.command == "GET":
                a.require_available("dns")
                service = self.query.get("service", [""])[0]
                if service not in {"orders", "payment", "profile", "history"}:
                    raise Problem(400, "unknown_service", "Unknown logical service.")
                return {"url": f"http://127.0.0.1:{a.ports[service]}", "ttl_seconds": 10}
            if path == "/secret" and self.command == "GET":
                self.identity({"payment"})
                a.require_available("vault")
                return {"value": hmac.new(a.key.encode(), b"mock-merchant", hashlib.sha256).hexdigest(), "ttl_seconds": 15}
            if path == "/dependencies" and self.command == "GET":
                self.identity({"web"})
                return {"nodes": {name: {"status": "unavailable" if a.state.fault(name) else "healthy",
                    "detail": "Local substitute fault gate + platform DB query; not an Azure service probe."}
                    for name in ["dns", "identity", "vault", "cache", "messaging", "support"]}}
            if path.startswith("/carts/"):
                self.identity({"web"})
                a.require_available("cache")
                key = path.removeprefix("/carts/")
                if self.command == "POST":
                    items = body.get("items")
                    if items != []:
                        Store.validate_cart(items)
                    a.store.cache_put(key, items)
                return {"items": a.store.cache_get(key), "ttl_seconds": 1800}
            if path.startswith("/broker/") and self.command == "POST":
                self.identity({"worker"})
                a.require_available("messaging")
                if path == "/broker/send":
                    if not all(isinstance(body.get(k), str) and len(body[k]) <= 80 for k in ["event_id", "order_id"]):
                        raise Problem(400, "invalid_event", "Invalid event envelope.")
                    a.store.enqueue(body)
                    return {"published": True}
                if path == "/broker/receive":
                    return {"delivery": a.store.receive()}
                if path == "/broker/complete":
                    a.store.complete(body)
                    return {"completed": True}
        if a.role == "orders":
            if path == "/products" and self.command == "GET":
                self.identity({"web"})
                a.require_available("catalog")
                after = self.query.get("after", [""])[0]
                category = self.query.get("category", [""])[0]
                if len(after) > 80 or category not in {"", "Everyday", "Home", "Electronics"}:
                    raise Problem(400, "invalid_catalog_page", "Use a valid catalog category and cursor.")
                rows = a.store.products(after=after, limit=25, category=category)
                result, next_after = rows[:24], rows[23]["id"] if len(rows) == 25 else None
                if a.azure:
                    descriptions = a.cloud.catalog.descriptions([item["id"] for item in result]) if result else {}
                    if any(item["id"] not in descriptions for item in result):
                        raise Problem(503, "catalog_incomplete", "Catalog descriptions do not match SQL inventory.")
                    result = [{**item, **{k: descriptions[item["id"]][k] for k in
                              ["name", "description", "category", "art"]}} for item in result]
                return {"products": result, "next_after": next_after}
            if path == "/checkout" and self.command == "POST":
                # Descriptive catalog availability is not required for retrying a priced reservation.
                return a.checkout(body, self.customer(), self.trace)
            if re.fullmatch(r"/orders/ORD-[A-F0-9]{16}/retry", path) and self.command == "POST":
                customer = self.customer()
                return a.checkout(a.store.retry_request(path.split("/")[2], customer), customer, self.trace)
            if path == "/orders" and self.command == "GET":
                return {"orders": a.store.list_orders(self.customer())}
            if path.startswith("/orders/") and self.command == "GET":
                return {"order": a.store.order(path.split("/")[-1], self.customer())}
            if path in {"/internal/claim", "/internal/published", "/internal/fulfill"} and self.command == "POST":
                self.identity({"worker"})
                if path.endswith("/claim"):
                    return {"delivery": a.store.claim()}
                if path.endswith("/published"):
                    a.store.published(body)
                    return {"published": True}
                a.store.fulfill(body)
                return {"fulfilled": True}
        if a.role == "payment" and path == "/payments" and self.command == "POST":
            self.identity({"orders"})
            a.require_available("payment")
            secret = a.cached("vault", "merchant", 15, a.cloud.merchant_key if a.azure else
                              lambda: a.call("platform", "/secret", trace=self.trace)["value"])
            oid, amount, decline = body.get("order_id"), body.get("amount"), body.get("decline")
            if not isinstance(oid, str) or not re.fullmatch(r"ORD-[A-F0-9]{16}", oid) or type(amount) is not int or amount <= 0 or type(decline) is not bool:
                raise Problem(400, "invalid_payment", "A valid synthetic order and positive integer amount are required.")
            return a.store.payment(oid, amount, decline, secret)
        if a.role == "profile" and path in {"/accounts/register", "/accounts/login"} and self.command == "POST":
            self.identity({"web"})
            a.require_available("profile")
            return self.account(path.rsplit("/", 1)[1], body)
        if a.role == "profile" and path == "/profile":
            customer = self.customer()
            a.require_available("profile")
            return {"profile": a.store.profile(customer, body if self.command == "POST" else None)}
        if a.role == "history" and path == "/history" and self.command == "GET":
            customer = self.customer()
            a.require_available("history")
            if not a.azure:
                a.store.seed_history(customer)
            return {"orders": a.store.history(customer), "synthetic_seed": not a.azure,
                    "note": "Historical store only. No automatic archival or deletion workflow."}
        raise Problem(404, "not_found", "Endpoint not found.")

    def account(self, action, body):
        from retail import accounts
        store = self.app.store
        email = accounts.normalize_email(body.get("email"))
        password = body.get("password")
        if action == "register":
            accounts.check_password_policy(password, email)
            name = body.get("display_name") or email.split("@")[0]
            if not isinstance(name, str) or not 1 <= len(name.strip()) <= 60:
                raise Problem(400, "invalid_profile", "Use a name up to 60 characters.")
            user_id = store.create_user(email, name.strip(), accounts.hash_password(password))
            return {"user": {"id": user_id, "email": email, "display_name": name.strip(),
                             "customer": store.user_by_email(email)["customer"]}}
        invalid = Problem(401, "invalid_credentials", "Email or password is incorrect.")
        user = store.user_by_email(email)
        if user and user["locked_until"] > time.time():
            raise Problem(429, "account_locked", "Too many failed attempts. Try again in a few minutes.")
        if not isinstance(password, str) or len(password) > 128:
            raise invalid
        ok = accounts.verify_password(password, user["pw_hash"] if user else None)
        if user:
            store.login_result(user["id"], ok, accounts.MAX_FAILURES, accounts.LOCK_SECONDS)
        if not ok:
            raise invalid
        return {"user": {"id": user["id"], "email": email, "display_name": user["display_name"],
                         "customer": user["customer"]}}

    def auth_route(self):
        """App-native sign-in endpoints (RETAIL_AUTH_MODE=local)."""
        a, path, body = self.app, self.path_only, self.body
        secure = a.azure
        from retail import accounts
        if path == "/api/auth/session" and self.command == "GET":
            session = self.local_session()
            return {"signed_in": bool(session), "email": session and session["email"],
                    "name": session and session["name"], "csrf": session and session["csrf"]}
        if path == "/api/auth/logout" and self.command == "POST":
            self.require_csrf(self.local_session())
            self.extra_cookies.append(a.sessions.clear_cookie(secure))
            return {"signed_in": False}
        if path in {"/api/auth/register", "/api/auth/login"} and self.command == "POST":
            forwarded = self.headers.get("X-Forwarded-For", "").split(",")[0].strip()
            a.throttle.check(forwarded or self.client_address[0])
            action = path.rsplit("/", 1)[1]
            if action == "register" and os.environ.get("RETAIL_ALLOW_REGISTRATION", "1") != "1":
                raise Problem(403, "registration_closed", "Registration is closed for this demo.")
            user = a.call("profile", f"/accounts/{action}", {k: body.get(k) for k in
                          ("email", "password", "display_name")}, self.trace)["user"]
            token, session = a.sessions.issue(user["id"], user["email"], user["display_name"], user["customer"])
            self.extra_cookies.append(a.sessions.cookie(token, secure))
            return {"signed_in": True, "email": user["email"], "name": user["display_name"], "csrf": session["csrf"]}
        raise Problem(404, "not_found", "Endpoint not found.")

    def local_session(self):
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get("Cookie", ""))
        except CookieError:
            return None
        from retail.accounts import COOKIE
        return self.app.sessions.read(cookie[COOKIE].value) if COOKIE in cookie else None

    def require_csrf(self, session):
        if not session:
            raise Problem(401, "sign_in_required", "Sign in to this retail demo to continue.")
        if self.command == "POST" and not hmac.compare_digest(
                self.headers.get("X-CSRF-Token", ""), session["csrf"]):
            raise Problem(403, "csrf_rejected", "The request is missing a valid CSRF token.")

    def web(self):
        a, path, body = self.app, self.path_only, self.body
        if self.command == "GET" and path in {"/", "/app.js", "/styles.css"}:
            file = ROOT / "web" / ("index.html" if path == "/" else path[1:])
            content = file.read_bytes()
            self.send_response(200)
            self.common_headers({".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css"}[file.suffix])
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
            return None
        if path == "/api/bootstrap" and self.command == "GET":
            return {"simulation_token": a.simulation_token if a.simulations else None,
                    "mode": "AZURE" if a.azure else "LOCAL SIMULATION",
                        "azure_profile": a.azure, "auth_mode": "local" if a.local_auth else "entra",
                        "cart_ttl_seconds": 1800}
        self.claims = {}
        if a.local_auth:
            if path.startswith("/api/auth/"):
                return self.auth_route()
            local = self.local_session()
            self.require_csrf(local)
            self.session = local["customer"]
            self.claims = {"roles": ["Retail.Operator"] if local["email"] in a.operator_emails else []}
        elif a.azure:
            self.session, self.claims = a.auth.customer(self.headers.get("Authorization", ""))
        else:
            cookie = SimpleCookie()
            try:
                cookie.load(self.headers.get("Cookie", ""))
            except CookieError:
                raise Problem(400, "invalid_cookie", "Invalid session cookie.") from None
            session = cookie["retail_session"].value if "retail_session" in cookie else ""
            if not re.fullmatch(r"[a-f0-9]{32}", session):
                session, self.new_session = secrets.token_hex(16), True
            self.session = session
        if path == "/api/products" and self.command == "GET":
            parameters = {key: values[0] for key, values in self.query.items() if key in {"after", "category"}}
            return a.call("orders", "/products" + ("?" + urllib.parse.urlencode(parameters) if parameters else ""), trace=self.trace)
        if path == "/api/cart":
            if a.azure:
                if self.command == "POST":
                    items = body.get("items")
                    if items != []:
                        Store.validate_cart(items)
                    a.cloud.carts.cache_put(self.session, items)
                return {"items": a.cloud.carts.cache_get(self.session), "ttl_seconds": 1800}
            return a.call("platform", f"/carts/{self.session}", body if self.command == "POST" else None, self.trace)
        if path == "/api/checkout" and self.command == "POST":
            return self.customer_call("orders", "/checkout", body)
        if path == "/api/orders" and self.command == "GET":
            return self.customer_call("orders", "/orders")
        if re.fullmatch(r"/api/orders/ORD-[A-F0-9]{16}/retry", path) and self.command == "POST":
            return self.customer_call("orders", path.removeprefix("/api"), {})
        if path.startswith("/api/orders/") and self.command == "GET":
            return self.customer_call("orders", "/orders/" + path.split("/")[-1])
        if path == "/api/profile":
            return self.customer_call("profile", "/profile", body if self.command == "POST" else None)
        if path == "/api/history" and self.command == "GET":
            return self.customer_call("history", "/history")
        if path == "/api/support" and self.command == "POST":
            return a.support.chat(body.get("message"), self.session, self.trace)
        if path == "/api/support/forget" and self.command == "POST":
            return a.support.forget(self.session)
        if path == "/api/operator" and self.command == "GET":
            if a.azure and "Retail.Operator" not in self.claims.get("roles", []):
                raise Problem(403, "operator_required", "The Retail.Operator role is required.")
            return a.operator(self.trace)
        if path == "/api/simulation" and self.command == "POST":
            if not a.simulations or a.azure:
                raise Problem(404, "disabled", "Local simulation controls are disabled.")
            if not hmac.compare_digest(self.headers.get("X-Simulation-Token", ""), a.simulation_token):
                raise Problem(403, "simulation_denied", "A same-origin local simulation token is required.")
            name, duration = body.get("name"), body.get("seconds", 90)
            if name not in FAULTS or type(duration) is not int or not 1 <= duration <= 120:
                raise Problem(400, "invalid_scenario", "Use an allowlisted scenario for 1 to 120 seconds.")
            a.state.set_runtime("fault", {"name": name, "since": time.time(),
                                           "until": time.time() + duration if name != "none" else 0})
            return {"name": name, "mode": "LOCAL SIMULATION", "expires_in": duration}
        raise Problem(404, "not_found", "Endpoint not found.")

    def customer_call(self, service, path, body=None):
        return self.app.call(service, path, body, self.trace, customer=self.session)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("role", choices=sorted(ROLES))
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    environment = os.environ.get("RETAIL_ENV", "local")
    if environment not in {"local", "azure"}:
        raise SystemExit("RETAIL_ENV must be local or azure; no implicit adapter fallback.")
    azure = environment == "azure"
    if azure and args.role == "worker":
        raise SystemExit("Use the Azure Functions host for the cloud worker, not the local worker loop.")
    if azure and os.environ.get("APPLICATIONINSIGHTS_CONNECTION_STRING"):
        from azure.monitor.opentelemetry import configure_azure_monitor
        configure_azure_monitor()
    ports = json.loads(os.environ.get("RETAIL_PORTS", "{}"))
    runtime = Runtime(args.role, Path(os.environ.get("RETAIL_DATA", ".local")), ports,
                      os.environ.get("RETAIL_INTERNAL_KEY", ""),
                      os.environ.get("RETAIL_SIMULATIONS", "0") == "1", azure)
    if args.role == "worker":
        signal.signal(signal.SIGTERM, lambda *_: runtime.stopping.set())
        runtime.worker()
        return
    port = int(os.environ.get("PORT", "8080")) if azure else ports[args.role]
    if azure and not os.environ.get("RETAIL_ALLOWED_HOSTS"):
        raise SystemExit("Azure requires an explicit RETAIL_ALLOWED_HOSTS allowlist.")
    server = ThreadingHTTPServer(("0.0.0.0" if azure else "127.0.0.1", port), Handler)
    server.app = runtime
    certificate, private_key = os.environ.get("RETAIL_TLS_CERT_FILE"), os.environ.get("RETAIL_TLS_KEY_FILE")
    if bool(certificate) != bool(private_key) or (azure and args.role == "orders" and not certificate):
        server.server_close()
        raise SystemExit("Supply both TLS certificate/key files; Azure orders requires direct internal HTTPS.")
    if certificate:
        server.socket = server_tls_context(certificate, private_key).wrap_socket(
            server.socket, server_side=True, do_handshake_on_connect=False)
    if azure and args.role == "web":
        def support_retention():
            from azure.core.exceptions import AzureError
            from openai import OpenAIError
            from redis.exceptions import RedisError
            while not runtime.stopping.wait(60):
                try:
                    runtime.support.cleanup()
                except (AzureError, OpenAIError, RedisError, Problem):
                    LOG.exception("Support conversation cleanup deferred; SQL registry retained.")
        threading.Thread(target=support_retention, daemon=True).start()
    LOG.info("%s listening on port %s mode=%s", args.role, port, environment)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        runtime.stopping.set()
        server.server_close()


if __name__ == "__main__":
    main()
