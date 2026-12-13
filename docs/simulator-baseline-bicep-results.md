# Simulator baseline on Bicep (run `bicep-baseline-1`)

Run: ACI `retailbcp01-sim` (RG `retailbcp01-sim-rg`, swedencentral), 5 shoppers, Firefox, 1800s, 2026-12-02 05:47-06:19 UTC.
Target: https://retailbcp01-edge-fwdkfqfegug2avff.b01.azurefd.net

## Final totals (container log)

- 1068 events, availability 74.286%, error rate 25.714%
- Orders placed / confirmed / lost / duplicate: 65 / 65 / 0 / 0

## Per-flow results (snapshot at ~15 min, 786 events, the last full report captured)

| Action | Avail % | Notes |
|---|---|---|
| add_to_cart, checkout, order_confirm, orders_view, search, logout | 100 | pass |
| history_view | 91.3 | timeouts |
| sign_in | 94.1 | 1 bad_credentials (account throttle) |
| browse | 82.8 | UI timeouts |
| profile | 78.1 | UI timeouts |
| token_refresh | 50.0 | timeouts, bad_credentials |
| support | 0 | expected: Foundry support disabled |
| reconcile | 0 | auth_http on the server read-back call (simulator issue, not tuned) |

## Caveats

- The final per-action report was not preserved: the ACI exited and its `/data` emptyDir was lost before it could be copied. Availability dropped from 88.4% (15 min) to 74.3% (final), so failures grew in the second half; per-flow detail for it is unavailable.
- Order integrity (0 lost, 0 duplicate) held through the full run.
- Follow-up: persist results off-container (e.g. blob sync using Entra RBAC) before the drill, and tune browse/profile/token_refresh timeouts and the reconcile auth.
