# Private Foundry support infrastructure: review proposal

**Historical review proposal; superseded by the approved Global execution in
[foundry-execution.md](foundry-execution.md).** Terraform remains authoritative.
The later authorized apply is partially complete, not an operational agent:
account/model exist, private endpoint/project/agent remain uncreated.
The original proposal below records the earlier regional/broad-role alternatives,
not the selected deployment contract. This stage changes neither `retail/auth.py`
nor storefront configuration, images, scaling, identity attachments or data.

## Design and resource boundary

Extend the existing Sweden Central retail VNet using the
[Basic BYOVNet template](https://github.com/microsoft-foundry/foundry-samples/tree/main/infrastructure/infrastructure-setup-bicep/11-private-network-basic-vnet)
as architectural prior art, not copied deployment code. Current
[networking options](https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/networking-options)
include Basic BYOVNet with **platform-managed agent state**. Customer-owned
Storage/Cosmos/Search are a different Standard setup and are not silently
provisioned or borrowed from the retail workload.

| Proposed addition | Configuration |
| --- | --- |
| Foundry account | `nsretailb8fa09-foundry`, AIServices/S0, Sweden Central, system identity, projects enabled |
| Agent subnet/NSG | Dedicated `foundry-agent`, `10.40.12.0/27`, delegated to `Microsoft.App/environments`; deny Internet inbound/outbound, explicit TCP443 Entra service-tag exception |
| Account network | Injection supplied at creation, public access disabled, local/key auth disabled, ACL default Deny/bypass None, restricted outbound access |
| Private ingress | One `account` PE in the existing endpoints subnet; three new zones: `privatelink.services.ai.azure.com`, `privatelink.openai.azure.com`, `privatelink.cognitiveservices.azure.com` |
| DNS clients | Link each zone to the retail VNet and existing runner VNet, without starting the runner or changing peering |
| Project | `retail-support`, system identity; Basic platform-managed host, no explicit duplicate capability host |
| Model candidate | `retail-support-gpt51`, GPT-5.1 `2025-11-13`, regional `Standard`, capacity10 (10,000 TPM), `NoAutoUpgrade` |
| BFF access proposal | Existing web UAMI gets project-scoped **Foundry User**; no parent-account, subscription or tenant role |
| Project inference | Project system identity gets account-scoped **Cognitive Services OpenAI User** |
| Governance diagnostics | Account and project `setByPolicy-MCAPSGovernance`: allLogs/AllMetrics to the existing MCAPS governance workspace, not a substituted retail destination |

The enabled proposal contains20 resource instances when the runner VNet is
supplied (17 without runner DNS links). It contains no new VM, agent container,
ACR, public IP, key, connection secret or agent-state datastore. Native
AzureRM4.81.0 supports the account `network_injection` and modern
`azurerm_cognitive_account_project`; no AzAPI provider or dependency upgrade
was needed. The provider minimum is now4.81; the existing lock versions remain.

The fixed subnet is additive to the current retail address plan. Before apply,
verify current allocation/peering overlap, subnet exclusivity, same-region
placement, DNS ownership and provider registration. Do not reuse another
Foundry account's subnet or overwrite an existing zone. Account destruction is
blocked by `prevent_destroy`; toggling the flag off after provisioning is not a
pause operation. Network injection changes need a separately reviewed migration.

## Agent, tools and activation stay separate

`provision_foundry_infrastructure=false` and the design acceptance field both
default false. Existing `support_enabled=false`, the private Terraform guard,
and the BFF `private_harness_unverified` guard remain unchanged. New outputs are
explicitly **expected configuration**, with agent publication/support/private
harness verification false; they are not wired into web environment settings.

Preserve the saved prompt agent's `microsoft_copilot_preview` harness in
`agents/azure.yaml`. Publication of an exact agent version is a later stage.
Only the BFF executes `get_my_order_status`, `get_my_profile_summary` and
`get_my_order_history`, using existing managed identities/private retail APIs
and server-bound customer ownership. Foundry gets no API caller, database,
Graph or arbitrary-URL permission. Built-in shell/files/web/subagents remain
disabled in the saved definition. No customer token reaches Foundry.

The observed **Foundry User** role GUID is
`<GUID>` (previously Azure AI User). Its data-action
grant is broad, and its definition includes connection-secret actions. Project
scope avoids an account-wide grant, but this is **not a verified minimal custom
role**. Review a supported narrower role/action set against the existing
definition-read, conversation-create/delete and response-invocation operations
before approving access. No connections/secrets are created by this proposal.
RBAC provisioning uses known principal IDs without directory lookup/Graph grants.

The proposed NSG and outbound restriction are intentionally restrictive, not
proof of working harness isolation. Verify the selected API's effective
customer-VNet injection, required platform/identity paths, private DNS/TLS and
Copilot-specific ingress/egress at the later approved deployment. If unsupported
or blocked, report failure and redesign; never enable public access, a trusted
service bypass or a different harness as an automatic fallback.

## Scoped policy and quota evidence

Management-plane review on **2026-11-28**, limited to the existing Terraform
subscription/RG and Sweden Central catalog/quota, inspected actual inherited
assignments through ARM `policyAssignments?$filter=atScope()`, initiative
members, assignment bindings and definition defaults. A CLI RG assignment list
returned empty and was not accepted as evidence of no governance.

| Effective control | Reviewed behavior and design response |
| --- | --- |
| MCAPSGovDenyPolicies | `AzureOpenAI_ProvisionedCapacity_Deny` denies `ProvisionedManaged`; this module excludes all provisioned/batch SKUs |
| MCAPSGovDeployPolicies | Local-auth Modify explicitly sets `disableLocalAuth=true`; account/project diagnostics DeployIfNotExists require allLogs/AllMetrics in the governance workspace |
| Azure_Security_Baseline | Network/private-link/local-auth Audit; diagnostic AuditIfNotExists; CognitiveServices CMK effect Disabled and AIServices in the excluded-kinds list |
| Classic creation deny | The “Block Azure RM Resource Creation” definition targets ring-tagged **Classic** types, not these modern ARM resources |

No policy exemption, `SecurityControl=Ignore` tag, governance-role change,
diagnostic deletion or destination substitution is included. The verified
existing destination is
`/subscriptions/<HUB_SUBSCRIPTION_ID>/resourceGroups/McapsGovernance/providers/Microsoft.OperationalInsights/workspaces/mcaps421398b044e8ee98babc-la`,
PerGB2018/30-day retention. If policy remediation creates either exact diagnostic
profile before Terraform reaches it, verify the complete profile and import that
resource before proceeding; do not overwrite a concurrent governance change.

Regional catalog lists GPT-5.1 `2025-11-13` with Standard capability. Observed
`OpenAI.Standard.gpt-5.1` quota was used0/limit670 **1,000-TPM units**; the
proposal requests10. This is neither a reservation nor successful model/harness
deployment. Refresh quota and check exact model entitlement/capacity before apply.
No model request, token use or quota increase has occurred.

## Incremental cost: not a fixed-price promise

USD retail observations, 730-hour month, no tax/contract discount, checked
2026-11-28 against the
[Azure Retail Prices API](https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices).

| Item | Estimate or unresolved charge |
| --- | --- |
| One ordinary Private Link endpoint | $0.01/hour reference meter: $7.30/month; confirm Sweden Central/account offer at approval |
| Three private DNS zones | Up to $1.50/month at the first25-zone $0.50 rate; queries $0.40/million, subscription tiers may reduce zone charge |
| Network subtotal | Approximately **$8.80/month**, plus processed bytes (reference first-tier $0.01/GB) and queries |
| Selected regional Standard model | Regional catalog/quota confirmed, but this meter was **not returned** by the scoped public pricing query; price **TBD before apply**, not assumed equal to Global/Data Zone |
| Priced EU DataZoneStandard alternative | GPT-5.1 input $1.375/output $11 per million billed tokens; 1,000 turns at2,000input/1,000output tokens each cost $13.75; about **$22.55/month** including the network subtotal, before other charges |
| Priced GlobalStandard alternative | $1.25/input and $10/output per million; same scenario $12.50 tokens, but global inference residency needs explicit approval |
| Monitoring | Governance ingestion/retention and any later private runtime tracing path are variable, not free or waived |
| Copilot preview harness | No separately quantified sandbox/session charge established; **TBD**, do not assume ordinary prompt-agent pricing proves this harness free |

Data Zone pricing is an alternative, **not the selected regional Standard
rate**. All billed reasoning tokens, growing conversations, function outputs
and retries must be included in usage budgets; a timeout/TPM quota is not a
dollar cap. Basic managed state is not customer-owned backup/DR evidence.
No dedicated App Insights/AMPLS or public telemetry bypass is added here.
Existing BFF telemetry stays unchanged; agent end-to-end tracing over a reviewed
private ingestion path remains an activation gate. Optional Standard BYO-state
or AMPLS changes require a revised resource/cost approval.

## Validation and next authorization

Executed with Terraform1.16.4 and locked AzureRM4.81.0: `terraform fmt`,
backend-disabled initialization into ignored `.local` data using the existing
provider cache, root `terraform validate`, and **25 passing native mock-plan
tests** (8 Foundry cases, one root integration case and16 existing network/release
guards). Plan assertions
cover default zero resources, private configuration, dedicated subnet/PE/DNS,
exact model/quota, IAM/diagnostic targets and rejection of public/unaccepted/
other-region/provisioned/excess/fractional inputs.

These are offline provider-mocked `command=plan` executions, **not a refreshed
live-state plan, ARM policy validation, an apply or data-plane readiness**.
No test runs `apply`. The private state backend and stopped runner were not
contacted/started; no role escalation was used to overcome the earlier
AzureRM config-read403 limitation. Current deployment scope is not marked
Validated by reusing an earlier release's proof.

Before any apply, the user must explicitly approve: Basic platform-managed
state/preview tradeoffs; regional versus EU/global inference and exact
model/version/units with a verified price/budget; project-role permissions;
governance allLogs handling of minimized synthetic data; and any necessary
runner resumption/private tracing costs. Then obtain a fresh full state-based
plan under the existing approved private workflow, check policy/profile
ownership and unchanged paused-resource settings, and approve that exact plan.
Agent publication, harness-specific private/negative probes, customer isolation,
deletion/retention and eventual support activation are separate gates.
Bicep mirrors the merged Terraform contract before its own approved apply.

Sources: [networking options](https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/networking-options),
[private networking prerequisites](https://learn.microsoft.com/en-us/azure/foundry/agents/how-to/virtual-networks),
[Copilot harness restrictions](https://learn.microsoft.com/en-us/azure/foundry/agents/how-to/use-tools-skills-copilot-harness),
[AzureRM account schema](https://registry.terraform.io/providers/hashicorp/azurerm/4.81.0/docs/resources/cognitive_account),
[modern project schema](https://registry.terraform.io/providers/hashicorp/azurerm/4.81.0/docs/resources/cognitive_account_project),
[Private Link pricing](https://azure.microsoft.com/en-us/pricing/details/private-link/),
[DNS pricing](https://azure.microsoft.com/en-us/pricing/details/dns/).
