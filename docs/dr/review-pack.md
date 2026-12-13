# DR review pack (for user review; nothing is implemented or drilled until explicit go-ahead)

Status: **draft for review**. Authoritative detail stays in `dr-plan.md`, `dr-drill-sop.md`, `dr-cost-estimate.md`, `client-simulator.md`, `implementation-backlog.md`, `cross-subscription.md`. This page consolidates targets, scope, measurement and decisions. Costs are list-price estimates, not quotes.

## 1. Scope

* Azure service group **`retail-store-bicep`**: `retailbcp01-private-rg`, `retail-shared-identity-rg`, and the AKS/ACA managed RGs (read-only members; managed RGs are not edited directly).
* Primary: Sweden Central, subscription <WORKLOAD_SUBSCRIPTION_ID> (Bicep lead). Terraform is currently deleted; it catches up after Bicep is validated.
* First drill target: **Norway East (non-paired)**, same subscription, separate RG (`<name>-dr-rg`). Paired track (Sweden South) is blocked until access is granted (section 7).
* Rules: no policy exemptions or exclusion tags, no Graph grants, no guests, no secrets in repo, payments stay mocked, `retail/auth.py` untouched.

## 2. Per-component RTO/RPO targets (to be proven by the drill)

| Component | Tier | RTO | RPO | Standby posture | Mechanism |
|---|---|---|---|---|---|
| Catalog (Cosmos DB) | 1 | <= 15 min | seconds (Session, bounded <15 min) | Second region, running | Cosmos multi-region, automatic failover |
| Web BFF (App Service) | 1 | < 2 min (automatic) | n/a | Small plan running | Front Door `web-dr` origin priority 2, 30 s probes |
| Orders API (AKS) | 1 | <= 15 min | n/a | 1 node running | Warm AKS, federated identity, ACR geo-replica |
| Payment mock (ACA) | 1 | <= 15 min | n/a | min replicas 1 | Warm |
| Orders/payments/outbox (SQL) | 1 | <= 15 min | <= 5 s (planned 0) | FG secondary | Failover group, scripted failover (auto grace >= 1 h) |
| Cart (Redis) | 1 | <= 15 min | cart loss accepted | Independent cache | Fresh cache in region 2 |
| Warehouse mgmt (Linux + PostgreSQL VMs) | 1 | <= 15 min | seconds (streaming replica) | ASR-replicated VM, warm network; PG standby | ASR + PG replication. Design owned by session 019ac5a9 |
| Profile (PostgreSQL + ACA) | 2 | <= 4 h | <= 5 min | GP cross-region replica; ACA at 0 | Replica promote |
| Order history (MySQL + History app) | 2 | <= 4 h | none (static data) | App stopped | Reload versioned dataset, checksum |
| Fulfillment (Service Bus + Functions) | 2 | <= 4 h | 0 (SQL outbox is truth) | Functions stopped; SB created on demand | Recreate namespace, republish outbox, reconcile receipts |
| Loyalty (Windows/IIS/.NET/SQL VMs) | 2 | <= 4 h | lowest feasible (ASR ~ minutes; SQL log shipping/AG) | ASR-replicated, off | ASR failover after Tier 1. Design owned by 019ac5a9 |
| ACR, Key Vault, private endpoints/DNS | 1 (enabler) | with Tier 1 | images in sync; secrets re-sync | Replica / secondary vault | ACR geo-replica; Key Vault secondary and sync |
| Shared identity (UAMIs in `retail-shared-identity-rg`) | 1 (enabler) | with Tier 1 | n/a | Same UAMIs, federated credential per AKS issuer | Resource-scoped RBAC in DR RG |
| Foundry support copilot | 3 | <= 8 h | none | IaC redeploy | Redeploy + model deployment, quota check |

Known gaps: SQL automatic failover cannot meet 15 min unattended (scripted instead); Cosmos RPO is "typically seconds", not guaranteed zero; Chaos cannot take a whole region down (simulated by composition); VM tiers unverified until designs land.

## 3. Failover order

Tier 1: freeze -> SQL FG failover -> Cosmos priority -> verify warm AKS/ACA/web and WMS ASR failover -> Front Door shift -> **T1**. Tier 2: PG promote -> create Service Bus, start Functions, replay outbox -> MySQL reload -> loyalty ASR failover -> **T2**. Failback: same order, Tier 1 first. Full steps in `dr-drill-sop.md` section 6 and 8.

## 4. How actual RTO/RPO is measured

The Playwright simulator (ACI, in a third location or Norway East-independent so it survives the drill) is the probe. It writes UTC timestamps to the evidence file; operators write step timestamps in the drill log.

| Metric | Definition | Source |
|---|---|---|
| T0 | Failover decision timestamp, operator-recorded | Drill log |
| Last-good (LG) | Last successful Tier 1 probe before first failure | Simulator |
| RTO1 | First sustained success (3 consecutive, 5 s probes) of catalog browse AND place-order after T0, minus T0 | Simulator |
| RTO2 per component | First success of profile read/write, history list, fulfillment receipt, loyalty page, WMS probe, minus T0 | Simulator (30 s probes from T1) |
| RPO SQL | Max committed order timestamp on old primary minus max on new primary; plus count of simulator order IDs acknowledged but absent | SQL query + simulator ledger |
| RPO Cosmos | Last catalog write marker (simulator-written canary doc every 5 s) missing after failover | Canary ledger |
| RPO PG / WMS | Canary row timestamps, replica lag at T0 (`pg_stat_replication`/replica lag metric) | Query + metrics |
| Fulfillment loss | Paid orders without receipt over time; must reach 0 | Reconciliation script |
| Replication lag | SQL FG, Cosmos, PG, ASR RPO metrics sampled every minute pre/post | Azure Monitor |
| Failback | Same metrics with failback T0' | Same |

Pass: RTO1 <= 15 min (30 min ceiling), RTO2 <= 4 h, zero lost acknowledged paid orders, RPO within the table.

### Results template

| Component | Tier | Target RTO | Measured RTO | Target RPO | Measured RPO | Evidence link | Pass/Fail | Notes |
|---|---|---|---|---|---|---|---|---|
| (one row per section 2 line, failover and failback) | | | | | | | | |

Also record: timeline of T0/T1/T2, simulator error rate per phase (before/during/after), cost actual vs ceiling, defects, follow-ups.

## 5. Chaos Studio experiments (summary; detail in SOP section 5)

`Microsoft.Chaos` is already registered on subscription <WORKLOAD_SUBSCRIPTION_ID> (done by the user); only target onboarding with resource-scoped roles remains at drill prep. C1 AKS pod faults (non-Chaos-Mesh approach: local accounts stay disabled), C2 node VMSS shutdown, C3 web restart plus Front Door failover timing, C4 Service Bus entity disable, C5 Redis fault if supported, C6 Cosmos region offline, C7 SQL FG failover, C8 NSG block. VM faults for WMS/loyalty (VM shutdown service-direct fault) to be added after design. Region loss is simulated by composing C6+C7+C8 + stopping primary compute + disabling primary origin.

## 6. Implementation steps

1. Bicep (lead): secondary network/DNS, SQL FG, ACR replica, Cosmos region and auto-failover, Front Door `web-dr` origin, secondary Key Vault, warm Tier 1 compute, then Tier 2 pieces; VM modules and ASR vault from session 019ac5a9. `dr` param and modules already exist in `infra-bicep` (flags off by default, build-validated only).
2. Terraform parity: Cosmos second region done; remaining modules mirror Bicep (secondary network, FG, ACR, Front Door origin, VM/ASR) after Bicep is proven.
3. Needs: Norway East quota (0/100 vCPU used, OK), Owner already held (`Microsoft.Chaos` already registered); Sweden South needs an access request.

## 7. Sweden South access request (draft, not filed)

> Subject: Request access to Sweden South for subscription <WORKLOAD_SUBSCRIPTION_ID>-... (and <HUB_SUBSCRIPTION_ID>-...)
> We run a DR validation for an internal retail demo with primary in Sweden Central and need Sweden South as the paired secondary region. Please enable Sweden South for the above subscriptions for: AKS, App Service, Container Apps, Cosmos DB, SQL Database, PostgreSQL/MySQL Flexible Server, Service Bus Premium, Azure Cache for Redis, ACR, Key Vault, Storage, Front Door private origins, Virtual Machines and Site Recovery. Workload is non-production, private-only, within MCAPSGovDeployPolicies, no exemptions. Expected footprint: under 20 vCPU, about one week. If access is denied, we record the paired track as blocked.

## 8. Approvals, window, cost, rollback

* Gates G1 to G7 in SOP (pre-check, baseline, chaos, failover T1/T2, mid-point, failback, sign-off). Approver names: **pending**.
* Window: prep + 24 h on secondary + failback, about 3 working days: **pending**.
* Cost: standby about USD 600-800/month (warm Tier 1 + PG replica; Service Bus on demand), drill week about USD 150-200 extra plus ~45 Service Bus; VM/ASR costs to be added after design. Proposed ceiling: **USD 1,000 for the drill month**, pending confirmation. Budget alert at 80%.
* Abort/rollback: data-integrity mismatch, unexpected public exposure, policy non-compliance, cost over ceiling, error rate > 5% unexplained. Before the SQL FG failover, rollback = Front Door back to primary; after it, run failback.

## 10. Region options (read-only research, sub <WORKLOAD_SUBSCRIPTION_ID>, 2026-12-02)

**Key finding (corrects earlier "Norway East has free quota"):** quota counters show 0/100 vCPU, but the compute SKU API reports every VM size in Norway East (881), Poland Central (1061) and Germany West Central (1342) as `Location: NotAvailableForSubscription`; Sweden Central has 1,052 unrestricted. Subscription <HUB_SUBSCRIPTION_ID> is also restricted in Norway East. VM-backed services (AKS nodes, WMS/loyalty VMs, ASR targets) cannot be created in any candidate secondary until a subscription-scoped region/SKU access request is granted. App Service, Container Apps, SQL, Cosmos, Redis etc. are separate capacity checks and appear listed. Verify with a what-if/real create only at go-ahead.

| Check | Norway East | Poland Central | Poland South | Germany West Central |
|---|---|---|---|---|
| Visible to subscription | Yes | Yes | **No** (not in locations; no RP lists it) | Yes |
| Azure pair of Sweden Central? | No (pair: Norway West, restricted) | No (unpaired) | No | No (pair: Germany North, restricted) |
| AZs | 3 | 3 | n/a | 3 |
| AKS, ACA, App Service/Functions, SQL, Cosmos, PG/MySQL Flexible, Redis (both), Service Bus, ACR, Key Vault, Storage, Log Analytics, Private Link, RSV/ASR, Cognitive Services listed | Yes | Yes | No | Yes |
| VM / AKS node SKUs (D2as/D2s/D4s/D2ds/D4ds v5) | **Restricted** | **Restricted** | No | **Restricted** |
| gpt-5.1 (v2025-11-13) | GlobalStandard, GlobalProvisioned, Batch (no regional Standard) | + DataZoneProvisioned | No | + DataZoneProvisioned |
| SQL capability status | Visible (check) | Available | No | Visible (check) |
| Front Door, Chaos | Global (Front Door); Chaos RP lists no regions, so it targets in-region resources and experiments sit in a supported Chaos region | same | - | same |
| Cross-region replica/geo-replication from Sweden Central | Valid (none need pairing; GRS/GZRS/PG geo-restore are pair-only) | Valid, same | Not possible | Valid, same |
| Latency from Sweden Central (typical, unmeasured) | lowest | moderate | n/a | moderate |
| Residency | EU/EEA | EU/EEA | n/a | EU/EEA, in the EU Data Boundary |
| Go/No-go | **Go after VM SKU access** | **Go after VM SKU access** (SQL fully available, DataZone model options) | **No-go** | **Go after VM SKU access** |

Poland Central primary + Poland South DR: **No-go.** Poland South is invisible to both subscriptions and not listed as a pair of Poland Central (Poland Central is unpaired), so the two cannot be a pair or be targeted. Using Poland Central as primary would also mean redeploying everything for no resilience gain. Keeping Sweden Central primary is far lower risk, since it is fully unrestricted (all SKUs, regional gpt-5.1 Standard).

**Live probe (2026-12-02, throwaway RGs, deleted; verified none remain):** `az aks create` with node SKU Standard_D2as_v5 failed in **both** Germany West Central and Norway East with `BadRequest: The VM size of Standard_D2as_v5 is not allowed in your subscription in location '<region>'` (https://aka.ms/aks/quotas-skus-regions). `az vm create` for D2s_v5/D4s_v5 in Germany West Central also failed at validation (Azure CLI crashed with "content for this response was already consumed", so no clean ARM text, but it matches the SKU API restriction). Nothing was allocated. This is a subscription-level SKU/region restriction, not transient capacity: it needs the access request (section 7 text, regions Germany West Central, Norway East, Poland Central, sizes D2as/D2s/D4s/D2ds/D4ds v5), not a retry. Both regions behave the same, so Germany West Central is not better than Norway East on access.

**Substitute VM SKUs (checked 2026-12-02):** none. In Germany West Central (1,342 VM SKUs), Norway East (881) and Poland Central (1,061), 0 are usable for <WORKLOAD_SUBSCRIPTION_ID>: every SKU of every family and generation carries `Location: NotAvailableForSubscription` (the whole region is closed to compute for this subscription, not just the v5 sizes). Substituting Dv4/Dv6/Dasv6/Ddsv5/Bs/Es/Fsv2 therefore does not help, and no probe create was attempted since validation cannot pass. The only fix is the access request. IaC: the AKS node size is hard-coded (`vmSize: 'Standard_D2as_v5'`, `infra-bicep/modules/workload.bicep:1140`) and must become a parameter (`dr.aks_vm_size`) before a substitute can be used in the secondary; this is a backlog item once access or a different region is decided. Sweden Central remains the only region with usable compute (1,052 unrestricted SKUs), so a same-region or ACI/App Service-only DR fallback is the contingency if access is denied.

**Recommendation:** keep Sweden Central primary. Secondary order: Norway East (plan of record, closest, same cost profile) with Germany West Central as the fallback and Poland Central as the third choice; all three need the same subscription-scoped VM/region access request (same text as section 7, with the region names replaced). Sweden South remains blocked. Spot-check pricing/policy allowed-locations for the chosen region at go-ahead.

Caveats: provider-location and SKU APIs show offering, not live capacity; PG/MySQL SKU-level capability and replica eligibility were only coarsely checked; latency figures are not measured; Chaos fault support per region is unchanged.

## 11. Reference tools

Analysis inputs only; their source is not copied into this repo, only links and any generated reports.

* Well-Architected Reliability Assessment (WARA): https://github.com/Azure/Well-Architected-Reliability-Assessment
* Azure region selection: https://github.com/Azure/AzRegionSelection

## 9. Open decisions for the user

1. Go-ahead to implement DR (not given; nothing will be deployed).
2. Drill window and approvers/on-call names.
3. Cost ceiling (proposed USD 1,000 for the drill month).
4. Confirm Service Bus on-demand (no always-on Premium) and PostgreSQL GP + cross-region replica.
5. Approve filing the Sweden South access request (subscription-scoped only).
6. ~~Approve `Microsoft.Chaos` registration~~ Resolved: user registered `Microsoft.Chaos` on <WORKLOAD_SUBSCRIPTION_ID> (prep step dropped; verify at pre-check).
7. Simulator sign-in via device-code for synthetic members at ~8 h re-auth, and ACI as the probe host.
8. Browser engine for the simulator (Chromium via Edge channel vs Firefox download).

- Backup and ASR plan with implementation status: [docs/backup-asr-plan.md](../backup-asr-plan.md)
