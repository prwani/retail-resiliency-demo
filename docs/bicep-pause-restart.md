# Bicep retail pause and restart

Scope: retail resources in subscription `<WORKLOAD_SUBSCRIPTION_ID>`,
workload RG `retailbcp01-private-rg` (prefix `retailbcp01`, Sweden Central) and the
AKS-managed RG. The shared identity RG `retail-shared-identity-rg` was left untouched.
Pause requested on 2026-11-28. Mirrors [`terraform-pause-restart.md`](terraform-pause-restart.md).
Only supported lifecycle stop operations were used: no deletion, SKU change,
IaC apply, data write, or networking/identity/policy/tag change. No secrets are included.

## Pause outcome

| Resource | Before | Final state | Retained configuration |
| --- | --- | --- | --- |
| `retailbcp01-web` | Running | Stopped | Shared P0v3 plan; web v4 image (`ea2d3a92...`), same auth/settings |
| `retailbcp01-history` App Service | Running | Stopped | Same P0v3 plan; same MySQL/auth settings |
| `retailbcp01-fulfillment` Functions | Running | Stopped | FC1 Flex plan |
| `retailbcp01-payment` Container App | Running | Stopped | Consumption, min1/max2 |
| `retailbcp01-profile` Container App | Running | Stopped | Consumption, min1/max2 |
| `retailbcp01-aks` | Running | Stopped | One `system` pool, 2 x D2as_v5, autoscaling disabled |
| `retailbcp01-history` MySQL | Ready | Stopped | 8.4/B1ms/32GiB, Entra-only/private/TLSv1.2 |
| `retailbcp01-profiles` PostgreSQL | Ready | Stopped | 16/B1ms/32GiB, Entra/private |
| `retailbcp01-runner` | Deallocated | Deallocated | No temporary access |
| SQL `orders` | Online | Online, unchanged | Standard S0; no pause on this SKU |

Container Apps are stopped with the native ARM `stop` action. An earlier pass
scaled them to min0; min1/max2 was restored before the native stop so the
configuration matches Terraform's and the restart below needs no scale change.

**Automatic restart:** PostgreSQL restarts automatically after 7 days (around
2026-12-05); MySQL after 30 days (around 2026-12-28). Re-check server state before
then if keeping the lab paused. No stop automation was created.

## Restart in dependency order

```powershell
$sub = '<WORKLOAD_SUBSCRIPTION_ID>'
$rg = 'retailbcp01-private-rg'
$arm = "https://management.azure.com/subscriptions/$sub/resourceGroups/$rg/providers/Microsoft.App/containerApps"
```

1. Verify always-billable dependencies (SQL, Cosmos, Redis, Service Bus, private
   DNS, ACR, Key Vault). Start both databases and verify `Ready`:

```powershell
az mysql flexible-server start --subscription $sub -g $rg -n retailbcp01-history
az postgres flexible-server start --subscription $sub -g $rg -n retailbcp01-profiles
az mysql flexible-server show --subscription $sub -g $rg -n retailbcp01-history --query state -o tsv
az postgres flexible-server show --subscription $sub -g $rg -n retailbcp01-profiles --query state -o tsv
```

2. Start AKS and confirm `Running` with 2 system nodes. The private API server IP
   may change on restart: verify private DNS/access; do not delete/recreate private
   endpoints, and get approval if DNS repair is needed.

```powershell
az aks start --subscription $sub -g $rg -n retailbcp01-aks
az aks show --subscription $sub -g $rg -n retailbcp01-aks --query "powerState.code" -o tsv
```

3. Start payment, profile and History; wait for Running and dependency-backed readiness:

```powershell
az rest --method post --url "$arm/retailbcp01-payment/start" --url-parameters api-version=2026-07-01 -o none
az rest --method post --url "$arm/retailbcp01-profile/start" --url-parameters api-version=2026-07-01 -o none
az webapp start --subscription $sub -g $rg -n retailbcp01-history
```

4. Start fulfillment, then the storefront (do not toggle triggers or replay queues):

```powershell
az functionapp start --subscription $sub -g $rg -n retailbcp01-fulfillment
az webapp start --subscription $sub -g $rg -n retailbcp01-web
```

   Sign in from the user's own Firefox at
   `https://retailbcp01-edge-fwdkfqfegug2avff.b01.azurefd.net` and verify catalog,
   owned History and order reconciliation. `/healthz` 200 alone is not business recovery.

The runner is not required for serving; keep it deallocated unless approved
private checks need it, and deallocate afterwards.

## Costs that do not disappear

| Retained resource | Why costs remain |
| --- | --- |
| Shared P0v3 App Service plan, Flex plan | Provisioned plan continues billing with sites stopped |
| SQL S0 | Provisioned, no auto-pause on Standard |
| Cosmos, Service Bus Premium, Redis Balanced_B1, ACR Premium | No pause for these tiers |
| Front Door Premium/WAF, private endpoints, Private DNS | Base/hourly/storage charges |
| NAT gateway, public IP | Allocated while AKS/runner are stopped |
| AKS/VM disks, MySQL/PostgreSQL storage and backups | Storage bills while compute is stopped |
| Storage, Log Analytics, Application Insights, Key Vault | Data, ingestion and operations |

## Park / unpark (Service Bus Premium and Front Door Premium)

Service Bus Premium (1 MU, about $0.93/h, about $679/month) and Front Door Premium (base fee $330/month) cannot be paused, so the two are deleted ("parked") and recreated ("unparked"). List-price saving: about $1,009/month (the WAF policy, about $5/month, is kept; request/data charges are also saved). Run `scripts/park-retail.ps1 -Action Park|Unpark|Status -Subscription <id> [-Target All|ServiceBus|Edge] [-Prefix retailbcp01] [-Loyalty] [-Force] [-CustomerAppId <id>]`.

Three independent toggles: compute pause/resume (runbook above), Service Bus park/unpark (`-Target ServiceBus`) and Front Door park/unpark (`-Target Edge`); `-Target All` (default) is the park-all convenience. Compute resume never recreates Service Bus or Front Door, and unparking one never touches the other. Any combination works, e.g. compute running with both parked for backup/DR work.

| Compute | Service Bus | Front Door | Effect |
| --- | --- | --- | --- |
| running | parked | parked | Data tiers, AKS, apps up; no storefront URL, orders/fulfillment messaging unavailable |
| running | up | parked | Order flow works internally; no public edge |
| running | parked | up | Storefront loads; placing orders fails |
| paused | parked | parked | Lowest cost |

Apps tolerate a missing Service Bus: resume only starts resources and does not need the namespace; only the fulfillment trigger and order submission error until Service Bus is unparked (the app settings reference the same FQDN, which does not change). Without Front Door the web app is reachable only privately.

- Park refuses if queues hold active messages unless `-Force`; messages and dead-letter contents are lost with the namespace. It deletes the Service Bus private endpoint, namespace and Front Door profile (Front Door delete took about 15 min). Park after the pause steps above; unpark before the restart steps.
- Unpark deploys `infra-bicep/park-restore.bicep` (about 6 min; keep it in sync with `modules/workload.bicep`), approves the web app's Front Door private-link connection, patches the `x-azure-fdid` access restriction, host-based app settings and auth redirects, re-saves the route (needed or the edge returns 404 for about 30 min) and waits for `/healthz` = 200.
- Tested in sub <WORKLOAD_SUBSCRIPTION_ID>: the `*.azurefd.net` hostname and the Service Bus FQDN stayed identical; only the Front Door ID changed. Storefront `/` and `/healthz` returned 200 after unpark. Queue `fulfillment` and its role assignments were recreated.
- Pass `-Loyalty` if the loyalty VM tier is deployed (recreates the `loyalty-events` queue and receiver role).

### Relation to `deployment_mode`

`main.bicep` `deployment_mode` (default `app-only`) decides whether Service Bus Premium and Front Door exist at all (`full` only). In `app-only` they are never created, so there is nothing to park and a full `main.bicep` re-run will not recreate them. In `full`, park/unpark works as above. See `docs/production-architecture.md`.

## VM tiers (loyalty, WMS)

Pause: `az vm deallocate` on retailbcp01-lyw0, -lysql, -wmsapp, -wmsdb (and the runner). Restart: `az vm start` for -lysql and -wmsdb first, then -wmsapp and -lyw0; verify with the smoke tests in docs/vm-workloads.md. Disks, ILB, PLS, private endpoints, Key Vaults and Backup vault keep billing while deallocated.


## Zone-redundant deployments (zone_redundancy = true)

The lifecycle steps above describe the default single-zone deployment. With the zone-redundant configuration:

* AKS has three zonal nodes (min 3): confirm 3 `Running` nodes, one per zone, after `az aks start`.
* PostgreSQL and MySQL run zone-redundant HA on General Purpose: `az postgres|mysql flexible-server start` starts primary and standby; the 7/30-day automatic restart rule still applies.
* Azure SQL is a provisioned vCore General Purpose database (no pause, billed while online); Redis HA, the 2-instance web plan, Premium ACR and Cosmos remain billable while paused.
* Zonal VMs keep their zone on deallocate/start; start them only if capacity exists in that zone, else restore via ASR/recreate.
* Extra always-on cost versus single zone is roughly +$1,000/month; see [zonal-resiliency/bicep-zone-redundancy.md](zonal-resiliency/bicep-zone-redundancy.md).

## Data backups
Before a teardown, export data to the retained etailbcp01bkp account (CSV + native dumps); see [ackup-restore.md](backup-restore.md). Backups survive deletion of the workload RG.

## VM Scheduled Events (poller, Azure Monitor Agent, alert)

`infra-bicep/vm-scheduled-events.bicep` is a standalone, resource-group-scope template for the four VMs (loyalty `lysql`/`lyw0` on Windows, WMS `wmsapp`/`wmsdb` on Linux). VMs must be running when it is deployed. It adds:

- a Run Command per VM that installs an IMDS poller (Windows scheduled task `AzScheduledEventsPoller`, Linux systemd service `azscheduledevents`) writing to the Application event log (source `AzScheduledEvents`, 4100 heartbeat, 4101 event, 4102 approval, 4199 failure) or syslog `local4`;
- data collection rules and associations sending those logs to the existing `<prefix>-logs` workspace through Azure Monitor Agent;
- a scheduled-query alert (`<prefix>-vm-scheduled-events-alert`, 5 min) that fires when a scheduled event is logged; pass `actionGroupId` to notify.

Early approval of Reboot/Redeploy events is off by default (`approveEarly=false`).

```powershell
az deployment group what-if -g <workload-rg> -f infra-bicep/vm-scheduled-events.bicep -p name=<prefix> location=<region>
az deployment group create  -g <workload-rg> -f infra-bicep/vm-scheduled-events.bicep -p name=<prefix> location=<region>
```

Verify: Run Command output shows `state=Running` / `service=active`; in Log Analytics, `Event | where Source=='AzScheduledEvents'` / `Syslog | where ProcessName=='azscheduledevents'` and `Heartbeat` show each VM. Resource groups carry the tag `project=retail-resiliency`.
