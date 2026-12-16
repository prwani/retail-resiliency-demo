# Agentic resiliency assessment: design

## Goal

Produce a prioritized, evidence-backed resiliency report for the retail workload and hub, comparing the live (or
fixture) estate with the recovery targets in [docs/dr/dr-plan.md](../dr/dr-plan.md). This phase is strictly read-only.
Fault injection (Azure Chaos Studio, see `docs/zonal-resiliency/chaos`) is a later phase that will consume this report's
ranked hypotheses.

## Pipeline

```mermaid
graph LR
  D[Discovery agent] --> A1[Compute]
  D --> A2[Data]
  D --> A3[Network / edge]
  D --> A4[Identity / secrets]
  D --> A5[Backup / DR]
  D --> A6[Observability]
  A1 & A2 & A3 & A4 & A5 & A6 --> G[Dependency graph + blast radius]
  G --> S[Synthesizer]
  S --> R[JSON + Markdown report]
```

1. **Discovery.** Azure Resource Graph through the Azure CLI, limited to an allow-list of read verbs, for the workload
   resource groups and the hub resource group (separate subscription). An offline mode loads a sanitized fixture.
2. **Analysis agents.** One per tier area. Each applies deterministic rules to the inventory and emits findings with
   evidence, recovery-target impact, zone versus cross-region scope, and remediation. A model may add a narrative per
   finding; it cannot change severity or evidence, and a model failure falls back to the template narrator.
3. **Dependency graph.** Edges come from a topology table (front door to web, web to orders API and data, and so on)
   plus private-endpoint links in the inventory. It yields per-finding blast radius, single points of failure (many
   dependents, no secondary-region twin) and the impact of losing a zone.
4. **Synthesizer.** Priority = severity weight x tier weight (tier 1 highest, from the DR plan) x blast-radius factor.
   It renders a report with an executive summary, recovery-target gaps by tier, prioritized findings, SPOFs and zone impact.

## Principles

- Read-only: no mutating `az` verb is executable; the guard is unit tested.
- Entra ID only for the model endpoint; no keys; endpoint and deployment come from environment variables.
- Deterministic first, model second: reports are reproducible and tests run without Azure.
- Reports with real IDs are local and git-ignored; GUIDs are masked by default; only sanitized fixtures are committed.
- Policy awareness: findings that reflect policy deviations (public access, key auth) are labelled as non-resiliency.

## Later phases

Hypothesis generation from the ranked findings, safe experiment design against Azure Chaos Studio, execution with
approval gates, and a learning loop that feeds results back into the rules.
