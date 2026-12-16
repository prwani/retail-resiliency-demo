# Chaos and DR drill agents (Azure-native)

Hypothesis-driven fault experiments and DR drills for the retail workload. They consume the report from the
[resiliency assessment](../resiliency-assessment/README.md). Design: [docs/chaos-drill/design.md](../../docs/chaos-drill/design.md).
Runbook: [docs/chaos-drill/runbook.md](../../docs/chaos-drill/runbook.md).

**Safe by default.** Nothing runs against Azure unless you pass `--execute` and type `yes` for every experiment.

## Try it offline (no Azure)

```
cd agents/chaos-drill
python -m chaos_drill run --simulate      # sanitized fixtures, virtual clock, writes reports/
python -m chaos_drill plan --kind drill   # plan only (needs --report/--config, or add --simulate)
python -m unittest discover -s tests -t .
```

Standard library only; no packages to install. Reports go to `reports/` (git-ignored; GUIDs masked).

## Commands

| Command | Effect |
|---|---|
| `plan` | List experiments with hypothesis, steady state, blast radius, abort conditions, rollback. Never executes. |
| `run` | Dry run by default (prints exact `az` commands). `--simulate` runs the offline world. `--execute` runs live with per-experiment approval. |

Options: `--kind chaos|drill|all`, `--only CHX-001,DRL-002`, `--report`, `--config`, `--out`.

## Configuration (git-ignored `chaos-drill.config.json`)

Copy `fixtures/config-sample.json`. Set `subscription` (or env `CHAOS_DRILL_SUBSCRIPTION`), `allowedResourceGroups`,
`storefrontUrls` (or env `STOREFRONT_URL`), `targets` (name, type, resourceGroup, params), optional `explicitAllow`
(hub or prod-like names you deliberately allow) and `rpoCommand` (a read-only `az` command returning replication lag
seconds). Never commit this file.

## Safety guarantees

- Dry run by default; `--execute` plus an interactive `yes` per experiment, with no bypass flag.
- Resource-group allow-list is required; hub and prod-like names are excluded unless in `explicitAllow`.
- Only catalogued actions can run. Delete, purge, remove, policy, RBAC, lock and Fabric/OneDrive commands are refused.
- Planned failovers only (never `--allow-data-loss`). Irreversible steps (replica promote, ASR test failover) are
  manual runbook steps the agent does not execute.
- Abort conditions stop an experiment; rollback always runs afterwards and its result is reported.
- Authentication is the signed-in `az` identity (Entra ID); no keys or secrets are read or stored.

## DR-readiness gate

Assessment-first: `--report` must be fresh (or use `--assess`). Each experiment's recovery prerequisites are checked read-only; missing or unverifiable means BLOCKED, never executed (no override). Partial DR runs only what passes; no DR stops the run (exit code 2). Offline facts: `--facts fixtures/facts-{complete,partial,none}.json`. See docs/chaos-drill/design.md.

