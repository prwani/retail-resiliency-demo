# Client simulator design

Playwright (Python) simulator under `tests/dr-simulator/` (not created in phase 1). Reuses ideas from `tests/browser_smoke.py`.
Install from the approved PyPI feed only: `https://packagefeedproxy.microsoft.io/pypi/simple`.

## Phases

`--phase before|during|after`; always targets the Front Door public hostname so a failover is transparent.

* **before** (2 h, primary baseline) and **after** (2 h post failback): same scenario mix; results compared.
* **during** (24 h on the secondary): continuous load plus hourly full sweep.

## Scenarios

Browse catalog and search; add/remove cart; checkout with mocked payment; view order detail; order history; profile view/update; support/operator pages (when enabled); health probes. Order requests carry a synthetic marker (`SIM-<phase>-<seq>`) so SQL orders can be reconciled against the simulator ledger.

## Per-tier metrics (RTO/RPO)

During failover the simulator polls continuously and writes timestamps to the evidence file:
* **Tier 1:** catalog browse and place-order probes every 5 s; records time of first success after T0 (RTO1), failed-request window, and the last order id committed on primary versus present on secondary (RPO1). Cart loss is logged separately.
* **Tier 2:** profile read/write, order history list and fulfillment-receipt check every 30 s, started at T1; records time of first success per capability (RTO2) and the count of Tier 1 orders lacking a receipt over time (must reach 0), plus profile last-write delta (RPO2).

## Outputs

JSONL ledger (timestamp, scenario, status, latency, order id), per-phase summary (success rate, p50/p95, errors), reconciliation report (ledger vs SQL orders vs fulfillment receipts), screenshots on failure. Stored outside the repo; no secrets or tokens.

## Auth (open decision)

Sign-in is App Service Entra integration (single tenant). No guests, no MFA bypass, no change to `retail/auth.py`. Proposal: dedicated synthetic member test users; operator signs in interactively via device code and the simulator reuses the stored browser state (re-auth about every 8 h; state file excluded from git).

## Browser

Prefer Firefox per user preference; Playwright Firefox download is outside the approved feeds (decision). Alternative: installed Edge/Chromium channel, no download.

## Host

User workstation, or a small VM in a third region (e.g. West Europe) so the simulator is not affected by either region.
