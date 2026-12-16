# Chaos and DR drill agents: design

## Goal

Turn the assessment's ranked findings into experiments that prove (or refute) the DR plan's targets in
[docs/dr/dr-plan.md](../dr/dr-plan.md): measured RTO and RPO versus tier targets (tier 1: RTO <= 15 min), and
steady-state availability of the storefront under fault.

## Flow

```mermaid
graph LR
  A[Assessment report] --> P[Planner]
  C[Target catalog + allow-list] --> P
  P --> E[Experiments / drills]
  E --> S{Safety gate}
  S -->|blocked| X[Reported, never run]
  S -->|dry run| D[Plan with exact commands]
  S -->|--execute + approval| R[Engine]
  R --> SS[Steady-state probe] --> I[Inject] --> O[Observe + abort checks] --> RB[Rollback] --> M[Measure recovery]
  M --> REP[JSON + Markdown report]
```

1. **Planner.** For each configured target whose resource type has a catalogued action and that an assessment finding
   references (by name or resource type), it creates an experiment: hypothesis, steady-state definition, blast radius
   (from the assessment graph), abort conditions, rollback, tier and RTO target. Experiments are ordered by finding priority.
2. **Chaos agent** (kind `chaos`): availability under fault. Stop the primary web app, disable the primary Front Door
   origin, or start a pre-built Azure Chaos Studio experiment. Hypothesis holds when probe success stays above the
   threshold. Abort after N consecutive probe failures.
3. **DR drill agent** (kind `drill`): recovery time. Planned SQL failover-group failover, Cosmos DB failover-priority
   swap, SQL point-in-time restore to a new copy; manual runbook entries for PostgreSQL replica promote and Site Recovery
   test failover. The measured RTO is the time from injection to three consecutive healthy probes, compared with the
   tier target; replication lag before injection is the RPO evidence when `rpoCommand` is configured.
4. **Engine.** Steady state must hold before injection. Rollback runs in a `finally` path and is always reported.
5. **Simulation.** A virtual clock and a scripted world (`fixtures/simulation.json`) replay outcomes so the full
   pipeline, including aborts and rollbacks, is tested without Azure.

## Safety model

Deny-by-default, enforced in code and unit tested: allow-listed resource groups; hub and prod-like resources excluded
unless named in `explicitAllow`; only catalogued actions; forbidden verbs and groups (delete, purge, remove, policy,
role, lock, Fabric/OneDrive) refused even if configured; per-experiment interactive approval; no data deletion (the
restore drill leaves a copy that the user removes manually); policy compliance preserved because no policy, RBAC or
network-exposure change is possible; Entra authentication through the `az` CLI only.

## Not covered

Application-level fault injection inside AKS (use a Chaos Studio experiment prepared in advance), failback after
irreversible promotions, and Fabric DR (excluded by design).

## Assessment-first and DR-readiness gate

The agents never inject anything on the strength of a plan alone. Order of operations:

1. **Assessment first.** A fresh assessment report is mandatory (default: younger than 24 hours, `--max-report-age-hours`), or run it inline with `--assess <assessment config>`. Only simulation uses fixtures.
2. **Live, read-only readiness checks per experiment** (`az ... show/list` and GET-only `az rest`). Each action has rules for the recovery path it depends on:
   - web-app-stop / frontdoor-origin-disable: Front Door origin group has at least two enabled origins.
   - sql-failover-group-planned: a failover group exists.
   - cosmos-failover-priority: at least two regions.
   - postgres-replica-promote: a read replica exists.
   - asr-test-failover: the vault has protected items.
   - chaos-studio-experiment / sql-point-in-time-restore: the experiment or database exists.
3. **Fail closed.** A failed or unverifiable check marks the experiment BLOCKED with the missing capability and its remediation. The engine refuses blocked experiments, and experiments with no verdict, even with `--execute`; there is no override.
4. **Partial DR.** Only experiments whose checks pass run. The report has a DR readiness section (complete / partial / none).
5. **No DR.** When nothing is runnable the run stops, exits with code 2 and the report states what to build first.

