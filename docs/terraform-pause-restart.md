# Terraform retail pause and restart

## Current status: Terraform workload deleted, 2026-12-01

**Do not run the historical restart commands below.** The user requested removal
of the Terraform workload to reduce cost while Bicep testing continues.
At **2026-12-01 04:54:35 UTC**, direct ARM returned 404 for the workload RG and
both AKS/ACA-managed RGs; the subscription inventory contained zero resources
in those scopes. All 124 reviewed workload ARM entries and the nine inventoried
managed-group children are removed. No Terraform apply/destroy or state edit was
used. Source, retained state and the stopped private runner are not deleted.
**Preservation exception:** the two custom role definitions are no longer live
after their sole assignable RG was deleted; their exact reusable definitions are
archived below. No broader scope was substituted.

The exact reviewed scope is 124 ARM-listed resources in that workload RG, including
the two operator-created, unimported VM DCRs. AKS and ACA own their respective
`MC_nsretailb8fa09-private-rg_nsretailb8fa09-aks_swedencentral` and
`ME_nsretailb8fa09-aca_nsretailb8fa09-private-rg_swedencentral` groups; their parents,
not the deny-protected children, are deleted. The empty backup vault was deleted
first; no protected backup items or locks existed. No policy change or Key Vault
purge occurred. Only the subsequently user-approved Terraform Foundry account was
permanently purged.

### Foundry cleanup and final verification

The `foundry-agent` subnet retained service-managed SAL `legionservicelink`,
linked resource type `Microsoft.App/environments`, with `allowDelete=false`.
Microsoft documents that
[soft-deleted Foundry resources retain their agent environment on the subnet
until purged](https://learn.microsoft.com/azure/foundry/agents/how-to/virtual-networks#troubleshooting-guide).
Purge is irreversible and was not initially approved. The user subsequently
approved permanent purge of **only `nsretailb8fa09-foundry`**; its exact deleted
account ID was checked against Terraform subscription <HUB_SUBSCRIPTION_ID> before the call.
The purge returned success, and the deleted-account listing no longer contains
the exact approved account ID in <HUB_SUBSCRIPTION_ID>. Azure removed the SAL asynchronously; no
delegation override, service-managed SAL deletion or scope widening was attempted.
The original RG deletion had stopped; all eleven remaining resources were matched
to the reviewed DELETE inventory, then deletion of only that RG requested again.
The workload and both managed RGs are now gone.
Neither purge-protected Key Vault nor any Bicep resource may be purged.
Do not recover/recreate infrastructure to work around cleanup.
If an approved purge later leaves the SAL, allow asynchronous cleanup, then use
Azure support; do not force-delete the link.

The final eleven residual entries, **now also deleted**, were in the workload RG
(prefix `nsretailb8fa09-`):
`vnet`, `ingress-nsg`, `functions-nsg`, `aks-nsg`, `mysql-nsg`, `web-nsg`,
`aca-nsg`, `endpoints-nsg`, `postgres-nsg`, `foundry-agent-nsg`,
`vnet-vm-wms-app-nsg-swedencentral`. The VNet-scoped role assignment for the deleted
AKS identity (`<GUID>`) is also gone.
No assignments for the removed Terraform principals or deleted workload scope
remain in either subscription's role listing.
The retained runner-side peering remains intentionally untouched.

Post-removal comparison found Bicep's **169 exact resource IDs unchanged**,
with unchanged recorded provisioning/runtime fields, identities and RBAC.
All five Bicep VMs remain `VM deallocated` / `Succeeded`; the shared directory
UAMI's identifiers and Bicep MySQL attachment are unchanged. This establishes
metadata/power preservation, **not application or Azure Resource Health**;
no business-health baseline or recovery probe was run.
All 12 reviewed state/runner resources remain, along with the OS disk and
`MDE.Linux` extension already referenced in the pre-delete runner readback
(14 ARM entries in the full subscription listing). The backend container exists,
runner is deallocated, zero runner role assignments remain in both subscriptions,
and no temporary grants remain.

The two reusable custom roles had **only the deleted workload RG** in
`assignableScopes`. Their GETs now return 404 and the custom-role listing is empty.
No role-definition delete was called, but their continued live existence cannot
be claimed. [Archived definitions](terraform-retained-custom-roles.json) preserve
the original GUIDs, names, descriptions, exact permissions and original RG scope,
without creator identity metadata. Recreate them only during an approved redeploy
after the RG exists; no subscription-wide scope, empty-RG recreation or new
assignment was used to work around this preservation exception.

The CLI wait returned success while direct ARM still showed `Deleting`;
the latter and nonempty resource list took precedence. Final verification now
establishes workload-RG 404, zero resources in all three removed scopes and
no orphaned workload role assignments, plus unchanged KEEP/Bicep inventory.
The full preservation check explicitly reports the custom-role exception rather
than treating it as a pass.

### Reviewed DELETE inventory

Every name below belongs to **only** `nsretailb8fa09-private-rg` in Terraform
subscription `<HUB_SUBSCRIPTION_ID>`. Unless written in full, the
prefix is `nsretailb8fa09-`. This is the pre-delete ARM inventory, not an assertion
that these resources still exist. Nested resources/settings and their scoped role
assignments are included in parent deletion.

| Resource type | Exact names (prefix shorthand above) |
| --- | --- |
| Container Apps | `payment`, `profile` |
| Container Apps environment | `aca` |
| Redis Enterprise | `cart` |
| Front Door profile / endpoint | `edge`; `edge/nsretailb8fa09-edge` |
| Foundry account | `foundry` |
| ACR | `nsretailb8fa09acr` |
| AKS | `aks` |
| MySQL / PostgreSQL | `history`; `profiles` |
| Cosmos DB | `catalog` |
| Event Grid system topics | `nsretailb8fa09func-<GUID>`; `nsretailb8fa09vmpkg-<GUID>` |
| Application Insights / smart detector | `insights`; `Failure Anomalies - nsretailb8fa09-insights` |
| DCRs | `vm-windows-dcr`, `vm-linux-dcr` (operator-created, never imported) |
| Key Vaults | `vault`, `wmsrk` |
| User-assigned identities (10) | `payment`, `profile`, `web`, `orders`, `fulfillment`, `history`, `aks-controlplane`, `aks-kubelet`, `loyalty-sql`, `wms-db` |
| WAF policy | `nsretailb8fa09waf` |
| NAT gateway | `vm-nat-primary` |
| NSGs (13) | `ingress-nsg`, `functions-nsg`, `aks-nsg`, `mysql-nsg`, `web-nsg`, `aca-nsg`, `endpoints-nsg`, `postgres-nsg`, `foundry-agent-nsg`, `wms-db-nsg`, `loyalty-web-nsg`, `loyalty-sql-nsg`, `vnet-vm-wms-app-nsg-swedencentral` |
| Private endpoints (12) | `sql-pe`, `cosmos-pe`, `blob-pe`, `vault-pe`, `bus-pe`, `redis-pe`, `table-pe`, `acr-pe`, `web-pe`, `history-pe`, `functions-pe`, `vmpkg-blob-pe` |
| VNet and subnet children | `vnet`, including existing retail and partial VM subnets |
| Log Analytics workspace | `logs` |
| Recovery Services vault | `vm-rsv` (empty; deleted first) |
| Service Bus namespace | `bus`, with queues/subscriptions including `loyalty-events` |
| SQL server / databases | `sql`; `sql/master`, `sql/orders` |
| Storage accounts | `nsretailb8fa09func`, `nsretailb8fa09vmpkg` |
| App Service plans | `flex-plan`, `web-plan` |
| App Service / Functions sites | `fulfillment`, `history`, `web` |

The 12 generated private-endpoint NICs are also deleted (full names):

```text
nsretailb8fa09-sql-pe.nic.<GUID>
nsretailb8fa09-blob-pe.nic.<GUID>
nsretailb8fa09-cosmos-pe.nic.<GUID>
nsretailb8fa09-vault-pe.nic.<GUID>
nsretailb8fa09-bus-pe.nic.<GUID>
nsretailb8fa09-redis-pe.nic.<GUID>
nsretailb8fa09-table-pe.nic.<GUID>
nsretailb8fa09-acr-pe.nic.<GUID>
nsretailb8fa09-history-pe.nic.<GUID>
nsretailb8fa09-web-pe.nic.<GUID>
nsretailb8fa09-functions-pe.nic.<GUID>
nsretailb8fa09-vmpkg-blob-pe.nic.<GUID>
```

The 16 private DNS zones and all 25 links in the workload RG are deleted:

| Zone (full name) | Link names |
| --- | --- |
| `orders.retail.internal` | `nsretailb8fa09-orders`, `orders-runner` |
| `privatelink.servicebus.windows.net` | `nsretailb8fa09-bus`, `private-runner` |
| `privatelink.azurewebsites.net` | `nsretailb8fa09-web`, `private-runner` |
| `privatelink.table.core.windows.net` | `nsretailb8fa09-table`, `private-runner` |
| `nsretailb8fa09.postgres.database.azure.com` | `nsretailb8fa09-postgres`, `private-runner` |
| `privatelink.azurecr.io` | `nsretailb8fa09-acr`, `private-runner` |
| `nsretailb8fa09.mysql.database.azure.com` | `nsretailb8fa09-mysql`, `private-runner` |
| `privatelink.documents.azure.com` | `nsretailb8fa09-cosmos`, `private-runner` |
| `privatelink.redis.azure.net` | `nsretailb8fa09-redis`, `private-runner` |
| `privatelink.blob.core.windows.net` | `nsretailb8fa09-blob` |
| `privatelink.database.windows.net` | `nsretailb8fa09-sql`, `private-runner` |
| `privatelink.vaultcore.azure.net` | `nsretailb8fa09-vault`, `private-runner` |
| `purpledune-a8a98b7a.swedencentral.azurecontainerapps.io` | `nsretailb8fa09-aca`, `aca-runner` |
| `privatelink.cognitiveservices.azure.com` | None |
| `privatelink.services.ai.azure.com` | None |
| `privatelink.openai.azure.com` | None |

AKS-managed children inventoried before parent deletion: VMSS
`aks-system-43946240-vmss`, load balancers `kubernetes` / `kubernetes-internal`,
NSG `aks-agentpool-13984221-nsg`, public IP
`<GUID>`, private DNS zone
`<GUID>.privatelink.swedencentral.azmk8s.io`
and its `nsretailb8fa09-aks-swev7kun` / `retail-private-runner` links.
ACA-managed child: load balancer `capp-svc-lb`.

### KEEP inventory

| Scope | Preserved objects and reason |
| --- | --- |
| Bicep subscription `<WORKLOAD_SUBSCRIPTION_ID>` | Every resource and RBAC assignment; no Bicep mutation |
| `retail-shared-identity-rg/retail-mysql-directory` | Shared UAMI explicitly attached to Bicep MySQL; principal `<GUID>`, client `<GUID>`; no Graph-role change |
| All tenant objects | Entra app registrations, users/groups/service principals and their credentials/grants are not deleted |
| `nsretailb8fa09-state-rg` | `nsretailb8fa09state`, `tfstate` container/backends and policy Event Grid topic retained |
| `nsretailb8fa09-runner-rg` | Deallocated `retail-runner`, OS disk/extension, NIC, NSG, VNet/subnet, egress NAT/PIP, state PE/NIC, private blob zone and `runner-state` link; preserves private backend access |
| Runner-to-workload peering | Left stale intentionally per coordinator; reconcile before redeploy |
| Custom role preservation exception | `<GUID>` (`nsretailb8fa09-foundry-support-runtime`) and `<GUID>` (`retail-foundry-temporary-author`) no longer live after their sole assignable RG disappeared; exact definitions archived in `terraform-retained-custom-roles.json` for approved recreation, without scope widening |

The KEEP/DELETE ID sets are disjoint. Resource references, identity attachments,
Bicep app settings/EasyAuth, Front Door origins, ACR private endpoints, private DNS
links, peerings and cross-subscription RBAC were checked. No Bicep resource depends
on the deleted set. The shared UAMI is not among the ten workload-local identities
being removed. Keeping the backend access path is **not zero cost**: state storage,
runner OS disk, NAT/PIP and private endpoint can continue billing while compute is
deallocated.

### Data, secrets and reserved names

This is a destructive workload removal, not a pause or DR recovery test. SQL order
data, PG profiles, MySQL History fixtures, Cosmos catalog, Redis carts, Service Bus
messages, Function/package blobs, ACR images, application configuration and model
deployment are no longer available from the active resources once deleted.
No new data export/backup was taken; do not assume recovery of those datasets.
Synthetic fixtures can be regenerated from source after schema/bootstrap setup.

Shopper passwords and application/client-secret copies in `nsretailb8fa09-vault`
are unavailable through an active vault after deletion. The vault is soft-deleted,
not purged; recover under separate approval or reset/reissue credentials on
redeploy. No secret value was read, copied into documentation or printed.
Entra-side objects/credentials survive. Private Terraform state and its existing
sensitive values remain subject to the backend's controls, but are **not a backup
of all workload data or vault-only credentials**. The private runner's files remain;
their old plans and outputs do not authorize a redeployment.

| Name | Soft-delete/reservation evidence |
| --- | --- |
| `nsretailb8fa09-vault` | Purge protection on; deleted 2026-12-01 03:38:42 UTC; scheduled purge 2027-03-01 03:38:42 UTC (90 days) |
| `nsretailb8fa09-wmsrk` | Purge protection on; deleted 2026-12-01 03:38:42 UTC; scheduled purge 2026-12-08 03:38:42 UTC (7 days) |
| `nsretailb8fa09-foundry` | Initially soft-deleted 2026-12-01 03:39:18 UTC; permanently purged with specific user approval on 2026-12-01 to release its agent subnet; absent from deleted-account listing at final verification |

These are observed scheduled dates, not a guarantee of immediate name reuse.
Other global names/SKUs/regions must be rechecked before a future create.

### Exact redeploy path (not executed)

1. Obtain fresh Terraform scope/budget approval after Bicep testing. Use `infra\`
   and `scripts\deploy-retail.ps1`, not `infra-bicep\`; preserve the shared UAMI and
   Bicep subscription. Reassess quotas/images/model availability, inherited policy
   and current dependency/image advisories. Old validation and risk acceptance
   are not a fresh deployment approval.
2. With narrow temporary access, start the retained private runner and use its
   private backend path. Backend: subscription
   `<HUB_SUBSCRIPTION_ID>`, RG `nsretailb8fa09-state-rg`,
   account `nsretailb8fa09state`, container `tfstate`, key
   `retail-private.tfstate`; tenant
   `<TENANT_ID>`. Use Entra/MSI, never account keys.
   Runner configuration `/opt/retail/infra/private.auto.tfvars.json` is retained
   but must be reviewed, not printed; preserve the separate primary VM tfvars.
3. Archive the existing backend state/version securely before reconciliation.
   Review a fresh `terraform plan -refresh-only`; only after its state-only
   consequences are approved may it be applied. Do not delete the state blob,
   blindly `state rm`, apply an old saved plan, or infer live resources from
   stale outputs. Reconcile archived custom roles, missing RG/resources and the
   deliberately stale runner peering. The two deleted DCRs never entered state.
4. Choose explicitly whether to recover the soft-deleted Key Vault names
   or use an approved new prefix. Foundry was permanently purged and cannot be
   recovered; check name availability and plan a fresh account.
   Purge-protected vaults cannot be purged early.
   Recovering vaults does not restore all resource roles or rotated runtime
   principal IDs. Reissue/reset missing shopper/app credentials; preserve Entra
   registrations and update their redirect/binding configuration only as approved.
5. Run `azure-prepare` / `azure-validate` / `azure-deploy` with a fresh reviewed
   infrastructure plan. `scripts\deploy-retail.ps1 -NetworkMode private
   -Stage infrastructure` requires reviewed `-ConfigurationFile` and
   `-ReleaseManifest`, plus `-BackendResourceGroup nsretailb8fa09-state-rg
   -BackendStorageAccount nsretailb8fa09state -BackendContainer tfstate
   -BackendKey retail-private.tfstate`. Review the new saved `-PlanFile`;
   `-Apply` requires its exact `-ApprovedPlanSha256`. Use the real script
   parameters, not a generic unreviewed full apply.
6. Publish fresh scanned artifacts through the private ACR/Blob path; bootstrap
   SQL/PG/MySQL and reload the synthetic fixtures; perform the staged `release`
   with the same backend arguments. Keep support/Foundry, VM tiers and all DR/ASR
   actions disabled until separately approved. Their earlier blockers remain
   unresolved, including legacy imports and runtime authorization boundaries.
   Verify real business probes, negative access and the user's Firefox path.
   Remove temporary grants and deallocate the runner after use.

## Historical pause record (superseded by deletion)

Scope: retail resources in subscription
`<HUB_SUBSCRIPTION_ID>`, workload RG
`nsretailb8fa09-private-rg`, runner RG `nsretailb8fa09-runner-rg`,
and the AKS-managed RG. Pause requested on 2026-11-28.
Only supported lifecycle stop operations were used: no deletion, SKU/replica
change, IaC apply, data write, or networking/identity/policy/tag change.
Local operator evidence records pre-stop ARM configuration, SKU, node/replica
settings and Container Apps revisions; no secrets are included here.

## Pause outcome

| Resource | Before | Final state | Retained configuration |
| --- | --- | --- | --- |
| `nsretailb8fa09-web` | Running | Stopped | Shared P0v3, one plan worker, always-on; same gated image/auth/settings |
| `nsretailb8fa09-history` App Service | Running | Stopped | Same P0v3 plan, always-on; same MySQL/auth settings |
| `nsretailb8fa09-fulfillment` Functions | Running | Stopped | FC1, Python3.12, 512MB/max40, no always-ready instances configured |
| `nsretailb8fa09-payment` Container App | Running | Stopped | Consumption, 0.25CPU/0.5Gi, min1/max2 |
| `nsretailb8fa09-profile` Container App | Running | Stopped | Consumption, 0.25CPU/0.5Gi, min1/max2 |
| `nsretailb8fa09-aks` | Running | Stopped | Free control-plane tier; one system D2as_v5 node, autoscaling disabled |
| AKS-managed VMSS | One allocated node | Capacity0, no instances | AKS configured node count remains1; no direct VMSS mutation |
| `nsretailb8fa09-history` MySQL | Ready | Stopped | 8.4/B1ms/32GiB, Entra-only/private/TLSv1.2 |
| `nsretailb8fa09-profiles` PostgreSQL | Ready | Stopped | 16/B1ms/32GiB, Entra/private/password disabled |
| `retail-runner` | Deallocated | Deallocated | D2as_v5; left stopped, no new temporary access |
| SQL `orders` | Online | Online, unchanged | Standard S0/10DTU; no pause/auto-pause support on this SKU |

Container Apps were stopped with their native ARM lifecycle action, **not**
by changing min replicas or deactivating/replacing revisions. The previous
min1/max2 configuration is preserved for restart. App Service stop does not
deallocate its shared plan.
Final ARM readbacks verified all listed stop states; the AKS-managed scale set
has zero allocated instances and both Container Apps revisions have zero running
replicas with their original activation flags retained. Protected SKU/size/scale/image, identity, network and tag fields were
compared to the recorded pre-stop values. Database HA runtime status becomes
empty when stopped; configured HA remains disabled.

### Re-pause after the approved Foundry attempt

The workload was restarted in the dependency order below on2026-11-28.
Actual orders SQL/catalog-backed and History MySQL-backed `/ready`200 and
storefront/Front Door `/healthz`200 passed. Foundry deployment then stopped at
AzureRM DNS SOA-read403; account/model exist, but private endpoint/project/agent
were not created. See [the execution evidence](foundry-execution.md).

By2026-11-28T16:33:47Z, all five retail apps, AKS, PostgreSQL and MySQL were
again verified Stopped; AKS managed VMSS capacity is0 with configured node
count1 preserved. App image/always-on/worker settings, ACA min1/max2/images/
identities and database/node SKUs were compared and unchanged. SQL S0/10DTU
remains Online. Temporary workload/tfstate grants and author/deployer role
definitions were removed; zero runner roles verified in both subscriptions.
The BFF identity attachment was removed, original runner system identity
preserved, and the runner deallocated last. No unrelated resource was stopped.

The retained public-disabled Foundry account, GlobalStandard model, three DNS
zones, subnet/NSG/association, unassigned runtime-role definition and account
governance diagnostic cannot be paused through the retail stop commands.
No agent/model inference test was run. Do not switch
`provision_foundry_infrastructure` to false or delete partial resources as a
pause; account `prevent_destroy` remains. Preserve enabled Foundry preparation
inputs but disabled support; resolve the documented blocker and review a fresh
creation-only Foundry plan before continuing. The existing account/model and
DNS existence is not working private ingress or support-agent evidence.

**Automatic restart:** PostgreSQL automatically starts after7 days (around
2026-12-05); MySQL after30 days (around2026-12-28). Their compute charges resume
then even if the apps remain stopped. Recheck actual server state before those
dates if keeping the lab paused. No recurring stop automation was created.

Verified on 2026-11-28 around13:00UTC. The stop/start commands change operational
state only; historic data-count and serving-flow proofs remain separate.

## Restart in dependency order

Use an authorized Azure CLI operator, not an unapproved permission escalation.
These are manual restart instructions, not commands executed by the pause.
Run each stage successfully and verify its stated readiness before proceeding;
skip a start action if that resource has already restarted.

```powershell
$sub = '<HUB_SUBSCRIPTION_ID>'
$rg = 'nsretailb8fa09-private-rg'
$arm = "https://management.azure.com/subscriptions/$sub/resourceGroups/$rg/providers/Microsoft.App/containerApps"
```

1. Verify the unchanged always-billable dependencies are available: SQL,
   Cosmos, Redis, Service Bus, private DNS/routes, ACR and Key Vault.
   Start both paused databases, then verify `Ready`:

```powershell
az mysql flexible-server start --subscription $sub -g $rg -n nsretailb8fa09-history
az postgres flexible-server start --subscription $sub -g $rg -n nsretailb8fa09-profiles
az mysql flexible-server show --subscription $sub -g $rg -n nsretailb8fa09-history --query state -o tsv
az postgres flexible-server show --subscription $sub -g $rg -n nsretailb8fa09-profiles --query state -o tsv
az sql db show --subscription $sub -g $rg -s nsretailb8fa09-sql -n orders --query status -o tsv
```

2. Start AKS. Wait at least15-30 minutes after its stop completed before a
   rapid restart. Capacity is released while stopped, so restart may be delayed
   by regional capacity. Confirm `Running` and its system node count:

```powershell
az aks start --subscription $sub -g $rg -n nsretailb8fa09-aks
az aks show --subscription $sub -g $rg -n nsretailb8fa09-aks --query '{power:powerState.code,pools:agentPoolProfiles[].{name:name,count:count,size:vmSize}}' -o json
```

   From an approved private-network Kubernetes client, verify node readiness,
   the orders deployment and real SQL/catalog-backed orders `/ready`.
   AKS may change its private API IP on restart; verify private DNS/access
   before changing anything. Do not delete/recreate private endpoints as part
   of this runbook. Stop and obtain approval if DNS/access repair is required.

3. Start the dependent private payment/profile/History services. Wait for
   Container Apps `Running`, original min1/max2, and genuine dependency-backed
   readiness before enabling fulfillment or customer traffic:

```powershell
az rest --method post --url "$arm/nsretailb8fa09-payment/start?api-version=2026-07-01" -o none
az rest --method post --url "$arm/nsretailb8fa09-profile/start?api-version=2026-07-01" -o none
az webapp start --subscription $sub -g $rg -n nsretailb8fa09-history
az rest --method get --url "$arm/nsretailb8fa09-payment?api-version=2026-07-01" --query '{state:properties.runningStatus,scale:properties.template.scale}' -o json
az rest --method get --url "$arm/nsretailb8fa09-profile?api-version=2026-07-01" --query '{state:properties.runningStatus,scale:properties.template.scale}' -o json
az webapp show --subscription $sub -g $rg -n nsretailb8fa09-history --query state -o tsv
```

4. Start fulfillment after orders/database/Service Bus readiness. Its existing
   trigger settings and immutable package are retained; do not toggle them or
   clear/replay queues. Verify host readiness and pending-order reconciliation.
   Then start the storefront:

```powershell
az webapp start --subscription $sub -g $rg -n nsretailb8fa09-fulfillment
az webapp show --subscription $sub -g $rg -n nsretailb8fa09-fulfillment --query state -o tsv
az webapp start --subscription $sub -g $rg -n nsretailb8fa09-web
az webapp show --subscription $sub -g $rg -n nsretailb8fa09-web --query state -o tsv
```

   Sign in using the user's Firefox at
   https://nsretailb8fa09-edge-evh8drb4f7ard9c5.b02.azurefd.net.
   Verify catalog, owned History and existing order/receipt/notification
   reconciliation. `Running` or `/healthz`200 alone is not business recovery.
   New checkout testing is a separate user-directed action.

The maintenance runner is **not required for serving traffic** and should
remain deallocated. If approved private checks need it, start it separately
without restoring old temporary roles, and deallocate it after the checks:

```powershell
az vm start --subscription $sub -g nsretailb8fa09-runner-rg -n retail-runner
# Perform only the approved private checks; remove any separately approved temporary access.
az vm deallocate --subscription $sub -g nsretailb8fa09-runner-rg -n retail-runner
az vm get-instance-view --subscription $sub -g nsretailb8fa09-runner-rg -n retail-runner --query 'instanceView.statuses[].code' -o json
```

## Costs that do not disappear

Stopping is not deletion and is **not a zero-cost state**:

| Retained resource | Why costs remain |
| --- | --- |
| Shared P0v3 App Service plan | One provisioned worker continues billing even with both sites stopped |
| SQL S0 | Provisioned10DTU remains Online/billable; converting to serverless would be a separate, unapproved SKU change |
| Cosmos400RU, Service Bus Premium, Redis Balanced_B1, ACR Premium | No configuration-preserving pause for these provisioned tiers |
| Front Door Premium/WAF, private endpoints, Private DNS | Retained base/hourly/storage/query charges as applicable |
| NAT gateway, public IPs, load balancers | Allocated network resources remain; AKS/runner stop does not remove them |
| VM/AKS disks and PostgreSQL/MySQL storage/backups | Data and retained storage continue billing while compute is stopped |
| Functions FC1 and ACA Consumption | No running app execution/replicas while stopped; associated storage, logging and network resources remain chargeable; no dedicated ACA profile or Functions always-ready baseline was configured |
| Storage, Log Analytics, Application Insights, Key Vault | Stored data, retention, ingestion and operations remain chargeable as applicable; other services may still emit telemetry |

No retail Azure Firewall resource was found in the scoped inventory; Front
Door WAF is present. VNets, NSGs and managed identities were left intact and
are not themselves equivalent to a billed firewall. No prices or zero-bill
guarantee are inferred from control-plane stop status.

## Unrelated resources: read-only observation

`entra-win-vm01`, `entra-win-vm02`, `entra-win-vm03`,
`vm-paperclip-qual-01` and `vm-paperclip-controller-01` were already
`PowerState/deallocated`. `esaagent-ticket-api` was **Running**.
All six resources were explicitly excluded from this retail pause and left
untouched; the running Container App can still incur its own charges.

References: [AKS start/stop](https://learn.microsoft.com/azure/aks/start-stop-cluster),
[MySQL stop/start](https://learn.microsoft.com/azure/mysql/flexible-server/how-to-stop-start-server-portal),
[PostgreSQL stop](https://learn.microsoft.com/azure/postgresql/configure-maintain/how-to-stop-server),
[Container Apps stop](https://learn.microsoft.com/rest/api/resource-manager/containerapps/container-apps/stop?view=rest-resource-manager-containerapps-2026-07-01).
