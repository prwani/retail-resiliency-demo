# DR cost estimate

USD, list retail prices from `prices.azure.com` (730 h/month), read-only, 2026-11-30. **Estimates, not quotes.**
Items marked (u) are unverified/assumed.

## Revised for tiers (warm Tier 1, cold Tier 2) - supersedes the table below

| Item | Monthly | Tier |
|---|---|---|
| AKS 1 node D2as_v5 (0.123/h) | ~90 | 1 warm |
| Web plan P0v3 (running) | ~72 | 1 warm |
| ACA payment min 1 | ~10 | 1 warm |
| Internal LB | ~20 | 1 warm |
| ACR geo-replica | ~50 | 1 |
| Private endpoints ~11 | ~80 | 1/2 |
| Cosmos second region | ~30 | 1 |
| SQL S0 FG secondary | ~12 | 1 |
| Redis independent | 25-140 | 1 |
| PG GP replica (always on) | ~110-150 | 2 |
| PG primary uplift Burstable to GP | ~125-150 | 2 |
| Storage, Log Analytics, Key Vault | ~20 | - |
| Service Bus Premium | **0 standby** (created for drill/failover only, about USD 45 per 48 h) | 2 |
| **Total standby** | **~600-800/month** (was 1.2-1.3k) | |

Drill week: about USD 150-200 extra, plus Service Bus about USD 45. Tier 1 warm compute is billed continuously, so it is the price of the low RTO. Estimates only.

## Secondary standby (pilot light, Norway East) - previous estimate

| Item | Monthly | Note |
|---|---|---|
| Service Bus Premium 1 MU | 679 | USD 0.93/h; dominant cost. Sweden South list USD 1.206/h = 880 |
| App Service plan P0v3 | 72 | Billed even with sites stopped (est. 0.0985/h; NE price may be higher (u)) |
| Private endpoints ~11 | 80 | USD 0.01/h each (u) |
| ACR geo-replica | 50 | USD 1.6666/day |
| Cosmos 400 RU second region | 26-30 | 0.0088 per 100 RU/h NE |
| SQL S0 secondary | 12 + storage | USD 0.40/day |
| Redis (independent, B1) | 25-140 | Retail rows inconsistent (u) |
| PG replica (GP D2ds_v5) | ~110-150 | Plus ~125-150 primary uplift (u) |
| Storage, Log Analytics, Key Vault | ~20 | |
| Compute (AKS, ACA, Functions, web) | 0 while stopped | See below |
| **Total standby** | **~1.2-1.3k** (about 520 without Service Bus) | |
| Inter-region transfer | 0.02 per GB | Negligible for this dataset |

## Drill window

* Drill week standby footprint: about USD 280-350 for 7 days, if the secondary Service Bus and PG replica are created only for the drill.
* 24 h on secondary compute: AKS nodes 2 x D2as_v5 at 0.123/h about 6; ACA, Functions, web, History on the existing plan about 5-10; Front Door/WAF requests negligible. Roughly USD 15-25 per 24 h.
* Primary stays running (paused costs already incurred); restarting primary compute for baseline adds about USD 20-30/day.
* Simulator: workstation (free) or a small VM in a third region about USD 5/day.

## Paired track
Sweden South pricing available only partly (Service Bus, D2as_v5). Full estimate is not possible until access is granted.

## Cost controls
Create expensive pieces (Service Bus secondary, PG replica) only for the drill; delete or stop after sign-off; no exemption tags; budget alert at USD 400 for the secondary RG.
