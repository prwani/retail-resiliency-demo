# Agentic resiliency assessment: design

## Goal

Produce a prioritized, evidence-backed resiliency report for the retail workload and hub, comparing the live (or
fixture) estate with the recovery targets in [docs/dr/dr-plan.md](../dr/dr-plan.md). This phase is strictly read-only.
Fault injection (Azure Chaos Studio, see `docs/zonal-resiliency/chaos`) is a later phase that will consume this report's
ranked hypotheses.

## Division of labour

Per-resource configuration and best-practice checks (zone redundancy, SKU and replication settings, backup enabled,
diagnostic settings, health probes) are already covered by azqr and the Well-Architected Reliability Assessment (WARA:
APRL recommendations through the collector and analyzer). The agent does not duplicate them. It invokes azqr (JSON
output) and ingests WARA collector or analyzer output as inputs, and cites their findings as evidence.

The agent owns only what those tools cannot do:

- the workload and dependency graph with blast radius per finding;
- cross-resource and cross-region failure-path reasoning (journeys, missing or single-region hops, peering state);
- RTO and RPO verification against the DR plan (does each documented standby exist; which rows need a drill);
- prioritization and synthesis across tool findings, with corroboration when both tools agree;
- gap detection (tool not supplied, plan rows no tool can verify) and later drill planning.

## Pipeline

```mermaid
graph LR
  D[Discovery agent] --> G[Dependency graph + blast radius]
  Z[azqr JSON] --> I[Ingest + merge]
  W[WARA JSON / XLSX] --> I
  D --> P[Failure-path analysis]
  D --> V[DR plan verification]
  G --> S[Synthesizer]
  I --> S
  P --> S
  V --> S
  S --> R[JSON + Markdown report]
```

1. **Discovery.** Azure Resource Graph through the Azure CLI, limited to an allow-list of read verbs, for the workload
   resource groups and the hub resource group (separate subscription). Offline mode loads a sanitized fixture.
2. **Tool ingestion.** azqr is run as an official release binary (`azqr scan`, read-only, Entra auth) or its output file
   is supplied; WARA output is supplied by path. Adapters match fields case-insensitively. Rows become findings with
   their source and citations; findings from both tools on the same resource and topic are merged.
3. **Failure-path analysis.** Journeys (browse, order, cart, profile, fulfillment) are lists of resource types. A
   journey is flagged when a hop is missing, has no secondary-region twin, or is pinned to a single zone, and when the
   hub/spoke peering is not connected.
4. **DR plan verification.** The tier table in the DR plan is parsed; each standby is checked structurally against the
   inventory. Rows that cannot be verified statically are reported as drill candidates for the later drill phase.
5. **Dependency graph.** Topology plus private-endpoint links give blast radius, single points of failure and the
   impact of losing a zone.
6. **Synthesizer.** Priority = severity x tier weight (from the DR plan) x blast-radius factor, increased when two
   sources corroborate. A model may write narratives and the summary; it cannot change severity, evidence or ranking.
## Principles

- Read-only: no mutating `az` verb is executable; the guard is unit tested.
- Entra ID only for the model endpoint; no keys; endpoint and deployment come from environment variables.
- Deterministic first, model second: reports are reproducible and tests run without Azure.
- Reports with real IDs are local and git-ignored; GUIDs are masked by default; only sanitized fixtures are committed.
- Tool outputs with real IDs stay local (	ool-output/, git-ignored); fixtures are sanitized samples. Tools are used only from official releases or approved feeds and never vendored.

## Later phases

Hypothesis generation from the ranked findings, safe experiment design against Azure Chaos Studio, execution with
approval gates, and a learning loop that feeds results back into the rules.

