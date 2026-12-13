# Terraform/Bicep comparison contract

**Current lifecycle, 2026-12-01:** Terraform workload and both managed RGs are
deleted. Exact-account Foundry purge was approved; neither protected KV was purged.
Bicep's 169 resource IDs and recorded metadata/RBAC match the pre-delete baseline;
its five VMs remain deallocated. This is not an application-health claim.
The Terraform evidence below and in
the JSON snapshot is historical, not a live resource inventory. Shared identity,
tenant objects, backend and deallocated runner are retained. See the
[teardown/redeploy record](terraform-pause-restart.md); no parity certification
or deployment resumption is implied.
The two custom roles are no longer live after their sole assignable RG disappeared;
their [exact definitions](terraform-retained-custom-roles.json) are archived, not
silently recreated at a broader scope.

Compare `terraform-environment-parity.json` with a Bicep file using the same
keys, capture time, evidence scope and freshness. Normalize subscription-specific
names/IDs and DNS suffixes; do not normalize away SKU, scale, authentication,
private-access, CVE, data or execution differences. This is **not yet a
certification that the environments are identical**.

| Area | Terraform evidence | Bicep comparison required |
| --- | --- | --- |
| Inventory | Workload-RG ARM type counts saved; excludes runner/state/AKS-managed RG and some nested resources | Same discovery scope; explain policy-owned extras |
| Sizes | P0v3, SQL S0/10GiB, PG B1ms/32GiB, ACA0.25CPU/0.5GiB min1/max2, AKS one D2as_v5 node, FC1/512MB/max40 | Match every sizing field, not just service names |
| Network | Eleven approved workload PEs, thirteen DNS zones; private AKS/ACA; PG delegated subnet; public backend access disabled | Verify matching private routes/DNS; no policy exceptions |
| Identity | Entra SQL/client SIDs, PG/object mappings, v2 EasyAuth/token store, scoped service grants; temporary runner/SQL access gone | Verify roles and auth behavior, not just identity existence |
| Images/UI | Exact digest and thirteen-advisory/53-match lab disposition saved; Firefox-visible UI confirmed | Different digest/advisory set requires own acceptance; compare source/UI behavior |
| Data | Live SQL5,746,915 rows, not original fixture5,570,000; prior PG100k/Cosmos10k readbacks | Report actual counts/freshness and natural processing differences |
| Dispatch | Historical pending0, total pending0; one fixture DLQ left untouched | Same fixture-only repair; no clearing DLQ or overwriting new orders |
| Business flow | Actual user order/payment/event/published/fulfilled/receipt/notification reconciled | Own real Firefox order with exact identifiers and readback |
| Power | Retail AKS, PostgreSQL/MySQL, web/History/Functions and both ACA apps stopped2026-11-28; runner remains deallocated; SQL S0 remains Online | Compare intentional pause state and automatic database restarts, not force-start services |
| Foundry | [Approved Global execution](foundry-execution.md) partially created account/model and supporting resources; DNS refresh403 blocked private endpoint/project/agent; support remains disabled | Compare actual model/version/capacity, narrow role, partial state and private-harness evidence; never infer equivalent tested agents from matching IaC |
| Optional VM tier (historical) | Source 31c7567 validated; 14 prerequisite state instances recorded before teardown. Operator-created DCRs never imported; no VM compute/runtime roles/publication. Legacy disk/ASR `for_each` import blocker remains unresolved. The user superseded deployment/import approval with workload deletion; stale state is not live inventory. See `.azure/deployment-plan.md` | Implemented in `infra-bicep/modules/vm-*.bicep` (`vm_workloads`); compare independently observed runtime evidence, not source parity |
| Deferred | Analytics integration and DR/fault execution not activated | Independently approve integration and execution; never label planned capabilities operational |

SQL totals diverge naturally because the previously running worker created
fixture receipts/notifications and each environment has different real/test
orders. Historical dispatch suppression does not fabricate completion of those
orders. The original staged dataset/manifest is unchanged; future Azure imports
verify the explicitly transformed outbox expectation.

Once Bicep supplies comparable evidence, the coordinator can state which
**functional contracts** match and list remaining exceptions. Different
subscriptions, policies, images/CVE sets and data histories prevent an honest
claim of literal identity. Use either package for its own appropriately approved
environment, with one IaC owner: never alternate Terraform and Bicep ownership
over the same deployed resources without an explicit state/ownership migration.
User-facing deployment checks are performed in the user's Firefox, never in
the Copilot browser panel.

The user-requested retail-only pause is recorded in
[`terraform-pause-restart.md`](terraform-pause-restart.md), including prior
state/SKUs, preserved replica settings, dependency-ordered restart commands and
continuing charges. PostgreSQL automatically restarts after7 days, MySQL
after30 days. Unrelated five VMs are already deallocated; unrelated
`esaagent-ticket-api` is Running and untouched. This changes operational power
state only, not the shared infrastructure or business-data contract.

## Shared storefront session-refresh contract

Both environments must use the same `web/app.js` behavior: on the first API401,
GET `/.auth/refresh` with same-origin cookies/no-store, GET `/.auth/me` again,
then retry once using its refreshed AAD `id_token`. Concurrent401s share one
refresh. Preserve exact checkout body/key and all request headers; do not retry
403/500 or an initial transport failure. Failed refresh/retry clearly reports
"Session expired, sign in again." No server token-validation changes.

Terraform's gated image is
`sha256:27c2fbd2b215ad3485934a4e0b8f4bc7c4a6ec5c94cd7840e413d6c32da3dfcf`;
reviewed app.js LF SHA256 is
`253e207921d5591962a59d9799debf48786edf8cbd8735393d6220ed65203e00`.
Existing token store/offline_access/client-secret setting were read back, not
changed. Rollout was an out-of-band `linuxFxVersion`-only PATCH with exact
before/after auth/settings/network/identity/plan preservation. Only the web
digest input changed in runner Terraform tfvars. Rollback is the previous
`6214b0f29dfab81b149b3c0ea6fe6e6b3af789b7d4a4bafd22f9396d44bfca84`.
Nine Node/73 Python regressions, exact-source/nonroot build and fresh13/53
advisory gate pass. Running web/edge health, real401 boundaries and actual
BFF-audience orders/catalog/History reads pass; no customer JWT fabricated.

**Evidence limits:** direct deployed source/expired-session proof awaits the
user's Firefox. A fresh targeted Terraform plan failed403 because read-only
Reader cannot perform `Microsoft.Web/sites/config/list/action`; matching live
image/input is verified, completed fresh no-image-diff plan is not. No apply or
state write occurred; old state outputs await normal authorized reconciliation.
All temporary roles/attachment are gone and runner deallocated. Bicep's rollout
and equivalent receipts are pending; do not yet claim refresh-image parity.

## Shared MySQL directory/authentication contract

The user selected Entra-only authentication, without password authentication or
policy deviation. Both packages must use the following prerequisite contract;
this does not authorize MySQL creation before tenant-admin consent is confirmed.

| Setting | Both environments |
| --- | --- |
| Directory identity | One shared UAMI for both same-tenant subscriptions, in a standalone RG; Bicep session owns creation, coordinator relays the exact resource ID; separate from each History runtime identity |
| Terraform input | Existing external `mysql_directory_identity_id`; do not assign a second IaC owner to this prerequisite |
| Graph application permissions | Exactly `User.Read.All`, `GroupMember.Read.All`, `Application.Read.All`; no Directory Readers role or write permission |
| Grant execution | One tenant-admin action for the shared identity, with active Privileged Role Administrator or Global Administrator; Bicep session prepares the script, neither agent executes grants |
| Authentication | `aad_auth_only=ON`; no password-auth fallback or dual-auth exception |
| Engine/size | MySQL 8.4 GA, Burstable B1ms/1vCore/2GiB, 32GiB auto-grow storage, 7-day local backups; no HA or geo-redundant backup in this lab scope |
| Transport | `require_secure_transport=ON`, `tls_version=TLSv1.2` (single value matching the assigned policy predicate) |
| Consent gate | Verify exact tenant, service-principal object ID, managed-identity type, client ID, and all three app-role assignments; coordinator confirms before MySQL provisioning |
| Data path | Historical import directly into MySQL; historical records never enter the live order queue |
| Schema | `history(id VARCHAR(80), session_id VARCHAR(160), status VARCHAR(40), total_cents INT, created DOUBLE)`; primary key `id`, index `(session_id,created)`; loader checkpoint table `dataset_loads` |
| Runtime database grant | Per-environment History UAMI, created with its client ID and verified against MySQL's stored object-ID binding; USAGE and SELECT on `history.history` only |
| App hosting | Existing private History App Service shares P0v3; always-on, HTTPS, MI image pull, port8080, `python -m retail.service history` |
| App settings | `MYSQL_HOST`=its private Flexible Server FQDN, `MYSQL_DATABASE=history`, `MYSQL_USER`=its History UAMI name, own `AZURE_CLIENT_ID`, validating TLS roots; no password |
| API authentication | Entra v2 issuer/API audience; EasyAuth Return401 and `/healthz` exclusion; `allowedApplications` contains only its BFF UAMI client ID, `allowedPrincipals.identities` only its BFF UAMI object ID |
| API behavior | `/ready` runs a real database query; `/history` requires BFF service identity plus owned customer context, returns latest at most30 records; empty Azure customers are not seeded or assigned historical fixtures |

Do not create a duplicate identity or grant directory permissions to the History
runtime identities. Consume the same shared resource ID in both packages; do not
guess its location, name or principal ID. Validate cross-subscription identity
assignment access in the next scoped deployment before provisioning MySQL;
sharing directory consent does not grant Azure resource-assignment permissions.

Shared identity verified by ARM readback on 2026-11-28:
`/subscriptions/<WORKLOAD_SUBSCRIPTION_ID>/resourceGroups/retail-shared-identity-rg/providers/Microsoft.ManagedIdentity/userAssignedIdentities/retail-mysql-directory`.
Principal/object ID: `<GUID>`;
client ID: `<GUID>`;
tenant: `<TENANT_ID>`; location: Sweden Central.
Cross-subscription assignment was accepted by Terraform MySQL creation and
verified by ARM readback. Sharing does not grant deployment permissions; a
future rejection must still be reported before changing the contract.
Graph readback at `2026-11-28T07:49:51Z` confirms the exact three required
application roles. No agent granted permissions. Terraform MySQL was created
only after this readback and a validated, cost-approved saved plan.

The shared directory identity has no usage charge. MySQL B1ms compute plus 32GiB
storage is about USD18.91/730-hour month before extra backup/IO and policy-owned
Defender charges; the existing History App Service shares P0v3, with no new plan.
MySQL 8.4 has no current extended-support surcharge. MySQL 8.0's Azure Standard
Support ends January 31, 2027 and automatic paid Extended Support begins
February 1, 2027, so new deployments use 8.4
([version policy](https://learn.microsoft.com/azure/mysql/concepts-version-policy)).
Terraform History activation and BFF-only authorization were applied using
separately validated History-only plans, with no other resource updates.
Permission requirements follow
[Microsoft's MySQL Entra setup guide](https://learn.microsoft.com/azure/mysql/security/security-how-to-entra).

## Terraform History evidence, 2026-11-28

MySQL is Ready8.4/B1ms/32GiB, public access Disabled, with delegated subnet/private
DNS, Entra-only and TLSv1.2. The250,000-row original historical fixture passed
full logical readback SHA256
`041ad932311e6f91a55a69232963e2f98a908303fdac4bfab0b65ebc83171464`.
No historical queue dispatch or new-order mutation was performed.

### Owned archived demo seed, 2026-11-28

The user approved60 additional archived demo orders for the customer context of
their existing authenticated checkout, while retaining the latest30 API/display
cap. `data/history-demo-seed-v1.json` is the exact shared manifest, SHA256
(with LF line endings)
`b5bdfcf8da403b90e1192a7fdc7d75ca10ee33f39703ba14e0937285a67c335c`.
`scripts/seed-private-history.py` reads the customer context from an explicitly
selected existing fulfilled nonfixture checkout; it never guesses an identity
or creates a customer token. Bicep uses its own real checkout ID and must verify
that its owner is the same user before comparing the owned-row logical hash.

The seed has60 IDs labeled `DEMO-HIST-V1-<owner-hash>-01..60`, dates spanning
2024-11-01T12:00:00Z through2026-10-01T12:00:00Z,42fulfilled/6returned/
6refunded/6cancelled statuses, and deterministic1900..49899-cent totals.
The same `history` table and DOUBLE timestamps are used; no schema/API/UI/
image change. Conflicting rows fail instead of overwriting or reassignment.
Terraform inserted60 rows: total250000→250060. The original250,000-row
logical checksum remains unchanged, and exact shared-manifest replay inserted0.
Demo-row logical SHA256:
`5f3717c79ae1ddd453e417b4b36fae7cff5fec894f7756517d907b10c5dd9ee8`.

A real BFF managed-identity read for the existing checkout customer returns200,
the exact latest30 demo rows,55ms, with no synthetic runtime seed. SQL/live order/
outbox readback at10:25:39Z is unchanged:5,746,915rows, pending0, original
browser order fully reconciled; Service Bus active0/original DLQ1 untouched.
Both temporary Reader grants (initial seed and final shared-manifest replay),
DB-admin membership and BFF probe attachment were removed and absence verified;
runner is verified deallocated.73 Python regressions pass. User browser
verification remains in Firefox;60 are stored but only the latest30 are shown.

Initial EasyAuth empty policy rejected a correctly bound BFF token with
middleware403, while anonymous requests correctly returned401. The explicitly
approved BFF-only client/object policy resolved it. Current real probes pass:
database-backed readiness200; two distinct fixture customers' exact three
owned rows200,24/29ms and no overlap; empty customer200/no seed; anonymous401,
disallowed caller403, wrong audience401 and invalid customer context401.
These fixtures each have only three records: a30-row boundary was not exercised
against live data. The verifier compares the API to the source's latest at-most30
records and does not insert extra data to manufacture a threshold result.

The service uses unchanged base digest `c75b58fd...`; fresh scans retain the same
accepted13 no-fix OS advisories/53 matches and no CRITICAL/fixable HIGH/Python
findings. Full Python72 tests and mocked Terraform16 tests pass. No secret
values or customer access tokens are included in parity evidence.

All three maintenance ARM assignments and temporary DB-admin group membership
were removed and absence verified in both subscriptions. The temporary BFF
attachment is absent, the runner's system identity is unchanged, and the runner
is verified deallocated. Existing serving tiers remain active. Fresh SQL readback
at09:09:05Z still totals5,746,915, pending0; the protected real order remains
fulfilled with matching payment/receipt/notification, and queue active0/DLQ1
is unchanged. Bicep functional parity still requires its own comparable evidence.
