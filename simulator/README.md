# Client simulator (DR drill traffic)

Playwright-based synthetic users that sign in, browse, search (category filter + name match; the storefront has no server-side search), fill a cart, check out (payments are mocked by the app), view orders/History, edit the profile, open support (reported `degraded` while Foundry is disabled), refresh tokens and sign out.
Every event carries a **phase** label: `baseline`, `during-drill` or `post-failback`.

## Install (approved feeds only)

```powershell
pip install --index-url https://packagefeedproxy.microsoft.io/pypi/simple -r requirements-dev.txt
python -m playwright install chromium firefox
```

No new dependencies are added; Playwright is already in `requirements-dev.txt`.

## Quick start

```powershell
# Dry run: no browser, scripted outage 10-18s, 2 orders lost at outage end
python -m simulator run --mock --mock-outage 10-18 --mock-lose 2 --users 3 --duration 40 --out .local\simruns

# Local app (python run.py --port 4373 --data .local\sim-app), Firefox or Chromium
python -m simulator run --base-url http://127.0.0.1:4373 --browser firefox --users 3 --duration 60

# Bicep (lead environment) - use the env-var credentials below
python -m simulator run --base-url https://retailbcp01-edge-fwdkfqfegug2avff.b01.azurefd.net `
  --run-id drill-bicep --phase baseline --users 5 --think 20 --duration 3600 --ramp 120 --browser firefox
```

Main flags: `--users`, `--think` (mean seconds, randomised 0.5-1.5x), `--ramp` (seconds to stagger user start), `--duration`, `--phase`, `--browser chromium|firefox|webkit`, `--headed`, `--seed`, `--confirm-timeout`, `--reconcile-every`, `--out`, `--resume`, `--appinsights`.

## Three phases

Either start one run per phase with `--phase`, or run one long soak and flip the label live:

```powershell
python -m simulator phase .local\simruns\drill-bicep during-drill
python -m simulator phase .local\simruns\drill-bicep post-failback
```

## Resume / soak

Events are an append-only JSONL ledger (`events.jsonl`). `--resume` on an existing run directory adds `--duration` seconds from now, and any checkout that was started but never acknowledged is retried with the **same idempotency key**, so a crash cannot create a duplicate. A definitive 4xx rejection is not retried. Browser contexts are recycled periodically for 24h+ runs; users with bad credentials or required MFA stop individually.

## Outputs (`<out>/<run-id>/`)

`events.jsonl` (timestamp, phase, user, action, latency, status, http status, order id, idempotency key, error class), `events.csv`, `summary.json`, `summary.md`. Regenerate with `python -m simulator report <run-dir>`.

Metrics: availability and error rate (only `ok`/`fail` count; `degraded`/`skipped` do not), latency p50/p90/p95/p99 per phase and action, orders placed vs acknowledged vs fulfilled, **lost** orders (acknowledged but absent from the last complete `/api/orders` read-back), **duplicates** (one idempotency key mapped to >1 order), unresolved/late orders, unattributed server orders, and **time to recover** (first failure of an incident of >=3 failures to the first success of 3 consecutive successes). Without a read-back no loss is claimed. Lost orders' acknowledgement-time span is the RPO evidence.

## Authentication (no secrets in repo)

Both environments use App Service EasyAuth with Entra (`/.auth/login/aad`, `/.auth/me`, `/.auth/refresh`); `retail/auth.py` is unchanged. Local runs need no credentials.

**Decision:** sign-in is userid/password via Entra External ID (being built in session 50aa8f76). Password login (`users.json` / `SIM_USER_<n>_NAME` + `_PASSWORD`) is the primary mode; storage-state sessions remain the fallback. The sign-in form selectors in `simulator/drivers.py` target the Entra hosted page and must be re-checked against the External ID (ciamlogin) page once it exists. Container deploy items stay pending the user's placement answers.

Supply test users via environment variables (never committed):

```powershell
$env:SIM_USER_1_NAME = "<upn>"; $env:SIM_USER_1_PASSWORD = "<from your password manager>"
$env:SIM_USER_2_NAME = "<upn>"; $env:SIM_USER_2_PASSWORD = "..."
```

or a git-ignored `simulator\.secrets\users.json` (`[{"name": "...", "password": "..."}]`, pointed to by `SIM_USERS_FILE`), or per-user `SIM_USER_<n>_STORAGE_STATE` files.
For MFA/conditional-access accounts, save a session instead of a password: `python -m simulator login --base-url <url> --out simulator\.secrets\user1.json` (interactive; no password stored) and reference it via `SIM_USER_1_STORAGE_STATE`. Password automation fails fast with `mfa_required`.

### Options when Entra test users hit MFA

Findings from `retail/auth.py` (unchanged):

| Option | Works today? | Journeys kept |
|---|---|---|
| Entra member user + MFA, **storage-state** (`python -m simulator login`, one human MFA per user per session lifetime) | Yes, no policy change | All (Tier 1 order/checkout/read-back and Tier 2 profile/history/support/refresh); sessions eventually expire, so long soaks need periodic re-login |
| Entra member user, MFA-exempt | Needs a Conditional Access exclusion (out of scope) | All |
| Anonymous Playwright (catalog/search only) | Only if EasyAuth allows anonymous on `/` and `/api/products`; verify on Bicep (service routes `/api/bootstrap`, `/api/products`, `/healthz` need no customer token, but the edge may redirect to sign-in) | Availability/TTR of the front door and catalog only; no orders, so no RPO/lost-order evidence |
| Client-credentials token (app registration or managed identity) | **No.** `Entra.customer` rejects `idtyp=app` and requires `scp` or `nonce`; `Entra.service` is only for allow-listed workload OIDs (`RETAIL_CALLER_<ROLE>_OIDS`) on internal service calls, not customer order APIs | Would need an `auth.py` change (e.g. an allow-listed synthetic-caller path); not done, needs your approval |
| Local/test auth (`retail_session` cookie) | Yes, local only; not available behind EasyAuth in Azure | All, but exercises no Azure path, so useless for the drill itself |
| Entra External ID / separate user store | Not worth it: new tenant, new app registration and auth.py changes, and the same MFA decisions | n/a |

Recommendation: use Entra member users with storage-state sessions (token store enabled, `/.auth/refresh` extends them), run the anonymous catalog probe alongside as an always-on availability signal, and avoid auth.py changes. Tier 1 (orders placed vs confirmed, lost/duplicate) is only meaningful with signed-in sessions; the anonymous probe alone measures RTO of the edge/catalog, not RPO.

### Provisioning test users

Same steps in each environment, using that environment's own customer app registration:

1. Create member (not guest) users in the environment's tenant, e.g. `sim-user-01..N`. No tenant-wide Graph grants are needed.
2. Assign each user the approved customer app role on the customer app registration's enterprise application (an app/user-assignment admin does this; see `docs/deployment.md`).
3. Ensure the app registration has the redirect URI `https://<edge-host>/.auth/login/aad/callback` and the token store is enabled (needed for `/.auth/me` and `/.auth/refresh`).
4. Exempt the users from MFA (conditional-access exclusion) or use storage-state sessions.

## Bicep (lead) vs Terraform

| | Bicep (lead) | Terraform |
|---|---|---|
| URL | `https://retailbcp01-edge-fwdkfqfegug2avff.b01.azurefd.net` | `https://nsretailb8fa09-edge-evh8drb4f7ard9c5.b02.azurefd.net` |
| Sign-in model | EasyAuth + Entra | EasyAuth + Entra (identical) |
| Differences | own app registration/tenant/subscription | own app registration/tenant/subscription |

Test users are not shared between environments unless both use the same tenant. Both environments are currently paused (see `docs/bicep-pause-restart.md`, `docs/terraform-pause-restart.md`); the simulator never touches Azure resources.

## Optional Application Insights

Approved by the user. `--appinsights` with `SIM_APPINSIGHTS_CONNECTION_STRING` set posts one custom event per action (`sim.<action>`, with phase, status, latency, order id, error class) over HTTPS, best effort, never failing a run. Local files remain the system of record.

Design: use a **workspace-based** Application Insights resource (Log Analytics backed), ideally in a region/subscription that is not the one being failed over so telemetry survives the drill. Keep the connection string out of the repo (environment variable or the git-ignored secrets area). The instrumentation key is a write-only identifier, not a credential, but if the resource enforces Entra-only ingestion (`DisableLocalAuth`) this connection-string emit is rejected; supporting managed identity/Entra tokens would need `azure-identity` (not added) and the Monitoring Metrics Publisher role. Query in Logs: `customEvents | where name startswith "sim." | summarize count(), percentile(todouble(customMeasurements.latency_ms), 95) by tostring(customDimensions.phase)`.

Cost: pay-as-you-go ingestion (about 2-3 USD/GB in typical regions, first 5 GB/month per billing account free; check current pricing). Each event is roughly 0.5-1 KB, so 5 users at 20 s think time is about 15k events/day, about 10-15 MB/day, effectively free. Nothing is deployed by this repo for it; the resource and subscription plan needs user approval.

## Where the browsers run

Evaluated Microsoft Playwright Workspaces (cloud browsers); not adopted.

- Language fit: the service supports only the Playwright (Node) test runner and NUnit; this simulator is Python with its own asyncio driver, so it cannot use hosted browsers without a rewrite.
- Regions: documented outbound ranges list East US, West US3, East Asia, West Europe, Australia East, Japan East and Switzerland North; Sweden Central is not listed (verify when creating a workspace). West Europe is the nearest Europe option.
- Cost: pay per browser minute (a third-party summary cites about 0.05 USD/min after 100 free minutes; confirm on the Azure pricing page). A 24h soak with 5 users is about 7,200 browser minutes, roughly 360 USD/day, versus near-zero for self-hosted.
- Auth: Entra by default; access tokens are optional and disabled by default (keep them off).
- Private endpoints: a private-website mode exists (workspace plus delegated `Microsoft.App/environments` subnet of at least /27 in the same VNet and region, `subnet/join` for the CloudNativeTesting app, no regional affinity). Our drill targets are public Front Door URLs, so it is not needed.
- Drill fit: workspace location is a single region, adding a dependency and quota (5 workspaces/region, 100 workers) outside our control, and sessions are short-lived, which does not suit resume-safe 24h soaks.

Recommendation: run the simulator from a **self-hosted runner outside the primary (failing) region**, in a small VM or ACI in a different region, with a container image that bakes Chromium and Firefox (`az acr build`, wslc as fallback; Playwright's official `mcr.microsoft.com/playwright/python` base image is an option if MCR is allowed), writing run data to a persistent disk or volume so `--resume` survives restarts. For development and the first rehearsal, a local `python -m playwright install chromium firefox` is fine. Nothing here is deployed; the image/runner plan needs user approval.

### Self-hosted runner: required changes and cost (design only, nothing built or deployed)

Changes: (1) `simulator/Dockerfile` based on `mcr.microsoft.com/playwright/python:<tag matching requirements-dev playwright>` (a Microsoft registry with Chromium, Firefox and system libs preinstalled, so no `playwright install` download at runtime); `pip install --index-url https://packagefeedproxy.microsoft.io/pypi/simple playwright` is still needed in the image only if the base tag's bundled Python package version differs, otherwise only the repo's `simulator/` code is copied. (2) Build with `az acr build -r <existing-acr> -t retail-sim:<tag> -f simulator/Dockerfile .` (wslc fallback). (3) Entrypoint `python -m simulator run ... --resume --out /data` driven by env vars (`SIM_BASE_URL`, `SIM_USERS_FILE`, `SIM_USER_<n>_STORAGE_STATE`, `SIM_APPINSIGHTS_CONNECTION_STRING`). (4) Mount a persistent volume (Azure Files share or VM disk) at `/data` so events and `phase.txt` survive restarts and `--resume` continues; run the container with restart-on-failure. (5) Secrets (storage-state files, App Insights connection string) come from Key Vault or secret env vars on the host, never from the image or repo. (6) The 24h+ soak is one long-running container; flip phase with `python -m simulator phase /data/<run> <phase>` via `exec` or by editing `phase.txt` on the share.

Sizing: about 1 vCPU and 1.5 GB per concurrent browser, so 5 users is about 4 vCPU / 8 GB.

Costs use the Azure Retail Prices API for Norway East (pay-as-you-go, USD, fetched at write time; confirm before approval):

| Option | Rate | 24h drill | 3-day window (baseline+drill+post) | Notes |
|---|---|---|---|---|
| ACI (4 vCPU, 8 GB) | 0.05126/vCPU-h, 0.005621/GB-h | about 6.0 | about 18 | simplest; Azure Files mount; no OS to patch |
| Container Apps job (4 vCPU, 8 GB) | about 0.086/vCPU-h, 0.011/GiB-h (not returned by the API query; approximate list) | about 10 | about 31 | managed restarts, replica timeout configurable |
| VM D4s_v5 | 0.253/h | 6.1 | 18.2 + disk | full control; add about 19/month for a P10 disk if kept (delete or deallocate after) |
| VM B4ms | 0.211/h | 5.1 | 15.2 | burstable; CPU credits may throttle 5 browsers |
| ACR | Basic/Standard 0.10/GB-month | existing ACR: about 0.15/month for a roughly 1.5 GB image; build task is cents | | Standard includes 100 GB |
| Storage (Azure Files/blob for results) | | under 1 | under 1 | events are a few MB/day |

One-off short run (2 h, ACI): about 0.5. One-time effort: about 1 day (Dockerfile, build, entrypoint, volume wiring, one dry run), plus approval for the resource group, runner region and ACR pull identity.

Authentication of the runner: it only needs the storefront URL plus the test-user storage-state sessions (or passwords) delivered as secrets; no Azure credentials are required for the runner itself except an ACR pull identity (managed identity with AcrPull). Final user credentials approach depends on the pending sign-in decision (storage-state sessions recommended).

### Playwright Workspaces: changes and cost (re-assessed; docs only)

Sources: Microsoft Learn "What is Playwright Workspaces" (regions, CDP), "Limits and configuration reference", the Azure App Testing pricing page and the Retail Prices API.

- **Client options:** (a) port to `@playwright/test` (TypeScript) with the service config; the runner executes on our machine and drives cloud browsers. (b) The overview says scripts can also "connect directly to cloud browsers through the Chrome DevTools Protocol (CDP)", so the Python client could use `chromium.connect_over_cdp(<service endpoint>)`. Not yet verified for Python or Firefox, and CDP is Chromium-only; the user's Firefox preference would not be met by option (b). Plan: a spike against a throwaway workspace before committing to it.
- **Port effort (a):** about 3-5 days: rewrite journeys (sign-in via storage state, browse, search, cart, checkout with idempotency key, orders/History, profile, support, refresh, logout), the load/phase/resume engine and the ledger/metrics (our Python logic would have to be reimplemented or the tests would shell out to a Node runner), plus its own tests. Also: Playwright >= 1.50 and Microsoft's `@azure/microsoft-playwright-testing` package from npm.
- **Auth:** Entra by default (az login or a managed identity/service principal with the workspace role); access tokens are optional and off by default, so none go in the repo.
- **Limits:** 5 workspaces per region per subscription, 100 parallel workers per workspace, 10 access tokens per user per workspace. A documented maximum run duration is not stated on the pages reviewed; whether a 24h+ session survives is unverified and the test runner model (short tests) fits a 24h soak poorly. Storage-state files are client-side, so they work if the client is ours.
- **Regions (docs):** Australia East, East Asia, East US, Japan East, Switzerland North, West Europe, West US 3. Nearest to Sweden Central: Switzerland North or West Europe; Sweden/Norway are not offered. Workspace data stays in the workspace region; with regional affinity, browsers run near the client and only metadata moves.
- **Reach:** public Front Door URLs are reachable from cloud browsers (outbound IP ranges are published for firewalls), including during a regional failover of the app.
- **Cost:** per test minute, billed per second, 100 free test minutes in a 30-day trial. The pricing page renders no price and the Retail Prices API returns 0 for the Linux meter (effective 2026-03-01), so the rate is unconfirmed; a third-party summary cites about 0.05 USD/min. Using that figure: (a) 30 min x 5 browsers = 150 min, about 7.5 USD; (b) 4h x 5 = 1,200 min, about 60 USD; (c) 24h x 5 = 7,200 min, about 360 USD. Compare self-hosted ACI: about 0.3, 1 and 6 USD respectively.
- **Recommendation:** keep the self-hosted ACI runner (cheap, Python, Firefox and Chromium, resume-safe 24h+, region of our choice). Use Workspaces only if you want managed browsers for short passes (e.g. the 30-minute baseline) and accept a port or a CDP spike; confirm the actual price first.

### Self-hosted container: implemented (not deployed)

Decision: self-hosted ACI. Files: `simulator/Dockerfile` (base `mcr.microsoft.com/playwright/python:v1.58.0-noble`, Chromium and Firefox preinstalled; PyPI only via the approved proxy), `simulator/container.py` (env-driven, restart-safe entrypoint), `infra-bicep/simulator-runner.bicep` + `infra-bicep/modules/simulator-acrpull.bicep` (lead), `infra/simulator-runner/main.tf` (Terraform parity).

- Build: `az acr build -r <acr> -t retail-sim:1 -f simulator/Dockerfile .` (wslc fallback; validated locally with `wslc build`, mock run and Chromium/Firefox launch inside the image).
- Env config: `SIM_BASE_URL`, `SIM_RUN_ID`, `SIM_PHASE`, `SIM_USERS`, `SIM_DURATION`, `SIM_THINK`, `SIM_RAMP`, `SIM_BROWSER`, `SIM_OUT=/data/runs`, `SIM_APPINSIGHTS=true` + `SIM_APPINSIGHTS_CONNECTION_STRING` (secure env var, supplied at deploy time, never in git).
- Restart safety: the first start writes `deadline.txt` into the run directory on the Azure Files `data` share; a restarted container resumes with `--resume` for the remaining time, and exits 0 when the window is over (ACI `OnFailure` does not restart it).
- Phase: edit `phase.txt` on the share, or `az container exec ... python -m simulator phase /data/runs/<run> during-drill`.
- Auth, both modes: credentials come from a read-only `secrets` share mounted at `/secrets`: `user<n>.json` storage-state files (`storage_state_users` parameter sets `SIM_USER_<n>_STORAGE_STATE`) now, or `users.json` (`SIM_USERS_FILE`) for password login once that sign-in path is decided. Upload with `az storage file upload` by an operator; nothing in git.
- Identity: user-assigned managed identity with AcrPull on the existing ACR only; the runner needs no other Azure permissions. ACI mounts Azure Files with the account key (fetched by the template at deploy time, not stored in source), so `allowSharedKeyAccess` is true on that storage account.
- Compile checks done: `az bicep build` and `terraform validate` pass. Deploy needs an approved plan: resource group, region (default Norway East, a non-failing region), ACR name/RG, runner name prefix, cost about 6 USD per 24h at 5 users.

## Limits

Payments are mock; support is `degraded` while Foundry is disabled; local stock is finite, so add-to-cart is `skipped` once all products are out of stock. Tests: `python -m unittest tests.test_simulator`.
