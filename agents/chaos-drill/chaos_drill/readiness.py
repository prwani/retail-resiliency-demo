"""DR-readiness gate: verify, read-only, that the recovery path an experiment relies on actually exists.

An experiment whose preconditions are missing or cannot be verified is BLOCKED (fail closed). There is no override:
the engine refuses blocked experiments even with --execute. Customers with partial DR run only what passes.
"""
from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from typing import Callable, Optional

from .safety import command_violations

API_ARM_RECOVERY = "2023-06-01"
API_CHAOS = "2024-01-01"


@dataclass(frozen=True)
class Rule:
    fact: str
    minimum: int
    description: str
    remediation: str


RULES = {
    "web-app-stop": [Rule("frontdoorEnabledOrigins", 2,
                          "Front Door has a second enabled origin to fail over to",
                          "Deploy the web tier in the secondary region and add it as a priority-2 origin in the Front Door origin group.")],
    "frontdoor-origin-disable": [Rule("frontdoorEnabledOrigins", 2,
                                      "Front Door origin group has at least two enabled origins",
                                      "Add a secondary-region origin to the origin group before disabling the primary.")],
    "chaos-studio-experiment": [Rule("chaosExperimentExists", 1,
                                     "The Chaos Studio experiment exists",
                                     "Create the experiment (targets, faults, scope) in Chaos Studio first.")],
    "sql-failover-group-planned": [Rule("sqlFailoverGroups", 1,
                                        "A SQL failover group with a secondary server exists",
                                        "Create a secondary SQL server in the paired region and a failover group (docs/dr).")],
    "cosmos-failover-priority": [Rule("cosmosRegions", 2,
                                      "The Cosmos DB account replicates to at least two regions",
                                      "Add a secondary region to the Cosmos DB account.")],
    "sql-point-in-time-restore": [Rule("sqlDbExists", 1,
                                       "The source database exists and has restore points",
                                       "Verify the database name and backup retention.")],
    "postgres-replica-promote": [Rule("pgReplicas", 1,
                                      "A PostgreSQL read replica exists",
                                      "Create a cross-region read replica from IaC.")],
    "asr-test-failover": [Rule("asrProtectedItems", 1,
                               "The Recovery Services vault has replicated (protected) items",
                               "Enable Site Recovery replication for the VMs into the secondary region.")],
}


def is_read_only(cmd: list) -> bool:
    if not cmd or cmd[0] != "az" or command_violations(cmd):
        return False
    if len(cmd) > 1 and cmd[1] == "rest":
        return "--method" in cmd and cmd[cmd.index("--method") + 1].lower() == "get"
    return any(w in cmd for w in ("show", "list"))


def _az_json(runner: Callable, cmd: list):
    if not is_read_only(cmd):
        raise PermissionError(f"readiness probes must be read-only: {cmd[:3]}")
    return runner(cmd)


def _live_runner(cmd: list):
    import shutil
    exe = shutil.which(cmd[0])
    out = subprocess.run([exe, *cmd[1:]] if exe else cmd, capture_output=True, text=True, check=True, shell=False).stdout
    return json.loads(out) if out.strip() else None


def _p(t, key, default=""):
    return t.get("params", {}).get(key, default)


def collect(fact: str, t: dict, sub: str, runner: Callable) -> Optional[int]:
    """Read one fact for a target using read-only az calls. Returns None when it cannot be determined."""
    s = ["--subscription", sub] if sub else []
    rg, name = t.get("resourceGroup", ""), t["name"]
    try:
        if fact == "frontdoorEnabledOrigins":
            profile = _p(t, "edgeProfile") or (name if t["type"].lower() == "microsoft.cdn/profiles" else "")
            group = _p(t, "originGroup")
            if not (profile and group):
                return None
            rows = _az_json(runner, ["az", "afd", "origin", "list", "-g", _p(t, "edgeResourceGroup", rg), "--profile-name", profile,
                                     "--origin-group-name", group, "-o", "json"] + s) or []
            return sum(1 for r in rows if str(r.get("enabledState", "Enabled")).lower() == "enabled")
        if fact == "sqlFailoverGroups":
            rows = _az_json(runner, ["az", "sql", "failover-group", "list", "-g", rg, "-s", name, "-o", "json"] + s) or []
            return len(rows)
        if fact == "cosmosRegions":
            doc = _az_json(runner, ["az", "cosmosdb", "show", "-g", rg, "-n", name, "-o", "json"] + s) or {}
            return len(doc.get("locations", []))
        if fact == "pgReplicas":
            rows = _az_json(runner, ["az", "postgres", "flexible-server", "replica", "list", "-g", rg, "-n", name, "-o", "json"] + s) or []
            return len(rows)
        if fact == "asrProtectedItems":
            if not sub:
                return None
            url = (f"https://management.azure.com/subscriptions/{sub}/resourceGroups/{rg}/providers/Microsoft.RecoveryServices/"
                   f"vaults/{name}/replicationProtectedItems?api-version={API_ARM_RECOVERY}")
            doc = _az_json(runner, ["az", "rest", "--method", "get", "--url", url]) or {}
            return len(doc.get("value", []))
        if fact == "chaosExperimentExists":
            exp = _p(t, "experimentId")
            if not exp:
                return None
            _az_json(runner, ["az", "rest", "--method", "get", "--url", f"https://management.azure.com{exp}?api-version={API_CHAOS}"])
            return 1
        if fact == "sqlDbExists":
            db = _p(t, "database")
            if not db:
                return None
            _az_json(runner, ["az", "sql", "db", "show", "-g", rg, "-s", _p(t, "server", name), "-n", db, "-o", "json"] + s)
            return 1
    except PermissionError:
        raise
    except Exception:
        return None
    return None


class LiveFacts:
    def __init__(self, subscription: str, runner: Callable = _live_runner):
        self.sub, self.runner = subscription, runner

    def get(self, fact: str, target: dict) -> Optional[int]:
        return collect(fact, target, self.sub, self.runner)


class FixtureFacts:
    """Offline facts keyed by target name: {"demo-sql": {"sqlFailoverGroups": 1}}."""

    def __init__(self, doc: dict):
        self.doc = doc

    def get(self, fact: str, target: dict) -> Optional[int]:
        return self.doc.get(target["name"], {}).get(fact)


def evaluate(exp: dict, facts) -> dict:
    checks, missing, remediation = [], [], []
    for rule in RULES.get(exp["action"], []):
        value = facts.get(rule.fact, exp["target"])
        ok = value is not None and value >= rule.minimum
        detail = "could not be verified (fail closed)" if value is None else f"found {value}, need >= {rule.minimum}"
        checks.append({"check": rule.description, "ok": ok, "detail": detail})
        if not ok:
            missing.append(f"{rule.description}: {detail}")
            remediation.append(rule.remediation)
    if not checks:
        missing.append("no readiness rule defined for this action (fail closed)")
    status = "ready" if checks and not missing else "blocked"
    return {"status": status, "checks": checks, "reason": "; ".join(missing), "remediation": " ".join(remediation)}


def assess(experiments: list, facts) -> list:
    for e in experiments:
        e["readiness"] = evaluate(e, facts)
    return experiments


def summary(experiments: list) -> dict:
    ready = [e for e in experiments if e.get("readiness", {}).get("status") == "ready"]
    blocked = [e for e in experiments if e not in ready]
    verdict = "none" if not ready else ("complete" if not blocked else "partial")
    return {"verdict": verdict, "runnable": len(ready), "blocked": len(blocked),
            "items": [{"id": e["id"], "action": e["action"], "target": e["target"]["name"],
                       "status": e.get("readiness", {}).get("status", "blocked"),
                       "checks": e.get("readiness", {}).get("checks", []),
                       "reason": e.get("readiness", {}).get("reason", "no readiness verdict (fail closed)"),
                       "remediation": e.get("readiness", {}).get("remediation", "")} for e in experiments]}
