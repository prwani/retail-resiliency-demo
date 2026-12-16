# Agentic resiliency assessment (Azure-native)

Read-only, multi-agent assessment of the retail workload and hub. Design: [docs/agentic-assessment/design.md](../../docs/agentic-assessment/design.md).

## Run (no Azure needed)

```
cd agents/resiliency-assessment
python -m resiliency_assessment --offline          # sanitized inventory, azqr, WARA and plan fixtures
python -m unittest discover -s tests -t .
```

Reports are written to `reports/` (git-ignored): `assessment.json` and `assessment.md`. GUIDs are masked by default
(`--no-redact` keeps them; use only locally).

## Run against Azure (read-only)

1. Sign in with the Azure CLI (`az login`; Reader on the subscriptions is enough; the `resource-graph` extension is needed).
2. Create a git-ignored `assessment.config.json`:

```json
{
  "workload": {"subscription": "<WORKLOAD_SUBSCRIPTION_ID>", "resourceGroups": ["<prefix>-private-rg"]},
  "hub": {"subscription": "<HUB_SUBSCRIPTION_ID>", "resourceGroups": ["<hub-prefix>-hub-rg"]},
  "primaryRegion": "swedencentral", "secondaryRegion": "norwayeast"
}
```
3. `python -m resiliency_assessment --config assessment.config.json`

Discovery only runs `az graph query` and `az ... show|list`; any other verb raises `ReadOnlyViolation`.

## Model (optional)

Set `AZURE_OPENAI_ENDPOINT` and `AZURE_OPENAI_DEPLOYMENT` (and optionally `AZURE_OPENAI_API_VERSION`). Authentication is
Entra ID only (`DefaultAzureCredential`, needs `azure-identity` and a `Cognitive Services OpenAI User` role); API keys are
not supported. Without these variables, or with `--offline`, a deterministic narrator is used. The model only writes
narratives and the executive summary; findings, severity, evidence and ranking are rule-based.

Install the optional dependency from the approved feed: `pip install -r requirements.txt`.

## Tool integration (no duplicated checks)

Per-resource configuration and best-practice checks (zone redundancy, SKU and replication settings, backup, diagnostics,
health probes) are done by two existing tools. This agent does **not** re-implement them; it ingests their output and
cites it as evidence.

| Input | How | Notes |
|---|---|---|
| azqr | `--azqr PATH` or `AZQR_OUTPUT`; or `--run-azqr` with `--config` | Install the official release binary; the agent only runs `azqr scan ... --json` (read-only, Entra auth). |
| WARA | `--wara PATH` or `WARA_OUTPUT` | Collector JSON or analyzer `.xlsx` (needs `openpyxl`). Run the collector yourself as in [docs/wara/README.md](../../docs/wara/README.md). |

Real tool outputs contain resource IDs: keep them under `tool-output/` (git-ignored). Column and key names are matched
case-insensitively with aliases because the tools' output schemas evolve; if a field is not picked up, extend the
aliases in `resiliency_assessment/tools.py`. Missing tools produce a `GAP-*` finding instead of silent omission.

## What the agent adds

- Dependency graph and blast radius per finding.
- Journey failure paths (browse, order, cart, profile, fulfillment): missing hops, hops without a secondary-region
  twin, zone-pinned hops, hub/spoke peering state.
- DR plan verification: parses [docs/dr/dr-plan.md](../../docs/dr/dr-plan.md) and checks that each documented standby
  exists; rows that cannot be verified statically are listed as drill candidates.
- Prioritization across sources (severity × tier × blast radius, boosted when azqr and WARA agree) and gap detection.

Chaos injection and drills are a later phase.
