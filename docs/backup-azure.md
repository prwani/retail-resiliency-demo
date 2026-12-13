# Azure Backup (Bicep deployment)

Adds managed Azure Backup on top of the blob exports in `docs/backup-restore.md`. Multi-user authorization (MUA)
is intentionally **not** enabled; it is a future hardening step. Nothing here changes `main.bicep` or
`workload.bicep`, so it is independent of park/unpark.

## What is protected

| Resource | Mechanism | Schedule / retention |
|---|---|---|
| 4 VMs (lysql, lyw0, wmsapp, wmsdb) | Recovery Services vault `<name>-vm-rsv` (already in `vm-workloads.bicep`) | `daily-14d` (existing); new policy `daily-30d-weekly-12w` = daily 30d, weekly 12w, monthly 6m. Re-point items with `az backup item set-policy` |
| PostgreSQL flexible `<name>-profiles` | Backup vault `<name>-bvault`, vaulted logical backup (weekly only in v1) | Weekly Sunday 02:00 UTC, 12 weeks; restore = files to a container |
| Blob backup account `<name>bkp` (`csv`, `db-native`) | Backup vault, vaulted blob backup | Daily 03:00 UTC, 30 days |
| Azure SQL `orders` | Native PITR + LTR (not an Azure Backup vault workload) | PITR 14d; LTR weekly 4, monthly 12, yearly 1 |
| Cosmos, MySQL, Redis, Service Bus, Key Vault, ACR, App Service, ACA, Functions, Foundry | Not supported by Azure Backup | Native Cosmos continuous backup, MySQL automated backups, IaC redeploy, blob exports |

The Backup vault lives in `<name>-backup-rg` so it survives a teardown of `<name>-private-rg`. Redundancy
defaults to ZoneRedundant (Sweden Central); use `GeoRedundant` for cross-region restore (paired region only).

## Deploy (after a go-ahead; nothing is deployed by this PR)

```powershell
az deployment group what-if -g retailbcp01-backup-rg -f infra-bicep/backup-protection.bicep
az deployment group create  -g retailbcp01-backup-rg -f infra-bicep/backup-protection.bicep
```

Parked state: pass `-p protectPostgres=false` while PostgreSQL is stopped or absent (vaulted backups fail on a
stopped server), and `-p protectSql=false` if the SQL server is absent. Do not deploy while a park/unpark
deployment is running. The blob account is reached through the vault's trusted-service path; if the first backup
fails because of the account firewall, add the vault to the account's resource-access rules.

Cost: Backup vault protected-instance fees ~$13/month per blob account instance plus the PostgreSQL instance and
vault storage (tiny for current data); see the plan for the full estimate.

## Deployment results and ASR status (sub <WORKLOAD_SUBSCRIPTION_ID>)

- Blob (Backup vault) on-demand backup: Completed. VM (RSV) on-demand backups: Completed for wmsapp and lyw0 (taken while deallocated, disk level).
- PostgreSQL vaulted backup: first run failed with `RegionalAllocationFailed` (regional compute capacity for the backup worker, not a configuration issue); a retry was started. Re-run later if it fails again.
- `featureSettings` (cross-region restore) is only sent for GeoRedundant vaults; ZRS vaults reject it.
- ASR scaffold deployed to `retailbcp01-asr-rg` (germanywestcentral): vault, policy `a2a-24h-app-240m`, fabrics, mappings, cache account and DR VNet `retailbcp01-dr-vnet`. `agentAutoUpdateStatus` is `Disabled` because `Enabled` needs an automation account.
- Enable-replication is blocked: (1) the cache storage account is forced to `publicNetworkAccess: Disabled` by enforced policy, so the ASR service cannot reach it; (2) VM SKUs (e.g. D2s_v5) are `NotAvailableForSubscription` in germanywestcentral, norwayeast, polandcentral, swedensouth, northeurope and westeurope. Request regional SKU access via a support request (Compute quota/region access) for the DR region; no policy bypass is used.
