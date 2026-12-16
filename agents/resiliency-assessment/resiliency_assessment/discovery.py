"""Discovery agent: builds an inventory of the workload and hub, read-only.

Live mode shells out to the Azure CLI but only through an allow-list of read verbs.
Offline mode loads a sanitized fixture.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from .models import Inventory, Resource

READ_VERBS = {"show", "list", "list-locations", "query"}
GRAPH_QUERY = (
    "Resources | where resourceGroup in~ ({groups}) | project id, name, type, location, zones, sku, kind, "
    "properties, tags"
)


class ReadOnlyViolation(Exception):
    pass


def _resolve(cmd: list) -> list:
    # Windows az/azqr shims (.cmd) are not found by CreateProcess without an explicit path
    exe = shutil.which(cmd[0])
    return [exe, *cmd[1:]] if exe else cmd


def assert_read_only(args: list) -> None:
    """Allow `az graph query` and any `az ... show|list`; reject everything else."""
    if not args or args[0] != "az":
        raise ReadOnlyViolation(f"not an az command: {args[:1]}")
    words = [a for a in args[1:] if not a.startswith("-")]
    if words[:2] == ["graph", "query"]:
        return
    verb = next((w for w in reversed(words) if w in READ_VERBS or w in {
        "create", "delete", "update", "set", "start", "stop", "deploy", "restart", "failover", "purge",
        "invoke", "add", "remove", "assign", "move", "scale", "swap", "cancel"}), None)
    if verb not in READ_VERBS:
        raise ReadOnlyViolation(f"refusing non-read az command: {' '.join(args[:4])}")


def run_az(args: list) -> object:
    assert_read_only(args)
    out = subprocess.run(_resolve(args), capture_output=True, text=True, check=True, shell=False).stdout
    return json.loads(out or "null")


def _graph(subscription: str, groups: list, runner=run_az) -> list:
    quoted = ", ".join(f"'{g}'" for g in groups)
    data = runner(["az", "graph", "query", "-q", GRAPH_QUERY.format(groups=quoted),
                   "--subscriptions", subscription, "--first", "1000", "-o", "json"])
    return (data or {}).get("data", [])


def discover_live(config: dict, runner=run_az) -> Inventory:
    """config: {workload:{subscription,resourceGroups[]}, hub:{subscription,resourceGroups[]}|None, regions}"""
    resources = []
    for module in ("workload", "hub"):
        part = config.get(module)
        if not part:
            continue
        for row in _graph(part["subscription"], part["resourceGroups"], runner):
            resources.append(Resource.from_dict(row, module))
    return Inventory(resources, config.get("primaryRegion", "swedencentral"),
                     config.get("secondaryRegion", "norwayeast"))


def discover_fixture(path: Path) -> Inventory:
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    res = [Resource.from_dict(r, r.get("module", "workload")) for r in doc["resources"]]
    return Inventory(res, doc.get("primaryRegion", "swedencentral"), doc.get("secondaryRegion", "norwayeast"))
