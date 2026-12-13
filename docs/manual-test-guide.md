# Manual test guide (Bicep deployment, private mode)

URL: `https://retailbcp01-edge-fwdkfqfegug2avff.b01.azurefd.net`

Prerequisite: resume the stack per `docs/bicep-pause-restart.md` (DBs, AKS, Container Apps, History, fulfillment, web). `/healthz` on the web app must return 200.

## Sign-in accounts
Local accounts `shopper1..5@retail-test.example.com`. Passwords are in Key Vault `retailbcp01-vault` as `retail-testuser-N-password`. The vault is private, so read them from the in-VNet runner (managed identity) and never paste them into chat or the repo.

## Flows
| # | Flow | Steps | Expected |
|---|------|-------|----------|
| 1 | Load | Open the URL | Storefront "Northstar Supply" with 24+ products |
| 2 | Sign-in | Click sign in, enter email and password | Signed-in user name shown |
| 3 | Catalog and filter | Pick a category | List narrows; count updates |
| 4 | Cart | Click Add on a product, open the bag | Cart count 1; item listed |
| 5 | Checkout | Click Checkout | Message "Order ORD-...: paid." |
| 6 | Declined payment | Tick "decline", check out | Order ends `payment_declined`; retry is available |
| 7 | Orders | Orders tab | New order listed; status becomes `fulfilled` within seconds (fulfillment function) |
| 8 | History | Orders tab, Load history | MySQL-backed history appears (includes synthetic seed) |
| 9 | Profile | Profile tab, change display name or preference, save, reload | Values persist (PostgreSQL via profile container app) |
| 10 | Support agent | Open support, ask a question | Answer if Foundry is enabled. Otherwise `503 support_disabled` (expected while Foundry support is not configured) |
| 11 | Sign-out | Sign out | Returns to signed-out state; API calls return 401 |
| 12 | Negatives | Wrong password; call `/api/orders` signed out | 401 in both cases |
| 13 | Loyalty (needs VMs running) | On a VNet host, or `az vm run-command invoke` on `retailbcp01-lyw0`, run `vm-workloads/scripts/smoke-loyalty.ps1`; or `curl http://localhost/healthz` and open the portal | All checks PASS: `/healthz` ok, SQL login with the Key Vault secret, idempotent `POST /api/events/orders`, portal served |
| 14 | WMS (needs VMs running) | Run `vm-workloads/scripts/smoke-wms.sh db` on `retailbcp01-wmsdb` and `... app` on `retailbcp01-wmsapp` via `az vm run-command invoke` | DB: disk, PostgreSQL, grants PASS. App: container, `/healthz`, UI, receipt/pick round trip PASS |

After a VM start, give SQL/IIS a minute or two before testing. Real orders do not yet earn loyalty points (orders-to-loyalty publisher is not deployed; see `docs/vm-workloads.md`).

Mutating API calls (profile, support, logout) need the `X-CSRF-Token` header from `/api/auth/session`. Missing it gives `403 csrf_rejected`.
