# Bicep zone-redundancy flag

`infra-bicep` has one switch, `zone_redundancy` (default `false`), that selects between today's single-zone
configuration and the zone-redundant configuration from [recommendations.md](recommendations.md). Nothing here was deployed;
validation is `az bicep build` + `az bicep lint` and param compilation for both values (a subscription-level what-if is
not possible, see `docs/deployment.md`).

## Parameters (`main.bicep`, `private|public.example.bicepparam`)

| Parameter | Default | Meaning |
|---|---|---|
| `zone_redundancy` | `false` | `false` = current deployment. `true` = zone-redundant everywhere feasible |
| `aks_node_vm_size` | `Standard_D2as_v5` | AKS system pool node size (was hard-coded) |
| `zone_redundant_cosmos` | `true` | Only read when `zone_redundancy = true`; set `false` to keep Cosmos single-zone while the subscription blocks it |

## What each value deploys

| Resource | `false` | `true` |
|---|---|---|
| AKS | Free tier, `aks_node_count` nodes, no zones | Standard tier, zones 1/2/3, `max(aks_node_count, 3)` nodes |
| Azure SQL `orders` | S0, local backup | vCore GP_Gen5_2, `zoneRedundant`, zone backup (S0 cannot be zone redundant: `ProvisioningDisabled`) |
| PostgreSQL / MySQL | B1ms Burstable, no HA | General Purpose D2ds_v5 / D2ds_v4, `ZoneRedundant` HA |
| Redis Enterprise | Balanced_B1, HA disabled | HA enabled |
| ACR (private mode, Premium) | not zone redundant | zone redundancy enabled |
| Web App Service plan | P0v3 x1 | P0v3 x2, `zoneRedundant` |
| Flex Consumption plan | not zone redundant | `zoneRedundant` |
| ACA environment | not zone redundant | `zoneRedundant` |
| Cosmos | single zone | `isZoneRedundant` (gated by `zone_redundant_cosmos`) |
| VM tier (`vm_workloads`) | `zone` as given (default none) | `lyw*` spread across zones 1/2/3 (explicit `zone` still wins); `lysql`, `wmsdb`, `wmsapp` pinned to zone 1; loyalty internal LB frontend zone-redundant |
| Storage `func`, `vmpkg` | Standard_ZRS | Standard_ZRS (identical: both live accounts were already converted to ZRS) |
| Service Bus Premium, Front Door, Private DNS | unchanged (already resilient) | unchanged |

Not covered: the zone-redundant NAT gateway (runner-only, skipped in the recommendations) and DR-region standby VMs.

## Known blocks

* Cosmos: "AZ migration capability is disabled for subscription" on the existing account; use `zone_redundant_cosmos = false` until a support request enables it or a new account is used.
* SQL S0 zone redundancy is `ProvisioningDisabled`; the flag therefore moves to vCore General Purpose.

## Applying to an existing deployment

Pool zones, ACA environment, ACR, Redis HA, App Service plan and VM zones are immutable, SQL tier change is an online scale, and
PG/MySQL HA needs a restart. Flipping the flag against `retailbcp01` will make ARM attempt replacements or fail on these
resources; plan it as a migration with the data steps in [data-migration-plan.md](data-migration-plan.md), or deploy to a new prefix.
AKS zone-redundant pools need quota for 3 x the chosen node size (check D2as_v5 availability in all three zones).

## Approximate monthly cost (list price, Sweden Central, ranking only)

`false` = current baseline. `true` adds roughly:

| Item | Delta |
|---|---|
| AKS Standard tier | +$73 |
| AKS nodes 2 -> 3 (D2as_v5) | +$63 (+$126 if `aks_node_count` stays 1) |
| SQL S0 -> GP vCore zone-redundant | +$350-400 |
| PostgreSQL GP + ZR HA | +$235 |
| MySQL GP + ZR HA | +$235 |
| Redis HA | +$15 |
| Web plan second instance | +$65 |
| Cosmos zone redundancy | small (~25% of RU cost) |
| ACA, Flex, ACR, VMs (same size), LB | ~$0 |
| Storage ZRS | <$1 (already applied) |
| **Total** | **about +$1,050 to +$1,100 per month** |

Per the recommendations doc, the Tier 1 subset alone is +$400-700 and the Tier 2 subset about +$315; the flag deploys both.

## Live test findings (subscription <OTHER_SUBSCRIPTION_ID>, Sweden Central)

- zone_redundancy=true deployed in about 18 min with SQL GP zone-redundant, Cosmos AZ, AKS 3 zones, PG/MySQL ZR-HA, ACR/ACA/Service Bus ZR.
- `zone_redundant_web_plan=false` is needed when the subscription has no 'P0v3 AZ App Service instances' quota (needs 2).
- AKS needs the Microsoft.Compute EncryptionAtHost feature registered; Sql, Cache, ServiceBus and Cdn providers must be registered.
- PostgreSQL Burstable had no capacity in swedencentral; use `postgres_burstable_sku` (a Standard_D* SKU selects General Purpose) or `postgres_availability_zone`.
- Subscription-scope module names are prefixed with `name` so two prefixes can coexist.
