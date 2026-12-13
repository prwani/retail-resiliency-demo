# Application contracts

The local Python workload is implemented. Managed-service adapters, a Functions
entrypoint, container definition, prompt-agent authoring template and Terraform
preparation exist; none have been verified against a deployed Azure workload.
`RETAIL_ENV=azure` selects real adapters and fails on missing configuration.
It never substitutes SQLite or mock support for a failed Azure dependency.

The threaded HTTP server is a reference runtime, not a hardened public commerce
framework. Production use requires load testing, request/rate limits, release
review and operational hardening. The global SQL mutation lock deliberately
prioritizes lab correctness over production-scale transaction throughput.

## State and recovery

- SQL owns inventory, authoritative prices, active orders, mock payment journal,
  payment intents, outbox, consumer receipts, notifications and conversation
  ownership/retention. Cosmos enriches descriptive catalog fields; a catalog
  outage does not prevent retrying a priced reservation.
- A customer-scoped key identifies an exact normalized cart and decline choice.
  Changed contents return 409. Stock updates, order and payment-intent insertion
  share one transaction. Decline restores stock exactly once.
- A synthetic payment receipt is journaled by order ID before finalization.
  Paid status and outbox insertion are atomic. An HTTP timeout is an unknown
  result, not a reason to release stock.
- A relay claims a 15-second outbox lease, sends, then marks published. Lost
  acknowledgements can duplicate deliveries. The consumer atomically commits
  its receipt, fulfillment and notification before broker completion. It
  validates event/order correspondence and committed paid state.
- Pending reservations do not auto-expire. The server-recorded payment intent
  permits safe customer retries after browser restart. Investigate stale
  reservations; do not add stock-release timers without payment reconciliation.
  Early-skeleton orders lacking payment intents require their original request;
  no guessed legacy migration is attempted.
- Redis carts expire after 30 minutes. Cache loss may lose bags, never orders.
  PostgreSQL profile and MySQL history failures degrade those views, not checkout.
  Local history is synthetic and 210 days old; Azure history starts empty.
  No cross-database archival/deletion workflow exists.
- SQL Server uses a transaction-owned application lock; SQLite uses
  `BEGIN IMMEDIATE`. PostgreSQL profile upserts are atomic. Azure schema
  initialization is explicit, never application-startup side effects.

These are application invariants, not measured RTO/RPO claims. Zone HA,
cross-region DR, backups and chaos experiments are separate, unimplemented
exercises. A process 200 does not establish purchase recovery.

## Identity, configuration and TLS

App Service's configured Entra integration signs in the customer. The BFF
independently checks RS256 signature/JWKS, exact issuer/audience, expiry and
user context (`nonce` for the expected ID-token flow or delegated `scp`).
App-only tokens cannot stand in for customers. This initial adapter supports
one tenant, not a complete external-customer identity product.

The BFF hashes issuer/object ID into a customer identifier and sends it only
to configured HTTPS services with its own app token. Retail APIs verify the
caller identity and customer ownership. An operator additionally needs the
`Retail.Operator` customer app role. JWT app permissions, requested access-token
version and database users require explicit Entra/operator configuration.
ARM identity/RBAC resources do not create database data-plane principals.

| Setting | Meaning |
|---|---|
| `RETAIL_ENV`, `RETAIL_NETWORK_MODE` | `local`/`azure` adapter profile, `public`/`private` network contract |
| `RETAIL_ALLOWED_HOSTS` | Exact comma-separated Host allowlist per HTTP role |
| `AZURE_TENANT_ID`, `AZURE_CLIENT_ID` | Tenant and selected managed/workload identity |
| `RETAIL_TOKEN_ISSUER` | Exact tenant v2 issuer URL |
| `RETAIL_API_AUDIENCE`, `RETAIL_API_SCOPE` | Internal API audience and app-token scope |
| `RETAIL_CUSTOMER_AUDIENCE` | BFF/customer login application ID for expected tokens |
| `RETAIL_CUSTOMER_ISSUER`, `RETAIL_CUSTOMER_JWKS_URI` | Optional. Customer-token issuer and https JWKS URL (Entra External ID: `https://<tenantId>.ciamlogin.com/<tenantId>/v2.0` and `.../discovery/v2.0/keys`). Unset keeps the workforce issuer/keys. Staff/service tokens always use `RETAIL_TOKEN_ISSUER`. |
| `RETAIL_AUTH_MODE` | `local` (web role only) enables app-native email+password accounts: `GET /api/auth/session`, `POST /api/auth/register`, `/api/auth/login`, `/api/auth/logout`; all other `/api/*` need the `retail_auth` cookie, and mutations need `X-CSRF-Token`. Unset keeps Entra bearer auth. |
| `RETAIL_SESSION_SECRET` | >=32 char cookie-signing secret (Key Vault reference). Required when `RETAIL_AUTH_MODE=local`. |
| `RETAIL_ALLOW_REGISTRATION`, `RETAIL_OPERATOR_EMAILS` | `0` disables self-registration; comma list of emails granted `Retail.Operator`. |
| internal `/accounts/register`, `/accounts/login` | Profile-role endpoints (web identity only) backing local auth; return `{id,email,display_name}`; errors `account_exists` 409, `invalid_credentials` 401, `account_locked` 429. |
| `RETAIL_CALLER_WEB_OIDS`, `RETAIL_CALLER_ORDERS_OIDS`, `RETAIL_CALLER_WORKER_OIDS` | Per-role workload principal object-ID allowlists |
| `RETAIL_ORDERS_URL`, `RETAIL_PAYMENT_URL`, `RETAIL_PROFILE_URL`, `RETAIL_HISTORY_URL` | HTTPS application endpoints |
| `SQL_SERVER`, `SQL_DATABASE` | SQL Entra/ODBC18 target |
| `POSTGRES_HOST`, `POSTGRES_DATABASE`, `POSTGRES_USER` | PostgreSQL Entra principal and target |
| `POSTGRES_SSL_ROOT_CERT` | Optional trusted root path; default `system` requires libpq 17+ |
| `MYSQL_HOST`, `MYSQL_DATABASE`, `MYSQL_USER` | MySQL Entra principal and target |
| `REDIS_HOST`, `AZURE_CLIENT_OBJECT_ID` | TLS Redis endpoint and Entra object ID, not application/client ID |
| `COSMOS_ENDPOINT`, `COSMOS_DATABASE` | Entra-backed catalog, container `products` |
| `KEY_VAULT_URI` | Vault holding `mock-merchant-signing-key`, not a real merchant credential |
| `SERVICE_BUS_FQDN`, `SERVICE_BUS_QUEUE` | Relay sender target |
| `ServiceBusConnection__fullyQualifiedNamespace` | Functions identity-based trigger connection; configure matching managed-identity settings |
| `APPLICATIONINSIGHTS_CONNECTION_STRING` | Azure Monitor export destination, not evidence telemetry has arrived |

SQL verifies its certificate through ODBC18. PostgreSQL uses `verify-full`;
MySQL/Redis verify CA trust and hostnames. Verify trust roots in the chosen
image/Functions runtime. Tokens are acquired at connection time, not committed
in connection URLs.

Private DNS must resolve to intended private IPs from each compute subnet.
Validate public-deny settings and routes separately. The normal launcher
forces local adapters and never scans a subscription.

## Schema and application delivery

After approved provisioning and database identity grants, a scoped operator
can explicitly initialize synthetic schemas, with target/identity variables set:

```powershell
$env:RETAIL_ENV = "azure"
python -m retail.cloud --role orders --confirm-synthetic-schema
python -m retail.cloud --role profile --confirm-synthetic-schema
python -m retail.cloud --role history --confirm-synthetic-schema
python -m retail.cloud --role catalog --confirm-synthetic-schema
```

These mutate data-plane schema and seed products; they are **not local startup
commands**. Run only on approved lab targets. Rerunning does not reset SQL
stock/orders. No general schema migration or existing-customer import exists.

The Docker image starts a role with `python -m retail.service <role>`. Cloud
workers use the Functions host with `function_app.py`/`host.json`, not the local
worker loop. Its runtime/binding dependencies need release verification; the
worker calls the orders API rather than connecting directly to SQL.

## Support-agent boundary and retention

`agents\azure.yaml` describes the selected saved **prompt** agent with
`microsoft_copilot_preview`, not an ACA container or local model. It is an
unpublished authoring template. Select the real project/model, preview consent,
quota and region before any provision/invocation. See the official
[managed harness guide](https://learn.microsoft.com/azure/foundry/agents/how-to/use-tools-skills-copilot-harness).

Public support requires `RETAIL_SUPPORT_ENABLED=true`,
`FOUNDRY_PROJECT_ENDPOINT`, `FOUNDRY_AGENT_NAME` and
`FOUNDRY_AGENT_VERSION`. The BFF checks the saved version's prompt kind,
harness, disabled built-ins and exact three-function allowlist before invocation,
and rejects endpoint routing to any other version. The SDK invokes a named
endpoint: restrict control-plane publication/routing permissions. Metadata
verification is not an immutable transport-level pin against concurrent
control-plane edits. Private support returns explicit unavailable.

Only `get_my_order_status`, `get_my_profile_summary` and `get_my_order_history`
are exposed. BFF code validates arguments and binds customer identity. There
are no database, shell/filesystem/web/subagent, arbitrary-URL or order-mutation
tools. All five built-ins default to disabled. azd YAML uses `defaultConfig`;
the saved REST/SDK definition uses `default_config`.

SQL retains server-owned conversation IDs, customer ownership and 24-hour
expiration. Redis only supplies the distributed turn lock. Every minute, the
BFF attempts deletion of up to ten expired Foundry conversations and removes
SQL records only after deletion succeeds. Customers can request deletion with
`POST /api/support/forget`; this does not delete retail records. Monitor cleanup
backlog: outages and backlog can delay erasure. Keep the sweeper running or
delete remaining conversations before disabling support/removing the BFF.
This is not a guaranteed 24-hour erasure SLA.

At most six read-only calls and three continuation rounds are accepted.
Responses requests have a 20-second client timeout and no SDK retry; the
distributed turn lease is 240 seconds. Timeout is not proof inference stopped
or a spend cap. No unsupported `store:false`, strict schemas or output-token
controls are used. Shopping has no AI dependency. The harness is preview
without a production SLA; model costs and private isolation remain release gates.

## HTTP, telemetry and local simulation

Browser mutations require JSON and reject cross-origin Origin headers.
Local simulation additionally requires the same-origin bootstrap token,
allowlisted scenario and finite duration. No endpoint executes cloud commands.
The local cookie is HttpOnly/SameSite=Strict; Azure uses verified Entra identity.

`GET /healthz` is unauthenticated liveness subject to the Host allowlist.
Internal `/ready` requires service identity and runs a real database query;
catalog readiness also queries Cosmos in Azure. The operator view uses
unavailable, degraded and unknown. Uninstrumented cloud dependencies and
Functions heartbeat are unknown, not invented healthy states.

Dependency logs include application correlation ID, latency and status.
HTTP calls create OpenTelemetry SERVER/CLIENT spans and propagate W3C context.
Azure Monitor export is opt-in; verify arrival, sampling and redaction during
release. Tokens and support-message contents are not deliberately logged.
Functions has host logs and event/order correlation; full broker-to-HTTP trace
continuity still requires deployed verification.
