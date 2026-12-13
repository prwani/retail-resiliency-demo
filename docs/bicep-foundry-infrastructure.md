# Bicep Foundry infrastructure

Bicep mirror of the Terraform contract in [`foundry-infrastructure-plan.md`](foundry-infrastructure-plan.md). Terraform remains authoritative.

## Flag semantics

- `provision_foundry_infrastructure` (default `false`) and `foundry_infrastructure.preparation_accepted` (default `false`) must both be `true`.
- Private `network_mode` and Sweden Central only. Gates fail the deployment otherwise.
- Default model SKU is `GlobalStandard` (inference may run outside Sweden Central; user-approved). Gates also require a consumption model SKU (`Standard`, `DataZoneStandard`, `GlobalStandard`) and capacity 1-10.
- `support_enabled` and the existing `foundry` agent-mapping object are unchanged; outputs are expected configuration only and are not wired into web settings.

```bicep
param provision_foundry_infrastructure = true
param foundry_infrastructure = { preparation_accepted: true, model_sku: 'Standard', model_capacity: 10 }
```

## Resources (`infra-bicep/modules/foundry.bicep`)

- AIServices account: local auth disabled, public access disabled, outbound restricted, agent network injection into a delegated `foundry-agent` subnet with its own NSG.
- Private endpoint plus three private DNS zones (`services.ai`, `openai`, `cognitiveservices`) linked to the workload VNet.
- Project `retail-support`, deployment `retail-support-gpt51` (gpt-5.1 `2025-11-13`, `GlobalStandard` capacity 10, `NoAutoUpgrade`).
- RBAC: custom role `<prefix>-support-runtime` (RG assignable scope, no control-plane actions; dataActions agents/read, endpoints/interact/action, responses/read|write|delete) assigned to the web identity at project scope only; Cognitive Services OpenAI User (account scope) for the project identity.
- Policy-managed diagnostic settings `setByPolicy-MCAPSGovernance` to the governance workspace. No exemptions or exclusion tags.

## Deviations from Terraform

1. Agent subnet is `10.40.12.32/27`; Terraform's `10.40.12.0/27` is already the runner subnet in the Bicep VNet.
2. No runner-VNet DNS links; the Bicep runner shares the workload VNet.
3. No `prevent_destroy`/`replace_triggered_by` equivalent; turning the flag off removes the resources (it is not a pause).
4. No mock-plan tests; validation is `az bicep build`/`lint` and `az deployment sub validate`.

## Before applying

- Check GPT-5.1 quota in the target subscription.
- `az deployment sub what-if` returns InternalServerError for this deployment even on unmodified main; `validate` succeeds with the flag off and on.

## Executed 2026-11-28 (subscription `<WORKLOAD_SUBSCRIPTION_ID>`)

Deployed with `infra-bicep/foundry-targeted.bicep` at resource-group scope (`az deployment group what-if` showed only Foundry creates; no existing resource changed; subscription-scope what-if is unusable). Quota: `OpenAI.GlobalStandard.gpt-5.1` 0/1000 before deploy.

Verified from the in-VNet runner with temporary access (removed afterwards; runner deallocated):

- Private DNS resolves all three Foundry hostnames to `10.40.10.17-19`; the same call from a public workstation with a valid token returns 403 "Public access is disabled".
- Saved prompt agent `northstar-support:1` (Copilot harness, toolset disabled, three function tools) created and its endpoint routed to version 1. Creation needs the `MicrosoftCopilot=V1Preview` feature header.
- With only the narrow role, the web identity read the agent, created a conversation, ran a response that emitted `get_my_order_history`, called the real History API with its own token, completed the turn (~6.7k tokens) and deleted the conversation.
- Negatives: no token 401; agent version write 403; direct model responses 403. Observation: a management-plane (ARM) audience token was accepted for conversation create; authorization still came from the role.
- **Permission gap:** the project-level `/openai/v1/conversations` and `/responses` routes require `agents/write` and are denied to the narrow role. Only the agent endpoint route (`/agents/<name>/endpoint/protocols/openai`, used by the BFF adapter) works with the narrow role.
- Account and project diagnostics `setByPolicy-MCAPSGovernance` exist; the governance workspace received Audit records.
- Not verified: BFF-to-Foundry integration (support stays disabled), App Insights agent tracing (no private ingestion path), customer isolation, harness egress.