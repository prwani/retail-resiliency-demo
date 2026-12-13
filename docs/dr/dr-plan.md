# DR plan

Phase 1 design. Bicep (`infra-bicep`, sub `<WORKLOAD_SUBSCRIPTION_ID>`) leads; Terraform parity follows
([backlog](implementation-backlog.md)). Primary: Sweden Central. Secondary is parameterized
(`secondaryRegion`, `secondaryProfile = paired | nonpaired`). See [README](README.md) for tracks and decisions.

## 1. Scope, targets, strategy (tiered, revised)

Business priority: **catalog browsing and placing an order must be available with the lowest RTO and RPO.** Profile, order history and
order fulfillment need the lowest RPO but tolerate a higher RTO. Pattern: **Tier 1 warm/active standby, Tier 2 continuous data replication with cold compute.**

| Tier | Scope | RPO target | RTO target | Standby posture |
|---|---|---|---|---|
| **1** | Catalog (Cosmos), place-order path: web BFF, AKS orders API, payment mock (ACA), SQL orders/payments/outbox, Redis cart, ACR, Front Door | SQL <= 5 s typical (async FG; 0 on planned failover); Cosmos typically seconds (Session, bounded < 15 min); cart: loss accepted | **<= 15 min** (scripted), Front Door web failover < 2 min automatic | Compute **running** in secondary (min size); data replicated continuously; secondary Front Door origin priority 2 |
| **2** | Profile (PostgreSQL + profile ACA), order history (MySQL + History app), order fulfillment (Service Bus + Functions) | PostgreSQL <= 5 min (cross-region replica); orders/fulfillment 0 (SQL outbox is the source of truth, Service Bus is rebuilt); history none (static dataset reload) | **<= 4 h**, started only after Tier 1 is restored | Data replicas run; compute (ACA profile, History, Functions) deployed but stopped/scaled to zero; Service Bus created at failover |
| 3 | Foundry support copilot | none | <= 8 h | IaC redeploy |

Tier 1 targets are targets to be proven (and likely tightened or relaxed) by the drill. The honest floor on RTO: SQL FG manual failover plus
AKS orders pod readiness plus DNS/endpoint propagation; automatic SQL failover has a minimum 1 h grace period, so Tier 1 uses a
**scripted near-automatic** failover (alert-triggered runbook, human approval optional) rather than platform auto-failover for SQL.
Cosmos can use service-managed automatic failover (`enableAutomaticFailover`).

### Service to tier map

| Service / datastore | Tier | Standby |
|---|---|---|
| Cosmos DB (catalog) | 1 | Second region, running, auto-failover enabled |
| SQL `orders` (orders, payments, outbox, receipts) | 1 | Failover group secondary, running |
| Web BFF (App Service) | 1 | Running small plan in secondary, Front Door origin priority 2 |
| AKS orders API | 1 | Running 1 node, workload identity federated to secondary issuer |
| Payment mock (Container Apps) | 1 | Running min 1 |
| Redis cart | 1 | Independent running cache, cart loss accepted |
| ACR | 1 | Geo-replica (needed to start pods) |
| Front Door + WAF | 1 | Second origin, 30 s probes |
| Service Bus | 2 | **Not replicated**; recreated at failover (see decision below) |
| Functions (fulfillment) | 2 | Deployed, stopped |
| PostgreSQL + profile ACA | 2 | GP cross-region replica running; ACA scaled to 0 |
| MySQL + History app | 2 | Reload from versioned dataset; app stopped |
| Foundry / support | 3 | IaC redeploy |
| Warehouse management system (Linux + PostgreSQL VMs; designed in session 019ac5a9) | **1** (lowest RTO/RPO) | Azure Site Recovery replicated VMs with warm/pre-created target network; PostgreSQL via native streaming replication |
| Loyalty (Windows/IIS/.NET/SQL VMs; designed in session 019ac5a9) | **2** (higher RTO accepted) | Azure Site Recovery, failed over after Tier 1 |

VM components use Azure Site Recovery (ASR) in both tiers; their detailed design is owned by session 019ac5a9. Failover order: WMS joins Tier 1 (step 4 area), loyalty joins Tier 2 (after PG promote).

## 2. Component inventory and strategy

Inventory identical in Bicep and Terraform unless noted (sources: `infra-bicep/modules/workload.bicep`, `infra/*.tf`).

| Component | Current | DR strategy | Meets target? |
|---|---|---|---|
| AKS (orders API) | Free tier, private API, workload identity, **local accounts disabled**, 1-2 D2as_v5 | Deploy cluster in secondary from IaC (0 user nodes / stopped), new federated credential per cluster OIDC issuer, images from geo-replicated ACR, internal LB with per-region `orders.retail.internal` zone | Yes (RTO dominated by node start + rollout, est. 30-45 min) |
| App Service web (BFF) + History | Shared P0v3 Linux plan, VNet integrated, public disabled, PE | Second plan/sites in secondary VNet, PE, deployed via IaC + package; started at failover; Front Door second origin | Yes |
| Functions (fulfillment) | Flex FC1, Python 3.12, LRS storage | Redeploy to secondary with its own storage account; start after SQL and Service Bus are promoted | Yes |
| Container Apps (payment, profile) | Internal env, Consumption, min1/max2 | Secondary environment + apps, scaled to 0 until failover; images from ACR replica | Yes |
| Azure SQL `orders` S0 | Entra-only, PE | **Auto-failover group** (planned failover for the drill; forced for loss). Secondary S0 about USD 12/mo. Listener behavior with private endpoints and private DNS must be pre-checked | Yes (RPO <= 5 min async) |
| Cosmos DB | Session consistency, Continuous7Days, local auth disabled, 400 RU | Add secondary region (single-write, manual failover priority change); PE + DNS record per region | Yes |
| PostgreSQL 16 (profile) | B1ms, delegated subnet, Entra-only, **no replica support on Burstable** | Option 1 (recommended for the drill): move to General Purpose, cross-region read replica (works in any region), promote at failover. Option 2: scheduled logical dump + restore (RPO hours). Geo-restore only reaches the pair and requires geo-redundant backup chosen at creation | Option 1 yes; Option 2 misses RPO 15 min |
| MySQL 8.4 (history) | B1ms, delegated subnet, AAD only | Rebuild from the versioned synthetic dataset (250k rows, logical sha256 in `docs/volume-data.md`); RPO nil, RTO hours. Replica needs General Purpose and is not recommended | Yes (tier 3) |
| Managed Redis | Balanced_B1, PE | Independent cache in secondary; carts (30 min TTL) lost on failover by design. Active geo-replication unsupported on B0/B1 and needs creation-time enablement | Accepted loss |
| Service Bus Premium | 1 MU | **Revised (Tier 2):** do not replicate. Orders live in SQL (outbox + receipts), so fulfillment can be rebuilt by republishing; recreate the secondary Premium namespace at failover (minutes via IaC, billed only for the drill) and reconcile. Saves about USD 680/mo. Geo-Replication stays an option only if message-level RPO 0 is demanded | Yes for Tier 2 RPO 0 via SQL; RTO <= 4 h | **Geo-Replication** (any region pair, metadata + data, sync mode RPO ~0, active/passive; PE config not replicated; cannot be combined with Geo-DR). Option 2: Geo-DR metadata only plus outbox reconciliation. Secondary namespace doubles the dominant cost | Option 1 yes; Option 2 needs reconciliation |
| ACR Premium | Public disabled | Geo-replication to secondary (any region), PE per replica; images pushed once via `az acr build` | Yes |
| Key Vault | Mock merchant signing key, OIDC client secret | Paired: automatic replication within the pair. Non-paired: separate vault; secrets copied by an authorized identity script that never prints values (or the mock key regenerated). Vault soft-delete + purge protection stay on | Yes |
| Storage (Functions, misc) | Standard_LRS | Separate secondary account; GRS/GZRS exists only to the pair, not needed since content is redeployable | Yes |
| Front Door Premium + WAF | Global, private-link origin, cache off, Azure DNS CNAME | Add secondary origin group member (priority 2, `/healthz` probe); approve Private Link for the secondary web PE. No DNS change | Yes |
| Foundry (account, model, agent) | `support_enabled=false`, Bicep deployment complete | Redeploy account + model in secondary via IaC. Agent definitions and conversations are not replicated; recreate by script. Support copilot is tier 3 | Partial (tier 3) |
| Identities | 6 UAMIs (8 in TF), shared `retail-mysql-directory` | UAMIs are global-ish ARM objects: reuse the same UAMIs in both regions. SQL/MySQL principals use client-ID SIDs and PostgreSQL uses object-ID mappings, so no database re-bootstrap. New federated credentials for the second AKS | Yes |
| Private endpoints / DNS | 11 PEs, 13 privatelink zones + `orders.retail.internal` | Link secondary VNet to the global privatelink zones, add per-region PE records; per-region `orders.retail.internal` zone with same name, linked only to its VNet | Yes |
| Observability | Log Analytics, App Insights, policy-managed diagnostics | Secondary workspace (or same workspace, cross-region ingestion) plus DINE policy diagnostics; DR dashboard and workbook | Yes |
| Chaos Studio | `Microsoft.Chaos` NotRegistered | Register provider (approval); experiments live in Sweden Central/West Europe | n/a |

### Components that cannot meet the target as-is

* **PostgreSQL B1ms**: no replica; needs General Purpose (about +USD 125-150/mo per server) or accept RPO hours.
* **Redis B1**: no geo-replication; accept cart loss.
* **Service Bus**: sync geo-replication costs a second Premium MU (about USD 680/mo); the cheaper alternative needs reconciliation because messages already marked published could be lost.
* **Foundry agents**: not replicated; manual recreation.
* **AKS Chaos Mesh**: unusable while local accounts are disabled.
* **Chaos regional fault**: no Chaos fault takes down a whole region.

## 3. Secondary-region comparison

| Aspect | Track A paired: Sweden South | Track B non-paired: Norway East |
|---|---|---|
| Availability | Not listed by any resource provider in either subscription; restricted, access request needed. Service coverage unverified | Available: AKS, Service Bus, Cosmos (AZ), Managed Redis, Storage, PG/MySQL. 3 AZs. 0/100 vCPU used |
| Latency (from SwC) | Low (same country), unverified | < 10 ms in prior art ([prototype](https://github.com/prwani/multi-region-nonpaired-enterprise-prototype)) |
| SQL, Cosmos, SB geo-rep, ACR, PG/MySQL replicas | Same capabilities; none require pairing | Same |
| Key Vault replication | Automatic | Manual secret sync |
| GRS/GZRS, PG geo-restore | Available (pair only) | Not available |
| Platform rollout/recovery priority | Pair recovery prioritization | None |
| Price | Service Bus Premium about USD 1.21/h (vs 0.93 Norway East/SwC); D2as_v5 USD 0.12 (vs 0.123 NE) | D2as_v5 USD 0.123 (33% above SwC USD 0.092) |
| Chaos experiments | Not supported region for experiments; experiments live in SwC/West Europe | Same |
| Policy | MCAPSGov applies; allowed-locations not yet verified | Same, must be verified |

Fallback non-paired regions: Germany West Central (pair Germany North), North Europe (pair West Europe); both have quota 0/100 used.

## 4. Network design

* Primary VNet 10.40.0.0/16 (see `workload.bicep`). Secondary: 10.41.0.0/16 (Norway East) or 10.42.0.0/16 (Sweden South), identical subnet layout offsets, pod CIDR 10.245.0.0/16, service CIDR 10.251.0.0/16, **no overlap** with primary.
* Global VNet peering primary <-> secondary (needed for PG replica, SQL FG, runner bootstrap).
* Private DNS: link secondary VNet to all 13 privatelink zones; PE records created per region; `orders.retail.internal` duplicated per region.
* Front Door private-link origins to both web apps. No public data-plane surface added.
* A secondary-region runner (peered VM or reachable runner) performs private data-plane bootstrap.

## 5. Identity and secrets

Same UAMIs both regions; role assignments scoped to resource groups; Entra-only DB auth stays; no secret in repo, chat or logs. Key Vault per Section 2. Chaos experiment identities get only resource-scoped roles on lab RGs. No Graph grants, no guests.

## 6. Failover order (tiered)

**Tier 1 first (target RTO <= 15 min):**
1. Gate; brief write freeze (flag on web, WAF rule). Skip freeze for unplanned loss.
2. SQL failover group failover (planned: no loss; unplanned: forced, record RPO).
3. Cosmos failover priority change (or automatic).
4. Secondary Tier 1 compute is already running: verify orders API reaches the SQL FG listener, scale up if needed (AKS 1 to 2 nodes, ACA payment).
5. Front Door: secondary origin takes traffic automatically when the primary probe fails; for a drill, disable the primary origin.
6. **T1 declared** after simulator Tier 1 smoke passes (browse, add to cart, checkout, order visible). Measure Tier 1 RTO/RPO.

**Tier 2 second (target RTO <= 4 h, after T1):**
7. PostgreSQL promote replica (verify Entra admin and mapping), start/scale profile ACA.
8. Create Service Bus Premium in secondary (IaC) with PE/DNS; start Functions; outbox relay republishes; reconcile every paid order without a fulfillment receipt (idempotent via receipts).
9. Rebuild MySQL history from the dataset, verify checksum, start History app.
10. **T2 declared** after Tier 2 simulator checks. Measure Tier 2 RTO/RPO per component.

Failback is the reverse and Tier 1 again goes first: SQL FG reverse, Cosmos priority back, primary compute warm, Front Door origin back; then PG new replica/promote, Service Bus recreate, MySQL reload.

(Detail of the former single-sequence order retained below for reference.)

1. Gate: approval, freeze writes (put web in maintenance via flag, Front Door deny/WAF rule).
2. Drain outbox; confirm Service Bus queue depth zero or record it.
3. SQL failover group planned failover.
4. Cosmos failover priority change.
5. PostgreSQL promote replica (verify Entra admin and mapping).
6. Rebuild MySQL history from dataset; verify checksum.
7. Service Bus promote (geo-replication) or activate secondary namespace.
8. Fresh Redis.
9. Start compute: AKS and Container Apps, then Functions (after SQL + SB ready), then web and History.
10. Front Door: raise secondary origin priority, disable primary origin.
11. Validate, reconcile outbox vs paid orders vs fulfillment receipts, release freeze.

Failback is the reverse: re-seed primary from the secondary (SQL reverse failover group direction, Cosmos priority back, PG new replica then promote, MySQL reload, Service Bus reverse replication), repeat the same gates.

## 7. Application invariants relied on

From `docs/application-contracts.md`: SQL owns orders, payments, outbox and receipts; paid + outbox insert is atomic; outbox relay lease 15 s, duplicates possible and consumer idempotent via receipts; pending reservations do not auto-expire (reconcile after failover); Redis carts TTL 30 min; profile and history failures degrade views, not checkout; payments remain mocked.

## 8. Unverified assumptions (pre-check in SOP)

Chaos cross-region targeting; SQL FG listener with private endpoints; Cosmos PE per-region DNS; PG private-access cross-region replica with Entra-only auth; Sweden South service coverage; allowed-locations policy; Redis pricing rows; D2ds_v5 PG price.
