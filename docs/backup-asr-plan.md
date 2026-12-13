# Azure Backup plan for the retail landscape (PLAN ONLY, nothing implemented)

Sub <WORKLOAD_SUBSCRIPTION_ID>, RG `retailbcp01-private-rg`, Sweden Central. Prices: Azure Retail Prices API (list, USD, Sweden Central, fetched today). Items marked (verify) rest on my recollection of Learn, not a page I re-fetched.

## 1. Summary table

| Resource | Azure Backup vault | Backup type | Frequency / retention | Native alternative / what we use |
|---|---|---|---|---|
| 4 VMs (lysql, lyw0, wmsapp, wmsdb) | **Recovery Services vault (RSV)**: exists, `retailbcp01-vm-rsv` | Disk snapshot + vault, app-consistent on Windows; file-consistent on Linux | Daily, 14d now. Recommend 30d daily + 12w weekly | Already protected (daily-14d, all Healthy) |
| SQL Server inside lysql | **RSV** workload backup (policy `HourlyLogBackup` already exists) | Full + differential + log (workload-aware) | Weekly full, daily diff, log every 15 min | Gives point-in-time restore. $32.5 PI |
| PostgreSQL inside wmsdb | RSV (PG-in-VM, verify GA/preview) | pg_dump-style workload | Daily | Fallback: nightly pg_dump to blob (existing scripts) |
| Runner VM | Not needed | Disposable | – | Rebuild from IaC |
| Azure SQL DB `orders` (S0, LRS backups) | **Not supported by Azure Backup** | Native PITR + LTR | PITR 7d default, LTR weekly 4w / monthly 12m | Change backup redundancy Local to Zone/Geo |
| PostgreSQL flexible `retailbcp01-profiles` (v16) | **Backup vault** (vaulted, logical) | Weekly full only (v1 limit) | Weekly, 12 weeks | Native PITR 7d (raise to 35d). v2 snapshot preview not yet recommended |
| MySQL flexible `retailbcp01-history` (8.4) | **Not supported by Azure Backup** | Native automated backup | Daily + log, 7d (raise to 35d, geo-redundant) | Keep mysqldump to blob |
| Cosmos DB `retailbcp01-catalog` | Backup vault has Cosmos vaulted backup (preview, verify) | Continuous (already Continuous7Days) | Move to 30-day tier | Native continuous is enough; Azure Backup adds $32.5 PI |
| Redis Enterprise `retailbcp01-cart` | Not supported | Cart cache | – | Optional RDB persistence/export; treat as rebuildable |
| Service Bus Premium | Not supported | – | – | Geo-DR alias; config is IaC; messages are transient |
| Key Vault (4) | Not supported | Soft delete + purge protection already on | – | Per-secret `az keyvault secret backup` into the backup account (encrypted blob, no values in repo); redeploy from IaC |
| ACR Premium | Not supported | – | – | Geo-replication to DR region, or rebuild with `az acr build`; images in git |
| AKS (private, 2 nodes) | **Backup vault** (AKS backup, needs extension + trusted access + snapshot RG) | Cluster state + PV disk snapshots | Daily, 7-30d | The cluster is stateless (data in managed DBs). Recommend IaC + manifests; optional AKS backup for manifests only |
| App Service (P0v3 plan, web + history) | Not supported by Azure Backup | Native App Service backup (plan tier OK) | Daily to storage | Redeploy from IaC and image. Low value |
| Container Apps, Functions (Flex) | Not supported | – | – | IaC + images. Flex Consumption has no built-in backup |
| Storage `retailbcp01func`, `vmpkg` | **Backup vault** operational (continuous) and/or vaulted blob backup | Blob | Operational 30d; vaulted daily | Contents are rebuildable; protect only if needed |
| Backup account `retailbcp01bkp` (CSV and dumps) | Vaulted blob backup into Backup vault (optional) | Vaulted blob | Daily, 90d | Already ZRS, soft delete 14d, lock. Add immutable policy |
| Foundry + project | Not supported | – | – | IaC. Agent definitions in repo. No AI Search present (none found) |
| IaC / docs / scripts | – | Git (GitHub) | Continuous | Already protected by the repo |

## 2. Vault choice rules (Learn: backup-support-matrix, backup-vault-overview)
- **RSV**: Azure VMs, SQL/SAP HANA in VMs, Azure Files, MARS/MABS/DPM.
- **Backup vault**: Blobs, Disks, PostgreSQL flexible, AKS, Cosmos/ADLS (newer).
- Redundancy (LRS/ZRS/GRS) must be set before the first backup. ZRS is supported in Sweden Central. Archive tier is not available on ZRS.
- Cross Region Restore goes to the **paired** region only (Sweden South). Disabled on our RSV today.
- **Non-paired DR region** (the DR plan): Azure Backup cannot target it. Options:
  - A second vault in the DR region, protecting a replicated VM or storage there.
  - Replicate the blob backup account `retailbcp01bkp` to DR with object replication or GZRS.
  - Redeploy from IaC and restore from the blob/CSV set.
- Recommend: keep the RSV GRS (data goes to Sweden South as a bonus) and rely on the blob exports plus IaC for the DR region.

## 3. Immutability and safeguards
- RSV currently has soft delete 14d + enhanced security on, immutability **Unlocked**. Recommend locking immutability and enabling Multi-User Authorization (Resource Guard in a separate subscription/tenant, needs a second team to approve).
- Backup vault: enable soft delete, immutability and MUA in the same way.
- The only policy risk: don't use exclusion tags or exemptions. Public network access to storage stays disabled.

## 4. Observed sizing (read-only)
- VMs (verified via `az disk list`, all Standard_LRS): lysql D4s_v5 = OS 127 + data 128 GB; lyw0 D2s_v5 = OS 127; wmsapp D2s_v5 = OS 30; wmsdb D4s_v5 = OS 30 + data 128; runner D2as_v5 = OS 64 (not protected). Protected total = **570 GB** (replaces the earlier ~700 GB assumption; each VM falls in the 50-500 GB tier or less, so one PI fee each).
- Verified support updates (Learn "What's new in Azure Backup"): Cosmos DB vaulted backup in a Backup vault is **preview** (policy-based, retention up to 10 years, soft delete/immutability; pricing effective 1 Jul 2026, $32.5/PI list) - keep native continuous backup as primary. PostgreSQL-in-Azure-VM workload backup: no Learn page confirming GA was found, so treat it as unsupported; use the existing nightly pg_dump export plus the RSV VM-level backup (file-consistent) for wmsdb.
- Data: SQL orders ~5.6M rows (bacpac 133 MB, max 10 GB), PG ~1 MB, MySQL ~3 MB gz, Cosmos ~5 MB. CSV 115 MB + dumps 142 MB in `retailbcp01bkp`.
- AKS 2x 64 GB node disks (no PVs known). PG/MySQL B1ms, 32 GB, 7d retention, no geo backup.
- Service Bus Premium and Front Door Premium **currently still exist**. The coordinator said they are deleted when parked; I did not verify the live state again. If deleted, there is nothing to back up for them. Both are rebuilt from IaC, and Service Bus has no data to preserve.

## 5. Monthly cost estimate (list prices, USD)

| Item | Basis | $/month |
|---|---|---|
| RSV VM protected instances x4 (existing) | $10 each (50-500 GB tier) | 40 |
| RSV VM backup storage (GRS $0.0448/GB) | ~700 GB source, ~30% churn with 14-30d retention, ~300 GB stored | ~13 |
| SQL-in-VM PI (lysql) | $32.5 | 32.5 |
| SQL-in-VM storage | few GB | <1 |
| PG-in-VM PI (wmsdb, if RSV supports) | similar to SQL tier, verify | 0 to 32.5 |
| Backup vault PG vaulted (profiles) | PI price for PG not returned by API (verify); data ~1 MB | ~5 to 13 |
| Cosmos DB continuous 30d | native, ~$0.20/GB tiny | <1 |
| Azure SQL LTR | 133 MB x 16 copies | <1 |
| PG/MySQL native retention 35d and geo-redundant | doubles backup storage up to the free allowance | <2 |
| Existing `retailbcp01bkp` + PE | ZRS, 257 MB, private endpoint | ~7 to 8 |
| **Core recommended (without optional PI)** | VM backup + SQL-in-VM + native + blob | **~95 to 110** |
| Optional: AKS backup | disk PI $13 + snapshots | 13 to 20 |
| Optional: vaulted blob on backup account | Blob PI $13 + ZRS ops | ~14 |
| Optional: Cosmos Azure Backup | PI $32.5 | 32.5 |
| Optional: DR-region storage replica | GZRS/object replication on 257 MB | ~1 to 3 |

Max with all optional items: about $190/month. The cost is dominated by per-instance fees, not data volume. The ~$40 for VM PIs is already being paid.

## 6. Compared with the existing blob backup (`retailbcp01bkp`)
- Blob backup is engine-neutral, cheap, restores onto any region or engine, and survives a full teardown, but it is manual/script-driven, has no point-in-time restore or schedule, and the VMs are not covered.
- Azure Backup gives managed schedules, retention, MUA and immutability, plus VM and SQL-in-VM point-in-time restore. It cannot cover Azure SQL DB, MySQL, Redis, Service Bus, ACR or Key Vault.
- Use both: Azure Backup for VMs/SQL-in-VM/PG, native PITR + LTR for the PaaS data, and the blob export as the portable DR copy.

## 7. Restore and RTO (estimates)
- VM restore: disk restore or full VM, ~30-90 min. SQL-in-VM point-in-time: ~30-60 min. RPO 15 min with logs, otherwise 24 h.
- Azure SQL PITR / LTR: ~15-60 min. PG/MySQL native PITR: 15-60 min. Vaulted PG "restore to files": ~1 h, then `pg_restore`.
- Cosmos continuous: restores to a new account, 1-2 h. Key Vault: secret restore or recover soft-deleted.
- Rebuild all from IaC + blob restore: several hours (documented in `docs/backup-restore.md`).

## 8. Parked-state effects
- Deallocated VMs: backups simply skip (failed or missed jobs), restore points remain. The cost is PI + storage, which continues while parked. Schedule backups only for running windows, or alert on missed jobs.
- Stopped PG/MySQL: automated backup and PITR pause. The vaulted PG backup fails while stopped.
- Service Bus and Front Door deleted: nothing to back up. Their config comes from IaC.

## 9. Phases and open decisions
1. Harden existing: lock RSV immutability, add MUA Resource Guard, 30d daily + weekly retention, enable SQL-in-VM policy (log every 15 min) on lysql.
2. PaaS native: SQL LTR + zone/geo backup redundancy, PG/MySQL 35d + geo-redundant backup, Cosmos 30d continuous.
3. Backup vault: PG flexible vaulted weekly; optional blob vaulted backup for `retailbcp01bkp`; AKS backup optional.
4. DR: replicate `retailbcp01bkp` to the non-paired DR region; Key Vault secret backups.
5. Automation: scheduled blob export (scripts exist) and a monitoring alert for missed jobs.

Decisions needed: (a) which non-paired DR region; (b) approve MUA with a Resource Guard owner; (c) include the optional Cosmos/AKS/blob vault items (~$60/month); (d) accept that PG vaulted backup is weekly-only (v1).

## 9b. Azure Site Recovery (ASR) addendum (revision)
MUA stays **disabled** for now (future hardening step).

**Supported / not supported**
| Resource | ASR? | DR approach |
|---|---|---|
| lysql (Windows, SQL), lyw0 (Windows/IIS), wmsapp, wmsdb (Linux) | Yes: Azure-to-Azure VM replication (Standard SSD/HDD LRS disks supported; 570 GB total) | ASR replication + recovery plan |
| runner VM | No need | Rebuild from IaC |
| AKS, App Service, ACA, Functions, ACR | Not ASR | Redeploy from IaC in DR region; ACR geo-replication; images via `az acr build` |
| Azure SQL DB | Not ASR | Failover group (or geo-restore from LTR/geo backup) |
| PG/MySQL flexible | Not ASR | Geo-redundant backup/geo-restore or cross-region read replica (Burstable B1ms cannot host replicas: needs GP) |
| Cosmos | Not ASR | Add a second region (multi-region account) or continuous-backup restore |
| Redis Enterprise | Not ASR | Active geo-replication (Enterprise) or rebuild (cache) |
| Service Bus Premium | Not ASR | Geo-replication/geo-DR alias; parked state = deleted, IaC rebuild |
| Key Vault, Storage | Not ASR | Secrets rebuilt/restored from backup; GZRS or object replication for `retailbcp01bkp` |

**Target region.** Ranking (non-paired): 1) Germany West Central, 2) Norway East, 3) Poland Central. Sweden South is the paired region (CRR / Backup GRS lands there) but is access-restricted for most subscriptions. **Blocker:** in sub <WORKLOAD_SUBSCRIPTION_ID> `az vm list-skus` returns 0 SKUs for germanywestcentral, norwayeast, polandcentral and swedensouth (1,052 for swedencentral), consistent with NotAvailableForSubscription: no VM can be created in any DR region until a regional-access/quota request is approved. Action: raise the access request first (the user's subscription owner), then re-check D2s_v5/D4s_v5. Until then ASR cannot fail over.

**Replication policy.** Recovery point retention 24 h (extend to 72 h if budget allows), app-consistent snapshot every 4 h (60 min for lysql), crash-consistent continuous; RPO typically seconds-minutes; use multi-VM consistency only for lysql+lyw0. Cache storage account (Standard LRS, in source region) and the vault in the **target** region (one Recovery Services vault in the DR region; the existing `retailbcp01-vm-rsv` is in Sweden Central and can't host target-region ASR).

**Network mapping / recovery plan.** Create a DR VNet with same address plan (or non-overlapping with failover IP config) + NSGs, map source VNet to DR VNet; keep private DNS zones linked. Recovery plan order: group 1 wmsdb + lysql; group 2 wmsapp + lyw0 (manual step: PaaS failover - SQL failover group, PG/MySQL geo-restore, Cosmos region); then Front Door/DNS repoint.

**Test failover.** Run into an isolated test VNet (no impact on production or replication); cleanup afterwards; schedule quarterly. Drill flow: pre-check replication health -> test failover recovery plan -> smoke tests (loyalty, WMS) -> cleanup -> record RTO. Real failover: unplanned failover, commit, re-protect (reverse replication) after Sweden Central returns.

**Interaction with Azure Backup.** Both can protect the same VM (ASR agent extension + backup extension; they run in different vaults). Keep ASR replication and Backup in separate vaults (ASR in the DR-region vault). Backup restore points are not replicated by ASR; after failover, re-enable Backup against a DR-region vault. Snapshot/crash-consistent apps conflict risk is low; schedule app-consistent ASR snapshots and Backup windows apart.

**Cost (list, USD/month; Retail Prices API).**
| Item | Basis | $/month |
|---|---|---|
| ASR instance fee | $25 x 4 VMs (same price in Germany WC, Norway E, Poland C) | 100 |
| Target replica disks | 570 GB Standard SSD/HDD LRS in the DR region (~$0.05-0.08/GB) | ~30-45 |
| Cache/log storage | ~20 GB Standard LRS | ~1 |
| Test failover (per drill) | 4 VMs ~6 h, D2s/D4s v5 | ~10 per drill |
| Recoveery-time VM compute | $0 until failover/test | 0 |
| **ASR total (steady)** | | **~$130-145** |

First 31 days of each protected instance are free for ASR. With ASR the combined plan is about **$225-255/month** core (backup $95-110 + ASR $130-145), up to ~$330 with all optionals. PaaS geo-replication (SQL failover group secondary, Cosmos second region, PG replica needing GP SKU) is additional and not included: indicative +$60-300 depending on choices; decide before implementation.

## 10. Sources
- https://learn.microsoft.com/azure/site-recovery/azure-to-azure-support-matrix
- https://learn.microsoft.com/azure/backup/whats-new
- https://learn.microsoft.com/azure/backup/backup-support-matrix
- https://learn.microsoft.com/azure/backup/backup-vault-overview
- https://learn.microsoft.com/azure/backup/backup-azure-database-postgresql-flex-support-matrix
- https://azure.microsoft.com/pricing/details/backup/ and https://prices.azure.com/api/retail/prices (serviceName eq 'Backup', swedencentral)

---

## Implementation status (sub <WORKLOAD_SUBSCRIPTION_ID>, Sweden Central; updated after deployment)

Implemented in `infra-bicep/backup-protection.bicep`, `modules/backup-workload.bicep`, `modules/vm-asr.bicep` (see `docs/backup-azure.md`). MUA is off, no purge, no policy exemptions.

| Workload | Vault / mechanism | Status |
|---|---|---|
| 4 VMs (lyw0, lysql, wmsapp, wmsdb) | RSV `retailbcp01-vm-rsv`, policy `daily-30d-weekly-12w` | Deployed; on-demand and scheduled backups Completed |
| SQL in lysql (LoyaltyDb) | RSV workload backup, policy `HourlyLogBackup` | Registered; full backup Completed (on-demand full needs retention of at least 45 days) |
| Blob `retailbcp01bkp` | Backup vault `retailbcp01-bvault` (ZRS), `blob-daily-30d` | Backup Completed |
| PostgreSQL `retailbcp01-profiles` | Backup vault, `postgres-weekly-12w` | Protection configured; vaulted backups FAILED with `RegionalAllocationFailed` (regional compute capacity for the backup worker). Fallback: PG built-in PITR plus pg_dump to blob (`docs/backup-restore.md`). Retry later |
| Azure SQL `orders` | Native PITR 14d plus LTR | Configured |
| ASR (4 VMs to germanywestcentral) | `retailbcp01-asr-rsv` in `retailbcp01-asr-rg` | Scaffold deployed (vault, policy, mappings, cache account, DR VNet). Enable-replication BLOCKED |

### Blockers
1. VM SKUs are `NotAvailableForSubscription` in germanywestcentral, norwayeast, polandcentral, swedensouth, northeurope, westeurope. A regional SKU access request is required (no policy bypass).
2. The ASR cache storage account is forced to `publicNetworkAccess: Disabled` by enforced policy, so ASR cannot use it. It needs a policy-compliant approach (for example private endpoint or an approved configuration) once SKU access exists.

### Notes
- SQL-in-VM and PG backups only run while the VMs/PG are running; the paused state skips them (restart to resume).
- Cross-region restore is only valid on GeoRedundant vaults; ZRS vaults reject the setting.
- Recurring cost: backup storage and vaults about $15-30/month; ASR would add about $25/VM/month (about $100) once enabled. Cache and DR storage add a little more.
- Park state: Service Bus and Front Door are parked; backup modules do not reference them.

---

## Data Replication vault (Microsoft.DataReplication/replicationVaults)

Researched from Microsoft Learn (ARM/Bicep reference for `Microsoft.DataReplication/replicationVaults`; ASR modernized replication-appliance articles). Read-only; no vault was created. Items marked (unverified) were not confirmed on Learn.

**What it is.** A third vault resource type, `Microsoft.DataReplication/replicationVaults`. `properties.vaultType` is `DisasterRecovery` or `Migrate`. API versions listed on Learn: 2021-02-16-preview, 2024-09-01 and 2026-05-01. It is a replication and migration control-plane vault. It does not store Azure Backup recovery points.

| | Recovery Services vault | Backup vault | Data Replication vault |
|---|---|---|---|
| Resource type | `Microsoft.RecoveryServices/vaults` | `Microsoft.DataProtection/backupVaults` | `Microsoft.DataReplication/replicationVaults` |
| Purpose | Azure Backup (VM, SQL/SAP in VM, files) and classic ASR | Azure Backup for newer workloads (PG, blob, disks, AKS) | Replication/migration (`DisasterRecovery` or `Migrate`) |
| In our landscape | `retailbcp01-vm-rsv`, `retailbcp01-asr-rsv` | `retailbcp01-bvault` | None |

**Scenarios (verified vs unverified).**
- Azure Migrate migration and modernization (agentless/appliance-based): uses a Migrate-type vault, per the `vaultType` enum. Which exact Azure Migrate flows provision it is (unverified); Learn does not list them on the resource reference.
- ASR modernized architecture for VMware VMs and physical servers: the Learn articles for the replication appliance still tell you to create an exclusive **Recovery Services vault**. Whether a `DisasterRecovery` Data Replication vault sits behind it is (unverified).
- Azure Local and Hyper-V modernized ASR: also documented with Recovery Services vaults (coordinator finding); DRV involvement (unverified).
- Azure-to-Azure ASR (our Sweden Central VMs): documented with a Recovery Services vault, and our scaffold already uses `retailbcp01-asr-rsv`. It does not use a Data Replication vault.

**Properties and limits.** The reference exposes `location` and `vaultType` (required). Identity and `publicNetworkAccess` settings are (unverified) for this resource type, so check the 2024-09-01 reference before any IaC. Region support, quotas and pricing were not found on Learn; assume no separate vault fee (unverified) and that the cost is the replication or migration service itself. Policy considerations: our enforced policies may require network and identity settings, so check them with a what-if before creating one.

**Verdict for our resources: not applicable.** All backup and DR for our VMs and PaaS uses a Recovery Services vault or a Backup vault, and A2A ASR uses a Recovery Services vault. No Data Replication vault is required or recommended. It becomes relevant only if we add on-premises VMware or physical servers, Azure Local, or Azure Migrate migration scenarios, in which case the portal wizard normally creates the vault, and Bicep should be written then against API 2024-09-01.
