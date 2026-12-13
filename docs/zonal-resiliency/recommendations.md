Source: WARA assessment in [../wara/summary.md](../wara/summary.md). Chaos experiments: [chaos/summary.md](chaos/summary.md).

# Zonal resiliency recommendations (WARA, Sweden Central)

Source: WARA run of 2026-12-02 (`WARA-File-2026-12-02-13-20.json`, in-scope RG rows only) plus a live read-only
inventory taken the same day. Scope: Bicep workload in subscription `<WORKLOAD_SUBSCRIPTION_ID>`, Sweden Central.
Costs are rough monthly list-price estimates (USD), for ranking only.

## Live zonal state (before changes)

| Resource | State |
|---|---|
| 5 VMs (`lysql`, `lyw0`, `runner`, `wmsapp`, `wmsdb`) | No availability zone (regional/non-zonal) |
| AKS `retailbcp01-aks` | Free tier, 1 system pool, 2 nodes, no zones, no autoscaler |
| PostgreSQL `profiles` / MySQL `history` | B1ms Burstable, HA disabled (zone 2 / zone 1) |
| Azure SQL `orders` | S0, not zone redundant |
| Cosmos `catalog` | Single region, not zone redundant |
| Redis (Managed) `cart` | Balanced_B1, HA disabled |
| Service Bus `bus` | Premium, **already zone redundant** (WARA finding is a false positive) |
| App Service plans `web-plan` P0v3, `flex-plan` FC1 | Not zone redundant |
| ACA env `retailbcp01-aca` | Not zone redundant |
| ACR `retailbcp01acr` (Premium) | Zone redundancy disabled |
| Storage `func`, `vmpkg` | Standard_LRS |
| Front Door Premium, Private DNS, VNet | Global/regional-resilient, no action |

## Ranked recommendations

Impact = how much a single-zone failure hurts the DR tier; Feasibility = in place, no recreate, low cost.

| # | Recommendation | Resources | Tier | Impact | Feasibility | Est. cost delta | Status |
|---|---|---|---|---|---|---|---|
| 1 | Storage ZRS (customer-initiated conversion) | `retailbcp01func`, `retailbcp01vmpkg` | T2 | Med | In place, no downtime | < $1 | **Applied** (conversion submitted, async, days) |
| 2 | Zone-redundant HA for Azure SQL `orders` | `retailbcp01-sql` | T1 | High | **Blocked**: `ProvisioningDisabled`, S0 (DTU Standard) cannot be zone redundant here; needs GP/Premium vCore | +$150-400 | Decision |
| 3 | Cosmos zone redundancy | `retailbcp01-catalog` | T1 | High | **Blocked**: "AZ migration capability is disabled for subscription"; needs a support/capability request or a new ZR account + data copy | ~+25% of RU cost (small) | Decision |
| 4 | Zonal AKS: Standard tier, new zonal system/user pool across 3 zones, autoscaler, PDBs, topology spread, replicas >= 2 | `retailbcp01-aks` | T1/T2 | High | Pool zones are immutable; needs a new pool and workload drain | +$73 tier, +$60-190 nodes | Decision |
| 5 | Zone-redundant HA for PG `profiles` and MySQL `history` | both | T2 | High | Needs General Purpose SKU (HA unsupported on Burstable), restart | +$250 each | Decision |
| 6 | VM zone placement (WMS `wmsapp`, `wmsdb`; `lysql`, `lyw0`) | 4 VMs + disks | T1 | High | **Impossible in place**: zones are fixed at creation; recreate from snapshots | ~$0 (same size) | Decision (data move) |
| 7 | Redis HA (zone-spread replica) | `retailbcp01-cart` | T1 | Med | HA set at creation; recreate (cache data lost) | +~$15 | Decision |
| 8 | Zone-redundant App Service plan (>= 2 instances) | `web-plan` P0v3 | T2 | Med | Needs a new plan | +~$65 | Decision |
| 9 | Zone-redundant ACA environment | `retailbcp01-aca` | T2 | Med | Immutable; recreate env and apps | ~$0 | Decision |
| 10 | Zone-redundant ACR | `retailbcp01acr` | T1/T2 | Low | Set at creation; new registry + image copy | ~$0 | Decision |
| 11 | Flex Consumption plan zone redundancy | `flex-plan` | T2 | Low | Recreate | small | Decision |
| 12 | Zone-redundant NAT gateway | `runner-nat` | none | Low | Runner-only, not a runtime path | ~$0 | Skip |
| 13 | Service Bus zone redundancy | `retailbcp01-bus` | T1 | n/a | Already ZR on Premium | $0 | Nothing to do |
| 14 | Front Door probes (HEAD, health endpoint) | `retailbcp01-edge` | all | Low | Config only | $0 | Optional |

Non-zone recommendations (DR replica, geo-replication, geo backup) need a secondary region and are out of scope here.

## What was applied

* Bicep (`infra-bicep/modules/workload.bicep`): `functionStorage` sku `Standard_LRS` -> `Standard_ZRS` (compiles).
* Live: `az storage account migration start --sku Standard_ZRS` on `retailbcp01func` and `retailbcp01vmpkg`
  (status `SubmittedForConversion`). It cannot be cancelled and may take days or weeks. `retailbcp01vmpkg` is not defined in
  this branch's IaC (it lives with the vm-workloads work); carry the same sku change there to avoid drift.
* SQL and Cosmos IaC changes were tried and **reverted**: the platform rejected both.
* A full `main.bicep` what-if was not possible: no `local.bicepparam` or `.azure\deployment-plan.md` exists in the
  repo/checkout (secrets are kept out), and `docs/deployment.md` records that subscription-level what-if returns
  `InternalServerError`. The only change applied is a single supported PATCH-style conversion, so no resource was
  recreated, no policy deviation, and the cost delta is under $1/month.

## Decisions needed from the user

Everything marked Decision above. Recommended minimal bundle for Tier 1 zonal coverage (about +$400-700/month): SQL to a
zone-redundant vCore tier, AKS zonal pool + Standard tier, Redis HA, recreate WMS VMs in zones 1/2, plus a request to enable
Cosmos AZ migration. Tier 2 bundle (about +$315): PG and MySQL HA on General Purpose, zone-redundant App Service plan.
