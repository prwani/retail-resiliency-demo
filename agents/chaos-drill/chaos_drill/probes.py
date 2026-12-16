"""Steady-state probes and the offline simulation world."""
from __future__ import annotations

import json
import time
import urllib.request


class RealClock:
    def now(self) -> float:
        return time.monotonic()

    def sleep(self, s: float) -> None:
        time.sleep(s)


class FakeClock:
    def __init__(self):
        self.t = 0.0

    def now(self) -> float:
        return self.t

    def sleep(self, s: float) -> None:
        self.t += s


class HttpProbe:
    """Storefront / order probe. Anonymous GET only; URLs come from config or STOREFRONT_URL."""

    def __init__(self, urls: list, timeout: float = 5.0, opener=None):
        self.urls, self.timeout = urls, timeout
        self.opener = opener or urllib.request.urlopen

    def check(self) -> bool:
        for u in self.urls:
            try:
                with self.opener(u, timeout=self.timeout) as r:
                    if not 200 <= r.status < 400:
                        return False
            except Exception:
                return False
        return True


class SimWorld:
    """Deterministic stand-in for Azure: a runner and a probe sharing a virtual clock.

    scenario per action: {"mode": "down_until_rollback", "recoverAfterRollbackSeconds": n}
                         {"mode": "down_for", "seconds": n}   (failover: unhealthy, then healthy on its own)
                         {"mode": "no_impact"}
    """

    def __init__(self, scenarios: dict, clock: FakeClock, lag_seconds: float = 0.0):
        self.scenarios, self.clock, self.lag = scenarios, clock, lag_seconds
        self.commands: list = []
        self.current: dict | None = None
        self.down_from = self.down_until = None
        self.rolled_back_at = None

    def arm(self, action: str) -> None:
        self.current = self.scenarios.get(action, {"mode": "no_impact"})
        self.down_from = self.down_until = self.rolled_back_at = None

    def run(self, cmd: list) -> None:
        self.commands.append(cmd)
        sc = self.current or {}
        if self.down_from is None and sc.get("mode") in ("down_until_rollback", "down_for"):
            self.down_from = self.clock.now()
            if sc["mode"] == "down_for":
                self.down_until = self.down_from + sc["seconds"]
        elif self.down_from is not None and sc.get("mode") == "down_until_rollback":
            self.down_until = self.clock.now() + sc.get("recoverAfterRollbackSeconds", 0)

    def check(self) -> bool:
        if self.down_from is None:
            return True
        if self.down_until is None:
            return False
        return not (self.down_from <= self.clock.now() < self.down_until)

    def replication_lag_seconds(self) -> float:
        return self.lag


def load_scenarios(path) -> dict:
    return json.loads(open(path, encoding="utf-8").read())
