# Proposed retail workload

**For review, not deployed or approved.** All customer data and payments are synthetic.
Solid arrows are synchronous calls; thick arrows are asynchronous delivery; dotted arrows distinguish supporting relationships and the support agent's bounded read-only tools.

```mermaid
flowchart TB
    U[Customer browser] -. resolve custom domain .-> DNS[Azure DNS / custom domain]
    U -->|HTTPS to resolved edge| EDGE[Front Door / WAF]
    EDGE --> BFF[App Service / storefront BFF]
    BFF --> CACHE[Azure Managed Redis / cart TTL]
    BFF --> PROFILE[ACA / profile API]
    BFF --> AKS[AKS / catalog inventory orders]
    BFF --> HISTORY[App Service / history API]
    PROFILE --> PG[PostgreSQL / profiles preferences]
    AKS --> COSMOS[Cosmos DB / product catalog]
    AKS --> SQL[Azure SQL / orders stock outbox]
    AKS --> PAY[ACA / mock payment API]
    HISTORY --> MYSQL[MySQL / historical order storage]
    BFF -->|agent Responses + owned conversation| SUPPORT[Foundry Agent Service / prompt agent / Copilot harness preview]
    SUPPORT --> MODEL[Foundry reasoning model / candidate and rate TBD]
    SUPPORT -. function-call requests, outputs via same conversation .-> BFF
    SQL -. outbox relay reads .-> FN[Functions / relay and fulfillment]
    FN == publish stable event ID ==> BUS[Service Bus / fulfillment queue]
    BUS == trigger and redelivery ==> FN
    FN -->|idempotent fulfillment and receipt| SQL
```

## Proposed ownership and behavior

| Component | Purpose and failure behavior |
|---|---|
| App Service storefront/BFF | Customer UI, server-side API aggregation, cart and order journey. History API is a separate logical service; it can share an App Service plan, with isolation/cost still to be decided. |
| AKS APIs | Catalog browsing and authoritative checkout/inventory/order transitions. Azure SQL owns stock reservations, current checkout prices, active orders, idempotency records, outbox, fulfillment receipts and demo notifications. Catalog descriptions/images live in Cosmos; no cross-database atomic transaction is assumed. |
| ACA mock payment | Synthetic payment authorization only, stable order/payment idempotency keys; no real charge or financial integration. A service-owned durable payment journal is required; logical storage isolation versus a dedicated database remains a design decision. |
| Functions + Service Bus | Timer-triggered outbox relay publishes stable event IDs; Service Bus-triggered worker updates fulfillment plus unique receipt transactionally in SQL. Relay crash after send can redeliver: consumers must deduplicate. A queue outage delays fulfillment, not committed orders. |
| Azure Managed Redis | Server cart TTL proposed at 30 minutes. Cache loss must not lose paid orders or authoritative stock. Recover with an explicit cart-expired/rebuild experience; never report an unpersisted cart as saved. |
| PostgreSQL | Customer profile/preferences owned by profile API. Checkout supports a synthetic guest path without profile dependency; signed-in updates fail explicitly during an outage. Identity subject is the join key, not email or copied personal data. |
| MySQL | Historical order storage owned by history API, a distinct business scenario from SQL active orders and PostgreSQL profiles. Historical viewing may degrade independently of active ordering. Orders older than six months are an example synthetic dataset, not an approved archival process or retention/deletion policy. |
| Foundry Agent Service prompt agent + Microsoft Copilot harness | User-selected managed harness **public preview**, not ACA-hosted orchestration. BFF invokes the saved agent through its agent-scoped Responses endpoint and owns conversation/customer mapping. BFF executes allowlisted read-only function calls locally against retail APIs and returns minimized outputs; Foundry does not get direct database/private API access. Reasoning/tool-calling model is a separate selection gate. No refunds or mutation; AI outages degrade support independently of checkout. |

Profile and history APIs cannot be bypassed with browser database credentials. BFF and the relevant APIs enforce customer ownership on both active and historical orders. Service identities and private connectivity are in the [platform view](platform-dependencies.md). No standalone archival workflow is part of this review package.

DNS returns the edge address; it does not proxy HTTP traffic. Mock-payment journal storage is proposed as an isolated schema/permissions boundary in the priced SQL database for this first estimate, not an unpriced extra database; revisit isolation if separately operated.

**Customer support is visibly included in the main overview:** storefront/BFF -> Foundry Agent Service prompt agent with Microsoft Copilot managed harness -> reasoning model. Function requests return to the BFF-owned authorization/execution boundary. The [support-agent view](support-agent.md) explains confirmed preview support, disabled built-ins and private-network gates. The preview has no SLA and is not recommended by Microsoft for production; AI failure degrades support, never checkout.

**Approval checkpoint:** business/service ownership, historical-data retention, budget/SKUs, customer identity model and data residency remain unresolved. Sweden Central is the preferred first candidate, not a quota result. Secondary region, replication and analytics are future phases; none are shown as operating.
