# Implementation backlog

Bicep first (sub `<WORKLOAD_SUBSCRIPTION_ID>`), Terraform parity afterwards. Items are ordered; each needs a gate approval before apply. No item is executed in phase 1.

## Tiered ordering (revised)

Implement **Tier 1 first** (secondary network/DNS, SQL FG, Cosmos second region with automatic failover, ACR replica, Key Vault, warm AKS/web/ACA/Redis, Front Door secondary origin `web-dr` priority 2), validate, then **Tier 2** (PG GP primary plus replica, cold ACA/Functions/History, Service Bus created on demand, MySQL reload). Service Bus is no longer an always-on secondary item.
Repo state: `workload.bicep` has param `dr_secondary_web_origin` (Front Door `web-dr` origin, 30 s probes when set) and Cosmos `enableAutomaticFailover` when a secondary location is set; `main.bicep` wires them from `dr.secondary_web_app_name` (new key in `private.example.bicepparam`, empty by default). Build/lint only, nothing deployed.

## Bicep (lead)

Implemented in repo (validate/lint only, flags off, nothing deployed): `dr` parameter in `infra-bicep/main.bicep`,
`modules/dr-secondary.bicep` (secondary RG: VNet/NSGs/peering, SQL server shell, optional Premium Service Bus, private endpoints),
`modules/dr-primary-links.bicep` (peering, DNS zone links, ACR geo-replica, SQL failover group) and the Cosmos second-region switch in `workload.bicep`.
Same-subscription only for now (see [cross-subscription.md](cross-subscription.md)). Apply order is two-pass:
pass 1 `enabled` + `sql_secondary` + `cosmos_secondary` + `acr_replica`; pass 2 `sql_failover_group`, `acr_private_endpoint`.
Primary VNet CIDR lines must stay non-overlapping with `vnet_cidr`. Gaps: secondary Key Vault, PG replica, per-region `orders.retail.internal` zone, compute (B12).

| # | Item | Needs |
|---|---|---|
| B0 | Add params `secondaryRegion`, `secondaryProfile`, `drEnabled`; what-if only | none |
| B1 | Pre-flight script: quota, provider locations, allowed-locations policy, SKU availability in secondary | read-only |
| B2 | Register `Microsoft.Chaos`; enable targets on lab RG only | **approval**, Contributor-level provider registration |
| B3 | Secondary VNet (10.41.0.0/16), subnets, NSGs, global peering, DNS zone links | none beyond Contributor |
| B4 | Secondary runner for private bootstrap | small VM quota |
| B5 | ACR geo-replication + PE | none |
| B6 | SQL failover group + secondary server + PE + DNS | none |
| B7 | Cosmos second region + PE + DNS | none |
| B8 | PostgreSQL: General Purpose upgrade and cross-region replica (decision) | SKU availability |
| B9 | MySQL history rebuild job; Redis independent cache | none |
| B10 | Service Bus secondary + geo-replication (decision) | Premium quota |
| B11 | Key Vault secondary + secret sync (non-paired) | role for sync identity |
| B12 | Secondary compute (AKS, web/History, Functions, ACA) deployed stopped; federated credentials; Foundry account | AKS, Flex, App Service quota |
| B13 | Front Door secondary origin + Private Link approval | approval |
| B14 | Chaos experiments + identities with resource-scoped roles | Chaos registered |
| B15 | Simulator in `tests/dr-simulator/` (Playwright, approved feeds) | browser decision |
| B16 | DR runbook scripts (failover/failback, reconciliation) | none |
| B17 | Dry-run, then the drill per SOP (Track B), then Track A when access is granted | gates G1-G7 |

## Terraform parity (now parallel to Bicep)

Per user direction Terraform and Bicep proceed in parallel, validate only. Done so far: `dr_cosmos_secondary_location` variable and Cosmos second region with automatic failover in `infra/data.tf`. Remaining Terraform modules mirror `dr-secondary.bicep` and `dr-primary-links.bicep`. VM tiers (WMS Tier 1, loyalty Tier 2, ASR) are added once session 019ac5a9 delivers their design.

### Original Terraform parity notes

T1 variables and providers for secondary; T2 network/DNS; T3 data replication (SQL FG, Cosmos, ACR, SB, PG); T4 secondary compute; T5 Front Door origin; T6 Chaos; T7 update `docs/terraform-environment-parity.json`; T8 re-run the drill on Terraform (note Foundry DNS SOA 403 blocker remains).

## Permissions and quota summary

* New: `Microsoft.Chaos` provider registration; Chaos identities (resource-scoped roles); Sweden South access request; Front Door/PE approvals.
* Quota: AKS D2as_v5, P0v3, Flex, Premium Service Bus, Redis, GP PG in secondary.
* Never: tenant-wide Graph grants, guests, policy exemptions or exclusion tags.
