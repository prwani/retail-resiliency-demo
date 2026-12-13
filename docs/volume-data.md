# Reproducible volume data for backup and DR preparation

The generated default fixture contains **1,000,000 active-order records,
100,000 profiles, 250,000 historical orders and 10,000 products**:
**1,360,000 business records and 5,920,000 total relational rows** including
payment intents/journals, outbox, consumer receipts and notifications.

The full fixture was generated and independently checked locally. Its exact
row counts and per-table SHA-256 content digests are preserved in
[`data\retail-v1-manifest.json`](../data/retail-v1-manifest.json).
Database binaries are excluded from Git and stay at
`.local\datasets\retail-v1\`; reproduce them rather than checking in gigabytes.
The same fixture was subsequently generated on the private Azure runner,
matched against this logical manifest, uploaded to private Blob with managed
identity, and downloaded into a separate ingestion copy. All six file hashes
and sizes matched across the Blob round-trip (1,212,123,721 bytes including
metadata). Nothing was uploaded from the laptop.

**Azure status, 2026-11-27:** all three selected roles completed full logical
hash readback: SQL10,000 products/1,000,000 orders/1,000,000 payment intents/
980,000 payments/980,000 outbox rows/800,000 receipts/800,000 notifications;
PostgreSQL100,000 profiles and Cosmos10,000 products. The native SQL capacity
pilot passed and no database scale-up was needed. Durable pre-activation receipt
`/opt/retail/private-volume-baseline-evidence.json` captures every table hash.
MySQL's250,000 historical rows remain staged, not loaded. Native SQL data usage
was1,263,730,688 bytes (about1.18GiB) against its10GiB maximum after loading;
this is not a billable-storage estimate.
Both Functions triggers are now enabled after the warm-replica serving fix.
Five pending events captured before activation subsequently passed actual
publish/fulfilled-order/receipt/notification readback, with successful real
Service Bus-trigger executions. The initial180,000-event backlog was178,931
at the last read; the Service Bus queue had zero active/dead-letter messages.
At the current publisher's
maximum10 events per5s, draining them takes at least25h, before dependency
latency/retries. Active processing legitimately changes baseline
order/outbox/receipt hashes; preserve the pre-activation receipt rather than
expecting the original immutable hashes now. This does not establish
fresh-order or customer-browser fulfillment readiness.

## Generate, resume and verify

```powershell
.\.venv\Scripts\python.exe -m retail.datasets generate
.\.venv\Scripts\python.exe -m retail.datasets verify
```

Default seed is `northstar-volume-v1`, with a fixed UTC as-of date of
2026-01-01. Use `--as-of 2026-11-26T00:00:00+00:00` or another explicit
timestamp when age-relative tests need a different reference. A changed
seed/date/count requires a new output directory; use a different seed as well
if loading multiple datasets into the same Azure targets.

Generation commits at most 1,000 business records and their related rows
per batch by default (`--batch-size` accepts 1-5,000). Checkpoints commit
in the same transaction. Rerunning the same command resumes without duplicating
completed batches. One operation per dataset is allowed through a named
operation lock. After a hard shutdown, confirm the recorded process is stopped
before removing only that specific stale lock.

Adjust each store independently:

```powershell
.\.venv\Scripts\python.exe -m retail.datasets generate `
  --output .local\datasets\retail-large-history --seed northstar-history-v2 `
  --orders 1000000 --profiles 1000000 --history 1000000 --products 10000
```

That optional profile places at least a million records in each relational
business domain. It has **not** been generated or costed as the default.

IDs, names, categories, line items, prices, timestamps and customer relationships
are deterministic and synthetic. No real address, email, card or personal data
is used. Orders have 1-3 items, two possible quantities, shared profiles and
consistent payment/outbox/receipt relationships. Status mix is 80% fulfilled,
18% paid with pending outbox work, 2% payment-pending with original retry intent.
Historical rows are 210-729 days old relative to the as-of date. Product
descriptions include deterministic variation rather than identical blank rows.

This is a point-in-time database fixture, not a replay of every sale or an
approved archive policy. A product's stock is its snapshot remaining quantity.
Do not silently point the interactive preview at these separate fixture files.
The application catalog uses 24-item cursor pages; relational history/order
views are customer-scoped and bounded.

## Local backup/readback rehearsal

```powershell
.\.venv\Scripts\python.exe -m retail.datasets snapshot `
  --destination .local\backups\retail-v1-copy
.\.venv\Scripts\python.exe -m retail.datasets verify `
  --output .local\backups\retail-v1-copy
```

The snapshot uses SQLite's backup API, not a live-file copy, and verifies all
table digests after readback. The target must be new; nothing is overwritten
or deleted. Generation/loading is locked, but this is not a distributed
cross-database consistency mechanism. Keep bulk fixtures quiescent.
Small-fixture backup/readback is covered by tests. These operations do not
test Azure native backups, regional restore, replicas or failover.

## Gated Azure loading

Intended subscription: **`<HUB_SUBSCRIPTION_ID>`**.
Selecting it did not authorize or perform deployment, authentication,
cloud loading, backup, failover or fault injection.

After separate deployment/data-write approval:

1. Complete [deployment release gates](deployment.md), database grants and
   explicit schema initialization. Run the schema initializer after adding this
   version so `dataset_loads` exists in each relational target.
2. Copy `data\azure-targets.example.json` to a local target file and replace
   every placeholder with exact approved lab database/container ARM IDs.
   Verify each provider's API version for the selected Azure cloud. Never point
   this fixture loader at production or share an active user workload.
3. Use a scoped loader identity with Reader on the exact approved ARM resources
   and only the required data-plane insert/select/checkpoint permissions.
   Supply `POSTGRES_USER`/`MYSQL_USER`, tenant identity and trusted root settings.
   Use a runner with private DNS/routes for private deployments.
4. Pause application writers/consumers for a consistent initial load. Relational
   tables load sequentially, not in one cross-table million-row transaction;
   partially completed loads are not ready for business traffic.

An example **future, explicitly mutating** command:

```powershell
.\.venv\Scripts\python.exe -m retail.datasets load-azure `
  --targets .local\azure-targets.json --role orders `
  --subscription-id <HUB_SUBSCRIPTION_ID> `
  --confirm-azure-write
```

Run separately for `profile`, `history`, and `catalog` after their approvals.
The loader confirms exact target and server-parent IDs using scoped ARM GETs,
then derives endpoints from the confirmed resource properties. There is no
subscription/resource-group scan or connection-string fallback. The explicit
subscription gate rejects other subscriptions. No ARM create/update is issued.

Relational batches atomically record load cursors; a failed batch rolls back.
Cosmos uses deterministic upserts and defaults to five writes/second; replay
is safe but billed again. It does not create containers or scale RU/s. Inserts
never truncate application tables; namespace conflicts fail instead of being
silently overwritten. Verification compares actual loaded table counts and
logical hashes, not attempted inserts or HTTP 200. This loader's Azure path is
implemented but **not live-verified**.

Load before enabling Functions, or expect 180,000 paid-order fixture events
to enter fulfillment. Draining them deliberately changes hashes. Preserve the
baseline manifest, then establish a new authoritative checkpoint before a
recovery measurement. Do not use the initial frozen-fixture digest as the
expected state after valid business writes.

## Measured storage and approximate cost implications

| Default local artifact | Bytes | Approx. GiB |
|---|---:|---:|
| SQL-mapped orders/inventory/payment/outbox dataset | 1,150,861,312 | 1.072 |
| PostgreSQL-mapped profiles | 19,460,096 | 0.018 |
| MySQL-mapped history | 37,228,544 | 0.035 |
| Cosmos catalog JSONL export (same product IDs) | 4,571,604 | 0.004 |
| Total | 1,212,121,556 | 1.129 |

These are measured **SQLite/export sizes**, not Azure billable storage or native
backup sizes. SQL/PG/MySQL page/index overhead, transaction logs, versioning,
compression, retention and restore copies differ. Allow at least 3-4 times
measured working space for load/WAL, one backup and restore, and more for churn.
Do not size quota from record count alone.

The [existing estimate](architecture/azure-sizing-cost.md) assumes S0 SQL storage
included, 32-GB PG/MySQL storage floors, and 1-GB Cosmos storage. Those floors
may already cover this fixture, so there is **no automatic extra fixed monthly
data-storage charge implied by adding these rows**. This is not a capacity or
performance guarantee for the actual Terraform configuration. Confirm its SQL
maximum size, available headroom and load duration before approving a load;
burstable databases and 400 RU/s can throttle or load slowly.

Illustrative arithmetic using the estimate's existing public USD unit rates:
if an exported backup artifact actually measured **1.212 GB**, general LRS Blob
capacity at **$0.024/GB-month** would be about **$0.029/month per full copy**,
or **$0.204 for seven retained copies**, before operations, replication, logs,
early deletion, transfer and restore compute. This is **not** a quote for SQL,
PostgreSQL, MySQL or Cosmos native backup meters.

Cosmos provisioned-throughput cost remains the selected RU/s reservation, not
simply record count; loading/indexing needs measured RU charges. Private Link
at the existing $0.01/directional-GB rate would add $0.012 per **hypothetical**
1.212-GB directional traversal, not per endpoint multiplied blindly. Actual
wire bytes are not SQLite file bytes. Per-row logs can add significant
ingestion costs; never log every synthetic payload.

Native PITR/LTR overage, extra retention, churn/log growth, cross-region
replication/egress, temporary scaled-up compute, HA/replicas and restore targets
remain **TBD**. No second-region resource, replication configuration or related
fixed charge is selected here. Reprice the actual deployment and approved DR
topology rather than treating the earlier baseline as an unchanged quote.

## What this proves for future drills

A restored frozen fixture passes only when each store's counts and complete
canonical row hashes match its approved manifest. A resource existing, database
ping, matching count alone or successful restore request is insufficient.

For replication/RPO tests, create separately approved ongoing business writes,
record their acknowledged IDs/commit times, identify the latest recoverable
acknowledged write in the recovered system, reconcile pending payments/outbox,
and execute synthetic purchase/fulfillment probes. Measure RTO from the declared
disruption boundary until business probes stay successful, not until a portal
operation completes. This fixture alone is not evidence of synchronization,
RTO/RPO attainment, region recovery or customer consistency.
