"""Load generator: virtual users, journeys, phase stamping and resume-safe recording."""
import asyncio
import json
import random
import time
from pathlib import Path

from simulator import PHASES
from simulator.config import UserCredential, validate_phase
from simulator.drivers import ActionFailure, BrowserDriver, MockDriver, MockWorld, classify_exception
from simulator.events import EventLog, make_event, read_events

JOURNEYS = {
    "shopper_checkout": 35, "browse_only": 25, "account": 15, "history": 10,
    "session": 10, "support": 5, "decline_checkout": 5,
}


class PhaseSource:
    """Phase comes from <run-dir>/phase.txt when present (change live with `phase` command), else the CLI value."""

    def __init__(self, run_dir, default):
        self.path = Path(run_dir) / "phase.txt"
        self.default = validate_phase(default)

    def current(self):
        try:
            value = self.path.read_text(encoding="utf-8").strip()
        except OSError:
            return self.default
        return value if value in PHASES else self.default


def set_phase(run_dir, phase):
    path = Path(run_dir) / "phase.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(validate_phase(phase) + "\n", encoding="utf-8")


def recover_pending(events):
    """Checkouts whose intent was logged but never acknowledged: {user: {key: (items, decline)}}."""
    intents, acked = {}, set()
    for event in events:
        if event["action"] == "checkout_intent":
            intents[event["checkout_key"]] = (event["user"], event.get("items"), bool(event.get("decline")))
        elif event["action"] in ("checkout", "checkout_retry") and event["status"] == "ok" and event.get("order_id"):
            acked.add(event["checkout_key"])
    pending = {}
    for key, (user, items, decline) in intents.items():
        if key not in acked and items:
            pending.setdefault(user, {})[key] = (items, decline)
    return pending


class Simulator:
    def __init__(self, config, sinks=()):
        self.cfg = config
        self.rng = random.Random(config.seed)
        self.log = EventLog(config.run_dir / "events.jsonl", sinks)
        self.phase = PhaseSource(config.run_dir, config.phase)
        self.stop = asyncio.Event()
        self.pending = {}
        self.expired = set()

    def _meta_path(self):
        return self.cfg.run_dir / "run.json"

    def _prepare(self):
        run_dir, now = self.cfg.run_dir, time.time()
        existing = read_events(run_dir / "events.jsonl")
        if existing and not self.cfg.resume:
            raise SystemExit(f"{run_dir} already has events; pass --resume to continue it or choose a new --run-id")
        self.pending = recover_pending(existing) if self.cfg.resume else {}
        meta = {"run_id": self.cfg.run_id, "base_url": self.cfg.base_url, "browser": self.cfg.browser,
                "users": self.cfg.users, "think_s": self.cfg.think_s, "ramp_s": self.cfg.ramp_s,
                "mock": self.cfg.mock, "auth": self.cfg.resolved_auth(), "segments": []}
        if self._meta_path().exists():
            meta = json.loads(self._meta_path().read_text(encoding="utf-8")) | {"users": self.cfg.users}
        meta["segments"].append({"start_epoch": now, "duration_s": self.cfg.duration_s})
        run_dir.mkdir(parents=True, exist_ok=True)
        self._meta_path().write_text(json.dumps(meta, indent=2), encoding="utf-8")
        self.deadline = now + self.cfg.duration_s
        return now

    def emit(self, user, action, status, **kw):
        self.log.write(make_event(self.cfg.run_id, self.phase.current(), user, action, status, **kw))

    async def step(self, user, driver, action, call, key_hint=None):
        """Run one driver call, timing it and recording exactly one event. Returns (ok, result)."""
        started = time.perf_counter()
        phase = self.phase.current()
        try:
            result = await asyncio.wait_for(call(), self.cfg.action_timeout_s * 4 + self.cfg.confirm_timeout_s)
            result = result or {}
            status = "skipped" if result.get("skipped") else "degraded" if result.get("degraded") else "ok"
            self.log.write(make_event(
                self.cfg.run_id, phase, user, action, status, (time.perf_counter() - started) * 1000,
                result.get("http_status"), result.get("order_id"), result.get("checkout_key"),
                result.get("error_class"), result.get("detail"),
                **{k: v for k, v in result.items() if k in {"order_status", "items"}}))
            return True, result
        except asyncio.CancelledError:
            raise
        except Exception as error:
            error_class, detail, http_status = classify_exception(error)
            if error_class == "auth_expired":
                self.expired.add(user)
            self.log.write(make_event(
                self.cfg.run_id, phase, user, action, "fail", (time.perf_counter() - started) * 1000,
                http_status, None, key_hint() if key_hint else None, error_class, detail))
            return False, {"error_class": error_class}

    async def reconcile(self, user, driver):
        started = time.perf_counter()
        try:
            orders = await driver.server_orders()
        except Exception as error:
            error_class, detail, http_status = classify_exception(error)
            self.emit(user, "reconcile", "fail", latency_ms=(time.perf_counter() - started) * 1000,
                      http_status=http_status, error_class=error_class, detail=detail, complete=False)
            return False
        self.emit(user, "reconcile", "info", latency_ms=(time.perf_counter() - started) * 1000,
                  detail=f"{len(orders)} server orders", complete=True, server_orders=orders)
        return True

    async def settle_pending(self, user, driver):
        for key, (items, decline) in list(self.pending.get(user, {}).items()):
            ok, result = await self.step(user, driver, "checkout_retry",
                                         lambda: driver.retry_checkout(key, items, decline), key_hint=lambda: key)
            if not ok and result.get("error_class") == "http_4xx":
                # a definitive rejection (e.g. stock exhausted, key conflict) will never succeed on retry
                self.pending[user].pop(key, None)
                self.emit(user, "checkout_abandoned", "info", checkout_key=key,
                          detail="server rejected checkout definitively; not retried")
                continue
            if ok:
                self.pending[user].pop(key, None)
                if result.get("order_status") != "payment_declined" and result.get("order_id"):
                    await self.step(user, driver, "order_confirm",
                                    lambda: driver.wait_fulfilled(result["order_id"], self.cfg.confirm_timeout_s))

    def pick(self):
        return self.rng.choices(list(JOURNEYS), weights=list(JOURNEYS.values()))[0]

    async def journey(self, name, user, driver, state):
        run = lambda action, call, **kw: self.step(user, driver, action, call, **kw)  # noqa: E731
        if name in ("shopper_checkout", "decline_checkout"):
            decline = name == "decline_checkout"
            for action, call in (("browse", driver.browse), ("search", lambda: driver.search("bottle")),
                                 ("add_to_cart", lambda: driver.add_to_cart(self.rng.randint(1, 3)))):
                ok, result = await run(action, call)
                if not ok or result.get("skipped"):
                    return
            ok, result = await run("checkout", lambda: driver.checkout(decline), key_hint=driver.pending_key)
            if not ok:
                key = driver.pending_key()
                intent = state["intents"].get(key)
                if key and intent:
                    self.pending.setdefault(user, {})[key] = intent
                return
            state["intents"].pop(result.get("checkout_key"), None)
            if not decline and result.get("order_id"):
                await run("order_confirm", lambda: driver.wait_fulfilled(result["order_id"], self.cfg.confirm_timeout_s))
                await run("orders_view", driver.orders_view)
        elif name == "browse_only":
            for action, call in (("browse", driver.browse), ("search", lambda: driver.search("lamp")),
                                 ("browse", driver.browse)):
                if not (await run(action, call))[0]:
                    return
        elif name == "account":
            for action, call in (("profile", lambda: driver.profile(self.rng.random() < 0.5)),
                                 ("orders_view", driver.orders_view), ("history_view", driver.history_view)):
                if not (await run(action, call))[0]:
                    return
        elif name == "history":
            for action, call in (("history_view", driver.history_view), ("orders_view", driver.orders_view)):
                if not (await run(action, call))[0]:
                    return
        elif name == "support":
            await run("support", lambda: driver.support("Where is my latest order?"))
        elif name == "session":
            if (await run("token_refresh", driver.token_refresh))[0]:
                ok, result = await run("logout", driver.logout)
                if ok and not result.get("skipped"):
                    state["signed_in"] = False

    async def think(self):
        delay = self.cfg.think_s * self.rng.uniform(0.5, 1.5)
        try:
            await asyncio.wait_for(self.stop.wait(), delay)
        except asyncio.TimeoutError:
            pass

    async def user_loop(self, index, make_driver, credential):
        user = credential.name
        await asyncio.sleep(index * self.cfg.ramp_s / max(1, self.cfg.users))
        state = {"signed_in": False, "intents": {}}

        def on_intent(key, items, decline):
            state["intents"][key] = (items, decline)
            self.emit(user, "checkout_intent", "info", checkout_key=key, items=items, decline=decline)

        driver = make_driver(credential, on_intent)
        await driver.open()
        journeys, next_reconcile = 0, time.time() + self.cfg.reconcile_every_s
        try:
            while time.time() < self.deadline and not self.stop.is_set():
                if not state["signed_in"]:
                    ok, result = await self.step(user, driver, "sign_in", driver.sign_in)
                    if not ok:
                        if result.get("error_class") in ("bad_credentials", "mfa_required"):
                            self.emit(user, "user_stopped", "info", error_class=result["error_class"],
                                      detail="virtual user stopped; fix credentials and --resume")
                            return
                        await self.think()
                        continue
                    state["signed_in"] = True
                await self.settle_pending(user, driver)
                await self.journey(self.pick(), user, driver, state)
                journeys += 1
                if time.time() >= next_reconcile:
                    await self.reconcile(user, driver)
                    next_reconcile = time.time() + self.cfg.reconcile_every_s
                if user in self.expired:
                    self.expired.discard(user)
                    state["signed_in"] = False
                if journeys % self.cfg.recycle_after_journeys == 0:
                    await driver.close()
                    await driver.open()
                    state["signed_in"] = self.cfg.resolved_auth() == "none" or bool(credential.storage_state)
                await self.think()
        finally:
            await self.final_settle(user, driver)
            await driver.close()

    async def final_settle(self, user, driver):
        """Retry unresolved checkouts and take a last server read-back, tolerating a brief ongoing outage."""
        end = time.time() + 120
        while time.time() < end:
            await self.settle_pending(user, driver)
            if not self.pending.get(user) and await self.reconcile(user, driver):
                return
            await asyncio.sleep(5)

    async def run(self):
        self._prepare()
        credentials = list(self.cfg.credentials)
        while len(credentials) < self.cfg.users:
            credentials.append(UserCredential(f"user{len(credentials) + 1}"))
        credentials = credentials[:self.cfg.users]
        self.emit("-", "run_start", "info", detail=json.dumps({
            "users": self.cfg.users, "browser": self.cfg.browser, "resume": self.cfg.resume,
            "pending_recovered": sum(len(v) for v in self.pending.values())}))
        if self.cfg.mock:
            world = MockWorld(self.cfg.mock_outage, self.cfg.mock_lose, self.cfg.seed or 1)
            make = lambda cred, cb: MockDriver(world, self.cfg, cred, cb)  # noqa: E731
            await self._gather(make, credentials)
        else:
            from playwright.async_api import async_playwright
            async with async_playwright() as pw:
                browser = await getattr(pw, self.cfg.browser).launch(headless=self.cfg.headless)
                try:
                    make = lambda cred, cb: BrowserDriver(pw, browser, self.cfg, cred, cb)  # noqa: E731
                    await self._gather(make, credentials)
                finally:
                    await browser.close()
        self.emit("-", "run_end", "info")

    async def _gather(self, make, credentials):
        tasks = [asyncio.create_task(self.user_loop(i, make, c)) for i, c in enumerate(credentials)]
        try:
            await asyncio.gather(*tasks)
        except BaseException:
            self.stop.set()
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            raise
