# Proposed Azure sizing and monthly cost

**Review estimate, 2026-11-26; not a quote, deployment plan approval, capacity result or production-readiness claim.** Public USD pay-as-you-go prices, 730 hours/month, Sweden Central unless a meter is global. No reservations, savings plans, Azure Hybrid Benefit, negotiated discount, tax or free grants are credited.

**Current deployment qualification (2026-11-27):** the user subsequently selected
governed private backends in Sweden Central at an approximately $1,400/month lab
budget plus the private runner; actual spend has not been measured. P0v3 is the
deployed web plan. Payment/profile now each retain one warm0.25-vCPU/0.5-GiB
replica, max2: together about $11.83/month entirely idle or $39.42 entirely active
at730h before free grants/request charges, using current Sweden Central retail
API rates. These replace scale-to-zero for the deployed synchronous path.
See [actual deployment evidence](../deployment.md); the scenarios below are
historical comparisons, not the deployed bill.

**Original implementation delta:** the public test template included private Redis, internal ACA and shared NAT, retaining Standard Bus without IP firewall. Its provisional $650-$850/month range excluded unresolved AI/usage/security/state costs and is not the selected private deployment estimate. No final spend or availability guarantee is implied by that historical cost table.

**Revised priced infrastructure subtotal: approximately $582/month for a lean lab and $4,108/month for a zone-oriented configuration, PLUS reasoning-model tokens, any Copilot-preview harness charges and the other explicitly unpriced items below.** These figures include provisional Redis HA and Cosmos zone allowances; they are not complete AI-enabled totals or production quotes. A discretionary 20% infrastructure budgeting margin gives approximately **$699 and $4,930/month**, respectively, still excluding unresolved items. A second region is not included.

**User-selected support runtime:** Foundry Agent Service **prompt agent with Microsoft Copilot managed harness (public preview)**, replacing the former ACA-hosted support agent. Both columns now price only **two ACA retail services**. The previous GPT-4.1-mini token lines are withdrawn: harness support requires a reasoning/tool-calling model, not merely an ordinary-agent-compatible model. GPT-5.1 is a candidate; final model/SKU/version and verified rates remain approval inputs. The preview has no SLA and is not recommended by Microsoft for production.

**Private connectivity addendum:** [Retaining lean sizing with private retail backends](private-lab-cost-addendum.md) adds approximately **$815.74/month**, resulting in **$1,398.18/month**, before Foundry private-isolation, administration and other documented TBDs. This is a separate option, not the zone-oriented column or approval to deploy.

## What these two configurations mean

The lab deliberately sacrifices end-to-end availability and private connectivity. It keeps all requested compute/database service families but uses small databases, one AKS node, public service endpoints constrained by firewall/authentication, scale-to-zero ACA and no private Service Bus/ACR topology. It retains Front Door Premium/WAF, which is the largest lab fixed charge. This is a cloud lab estimate, **not** the cost of the local development profile.

The zone-oriented column is a **proposed production-like test configuration**, not a mission-critical SLA. It budgets multiple runtime instances, database standbys, private connectivity and paid platform tiers. Per-service zone/SKU availability, zone placement, private routing, sufficient surviving-zone capacity and actual failover behavior still require verification. A regional outage, subscription outage or identity dependency can affect both configurations. Zone HA, backup restore, cross-region DR and chaos experiments are separate capabilities.

### Adjustable workload assumptions

| Monthly demand | Lean lab | Zone-oriented test |
|---|---:|---:|
| Front Door / ACA requests | 100,000 / 100,000 | 1 million / 1 million |
| Illustrative purchases, not measured capacity | 1,000 | 10,000 |
| Edge-to-customer transfer, Europe | 10 GB | 100 GB |
| Edge-to-origin uploaded transfer | 1 GB | 10 GB |
| LB traffic / NAT traffic / Private Link directional traffic | 10 GB / none / none | 100 GB / 20 GB / 100 GB |
| Billable log ingestion; no free-credit assumption | 5 GB | 50 GB |
| Foundry support turns | 1,000 | 10,000 |
| Total input/billable output tokens per support turn, across tool-loop calls | 3,000 / 1,500 | 3,000 / 1,500 |

The output allowance is now 500 visible + 1,000 reasoning tokens per turn, an adjustable assumption, not measured usage. Let `Rin`/`Rout` be the final model's verified USD per million input/output tokens. Model cost is **`3 x Rin + 1.5 x Rout`** for the lab and **`30 x Rin + 15 x Rout`** for the zone-oriented option. Conversation growth and extra model/tool rounds can increase this; no unsupported per-response hard token cap is assumed.
| Public/private DNS queries combined | 1 million | 2 million |

No measured requests/second, concurrency, peak event burst or database working set exists yet. The numbers are a cost scenario, not a load-test result. Enforce per-conversation token/tool limits and retry budgets; model tool loops and chat history can multiply tokens.

## Concrete sizing and price arithmetic

Numbers below are rounded to cents; totals use unrounded arithmetic. `h = 730`, `seconds = 2,628,000`, `days = 730/24`. Rates are public Retail Prices API results unless the source column specifies a pricing page. `TBD` is **not zero**.

| Component / billable quantity and rate | Lab USD/month | Zone-oriented USD/month |
|---|---:|---:|
| AKS Linux nodes: 1 / 6 Standard_D2as_v5, 2 vCPU/8 GiB each; $0.092/h/node | 67.16 | 402.96 |
| AKS control plane: Free / Standard uptime SLA, $0 / $0.10/h | 0.00 | 73.00 |
| AKS OS disks: 1 / 6 P6 LRS 64 GiB, $11.2272/disk-month; no app data on node disk | 11.23 | 67.36 |
| App Service Linux: 1 B1 at $0.018/h / 2 P1v3 at $0.178/h; BFF + history share plan | 13.14 | 259.88 |
| ACA profile + mock payment only: 0.25 vCPU/0.5 GiB each; lab 100 active h/app, otherwise zero replicas / 3 replicas/app always active; vCPU $0.000024/s, GiB $0.000003/s | 5.40 | 118.26 |
| ACA HTTP requests: 0.1M / 1M at $0.40/M, before free allowances | 0.04 | 0.40 |
| Functions: lab Flex 120K executions, 24K GB-s at $0.40/M + $0.000026/GB-s / Premium 3 EP1 minimum instances, each 1 vCPU + 3.5 GiB, ($0.169 + 3.5 x $0.0121)/h | 0.67 | 462.86 |
| Azure SQL active orders: S0 DTU at $0.4839/day / Business Critical Gen5 2 vCore, license-included meter $0.669758/h | 14.72 | 488.92 |
| SQL data storage: S0 allocation included / 128 GB Business Critical at $0.2975/GB-month | 0.00 | 38.08 |
| PostgreSQL Flexible profiles: B1MS $0.0199/h / GP Ddsv5 2-vCore meter $0.187/h x primary + standby | 14.53 | 273.02 |
| PostgreSQL storage: 32 GB / 2 x 64 GB at $0.1369/GB-month | 4.38 | 17.52 |
| MySQL Flexible archive: B1MS $0.0199/h / GP Ddsv5 2 vCore x primary + standby at $0.09/vCore-h | 14.53 | 262.80 |
| MySQL storage: 32 GB LRS $0.137/GB-month / 64 GB HA storage budget at ZRS meter $0.274/GB-month; do not add another standby-storage charge blindly | 4.38 | 17.54 |
| Cosmos DB NoSQL single-region provisioned throughput: 400 / 1,000 RU/s, $0.008 per 100 RU/s-h | 23.36 | 58.40 |
| Cosmos DB data: 1 / 10 GB at $0.25/GB-month; no DocumentDB/Mongo vCore meter substituted | 0.25 | 2.50 |
| Cosmos zone uplift **provisional allowance**: 25% of provisioned throughput in zone column; exact chosen offer's zone pricing remains a quote gate | 0.00 | 14.60 |
| Azure Managed Redis carts, 30-minute proposed TTL: B1 1-GB class $0.034/h, no HA / B3 3-GB class $0.068/h x **2 conservative billable units pending HA-meter confirmation** | 24.82 | 99.28 |
| Service Bus: Standard base $0.013441/h / Premium 1 messaging unit $0.9275/h; operations over allowance TBD | 9.81 | 677.08 |
| ACR: Basic $0.1666/day / Premium $1.6666/day for private access | 5.07 | 50.69 |
| DNS: 1 public zone / budget 1 public + 13 private zones, $0.50/zone-month; final zone list must be resolved from actual endpoints | 0.50 | 7.00 |
| DNS queries at $0.40/M | 0.40 | 0.80 |
| Private Endpoints: none / budget 13 regional endpoint resources x $0.01/h | 0.00 | 94.90 |
| Private Link traffic: none / 100 directional GB x $0.01/GB | 0.00 | 1.00 |
| ACA environment private-endpoint feature charge: none / 1 environment x $0.10/h; separate from the regional PE resource above | 0.00 | 73.00 |
| Front Door Premium base, one profile; WAF + edge Private Link included, public pricing page | 330.00 | 330.00 |
| Front Door Premium Europe requests: $0.015/10K | 0.15 | 1.50 |
| Front Door Europe edge-to-client transfer: $0.083/GB | 0.83 | 8.30 |
| Front Door edge-to-origin transfer: $0.02/GB | 0.02 | 0.20 |
| Standard Load Balancer included rule bundle: 1 x $0.025/h | 18.25 | 18.25 |
| Load Balancer data processed: $0.005/GB | 0.05 | 0.50 |
| NAT Gateway: absent, AKS LB outbound instead / 1 Standard at $0.045/h | 0.00 | 32.85 |
| NAT processed traffic: none / 20 GB at $0.045/GB; internet bandwidth is separate | 0.00 | 0.90 |
| Standard public IPv4: 1 for LB / 1 for NAT at $0.005/h | 3.65 | 3.65 |
| Application Insights/Log Analytics: 5 / 50 billable GB at Sweden Central $2.99/GB; avoid adding duplicate ingestion for the same workspace data | 14.95 | 149.50 |
| Key Vault Standard operations: 10K / 100K at $0.03/10K, certificate/signing-material refresh only | 0.03 | 0.30 |
| Functions/runtime Blob capacity floor: 5 / 25 GB general block blob LRS $0.024/GB-month; transactions/Files/ZRS uplift TBD | 0.12 | 0.60 |
| Native prompt/workflow agent base creation/running fee: pricing page explicitly says no additional charge; this is **not** a harness-preview-specific sandbox quote | 0.00 | 0.00 |
| Foundry reasoning-model input: 3M / 30M tokens; candidate GPT-5.1, verified final rate pending | **TBD: 3 x Rin** | **TBD: 30 x Rin** |
| Foundry reasoning-model output including reasoning: 1.5M / 15M tokens; verified final rate pending | **TBD: 1.5 x Rout** | **TBD: 15 x Rout** |
| Microsoft Copilot harness preview sandbox/session/hosting-specific charge, if applicable; no explicit public harness-specific rate verified | **TBD, not zero** | **TBD, not zero** |
| **Priced infrastructure subtotal only, including provisional allowances** | **582.44** | **4,108.40** |

### Subtotal qualifications and availability details

- **Redis:** the API labels the result `Cache Instance`, while the pricing page distinguishes one-node non-HA and two-node HA. The 2x HA quantity is a conservative allowance, **not a verified billing-unit mapping**. If the returned meter already includes both nodes, reduce the zone-oriented subtotal by $49.64. No 99.999% claim is made; that service claim has additional multi-region conditions absent here.
- **Cosmos:** the proposed 1.25 zone factor is a separately visible allowance, not a confirmed Sweden Central offer-specific meter. Replace it with calculator-verified manual-throughput/zone pricing. It is not a second region. Lab serverless was deliberately not used to avoid implying multi-region support.
- **Database HA:** zone-oriented PostgreSQL/MySQL budget a full standby's compute and replicated storage. Choose the supported zone-redundant HA mode, not a read replica as a substitute. SQL Business Critical uses managed replicas within its service charge; do not multiply its compute by a replica count. Confirm zone redundancy has no separate charge for the final BC offer and region. No cross-region replica or SQL failover group is funded.
- **Runtimes:** proposed AKS topology is one 2-vCPU system node and one 2-vCPU user node per zone across three zones, with topology spread, disruption budgets and capacity validation. Six small nodes do not guarantee surviving-zone capacity. App Service zone redundancy needs supported plan/region and verified distribution. Functions EP1 uses three minimum instances for the proposed zone mode; confirm plan limits and zone behavior. ACA requires a supported zone-enabled environment plus replica distribution; replicas alone do not prove zone HA.
- **Platform:** one NAT gateway is an intentional baseline limitation, not proof of zone-resilient egress. A zonal NAT dependency, subnet design or additional zonal NAT gateways/public IPs can change availability and cost. Private Endpoints and DNS counts are explicit budgets, not discovered resources.
- **PE count budget:** SQL, Cosmos, PostgreSQL, MySQL, Redis, Service Bus, Key Vault, ACR registry + regional data endpoint, Functions Blob + Files, Foundry and the ACA environment. Actual ACR/Foundry endpoint resource/subresource behavior and necessary DNS zones must be verified; do not confuse multiple FQDN records with multiple billable endpoint resources. Front Door's edge-managed Private Link is included in Front Door Premium, not charged again here.
- **Foundry:** user-selected **saved prompt agent + Microsoft Copilot managed harness preview**. No ACA agent compute or Foundry **hosted-container** compute is priced. The general native-prompt-agent base fee is explicitly zero in the public pricing page; the page does not explicitly identify preview harness sandbox/session billing, so this remains TBD rather than assumed free. Models and selected paid tools are separate. No file search, Code Interpreter, web search or new remote tool server is selected; all five default harness built-ins must be explicitly disabled. Foundry Memory is unsupported for this preview.
- **Region/model evidence:** the **harness-specific** Learn region list includes Sweden Central at review time, not just ordinary Agent Service. This is confirmed published support, **not** subscription entitlement, quota, available capacity, private-network validation or production SLA. Its model must support reasoning and tool calling. GPT-5.1 is a candidate; previous GPT-4.1-mini regional prices are not valid evidence for this harness choice. Narrow public Retail API queries did not yield an unambiguous selected regional reasoning-model input/output rate; no global, batch, fine-tuned or similarly named `pp` meter was substituted.
- **Tool execution capacity:** the existing App Service BFF executes the returned read-only function calls and customer authorization within its priced plan; this is not a third ACA service or a new Azure Functions trigger. App Service CPU/concurrency still needs measurement. No direct Foundry-to-private-retail route is promised.
- **Private networking:** existing Foundry inbound-PE/DNS quantities are placeholders pending harness-specific verification. The published full network-secured Standard setup requires BYO Storage, Cosmos DB and Foundry IQ/Azure AI Search; these agent-state resources are **not included** in the priced retail inventory. If this setup is required, the zone-oriented total is incomplete until its dedicated stores, roles, endpoints and charges are approved. Do not equate an inbound Private Endpoint with outbound VNet injection.

## Explicitly unpriced or excluded

These are not silently included in the subtotals:

| Item | Treatment / decision needed |
|---|---|
| Storage operations and Functions content storage | **TBD:** Blob/Queue/Table transactions, Azure Files capacity/operations if used by the selected Functions deployment, ZRS upgrade, checkpoint traffic and private storage access. The Blob line is only a capacity floor, not the complete runtime storage bill. |
| Backup overage and retention | **TBD:** PITR/LTR/backup storage beyond included allowance, restore copies and test restores for SQL, PostgreSQL, MySQL and Cosmos. Source retention means SQL storage does not disappear merely because a copy exists in MySQL. |
| Service Bus operations/large messages | **TBD** for the selected offer and actual send/receive/settlement/lock-renewal workload; verify included quantities. Premium namespace size and queue throughput need load measurement. |
| Extra HA/platform charges | **TBD:** exact Cosmos zone uplift and Redis billable-node interpretation; additional NAT gateways/IPs/LBs, ACA environment management/workload-profile meters if applicable, extra endpoints and subnet topology. Do not stack every similarly named API meter. |
| Network bandwidth | **TBD:** Azure internet egress outside Front Door, inter-zone/inter-region transfers, image pulls and support dependencies. The NAT-processing line is not internet egress. |
| Azure DNS Private Resolver | **Not selected:** Azure-provided DNS + VNet-linked private zones are proposed for this cloud-only baseline. Hybrid/on-premises resolution is out of scope. An inbound + outbound resolver configuration can add about $360/month plus ruleset/query charges; API units require calculator confirmation, so it is not in the subtotal. |
| Firewall, VPN, Bastion, dedicated admin VM | **Not selected**, not free. Controlled CI/private admin connectivity is an unresolved operational design. Adding these services requires pricing. No need for VM scale sets solely to add another compute family. |
| Identity licensing | **TBD:** external-customer identity provider/MAU model, workforce premium licensing, conditional access and privileged access licenses. Basic managed identities/RBAC do not confer customer authorization or include every Entra license. |
| Monitoring beyond ingestion | **TBD:** paid alert rules, availability-test charges, extended log retention, export, dashboard/Grafana charges and high-cardinality/verbose agent tracing. Set sampling/retention budgets and redact synthetic data. |
| Key Vault additions | **TBD if selected:** premium HSM, certificate issuance/renewal, managed HSM or dedicated keys. Managed Front Door TLS does not itself justify storing every database password in Key Vault. |
| Model/harness and private agent-state costs | **TBD:** reasoning-model input/output rates and billable reasoning tokens, any Copilot harness preview sandbox/session charge and conversation storage/retention. Native prompt base fee alone is verified zero. Full Standard private networking, if required, adds separately approved BYO Storage, Cosmos, Search and endpoints; do not silently reuse the catalog Cosmos account or call these resources free. No paid built-in tools, provisioned throughput, fine-tuning, embeddings or search corpus is selected. |
| Domain registration, support and taxes | Excluded, along with CI runners, security/licensing products, developer workstations, currency conversion and contracted support. |
| Cross-region DR / analytics | Not selected for this phase. No secondary resources, geo-replication, inter-region traffic, Fabric or Databricks costs are included. |

## Evidence and how to reproduce

Unauthenticated public pricing lookup only; no `az login`, subscription enumeration, resource discovery, capacity scan, model invocation or billable action was performed for this estimate.

1. [Azure Retail Prices API documentation](https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices): queried `https://prices.azure.com/api/retail/prices?api-version=2023-01-01-preview&currencyCode=USD` with OData `$filter=armRegionName eq 'swedencentral' and priceType eq 'Consumption'`, narrowing by service/product/meter. Read `NextPageLink` where present; a broad query was rate-limited once and subsequently narrowed. A price meter is not resource availability.
2. Exact retained product selectors: `Virtual Machines Dasv5 Series` + `Standard_D2as_v5` (exclude Windows, Spot and Cloud Services); `Azure App Service Premium v3 Plan - Linux` / Basic Linux; `Premium SSD Managed Disks` + `P6 LRS Disk` (not page blobs or disk-mount charge); PostgreSQL Flexible GP Ddsv5 `2 vCore`; MySQL Flexible GP Ddsv5 `vCore`; SQL Single Business Critical Gen5 `2 vCore`; Cosmos DB `RUs` + `Data Stored`; `Azure Managed Redis - Balanced`. Previous `gpt 4.1 mini Inp regnl` / `Outp regnl` prices are withdrawn from these totals. Avoid substituting similarly named `-ft`, `pp`, batch, global, data-zone and DocumentDB prices for the final approved offer.
3. Global meters were used where returned for Service Bus Premium, Load Balancer and NAT Gateway; public DNS and Front Door are globally priced, not Sweden-only services. Daily ACR/SQL charges use 730/24 days, not 730 days.
4. [Front Door pricing](https://azure.microsoft.com/en-us/pricing/details/frontdoor/) and [pricing model](https://learn.microsoft.com/en-us/azure/frontdoor/understanding-pricing): directly verified $330/month Premium, European request/transfer rates and included WAF/edge Private Link. Do not substitute legacy Front Door Standard/classic meters.
5. [Azure Managed Redis pricing](https://azure.microsoft.com/en-us/pricing/details/managed-redis/) and [service overview](https://learn.microsoft.com/en-us/azure/redis/overview): current managed Redis family, one-node vs two-node HA, service-specific conditions and regional verification. Dynamic price cells showed `$-`; numerical rates above came from the Retail API, not those empty cells.
6. [Foundry Agent Service pricing](https://azure.microsoft.com/en-us/pricing/details/foundry-agent-service/) explicitly states the native prompt base-fee policy; dynamic tool/container price cells are not numerical evidence. [Copilot harness requirements/preview limitations](https://learn.microsoft.com/en-us/azure/foundry/agents/how-to/use-tools-skills-copilot-harness), [harness-specific region/model support](https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/limits-quotas-regions#microsoft-copilot-harness-preview), [function-tool execution](https://learn.microsoft.com/en-us/azure/foundry/agents/how-to/tools/function-calling) and [private Standard setup dependencies](https://learn.microsoft.com/en-us/azure/foundry/agents/how-to/virtual-networks) were reviewed on 2026-11-26. See [support design](support-agent.md) for precise support versus unresolved assumptions.
7. [SQL local vs zone redundancy](https://learn.microsoft.com/en-us/azure/azure-sql/database/high-availability-sla-local-zone-redundancy?view=azuresql), [Azure pricing calculator](https://azure.microsoft.com/en-us/pricing/calculator/): required final validation against the chosen region, subscriptions, offers and configuration.

**Next approval:** review the revised diagram and preview risk acceptance; the user has selected the Foundry Copilot prompt harness, not approved deployment. Confirm synthetic-only customer data, historical-data retention, reasoning-model/version/rate and network setup before final budget approval. MySQL remains priced; no standalone archive workflow is reinstated. Architecture/resource-list approval precedes IaC; a separate risk-acknowledged approval precedes any deployment or fault execution.
