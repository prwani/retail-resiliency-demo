# Resiliency status viewer

Small, read-only web app that draws the retail architecture as a dark node-and-edge map and shows
**live** status badges inside each component card. One tab per deployment (Terraform and Bicep).

* Card state: `+` Healthy (green), `!` Degraded (amber: running but a resilience/security gap such as
  no zone redundancy or public access enabled), `X` Unavailable (red), `?` Unknown (lookup failed),
  `-` Off/stopped (grey, e.g. a stopped app).
* Badges: running/active state, zone redundancy (also shown as a tag under the card), replica or copy in
  another region, public network access, SKU/scale. Neutral grey "No other-region copy" is informational
  and does not turn a card amber.
* Top bar: **Refresh** button and an **Auto-refresh (5s)** toggle.

## Run (one command)

Prerequisites: Python 3.10+ (standard library only, no packages to install) and `az login` with at least
**Reader** on both subscriptions.

```powershell
python status-viewer\server.py
```

Open <http://127.0.0.1:8765> in your browser. Options: `--host`, `--port` (or `VIEWER_HOST`,
`VIEWER_PORT`). The first request after start can take ~10 s while the `az` access token is fetched;
later refreshes take 1-3 s and are cached for 2 s server-side.

## How it works

`server.py` serves the static UI and `/api/deployments`, `/api/status?deployment=<id>[&force=1]`.
`azure_client.py` gets a bearer token from `az account get-access-token` and issues **ARM GET requests only**
(POST/PUT/PATCH/DELETE to the viewer return 405). No secrets are stored, logged or returned; failed lookups
surface as short messages ("forbidden (needs Reader)", "resource not found") and show as grey `?` cards.

Deployments are in a local, git-ignored `deployments.json` (copy `deployments.example.json` and fill in your real subscription IDs; the example is used if the local file is absent) (subscription, resource group, resource-name prefix). Resource names
follow `<prefix>-aks`, `<prefix>-sql`, etc.; the component catalog and badge rules are in `components.py`.

## Icons

`static\icons\*.svg` are unmodified icons from Microsoft's official [Azure architecture icons](https://learn.microsoft.com/en-us/azure/architecture/icons/),
bundled locally so the page works offline. Per Microsoft's terms they may be used in architecture diagrams and
documentation, unaltered (no cropping, flipping, rotating or distortion), to represent Azure services only.
See also `docs\architecture\icon-attribution.md`. Container Apps cards use the Container Apps Environments artwork.

## Tests

```powershell
python -m unittest discover -s status-viewer\tests
```

## Hosting remotely later

The backend is a single stateless process. Package it in a container and run it on App Service or Container
Apps with a **system-assigned managed identity** granted **Reader** on the two resource groups. Replace the
`az` token call in `azure_client.py` with `azure-identity` `DefaultAzureCredential` (install from the approved
PyPI feed) and put Entra authentication (App Service "Easy Auth") in front, since the page exposes
architecture details. For this private lab, host it inside the VNet or behind the Front Door private origin.
Bind with `--host 0.0.0.0` only behind that authentication.

History API (App Service, Easy Auth, BFF-only) and its MySQL Flexible Server are separate cards with edges Web -> History -> MySQL, MySQL -> VNet/private link and MySQL -> Log Analytics. MySQL uses Entra auth only, so there is no Key Vault edge.

Foundry (account, GPT-5.1 deployment, project), the optional VM tier (loyalty and WMS VMs) and optional DR resources (DR resource group, SQL failover group, Cosmos secondary region, Front Door DR origin, ASR vault) are shown as grey 'Not deployed (optional)' cards until the resources exist. Stopped or deallocated VMs are grey too, not failures. Private endpoints and DNS keep the existing representation (the VNet card plus 'private link' edges).

## Hub and workload modules (collapsible)

The page has two independent, collapsible groups: **Hub module** and **Workload module**. Click a group header to
expand or collapse just that group (they are not an accordion, so both can be open or closed together); **Expand all** /
**Collapse all** act on both. Each header shows a state pill and a one-line summary (resource group, region, health
count, serving region) so the state is visible while collapsed.

The hub is the shared-services resource group from `infra-bicep/modules/production-platform.bicep`, in its own
subscription: Azure Firewall (Premium), DNS Private Resolver (inbound endpoint), Bastion, DDoS IP protection on the
firewall/Bastion public IPs, hub VNet plus the `to-spoke` peering state, and Sentinel (onboarded on the workload's
Log Analytics workspace, so read from the workload subscription). It is enabled per deployment by an optional `hub`
block in the git-ignored `deployments.json` (see `deployments.example.json`; placeholders only):

```json
"hub": { "subscription": "<HUB_SUBSCRIPTION_ID>", "resourceGroup": "<HUB_PREFIX>-hub-rg", "prefix": "<HUB_PREFIX>", "region": "swedencentral" }
```

Resource names follow the Bicep (`<hub prefix>-hub-fw`, `-hub-vnet`, `-hub-bastion`, `-hub-dnsr`, ...). When the hub
resource group does not exist the section shows **Not deployed** with dimmed cards (no errors); a failed lookup
(for example no Reader access) shows grey "Hub lookup failed" instead. Deployments without a `hub` block (such as the
Terraform tab) show no hub section. Demo fixtures take an optional `hub` key (`{"deployed": bool, "components": {...}}`).

## Primary / DR view, serving region and demo mode

- The map has two sections with identical positions: **Primary** (the deployment's region) on top and **DR** (Norway East, from `drRegion` in `deployments.json`, default `norwayeast`) below. While no DR resources exist, DR collapses to one line, "DR not deployed", and expands automatically once the `<prefix>-dr-rg` resource group or any DR counterpart exists.
- Each primary card shows its **Tier** with target RPO/RTO (from `docs/dr/dr-plan.md`, table in `dr.py`) and a `DR:` line with the live counterpart state (SQL failover group role/replication state, Cosmos write region, Front Door `web-dr` origin, ACR replication, PostgreSQL replica, VMs).
- **Box colour = serving region**: blue primary, orange DR, grey neither/not deployed. The **dot** is health. The header shows the overall serving region, per-tier serving (Tier 1/2/3 can flip separately) and a banner while any tier is not served from primary.
- Serving region is derived from read-only GETs (Front Door origin priority/enabled, SQL failover-group role, Cosmos write location, PostgreSQL promoted replica, VM/app running state). Where it cannot be determined the card defaults to primary and the tooltip says so.
- **Demo mode** (no Azure access): `python server.py --mock dr-ready` (DR deployed, primary serving), `--mock failover` (Tier 1 serving from DR, Tier 2 still primary) or `--mock no-dr`. Fixtures live in `fixtures/*.json`; the page shows a DEMO marker.
