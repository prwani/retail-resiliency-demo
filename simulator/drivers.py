"""Drivers: a real Playwright browser driver and a deterministic in-process mock for dry runs."""
import asyncio
import json
import random
import re
import time
import uuid
from urllib.parse import urlsplit


class ActionFailure(Exception):
    def __init__(self, error_class, detail="", http_status=None):
        super().__init__(detail or error_class)
        self.error_class = error_class
        self.detail = detail
        self.http_status = http_status


def classify_http(status):
    if status in (401, 403):
        return "auth_http"
    return "http_5xx" if status >= 500 else "http_4xx"


def classify_exception(error):
    if isinstance(error, ActionFailure):
        return error.error_class, error.detail, error.http_status
    text = str(error).splitlines()[0][:200] if str(error) else type(error).__name__
    name = type(error).__name__
    if "Timeout" in name:
        return "timeout", text, None
    if "net::" in text or "Failed to fetch" in text or "NS_ERROR" in text or "ERR_" in text:
        return "network", text, None
    return "client_error", text, None


FETCH_JS = """async ([path, body]) => {
  const headers = {}; if (body != null) headers["Content-Type"] = "application/json";
  try {
    const me = await fetch("/.auth/me", {cache: "no-store"});
    if (me.ok) { const j = await me.json(); const i = Array.isArray(j) ? j[0] : j; if (i && i.id_token) headers.Authorization = "Bearer " + i.id_token; }
  } catch (e) {}
  try {
    const s = await fetch("/api/auth/session", {cache: "no-store"});
    if (s.ok) { const j = await s.json(); if (j && j.csrf) headers["X-CSRF-Token"] = j.csrf; }
  } catch (e) {}
  const r = await fetch(path, {method: body == null ? "GET" : "POST", headers,
                               body: body == null ? undefined : JSON.stringify(body), cache: "no-store"});
  let json = null; try { json = await r.json(); } catch (e) {}
  return {status: r.status, json};
}"""


class BrowserDriver:
    """One browser context per virtual user. Uses the real storefront UI for user-visible steps and
    in-page fetch (with the same bearer token as app.js) only for idempotent retries and read-backs."""

    def __init__(self, playwright, browser, config, credential, on_intent):
        self.pw, self.browser, self.config, self.cred = playwright, browser, config, credential
        self.on_intent = on_intent
        self.context = self.page = None
        self.last_checkout = None
        self.page_errors = []
        self.timeout_ms = int(config.action_timeout_s * 1000)

    @property
    def auth(self):
        return self.config.resolved_auth()

    async def open(self):
        options = {"viewport": {"width": 1280, "height": 900}}
        if self.auth == "storage-state" or (self.auth == "entra" and self.cred and self.cred.storage_state):
            options["storage_state"] = self.cred.storage_state
        self.context = await self.browser.new_context(**options)
        self.context.set_default_timeout(self.timeout_ms)
        self.page = await self.context.new_page()
        self.page.on("pageerror", lambda error: self.page_errors.append(str(error)[:200]))
        self.page.on("request", self._on_request)

    def _on_request(self, request):
        if request.method == "POST" and urlsplit(request.url).path == "/api/checkout":
            try:
                body = json.loads(request.post_data or "{}")
            except json.JSONDecodeError:
                body = {}
            self.last_checkout = {"key": body.get("key"), "items": body.get("items"), "decline": body.get("decline", False)}
            self.on_intent(self.last_checkout["key"], self.last_checkout["items"], self.last_checkout["decline"])

    async def close(self):
        if self.context:
            try:
                await self.context.close()
            except Exception:
                pass
        self.context = self.page = None

    async def _fetch(self, path, body=None):
        return await self.page.evaluate(FETCH_JS, [path, body])

    def _check_page_url(self):
        host = urlsplit(self.config.base_url).hostname
        if urlsplit(self.page.url).hostname != host and self.auth != "none":
            raise ActionFailure("auth_expired", "redirected to identity provider")

    async def _goto_shop(self):
        response = await self.page.goto(self.config.base_url + "/", wait_until="domcontentloaded")
        if response is not None and response.status >= 400:
            raise ActionFailure(classify_http(response.status), f"GET / returned {response.status}", response.status)
        self._check_page_url()
        await self.page.locator(".product").first.wait_for()

    async def sign_in(self):
        if self.auth == "none":
            return {"detail": "no sign-in required (local profile)"}
        page, base = self.page, self.config.base_url
        host = urlsplit(base).hostname
        if self.auth == "app":
            return await self._app_sign_in()
        await page.goto(base + "/.auth/login/aad?post_login_redirect_uri=/", wait_until="domcontentloaded")
        deadline = time.monotonic() + self.config.action_timeout_s * 2
        stage = "start"
        while time.monotonic() < deadline:
            if urlsplit(page.url).hostname == host and "/.auth/login" not in page.url:
                await page.locator(".product").first.wait_for()
                return {"detail": "signed in"}
            if not (self.cred and self.cred.username and self.cred.password):
                raise ActionFailure("auth_expired", "identity provider requested sign-in but no credentials configured")
            if await page.locator('input[name="loginfmt"]:visible').count() and stage in ("start", "user"):
                await page.fill('input[name="loginfmt"]', self.cred.username)
                await page.click("#idSIButton9")
                stage = "password"
            elif await page.locator('input[name="passwd"]:visible').count() and stage == "password":
                await page.fill('input[name="passwd"]', self.cred.password)
                await page.click("#idSIButton9")
                stage = "kmsi"
            elif await page.locator("#KmsiDescription").count():
                await page.click("#idSIButton9")
            elif await page.locator("#usernameError, #passwordError").count():
                raise ActionFailure("bad_credentials", "identity provider rejected the test-user credentials")
            elif await page.locator("#idDiv_SAOTCAS_Title, #idTxtBx_SAOTCC_OTC, #idDiv_SAOTCS_Title").count():
                raise ActionFailure("mfa_required", "test user must be exempt from interactive MFA, or use storage-state auth")
            await asyncio.sleep(0.5)
        raise ActionFailure("timeout", f"sign-in did not complete (stage {stage})")

    async def _app_sign_in(self):
        """App-native email+password dialog (#auth) shown when RETAIL_AUTH_MODE=local and no session cookie."""
        page = self.page
        await page.goto(self.config.base_url + "/", wait_until="domcontentloaded")
        shop = page.locator(".product").first
        dialog = page.locator("dialog#auth[open]")
        await shop.or_(dialog).wait_for()
        if await dialog.count():
            if not (self.cred and self.cred.username and self.cred.password):
                raise ActionFailure("auth_expired", "sign-in dialog shown but no credentials configured")
            await self._app_sign_in_dialog_only()
            await shop.wait_for()
            return {"detail": "signed in (app-native)"}
        return {"detail": "session already active"}

    async def browse(self):
        await self._goto_shop()
        count = await self.page.locator(".product").count()
        return {"detail": f"{count} products"}

    async def search(self, term):
        await self._goto_shop()
        category = random.choice(["Everyday", "Electronics", "Home"])
        await self.page.locator(f'button[data-filter="{category}"]').click()
        await self.page.wait_for_function(
            "c => document.querySelectorAll('.product').length > 0 || document.querySelector('#products .empty')", arg=category)
        names = await self.page.locator(".product").all_inner_texts()
        hits = [n for n in names if term.lower() in n.lower()]
        return {"detail": f"category={category} {len(names)} shown, {len(hits)} match '{term}' (no server-side search exists)"}

    async def add_to_cart(self, count=1):
        await self._goto_shop()
        buttons = self.page.locator('button[aria-label^="Add "]:not([disabled])')
        available = await buttons.count()
        if not available:
            if await self.page.locator('button[aria-label^="Add "]').count():
                return {"skipped": True, "detail": "every product is out of stock (stock exhausted by simulated orders)"}
            raise ActionFailure("assertion", "no add-to-bag buttons")
        for _ in range(count):
            before = int((await self.page.locator("#cart-count").inner_text()) or 0)
            await buttons.nth(random.randrange(available)).click()
            await self.page.wait_for_function(
                "b => Number(document.querySelector('#cart-count').textContent) > b", arg=before)
        return {"detail": f"cart count {await self.page.locator('#cart-count').inner_text()}"}

    async def checkout(self, decline=False):
        page = self.page
        self.last_checkout = None
        await page.locator("#cart-open").click()
        if decline:
            await page.locator("#decline").check()
        try:
            async with page.expect_response(lambda r: urlsplit(r.url).path == "/api/checkout") as info:
                await page.locator("#checkout").click()
            response = await info.value
        finally:
            sent = self.last_checkout
        body = {}
        try:
            body = await response.json()
        except Exception:
            pass
        if response.status >= 400:
            await self._close_bag()
            raise ActionFailure(classify_http(response.status), (body.get("detail") or "")[:160], response.status)
        order = body.get("order") or {}
        await self._close_bag()
        return {"order_id": order.get("id"), "checkout_key": sent["key"] if sent else None,
                "http_status": response.status, "order_status": order.get("status"),
                "items": sent["items"] if sent else None}

    async def _close_bag(self):
        for selector in ("#cart-close",):
            try:
                if await self.page.locator(selector).is_visible():
                    await self.page.locator(selector).click(timeout=2000)
            except Exception:
                pass

    def pending_key(self):
        return self.last_checkout["key"] if self.last_checkout else None

    async def retry_checkout(self, key, items, decline):
        result = await self._fetch("/api/checkout", {"key": key, "items": items, "decline": decline})
        if result["status"] >= 400:
            raise ActionFailure(classify_http(result["status"]), "", result["status"])
        order = (result["json"] or {}).get("order") or {}
        return {"order_id": order.get("id"), "checkout_key": key, "http_status": result["status"],
                "order_status": order.get("status")}

    async def wait_fulfilled(self, order_id, timeout_s):
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            orders = await self.server_orders()
            match = next((o for o in orders if o["id"] == order_id), None)
            if match and match["status"] == "fulfilled":
                return {"order_id": order_id, "order_status": "fulfilled"}
            await asyncio.sleep(2)
        raise ActionFailure("timeout", f"{order_id} not fulfilled within {timeout_s:.0f}s")

    async def server_orders(self):
        result = await self._fetch("/api/orders")
        if result["status"] >= 400:
            raise ActionFailure(classify_http(result["status"]), "", result["status"])
        return [{"id": o["id"], "idem_key": o.get("idem_key"), "status": o["status"], "created": o.get("created")}
                for o in (result["json"] or {}).get("orders", [])]

    async def _tab(self, name):
        await self._goto_shop()
        await self.page.get_by_role("button", name=name, exact=True).click()

    async def orders_view(self):
        await self._tab("Your orders")
        await self.page.wait_for_function(
            "() => document.querySelector('#orders .order-card, #orders .empty, #orders .notice')")
        if await self.page.locator("#orders .notice").count():
            raise ActionFailure("ui_error", (await self.page.locator("#orders .notice").first.inner_text())[:160])
        return {"detail": f"{await self.page.locator('#orders .order-card').count()} orders shown"}

    async def history_view(self):
        await self._tab("Your orders")
        await self.page.locator("#history-load").click()
        await self.page.wait_for_function(
            "() => document.querySelector('#history .order-card, #history .empty, #history .notice')")
        if await self.page.locator("#history .notice").count():
            raise ActionFailure("ui_error", (await self.page.locator("#history .notice").first.inner_text())[:160])
        return {"detail": f"{await self.page.locator('#history .order-card').count()} historical orders"}

    async def profile(self, update=True):
        await self._tab("Your profile")
        await self.page.wait_for_function("() => document.querySelector('#display-name') !== null")
        if update:
            await self.page.locator("#display-name").fill(f"Sim shopper {uuid.uuid4().hex[:6]}")
            async with self.page.expect_response(lambda r: urlsplit(r.url).path == "/api/profile" and r.request.method == "POST") as info:
                await self.page.locator("#profile-form button").click()
            response = await info.value
            if response.status >= 400:
                raise ActionFailure(classify_http(response.status), "", response.status)
        return {"detail": "profile updated" if update else "profile viewed"}

    async def support(self, text):
        await self._goto_shop()
        await self.page.get_by_role("button", name="Need a hand?", exact=True).click()
        await self.page.locator("#support-input").fill(text)
        async with self.page.expect_response(lambda r: urlsplit(r.url).path == "/api/support") as info:
            await self.page.locator("#support-form button").click()
        response = await info.value
        await self.page.wait_for_timeout(500)
        await self.page.locator("#support-close").click()
        if response.status >= 500 or response.status in (404, 501, 503):
            # Foundry support is disabled; a clear refusal is the expected graceful behaviour.
            return {"degraded": True, "http_status": response.status, "error_class": "support_disabled",
                    "detail": "support unavailable (expected while Foundry is disabled)"}
        if response.status >= 400:
            raise ActionFailure(classify_http(response.status), "", response.status)
        return {"http_status": response.status, "detail": "support answered"}

    async def token_refresh(self):
        if self.auth == "none":
            return {"skipped": True, "detail": "local profile has no EasyAuth"}
        if self.auth == "app":
            return await self._app_session_expiry()
        await self._goto_shop()
        state = {"blocked": 0}

        async def handler(route):
            if state["blocked"] == 0:
                state["blocked"] = 1
                await route.fulfill(status=401, body='{"detail":"simulated expiry"}', content_type="application/json")
            else:
                await route.continue_()

        await self.page.route("**/api/orders", handler)
        try:
            await self.page.get_by_role("button", name="Your orders", exact=True).click()
            await self.page.wait_for_function(
                "() => document.querySelector('#orders .order-card, #orders .empty, #orders .notice')")
            notice = await self.page.locator("#orders .notice").count()
        finally:
            await self.page.unroute("**/api/orders", handler)
        if notice:
            raise ActionFailure("auth_expired", "app did not recover from 401 via /.auth/refresh")
        return {"detail": "401 -> /.auth/refresh -> retried successfully"}

    async def _app_session_expiry(self):
        """Drop the session cookie to mimic expiry; the app must prompt for sign-in and recover after re-login."""
        await self._goto_shop()
        await self.context.clear_cookies()
        await self.page.get_by_role("button", name="Your orders", exact=True).click()
        await self.page.locator("dialog#auth[open]").wait_for()
        await self._app_sign_in_dialog_only()
        return {"detail": "session expired -> sign-in prompt -> re-authenticated"}

    async def _app_sign_in_dialog_only(self):
        page = self.page
        await page.fill('#auth-form input[name="email"]', self.cred.username)
        await page.fill('#auth-form input[name="password"]', self.cred.password)
        await page.press('#auth-form input[name="password"]', "Enter")
        await page.wait_for_function(
            "() => !document.querySelector('#auth').open || document.querySelector('#auth-error').textContent.trim()")
        error = (await page.locator("#auth-error").inner_text()).strip()
        if error:
            raise ActionFailure("bad_credentials", error[:200])

    async def logout(self):
        if self.auth == "none":
            return {"skipped": True, "detail": "local profile has no sign-out"}
        await self._goto_shop()
        if self.auth == "app":
            await self.page.locator("#local-signout").click()
            await self.page.locator("dialog#auth[open]").wait_for()
            return {"detail": "signed out"}
        await self.page.locator("#signout").click()
        await self.page.wait_for_load_state("domcontentloaded")
        return {"detail": "signed out"}


class MockWorld:
    """Shared in-memory storefront with a scripted outage, ambiguous commits and replication loss."""

    def __init__(self, outage=(), lose=0, seed=1):
        self.start = time.time()
        self.outage, self.lose = outage, lose
        self.orders = {}  # user -> list of order dicts
        self.rng = random.Random(seed)
        self.applied_loss = False

    def down(self):
        if not self.outage:
            return False
        elapsed = time.time() - self.start
        return self.outage[0] <= elapsed < self.outage[1]

    def apply_loss(self):
        if self.applied_loss or not self.outage or time.time() - self.start < self.outage[1] or not self.lose:
            return
        self.applied_loss = True
        everything = sorted((o for orders in self.orders.values() for o in orders if o["committed"] < self.outage[1]),
                            key=lambda o: o["committed"])
        doomed = {o["id"] for o in everything[-self.lose:]}
        for user in self.orders:
            self.orders[user] = [o for o in self.orders[user] if o["id"] not in doomed]


class MockDriver:
    def __init__(self, world, config, credential, on_intent):
        self.world, self.config, self.cred, self.on_intent = world, config, credential, on_intent
        self.user = credential.name if credential else "mock"
        self.cart = 0
        self.pending = None

    async def open(self):
        return None

    async def close(self):
        return None

    async def _op(self, base=0.02):
        await asyncio.sleep(base + self.world.rng.random() * 0.03)
        if self.world.down():
            raise ActionFailure("http_5xx", "mock outage", 503)

    async def sign_in(self):
        await self._op()
        return {"detail": "mock sign-in"}

    async def browse(self):
        await self._op()
        return {"detail": "6 products"}

    async def search(self, term):
        await self._op()
        return {"detail": f"mock search '{term}'"}

    async def add_to_cart(self, count=1):
        await asyncio.sleep(0.02)  # the cart is cached client-side, so checkout is still attempted in an outage
        self.cart += count
        return {"detail": f"cart {self.cart}"}

    async def checkout(self, decline=False):
        key = f"mock-{uuid.uuid4().hex[:12]}"
        items = [{"id": "P-1", "quantity": max(1, self.cart)}]
        self.on_intent(key, items, decline)
        self.pending = key
        if self.world.down():
            # half the time the commit succeeds but the acknowledgement is lost: an ambiguous checkout
            if self.world.rng.random() < 0.5:
                self._commit(key, items, decline)
            await asyncio.sleep(0.05)
            raise ActionFailure("http_5xx", "mock outage during checkout", 503)
        await self._op()
        order = self._commit(key, items, decline)
        self.cart = 0
        return {"order_id": order["id"], "checkout_key": key, "http_status": 200,
                "order_status": order["status"], "items": items}

    def _commit(self, key, items, decline):
        orders = self.world.orders.setdefault(self.user, [])
        existing = next((o for o in orders if o["idem_key"] == key), None)
        if existing:
            return existing
        order = {"id": "ORD-" + uuid.uuid4().hex[:16].upper(), "idem_key": key,
                 "status": "payment_declined" if decline else "paid", "created": time.time(),
                 "committed": time.time() - self.world.start}
        orders.append(order)
        return order

    def pending_key(self):
        return self.pending

    async def retry_checkout(self, key, items, decline):
        await self._op()
        order = self._commit(key, items, decline)
        return {"order_id": order["id"], "checkout_key": key, "http_status": 200, "order_status": order["status"]}

    async def wait_fulfilled(self, order_id, timeout_s):
        await asyncio.sleep(0.1)
        for order in self.world.orders.get(self.user, []):
            if order["id"] == order_id:
                order["status"] = "fulfilled"
                return {"order_id": order_id, "order_status": "fulfilled"}
        raise ActionFailure("timeout", f"{order_id} not found while waiting for fulfillment")

    async def server_orders(self):
        await self._op(0.01)
        self.world.apply_loss()
        return [{k: o[k] for k in ("id", "idem_key", "status", "created")} for o in self.world.orders.get(self.user, [])]

    async def orders_view(self):
        await self._op()
        return {"detail": "mock orders"}

    async def history_view(self):
        await self._op()
        return {"detail": "mock history"}

    async def profile(self, update=True):
        await self._op()
        return {"detail": "mock profile"}

    async def support(self, text):
        await self._op()
        return {"degraded": True, "http_status": 503, "error_class": "support_disabled",
                "detail": "support unavailable (expected while Foundry is disabled)"}

    async def token_refresh(self):
        await self._op()
        return {"detail": "mock refresh"}

    async def logout(self):
        await self._op()
        return {"detail": "mock sign-out"}
