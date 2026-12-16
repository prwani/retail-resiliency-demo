# Agentic resiliency assessment (Azure-native)

Read-only, multi-agent assessment of the retail workload and hub. Design: [docs/agentic-assessment/design.md](../../docs/agentic-assessment/design.md).

## Run (no Azure needed)

```
cd agents/resiliency-assessment
python -m resiliency_assessment --offline          # sanitized fixture + deterministic narrator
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

## Areas and stages

Discovery → six analysis agents (compute, data, network-edge, identity-secrets, backup-dr, observability) → dependency
graph and blast radius → synthesizer (priority = severity × tier weight × blast radius). Chaos injection is a later phase.
