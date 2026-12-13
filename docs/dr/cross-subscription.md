# Same-subscription vs cross-subscription DR

Question: can the DR (secondary) resources live in a different **subscription** than the primary?
Short answer: **partly**. Several replication features are bound to a single account/namespace and therefore
to one subscription. Read-only evidence below; nothing was provisioned.

## What is actually accessible (verified read-only, 2026-11-30)

| Subscription | Tenant | My role | Norway East vCPU | Providers registered | Notes |
|---|---|---|---|---|---|
| `<WORKLOAD_SUBSCRIPTION_ID>` (Bicep primary) | `<TENANT_ID>` | Owner (+ Owner at the tenant root management group) | 0/100 | Sql, DocumentDB, ServiceBus, Cache, Cdn, ContainerRegistry/Service, DBfor*, Web, App, Storage, KeyVault, CognitiveServices | Has `retailbcp01-private-rg` |
| `<HUB_SUBSCRIPTION_ID>` (Terraform primary) | `<TENANT_ID>` | Owner | 0/100 | same set | Has `nsretailb8fa09-*` (currently paused) |
| `<OTHER_SUBSCRIPTION_ID>` (third, same tenant) | `<TENANT_ID>` | Owner | 0/100 | **No** Sql, ServiceBus, Cache, Cdn registered | Unrelated lab RGs, would need provider registrations |
| 3 subscriptions in tenant `a3321a7a` and 2 in `16b3c013` | other tenants | n/a | n/a | n/a | Different tenants: **not suitable** (identities, Entra-only DB auth, peering and policy would all break) |

So the realistic cross-subscription pairing is `<WORKLOAD_SUBSCRIPTION_ID>` (primary) with `<HUB_SUBSCRIPTION_ID>` (all providers already registered, same tenant).
Using `<HUB_SUBSCRIPTION_ID>` for DR means the Terraform environment must first be torn down or kept separate; its resource names do not collide
(prefix `nsretailb8fa09`), but its paused resources still incur cost and it is the Terraform parity target.

## Per-component comparison

| Component | Same subscription (separate RG) | Cross-subscription | Verdict |
|---|---|---|---|
| SQL failover group | Supported | Supported (servers can be in different subscriptions; same tenant) | OK both |
| Cosmos DB | Add region to the **same account** | Region is part of one account, so cross-sub requires a separate account plus custom sync (change feed / ADF) with RPO > 0 | Same-sub only (native) |
| PostgreSQL read replica | Supported, any region | Docs describe replica in a different RG only; moving replicas across subscriptions is unsupported. Cross-sub creation is **unverified** | Same-sub (native); cross-sub needs a test or dump/restore |
| MySQL read replica | Supported, any region (not Burstable) | **Unverified**; plan already reloads from the versioned dataset so this does not matter | Either (reload) |
| Service Bus | Geo-Replication: "your subscription shows a single namespace", so the secondary is a region of the same namespace | **Not possible** with Geo-Replication. Geo-DR pairing across subscriptions is unverified; otherwise separate namespace with app-level dual-write/reconciliation | Same-sub only (native) |
| ACR | Geo-replication (registry-scoped) | Separate registry; `az acr import` or `az acr build` in both; no automatic sync | Same-sub is simpler; cross-sub works with CI push to both |
| Redis | Independent cache (accepted loss) | Independent cache | OK both |
| Storage | Separate secondary account (LRS) | Same; GRS/object replication needs account relationship, cross-sub object replication is supported but unneeded | OK both |
| Key Vault | Automatic pair replication only; or sync | Separate vault; sync via authorized script or recreate; backup/restore across subscriptions is **unverified** (restore must stay in same geography/tenant) | Both need sync for non-paired |
| Front Door origins | Second origin + Private Link approval | Private Link connection can target a resource in another subscription; needs approval on the remote resource (same tenant) | OK both |
| VNet peering | Supported | Supported across subscriptions in the same tenant; needs Network Contributor on both sides | OK both |
| Private endpoints and private DNS | Zones in primary RG, link secondary VNet | Cross-sub zone links need rights on zone and VNet; per-sub zones or links across subscriptions both work, but PE approval is manual if auto-approve is not possible | OK both, more steps |
| Identities and RBAC | Same UAMIs reused (SQL/MySQL principals use client-ID SIDs, so no re-bootstrap) | UAMIs can be assigned across subscriptions in the same tenant, but role assignments must be repeated in the DR subscription. AKS federated credentials unchanged | OK both |
| Chaos Studio | Needs `Microsoft.Chaos` registered in the experiment subscription | Experiments can target resources in another subscription with role assignments; VNet-injection experiments must be in the VNet's subscription | OK both |
| MCAPSGovDeployPolicies / deny | One subscription, one evaluation | Policy is evaluated **per subscription** (management-group assignment); a different subscription may have different state/exemptions/MDC plans; must re-verify allowed locations and DINE diagnostics there. No exemptions or exclusion tags either way | Neutral, re-validate |
| Quota | Primary and secondary share the subscription's per-region quota, which is separate per region anyway | Fresh quota but providers may need registration (`<OTHER_SUBSCRIPTION_ID>`) | Slight advantage cross-sub |
| Cost/billing | One bill, one budget; DR cost is visible via RG tag/scope | Separate bill, which makes DR cost isolation clean; budget alert per subscription | Cross-sub wins for isolation |
| Blast radius | A subscription-level mistake (RBAC, policy, deletion, lock) hits primary and DR | Real isolation for subscription-level failures | Cross-sub wins |
| Temporary access | None beyond existing Owner | Owner on both (already held); Network Contributor, Private Link approval, DNS zone link rights, roles for sync identity | Manageable |

## Recommendation

1. **First drill (Bicep, Track B Norway East): same subscription (`<WORKLOAD_SUBSCRIPTION_ID>`), separate RG `retailbcp01-dr-rg`.**
   Reason: Cosmos regions and Service Bus Geo-Replication are native only inside one account/namespace and therefore one subscription;
   PostgreSQL cross-sub replicas are unverified; fewer moving parts, no new provider registrations, one policy state.
2. **Phase 2 (after per-service tests): cross-subscription variant with `<HUB_SUBSCRIPTION_ID>`** to prove subscription-level isolation.
   Requires: separate Cosmos account + sync, separate Service Bus namespace + app-level reconciliation, ACR import/dual push,
   PG replica cross-sub test (or dump/restore), Key Vault sync, repeated RBAC, per-sub policy review.
   Before attempting it, decide what happens to the paused Terraform environment in `<HUB_SUBSCRIPTION_ID>`.
3. `<OTHER_SUBSCRIPTION_ID>` is not recommended without registering Sql/ServiceBus/Cache/Cdn providers (an approval item).
4. IaC impact: the secondary module takes `secondary_subscription_id` (defaults to the primary), so the same code supports both
   (resources scoped through `subscription()`/`resourceGroup()` with explicit subscription IDs).

## Read-only tests to run before phase 2

PG/MySQL cross-sub replica creation what-if; SQL failover group with servers in two subscriptions (what-if); PE approval and DNS-link permission checks;
policy compliance list and allowed locations in the DR subscription; `az provider show` for every namespace; quota checks per service.
