# Approved Foundry execution

The user approved restart, GlobalStandard inference outside Sweden Central,
private Foundry deployment/testing and final retail pause on2026-11-28.
This supersedes the regional Standard pricing gate in the original proposal;
it does not permit policy exceptions, secrets, Graph grants or DR/fault actions.

Selected model: **GPT-5.1 `2025-11-13`, GlobalStandard, capacity10 (10,000TPM)**,
`NoAutoUpgrade`. Sweden Central subscription quota readback:0used/1000available
1,000TPM units. No quota reservation is inferred.

Published USD rates per million billed tokens: input$1.25, cached input$0.125,
output$10. Retail meter IDs respectively
`<GUID>`,
`<GUID>`,
`<GUID>`.
The [Retail Prices API](https://prices.azure.com/api/retail/prices) returned
these Sweden Central Global meters, effective2025-11-01, checked2026-11-28.
Keep usage test-sized; billed reasoning and growing conversations count.
No separate user budget cap was specified. Pricing does not establish
Copilot harness session charges or private runtime readiness.

The custom role is defined within the workload RG's assignable scope and
**planned only at the support project** for the existing BFF identity:
actions`[]`; dataActions:

```json
[
  "Microsoft.CognitiveServices/accounts/AIServices/agents/read",
  "Microsoft.CognitiveServices/accounts/AIServices/endpoints/interact/action",
  "Microsoft.CognitiveServices/accounts/AIServices/responses/read",
  "Microsoft.CognitiveServices/accounts/AIServices/responses/write",
  "Microsoft.CognitiveServices/accounts/AIServices/responses/delete"
]
```

These operation names are advertised by the CognitiveServices ARM operations
catalog. They omit listkeys, connection secrets, agent write/delete, files,
impersonation and arbitrary cognitive data-actions. Consumer alone does not
cover the existing adapter's agent-definition read. Exact conversation lifecycle
authorization still requires the actual private authorized probe; do not claim
the candidate works before those tests or broaden permissions silently.

Its UUIDv5 identifier is deterministic from the workload RG ID and role name.
This makes its GUID available before apply for a deployment-role ABAC
allowlist, without permitting arbitrary role grants. For Terraform it is
`<GUID>`. The definition exists; its project
assignment does not, because project creation was not reached.

## Execution evidence: partial, agent testing blocked

The authorized run on2026-11-28 restarted MySQL and PostgreSQL to Ready,
AKS to Running, payment/profile/History, then fulfillment and the storefront.
Private calls authenticated with the temporarily attached existing BFF UAMI
returned actual SQL/catalog-backed orders `/ready`200 and MySQL-backed History
`/ready`200. Front Door `/healthz`200 passed after warmup. No customer JWT,
checkout, queue replay, database-admin/Graph grant or authentication-code change
was used. Those are retail dependency probes, **not Foundry test results**.

The azure-validate workflow completed against the Terraform recipe, with
init/fmt/validate/state/refreshed scoped plan and25 offline mock-plan cases.
Saved plan SHA256
`0824f06bdfbd5b34b702d91418b66a8adde3acd7f80caa486930d5b61dc57854`
contained21 create-only changes, all inside `module.foundry_infrastructure`;
no serving resource update, deletion or replacement.

Applying that exact plan failed partway through:

| Evidence | Actual result |
| --- | --- |
| Account and model | AIServices/S0 account Succeeded; public Disabled, local auth disabled, outbound restricted, agent subnet injection and projects enabled. GPT-5.1 exact version/GlobalStandard/capacity10 deployed. No inference call performed |
| Retained state | Ten instances: account/model, dedicated subnet/NSG/association, three DNS zones, unassigned runtime role definition, account diagnostic profile |
| Private ingress/project | No Foundry PE, VNet DNS links or project created; zero account PEs and zero projects confirmed through ARM |
| Saved Copilot agent | Not published; existing `agents/azure.yaml` retained. No harness substitution or public bypass |
| Runtime/model/tools/trace/negative tests | Not run; narrower conversation permissions and private-harness behavior remain unverified. Existing private support guards stay enabled |

The initial DNS post-create read failed403 for
`Microsoft.Network/privateDnsZones/SOA/read` at each new zone's `SOA/@`.
The initial account diagnostic create failed linked authorization for
`Microsoft.OperationalInsights/workspaces/sharedKeys/action` on the existing
MCAPS workspace. **The runner received no shared-key/secret permission.**
After checking for policy DINE profiles, the authorized operator created the
exact `setByPolicy-MCAPSGovernance` account profile, verified enabled
allLogs/AllMetrics and the unchanged governance workspace, then imported it.
Project diagnostics remain pending because there is no project.

Separately approved recovery added only DNS read actions to the temporary
workload-RG deployment role (SOA/read, then child `*/read`); its role-ID ABAC
allowlist remained unchanged. All three existing zones returned200 to the
same runner's Azure CLI with matching IDs/tags/default SOA. Failed post-create
reads had tainted their Terraform instances: the operator approved untaint of
only those verified instances. This changed state metadata, **not DNS**.
Fresh state-based planning still returned AzureRM4.81 SOA403, including after
using the same MI through a fresh CLI credential. Replacement plans were
rejected; no original-plan retry, refresh bypass or non-Foundry apply occurred.
The underlying SDK-versus-CLI authorization discrepancy is unresolved; this is
**not a proven provider bug or completed private deployment**.

Pinned tooling installed on the runner: azd1.39.1 (official Linux artifact
SHA256 `39384154afaff12c8615675310d3cb477d8f22933f086c0831da6c1fe2779acf`),
`microsoft.foundry`1.0.0-beta.2,
`azure.ai.agents`1.0.0-beta.16 and `azure.ai.projects`1.0.0-beta.11.
Foundry extension dependency installs added connections1.0.1 and
inspector/toolboxes/routines/skills1.0.0. No Python package installation,
agent publication, source/container build or serving-image change occurred.

## Re-pause and continuation boundary

The time-boxed recovery stopped rather than widening to broad roles or
weakening networking. Temporary workload deployment and exact tfstate-container
grants and both temporary author/deployer definitions were removed. The author
definition was never assigned. The BFF UAMI attachment was removed, original
runner system identity preserved, and zero runner role assignments verified in
both subscriptions. Runner debug output and MI token caches were cleaned.
Final ARM readbacks completed by2026-11-28T16:33:47Z:
web/History/Functions and payment/profile Stopped; MySQL/PostgreSQL Stopped;
AKS Stopped, configured node count1 and managed VMSS allocated capacity0;
runner Deallocated with its original system identity. App images/always-on/
worker configuration, ACA min1/max2/images/identities and database/node SKUs
were compared and preserved. SQL S0/10DTU remains Online, unchanged.

Retain the partial Foundry resources and existing data; do not toggle the
provisioning flag off as a pause. The runner's existing Terraform inputs retain
`provision_foundry_infrastructure=true`, `preparation_accepted=true`,
GlobalStandard10, with `support_enabled=false`. Repository defaults remain
disabled; `prevent_destroy` protects the account. Resume only after resolving
the exact DNS read authorization, reviewing a fresh create-only Foundry plan,
then creating/verifying/importing the project governance profile through the
same approved operator path. Never grant workspace sharedKeys to the runner.
Successful agent publication, private model/tool runs, negative tests and
tracing are still prerequisites to any customer support activation.

The complete network estimate remains approximately$8.80/month before
queries/bytes/logs, but **the new PE was not created**. The retained three DNS
zones have the proposal's approximately$1.50/month zone baseline before
queries; no Copilot agent/session or test-token usage was started. Existing
always-billable retail infrastructure and database auto-restart behavior still
apply; see [the pause/restart runbook](terraform-pause-restart.md).

The user's Firefox storefront URL is
https://nsretailb8fa09-edge-evh8drb4f7ard9c5.b02.azurefd.net.
It becomes available only after the dependency-ordered restart; there is
currently **no Foundry support chat to test**. Do not present an unavailable
paused storefront or an undeployed agent as a successful Firefox check.
