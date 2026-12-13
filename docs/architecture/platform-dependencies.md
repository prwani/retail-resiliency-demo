# Proposed platform dependencies

**Target design only.** This is not a resource inventory or evidence of Azure connectivity.
Each dotted edge denotes a supporting dependency, not a synchronous lookup on every customer request.

```mermaid
flowchart TB
    DNS[Azure DNS / custom domain] -. resolution record, not HTTP proxy .-> EDGE[Front Door Premium / WAF]
    EDGE --> WEB[App Service / BFF and history]
    WEB --> AKS[AKS / retail APIs]
    WEB --> ACA[ACA / profile and payment]
    WEB -->|agent Responses + conversation| AGENT[Foundry Agent Service / Copilot prompt harness preview]
    AGENT -. function-call requests / app executes privately .-> WEB
    FN[Functions / relay fulfillment] --> DATA[Private data endpoints / SQL Cosmos PG MySQL Bus Redis]
    WEB --> DATA
    AKS --> DATA
    ACA --> DATA
    NET[Regional VNet / integration subnets] -. private connectivity .-> DATA
    PDNS[Private DNS / links, optional hybrid resolver] -. name resolution .-> DATA
    ID[Entra ID / managed identities] -. scoped data roles .-> WEB
    ID -. workload federation .-> AKS
    ID -. identity tokens .-> ACA
    ID -. identity tokens .-> FN
    KV[Key Vault / certificates mock signing] -. needed values only .-> ACA
    BUILD[ACR / versioned images] -. pull identity .-> AKS
    BUILD -. pull identity .-> ACA
    MON[Azure Monitor / App Insights traces] -. telemetry .-> WEB
    MON -. telemetry .-> AKS
    MON -. telemetry .-> ACA
    MON -. telemetry .-> FN
```

## Edges that must be implemented and proven

| Dependency | Contract, lifetime and outage semantics |
|---|---|
| Public DNS and ingress | Azure DNS custom domain points to Front Door; WAF/TLS terminates at the edge. Restrict regional origins to the approved ingress path. Private Link support, origin types, certificates and health-probe access require service/SKU verification; do not assume any arbitrary private origin is supported. |
| Regional network and Private DNS | App Service/Functions use outbound VNet integration; AKS/ACA use supported private networking. Private endpoints and linked zones with Azure-provided DNS provide cloud-only data-service resolution. A paid hybrid resolver is optional and not selected for the baseline. Do not equate VNet integration with private inbound ingress. Establish distinct subnets/NSGs, controlled egress and reachable deployment runners. DNS answers have TTLs; cached answers can outlive a DNS disruption. |
| Entra identities | Separate managed identity per service; AKS uses workload federation tied to cluster issuer and Kubernetes service account. Sender/receiver/data roles are scoped per resource. Token caches survive some issuer outages until expiry. Customer OIDC sign-in and service-to-service identity are different trust boundaries; customer tenant/guest model still needs approval. |
| Key Vault | Use only for needed certificates or mock-payment signing material; database/broker access uses identity/RBAC rather than copied keys. Cached values persist only for a documented refresh window. Never make every request read a secret, and never simulate an Azure outage by deleting or disabling keys. CMK is not assumed; it adds recovery dependencies and needs a separate decision. |
| Redis | Cart TTL/expiry and connectivity are data-plane concerns, independent of the cache resource existing. Prefer current Azure Managed Redis guidance over a new legacy Azure Cache for Redis deployment. Redis protocol/client, SKU, persistence, regional availability and network constraints remain to be verified before an approved resource list. |
| ACR and deployment artifacts | Digest-pinned images and migration packages must be available to each runtime. Registry outage can block new scheduling even while running replicas serve traffic. Identity-based image pull is separate from application data roles. |
| Observability | Propagate trace/correlation/order/event IDs across HTTP, outbox and Service Bus. App Insights/OpenTelemetry traces, queue age, stock invariants and synthetic purchase probes determine business readiness. Liveness HTTP 200 alone is insufficient; loss of telemetry makes a drill inconclusive. Keep notification bodies, tokens, secrets and profile data out of logs. |

The combined private-data box is a visual grouping, not a single endpoint or shared database. Each service needs its own endpoint/DNS design, authorization and data-plane probe; the number of records/subresources need not equal billable endpoint resources. The Foundry-managed Copilot prompt harness is a separate **preview service boundary**, not an ACA app or proof of customer-VNet injection. The BFF invokes its agent endpoint and executes customer-authorized read-only function tools locally. Foundry private ingress and any required Standard setup/BYO Storage, Cosmos and Search must be separately validated and priced; see the [support view](support-agent.md). DNS, identity and vault simulation will be development-only and explicitly labeled; local behavior is not a real Azure failure test.

## Readiness and mutation gates

Control-plane creation must be followed by private DNS lookup, authenticated protocol access, schema/migration checks and a synthetic purchase-to-fulfillment reconciliation. Proposed multi-zone configuration is **zone HA**, not cross-region DR. Backups and isolated restore tests are separate from replicas/failover and from bounded chaos experiments.

No live discovery without an agreed subscription/resource scope. No deployment IaC before architecture and resource-list approval. No cloud mutation, chaos-target enablement or failover without action-specific approval, exact lab resource allowlists, independent stop/rollback controls and limited blast radius.
