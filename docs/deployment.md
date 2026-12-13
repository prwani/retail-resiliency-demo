# Azure private deployment and release gates

**Terraform workload deleted, 2026-12-01.** Only the specifically approved Foundry
account was purged; both protected Key Vault names remain reserved. Bicep, shared
identity, tenant objects and the private state/runner infrastructure are retained.
The deployment observations below are historical, not live Terraform inventory.
Do not use old endpoints, saved plans or restart commands. Follow the
[teardown/redeploy record](terraform-pause-restart.md) after fresh approval.
Two custom roles are no longer live after their sole assignable RG disappeared;
their original definitions are archived for approved recreation without scope widening.

## Foundry infrastructure preparation, not activation

The [Foundry proposal](foundry-infrastructure-plan.md) adds a separate
default-false `provision_foundry_infrastructure` flag. It does not enable
support, publish an agent or change paused web/runtime settings. The private
harness guard remains intact. Scoped model/quota/policy reads and offline
Terraform mock plans are not a live-state plan or deployment approval.
Approve the exact model pricing, managed-state/preview, IAM/diagnostics and
private execution workflow before any apply or resumption of paused resources.

## Owned archived demo orders, 2026-11-28

The user approved60 archived demo orders owned by their admin sign-in customer
context, with the existing latest30 History cap unchanged. Terraform now has
250,060history rows: original250,000unchanged plus60 clearly labeled
`DEMO-HIST-V1` records. This is explicit demonstration data, not automatic
archival, real order mutation, fulfillment or queue dispatch.

Both environments use `data/history-demo-seed-v1.json`, SHA256 (LF line endings)
`b5bdfcf8da403b90e1192a7fdc7d75ca10ee33f39703ba14e0937285a67c335c`,
and `scripts/seed-private-history.py`. Fixed UTC dates span November1,2024
through October1,2026. Totals/statuses and IDs are deterministic; IDs include
a hash of the actual BFF customer context. Each environment derives that
context by reading `session_id` from its exact existing, fulfilled, nonfixture
user checkout; neither the customer context nor any token is fabricated.

From the approved private runner and immutable dependency image, with temporary
workload Reader and existing DB-admin group membership, invoke one command:

```text
python scripts/seed-private-history.py --confirm-demo-seed
  --targets <reviewed-ARM-target-file> --subscription-id <approved-subscription>
  --manifest <original-verified-volume-manifest>
  --demo-manifest data/history-demo-seed-v1.json
  --source-order-id <actual-user-checkout-order> --evidence <private-output-file>
```

First add `--verify-only` for no-write target/owner/original-checksum preflight.
Supply `MYSQL_USER` as the approved initializer admin group, not the serving
identity. The script verifies the original250,000-row logical hash before and
after seed, inserts only missing rows in its own60-row namespace, checks exact
owned content/counts, and replays to prove zero further inserts. Any namespace
conflict fails rather than overwriting. No schema owner or DDL grant is added
to the History runtime. Do not use the volume loader to reset mutable history.

Terraform initial insertion was60; final exact-manifest replay inserted0 with
total250,060. Original logical SHA256 `041ad932...` is unchanged. A legitimate
BFF token read returns the exact latest30owned rows200/55ms. The existing user
order/payment/publication/receipt/notification remain reconciled; outbox pending0
and queue active0/original DLQ1 are unchanged. Temporary Reader assignments,
admin membership and BFF runner attachment were removed and verified absent;
the runner is deallocated.73 repository tests pass.

Refresh History in the user's Firefox: the latest30 labeled demo orders should
appear. Sixty are stored; the user deliberately kept the30-response cap. No
Copilot browser verification is performed.

## Private History API and MySQL, 2026-11-28

Terraform MySQL `nsretailb8fa09-history` is Ready8.4/B1ms/32GiB in Sweden Central,
with seven-day local backups, private delegated networking, public access
Disabled, `aad_auth_only=ON`, `require_secure_transport=ON` and scalar
`tls_version=TLSv1.2`. The user-approved approximately USD18.91/month baseline
excludes extra backup/IO and policy-owned Defender charges. History shares the
existing P0v3 plan, not a second compute plan. Version8.4 avoids MySQL8.0's
automatic paid Extended Support beginning2027-02-01.

Both environments consume the single shared directory UAMI documented in
[environment-parity.md](environment-parity.md). Its exact three Graph app roles
were verified read-only after the user's admin action; no agent grants them.
Terraform successfully assigned the shared identity across subscriptions.
Each History runtime has its own identity and only SELECT on `history.history`.

`scripts/bootstrap-private-history.py` is an explicit operator action, not an
app-startup hook. Supply `RETAIL_ENV=azure`, `MYSQL_DATABASE=history`, the reviewed
MySQL FQDN/admin group user and a temporary initializer identity with scoped ARM
identity-read access plus the approved Entra database-admin path. Invoke:

```text
python scripts/bootstrap-private-history.py --confirm-synthetic-schema
  --subscription-id <approved-environment-subscription>
  --tenant-id <approved-tenant>
  --history-identity-id <that-environment-history-runtime-UAMI-resource-ID>
```

The arguments form one command. The script reads the exact live ARM identity
before any database action; principal names/client/object IDs are not hardcoded
to Terraform. It creates only history/checkpoint schema and the customer/created
index. `CREATE AADUSER` takes the client ID; MySQL stores the resolved object ID,
which replay checks. The `created DOUBLE` column preserves epoch precision:
MySQL FLOAT would lose precision and fail the original logical checksum.

Load history directly from the verified private Blob copy with
`scripts/load-private-dataset.sh --confirm-synthetic-load history`; it uses the explicit admin group user
for the one-off loader, not extra serving privileges. Use a writable per-role
input directory for SQLite WAL bookkeeping, retain verified artifact hashes
and remove temporary initializer access afterward. Current250,000 rows match
logical SHA256
`041ad932311e6f91a55a69232963e2f98a908303fdac4bfab0b65ebc83171464`.
Do not send historical rows through Service Bus or reassign them to a real user.

History is Running/private on the unchanged approved base digest. A narrow
saved-plan flag `--enable-mysql-history` permits only an in-place History App
Service update and verifies the MySQL/identity/TLS/data/image contract; default
runtime release gates are unchanged. No unrelated drift/Functions/SQL/Storage
change was applied. Initial platform403 for a correct BFF token was resolved
by the approved explicit EasyAuth `allowedApplications=[BFF client ID]` and
`allowedPrincipals.identities=[BFF object ID]`, matching existing Python caller
authorization. Both subscriptions must use their own BFF IDs, not each other's.

Read-only `scripts/verify-private-history.py` proved actual DB readiness, exact
owned fixture responses, cross-customer isolation, empty Azure customer/no
synthetic seed, anonymous401, disallowed caller403 and wrong-audience401.
The temporary BFF UAMI attachment used only for these probes was removed and
the runner's original system identity preserved. No customer token was forged.
Each selected fixture has three records; live30-row threshold enforcement was
not exercised by manufacturing additional database rows.
The three recorded maintenance ARM assignments and temporary DB-admin membership
were removed and absence verified; the runner is again deallocated, while all
serving tiers remain active. Fresh SQL readback retains the exact fulfilled
browser order, pending0, and queue active0/dead-letter1. Full Python72 and
mocked Terraform16 regressions pass.

In the user's Firefox, sign in at the normal storefront and open History. It
must load without the former dependency error; an empty list is correct if the
signed-in customer has no archived records. Existing new orders remain in the
normal orders/fulfillment path; this does not add automatic archival.
Never test deployment pages in the Copilot browser.

## Historical dispatch correction, 2026-11-28

Historical fixture rows are imported history, not work for the live fulfillment
queue. The approved one-time Terraform repair matched only exact
`ORD-57218778`/32-character `57218778` event namespaces, fixture idempotency
markers and pre-load timestamps; it explicitly excluded the user's order.
The fixed-scope SQL procedure updated only `published=created+30`, at most1000
rows per transaction and180000 total. It did not change order status, payment,
receipt, notification, attempts or message contents.

At06:37Z pending fixture rows fell91870→0;91632 were updated by the repair and
238 were processed naturally while it ran. Nonfixture pending2→1→0 drained
normally, not through the repair. The protected browser order
`ORD-FEBCC6CF7007443E` then genuinely fulfilled: approved7900 payment and matching
receipt, event`644c8b85a9d64b949f9abc4530fa347a` published at
epoch1795847826.5444639, and exact receipt/notification created at
epoch1795847826.6226285. The fixture marking is **dispatch suppression**, not
manufactured historical fulfillment. The existing fixture DLQ is untouched;
latest queue active0/dead-letter1.

The existing operator's SQL credential crossed ARM only encrypted to a
runner-only ephemeral RSA key. A temporary contained runner user received
CONNECT and EXECUTE on two fixed-scope repair/readback procedures, not table
write or admin grants. User/procedures were dropped and absence verified;
ephemeral credential/key files were removed. No runner ARM role or admin-group
membership was restored. The runner is again deallocated; serving apps remain
active. The cleaned-up identity cannot perform the old host-admin probe (403);
actual order receipt/notification is the stronger flow proof, not an admin-HTTP
success-shaped fallback.

`retail.datasets.load_azure` now maps pending historical fixture outbox rows
to already-published timestamps **before insert**, preserving previously
published values and verifying against the transformed source expectation.
The original Blob/SQLite dataset and manifest hashes remain unchanged.
The private loader job mounts the reviewed runner-bundle `retail/datasets.py`
read-only over the loader module in the scanned immutable dependency image.
Upload the current source bundle before any future load; using the old image's
embedded module alone would retain the superseded dispatch behavior. This
mount affects the one-off loader job only, not serving containers.
Generation/snapshot fixtures retain their historical source representation;
they are not instructions to dispatch those rows into a live queue. Existing
live checkout/outbox/test paths are unchanged. An already-loaded mutable
database needs the explicit one-time repair above, not a blind reload.

Read-only parity evidence is in `terraform-environment-parity.json` and
`environment-parity.md`. Current SQL total5,746,915 differs from original
fixture5,570,000 because earlier worker activity and real/test orders added
records; do not reset data to force literal equality across environments.
Refresh the original order in the user's Firefox to confirm the fulfilled
state. Never test deployment pages in Copilot's browser.

**Retail pause, 2026-11-28:** AKS, PostgreSQL/MySQL, web/History/Functions and
both Container Apps are stopped; runner remains deallocated. SQL S0 and
retained infrastructure still bill. See
[`terraform-pause-restart.md`](terraform-pause-restart.md) for exact restart
commands, preserved settings, automatic database restart deadlines and the
unrelated workloads left untouched. Earlier serving-state evidence below is
historical, not a claim that the intentionally paused storefront is online.
The Bicep environment (sub `<WORKLOAD_SUBSCRIPTION_ID>`) was paused the same way; see [`bicep-pause-restart.md`](bicep-pause-restart.md).

Foundry infrastructure is mirrored in Bicep (disabled by default); see
[`bicep-foundry-infrastructure.md`](bicep-foundry-infrastructure.md).

**Storefront rollout, 2026-11-28:** the private runner built and the validated
hash-guarded plan applied the final web-only image
`sha256:6214b0f29dfab81b149b3c0ea6fe6e6b3af789b7d4a4bafd22f9396d44bfca84`.
ARM confirms this exact image, Running and alwaysOn=true. Static UI labels are
cleaned; EasyAuth `/.auth/me` drives the name/Sign out state even without a
stored token. Generated catalog fixture labels are cleaned only when rendered:
API payloads, dataset names/IDs and hashes remain unchanged. No real charges,
shipments or emails are introduced. Five Node and64 Python tests pass.
The intermediate `852040e5...` image was never applied.

**Session refresh successor, 2026-11-28:** `web/app.js` now handles a first
API401 by calling `/.auth/refresh`, re-reading the AAD `id_token` from
`/.auth/me`, and retrying that exact request once with the new bearer token.
Concurrent expired requests share one refresh. Checkout body/idempotency key
and extra headers are preserved; other status/network failures do not trigger
an automatic retry. Refresh or retry failure explicitly says
"Session expired, sign in again." `retail/auth.py` and all server validation
remain unchanged. Existing EasyAuth token store/offline_access/secret binding
were verified, not modified.

The exact gated web-only successor is
`sha256:27c2fbd2b215ad3485934a4e0b8f4bc7c4a6ec5c94cd7840e413d6c32da3dfcf`.
Rollout was **out of band**: a scoped ARM PATCH changed only web
`linuxFxVersion`; every other web config property, auth/app settings,
network/identity/plan was compared unchanged. The same digest is persisted in
the runner's Terraform `infra/private.auto.tfvars.json`; all other inputs and
non-web images are unchanged. The preceding `6214b0f2...` digest above is the
rollback image. Fresh independent scanning still matches13 accepted no-fix
OS advisories/53 matches with zero CRITICAL/fixable HIGH/Python findings.

Web/Front Door `/healthz` returned200; real unauthenticated source/bootstrap/
history/refresh returned401. Legitimate BFF-token orders readiness/catalog and
History readiness/owned fixture isolation/empty/negative probes passed. These
are not an expired customer-session test: direct app.js/source inspection and
automatic refresh proof require the user's sign-in in Firefox and remain
pending. Sign in, reload once to load this version, then leave the page open
past the original token lifetime and read History again; expect one refresh
and one retry, or the explicit sign-in-again message if the session is no longer
refreshable. Do not copy tokens/cookies into reports.

A targeted read-only Terraform plan (`-lock=false`, no apply/state write)
could not finish: Reader lacks `Microsoft.Web/sites/config/list/action`.
The live image and persisted input match; a completed fresh no-image-diff plan
is **not verified**, and existing state outputs remain old until a normal
authorized reconciliation. No write-capable role was added to bypass this.
All temporary build/read roles and the BFF attachment were removed and absence
verified in both subscriptions; runner deallocated. Bicep mirrors after merge.

Exact successor scans matched the approved same13 no-fix OS advisories/53
package matches, zero CRITICAL/fixable HIGH/Python findings and complete
package coverage. This remains an individually dispositioned private-lab scan,
not a clean scan. Temporary registry-only AcrPush was removed and absence
verified. Hosted ACR run`dt2` failed403 on private registry access; no policy
or network exception was used. Runner receipts are `storefront-risk-disposition.json`,
`storefront-image-digest.json` and `storefront-image-scan.json`.

Applied plan`e6672e0c5fab356acf6463df6f7d2088e4325b9f8628b92abd41422b6f1e7989`
had146 no-ops/4 updates, zero additions/deletions/role/SKU changes. Other images,
Functions ZIP, warm ACA floors and auth trust are unchanged. Additional changes
restore always-on/Functions telemetry/Dedicated Blob logs and normalize public
CA line endings; explicit comparison proved no CA trust change. Existing
governance-owned SQL Express assessment and tenant-bound Defender private
scanner access were preserved as no-ops, not removed.

The user's own Firefox has a genuine Zava session; post-rollout signed-in
UI confirmation remains pending. The shared panel is still at the Entra account
chooser, not that Firefox session. Front Door route has cacheConfiguration=null;
actual responses show CONFIG_NOCACHE and anonymous root/`/.auth/me`401. Static
responses use no-store. These checks do not prove a signed-in browser header.

**Fresh browser order evidence:** `ORD-FEBCC6CF7007443E` was created at
2026-11-27T17:28:04Z and paid at17:28:05Z. SQL amount7900 matches its approved
payment journal and receipt. Its exact outbox event
`644c8b85a9d64b949f9abc4530fa347a` was unpublished/attempts0 at17:29:35Z,
with no receipt/notification and122,215 older unpublished events ahead.
This is not a fixture order. Queue active/dead-letter counts0/0; no backlog
bypass or reprioritization was made. Direct private host was Running.
Workspace telemetry was `OverQuota` (1GiB daily cap), latest ingested Functions
traces11:52:57Z/next reset28Nov06:00Z; absent recent logs cannot prove no execution.
At2026-11-28T04:10:36Z the exact order still has the matching approved payment
and outbox event, but remains paid/unpublished/attempts0 with no receipt or
notification;109,054 older unpublished events ahead/109,055 pending total.
Fresh-order end-to-end fulfillment remains pending. Later post-rollout
Service Bus counts were active1/dead-letter1, not a clean0/0. The approved
metadata-only peek identified fixture message`57218778000000000000000000096050`,
sequence69408, enqueued2026-11-27T19:06:21Z, delivery_count10 and reason
`MaxDeliveryCountExceeded`. It is not the browser-order event. The exact failure
cause remains unproven; the paused orders tier is only a hypothesis. No payload
was inspected and no receive, lock, delete or replay occurred. Temporary
queue-only diagnostic receiver was removed and absence verified.

**Final runner cleanup:** workload-RG Owner, state Blob Contributor, runner-VNet
Network Contributor and private-DNS Contributor were removed by their exact
recorded assignment IDs. Live query confirms zero runner role assignments in
the selected subscription, no AcrPush/diagnostic receiver, and absence from the
database-bootstrap admin group. Runtime service identities/grants are untouched.
RBAC/group propagation can lag; absence is the live directory/ARM result, not
a claim that every issued token was immediately invalidated. The idle runner is
verified `PowerState/deallocated`. Cloud apps remain active for the user's
browser checks and natural backlog drain; no workload teardown was requested.

The user selected **private backends in Sweden Central** after inherited policy blocked public Storage/SQL/Key Vault/Cosmos connectivity. Lab Entra registrations, the keyless private state backend and a no-inbound private runner are deployed. Managed-identity state data-plane access is verified. The approved P0v3 storefront, AKS orders, ACA profile/payment, History/MySQL and Front Door private origin/route are active. No policy exclusion was added. Current scope/evidence and exact scanner dispositions are in `.azure\deployment-plan.md`.

**Current release evidence, 2026-11-27:** the million-order and associated-table
baseline passed full logical readback; both Functions triggers are active.
Five preselected pending fixture events were observed published and fulfilled
with new receipts/notifications. Service Bus-trigger traces show successful
consumer executions; queue active/dead-letter counts were0/0. Payment/profile
have the approved warm min1/max2 scale boundaries, and paid/idempotency/decline/
Cosmos probes pass even with worker traffic (last payment round trip1598ms).
These are component/fixture checks, not a customer-browser E2E or production SLO.

Private liveness works, including
web-network-to-orders TLS. OIDC's Vault reference is `Resolved`; the explicit
`/.auth/login/aad` entrypoint redirects to the correct Entra tenant/client and
edge callback. Anonymous root and `/.auth/me` return401. Customer sign-in and
browser checkout have not been verified. A real browser selected the connected
Windows account, and Entra rejected it because it is absent from the target
tenant. The coordinator is obtaining an existing tenant test account; no guest
identities, Graph grants or tenant-authentication relaxation were added.

The actual AKS orders identity completed an administrative component probe:
SQL reservation, authenticated ACA mock payment, Vault-backed signing and SQL
journaling, paid status, duplicate-order/payment idempotency, decline stock
release and store ownership denial. It uses synthetic customer context through
an administrative entrypoint, **not** a fabricated customer JWT or a browser
E2E test. A payment request timed out; retrying the same key completed without
duplicating its order/payment. Eight-second payment timeouts also recurred while
bulk loading; they were not accepted as stable-serving evidence. The later
scale-from-zero diagnosis and applied warm-replica fix are described below.

After load completion a further timeout coincided with ACA scaling from zero:
the request began at08:57:49Z, replica scheduled08:57:53Z and container started
08:58:07Z. SQL DTU was0% throughout the preceding nine minutes. The coordinator
approved one warm minimum replica for each synchronous payment/profile app,
retaining max2 and immutable images. The fresh reviewed warm-replica plan was
applied; it is not a timeout increase. At the current Sweden Central
retail API rates, both minima together are aboutUSD11.83/month entirely idle
orUSD39.42 entirely active (730h, before grants/request charges).

Functions deployment `<GUID>` is independently
verified SCM status4/complete/active with both expected bindings initially indexed
and disabled. They were subsequently enabled through the separate reviewed
activation plan after full baseline readback and host repair.
The CLI's post-upload host-key check had failed; no blind republish
was needed. `publish-private-functions.sh --verify-existing <deployment-id>`
reconciles this condition and writes a checked publication receipt. It does not
prove message processing.

The host-key failure was subsequently diagnosed as a real host-storage failure,
not merely a CLI polling error. Storage logs contained `AuthenticationFailed`
with a MAC-signature mismatch: a base `AzureWebJobsStorage` key connection was
still present and took precedence over the identity-prefixed settings.
`reconcile-private-functions-storage.py` removed only that recognized obsolete
setting, verified all other settings unchanged and both triggers disabled,
and wrote a private receipt. No key/public access, roles or policy exceptions
were enabled. Actual private `/admin/host/status` now reports `Running`
(`4.1055.300.26527`); runtime logs confirm host start at2026-11-27T08:46:21Z.
The deployment guard also checks the live host and both actual host functions,
separately from SCM/ARM publication metadata. Microsoft Learn explicitly
[requires removal of the base connection when switching to managed identity](https://learn.microsoft.com/azure/durable-task/durable-functions/durable-functions-configure-managed-identity#add-the-managed-identity-configuration-to-your-app).
This app does not use Durable Functions; only its shared host-storage
configuration guidance applies.

The warm-replica apply reproduced the root cause: AzureRM4.81.0 re-injects the
hidden empty-key base setting on every Functions update, despite it not appearing
in the plan. This matches upstream
[hashicorp/terraform-provider-azurerm#33211](https://github.com/hashicorp/terraform-provider-azurerm/issues/33211).
The controlled runtime helper now runs the same strict post-apply reconciliation,
checking the planned enabled/disabled trigger phase and preserving every other
setting. It fails instead of reporting apply completion if reconciliation fails.
No `ignore_changes`, shared-key fallback, provider change or scanner suppression
is used. After restoring the identity boundary, all three warmed component
probes passed with payment round trips2792ms,1541ms and243ms. These are samples,
not an availability or percentile-latency attestation.

**Final backend evidence and remaining limits:** the saved activation plan
`c11c3dd8ab10474ca8ee582ff29137e7b97020c0c70cec3de3a81132e902d7b9`
applied successfully. Runner receipts:
`private-volume-baseline-evidence.json` (pre-mutation table hashes),
`fulfillment-probe-candidates.json` (five pre-activation event IDs),
`fulfillment-business-evidence.log` (five actual committed outcomes),
`post-activation-component.log`, and `functions-storage-reconciliation.json`.
The original180k fixture backlog is draining naturally;178,931 remained at the
last read. Fresh checkout fulfillment is still behind that backlog, not proven.
Native SQL used1,263,730,688 bytes of10GiB; no scale-up was used. All three load
units are inactive/PID0 and their bounded containers have exited. Staging Blob
and Cosmos ingestion-writer grants were removed. Both staging/Functions and state
Storage remain public-disabled, key-disabled, anonymous-disabled/default-Deny.
The runner's previously retained maintenance roles and administrator membership
were subsequently removed on2026-11-28 as recorded above.
`infra/runner/main.tf` now defaults `enable_deployment_access=false` so a later
runner plan cannot silently recreate those permissions. Two plan-only mocked
tests cover default absence and explicit maintenance opt-in. A future approved
maintenance window needs `enable_deployment_access=true`, a fresh reviewed plan
and separately approved database group membership, followed by revocation.
These are not runtime-service or assessment-agent permissions. MySQL history, Foundry,
cross-region recovery and fault execution remain deferred.

The user-designated intended deployment subscription is **`<HUB_SUBSCRIPTION_ID>`**. Both variable examples, Terraform input validation and the preparation script guard use that exact ID. This identifies the selected target; it does not waive the final billable provisioning, tenant directory-permission, bulk-load or fault/DR approval gates.

## Files and local validation

Terraform is the installed toolchain. `infra\` pins AzureRM 4.x and Random 3.x in `.terraform.lock.hcl`; Terraform >= 1.11 is required for write-only arguments and ephemeral credentials. Root `.tf` files are grouped by network, data, compute, messaging, edge and configuration.

From the repository root, without Azure credentials:

```powershell
.\scripts\validate-infra.ps1 -Initialize
```

This performs `init -backend=false`, formatting, schema validation and **mock-provider, plan-only** tests of both network modes and rejection gates. Random generates the MySQL bootstrap password only in local memory; the Azure provider is mocked in tests. No Azure resource or remote state backend is contacted. Initialization downloads signed standard providers, not application dependencies. With Checkov installed, add `-RequireSecurityScan` to make its availability mandatory. Checkov failure/unavailability is not a security pass; mocked tests are not live routing, quota, protocol or permission tests.

Do not run real `terraform plan` without separately agreed subscription scope and authentication: an ordinary plan accesses Azure even though it does not apply changes.

The exact selection is `network_mode = "public"` or `network_mode = "private"` in the chosen variable file. Preparation-only script equivalents (after creating real **JSON** inputs/evidence, not executed here) are:

```powershell
.\scripts\prepare-deployment.ps1 -NetworkMode public -ConfigurationFile .\infra\local.tfvars.json -ReleaseManifest .\scripts\release-evidence.local.json
.\scripts\prepare-deployment.ps1 -NetworkMode private -ConfigurationFile .\infra\local.tfvars.json -ReleaseManifest .\scripts\release-evidence.local.json
```

For an authenticated plan/apply, `scripts\deploy-retail.ps1` requires an approved completed deployment plan, exact JSON configuration/evidence, and an existing Entra-authenticated state backend. `-NetworkMode public|private` is mandatory and must match the configuration. The current authorization is private backends. Default behavior saves a plan without applying. `-Apply` requires actual `azure-validate` proof, the separately reviewed plan SHA256 and the same inputs. The wrapper rejects deletions/replacements and mismatched targets/configuration; it never creates identities, a state backend or a replacement apply plan. This deployment uses the separately validated private-runner path: `plan-private-runner.sh`, actual-plan scan/boundary review, then hash-guarded `apply-private-runner.sh`.

The source packager normalizes shell files to LF and rejects residual CR
bytes. The provider lock includes signed Linux AMD64 and Windows AMD64
checksums; overwriting a Linux-initialized lock with Windows-only checksums
will correctly stop apply before resource mutation.

The private runner can explicitly initialize synthetic SQL/PostgreSQL schemas
with `scripts/bootstrap-private-databases.sh --confirm-synthetic-schema`.
It verifies the approved subscription/resource group and identity resource IDs.
SQL application/managed-identity users bind their **client-ID SID** directly
without Graph validation;
PostgreSQL uses `pgaadauth_create_principal_with_oid` on `postgres`.
Serving principals receive only named-table grants, not schema-owner/DDL.
This is a data-write operation, not a startup migration or a recovery probe.
Bundled libpq requires an explicit real CA bundle path: the adapter resolves
the OS trust bundle by default and preserves `sslmode=verify-full`.

The first bootstrap incorrectly used object IDs for SQL service-principal SIDs.
Live workload login exposed this despite the earlier impersonated grant checks.
The repair creates client-ID-bound aliases, revokes the exact known broken
legacy grants without dropping users, and preserves named-table permissions
and serving DDL denial. PostgreSQL retains its object-ID mapping.
See [CREATE USER, example K](https://learn.microsoft.com/sql/t-sql/statements/create-user-transact-sql#k-create-a-contained-database-user-from-a-microsoft-entra-principal-without-validation).
The operator bootstrap also creates a covering, filtered pending-outbox index
so claiming the oldest unpublished event does not require sorting all historical
published rows. This changes neither fixture content nor serving DDL rights.

**Actual bootstrap result:** initial run and replay both succeeded. SQL contains
six seed products; effective SQL orders/payment CREATE TABLE permission and
PostgreSQL profile schema CREATE permission are denied. Six Cosmos products
were seeded and read back with a temporary collection-scoped writer; its
assignment was removed and absence verified. Registry-scoped temporary AcrPush
was also revoked. These checks are not a purchase/fulfillment recovery probe.
SQL is Online/S0 with a configured10GiB maximum. A real 1,000-product/
1,000-order pilot committed in1.12s:24,182,784 bytes used and a conservative
4,627,628,032-byte full-load projection against10,737,418,240 bytes maximum.
No scale-up was performed. Full SQL fixture ingestion and every auxiliary-table
hash readback subsequently completed, as did PG100,000 profiles and Cosmos10,000
fixture products. These are namespaced fixture counts, in addition to the small
original demo/probe records.
Temporary Blob and Cosmos ingestion-writer assignments were removed and
absence verified after their respective readbacks.

### Current image advisory gate

The refreshed Debian 13 image removes pip and curl after installation, updates
the application dependencies and OS packages, and verifies native ODBC loading
as UID10001. Its scan still reports **53 HIGH package/advisory matches across
13 unique OS advisories; zero CRITICAL and no HIGH/CRITICAL Python-package
findings**. No distribution fix was reported for these remaining matches.
Raw reports remain on the private runner (`image-scan.json`,
`functions-scan.json`); findings are not hidden by ignore/VEX files.

**User decision, 2026-11-27: accept these individual risks for the private,
synthetic lab only.** This does not certify the image for production.
The util-linux family below includes bsdutils, libblkid1, liblastlog2-2,
libmount1, libsmartcols1, libuuid1, login, mount and util-linux.

| Advisory | Affected packages | Distro fix | Exposure and accepted private-lab rationale |
| --- | --- | --- | --- |
| CVE-2026-76642 | util-linux family | None available in scan | Privileged external mount helper/post-hooks; not invoked by serving code. Non-root workload, AKS capabilities dropped; residual App Service/ACA container-compromise risk accepted, not claimed impossible. |
| CVE-2026-78408 | util-linux family | None available in scan | nsenter/cgroup migration authority; no application path invokes nsenter. Same bounded non-root lab rationale, not a platform isolation guarantee. |
| CVE-2026-78409 | util-linux family | None available in scan | Mount subdirectory symlink escape; no user-controlled mount operation. Residual post-compromise risk accepted in this synthetic private lab. |
| CVE-2026-78410 | util-linux family | None available in scan | Restricted bind-mount source redirection; application does not create mounts. AKS disallows privilege escalation; other hosts retain explicitly accepted residual risk. |
| CVE-2026-54369 | libacl1 | None available in scan | ACL/symlink privilege path; no ACL-management endpoint. Non-root synthetic workload, residual post-compromise risk accepted. |
| CVE-2025-69720 | libncursesw6, libtinfo6, ncurses-base, ncurses-bin | None available in scan | Terminal parser buffer overflow; no interactive terminal/parser is exposed by serving code. Package finding remains visible. |
| CVE-2026-119373 | libsqlite3-0 | None available in scan | Malformed FTS5 denial of service; Azure serving uses SQL/PostgreSQL and accepts no uploaded SQLite database. Offline fixtures remain operator-controlled. |
| CVE-2026-119374 | libsqlite3-0 | None available in scan | Corrupt FTS5 index execution; no untrusted FTS5/database ingestion endpoint. Same synthetic/offline-data constraint. |
| CVE-2026-119379 | libsqlite3-0 | None available in scan | Crafted SQLite session changesets; application accepts no session changesets and does not expose that API. |
| CVE-2026-107494 | libssl3t64, openssl, openssl-provider-legacy | None available in scan | QUIC frame queue denial of service; Python HTTPS, ODBC/TDS and libpq use TLS, not QUIC/HTTP3. TLS verification remains enabled. |
| CVE-2026-124709 | libssl3t64, openssl, openssl-provider-legacy | None available in scan | QUIC-stream memory leak; same no-QUIC serving-path constraint. Finding is retained rather than marked fixed. |
| CVE-2026-16742 | libsystemd0, libudev1 | None available in scan | systemd-homed signature/privilege path; container runs Python, not systemd/homed. Residual library/package risk accepted only in this lab. |
| CVE-2026-9538 | perl-base | None available in scan | Crafted tar header denial of service; serving code neither invokes Perl nor extracts user archives. |

The scanner gate records these dispositions without suppressing raw findings
and binds them to image digest
`sha256:c75b58fd75345061180d6187230d1c1ec5667c6a9884e2f1cb2d1d3330c82c87`.
**Any new CRITICAL, fixable HIGH, Python-package finding, unlisted advisory or
changed image digest blocks release.** Re-scan before release and when upstream
fixes land; available fixes invalidate the corresponding no-fix disposition.
This is **not a clean scan**. Functions separately verifies all
49 pinned dependencies with zero HIGH/CRITICAL findings; its publication and
end-to-end trigger behavior remain independent release steps.

Sweden Central returned App Service B1 capacity error 03029 during the
initial apply. The coordinator approved one B1 retry, then B2, S1, P0v3
in that order, with at most $100/month incremental cost; the user first
deferred hosting, then explicitly selected S1. That create also failed03029;
the coordinator-approved P0v3 fallback is now selected with
`provision_web_tier=true`. `web_plan_sku` defaults to B1 in generic examples;
the actual ignored deployment input is P0v3. Official USD Linux consumption prices retrieved
from the Azure Retail Prices API on 2026-11-27:

| SKU | USD/hour | 730-hour month | Delta versus B1 |
| --- | ---: | ---: | ---: |
| B1 | 0.018 | $13.14 | $0 |
| B2 | 0.036 | $26.28 | $13.14 |
| S1 | 0.095 | $69.35 | $56.21 |
| P0v3 | 0.089 | $64.97 | $51.83 |
| P1v3 | 0.178 | $129.94 | $116.80 |

These are one shared plan, not separate storefront/history charges, and
price is not availability. Linux location queries list Sweden Central for
B2/S1/P0v3; B1 and S1 have actual failed-create evidence. P0v3 is being
successfully created. No speculative billable SKU probes were
created. Regional Web usage reports 0/10 instances, so the observed
B1/S1 error is placement capacity rather than that reported quota being exhausted.
Query: `serviceName eq 'Azure App Service' and
armRegionName eq 'swedencentral' and priceType eq 'Consumption'` at
`https://prices.azure.com/api/retail/prices`, selecting Linux products.

**Latest selection/result:** the user chose S1, one shared plan at $69.35/month,
$56.21 above B1. Its actual create failed with 409/03029, no available
instances. The coordinator-approved P0v3 fallback ($64.97/month, $4.38 below
S1) successfully created in this deployment's subscription, along with two
private disabled apps and their endpoints. Front Door route creation was
rejected while the origin was disabled, so the infrastructure stage now
defers that route until reviewed activation. No region/policy change.

## Select public or private explicitly

**Deployment mode.** `deployment_mode` (Bicep, default `app-only`) selects the application stack only; `full` adds Front Door Premium, Service Bus Premium and the hub platform (Firewall, DNS resolver, Bastion, DDoS, Sentinel). See `docs/production-architecture.md` for components and cost.

Copy either `infra\public.tfvars.example` or `infra\private.tfvars.example` to an ignored `infra\local.tfvars`. Replace every placeholder. Never put credentials into it. These files are examples, not ready-to-run inputs. `network_mode` defaults to **private**.

| Area | `public` | `private` |
|---|---|---|
| Storefront | Front Door Premium + prevention WAF; App Service origin accepts only Front Door backend service tag **and this profile's `X-Azure-FDID`** | Same public edge; Front Door managed Private Link to BFF; direct public App Service access disabled |
| Runtime VNet | Outbound VNet integration and internal AKS application ingress/internal ACA retained | Same; AKS management API is private, public FQDN disabled |
| SQL/Cosmos/PostgreSQL/MySQL | Public endpoints, identity authentication, explicit approved IPv4 egress/operator CIDRs `/24` or narrower | Public access off; SQL/Cosmos Private Link; PG/MySQL **delegated subnets**, no duplicate PEs |
| App Service history | Separate HTTPS app on the **same selected web plan**, approved egress CIDRs + caller token enforcement | Separate app private endpoint, same selected plan/private DNS zone |
| Redis | **Always private**, see deliberate security differences below | Private endpoint, keys disabled, Entra authentication, encrypted protocol |
| Service Bus | Standard, identity-only, **no IP firewall**; optional Premium adds CIDR ACLs | Premium, identity-only, public access off + PE |
| ACR | Basic, no admin credentials, authenticated pulls | Premium, public access off, one registry PE |
| Functions Flex | Trigger-only, inbound public access disabled; storage public endpoint with approved operator CIDRs and a strict Functions-subnet service-endpoint allowlist | Trigger-only, outbound VNet integration; private Blob/Table host/deployment storage |
| Vault/storage | No trusted-service bypass; default deny + approved CIDRs, RBAC/OAuth | Public access off + required endpoints |
| Support agent | Disabled by default; optional approved **existing** Foundry prompt agent/Copilot preview harness | **Must remain disabled**; enabling fails the plan |

For the earlier staged deployment, `provision_mysql_history=false` explicitly
deferred MySQL and left its history app disabled until approved directory
permissions exist. Default true retains the full reviewed architecture.
No password/key substitute or Graph grant is introduced. Foundry remains off
pending exact model/agent/cost approval; the selected Copilot harness is not
replaced.

Public mode exposes selected authenticated **data endpoints**, not anonymous databases or public orders ingress. Approved operator CIDRs are inputs; Terraform adds the computed shared NAT egress `/32` for AKS/ACA/web/Functions runtime database access. Actual Azure routing must still be verified before release. Standard Service Bus and Basic ACR do not gain IP firewalls from this NAT design. Storage is another distinct case: same-region Storage cannot reliably use public egress-IP rules, so public-mode Flex uses a service endpoint plus an explicit **Functions subnet** firewall allowlist; identity is still required. Do not enable other runtime service endpoints without redesigning their public firewall rules.

### Deliberate security/sizing differences needing budget reapproval

The reviewed public $582.44 baseline is **not the price of this hardened template**:

* Azure Managed Redis has no supported public source-CIDR firewall exposed here. Its public endpoint remains disabled even in public mode: one Redis PE + zone are retained, and the BFF is VNet-integrated. Do not substitute legacy Azure Cache for Redis.
* The user selected **Standard Service Bus without messaging IP firewall**, with local keys disabled. Public Premium remains optional; private mode requires Premium.
* Public mode adds shared NAT egress and three private DNS zones (Redis, ACA, orders). The older baseline's AKS outbound IP is replaced by the NAT IP, not charged twice. Using the earlier reviewed rates and an internal-ACA LB/IP allowance gives roughly **$647/month**, before state storage, extra security controls, AI and unmeasured usage; $650-$850 remains a provisional planning range, not a quote/cap. NAT processing, Private Link traffic and ACA-managed resource charges must be reconciled with an actual plan/bill.
* ACA uses an internal workload-profiles environment with Consumption apps in **both** modes; its load balancer/egress resources require the addendum's extra allowance.
* The application has independent `web` and `history` process/identity contracts and HTTPS-only interservice calls. These are **two App Service apps sharing one selected plan**, rather than assuming two independent HTTPS services magically run in one app. Private mode adds **one $7.30/month endpoint** beyond the addendum's ten-endpoint allowance, with no second App Service private zone. The original B1-based private subtotal was approximately $1,405.48 before unchanged TBDs; selected P0v3 adds $51.83/month to that estimate. Validate actual plan headroom. There is no claim of two separate compute-plan charges.
* This is lean non-HA regional infrastructure, not the zone-oriented $4,108 scenario or cross-region DR. Actual SKU availability, quota, backups/restore, runtime capacity and operational access remain unverified.

### New million-record dataset assumption

The later request for **at least one million active-order fixtures**, plus profiles/history/catalog datasets for backup/DR-sync exercises, is a **new workload and cost assumption**. Parent-owned `retail\datasets.py` and [volume-data.md](volume-data.md) own deterministic generation and guarded loading; no duplicate dataset tooling is added under `scripts\`.

The earlier infrastructure cost tables must **not** be presented as unchanged guaranteed million-record capacity/cost. Measure serialized fixtures **and loaded database data, indexes, transaction logs, version/PITR retention, outbox/receipt state and temporary staging**. Local fixture bytes do not equal database storage or backup bytes. Parameterized capacity inputs retain lean defaults until reviewed:

* `sql_max_size_gb=10` (S0 capacity ceiling, configurable up to 250 GiB). This is not a measured fit for one million orders plus items and transaction/audit/support state, nor a bulk-ingestion throughput guarantee. Increasing the configured size within S0 and increasing SKU/DTUs are different decisions; slow ingestion/restore may require a separately priced compute upgrade even where data allocation is included.
* `postgres_storage_gb=32`, `mysql_storage_gb=32`; explicit larger capacities require revised pricing. MySQL storage autogrow is enabled and **is not a cost cap**; PostgreSQL must have headroom before loading. Include indexes, maintenance space, backup-overage and restore-copy charges.
* Cosmos remains provisioned at 400 RU/s. Loading/indexing a large catalog can throttle heavily; any temporary/permanent RU/s uplift, larger working set and continuous-backup consumption must be measured and repriced.
* The baseline Log Analytics 30-day retention and 1-GB/day quota are not sized from million-record traces/audit logs. Measure ingestion and redaction, and explicitly approve any quota/retention increase; hitting the quota can make a backup/DR exercise inconclusive. Account for loader staging storage, retries, traffic, restore targets and verification data as well as databases.

Seven-day SQL/PG/MySQL backup settings, Cosmos continuous backup and local backup retention do **not** provision cross-region DR or validate restore consistency. No secondary region, replicas, change-data-capture pipeline, restore database/server, extra backup vault or DR failover is added. Bulk loading, backup/restore-copy creation and DR sync/failover need their own exact scope, budget, approvals, reconciliation and cleanup gates. A designated subscription does not waive them.

## Private inventory and network boundaries

Dedicated subnets: AKS `/22`, ACA `/23`, web integration `/26`, Flex integration `/26`, PostgreSQL `/27`, MySQL `/27`, endpoints `/24`, orders load-balancer frontend `/27`; all have NSGs. ACA and Flex delegate to `Microsoft.App/environments`; App Service delegates to `Microsoft.Web/serverFarms`; PG/MySQL have their respective Flexible Server delegations. NSGs deny Internet-origin inbound while preserving VNet/platform defaults. This is **not** a firewall appliance or deny-all outbound policy. Required Azure identity, management, image pulls and telemetry egress must remain available.

| Private endpoint resources | DNS zone |
|---|---|
| SQL | `privatelink.database.windows.net` |
| Cosmos NoSQL | `privatelink.documents.azure.com` |
| Managed Redis | `privatelink.redis.azure.net` |
| Service Bus Premium | `privatelink.servicebus.windows.net` |
| Key Vault | `privatelink.vaultcore.azure.net` |
| ACR Premium (**one** PE, potentially multiple IP/records) | `privatelink.azurecr.io` |
| Functions Blob | `privatelink.blob.core.windows.net` |
| Functions Table diagnostic allowance | `privatelink.table.core.windows.net` |
| BFF App Service | `privatelink.azurewebsites.net` |
| History App Service (**additional PE**, shared zone) | Same zone |
| AKS management, created by AKS itself | AKS-generated private zone |

**Ten explicit PEs + one AKS-managed PE = eleven billable endpoint resources budgeted.** Eleven service zones + ACA's wildcard zone + the orders application zone + AKS's managed zone = **fourteen private zones**. PG and MySQL each use a private zone but **no PE**. ACA's internal VNet ingress uses its environment IP/wildcard DNS and **no ACA PE feature/management fee**. Front Door's included edge-managed private connection is separate from the BFF's customer-VNet/SCM endpoint and is not counted twice.

Functions Flex does not select an Azure Files share. Blob is used for deployment and host storage; Table is retained as a diagnostic allowance. No Durable Functions or polling Blob trigger is selected. If future bindings need Queue/Files, add those specific endpoints/zones and roles before enabling the app.

Monitoring remains on public Azure service endpoints: no Azure Monitor Private Link Scope is selected or funded. The workload is not air-gapped. The separately approved private runner has no VM public IP or inbound ports; it uses ARM Run Command and egress NAT. No VPN/Bastion/hybrid DNS resolver is provisioned. Runner compute/NAT/PE/DNS/disk adds an estimated $110-$125/month if continuously allocated, beyond the roughly $1,400 private workload.

## Identity, storage and database initialization

Separate user-assigned managed identities exist for `web`, `orders`, `profile`, `payment`, `history`, and Functions fulfillment/worker. AKS has separate control-plane and kubelet identities, scoped network/identity-operator permissions, Entra administration, local accounts disabled, OIDC issuer and workload federation for `system:serviceaccount:retail:orders`. Image pulls use `AcrPull`; application access uses each role's own identity.

* SQL is Entra-only; PostgreSQL enables Entra and disables password auth. MySQL receives a fresh **ephemeral Random password through AzureRM's write-only argument**, never a Terraform output or saved password/state attribute, then `aad_auth_only=ON` after Entra admin configuration. Increasing the write-only version rotates the one-time bootstrap password. Applications never use it.
* MySQL requires an **existing** directory UAMI with separately approved Graph `User.Read.All`, `GroupMember.Read.All`, `Application.Read.All`. Terraform neither grants these tenant-wide permissions nor recreates that identity.
* Storage shared keys/anonymous blobs are disabled. Function code/host access uses UAMI + scoped Blob Data Owner and Table Data Contributor. Queue trigger access uses Service Bus Sender/Receiver on the fulfillment queue, with duplicate detection **plus application idempotency**.
* Catalog reads use a Cosmos SQL data-reader role scoped to the products collection. Seeding requires a separately authorized catalog initializer identity; no broad contributor role is assigned to the serving orders app.
* Payment can read Vault secrets through RBAC. Vault has purge protection and 90-day soft delete. An operator must create/rotate `mock-merchant-signing-key` securely; it is not placed in Terraform, app settings or a template output.
* `configure_secret_bindings=false` leaves secret-level role assignments absent during initial vault bootstrap. After the OIDC client secret and mock signing secret exist, a separately approved binding stage sets this flag true. BFF gets only its OIDC secret; payment gets only `mock-merchant-signing-key`, not the BFF credential. Container release refuses to proceed without this flag. No secret value is read by Terraform.
* **ARM identity/RBAC resources do not create SQL/PostgreSQL/MySQL database users, schema grants or application schemas.** The existing administrator group must create the exact MI-backed database principals and grant only each role's needed tables/procedures. Payment's SQL journal permissions must be separate from orders/fulfillment. Runtime identities must not retain schema-owner/DDL permission.

After separate approval and from a reachable runner, explicitly initialize synthetic schemas using `python -m retail.cloud --role orders/profile/history/catalog --confirm-synthetic-schema`, one role per invocation with its approved initializer identity/configuration. These commands are **documentation only and were not run**. Do not run them automatically at app startup. Cloud mode must never mount SQLite or run the local `platform` service.

Here `orders/profile/history/catalog` means four separate commands, **not** a literal slash-delimited CLI role:

```powershell
# Documentation only: use a separately authorized initializer identity, not a serving identity.
$env:RETAIL_ENV = 'azure'
$env:AZURE_CLIENT_ID = '<approved-schema-initializer-client-id>'
# Also supply the corresponding SQL/PG/MySQL/Cosmos endpoint/database/user configuration.
python -m retail.cloud --role orders --confirm-synthetic-schema
python -m retail.cloud --role profile --confirm-synthetic-schema
python -m retail.cloud --role history --confirm-synthetic-schema
python -m retail.cloud --role catalog --confirm-synthetic-schema
```

The orders initializer creates SQL schema and seeds synthetic authoritative product prices/stock, together with orders, payment-journal/outbox/receipt tables and the durable support-conversation registry. Catalog initializes Cosmos product descriptions. Do not seed Cosmos and claim authoritative SQL stock exists. Provision/grant the initializer's Entra database users and catalog write role first, reconcile the expected product IDs, then remove its temporary DDL/write grants; serving identities retain only their required operations. Database/user/schema bootstrap is not performed by Azure resource provisioning.

The backend declaration expects an **existing encrypted Azure Storage state backend with Entra data-plane authentication**, least-privilege access, locking and recovery controls. Supply its exact tenant/subscription/account/container/key after deployment approval; this workload does not bootstrap or scan for it. Even without our password in state, provider-computed service fields can be sensitive: protect state and plan files, never publish `terraform show -json` or raw config bundles.

## Runtime and release contract

`runtime_configuration` is a sensitive Terraform output containing per-role configuration, not browser configuration. `identity_contract`, `image_contract` and `endpoints` expose release targets, not credentials/readiness. Each runtime uses `python -m retail.service <role>`, except fulfillment, which uses the real Azure Functions `function_app.py` timer/Service Bus package.

* All HTTP roles: `RETAIL_ENV=azure`, `PORT=8080`, `RETAIL_SIMULATIONS=0`, `RETAIL_NETWORK_MODE`, exact `RETAIL_ALLOWED_HOSTS`, `AZURE_TENANT_ID`, `AZURE_CLIENT_ID`, tenant-v2 `RETAIL_TOKEN_ISSUER`, `RETAIL_API_AUDIENCE`, `RETAIL_API_SCOPE`, and explicit `RETAIL_CALLER_WEB_OIDS`, `RETAIL_CALLER_ORDERS_OIDS`, `RETAIL_CALLER_WORKER_OIDS`.
* BFF: `RETAIL_CUSTOMER_AUDIENCE`, `RETAIL_ORDERS_URL`, `RETAIL_PROFILE_URL`, `RETAIL_HISTORY_URL` (all HTTPS); Redis `REDIS_HOST`, `REDIS_PORT`, `AZURE_CLIENT_OBJECT_ID`. Customer tokens and service MI tokens remain different trust boundaries. The customer issuer/audience/app-role model, including `Retail.Operator`, must be configured and tested separately.
* Orders/payment: `SQL_SERVER`, `SQL_DATABASE`, identity-token SQL access. Orders additionally receives `COSMOS_ENDPOINT`, `COSMOS_DATABASE`, products-container config and `RETAIL_PAYMENT_URL`; payment receives `KEY_VAULT_URI`.
* Profile: `POSTGRES_HOST`, `POSTGRES_DATABASE`, `POSTGRES_USER`; history: `MYSQL_HOST`, `MYSQL_DATABASE`, `MYSQL_USER`. TLS hostname validation/native trust roots are mandatory.
* Worker: `RETAIL_ORDERS_URL`, `SERVICE_BUS_FQDN`, `SERVICE_BUS_QUEUE=fulfillment`, plus identity-based `AzureWebJobsStorage__*` and `ServiceBusConnection__*` binding settings matching the Functions decorator.
* Telemetry: `APPLICATIONINSIGHTS_CONNECTION_STRING` and per-role `APPLICATIONINSIGHTS_AUTHENTICATION_STRING`. No public ingest key authentication is enabled. Trace support in every adapter/host must be proven, and logs must redact customer data/tokens.

### Actual App Service authentication configuration

This template now contains **`auth_settings_v2`**, not merely frontend sign-in links:

* BFF enables Entra EasyAuth, requires HTTPS/authentication, redirects unauthenticated browsers to the tenant's Entra provider, enables the token store used by `/.auth/me`, and excludes only `/healthz`. `customer_jwt_audience` must be the existing OIDC app's **client-ID GUID**, matching the ID token that the BFF independently verifies. Front Door forwarded host/protocol headers preserve the edge login callback.
* BFF references `RETAIL_CUSTOMER_AUTH_CLIENT_SECRET` through a Key Vault reference resolved using the **web UAMI** (`key_vault_reference_identity_id`). The secret value is never a Terraform variable/output. An operator must put the existing app-registration secret in `customer_oidc_secret_name`, then enable the isolated binding stage. The app registration must allow the exact edge/custom-domain `https://<host>/.auth/login/aad/callback` redirect, tenant consent and approved customer app-role assignments. Token-store/session expiry and `/.auth/me` ID-token behavior need an actual sign-in probe before release.
* History independently enables bearer-only Entra EasyAuth (`Return401`), using the existing **internal API** `api_auth_client_id` and `api_audience`. Its application middleware still checks the web caller's object ID and customer ownership. No customer-login redirect is used for backend calls.
* **App-native email+password sign-in (opt-in, `customer_auth_mode=local`).** Default `entra` changes nothing. `local` (Bicep `customer_auth_mode`, Terraform `var.customer_auth_mode`) sets `RETAIL_AUTH_MODE=local` on the web app, injects `RETAIL_SESSION_SECRET` as a Key Vault reference to `customer_session_secret_name` (operator-provisioned, >=32 random chars; secret-scoped `Key Vault Secrets User` for the web identity when `configure_secret_bindings`), and disables web EasyAuth (`authsettingsV2.platform.enabled=false` / no `auth_settings_v2`). Internal service-to-service auth (managed identity bearer + `X-Customer-Session`) and the history app's EasyAuth are unchanged. Accounts live in the profile database `users` table (scrypt hashes, unique email, stable random `id`); customer keys are stored per account in `users.customer` (self-registered accounts get `sha256("retail-local:"+id)`; adopted accounts keep an existing key), so existing Entra-keyed rows are not carried over unless adopted. Run `retail.cloud --role profile` or `scripts/bootstrap-private-databases.sh` first so `users` and its grants exist.
* **Attach passwords to already-seeded customers (no re-keying).** Profiles, orders, history and support rows all key on the same opaque customer string (`profiles.id`, `orders.session_id`, `history.session_id`, `support_conversations.customer`; seeded datasets use a 64-hex key), so a local account whose `users.customer` equals that key sees the existing data in every store. `python scripts/seed-test-users.py --confirm-synthetic-data --adopt-existing --count N` binds shopper1..N to the first N unclaimed profile keys (password to Key Vault only; idempotent). Rollback: delete the `users` rows (data untouched). Real Entra customers keyed `sha256(iss:oid)` can be adopted the same way by passing their computed key; 100k bulk accounts are not generated.
* Local sessions: HMAC-SHA256 signed `retail_auth` cookie (HttpOnly, SameSite=Strict, Secure in Azure, 8h, stateless so logout clears the cookie but cannot revoke it early; rotate the secret to revoke all). State-changing calls require `X-CSRF-Token` equal to the session `csrf`. Lockout: 5 failed logins lock an account for 15 minutes; 20 login/register attempts per client per 5 minutes. Password policy: 12-128 chars, not common, not derived from the email. `RETAIL_ALLOW_REGISTRATION=0` disables self-registration; `RETAIL_OPERATOR_EMAILS` (comma list) grants `Retail.Operator`.
* Seed test users: `python scripts/seed-test-users.py --confirm-synthetic-data` (RETAIL_ENV=azure, `KEY_VAULT_URI`, in-VNet runner for private mode) creates `shopper1..5@retail-test.example.com`, passwords generated and written only to Key Vault secrets `retail-testuser-N-password`; idempotent.
* Simulator with local auth: `POST /api/auth/login` `{email,password}` (or fill the sign-in dialog with Playwright), reading the password from Key Vault; keep the cookie jar, take `csrf` from the response (or `GET /api/auth/session`) and send it as `X-CSRF-Token` on every POST/PUT/DELETE. No MFA and no storage-state capture; log in fresh per journey.
* **Consumer sign-in (Entra External ID, opt-in alternative).** Leaving `customer_external_id_tenant_id` empty/null (default) keeps workforce-Entra customer sign-in unchanged. Setting it to an External ID (customers) tenant GUID points BFF EasyAuth `openIdIssuer` at `https://<id>.ciamlogin.com/<id>/v2.0` and adds `RETAIL_CUSTOMER_ISSUER`/`RETAIL_CUSTOMER_JWKS_URI`, so `auth.customer()` verifies customer tokens against the External ID issuer/keys while staff/internal `service()` verification and the history app stay on the workforce tenant. In that tenant: register a web app (`customer_jwt_audience` = its client ID, v2 tokens, ID tokens enabled), create an email+password sign-up/sign-in user flow (no MFA) and attach the app, add redirect URIs `https://<host>/.auth/login/aad/callback` for every Front Door/custom/DR hostname, and store the app secret in Key Vault as `customer_oidc_secret_name`. Customer identity keys are `sha256(iss:oid)`, so External ID users start with new profiles/orders/loyalty; migrate by re-keying rows or seeding fresh test users.
* Simulator with External ID: drive the hosted sign-in form with Playwright using a test user's email+password from Key Vault (no MFA, so no storage-state capture); a fresh login per journey is enough.
* The internal API registration must issue **v2 access tokens**. Set `api_audience` to that API's **client-ID GUID**, matching its v2 token audience, and `api_auth_client_id` to the same API registration. `api_scope` explicitly supplies the approved application URI's `/.default` scope when it differs from that GUID. An OAuth resource URI and v2 JWT audience are not interchangeable.

HTTP access logs are configured with bounded three-day/25-MB filesystem retention on each web app. Detailed exception pages and failed-request tracing remain explicitly **disabled** to avoid accidental token/customer-data leakage; richer redacted diagnostics require a reviewed policy. AKS now enables host encryption while retaining the reviewed managed OS disks. Verify VM/region support and any required `Microsoft.Compute/EncryptionAtHost` feature registration before an approved deployment; this preparation does not register features.

Profile now receives `POSTGRES_SSLMODE=verify-full` and `POSTGRES_SSL_ROOT_CERT=system`; the image must have trusted roots and **libpq 17+** for `sslrootcert=system`. MySQL uses its default validating SSL context. Test the final image versions and real certificates; Terraform cannot establish native TLS behavior.

### Functions package and binding boundary

The selected Flex runtime is **Python 3.12** with Functions v4 extension bundle `[4.0.0,5.0.0)` from root `host.json`; that bundle supplies the Service Bus extension needed for identity-based bindings. Both the SDK publisher's `SERVICE_BUS_FQDN` and trigger's `ServiceBusConnection__fullyQualifiedNamespace` reference the same namespace. `ServiceBusConnection__clientId`, `AzureWebJobsStorage__clientId` and `AZURE_CLIENT_ID` all use the attached fulfillment UAMI's **client-ID GUID**. Flex deployment storage selects that **same UAMI's ARM resource ID**, as its API requires; RBAC assignments use the identity's **principal/object-ID GUID**. Those three identifiers are not interchangeable. Sender/Receiver roles are scoped to the queue; host/deployment Blob Data Owner and diagnostic Table Data Contributor are scoped to the Functions storage account.

`scripts\requirements-functions.txt` is a **worker-only dependency manifest**; `scripts\requirements-functions.lock.txt` pins the reviewed Linux/Python-3.12 distributions and hashes. The deterministic packager copies `function_app.py`, `host.json`, `retail` and that lock **as package-root `requirements.txt`**, with reviewed wheels expanded into `.python_packages/lib/site-packages`. Do not accidentally publish only `retail`, copy Python-3.13/Windows wheels into a Linux package, or use the container CMD as a Functions host entrypoint. The worker calls the orders API for outbox/fulfillment and does **not** connect to SQL/PG/MySQL/Redis/Foundry: it does not need ODBC Driver 18, psycopg, PyMySQL, Redis or the Foundry client in its package. SQLAlchemy/PyJWT/OpenTelemetry remain necessary because shared module imports use them.

Local evidence: installed Python **3.12.10** initially lacked `azure.functions`; only after that failure, worker dependencies were restored into ignored `infra\.functions-validate`. Python-3.12 AST parsing/import of the actual `function_app.py` and all `retail` Python source succeeded; SDK metadata exposed exactly the timer and Service Bus functions, including `connection="ServiceBusConnection"` and `queueName="%SERVICE_BUS_QUEUE%"`, **without initializing Runtime or credentials**. Resolved versions included azure-functions 1.26.0, azure-identity 1.27.0, azure-servicebus 7.15.0, SQLAlchemy 2.0.58, PyJWT 2.15.1 and azure-monitor-opentelemetry 1.8.12. A separate binary-only **Linux x64 / CPython 3.12** dry-run resolved **49 packages**; its ignored report is `infra\validation-functions-linux-deps.json`. This initial check verified available distributions, not Linux host execution. Subsequently the hash-pinned ZIP was built and imported in an actual Linux Python-3.12 container with both bindings and no initialized Runtime/credentials. That still does not prove a running Functions host.

Reproducible local checks against that prepared validation environment (no Functions host or credential initialization):

```powershell
$env:PYTHONDONTWRITEBYTECODE = '1'
& .\infra\.functions-validate\Scripts\python.exe -c "import function_app; print([f.get_function_json() for f in function_app.app.get_functions()]); assert function_app._runtime is None"
python -m pip install --dry-run --ignore-installed --only-binary=:all: --platform manylinux_2_28_x86_64 --platform manylinux2014_x86_64 --python-version 3.12 --implementation cp --abi cp312 --report infra\validation-functions-linux-deps.json -r scripts\requirements-functions.txt --index-url https://packagefeedproxy.microsoft.io/pypi/simple
```

Build/rebuild with `python -m retail.release package-functions --wheels .local\release\linux-wheels --output .local\release\retail-functions.zip`, using only the reviewed hash-verified wheels. Scan/review the new SHA256 before a separately approved Flex/OneDeploy publication. The local packaging checks alone did not establish deployment or runtime readiness; the later actual publication, host repair and five-event fulfillment evidence are recorded at the top of this document. Local SDK decorator/import checks and compatible-wheel resolution do not prove host startup, actual extension download, private storage access, deployed trigger metadata, RBAC propagation or message delivery.

Web/history/Functions resources are **disabled by default**; ACA retail app resources are omitted while `provision_application_containers=false`. No placeholder image or default sample application is substituted. Bootstrap ACR from an approved stage, build and scan immutable role images, then supply `image_digests` for **web/history/orders/profile/payment** and separately approve the release flag. With that flag the App Service stack switches from its inactive Python preparation target to digest-pinned ACR containers using MI image pull and `WEBSITES_PORT=8080`; web/history still stay disabled. Artifacts need all Python dependencies, SQLAlchemy dialects, ODBC Driver 18/pyodbc, native certificate roots and the Functions extension binding dependencies. Verify final image/port routing and dependency availability before enabling any runtime.

`scripts\orders.k8s.yaml.template` uses a **direct internal Azure LoadBalancer** on HTTPS/443 to the orders process's TLS/8080; no ingress controller or public load balancer is selected. Terraform creates a dedicated frontend subnet, fixed private IP and application DNS zone in both modes. Securely provision the `orders-ingress-tls` Kubernetes Secret (certificate SAN must match the exact configured orders hostname) and distribute its public CA through `internal_ca_certificate`; private keys must never enter Terraform/state/config outputs. Certificate issuance, Secret publication, trust rotation and Azure routing remain operator prerequisites, not implemented automation.

After an approved apply, capture sensitive Terraform JSON outputs into an ignored local file, then run `python -m retail.release render-orders --terraform-outputs .local\release\outputs.json --output .local\release\orders.yaml`. This fills the actual immutable digest, workload identity, DNS/IP and ConfigMap. Review before an authorized rollout. Verify TLS from web/worker subnets and actual purchase/fulfillment; liveness/TCP success is not business acceptance.

## Support stays the selected Copilot preview harness

There is **no ACA support-agent container, default gpt-4o model, ordinary-agent replacement, new Foundry project or invented agent ARM resource**. Optional public support references an existing project endpoint/resource ID, saved `prompt` agent name/version and approved reasoning/tool-calling model deployment/name/version/SKU. Preview acceptance, retention approval and all-five-builtins-disabled attestation are required. The BFF owns first-class conversations and executes only authorized read-only function tools locally.

`FOUNDRY_AGENT_VERSION` is explicitly supplied; the application verifies that the saved prompt/Copilot definition and agent-scoped endpoint rules resolve to that exact approved version, not unverified `latest`. Durable customer/conversation ownership and expiry metadata live in the orders service's SQL `support_conversations` registry. **Redis only serializes turns**; cart TTL/cache eviction is not the conversation retention authority. The BFF's periodic sweeper attempts conversation deletion after **24 hours** and retains registry metadata until deletion succeeds. SQL grants/schema and provider-level deletion/retention evidence must cover this path before public support is enabled. Parent-owned `agents\azure.yaml` remains the only nondeployed creation template.

Private mode rejects `support_enabled=true` regardless of an account PE or any claim that inbound Private Link proves harness outbound/state isolation. Harness-specific isolation remains unverified. A generic network-secured Standard setup's **additional BYO Storage/Cosmos/Search/delegated subnet/endpoints** are not created, shared with catalog, priced or implied approved. Resolve those service/model/region/entitlement/privacy gates separately before revising this template.

## Staged preparation and release gates

The public lab now selects **Standard Service Bus** by default, with local keys
disabled and queue-scoped Entra data roles. Standard has **no IP firewall**.
Set `public_service_bus_sku = "Premium"` to add network ACLs; private mode always
selects Premium. This was an explicit public-lab cost/security tradeoff, not a
claim that Standard supports private endpoints.

Public mode adds one static-egress NAT gateway shared by AKS, ACA, App Service
and Functions subnets. SQL/PG/MySQL/Cosmos/Vault and optional Premium Bus rules
include its computed `/32` alongside approved operator CIDRs. History admits
that runtime address; both web apps route all outbound traffic through their
VNet integration. Functions same-region Storage still uses its subnet service
endpoint. This is a proposed routing configuration, not measured Azure routing
evidence or zone-resilient egress.

All App Service/EasyAuth/Front Door liveness paths now use `/healthz`. Azure BFF
POST requests validate the configured `RETAIL_PUBLIC_ORIGINS` (edge/custom-domain
HTTPS origins), independently of the origin Host header; arbitrary forwarded
headers cannot expand the allowlist. Optional `internal_ca_certificate` is a
**public PEM root**, never a private key, and extends rather than replaces the
Python client's system roots for internal HTTPS.

Keep `enable_application_runtime=false` and `enable_fulfillment=false` during
infrastructure bootstrap. Explicitly enable applications after digest-pinned
images/secrets/schema/TLS are ready. Start fulfillment only after the actual
reviewed ZIP is published and `functions_package_sha256` identifies it; leave
consumers off while establishing a volume-data baseline.

`prepare-deployment.ps1 -Stage infrastructure` checks architecture/resource/
budget/identity/security gates without requiring nonexistent image digests,
database schemas or post-deployment business probes. It rejects runtime,
container, secret-binding and support enablement at that stage.

`-Stage release -FunctionsPackage <reviewed.zip>` additionally checks database/
secret/image/internal-routing gates and hashes the actual Functions ZIP against
both manifest and Terraform configuration. `-Stage acceptance` additionally
requires actual EasyAuth and purchase/fulfillment evidence and enabled workers.
Do not substitute true booleans for evidence. The script remains **validation
only**; it never applies Terraform, publishes, logs in or grants permissions.

`scripts\prepare-deployment.ps1` accepts explicit `-NetworkMode`, Terraform **JSON** configuration and a release-evidence manifest. It refuses missing files, placeholders, absent artifact hashes/digests, incompatible mode/support and unmet prerequisites. `-Deploy` **always throws** before any work. The script contains **no** login/apply/upload/rollout/schema commands; even accepted evidence is not deployment authorization.

The same evidence shape is checked per **selected stage**, not treated as blanket provisioning permission. Private DNS and end-to-end purchase probes necessarily follow an approved infrastructure-only stage. All example evidence is false by design.

Still needed: separately approved Azure action/scope/budget and live plan, state backend/access, region/quota/SKU checks, public egress reconciliation or private runner connectivity, native runtime/artifact verification, database principal/grant/schema initialization, signing secret provisioning, internal AKS ingress/DNS/TLS, Front Door managed-connection approval/domain delegation, actual binding/auth/ownership tests, protocol probes and purchase-to-fulfillment reconciliation. No deployment approval is inferred from this document.

## Local preparation evidence and security gate

Tooling used: Terraform **1.16.4**, AzureRM **4.81.0**, Random **3.9.1**. Provider initialization used `-backend=false`. `terraform validate` reported **`Success! The configuration is valid.`**; the mock-provider suite reported **`Success! 11 passed, 0 failed.`**, covering both modes, Standard/optional Premium, shared NAT, actual EasyAuth and routing flags, SDK/binding identity alignment, image/secret configuration and rejection gates. PowerShell syntax checks passed. Saved-plan scope/hash/configuration/replacement/validation guards were exercised with isolated mock commands, never Azure.

Exact local-only Terraform commands:

```powershell
terraform -chdir=infra init -backend=false -input=false -no-color
terraform -chdir=infra fmt -check -recursive
terraform -chdir=infra validate -no-color
terraform -chdir=infra test -no-color
```

The test suite explicitly sets public/private mode within individual mocked **plan** runs. It does not derive its mode from an authenticated deployment or real Azure state.

Checkov was initially missing. It was installed in ignored `infra\.checkov` from the project's package feed after the missing-tool failure (the first default-feed attempt was stopped). The final offline command was:

```powershell
& .\infra\.checkov\Scripts\python.exe .\infra\.checkov\Scripts\checkov -d infra --framework terraform --skip-download --quiet --compact -o json
```

**Refreshed Checkov 3.4.6: 111 passed, 52 failed, 0 skipped, 0 parsing errors; exit 1.** The earlier 57 failures fell to 52 after genuine EasyAuth, host-encryption and access-logging controls—not suppressions; subsequent NAT/DNS changes added passing checks. The local detailed report is `infra\validation-security.json` (ignored; do not publish raw source/config reports). Offline severity metadata is absent for all findings, so **no high/critical-clearance claim is possible**. No suppression comments or blanket skip list hide the failures.

Remaining findings include:

* **Intentional lean/unselected topology:** Free single-node AKS (including non-system workload scheduling), B1/single-instance and non-zonal Flex, no zone/geo replicas, managed OS disks instead of ephemeral, LRS, no selected CMK/disk-encryption-set or SQL Ledger. These are not end-to-end availability/security certifications; production-policy exceptions or paid upgrades need approval. CSI secret autorotation is not selected because the application uses the Vault SDK; Azure Files and Storage Queue logging are not required by the selected container/Service Bus/timer design.
* **Conditional/schema/graph findings needing evidence, not blind remediation:** public/private expressions flagged as public networking, new Cosmos identity-auth property not recognized by the control, PG/MySQL delegated-subnet private access flagged for missing PEs, and Blob audit-sink graph linkage. Adding duplicate PEs or reverting to keys would be incorrect. Rendered-mode tests prove the intended flags, not actual network/data-plane enforcement; later authorized probes must validate those controls.
* **Explicit alternative security choices:** MI JWT caller authentication rather than incoming client certificates; strict Storage `bypass=None` rather than broad trusted-services bypass. EasyAuth is now explicitly configured and its prior missing-auth findings cleared. Service Bus runtime callers already have UAMIs/data roles; the namespace's own MI/CMK checks concern an unselected encryption-key-management feature, not missing worker identity.
* **Genuinely unfinished workflows/policy decisions:** SQL vulnerability assessment/Defender and image vulnerability/signing/quarantine/retention workflows are not implemented or proved; AKS Azure Policy add-on and SQL audit retention beyond the 30-day workspace baseline need a reviewed policy/capacity/budget decision. Bounded HTTP access logging now exists, while detailed exceptions/failed-request traces remain deliberately off pending a redacted diagnostic policy. SQL/Vault/Blob/edge audit sinks still need real event-delivery and retention evidence. These controls are not all waived by calling this a lab.

**Preparation self-check:** local Terraform validation and both mocked modes **PASS**; actual Linux Python-3.12 package imports/binding metadata **PASS** (not a Functions-host test); sensitive bootstrap password excluded from state/output **PASS**; referenced identities/Foundry configuration not recreated **PASS**; full security-scan gate **FAIL** (52 unresolved results; no severity/risk acceptance). Only scoped reads and approved provider metadata registration occurred in Azure. Deployment remains blocked by the security gate and concrete release prerequisites above.

## Choose Terraform or Bicep

Both packages deploy the same resource set with the same parameter names and gates. Terraform (`infra\`) is
unchanged; Bicep (`infra-bicep\`) is an additional option. Pick one per environment and do not mix them on the
same resource group (`<name>-<network_mode>-rg`).

| | Terraform (`infra\`) | Bicep (`infra-bicep\`) |
| --- | --- | --- |
| State | Remote state backend (`infra\state-bootstrap`) | None; Azure Resource Manager is the source of truth |
| Preview | `terraform plan` via `scripts\deploy-retail.ps1` | `az deployment sub what-if` via `scripts\deploy-retail-bicep.ps1` |
| Offline checks | `scripts\validate-infra.ps1` (fmt, validate, mock-provider tests, checkov) | `scripts\validate-infra-bicep.ps1` (build + lint + parameter compile) |
| Parameters | `*.tfvars` (`infra\*.tfvars.example`) | `.bicepparam` (`infra-bicep\public|private.example.bicepparam`) |
| Choose when | You already have the state backend, need mock-provider tests or multi-provider changes | You want stateless, ARM-native deployments with no state backend to secure |

### Bicep usage

1. Copy `infra-bicep\private.example.bicepparam` (or `public...`) to `infra-bicep\local.bicepparam` and replace placeholders.
   `network_mode`, `public_service_bus_sku` (Standard/Premium), `provision_mysql_history`, `foundry` (disabled by default `{}`),
   and the release flags behave exactly as in Terraform. Default region is `swedencentral`.
2. `pwsh scripts\validate-infra-bicep.ps1` (offline).
3. `pwsh scripts\deploy-retail-bicep.ps1 -SubscriptionId <id> -ParametersFile infra-bicep\local.bicepparam` runs a read-only what-if, requires
   the same `.azure\deployment-plan.md` gate and the intended subscription, and prints a reviewed-plan SHA256.
   `-Apply -ApprovedPlanSha256 <hash>` creates the deployment only when the plan is `Validated` and has no deletions.
4. Approval gates (subscription, CIDRs, image digests, secrets, Foundry, etc.) are enforced by `infra-bicep\modules\gates.bicep`
   and fail validation/what-if before any resource is touched.

5. Zone redundancy: `zone_redundancy` (default `false`, the current single-zone configuration) switches the whole Bicep deployment to
   the zone-redundant configuration; `aks_node_vm_size` sets the AKS node size and `zone_redundant_cosmos` can hold Cosmos single-zone
   while the subscription blocks AZ migration. Most zone settings are immutable, so flipping an existing deployment recreates
   resources. See [zonal-resiliency/bicep-zone-redundancy.md](zonal-resiliency/bicep-zone-redundancy.md) before changing it.

Differences: the MySQL bootstrap password is generated per deployment (`newGuid()`) as a secure parameter; Bicep has
no mock-provider tests, so offline coverage is compile + lint. Validation so far did not include `what-if` against the
target subscription.

### Lessons from the first private-mode Bicep deployment

A staged private-mode deployment (Sweden Central, `retailbcp01`) surfaced these points; they are reflected in the templates and apply to Terraform operators too.

* **Providers/features:** register `Microsoft.ContainerService/EncryptionAtHost` before AKS (the node pool sets `enableEncryptionAtHost`). Redis Enterprise uses API `2025-07-01`.
* **Web plan SKU:** B1/B2/S1 hit App Service capacity error 03029 in the tested regions/subscriptions; `P0v3` (Premium0V3) was the smallest creatable Linux SKU and is the template default.
* **AKS capacity:** one `Standard_D2as_v5` node cannot schedule system pods plus orders. Set `aks_node_count = 2` (param, default 1) for a usable lab cluster.
* **Private ACR has no ACR Tasks/`az acr build` path.** With public access disabled, build and push from an in-VNet runner (`runner` subnet 10.40.12.0/27 with deny-inbound NSG and a NAT gateway for package feeds). The runner VM has no public IP; use a system-assigned identity with only AcrPush and Key Vault Secrets Officer, and deallocate it when idle. Run `apt-get upgrade` in the image build so fixable OS CVEs are zero.
* **Database principals:** do not rely on Graph lookups from the runner. Create SQL users `FROM EXTERNAL PROVIDER` alternatives with `CREATE USER [name] WITH SID=<clientId as bytes_le hex>, TYPE=E`; create the Postgres role with `pgaadauth_create_principal_with_oid` while connected to the `postgres` database. Orders/fulfillment get DML on `dbo` with `DENY` on `payments`/`payment_intents`; payment gets only those two tables.
* **Postgres TLS:** libpq in the psycopg wheel ignores the system store, so `POSTGRES_SSL_ROOT_CERT=/etc/ssl/certs/ca-certificates.crt` is set explicitly.
* **Runner access is temporary:** add the runner identity to the database admin group only for schema/seed/load, then remove it and verify; remove any temporary Cosmos data role.
* **Orders on AKS:** the private-mode orders ingress needs a TLS secret `orders-ingress-tls` for `orders.retail.internal` signed by the CA supplied as `internal_ca_certificate` (public PEM only). Render `scripts\orders.k8s.yaml.template` with the Bicep `orders_ingress`/`image_contract` outputs and apply with `az aks command invoke` (private cluster). `runtime_configuration` is a secure output; rebuild the `orders-azure` ConfigMap from the same variables.
* **Functions in private mode:** the fulfillment app has a `sites` private endpoint; publish the reviewed zip to `https://<app>.scm.azurewebsites.net/api/publish?type=zip` from the runner with a bearer token for a runner identity that temporarily holds Website Contributor on the app, then remove that role. `enable_fulfillment` requires `enable_application_runtime=true` and `functions_package_sha256`.
* **Front Door:** approve the pending private-endpoint connection on the web app after `enable_application_runtime`.
* **What-if** returned ARM InternalServerError in the tested subscription; `az deployment sub validate` plus a staged `create` was used instead.

## Volume load (1M orders) in the Bicep private deployment

- Dataset generated on the in-VNet runner (deterministic generator; logical hashes and fingerprint `f714c01f...` match `data/retail-v1-manifest.json`), staged to private blob container `datasets` on the functions storage account via its private endpoint (managed identity, no shared key), downloaded back from blob, then loaded into SQL `orders`, Postgres `profiles` and Cosmos `products` from that copy. Every table row count and logical hash verified (SQL 5.57M rows across 7 tables, Postgres 100k, Cosmos 10k). MySQL history stays deferred.
- `retail/datasets.py` now honours `RETAIL_LOAD_SUBSCRIPTION` to override the Terraform-era subscription lock (default unchanged). The runner identity needed temporary Reader on the resource group (ARM target confirmation), temporary `retail-bicep-admins` membership, a Cosmos data role and Storage Blob Data Contributor; all were removed and verified afterwards.
- Drift note: during the load the `publish_outbox` and `fulfill_order` functions were disabled with `AzureWebJobs.<name>.Disabled=true` app settings (and SQL was temporarily scaled to S3). Both were reverted/removed after verification, so the live state matches the Bicep desired state again (SQL S0). Seeded outbox rows are already marked published, so re-enabling did not replay 980k messages.
- Serving after load: payment/profile `/healthz` 37-72 ms, orders 7-13 ms, Front Door 85 ms; no 8 s payment timeout observed once ACA min replicas was 1 (scale-from-zero cold start previously caused 15 s timeouts).
- Payment and profile Container Apps now use `minReplicas = 1` (max 2) when `enable_application_runtime` is true (about 12 USD/month idle), otherwise 0.
- Unfixed Debian advisories are listed per CVE in `docs/container-cve-dispositions.md`.

## Web v3, CVE re-gate and fulfillment finding (Bicep private deployment)

- Web image `retail-web:v3` (digest `sha256:d768dd15e2f4ed82b6276a7eb9b318e027b37d8479848a28b837727fdf2b10c2`, built with `--no-cache`) adds the `/.auth/me` sign-in discovery UI. Gate: debsecan 0 fixable, 217 unfixed Debian advisories (no severity data; see `docs/container-cve-dispositions.md`), pip-audit clean. Front Door probes: `/healthz` 200; anonymous `/`, `/app.js`, `/.auth/me` 401; `/.auth/login/aad` 302. The new UI itself needs a real Entra sign-in and is unverified live.
- Lesson: Postgres and AKS were found Stopped (external cost stop) and made the deployment fail; start them before redeploying.
- Finding: the worker (Functions) token is rejected by orders with `identity_rejected`. The API app registration issued v1 tokens (`iss=https://sts.windows.net/...`) while orders expects the v2 issuer. Fix applied to the app registration: `api.requestedAccessTokenVersion = 2`. Managed-identity token caches (up to 24h) still served v1 tokens, so the end-to-end Service Bus-to-Functions test must be repeated after the cache expires. Create the API app registration from `scripts/lab-api-registration.json` (`requestedAccessTokenVersion = 2`) before deploying; `scripts/deploy-retail-bicep.ps1 -ApiAudience <appId>` fails fast if it is not set. Observation: a freshly issued managed-identity token for the Functions identity was still v1 (`iss=https://sts.windows.net/...`) after the setting changed and the Function app was restarted (a resource string with a trailing slash returned a v2 token that orders accepted, but the Functions host cannot be made to use it without code changes), so the Functions-to-orders path awaits cache expiry. One test message sits in the `fulfillment` dead-letter queue (order unchanged, still `paid`).
- Temporary runner access (group membership, Service Bus Sender/Receiver, Website Contributor, fulfillment identity on VM) was removed and verified; the runner is deallocated.


## MySQL directory identity and Graph consent (shared by Bicep and Terraform)

- One shared user-assigned identity serves both stacks (Graph consent is tenant-level): `retail-mysql-directory` in its own resource group `retail-shared-identity-rg`, so tearing down either environment cannot break the other. Both stacks reference it through `mysql_directory_identity_id`; neither creates it. Current ID: `/subscriptions/<WORKLOAD_SUBSCRIPTION_ID>/resourceGroups/retail-shared-identity-rg/providers/Microsoft.ManagedIdentity/userAssignedIdentities/retail-mysql-directory` (principal `<GUID>`, tenant `<TENANT_ID>`).
- A tenant admin grants it ONLY `User.Read.All`, `GroupMember.Read.All`, `Application.Read.All`: `az login --tenant <tenant>` as a Privileged Role Administrator or Global Administrator, then `./scripts/grant-mysql-directory-permissions.ps1`. It is idempotent and ends with a read-back verification. Run once for both environments.
- MySQL uses Entra-only auth (no password) and a single TLS version, `TLSv1.2`.
## History API and MySQL (Bicep private deployment)

- Enabled with `provision_mysql_history = true` and `mysql_directory_identity_id` set to the shared identity above. MySQL Flexible Server `<prefix>-history` (Burstable B1ms, MySQL 8.4, 32 GiB, private delegated subnet, public access disabled, Entra-only auth, TLS 1.2); the History app runs on the shared web plan (about $19/month extra in total).
- Schema and principal were created from the in-VNet runner as the Entra admin group: tables `history` and `dataset_loads`, and the contained user `<prefix>-history` (`CREATE AADUSER ... IDENTIFIED BY '<history UAMI clientId>'`) with `SELECT` on `history.history` only (no writes, no DDL). Schema matches Terraform: `history(id varchar(80) PK, session_id varchar(160) NOT NULL, status varchar(40), total_cents int, created DOUBLE)`, index `ix_history_customer_created(session_id, created)`, plus `dataset_loads`. No historical data was loaded and nothing went through the queue (0 rows).
- Gotcha: a managed-identity token cached before the runner joined the admin group lacked the group claim (error 9106). Request the token with a trailing-slash resource (`https://ossrdbms-aad.database.windows.net/`) or wait for cache expiry. Remove the temporary group membership and identity attachments afterwards and deallocate the runner.
- Verified: History app `/healthz` 200, unauthenticated `/history` 401, history identity reads MySQL (0 rows) and DDL is denied.
- MySQL 8.0 is not used: it incurs paid Extended Support from 2027-02-01, and in-place major upgrade is not supported on Burstable, so the (empty) server was recreated on 8.4.

### History API access policy and load (Bicep)

The History app EasyAuth `defaultAuthorizationPolicy` allows only the web (BFF) managed identity (`allowedApplications` = web UAMI client ID, `allowedPrincipals.identities` = web UAMI object ID), matching Terraform. The 250,000-row history dataset (logical sha256 `041ad932311e6f91a55a69232963e2f98a908303fdac4bfab0b65ebc83171464`) is loaded directly into MySQL with no queue dispatch. Probes from the in-VNet runner: `/ready` 200; fixture customers return exactly 3 rows; empty customer 200 with no rows; unauthenticated 401; runner identity 403; wrong audience 401.


### Customer sign-in app registration (Bicep)

After creating the customer app registration (before first sign-in), enable ID-token issuance and register both callbacks, exactly as the Terraform private flow does. Without this, sign-in fails with AADSTS700054 (response_type 'id_token' is not enabled):

    az ad app update --id <customer-app-id> --enable-id-token-issuance true --web-redirect-uris https://<edge-host>/.auth/login/aad/callback https://<prefix>-web.azurewebsites.net/.auth/login/aad/callback


### Archived demo history seed (Bicep environment)

The Bicep environment (subscription <WORKLOAD_SUBSCRIPTION_ID>) ran the same `scripts/seed-private-history.py` and `data/history-demo-seed-v1.json` (LF SHA256 `b5bdfcf8da403b90e1192a7fdc7d75ca10ee33f39703ba14e0937285a67c335c`) from the private runner, sourced from its own fulfilled checkout order. Result: 60 demo rows, history total 250,060, original 250,000-row hash `041ad932...` unchanged, replay inserted 0, no queue dispatch. A BFF-identity read of `/history` returns the latest 30 (cap unchanged). Temporary Reader role, web UAMI attachment and admin-group membership were removed and the runner deallocated.



### Web v4: client token refresh (PR #13)

- Web image `retail-web:v4-session-refresh` (digest `sha256:ea2d3a92d01e89a55711fe91daef1928e8d79c1f41254355b9519c4e157bbed6`) = v3 base plus `COPY web /app/web` (same layering as `Dockerfile.storefront`), built on the in-VNet runner; served `app.js`/`index.html`/`styles.css` SHA256 match the repo source. Gate: debsecan 0 fixable, pip-audit clean (the new layer adds only static files). Deployed by changing only the web app's `linuxFxVersion`; before/after `config`, `appsettings` and `authsettingsV2` diffs show no other change (the platform reports `minimumElasticInstanceCount` as 1 on this dedicated plan; it is inert). Rollback: set `linuxFxVersion` to `DOCKER|retailbcp01acr.azurecr.io/retail-web@sha256:d768dd15e2f4ed82b6276a7eb9b318e027b37d8479848a28b837727fdf2b10c2` (v3). Probes: `/healthz` 200; anonymous `/` and `/api/bootstrap` 401. No temporary roles or identities were needed; runner deallocated.
