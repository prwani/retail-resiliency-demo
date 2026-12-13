# Private connectivity uplift for the lean lab

**Review estimate: 2026-11-26. USD pay-as-you-go, 730 hours/month, Sweden Central, with global Private Link/DNS meters where applicable. No deployment, tenant scan or architecture approval is implied.**

**Budget approximately $816/month extra, taking the existing $582.44 lean lab to approximately $1,398/month for private retail backends.** Service Bus accounts for most of the increase: Standard to one Premium messaging unit adds **$667.26/month**. This retains small, non-HA compute/databases; it is not the $4,108 zone-oriented configuration.

The result is a **priced infrastructure subtotal, not an all-in quote**. Foundry/Copilot-harness private isolation is assessed separately below and is **not included or claimed supported end-to-end**. Model tokens, any harness-specific charges, private administration/build access and previously documented unpriced usage remain additional.

## Proposed connectivity scope

- Keep the public customer storefront behind the **already-priced Front Door Premium/WAF**. Use its included edge-managed Private Link to the App Service origin and disable direct public origin access. Do not charge a second Front Door profile or customer-VNet endpoint for this edge-managed connection.
- Put the retail runtimes in **one VNet**, using separate delegated/integration/endpoint subnets. App Service BFF uses outbound VNet integration; AKS services use internal ingress; ACA uses an **internal workload-profiles environment with Consumption compute**. Database/cache/broker/vault/registry public data-plane access is disabled.
- Keep AKS Free control-plane tier and the single D2as_v5 node; budget its normal Private Link-based private API endpoint. This does not add a second node, SLA or zone redundancy. Keep the existing AKS load balancer/public egress IP and permit required platform egress.
- Use PostgreSQL/MySQL Flexible Server **private access through delegated VNet subnets**, not Private Link as well. Choose these networking modes at creation; this is not a promise that an existing public database can be converted without migration.
- Retain **Functions Flex Consumption**, VNet integration and managed-identity storage access. Outbox/fulfillment are timer/Service Bus driven, not public HTTP APIs. Disable public application access; an inbound Functions app endpoint is not required for this proposed trigger-only path.
- Use Azure-provided DNS and VNet-linked Private DNS zones; no VPN, ExpressRoute, DNS Private Resolver, firewall appliance or peering is selected. This is **private backend connectivity, not an air-gapped environment**: identity, management, approved runtime egress and, unless the optional Monitor scope is selected, telemetry still use public service endpoints.

## Incremental monthly arithmetic

The $582.44 starting subtotal is unchanged. Credits below remove the existing charge before replacing a SKU. Rates were rechecked against the public Retail Prices API; the supporting feature documents are linked below.

| Change relative to lean lab | Calculation | Extra USD/month |
|---|---|---:|
| Service Bus Standard -> Premium, one messaging unit | `730 x ($0.9275 - $0.013441)/h` | 667.26 |
| ACR Basic -> Premium, no geo-replication | `(730/24) x ($1.6666 - $0.1666)/day` | 45.63 |
| Ten budgeted billable private endpoint resources, enumerated below | `10 x 730 x $0.01/h` | 73.00 |
| Thirteen new private DNS zones; existing public zone retained | `13 x $0.50/month` | 6.50 |
| One million **additional** private DNS queries | `1 x $0.40/million` | 0.40 |
| Private Link traffic allowance: 100 GB **total across both directions and all counted endpoints**, not 100 GB each | `100 x $0.01/GB` | 1.00 |
| ACA custom-VNet managed load balancer, additional to the existing AKS LB | `730 x $0.025/h` | 18.25 |
| ACA managed standard public IPv4 for egress, additional to AKS egress IP; no public ingress IP | `730 x $0.005/h` | 3.65 |
| ACA managed LB processing allowance, including platform traffic | `10 GB x $0.005/GB` | 0.05 |
| App Service B1 VNet integration / ACA Consumption compute / Functions Flex / database and Redis compute changes | Existing supported lean sizes retained | 0.00 |
| ACA Private Endpoint feature / Dedicated Plan Management fee | **Not selected** for internal-VNet-only ingress | 0.00 |
| **Incremental priced subtotal** | Unrounded sum, rounded once | **815.74** |
| **Resulting private-retail-lab subtotal** | `$582.44 + $815.73807` | **1,398.18** |

Displayed rounded line items can differ from the unrounded sum by a cent. A 20% budgeting margin on the resulting infrastructure subtotal is about **$1,678/month**, still excluding the explicit TBDs. This is a scenario, not measured capacity or a commitment.

### Endpoint and DNS inventory: count resources, not IPs

Each row below budgets one endpoint resource and one DNS zone unless stated otherwise. The ten endpoint charges include two conservative operational allowances, not a discovery of ten live resources.

| Target / purpose | Endpoint resources | Private DNS zone |
|---|---:|---|
| Azure SQL logical server, active orders | 1 | `privatelink.database.windows.net` |
| Cosmos DB NoSQL catalog, single region | 1 | `privatelink.documents.azure.com` |
| Azure Managed Redis B1, still non-HA | 1 | `privatelink.redis.azure.net` |
| Service Bus Premium namespace | 1 | `privatelink.servicebus.windows.net` |
| Key Vault Standard | 1 | `privatelink.vaultcore.azure.net` |
| ACR Premium registry, single region | 1 | `privatelink.azurecr.io` |
| Functions general-purpose v2 LRS host/deployment storage, Blob subresource | 1 | `privatelink.blob.core.windows.net` |
| Functions host storage, Table diagnostic-access allowance | 1 | `privatelink.table.core.windows.net` |
| App Service BFF/history web app, private deployment/SCM and VNet clients | 1 | `privatelink.azurewebsites.net` |
| AKS private API, normal Private Link-based cluster | 1 | `privatelink.swedencentral.azmk8s.io` or service-generated subzone |
| PostgreSQL B1MS private-access delegated subnet | 0 | One selected zone ending in `.postgres.database.azure.com` |
| MySQL B1MS private-access delegated subnet | 0 | One selected zone ending in `.mysql.database.azure.com` |
| Internal ACA environment, profile + mock payment | 0 | One environment default-domain zone, `<environment-id>.swedencentral.azurecontainerapps.io` |
| **Counted total** | **10** | **13** |

Important counting/compatibility details:

- **ACR has one private endpoint resource with registry and regional data IP/DNS records**, not two endpoint-hour charges merely because there are two hostnames. Cosmos can likewise expose multiple IPs through one account/API endpoint resource.
- The **App Service VNet endpoint is separate from Front Door's included managed connection**. It is included here for private CI/SCM and direct VNet access; BFF/history are assumed to be one web app, not multiple apps with separate endpoints. If this VNet access is unnecessary, remove $7.30 plus its $0.50 zone. Front Door still reaches the private origin through its own managed connection.
- The AKS API endpoint is a **conservative $7.30 budget at the standard endpoint rate** for the selected normal private-cluster architecture; validate actual managed-resource billing before approval. API Server VNet Integration is a different architecture without this Private Link resource, not a reason to double bill both approaches.
- Functions Flex deploys code from Blob and **does not require the Premium/Consumption Azure Files content share**. The baseline already contains 5 GB of Blob capacity; do not buy it twice. Its GPv2 account must support Blob/Queue/Table. The Table endpoint is a conservative allowance for diagnostic access, removable if the final runtime uses no Table storage. This Service Bus/timer design does not select Durable Functions or a polling Blob trigger; if those introduce Queue access, add a Queue endpoint/zone, approximately **$7.80/month** plus transactions. Azure Files, if later selected, is another endpoint/zone and capacity/operations charge, not an automatic Flex requirement.
- Both the current **App Service Basic B1** and **Functions Flex** support the proposed VNet connectivity; Private Link does not itself require P1v3 or EP1. Redis is **Azure Managed Redis**, not legacy Azure Cache for Redis Basic; its private endpoint does not imply an HA upgrade. SQL stays S0; Cosmos stays at 400 RU/s. Regional deployment and capacity must still be confirmed.
- ACA internal ingress is reachable from BFF/AKS inside the VNet while retaining scale-to-zero Consumption apps. Use VNet-visible ingress, not same-environment-only ingress. An existing default-network ACA environment cannot simply have its network type changed: this is a greenfield sizing choice, with recreation/migration effort outside the estimate.
- ACA's managed **load balancer + egress IP are real extra resources** in this option. They cannot be treated as the already-funded AKS LB/IP. No Dedicated workload profile, premium ingress or scheduled maintenance feature is selected.

## Alternatives and costs deliberately not hidden

| Choice | Effect |
|---|---|
| Require an **ACA Private Link endpoint**, while retaining this internal environment and its existing internal DNS path | Add one endpoint `$7.30` + one private DNS zone `$0.50` + **one** environment feature/management charge `$73.00`: **+$80.80/month**. Result: **$1,478.98/month** before TBDs. The API exposes similarly named `$0.10/h` environment meters; do not stack all of them. This is one environment, not one fee per app. |
| Keep Service Bus public with tightly scoped identities rather than upgrade | Saves about **$675.06/month** versus this option, including its endpoint/zone. This is explicitly **not fully private retail messaging**, so it is not the main recommendation/total. |
| Make Application Insights / Log Analytics traffic private | Add an Azure Monitor Private Link Scope and its endpoint/DNS configuration. Budget approximately **$10/month endpoint/DNS floor** plus processed traffic; reuse the Blob private zone where required. Ingestion/retention/alerts remain separately charged, not duplicated. Actual ingestion paths, DCEs and supported telemetry must be checked before promising all telemetry is private. |
| Developer laptop / new CI agent access | **TBD, not included.** Requires an approved private-network path or network-connected runner. No existing runner/connectivity was verified. One may run a bounded deployment job on existing lab compute, subject to resource capacity and bootstrap authorization; do not assume public hosted CI can reach private ACR/SCM/AKS. New VM/disk, VPN/Bastion, runner licensing and private ACR build-agent infrastructure must be quoted if selected. |
| NAT Gateway / firewall / hybrid DNS | Not necessary solely to reach these private backends. AKS keeps its existing LB outbound, ACA its managed egress; App Service/Functions retain supported platform egress. Route-all egress lockdown, source-IP controls or on-premises DNS would add separately priced NAT/firewall/Resolver/VPN components. |
| Backup copies, extra logs, storage transactions, transfer | Remain **TBD usage**, as in the main estimate. Private Link processing is not a substitute for Azure bandwidth charges. No inter-region transfer or secondary region is selected; same-VNet topology avoids adding a peering bill. |

The lean private-backend scenarios are therefore **about $1.40K/month**, or **$1.48K/month with the additional ACA Private Link feature**, **not** an all-inclusive upper bound.

## Foundry Copilot-harness private connectivity is a separate gate

The preceding totals **do not claim a fully private support agent**. Keep the distinction between:

1. **BFF -> Foundry inbound private access.** General Foundry documentation supports an account private endpoint with public access disabled. An illustrative single-endpoint floor is **$7.30/month plus its required DNS zones and traffic**; exact account/project hostname mapping must be checked. This alone neither proves Copilot-harness compatibility nor constrains its outbound network or sandbox data.
2. **Harness/runtime outbound isolation and agent-state residency.** The documented network-secured **Standard Agent Service setup requires BYO Storage, Cosmos DB and Foundry IQ/Azure AI Search**, a delegated subnet, identities and private connectivity. These are **additional agent-state resources**, not an assumption that the catalog Cosmos account or Functions storage already meets its requirements. Resource SKUs, throughput/storage and service/harness support are unresolved; **their recurring cost and endpoints are TBD**. Search can be a setup dependency even when no product/FAQ search tool is selected.
3. **Retail tool access.** The model returns function calls to the customer-authorizing BFF, which executes the private API requests. This avoids requiring a direct harness-to-AKS/ACA route, but **does not prove agent-state or inference isolation**. Disable all five default harness built-ins. Harness direct-egress policy support does not automatically govern declared-tool services or establish no-public-egress guarantees.

Do not add only a $7.30 Foundry endpoint and call the architecture fully private. Generic Standard setup documentation is not sufficient proof that this **public-preview Microsoft Copilot harness** has the required private networking, outbound/data-residency behavior, model/SKU availability and quota in the selected region. Resolve those questions before pricing/approving that variant. The harness still has **no SLA**; reasoning-model tokens and any harness-specific charges remain excluded exactly as in the $582.44 baseline.

## Evidence and price selectors

This estimate was researched from public documentation and unauthenticated Retail API checks on **2026-11-26**, without cloud operations. Coding and infrastructure preparation were subsequently authorized; see [deployment guide](../deployment.md) for implementation choices that can change this estimate. Nothing has been deployed.

| Evidence | What it establishes |
|---|---|
| [Service Bus Private Link](https://learn.microsoft.com/en-us/azure/service-bus-messaging/private-link-service) | Premium tier required; App Service/Functions require network reachability. |
| [ACR private endpoints](https://learn.microsoft.com/en-us/azure/container-registry/container-registry-private-endpoints) | Premium SKU, registry subresource and private CI access constraints. |
| [App Service VNet integration](https://learn.microsoft.com/en-us/azure/app-service/overview-vnet-integration), [private endpoints](https://learn.microsoft.com/en-us/azure/app-service/overview-private-endpoint), [Front Door private origin](https://learn.microsoft.com/en-us/azure/frontdoor/standard-premium/how-to-enable-private-link-web-app) | Basic support; outbound integration is not inbound Private Link; Front Door's managed private connection is distinct. |
| [ACA networking](https://learn.microsoft.com/en-us/azure/container-apps/networking), [managed resources](https://learn.microsoft.com/en-us/azure/container-apps/custom-virtual-networks#managed-resources), [billing](https://learn.microsoft.com/en-us/azure/container-apps/billing), [private endpoints/DNS](https://learn.microsoft.com/en-us/azure/container-apps/private-endpoints-with-dns) | Internal Consumption networking, extra LB/IP, no network-type conversion, separate private-endpoint feature billing and DNS. |
| [Functions networking](https://learn.microsoft.com/en-us/azure/azure-functions/functions-networking-options), [storage](https://learn.microsoft.com/en-us/azure/azure-functions/storage-considerations), [secured storage](https://learn.microsoft.com/en-us/azure/azure-functions/configure-networking-how-to) | Flex private networking, Blob code deployment, conditional storage-subresource requirements and identity access. |
| [PostgreSQL private access](https://learn.microsoft.com/en-us/azure/postgresql/network/concepts-networking-private), [MySQL private access](https://learn.microsoft.com/en-us/azure/mysql/flexible-server/concepts-networking-vnet) | Dedicated delegated subnets and DNS, distinct from Private Link. |
| [Managed Redis Private Link](https://learn.microsoft.com/en-us/azure/redis/private-link), [Cosmos Private Link](https://learn.microsoft.com/en-us/azure/cosmos-db/how-to-configure-private-endpoints), [SQL Private Link](https://learn.microsoft.com/en-us/azure/azure-sql/database/private-endpoint-overview?view=azuresql) | Private data-plane paths without assuming database HA upgrades. |
| [AKS private cluster](https://learn.microsoft.com/en-us/azure/aks/private-clusters), [Free tier](https://learn.microsoft.com/en-us/azure/aks/free-standard-pricing-tiers), [API Server VNet Integration alternative](https://learn.microsoft.com/en-us/azure/aks/api-server-vnet-integration) | Normal private cluster's endpoint/zone; Free tier availability; do not combine alternative network architectures in billing. |
| [Azure Monitor Private Link](https://learn.microsoft.com/en-us/azure/azure-monitor/fundamentals/private-link-configure) | Optional monitoring isolation has its own scope/endpoint/DNS prerequisites. |
| [Foundry private networking](https://learn.microsoft.com/en-us/azure/foundry/agents/how-to/virtual-networks), [Foundry inbound/outbound isolation](https://learn.microsoft.com/en-us/azure/foundry/how-to/configure-private-link), [Copilot harness](https://learn.microsoft.com/en-us/azure/foundry/agents/how-to/use-tools-skills-copilot-harness) | Separate inbound/outbound/data boundaries, mandatory Standard setup BYO services and preview limitations. |
| [Private Link pricing](https://azure.microsoft.com/en-us/pricing/details/private-link/), [DNS pricing](https://azure.microsoft.com/en-us/pricing/details/dns/), [Retail API](https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices) | Endpoint hours, directional processing, zones/queries; blank dynamic price cells were not used as numerical quotes. |

Reproducible API base: `https://prices.azure.com/api/retail/prices?api-version=2023-01-01-preview&currencyCode=USD`. Use `priceType eq 'Consumption'` and select:

- `Service Bus` / `Premium Messaging Unit` / `armRegionName eq 'swedencentral'`: **$0.9275 per hour**.
- `Container Registry` / `Basic Registry Unit` and `Premium Registry Unit` / Sweden Central: **$0.1666 and $1.6666 per day**. Exclude replication, connected-registry and task meters.
- `Virtual Network Private Link` / `Standard Private Endpoint` / `Global`: **$0.01/hour**; `Standard Data Processed - Ingress` and `- Egress`, first volume tier: **$0.01/GB**. Do not substitute similarly named service-endpoint or fixed-capacity meters.
- `Azure DNS` / `Private Zone`, first 25-zone tier: **$0.50/month**; `Private Queries`, first volume tier: **$0.40/million**. Regional labels are blank/Zone 1 rather than `swedencentral`; there are 14 total hosted zones including the existing public zone in this scenario.
- `Azure Container Apps` / Sweden Central / environment feature/management meters: **$0.10/hour**; use **one applicable** fee, not all similarly named meters.

The unchanged baseline supplies the already-verified LB/public-IP rates, consumption compute, Front Door profile/traffic and storage-capacity assumptions. The comparison does not quietly reprice the whole workload or add zone redundancy.
