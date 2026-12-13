# Data migration plan for zone-resilient configurations

Read-only assessment, 2026-12-02, subscription <WORKLOAD_SUBSCRIPTION_ID>, Sweden Central, RG `retailbcp01-private-rg`. Nothing was changed. The environment was paused during the checks, so sizes are the last metric values (taken while it was running) and no restore was test-run.
Related: [recommendations.md](recommendations.md).

## Short answer
- **No full data reload is needed for the PaaS databases (PostgreSQL, MySQL, Azure SQL) in the likely path.** Compute tier / HA / zone settings change in place, or a PITR restore into a new resource is used.
- **A copy or restore into a new resource is needed for:** Cosmos DB (zone redundancy not enabled in place here), the 5 VMs (zones are immutable), and possibly Redis.
- **Backups exist for most stores and can be reused in the restore-into-new-resource cases, but not for every store**: Redis has no persistence or backup, Cosmos and Azure SQL are PITR-only, and Azure SQL has no long-term retention.
- **All data volumes are small** (a few GB for the PaaS databases, 2 x 128 GB VM data disks), so copy/restore times are minutes to about an hour per store. The risk is the cutover and the number of steps, not the copy time.
- Durations are estimates from sizes and typical Azure behavior, not measured. Nothing has been timed.

## Live backup state
| Store | Size (last metric) | Backup config | Last good backup / restorable from |
|---|---|---|---|
| Azure SQL `orders` (S0, 10 GB max) | ~1.3 GB | Automatic PITR, 7 days, differential every 24 h. Backup redundancy **Local (LRS)**. LTR policy empty (no long-term retention). | Earliest restore point 2026-11-27 05:43 UTC; PITR available |
| Cosmos `retailbcp01-catalog` (db `retail`, container `products`, 400 RU/s) | ~10 MB | **Continuous (Continuous7Days)**, 7-day PITR, single region, not zone-redundant | PITR to a new account within 7 days |
| PostgreSQL Flexible `retailbcp01-profiles` (B1ms, HA off) | ~4.4 GB used (32 GB disk) | 7-day PITR, geo-redundant backup **disabled** | Earliest restore 2026-11-27 05:33 UTC |
| MySQL Flexible `retailbcp01-history` (B1ms, HA off) | ~0.7 GB used (32 GB disk) | 7-day PITR, geo-redundant backup **disabled** | Earliest restore 2026-11-28 08:28 UTC |
| Redis Managed `retailbcp01-cart` (Balanced_B1) | ~2 MB | **No persistence, no backup** (`persistence` null, AllKeysLRU, no clustering) | None |
| `wmsdb` VM (WMS PostgreSQL; OS 30 GB + data 128 GB, Standard LRS, no zone) | not measured | Azure Backup vault `retailbcp01-vm-rsv`, policy `daily-14d` (14 days, 2 days instant restore) | 2026-12-02 01:13 UTC, Completed, health Passed |
| `lysql` VM (loyalty SQL Server; OS 127 GB + data 128 GB, LRS, no zone) | not measured | Same vault and policy | 2026-12-02 01:13 UTC, Completed, health Passed |
| `wmsapp` (OS 30 GB), `lyw0` (OS 127 GB) | n/a (no data store) | Same vault and policy | 2026-12-02 01:06 / 01:08 UTC, Completed |
| `retailbcp01func` storage | n/a | Blob soft delete 7 days; **already Standard_ZRS** | n/a |
| `retailbcp01vmpkg` storage | n/a (installer packages) | No soft delete, no versioning; still **Standard_LRS** | n/a |

Vault `retailbcp01-vm-rsv`: standard-tier storage GeoRedundant, **cross-region restore disabled**, soft delete on (14 days), immutability Unlocked. The `runner` VM is not backed up.
Not checked: the number of recovery points held per VM; sizes of data actually used inside the VMs; the schedule time in the policy (the API returned none).

## Per-store plan
### Azure SQL `orders`
1. **Zone-redundant option:** S0 (DTU) can't be zone-redundant here; the platform rejected it earlier (`ProvisioningDisabled`). Needs a vCore General Purpose (or Premium/Business Critical) zone-redundant database. Zone-redundant availability for the chosen vCore tier in Sweden Central must be confirmed.
2. **Method:** (a) change tier in place with zone redundancy on, a scaling operation that stays online and drops connections briefly at the end (no reload); or (b) PITR-restore or copy into a new database created with the target tier and zone redundancy, then switch the connection string.
3. **Backups:** existing backups are LRS and tied to the old database. A PITR restore can seed a new zone-redundant DB. The old LRS backups aren't converted; set the backup storage redundancy of the new DB to Zone (verify availability) and expect new backups only to use it. Add LTR if wanted.
4. **Duration/downtime:** ~1.3 GB, so a copy or tier change takes roughly 5-30 minutes. Downtime is seconds to a couple of minutes at cutover (in-place) or the cutover window (new DB).
5. **Rollback:** keep the old S0 DB untouched until validated, and re-point the connection string. For in-place, scale back down (data intact); PITR gives a 7-day safety net.

### Cosmos DB `retailbcp01-catalog`
1. Zone redundancy can't be enabled in place on this subscription (AZ migration capability disabled; error seen earlier). Needs a new zone-redundant account (or a Microsoft support enablement).
2. **Method:** create a new account with zone redundancy, then either PITR-restore the existing account (continuous backup, new account) or copy the `products` container (~10 MB) with a migration tool or an app re-seed from the catalog source. Restoring into a zone-redundant target should be validated; a copy is safer.
3. **Backups reusable:** yes, via continuous-backup restore to a new account, subject to the zone-redundancy gotcha above.
4. **Duration/downtime:** minutes for the data; the account creation itself is minutes. The catalog is read-mostly, so a short read-only window or a dual-write-free switch of the endpoint is enough. Tier 1 (RTO <= 15 min) is easily met by the data size; the private endpoint and DNS work are the long part.
5. **Rollback:** leave the old account running; switch the app setting back.

### PostgreSQL Flexible `retailbcp01-profiles` and MySQL `retailbcp01-history`
1. **Zone-redundant HA needs General Purpose or Memory Optimized compute; Burstable B1ms can't use it.**
2. **Method (in place, no reload):** change compute to General Purpose (restart, typically a few minutes), then enable zone-redundant HA (standby is built in a second zone). Alternatively PITR-restore into a new GP + ZR-HA server (data is copied from backup, ~4.4 GB and ~0.7 GB, minutes to ~30 minutes).
3. **Backups reusable:** yes; PITR restore works within the 7-day window and the geo-redundant option is off (single region, matches the no-secondary-region decision). Backups themselves are stored zone-redundantly in regions that support zones, per the product docs; not verified live.
4. **Duration/downtime:** compute change plus HA enable is roughly 10-45 minutes total with one or two short restarts (estimate); use a maintenance window. Tier 2 RTO (<= 4 h) is comfortably met. Note: these servers auto-start from Stopped after 7 days (PG) and 30 days (MySQL).
5. **Rollback:** disable HA and scale back to Burstable (in place), or keep the old server until validated; PITR as a safety net.

### Redis Managed `retailbcp01-cart` (Balanced_B1)
1. No persistence and no backup. The cart is ephemeral cache data; about 2 MB.
2. **Method:** whether HA/zone redundancy can be enabled on the existing Balanced_B1 instance should be verified against current product docs. If not, create a new instance with HA on and re-point the app. Cart contents are not migrated (they rebuild from user activity); in-flight carts are lost at cutover.
3. **Backups reusable:** none exist. If cart persistence matters, enable RDB/AOF persistence on the new instance (cost and tier limits to be checked).
4. **Duration/downtime:** about 10-30 minutes to provision; cutover is an app setting switch with all carts reset.
5. **Rollback:** keep the old instance until validated.

### WMS PostgreSQL VM (`wmsdb`) and loyalty SQL Server VM (`lysql`)
1. VM and disk zones are immutable: a **new zonal VM and disks** are required (recreation), not an in-place change.
2. **Method:** quiesce the application, take a native dump first (`pg_dump` / SQL Server `BACKUP DATABASE`) as the authoritative copy, then either restore from Azure Backup ("create new VM" lets you pick a zone) or snapshot the disks and build a new VM from them in the target zone. Azure Backup snapshots of the Linux PG VM are only crash-consistent unless pre/post scripts are used; the SQL Server VM gets VSS (application-consistent) backups. Prefer the native dump or a fresh backup right before cutover over the nightly backup.
3. **Backups reusable:** yes, the 01:13 UTC backups completed and are healthy (restore not test-run). Gotchas: the vault is GRS but cross-region restore is disabled, so recovery is in-region only (fine for zone moves); restored VMs lose NIC/NSG/private IP mappings and need re-attachment; VM extensions and the backup registration of the new VM need re-protecting; instant restore points are only kept 2 days.
4. **Duration/downtime:** two 128 GB data disks plus OS disks; restore from the vault is roughly 30-90 minutes per VM (estimate), snapshot-based copies 15-45 minutes. Parallel restores are possible. Downtime is the whole window for each VM unless a final delta is applied, so plan 1-2 hours per VM. This is the largest item against the Tier 1 RTO <= 15 min for WMS; zonal VMs reduce the RTO of an actual zone loss, but the migration itself is a planned outage, and the single-instance VM still has no standby in a second zone.
5. **Rollback:** do not delete the original VM, its disks or its backups until the new VM passes checks (deallocate the old one instead). Switch back by restarting the old VM and re-pointing app settings.

### Storage accounts
- `retailbcp01func`: already Standard_ZRS. Done, no reload.
- `retailbcp01vmpkg`: a ZRS conversion was submitted earlier; it still shows Standard_LRS and no migration detail was returned. Conversion is a live in-place migration (no downtime, no reload), takes days to weeks, and can't be cancelled. If it is not progressing, the contents (installer packages) are re-creatable from source. No backup or soft delete exists, so this store has no restore option.

## Overall sequencing and time (estimate)
1. Tier 2 PaaS (PG, MySQL): in place, one maintenance window of ~1 hour.
2. Azure SQL + Cosmos: ~2 hours including DNS and private endpoint work.
3. Redis: ~30 minutes.
4. VMs (`wmsdb`, `lysql`, `wmsapp`, `lyw0`): 1-2 hours each, in parallel, ~3-4 hours total, with the existing backups retained as rollback.
Total elapsed is about half a day, with most of the time spent on the VMs and on validation.

## Decisions / open items
- Approve the vCore tier for Azure SQL (cost) and General Purpose compute for PG/MySQL (cost), see the cost estimates in [recommendations.md](recommendations.md).
- Whether Cosmos should be re-created in a new zone-redundant account or enablement requested from Microsoft.
- Take a fresh native backup of each database before any change; run a restore test (not done yet) for at least `wmsdb` and `lysql`.
- Consider enabling cross-region restore on a new vault only if a secondary region is ever added; it can't be changed on this vault once items are protected.
