# Northstar Supply / retail-resiliency-demo

A synthetic retail lab with a storefront and operator view, durable checkout,
asynchronous fulfillment, profiles, historical orders and read-only customer
support. Inspired by the service separation in
[AKS Store Demo](https://github.com/Azure-Samples/aks-store-demo); application
code and product illustrations here are original, not vendored upstream code.

**Runs locally without Azure credentials. Terraform workload deleted on
2026-12-01; Bicep is preserved.**
See [the teardown and redeploy record](docs/terraform-pause-restart.md). Shared
identity, tenant objects, state and the deallocated private runner are retained;
old Terraform endpoints, deployment evidence and restart commands are historical,
not a currently available workload. Redeploy requires fresh approval and state
reconciliation.
The two custom roles are no longer live after their sole assignable RG was
removed; exact definitions are archived for approved recreation without widening scope.

The previously tested real Firefox order has reconciled payment/fulfillment evidence;
managed-identity History reads match their owned staged fixtures. Environment
parity, production SLOs and cross-region DR are not certified by these probes.
Infrastructure security/release gates remain in effect. There are no real
payments, shipments or customer records.

The following describes the historical Terraform deployment before removal.
Lab Entra identities, a restricted state backend and a private deployment
runner have been created. The user selected private backends to respect
inherited governance.
S1 was selected but failed actual regional placement capacity; the approved
lower-cost P0v3 storefront, AKS orders, warm ACA payment/profile and Front Door
private origin are active. Both Functions triggers are enabled: five preselected
fixture events passed real publish/fulfillment/receipt/notification checks.
The user accepted 13 individually documented
no-fix OS advisories for the exact private-lab image, not a clean scan.
The million-order fixture was generated on the Azure runner and hash-verified
through private Blob Storage. PostgreSQL's 100,000 profiles and Cosmos's 10,000
products match their manifests; SQL's million orders and every associated
payment/outbox/receipt/notification table passed full logical hash readback.
Private MySQL8.4 now holds250,000 checksum-verified historical records, and its
History App Service serves owned reads using Entra-only authentication.
Historical imports never enter the fulfillment queue. The actual Firefox order
has reconciled payment, publication, fulfillment, receipt and notification
evidence; Foundry remains disabled. See [environment parity](docs/environment-parity.md)
for the shared Terraform/Bicep contract and remaining comparison caveats.
Current scope and evidence are in `.azure\deployment-plan.md`.

The historical Azure sign-in entrypoint is no longer a usable Terraform test
target. Real browser testing found that the connected Windows
account is absent from the target tenant; an existing tenant test account is
needed. Customer sign-in/BFF/cart/profile/browser checkout remains unverified.

## Run locally

Requires Python 3.13. In PowerShell from this repository:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --index-url https://packagefeedproxy.microsoft.io/pypi/simple -r requirements.txt
.\.venv\Scripts\python.exe run.py
```

Open **http://127.0.0.1:4173**. Add products, open the bag, place a mock
order and follow it from `paid` to `fulfilled`. Try a declined payment,
edit a synthetic profile, load historical orders, or ask support about your
order ID. The operator panel exercises actual local dependency paths.

The launcher starts seven processes on loopback; ports 4173-4178 must be free.
Use `--port 4273` for a different six-port range. Ctrl+C stops the workload.
SQLite databases and per-service logs persist in `.local\`; a restart resets
simulations, not orders. `--data .local\another-lab` creates an independent
synthetic dataset. After an unclean shutdown, stop the owning processes before
removing only the named `launcher.lock` file.

Use `--no-simulations` to remove local mutation controls. Simulations expire
within 120 seconds; the UI selects 90 seconds. DNS, token and signing-key
caches intentionally delay some effects. These are **local substitutes,
not Azure outages or DR drills**.

## Workload mapping

| Process | Proposed Azure host and dependency | Local equivalent |
|---|---|---|
| Storefront/BFF (`web`) | App Service; Entra, Managed Redis, optional Foundry | Loopback HTTP, random customer cookie |
| Catalog/inventory/orders (`orders`) | AKS; Cosmos catalog, SQL inventory/orders/outbox | SQLite transactional store |
| Mock payments (`payment`) | Container Apps; SQL journal, Key Vault signing secret | Separate SQLite journal and local secret gate |
| Profiles (`profile`) | Container Apps; PostgreSQL, workload identity | Separate SQLite store |
| Historical orders (`history`) | App Service; MySQL, managed identity | Separate SQLite store with per-customer synthetic history |
| Outbox relay/fulfillment | Functions; Service Bus, orders API | Durable SQLite broker + `worker` process |
| Support | Foundry Agent Service **prompt agent + Microsoft Copilot managed harness preview** | Labeled deterministic mock; no model invocation |
| Local platform (`platform`) | Not deployed; DNS/private DNS, identity, vault/cache/broker mappings | Explicit loopback substitutes |

Cart expiration does not remove orders. Checkout reserves stock once,
journals the mock payment by order ID, and atomically commits paid status with
an outbox event. Send-then-mark publication and consumer receipts tolerate
redelivery. Retry an uncertain checkout using the saved key or **Your orders →
Retry this pending checkout**, which reuses the server-recorded payment intent.

Historical orders are a separate read model. The six-month example is **not**
a retention policy: no copy, archive, migration or deletion workflow is enabled.
Analytics, cross-region recovery and autonomous resilience agents remain future
work.

## Volume datasets

The [reproducible volume-data tooling](docs/volume-data.md) generates
**1,000,000 orders, 100,000 profiles, 250,000 historical orders and 10,000
products**: 1.36 million business records and 5.92 million relational rows.
The default fixture was generated and independently verified locally
(approximately 1.13 GiB); [its manifest](data/retail-v1-manifest.json) records
exact counts and content digests. Large database files stay outside Git.

```powershell
.\.venv\Scripts\python.exe -m retail.datasets generate
.\.venv\Scripts\python.exe -m retail.datasets verify
```

Data goes into `.local\datasets\retail-v1\`, separate from preview orders.
Resumable Azure loading has an explicit data-write gate bound to intended
subscription `<HUB_SUBSCRIPTION_ID>` and exact resource IDs.
No Azure data loading, cloud backup, replication or DR drill has been performed.

## Azure preparation

See the [deployment guide](docs/deployment.md) for the public/private deployment
selector, validation commands, identity/bootstrap prerequisites and release
gates. **Do not apply infrastructure simply to run the local demo.**

`scripts\deploy-retail.ps1 -NetworkMode public|private` provides a gated saved-plan
workflow; it does not bootstrap identities/databases, publish artifacts or
self-approve a deployment. The selected test target is public/Sweden Central.
Public Service Bus defaults to Standard with Entra-only access and no IP firewall.

Public mode does not mean anonymous APIs or unrestricted databases. Private
mode means private retail-backend connectivity; customer ingress may remain
public through Front Door/WAF. It is not proof of no internet egress.
Foundry support **fails closed in private mode** until the specific managed
Copilot harness's isolation has been validated. Azure mode never falls back
to local adapters.

The [application contracts](docs/application-contracts.md) distinguish
configuration, probes and real business recovery. Data-plane database grants,
schema initialization, image publication, TLS/ingress, Functions publication,
model/agent publication, quota/capacity and release probes require explicit
operator work and authorization. A configured Azure profile is not evidence
that these are complete.

## Validation

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
node --check web\app.js
git --no-pager diff --check
```

Tests cover stock concurrency, idempotency, persistence, expired delivery
leases, duplicate effects, customer boundaries, signed identity claims,
actual local failures/retries, read-only support contracts and Functions
send-before-mark behavior. They do not certify Azure integration.

Optional browser journeys against a running **local** profile:

```powershell
.\.venv\Scripts\python.exe -m pip install --index-url https://packagefeedproxy.microsoft.io/pypi/simple -r requirements-dev.txt
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe tests\browser_smoke.py
```

This performs synthetic purchases and local payment simulation, then captures
desktop, fulfillment and mobile screenshots in `.local\screenshots\`.

## Architecture and estimates

- [Azure-icon workload overview](docs/architecture/retail-overview.md).
- [Platform dependencies](docs/architecture/platform-dependencies.md).
- [Foundry support trust boundaries](docs/architecture/support-agent.md).
- [Sizing and approximate monthly costs](docs/architecture/azure-sizing-cost.md)
  and [private-lab incremental estimate](docs/architecture/private-lab-cost-addendum.md).
- [Azure icon provenance](docs/architecture/icon-attribution.md).

SVG and PNG diagrams are saved beside their Mermaid source documents. Estimates
describe their stated assumptions; implementation SKU choices or region
availability can change them. Recalculate before deployment.
## Infrastructure options: Terraform or Bicep

The deployment package ships both `infra\` (Terraform) and `infra-bicep\` (Bicep) with identical resources, `network_mode`, messaging SKU and `provision_mysql_history` controls. See [docs\deployment.md](docs/deployment.md#choose-terraform-or-bicep) for when to choose each. Neither is applied automatically.


## Personal data

Do not commit subscription/tenant/object IDs, emails or IPs. Use placeholders (<TENANT_ID>, <WORKLOAD_SUBSCRIPTION_ID>, <HUB_SUBSCRIPTION_ID>) in docs and read real values from env vars (HUB_SUBSCRIPTION_ID, WORKLOAD_SUBSCRIPTION_ID, AZURE_TENANT_ID, etc.) or git-ignored local files. WARA tool output stays local (see docs/wara/README.md; tool: https://github.com/Azure/Well-Architected-Reliability-Assessment). Run `python scripts/check-personal-data.py` locally before every commit (there are no CI workflows; optionally add it as a git pre-commit hook).


## Local-only data

Tenant-specific files (WARA collector config and outputs, region-selection raw dumps, status-viewer/deployments.json, local bicepparam) are never committed. Keep them in a folder outside the repo (the maintainer uses a local-only folder next to the checkout) and see docs/wara/README.md for how to recreate them from the example templates.

## Resiliency assessment, chaos and DR drills

The agentic assessment and chaos/DR-drill tooling lives in its own repository, [prwani/agentic-resiliency-toolkit](https://github.com/prwani/agentic-resiliency-toolkit), which uses this demo as its example target (see its quickstart). Everything about deploying, parking/unparking, DR/backup and cost stays here:

- Deploy: [docs/deployment.md](docs/deployment.md), [docs/architecture/azure-sizing-cost.md](docs/architecture/azure-sizing-cost.md)
- Park/unpark (Service Bus, Front Door) and pause/resume with hourly costs: [docs/bicep-pause-restart.md](docs/bicep-pause-restart.md), `scripts/park-retail.ps1`
- DR plan, backlog, drill SOP and DR cost: [docs/dr/](docs/dr/README.md)
- Backup: [docs/backup-azure.md](docs/backup-azure.md), [docs/backup-restore.md](docs/backup-restore.md)
