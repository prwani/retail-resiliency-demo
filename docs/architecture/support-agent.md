# Customer support: Foundry prompt agent with Microsoft Copilot harness

**User-selected architecture; local mock and cloud adapter implemented, not deployed.** Use a saved **Microsoft Foundry Agent Service prompt agent with the Microsoft Copilot managed harness (public preview)**, not an ACA-hosted agent or a default/ephemeral Responses agent. The selected resource kind is `prompt`; the harness discriminator is `microsoft_copilot_preview`. The unpublished template is `agents/azure.yaml`; implementation boundaries and retention are in [application contracts](../application-contracts.md).

**Preview limitation:** Microsoft explicitly provides this preview without an SLA and does not recommend it for production workloads. Keep the synthetic retail lab's support experience isolated from checkout. The zone-oriented infrastructure estimate does not turn a preview agent into a production-supported capability.

```mermaid
flowchart TB
    CUSTOMER[Customer / synthetic identity] --> BFF[App Service BFF / session and conversation owner]
    BFF -->|agent-scoped Responses + conversation| AGENT
    subgraph FOUNDRY[Foundry-managed boundary / Copilot harness preview]
        AGENT[Agent Service / saved prompt agent]
        MODEL[Reasoning + tool-calling model / GPT-5.1 candidate]
        AGENT --> MODEL
    end
    AGENT -->|function-call request, not API execution| BFF
    BFF --> GATE[BFF-owned function executor / validate and authorize]
    GATE --> ORDERS[AKS / order-status API]
    GATE --> PROFILE[ACA / profile-summary API]
    GATE --> HISTORY[App Service / history API]
    ORDERS --> SQL[Azure SQL / own orders]
    PROFILE --> PG[PostgreSQL / minimal profile]
    HISTORY --> MYSQL[MySQL / own historical orders]
    AUTH[Entra ID / customer identity != BFF app identity] -. distinct authentication boundaries .-> BFF
```

## Confirmed runtime and tool behavior

Official Microsoft Learn documentation reviewed on **2026-11-26** confirms:

- Foundry operates the prompt-agent harness and execution environment. No agent container, ACA agent replica, ACR agent image or customer-configurable sandbox CPU/memory is required. ACA still hosts the retail profile and mock-payment services.
- Select the harness when creating a **new** prompt agent; initial-preview agents cannot switch harnesses through a new version. No existing deployed agent is being converted here.
- Invoke the **agent-scoped Responses endpoint**, not the project-level Responses endpoint. Every request needs a first-class conversation; omit `store` or set it to `true`. `store:false`, `previous_response_id` and individual response deletion are unsupported; conversation-level deletion is the cleanup mechanism.
- Harness function tools are supported with **client-side execution**. The BFF receives a `function_call`, executes an authorized application function and submits `function_call_output` in the same conversation. This does **not** make an Azure Functions resource responsible for support-tool execution.
- Omit schema `strict` or set it to `false`; `strict:true` is rejected. Therefore enforce the full schema, types, allowlist, size limits and customer authorization in deterministic application code before making any retail call.
- File read/write, shell, web-fetch and subagents are **enabled by default**. The proposed retail agent must explicitly disable all five through the supported Copilot toolset configuration. No separate shell, Code Interpreter, search or remote-tool capability is selected. Instructions such as "read-only" are not sufficient security controls.
- The harness also supports skills and compatible declared tools, with region/authentication restrictions. These are capabilities, not selected dependencies. This design uses only the narrow client-executed function tools; no MCP server, Toolbox, API Management, remote OpenAPI integration or new search service is required.

## Customer and service trust boundaries

The browser never receives a Foundry credential or chooses an arbitrary conversation ID. The BFF validates the customer session, maps conversations to that subject server-side, and authenticates to Foundry using its own least-privilege app identity/project role. A managed identity authenticates the **application**, not the customer.

The BFF-owned executor binds each function request and result to the original customer/session/conversation and call ID. It permits only `get_my_order_status`, `get_my_profile_summary` and `get_my_order_history`; retail APIs independently enforce ownership. Never accept a model-supplied customer subject as authorization. No database tool, arbitrary URL fetching, refunds, payment capture or order mutation is exposed.

Only minimized synthetic order status/profile summaries cross into Foundry. No full address, payment details, bearer tokens or database connection strings belong in instructions, history, skills, logs or function outputs. Treat model arguments, customer text and retail data as untrusted. Keep FAQ text versioned in the saved instructions or a locally returned approved FAQ response; no paid search/indexed file corpus is assumed.

Stored conversation history and the conversation-scoped harness workspace are distinct from Foundry Memory, which is **not supported** by this harness preview. Define consent, retention, customer isolation and conversation deletion before enabling support. Do not promise `store:false` for privacy; it is unsupported. Workspace durability across normal sandbox idle/resume is not a retail record store or backup.

## Region, model and networking: support vs proof

| Area | Confirmed public documentation | Remaining gate |
|---|---|---|
| Harness region | The harness-specific supported-region list includes **Sweden Central** at review time. It is a narrower list than Agent Service generally. | Subscription entitlement, capacity, final project region and preview acceptance are not verified. A regional listing is not a successful deployment. |
| Model | The harness requires **reasoning and tool calling**, supported for prompt agents in the project region. BYOM is not supported. | Replace the previous GPT-4.1-mini estimate; its ordinary-agent/tool availability does not establish harness reasoning compatibility. **GPT-5.1 is a candidate**, subject to exact version/SKU/capacity, evaluation and regional price confirmation. No model is deployed or approved. |
| Private ingress | Foundry publishes private networking guidance covering inbound Private Link, Basic BYOVNet/platform-managed state and Standard BYOVNet/customer-owned state. | Prove BFF-to-agent endpoint private DNS, TLS/authentication and harness-specific invocation with the selected setup. A generic Agents/Private VNet table does not prove the full harness configuration. |
| Retail tools | Client-side function execution means the **BFF**, with existing VNet integration and service identities, calls private retail APIs. | Test actual BFF-to-API private routing and ownership checks. No harness-to-private-AKS/ACA route, callback listener or remote MCP endpoint is assumed. |
| Private state setup | Current networking guidance also offers **Basic BYOVNet with platform-managed state**, without new BYO Storage/Cosmos/Search. Standard BYOVNet supplies customer-owned state and additional resources. | The [disabled Terraform infrastructure proposal](../foundry-infrastructure-plan.md) selects Basic for review, not runtime activation. If the chosen harness/residency requirement needs Standard, revise approval/costs; never reuse catalog Cosmos as agent state implicitly. |
| Direct harness egress | Preview Network rules on an attached RAI policy govern direct harness traffic; declared tools retain their own network boundaries. Audit does not block; Enforce does. Azure Policy egress governance is documented only for hosted agents. | Default-disable built-ins, verify the saved definition and apply/test supported deny-by-default egress policy where applicable. Egress rules do not prove inbound Private Link or retail customer authorization. |

## Operational limits and degradation

AI timeout, final failed response or throttling returns explicit support-unavailable plus direct order-status and FAQ links. Shopping, cart and checkout have no harness/model dependency. Inspect final response `status` and errors; transport HTTP 200 is not success.

Use application request/concurrency limits, bounded retries and function-call execution budgets; monitor token usage and spend. **Do not send unsupported harness fields** such as `max_output_tokens`, `max_tool_calls`, `parallel_tool_calls`, `tool_choice`, `temperature` or `text.format`. A client timeout is not proof that server inference stopped or that a per-run dollar cap was enforced. Budget billable reasoning tokens and conversation growth.

## Cost and approval gates

The [revised estimate](azure-sizing-cost.md) removes ACA support-agent compute from both options. The general Agent Service pricing page says native prompt/workflow agent creation and running has no additional charge, with model/tool charges separate. It does **not explicitly quantify Copilot preview harness sandbox/session charges**; those remain **TBD, not asserted free**, along with the reasoning-model rate and any required private Standard setup.

Coding and IaC preparation were subsequently authorized. [Private Foundry infrastructure](../foundry-infrastructure-plan.md) is now gated independently from runtime activation, with scoped management-plane model/quota/policy evidence and offline plans. No model invocation, resource creation or agent publication has occurred. Before deployment, verify preview acceptance, saved tool settings and endpoint routing, conversation isolation/deletion, customer ownership, prompt injection, refusal/error handling, private reachability, redaction and measured costs. Private support remains disabled until its isolation is proven.

## Current official sources

- [Copilot harness setup, tools, secure data and egress](https://learn.microsoft.com/en-us/azure/foundry/agents/how-to/use-tools-skills-copilot-harness)
- [Harness-specific limits, supported regions and model requirements](https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/limits-quotas-regions#microsoft-copilot-harness-preview)
- [Prompt agents and managed runtimes](https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/prompt-agents)
- [Function calling: client execution and harness non-strict schemas](https://learn.microsoft.com/en-us/azure/foundry/agents/how-to/tools/function-calling)
- [Private networking and Standard setup dependencies](https://learn.microsoft.com/en-us/azure/foundry/agents/how-to/virtual-networks)
- [Foundry Agent Service pricing](https://azure.microsoft.com/en-us/pricing/details/foundry-agent-service/)
- [Reasoning models](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/reasoning) and [model region/deployment types](https://learn.microsoft.com/en-us/azure/foundry/foundry-models/concepts/models-sold-directly-by-azure-region-availability)
