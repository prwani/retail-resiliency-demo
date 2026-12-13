# DR drill SOP

Parameters: `SECONDARY_REGION` (`norwayeast` | `swedensouth`), `SECONDARY_PROFILE` (`paired` | `nonpaired`),
`ENV` (`bicep` first; `terraform` after parity). Primary: `swedencentral`. Run Track B first, then Track A.
Nothing here runs without the listed approval gate. Never test in the Copilot app browser; the user verifies in Firefox.

## 1. Roles

| Role | Duty |
|---|---|
| Drill owner (user) | Approves every gate, can abort |
| Operator | Executes steps, captures evidence |
| Chaos engineer | Owns experiments and identities |
| Observer/scribe | Timestamps, RPO/RTO log |
| Simulator operator | Runs client simulator, performs sign-in |

## 2. Timeline (T0 = failover decision)

| Phase | Duration | Gate |
|---|---|---|
| P0 Pre-checks | T-7d to T-1d | G1 |
| P1 Baseline simulator (primary) | T-1d, 2 h | G2 |
| P2 Chaos in-region experiments | T-1d, 3 h | G3 |
| P3a Tier 1 failover | T0 to T0+15 min | G4 |
| P3b Tier 2 failover | T1 to T0+4 h | G4b |
| P4 Run on secondary | 24 h from service-restored time | G5 (mid-point health) |
| P5 Failback | 4-6 h | G6 |
| P6 Post-failback simulator + report | 2 h + 1 d | G7 sign-off |

## 3. P0 Pre-checks (all must pass)

1. Secondary deployed via Bicep (what-if clean, no exemptions or exclusion tags); compliance state shows no new non-compliance.
2. `Microsoft.Chaos` registered; targets enabled only on lab RGs; roles resource-scoped.
3. Quota: vCPU, App Service, Flex, Redis, Service Bus in secondary.
4. Replication healthy: SQL FG `Connected/Synchronized`, Cosmos region online, ACR replica synced, SB geo-replication/lag, PG replica lag.
5. Private DNS resolves secondary endpoints from the secondary runner; Front Door secondary origin approved and healthy.
6. Identities: federated credential on secondary AKS; Entra admin and DB principals verified.
7. History dataset checksum matches `docs/volume-data.md`.
8. Simulator dry run against primary; test identities signed in.
9. Pre-check of unverified assumptions (plan section 8); record results.
10. Budget alert set; evidence folder created; rollback owner named.

**Abort criteria (any phase):** data-integrity mismatch, unexpected public exposure, policy non-compliance, cost over approved envelope, simulator error rate > 5% unexplained, owner calls abort. Rollback = return Front Door to primary, restore writes on primary (only valid before step 3 of failover), or run failback.

## 4. P1 Baseline

Restart primary per `docs/bicep-pause-restart.md` order (gate G2 covers restart). Run simulator `phase=before` for 2 h. Record order throughput, p50/p95 latency, error rate, reconciliation counts. Snapshot SQL orders/outbox counts and Cosmos/PG row counts.

## 5. P2 Chaos Studio experiments (primary, in-region)

Experiments are created in Sweden Central (supported experiment region), each with a stop condition (alert or manual) and run one at a time with the simulator active.

| # | Target | Fault | Expected |
|---|---|---|---|
| C1 | AKS orders pods | AKS extension (preview) pod delete/CPU stress; Chaos Mesh classic NOT used (local accounts disabled) | Orders API recovers via replicas/restart; checkout retry succeeds |
| C2 | AKS node pool | VMSS Shutdown (service-direct) | Node reschedule; documents RTO of compute |
| C3 | App Service web | Restart | `/healthz` recovery in < 2 min, Front Door keeps serving |
| C4 | Service Bus queue/topic | Entity state change (disable/receive-disabled) | Outbox relays hold, no loss, resumes |
| C5 | Redis | Flush database / force unlink (if supported on managed SKU; else skip) | Carts reset, orders unaffected |
| C6 | Cosmos | Offline region (only with secondary region added) | Reads continue from secondary |
| C7 | SQL | Failover group Failover (planned; `ForceAllowDataLoss` only in a separately approved iteration) | Orders continue after reconnect; measures RPO/RTO of the database |
| C8 | Network | NSG apply-rule block on the web/functions subnet (affects only NSG-attached traffic, not PE traffic) | Degraded views; Front Door shifts if probe fails |

Notes: PG/MySQL Failover faults assume HA, not enabled here, so not used. Agent-based faults need public outbound, excluded. Cross-region experiment targeting and Chaos workspace region support are pre-check items.

**Region loss simulation:** no fault takes down a region. Compose: C7 + C6 + C8 on all primary subnets + stopping/Quota-blocking primary compute + disabling the primary Front Door origin. This is a declared simulation; the planned failover (P3) is a controlled drill, not proof against a real regional outage.

## 6. P3 Full failover

Follow plan section 6, recording T0 and each step's timestamp. Failover is **tiered**: Tier 1 first, Tier 2 second.

**P3a Tier 1 (catalog + place order), target RTO <= 15 min.**
1. Front Door automatic test (separate step in P2/C3 and here): stop the primary web origin or fail its `/healthz`; record time until the secondary origin (priority 2, 30 s probes) serves catalog. Target < 2 min.
2. SQL FG `Failover` (planned, no loss), Cosmos priority change (or automatic), verify warm AKS/ACA/web in secondary, scale up if needed, disable primary origin.
3. Declare **T1** when the simulator Tier 1 smoke passes (browse catalog, add to cart, checkout, order stored). **RTO1 = T1 - T0.** **RPO1** = SQL last committed order delta (planned 0) plus Cosmos last write delta; cart loss recorded, not counted.

**P3b Tier 2 (profile, order history, fulfillment), target RTO <= 4 h, begins only after T1.**
4. PG replica promote, scale up profile ACA; MySQL reload and checksum, start History; create Service Bus Premium in secondary, start Functions, republish outbox, reconcile paid orders without receipts (idempotent).
5. Declare **T2** when simulator Tier 2 checks pass (profile read/write, history list, fulfillment receipt for every Tier 1 order). **RTO2 = T2 - T0.** **RPO2**: PG last-committed delta, orders without receipt (must be 0 after replay), history none.

Validation at each of T1/T2: `/healthz` and `/ready`, zero lost paid orders, SQL/Cosmos/PG counts, MySQL checksum.
Pass criteria: RTO1 <= 15 min (30 min ceiling), RPO1 <= 5 s SQL; RTO2 <= 4 h, RPO2 PG <= 5 min, zero lost orders overall.

## 7. P4 Run 24 h on secondary

Simulator runs `phase=during` continuously: mixed ordering load plus portal activities every few minutes, a full sweep hourly. Hourly health snapshot (SQL FG state, SB depth, errors, cost). Re-auth at approx every 8 h (device code). Gate G5 at 12 h. Abort and failback early if error rate > 5% sustained 30 min.

## 8. P5 Failback

1. Gate G6; freeze writes; drain outbox.
2. **Tier 1 first:** SQL reverse failover, Cosmos priority back, warm primary Tier 1 compute (restart per pause runbook), Front Door origin back; declare failback T1 and measure RTO/RPO per tier as in P3.
3. **Then Tier 2:** PG re-create replica to primary then promote, MySQL reload, recreate Service Bus in primary and replay, Redis fresh, start primary Tier 2 compute; stop secondary Tier 2 compute and delete the secondary Service Bus.
4. Validate, reconcile orders created during the 24 h (all present with the expected counts); measure failback RTO/RPO.

## 9. P6 Post-failback

Simulator `phase=after` for 2 h, compare to baseline (error rate, p95 within 20%). Re-pause secondary compute and delete expensive standby resources if not kept. Produce the drill report: timelines, measured RTO/RPO, defects, cost actual.

## 10. Evidence capture

Per step: UTC timestamp, command (no secrets), resource state output, screenshot or JSON export, Azure Activity Log extract, Chaos experiment run IDs, simulator result files and metrics, cost snapshot. Stored in the evidence folder outside the repo (no secrets).

## 11. Approval gates

G1 plan + costs + pre-checks; G2 restart primary; G3 start chaos; G4 failover; G5 mid-run; G6 failback; G7 sign-off. Each requires explicit approval by the drill owner and is recorded.

## 12. Paired vs non-paired differences

Paired: Key Vault auto-replicated; GRS/geo-restore available; access prerequisite. Non-paired: separate Key Vault, manual secret sync; no geo-restore. All else identical; record deltas in the report.
