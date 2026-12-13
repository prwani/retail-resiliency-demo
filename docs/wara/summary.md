# WARA assessment – retail-store-bicep (Sweden Central)

Run date: 2026-12-02. Tool: PowerShell module `wara` 1.0.6 (as published, unmodified), read-only. Tool source: https://github.com/Azure/Well-Architected-Reliability-Assessment (not copied into this repo; only generated outputs and our analysis are kept here).
Scope: subscription `<WORKLOAD_SUBSCRIPTION_ID>`, resource groups `retailbcp01-private-rg`,
`retail-shared-identity-rg`, `MC_retailbcp01-private-rg_retailbcp01-aks_swedencentral`,
`ME_retailbcp01-aca_retailbcp01-private-rg_swedencentral`. Terraform subscriptions are not touched.

**State at collection:** the environment had been resumed (all VM tiers, AKS, ACA apps, PostgreSQL and MySQL running,
Front Door `/` and `/healthz` returned 200 per the resume session). `retailbcp01-runner` VM and the simulator ACI were
left stopped. So the findings below are **not** attributable to the earlier pause, except where noted for the runner.

## Files (docs/wara/)

| File | Purpose |
|---|---|
| WARA collector JSON, analyzer XLSX and run logs | **Local-only, not in the repo** (they contain subscription/tenant IDs); see `README.md` |
| `summary.md` | This file |

## Tool issues (recorded, not worked around)

1. **Resource-group filter not honored.** `Start-WARACollector -ResourceGroups <4 full RG IDs>` was accepted
   (`scriptDetails` lists the 4 RGs) but the output still holds the whole subscription (387 analysis rows; 252 in our 4 RGs;
   the rest are `rg-agent365-complexagent`, `rg-a365-foundry-agent`, `rg-demoaas-opzf-3178`, etc.). This summary counts **only the 4 in-scope RGs**.
   The workbook was not edited; filter column E (`resourceGroup`) to reproduce.
2. **`Start-WARAReport` (PowerPoint/Word) did not run:** `Clipboard History is enabled. Please disable Clipboard History before running this script.`
   (`3_wara_reports_generator.ps1:58`). It needs a Windows setting change on the user's machine, so it was not attempted. No PPTX was produced.
3. Interactive auth: `Connect-AzAccount` hangs on WAM; device-code login was used.
4. Collector log has many "No recommendation found for …" lines (extensions, Logic Apps in other RGs, Front Door WAF policy, AKS VMSS); informational.

## Findings by severity / pillar (in-scope: 252 rows)

High 86, Medium 114, Low 52. All WARA-APRL findings map to the **Reliability** pillar (categories below).

| Category | High | Medium | Low |
|---|---|---|---|
| High Availability (zones, redundancy) | 65 | 24 | 4 |
| Disaster Recovery (geo backup, replicas, failover) | 6 | 23 | 6 |
| Monitoring and Alerting | 6 | 42 | 30 |
| Scalability | 4 | 13 | 3 |
| Other best practices | 4 | 11 | 9 |
| Service upgrade/retirement | 1 | 1 | 0 |

(Rows are per resource: 17 Private DNS zones and 15 NSGs each repeat a finding.)

### Highest-impact findings, with impacted resources

| Sev | Finding | Resources |
|---|---|---|
| High | No zone redundancy / HA | PostgreSQL `retailbcp01-profiles`; MySQL `retailbcp01-history`; Cosmos `retailbcp01-catalog` (AZ off); Azure SQL `retailbcp01-sql`/`orders`; Redis Enterprise `retailbcp01-cart`; Service Bus `retailbcp01-bus` (no AZ/autoscale); ACA env `retailbcp01-aca`; App Service plans `retailbcp01-web-plan`, `retailbcp01-flex-plan`; ACR `retailbcp01acr`; storage `retailbcp01func`, `retailbcp01vmpkg` |
| High | DR: no geo-backup/read replica/failover group | MySQL `history` (GRS backup off, no replica), PG `profiles` (read replica), SQL `retailbcp01-sql` (failover group + endpoints), ACR (no geo-replication), Site Recovery vault `retailbcp01-vm-rsv` |
| High | AKS `retailbcp01-aks`: Free tier, no cluster autoscaler, no dedicated/isolated system pool, no AZ, probes/replicas/topology spread, monitoring off, in-tree PVs, quota; VMSS `aks-system-*` no auto-repair/zone balance | AKS + node VMSS |
| High | VM disks not zone-aligned; old image | `lysql`, `lyw0`, `runner`, `wmsapp`, `wmsdb` disks; `lyw0` image SKU |
| High | Key Vault API versions < 2026-02-01 retiring | `retailbcp01-lykv`, `-vault`, `-wmskv`, `-wmsrk` |
| High | Foundry/AOAI: no multi-region/global-provisioned/overflow | `retailbcp01-foundry` |
| High | Classic Front Door flagged; WAF monitoring | `retailbcp01-edge` (WARA flags profile; confirm it's Standard/Premium) |
| High | Private DNS zones not linked in 2+ regions | 17 zones (`privatelink.*`, `orders.retail.internal`) |
| High | Function/App Service/NAT monitoring gaps; zone-redundant NAT | `fulfillment`, `history`, `web`; `retailbcp01-runner-nat` |
| Medium | VMs: no Flex VMSS, no Boost/Scheduled Events/AccelNet, no DR capacity reservation | 5 VMs |
| Medium | Diagnostics/alerts missing: NSG(15), ACR, Cosmos health, Recovery Services alerts, VNet flow logs | various |
| Medium | Function app hygiene (warmup, runtime, logs storage) | 3 function sites |
| Medium | Retirements: App Insights ikey -> connection string; HTTP Data Collector API | `retailbcp01-insights`, `retailbcp01-logs` |

## Relation to DR tiers

| Tier | Services (from WARA inventory) | Gaps vs target |
|---|---|---|
| Tier 1 (catalog, order, WMS; RTO <= 15 min) | Cosmos `catalog` (single-region AZ off), SQL `orders` (no zone redundancy, no failover group), WMS VMs `wmsapp`/`wmsdb` (single VM, non-zone-aligned disks, Site Recovery with static-IP warning, no capacity reservation), Service Bus, Redis cart, AKS Free tier/no AZ, Front Door | **Not achievable at 15 min today** without a secondary region: no failover group, no Cosmos multi-region/AZ, no geo-replicated ACR, no read replicas |
| Tier 2 (profile, history, fulfillment, loyalty; RTO <= 4 h) | PG `profiles`, MySQL `history` (no HA, no GRS backup), function/ACA apps, storage `func` | 4 h is feasible only via geo-restore; GRS backup is off on MySQL and no cross-region restore on the vault, so enable these first |

## Expected findings (policy constraints / pause)

- **Policy-driven (MCAPSGovDeployPolicies, private networking):** Private DNS zone findings (17 zones, regional links); NAT-gateway/outbound findings; private endpoints everywhere (public access off hinders some checks); NSG diagnostic/flow-log gaps arise from locked-down private-only layout. Zone/cross-region options can also be limited by policy and Sweden Central capacity, validate before changing.
- **Demo-cost design choices (not policy):** single-region, non-HA/non-zonal databases, Free-tier AKS, Basic/single-instance SKUs, Flex plan without autoscale.
- **Pause:** only `retailbcp01-runner` (VM) and simulator ACI were stopped; their findings (NAT monitoring, VM Insights, disks) are partly artifacts. No other finding depends on the pause.
- **Not applicable to this workload:** findings against out-of-scope RGs in the raw files.

## Top 10 recommended actions

1. Enable zone-redundant HA + GRS backup on MySQL `history` and PG `profiles` (Tier 2: also cross-region read replica/geo-restore runbook).
2. Create an Azure SQL failover group for `retailbcp01-sql` (orders) and switch apps to the listener endpoint (Tier 1).
3. Add a second region for Cosmos `catalog` and enable AZ (Tier 1); document failover priority.
4. Move AKS to Standard tier, enable cluster autoscaler, zone spread (3 zones), PDBs, probes, replicas >= 2, topology spread, enable Container Insights.
5. Enable zone redundancy: Service Bus (Premium), Redis Enterprise, ACA env, App Service plans, ACR (+ geo-replication), storage (ZRS/GRS).
6. WMS VMs: zone-align or redeploy across zones/Flex VMSS, verify Site Recovery config (static IPs, cross-region restore), consider capacity reservation in DR region.
7. Key Vault: move clients to API >= 2026-02-01, enable diagnostic logs, back up keys.
8. Foundry/AOAI: Global Standard + secondary region/overflow deployment and AOAI monitoring.
9. Monitoring: diagnostics for NSGs/ACR/Key Vault/Front Door WAF, VM Insights, alerts on Cosmos/DNS/NAT, App Insights connection strings, Logs ingestion API.
10. Private DNS: link zones to the DR-region VNet and review TTLs for the 15-minute RTO; confirm Front Door tier (non-classic) and health probe endpoints.

## Notes

- Findings are Azure Proactive Resiliency Library based and are not validated by workload owners; the Excel "Reviewed" status is the tool default.
- Raw tool output (with subscription/tenant IDs) is kept locally and git-ignored; this report uses placeholders such as `<WORKLOAD_SUBSCRIPTION_ID>`.
