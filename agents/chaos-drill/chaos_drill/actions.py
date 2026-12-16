"""Catalog of permitted actions. Only these can ever be executed; each defines its own rollback.

Actions never delete or purge. Anything irreversible or without a safe az equivalent is manual-only: the agent
plans it and prints the runbook steps, but does not run it.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional

API_CHAOS = "2024-01-01"


@dataclass(frozen=True)
class ActionSpec:
    name: str
    kind: str  # chaos | drill
    target_type: str  # lowercase ARM type the action applies to
    description: str
    hypothesis: str
    inject: Optional[Callable] = None  # (target, sub) -> list of commands
    rollback: Optional[Callable] = None
    manual_steps: tuple = ()
    leaves_artifacts: str = ""  # something the user must clean up manually (we never delete)
    outage_expected: bool = True


def _s(sub):
    return ["--subscription", sub] if sub else []


def _p(t, key, default=""):
    return t.get("params", {}).get(key, default)


def _webapp(verb):
    return lambda t, sub: [["az", "webapp", verb, "-g", t["resourceGroup"], "-n", t["name"]] + _s(sub)]


def _afd(state):
    return lambda t, sub: [["az", "afd", "origin", "update", "-g", t["resourceGroup"], "--profile-name", t["name"],
                            "--origin-group-name", _p(t, "originGroup"), "--origin-name", _p(t, "origin"),
                            "--enabled-state", state] + _s(sub)]


def _sql_fg(to_secondary):
    def build(t, sub):
        server = _p(t, "secondaryServer") if to_secondary else _p(t, "primaryServer")
        rg = _p(t, "serverResourceGroup", t["resourceGroup"])
        return [["az", "sql", "failover-group", "set-primary", "-g", rg, "-s", server,
                 "-n", _p(t, "failoverGroup")] + _s(sub)]  # planned: no --allow-data-loss, ever
    return build


def _cosmos(swap):
    def build(t, sub):
        first, second = (_p(t, "secondaryRegion"), _p(t, "primaryRegion")) if swap else (_p(t, "primaryRegion"), _p(t, "secondaryRegion"))
        return [["az", "cosmosdb", "failover-priority-change", "-g", t["resourceGroup"], "-n", t["name"],
                 "--failover-policies", f"{first}=0", f"{second}=1"] + _s(sub)]
    return build


def _chaos_rest(op):
    return lambda t, sub: [["az", "rest", "--method", "post", "--url",
                            f"https://management.azure.com{_p(t, 'experimentId')}/{op}?api-version={API_CHAOS}"]]


def _sql_restore(t, sub):
    return [["az", "sql", "db", "restore", "-g", t["resourceGroup"], "-s", _p(t, "server"), "-n", _p(t, "database"),
             "--dest-name", _p(t, "restoreName", f"{_p(t, 'database')}-drill"),
             "--time", _p(t, "restorePointUtc")] + _s(sub)]


CATALOG = {
    a.name: a for a in (
        ActionSpec("web-app-stop", "chaos", "microsoft.web/sites", "Stop the primary-region web app",
                   "With the primary web app stopped, Front Door serves the storefront from the secondary origin and the "
                   "probe success ratio stays above the steady-state threshold.",
                   _webapp("stop"), _webapp("start")),
        ActionSpec("frontdoor-origin-disable", "chaos", "microsoft.cdn/profiles", "Disable the primary Front Door origin",
                   "With the primary origin disabled, Front Door shifts traffic to the priority-2 origin within the "
                   "documented failover time.", _afd("Disabled"), _afd("Enabled")),
        ActionSpec("chaos-studio-experiment", "chaos", "microsoft.chaos/experiments", "Start a pre-built Azure Chaos Studio experiment",
                   "The workload tolerates the fault defined in the Chaos Studio experiment.",
                   _chaos_rest("start"), _chaos_rest("cancel")),
        ActionSpec("sql-failover-group-planned", "drill", "microsoft.sql/servers", "Planned SQL failover-group failover (no data loss)",
                   "A planned failover completes with zero data loss and orders resume within the tier 1 RTO.",
                   _sql_fg(True), _sql_fg(False), outage_expected=False),
        ActionSpec("cosmos-failover-priority", "drill", "microsoft.documentdb/databaseaccounts", "Swap Cosmos DB failover priorities",
                   "Catalog reads and writes continue from the secondary region within the tier 1 RTO.",
                   _cosmos(True), _cosmos(False), outage_expected=False),
        ActionSpec("sql-point-in-time-restore", "drill", "microsoft.sql/servers/databases", "Restore a SQL database to a new copy",
                   "A point-in-time restore completes inside the tier RTO and the copy holds data up to the restore point.",
                   _sql_restore, None, leaves_artifacts="restored copy '<database>-drill' (delete it yourself when finished)",
                   outage_expected=False),
        ActionSpec("postgres-replica-promote", "drill", "microsoft.dbforpostgresql/flexibleservers", "Promote the cross-region replica",
                   "Promoting the replica yields a writable server within RTO with data loss inside the RPO.",
                   manual_steps=("Promote to primary is irreversible (it breaks replication); run it only in the DR rehearsal "
                                 "window as in docs/dr, then rebuild the replica from IaC.",
                                 "Measure time from promote to first successful write; compare replica lag before promote with the RPO."),
                   outage_expected=False),
        ActionSpec("asr-test-failover", "drill", "microsoft.recoveryservices/vaults", "Site Recovery test failover for the VM workload",
                   "A test failover brings the warehouse VMs up in the isolated test network within the tier RTO.",
                   manual_steps=("Run the test failover from the Recovery Services vault into the isolated test network (never production).",
                                 "Record time to healthy; clean up the test failover from the portal yourself (the agent never deletes)."),
                   outage_expected=False),
    )
}

BY_TARGET_TYPE: dict = {}
for _a in CATALOG.values():
    BY_TARGET_TYPE.setdefault(_a.target_type, []).append(_a)
