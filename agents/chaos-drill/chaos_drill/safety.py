"""Safety layer shared by the chaos and DR drill agents. Everything here is deny-by-default."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# Any command token matching one of these is refused, whatever the action catalog says.
FORBIDDEN_VERBS = {"delete", "purge", "remove", "destroy", "drop", "wipe", "reset-password"}
FORBIDDEN_SUBSTRINGS = ("fabric", "onelake", "onedrive")  # Fabric DR OneDrive switch is never touched
FORBIDDEN_GROUPS = {"policy", "role", "ad", "lock", "feature", "provider"}  # no policy, RBAC, lock or registration changes
_GUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)


class SafetyViolation(Exception):
    pass


@dataclass
class Policy:
    allowed_resource_groups: set = field(default_factory=set)
    explicit_allow: set = field(default_factory=set)  # resource names that override the hub / prod-like exclusion
    excluded_modules: set = field(default_factory=lambda: {"hub"})
    prod_markers: tuple = ("prod", "prd")

    @classmethod
    def from_config(cls, cfg: dict) -> "Policy":
        return cls(allowed_resource_groups={g.lower() for g in cfg.get("allowedResourceGroups", [])},
                   explicit_allow={n.lower() for n in cfg.get("explicitAllow", [])})

    def target_violations(self, target: dict) -> list:
        name, rg = target["name"].lower(), target.get("resourceGroup", "").lower()
        out = []
        if rg not in self.allowed_resource_groups:
            out.append(f"resource group '{rg}' is not in the allow-list")
        excluded = target.get("module", "workload") in self.excluded_modules or any(m in name or m in rg for m in self.prod_markers)
        if excluded and name not in self.explicit_allow:
            out.append(f"'{name}' is hub or prod-like and not explicitly allowed")
        return out


def command_violations(cmd: list) -> list:
    out = []
    tokens = [str(t).lower() for t in cmd]
    if not tokens or tokens[0] not in ("az", "azqr"):
        return [f"only az commands may be run (got '{tokens[:1]}')"]
    if len(tokens) > 1 and tokens[1] in FORBIDDEN_GROUPS:
        out.append(f"az {tokens[1]} commands are not permitted")
    for t in tokens:
        if t in FORBIDDEN_VERBS:
            out.append(f"verb '{t}' is forbidden (no delete or purge)")
        if any(s in t for s in FORBIDDEN_SUBSTRINGS):
            out.append("Fabric / OneDrive resources must never be touched")
    return out


def enforce(policy: Policy, target: dict, commands: list) -> None:
    problems = policy.target_violations(target)
    for c in commands:
        problems += command_violations(c)
    if problems:
        raise SafetyViolation("; ".join(dict.fromkeys(problems)))


def interactive_approver(exp) -> bool:
    """Per-experiment approval. There is deliberately no flag that skips it for live runs."""
    print(f"\nAPPROVE {exp['id']} ({exp['kind']}) on '{exp['target']['name']}'?")
    print(f"  action: {exp['action']}; blast radius: {', '.join(exp['blastRadius']) or 'n/a'}")
    print(f"  abort if: {exp['abortConditions']}")
    print(f"  rollback: {exp['rollbackDescription']}")
    return input("Type 'yes' to execute: ").strip().lower() == "yes"
