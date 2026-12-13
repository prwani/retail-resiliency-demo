# VM tiers: Loyalty (Windows) and WMS (Linux) with Azure Site Recovery

Phase 1: design plus repo-side code. **Nothing is deployed.** Both IaC stacks keep the tier off by default (`vm_workloads = {}`),
and validation is `az bicep build` / `terraform validate` only. See the [DR plan](dr/dr-plan.md) (branch `prwani-dr-plan-and-drill-sop`) for tiers and the
secondary region (Norway East non-paired, Sweden South paired if access is granted).

| Component | OS / stack | Role | DR tier | RPO / RTO target | DR mechanism |
|---|---|---|---|---|---|
| **WMS** (back office) | Ubuntu 22.04 VMs: FastAPI container (from ACR) + PostgreSQL 16 on a VM | Stock, receipts, picks; feeds catalog availability | **1 (warm)**, alongside catalog and place-order | RPO <= 5 s typical (async streaming; 0 with sync option), RTO <= 15 min | PostgreSQL **streaming replication to a running standby VM** + scripted promotion; warm app VM; ASR on the DB VM as fallback |
| **Loyalty and rewards** (customer-facing) | Windows Server 2022: IIS + .NET 8 API VM(s) + SQL Server 2022 Standard VM | Points ledger, portal; consumes order events | **2 (cold)**, restored after Tier 1 | RPO <= 15 min (ASR) and effectively 0 for order-earned points via idempotent replay, RTO <= 4-8 h (ASR realistic 30-60 min) | **ASR** with VSS app-consistent points, ordered recovery plan |

## 1. Architecture

```mermaid
flowchart LR
  FD[Front Door Premium] -- Private Link --> PLS[Loyalty PLS + internal LB]
  subgraph primary [Sweden Central retail VNet 10.40.0.0/16]
    PLS --> LW[Loyalty web VM IIS + .NET API]
    LW -->|1433 SQL auth, pw in Key Vault| LS[(Loyalty SQL VM)]
    SB[Service Bus loyalty-events] --> LW
    ORD[AKS orders API] -. order events .-> SB
    WA[WMS app VM container] -->|5432| WD[(WMS PostgreSQL VM)]
    ACR[(ACR)] --> WA
    KV[(Dedicated Key Vaults)] --- WA
    KV --- WD
  end
  subgraph dr [DR region VNet 10.41.0.0/16, peered]
    WD -. streaming replication .-> WS[(WMS standby VM, warm)]
    WS --- WAS[WMS app VM warm]
    LW -. ASR .-> LWR[Loyalty replicas, cold]
    LS -. ASR .-> LSR[replica disks]
  end
```

### Network (private only, consistent with the existing deployment)

* Four subnets are added to the existing `<name>-vnet` (inline, so VNet updates never drop them):
  `vm-loyalty-web 10.40.13.0/27`, `vm-loyalty-sql 10.40.13.32/27`, `vm-wms-app 10.40.13.64/27`, `vm-wms-db 10.40.13.96/27`. DR mirrors them in `10.41.13.x`.
* One NSG per subnet: inbound only from within the VNet (HTTP 80 / 8080 / 1433 from the app subnet / 5432 from the app and standby subnets); Internet inbound denied.
  Outbound allows the ASR/monitoring service tags (`AzureActiveDirectory`, `AzureSiteRecovery`, `Storage.<region>`, `EventHub.<region>`, `AzureMonitor`, `AzureKeyVault`) and
  443/80 to the Internet **through the existing `runner` NAT gateway** for first-boot installs only. No public IPs, no RDP/SSH from the Internet.
* Operator access: Microsoft Entra login (`AADLoginForWindows` / `AADSSHLoginForLinux`) with `Virtual Machine Administrator Login` granted to the existing database admin group, via the existing private runner (or Bastion, not included). SSH key auth is public-key only (`ssh_public_key`); Windows admin password is generated per deployment and never used or output.
* Customer access to loyalty: an internal Standard Load Balancer + **Private Link Service** so Front Door Premium can reach the web VMs privately (add the origin and approve the connection in the Front Door step; not automated here).
* Outbound dependency on the internet at first boot (IIS hosting bundle from `aka.ms`, PostgreSQL PGDG apt repository) is a decision, see section 9.

### Integration with existing services

| Integration | Mechanism |
|---|---|
| Orders to loyalty | Orders outbox publishes `{ customerId, orderId, total }` to Service Bus queue `loyalty-events` (created here). Loyalty VM identity has *Azure Service Bus Data Receiver*. Points are inserted idempotently (unique `(CustomerId, OrderId)`), so redelivery and post-failover replay from the SQL outbox are safe. Orders-side publisher is a follow-up change (see "Orders to loyalty gap" below). **Implemented now:** the loyalty API consumes `loyalty-events` (malformed messages are dead-lettered, failures retry) and also exposes `POST /api/events/orders` (`{customerId, orderId, total}`, VNet-only, same idempotent path) so the orders service can integrate over HTTP without Service Bus; `GET /api/loyalty/{customerId}` reads points. **Still missing:** the call/publish from the orders API (an orders-side change) and caller authentication on that endpoint (Entra token validation for `api_audience`). |
| Loyalty reads profile | Calls profile/orders internal APIs over `https://orders.retail.internal` with a managed-identity token for `api_audience` (no change to `retail/auth.py`). |
| WMS to catalog/inventory | WMS API owns warehouse stock; a follow-up sync publishes availability to the catalog API (Cosmos). Phase 1 ships the WMS API only. |
| ACR | WMS image is built with `az acr build -r <acr> -t wms:1.0.0 vm-workloads/apps/wms` (from the private runner) and pulled by the VM's identity (`AcrPull`) through an Entra to ACR token exchange; no admin user. Loyalty is a zip: `dotnet publish` (approved NuGet feed in `nuget.config`), upload to the private `releases` blob container with `az storage blob upload --auth-mode login`. |
| Secrets | None in repo or IaC. Three dedicated RBAC-authorized Key Vaults (public access disabled, private endpoint into the existing `privatelink.vaultcore.azure.net` zone, purge protection, 7-day soft delete); the retail vault is not used or changed. `<name>-lykv` holds `loyalty-sql-app-password` (writer: `loyalty-sql` UAMI on the SQL VM, Secrets Officer; reader: `loyalty` UAMI on the web VMs, Secrets User). `<name>-wmskv` holds `wms-db-app-password` (writer `wms-db`, reader `wms-app`). `<name>-wmsrk` holds `wms-db-replication-password` (writer `wms-db`, reader `wms-standby`), a separate vault so the standby cannot read the app password. Roles are plain vault-scope RBAC on dedicated vaults, so no ABAC conditions or secret-scope pre-creation is needed. SQL Server on the VM uses SQL authentication, not Entra: Entra auth on SQL VMs needs tenant-wide Graph application permissions or the Directory Readers role, which are not allowed here. |
| Monitoring | Azure Monitor Agent + data collection rules (perf counters, Windows error events, Linux syslog) to the existing Log Analytics workspace. Alerts: add VM availability, SQL/Postgres service state, replication lag (`pg_stat_replication`), ASR RPO. |
| Backup | Separate Recovery Services vault (`<name>-vm-rsv`) with daily 14-day VM backup (enhanced policy). SQL-aware backup (workload backup) and PostgreSQL `pg_dump`/WAL archive are follow-ups. Backup is for corruption/rollback; DR is separate. |

## 2. Files

| Area | Path |
|---|---|
| Bicep | `infra-bicep/modules/vm-network.bicep`, `vm-instance.bicep`, `vm-workloads.bicep` (wired in `workload.bicep` / `main.bicep` / `gates.bicep`), `vm-wms-standby.bicep` and `vm-asr.bicep` (DR resource group, not yet wired into `main`; they ship with the DR branch's secondary-region parameters) |
| Terraform | `infra/vm_workloads.tf` (+ variables, outputs, tfvars example) mirroring the same resources |
| Bootstrap | `vm-workloads/scripts/` (`loyalty-web.ps1`, `loyalty-sql.ps1`, `wms-db.cloud-init.yaml`, `wms-standby.cloud-init.yaml`, `wms-app.cloud-init.yaml`, `asr-pre.sh`, `asr-post.sh`) |
| Sample apps | `vm-workloads/apps/loyalty` (.NET 8 minimal API + static portal, built and verified), `vm-workloads/apps/wms` (FastAPI + psycopg, Dockerfile using the approved PyPI proxy) |

Enable (when approved):
`param vm_workloads = { loyalty: true, wms: true, ssh_public_key: 'ssh-ed25519 ...' }` (Bicep) or the same object in tfvars. Gates require private mode and a public SSH key.

## 3. Replication design

### WMS: PostgreSQL streaming replication (primary DR) plus ASR (fallback)

ASR copies disks with crash-consistent points every ~5 min and app-consistent points on a schedule, so a PostgreSQL VM recovers with RPO of minutes and RTO of tens of minutes (VM boot plus crash recovery). That does not meet the Tier 1 target. **Physical streaming replication** ships WAL continuously (RPO seconds), the standby is already running, and promotion is one command (RTO minutes). Therefore:

* **Standby VM** (`vm-wms-standby.bicep`) in the DR region seeds itself with `pg_basebackup` over the peered VNets (replication slot `wms_standby_slot`), reading the replicator password from Key Vault.
* **Warm app VM** in DR (small B-series) runs the same ACR image pointed at the local DB IP; reads work on the hot standby, writes work after promotion. Can be deallocated to save money (`appRunning=false`).
* **ASR on the DB VM** (optional, default on) is the fallback: re-seed if replication breaks, rebuild after a promotion without a new base backup, and a second copy of the OS/config. It does not replace streaming.
* Sync option: `synchronous_standby_names` / `synchronous_commit = remote_apply` gives RPO 0 at the price of cross-region commit latency and write unavailability if the standby is down. Default is async, with an alert on lag.
* Prerequisites: VNet peering primary to DR (DR branch), the DR VNet linked to `privatelink.vaultcore.azure.net` (Key Vault reachability), ACR geo-replica, NSG allowing 5432 from the standby subnet (present).

**Promotion runbook (scripted, drill step in `dr-drill-sop.md`):**
1. Check lag/health: `select now() - pg_last_xact_replay_timestamp();` on the standby.
2. Promote: `sudo -u postgres /usr/lib/postgresql/16/bin/pg_ctl promote -D /pgdata/16` (or `select pg_promote();`).
3. Confirm `select pg_is_in_recovery();` = `f`; start/verify the DR app VM (`/healthz`), flip the `wms` internal DNS record or Front Door/Traffic origin priority.
4. Failback: rebuild the old primary as a standby of the new primary with `pg_basebackup` (or ASR re-protect), then planned switchover.

### Loyalty: ASR

Both VMs (web, SQL) are replicated to the DR vault with the policy in `vm-asr.bicep` (24 h of recovery points, app-consistent every 4 h, crash-consistent every 5 min, multi-VM consistency group across web+SQL).
SQL Server 2022 supports **VSS app-consistent** snapshots through its VSS writer (VM guest agent); ASR uses them automatically for the app-consistent points. Order-earned points are rebuilt after failover by replaying orders from the SQL outbox into `loyalty-events` (idempotent), which is why the Loyalty RPO for order data is effectively 0 despite ASR's minutes. If a stricter RPO is ever required: SQL Always On async availability group to a DR SQL VM (more cost, more ops).
IP handling: set the ASR target IPs to the DR twins (`10.41.13.36` for SQL) and switch Loyalty config to a per-region private DNS name (`loyalty-sql.retail.internal`) before first enable; Phase 1 uses the static SQL IP for simplicity.

## 4. Azure Site Recovery (Azure-to-Azure)

* **Vault and policy:** `vm-asr.bicep` creates the vault in the DR region, the A2A policy, source/target fabrics, protection containers, forward and reverse mappings and the cache storage account (source region, selected-network access via the `Microsoft.Storage` service endpoint on the VM subnets).
* **Per-VM protection (scripted, after VMs exist, because disk lists are dynamic):** `az site-recovery replication-protected-item create` (extension `site-recovery`) for `lyw0`, `lysql`, `wmsdb`, with target resource group, target VNet/subnet, target IP, cache storage and replica disk type. The Mobility service extension is installed by ASR; the VM subnets already allow its outbound service tags. Verify the OS is on the [ASR support matrix](https://learn.microsoft.com/azure/site-recovery/azure-to-azure-support-matrix) (Windows Server 2022 and Ubuntu 22.04 are supported; Azure Edition and Ubuntu 24.04 not used on purpose).
* **App-consistent snapshots:** Windows via VSS (SQL writer; runs automatically). Linux via ASR pre/post scripts at `/usr/local/ASR/Scripts/PreScript.sh|PostScript.sh`: `CHECKPOINT` then `fsfreeze -f /pgdata`, and a 30 s watchdog thaw so a lost post script cannot stall the database. Already installed by cloud-init on the DB VM.
* **Regions:** Norway East (non-paired) works for ASR to any region; Sweden South (paired) only after access is granted. No cross-region disk copies depend on pairing.
* **Recovery plan** (`Microsoft.RecoveryServices/vaults/replicationRecoveryPlans`, created by script once items exist; manual-action steps carry the runbooks):

| Order | Group | Action | Gate |
|---|---|---|---|
| 0 | Tier 1 (DR plan) | SQL failover group, Cosmos, AKS orders, Front Door origin | Catalog and place-order healthy |
| 0 (parallel) | **WMS** | Promote standby (`pg_ctl promote`), verify app VM, repoint DNS | `/healthz` 200, `pg_is_in_recovery() = f` |
| 1 | **Loyalty data** | ASR failover of `lysql` (latest app-consistent point), commit | SQL service up, `LoyaltyDb` online |
| 2 | **Loyalty web** | ASR failover of `lyw*`, run `loyalty-web.ps1` (new SQL host), attach to LB backend pool | `/healthz` 200 through ILB |
| 3 | Integration | Recreate `loyalty-events` if the namespace was rebuilt, replay outbox, enable Front Door origin via the DR PLS | New order earns points |

Test failover: ASR test failover into an isolated DR VNet (no impact on production, a few hours of compute), then cleanup. WMS test: promote a clone, never the live standby (use a second standby or a snapshot restore).

## 5. Chaos Studio ideas (needs `Microsoft.Chaos` registration, which is pending approval)

* Service-direct: **VM shutdown** on `wmsdb` (drives the promotion drill and alert), on `lysql` (ASR runbook trigger), `lyw*` (ILB failover).
* Agent-based (Chaos agent with the VM identity): CPU / memory / disk I/O pressure on SQL and PostgreSQL VMs; **network disconnect/latency** between app and DB subnets and between regions (stresses replication lag alert); **kill process** `postgres` or `w3wp`; **stop service** `MSSQLSERVER`; DNS failure.
* NSG fault (service-direct): temporarily deny 5432 from the standby subnet to test lag alerting and slot WAL growth.
* Regional loss cannot be injected; use ASR/promotion drills (see DR SOP) for region-level confidence.

## 6. Cost estimate (running 24x7, Sweden Central + DR; approximate USD/month, +-25 %, list prices, verify in the Azure Pricing Calculator before approval)

| Item | Primary | DR region |
|---|---|---|
| Loyalty web VM (D2s_v5, Windows license via Azure Hybrid Benefit, so Linux compute rate) | ~70 | 0 (ASR replica disks only) |
| Loyalty SQL VM (D4s_v5, Windows and SQL Server licenses via Azure Hybrid Benefit) | ~140 | 0 |
| Loyalty disks, ILB, PLS, package storage | ~85 | |
| WMS DB (D4s_v5 Linux) + app (D2s_v5 Linux) | ~210 | |
| WMS disks | ~35 | |
| WMS standby DB (D2s_v5) + app (B2s) + disks + cross-region traffic | | ~140 |
| ASR: 3 protected VMs x 25 (first 31 days free), replica disks, cache, recovery points | | ~175 |
| Backup vault (instances plus storage), AMA/Log Analytics ingest | ~45 | |
| 3 dedicated Key Vaults (loyalty, wms, wms-repl): 3 private endpoints at ~7.3 each, vault operations negligible | ~22 | |
| **Total** | **~607** | **~315** (**~920/mo**) |

* **Licensing (decided):** Windows Server uses "Use an existing Windows Server license" (`licenseType: Windows_Server`) and SQL Server uses `sqlServerLicenseType: AHUB`, covered by the tenant's Azure Hybrid Benefit (Terraform: `license_type = "Windows_Server"`, `sql_license_type = "AHUB"`). If AHB entitlement is ever missing, add roughly 65 (web) + 135 (Windows on SQL VM) + 290 (SQL Standard) per month. **ASR/DR:** set the replication item's license type to `WindowsServer` (`az site-recovery replication-protected-item create ... --license-type WindowsServer`, or Update Mobility settings) so recovered VMs keep AHB after failover; the DR Windows VMs are created by ASR, not by IaC.
* **Paused state:** deallocate all VMs (compute stops). Remaining: disks, ILB, backup, ASR license and replica disks, about 190-250/mo. Standby VM and ASR can be removed for a pure pause.
* **Drill cost:** ASR test failover of the Loyalty pair is roughly 5-15 per drill; WMS promotion test with a temporary clone about 1-3.
* Cheaper profile: loyalty SQL on D2s_v5, WMS DB D2s_v5, no WMS DB ASR, B-series web: about 350 total.

## 7. Terraform parity

Implemented in `infra/vm_workloads.tf` with the same variable shape, gates and names (see `docs/environment-parity.md`). The DR resources (`vm-wms-standby`, `vm-asr`) follow the DR secondary-region parity track in the DR backlog.

## 8. Validation done

`az bicep build` on `main.bicep` and all new modules (warnings only; BCP318 null-safety warnings are expected for conditional identities), `terraform fmt`/`validate`/`test` (no azapi provider needed), `dotnet build` of the loyalty API in a scratch copy, `py_compile` of the WMS app, PowerShell parse of the scripts. No `what-if`, no deployment, no cloud change. Also not validated: marketplace image availability and SKU/quota in Sweden Central, `Microsoft.SqlVirtualMachine` behavior and the Key Vault round trip from the VMs, the ASR resource shapes (a `what-if` in a scratch subscription would be the next step, with approval).

### Bootstrap behavior and in-guest smoke tests

* **SQL authentication (Graph removed):** Entra login on a SQL Server VM has two options and both need tenant-level directory read: `CREATE USER ... FROM EXTERNAL PROVIDER` and the SQL IaaS extension's `azureAdAuthenticationSettings` require the SQL VM identity to hold Graph `User.Read.All`/`GroupMember.Read.All`/`Application.Read.All` or Directory Readers ([Learn](https://learn.microsoft.com/azure/azure-sql/virtual-machines/windows/configure-azure-ad-authentication-for-sql-vm)). `CREATE USER [n] WITH SID = <clientId>, TYPE = E` avoids the lookup only once Entra auth is already enabled on the instance, and enabling it is the step that needs the grant. So the policy-compliant fallback is used in both IaC stacks: SQL auth with a generated password in Key Vault (no Entra settings on the SQL VM, no azapi). `loyalty-sql.ps1` enables mixed mode, creates `loyalty_app` (`db_datareader`/`db_datawriter`), stores the secret and fails non-zero unless a real SQL-auth login using the Key Vault secret returns `db_datawriter`. Trade-off: a password exists (rotate by re-running the bootstrap after deleting the secret version; web bootstrap must be re-run to pick it up).
* **WMS DB disk:** cloud-init waits up to 10 min for LUN 0, formats once, mounts by label (`wmsdata`) via fstab, and aborts if `/pgdata` is not mounted. The standby does the same. The app VM waits for the DB password secret in Key Vault.
* **WMS grants:** the schema is applied as `postgres`, then `wms_app` gets explicit table/sequence privileges and default privileges.
* **WMS UI:** `GET /` serves a minimal receive/pick page; `GET /api/stock` lists stock.
* **Identity model (UAMI vs system-assigned):** system-assigned identities per VM were evaluated and not used. ASR does not carry a source VM's system-assigned identity to the recovered VM: the failed-over VM gets a new principal ID (or none) and every role assignment, including the Key Vault secret reads and ACR pull, would be orphaned exactly when the DR plan needs them. User-assigned identities persist across failover and are attached to the target VM, so DR works without re-granting roles. Least privilege is kept by using one UAMI per role (writer vs reader), not one shared identity. Also, system-assigned role assignments can only be created after the VM exists, which forces bootstrap retries and per-VM role resources for scaled web VMs. The VMs additionally carry a system-assigned identity, used ONLY so the AADLoginForWindows extension installs (it requires one); it has no role assignments, and no script uses it: every IMDS token request passes the UAMI `client_id` explicitly (loyalty scripts, WMS cloud-init, smoke tests) and the Azure Monitor Agent is pinned to the UAMI with `authentication.managedIdentity` (`mi_res_id`) settings in both stacks. Key Vault ABAC secret-name conditions were tried and dropped (not a documented, supported isolation for secrets); isolation is now one dedicated vault per trust boundary instead.
* **Fail-loud bootstrap:** every bootstrap script exits non-zero on error: `loyalty-web.ps1` throws when the package cannot be downloaded (no more "IIS is ready" exit 0), `loyalty-sql.ps1` only tolerates 404 for the first-run secret lookup, the standby and app cloud-init retry role propagation then fail, and the smoke tests include negative checks that the web and app identities get 403 on secrets they must not read or write.
* **Smoke tests:** `vm-workloads/scripts/smoke-loyalty.ps1` (run on `lyw0`: IIS, site, `/healthz` over SQL auth, a real login with the Key Vault secret fetched via a managed-identity token, idempotent order event, portal) and `vm-workloads/scripts/smoke-wms.sh <db|standby|app>` (disk, PostgreSQL, grants, replication role; container, `/healthz`, UI, receipt/pick round trip). Run them with `az vm run-command invoke` (`RunPowerShellScript` / `RunShellScript`); both exit non-zero on failure. They create tiny test data (`smoke-*` customers, SKU `SMOKE`).

## 9. Decisions needed

1. **Approve any deployment and its cost** (about 920/mo running, 190-250 paused); I will not deploy without a yes.
2. **First-boot Internet egress via the runner NAT** (IIS hosting bundle, PGDG apt, Windows features) vs prebuilt golden images in an Azure Compute Gallery (cleaner, adds an image pipeline). Default here: NAT egress, outbound only.
3. **PostgreSQL 16 from PGDG on Ubuntu 22.04** (matches the managed Profile server) vs Ubuntu 24.04 with distribution packages (verify ASR support first).
4. **Async (default, RPO seconds) vs synchronous (RPO 0)** WMS replication.
5. **ASR on the WMS DB VM** as fallback (+~60/mo) or streaming only.
6. **ASR cache storage network posture** (selected networks plus service endpoints, shared key enabled as ASR requires) must be confirmed against MCAPSGovDeployPolicies; no exemptions will be requested.
7. **SQL on VM sizing** (licensing decided: Azure Hybrid Benefit for Windows Server and SQL Server; confirm core entitlement covers 2 + 4 vCPU plus DR failover use).
8. **Front Door private origin** for loyalty (PLS) and TLS: Phase 1 uses HTTP inside the VNet; internal-CA TLS on IIS/ILB is a follow-up.
9. **Secondary region** (Norway East vs Sweden South) and quota/SKU capacity check for D-series there.
10. **Who publishes orders to `loyalty-events`** (orders API change, outside this phase).

### Orders to loyalty gap (what is missing and the smallest change)

Nothing in the orders API currently sends order events to loyalty, so loyalty points stay at zero for real orders. The loyalty side is ready (queue consumer and `POST /api/events/orders`). The smallest change is in the orders service only, not `retail/auth.py`: when an order is committed, its existing transactional outbox row (or the existing post-commit hook) also publishes `{ \"customerId\": ..., \"orderId\": ..., \"total\": ... }` (JSON camelCase) to Service Bus queue `loyalty-events`. Needs: (1) the `Azure Service Bus Data Sender` role for the orders identity on the namespace (add next to `loyaltyBus` in both IaC stacks), (2) the namespace name as an orders setting, (3) `azure-servicebus` from the approved PyPI feed. Delivery is at-least-once and the ledger is idempotent on `(CustomerId, OrderId)`. HTTP to the loyalty ILB is the alternative but needs DNS and caller token validation on loyalty first.

## 10. Bicep execution results (subscription <WORKLOAD_SUBSCRIPTION_ID>, Sweden Central, primary side only)

Deployed with `infra-bicep/vm-targeted.bicep` (RG-scope, VM tier only; subscription-scope what-if is broken in this tenant, so RG what-if and `validate` were used: only Creates for the VM tier, no Modify on existing resources). Two stages: A (loyalty infra, `loyaltyWebCount=0`) then, after the `wms:1.0.0` image (`retailbcp01acr.azurecr.io/wms@sha256:a8d9c327...`) and `loyalty.zip` (sha256 `5337e682...`) were built on the in-VNet runner and published, B (all VMs). No public IPs exist; ILB frontend is `10.40.13.4` (loyalty), SQL `10.40.13.36`, WMS app `10.40.13.68:8080`, WMS DB `10.40.13.100`.

Smoke tests (in-guest, including negative 403 checks): loyalty, `wmsdb` and `wmsapp` all PASS. The orders-to-loyalty publisher is still not part of this deploy, so only the loyalty `POST /api/events/orders` path is verified.

Private access: no Bastion or VPN exists. Use `az vm run-command invoke` from an authorized shell (for example `curl http://10.40.13.4/` on `retailbcp01-lyw0`), or add a Front Door origin through the PLS `retailbcp01-loyalty-pls` (not automated).

### Defects found and fixed (the Terraform VM tier likely has the same ones)
1. Bicep: `existing` Key Vault declarations shared names with the vault loop; ARM rejects that. Now `kvs[i]` is referenced directly.
2. The loyalty-web subnet needs `privateLinkServiceNetworkPolicies: Disabled` or the PLS cannot be created.
3. `loyalty-sql.ps1`: `NT AUTHORITY\SYSTEM` is not sysadmin on the SQL image (CREATE DATABASE denied). The script now grants it once through local single-user-mode recovery.
4. `loyalty-sql.ps1`: sqlcmd needs `-I` (QUOTED_IDENTIFIER) for the schema's filtered index.
5. `loyalty-sql.ps1`: the Windows firewall blocked 1433; a rule scoped to the web subnet is now created.
6. `loyalty-web.ps1`: `Stop-WebAppPool ... -SilentlyContinue` still threw on the first run (pool does not exist); guarded with `Test-Path`.
7. `smoke-loyalty.ps1`: `}$cust = ...` on one line made `$cust` an argument to `Check`, so the order-event test posted a null customer (400).
8. A failed Run Command still reports the ARM deployment as Succeeded, so always check `instanceView.executionState` of `bootstrap-*`.
9. Commit 32a6b51 changes Windows `computerName`; computerName is immutable, so re-applying it to VMs created before it (`retailbcp01-lyw`, `retailbcp01-lys`) is rejected. Keep the old names on this environment or recreate the VMs.
   **Reconciled:** both stacks now keep the original first-15-characters name (`retailbcp01-lyw`, `retailbcp01-lys`, so no Modify on the deployed VMs) and use the compact `prefix+role` form (`nsretailb8falyw0`) only when that name would end in a dash or collide (replica index 1-9). A Terraform test pins both real prefixes.

### Terraform parity with the Bicep fixes (items 1-8)
Terraform already had the loyalty-web `privateLinkServiceNetworkPolicies` setting and has no duplicate vault declarations; it now shares the fixed `loyalty-sql.ps1` (-I, firewall rule scoped to the web subnet via the `WebCidr` run-command parameter, single-user-mode sysadmin grant), `loyalty-web.ps1` and `smoke-loyalty.ps1`. Use `vm-workloads/scripts/check-bootstrap.ps1 -Subscription <id> -ResourceGroup <rg> -Prefix <name>` after any apply to read the run commands' `instanceView` (a failed script still reports the deployment as Succeeded).

### Identity repair (extensions)
VMs are now `SystemAssigned, UserAssigned` (see section 8). Changing `wms-db.cloud-init.yaml` (explicit `client_id`) changes first-boot `customData`, which Azure treats as immutable: this only matters for the Bicep-deployed WMS DB VM (`retailbcp01-wmsdb`), which must be recreated (or left out of the next targeted deploy) before the updated template is re-applied. The Terraform stack has not deployed VMs yet.

### Power state
VMs are deallocated after testing. Start order: `lysql`, `wmsdb`, then `wmsapp`, `lyw0` (`az vm start`). Deallocated VMs still bill disks, the ILB/PLS, private endpoints and backup.
