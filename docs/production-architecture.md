# Production architecture and deployment modes

The lab retail store runs as a single spoke. A production setup adds edge, network security, DNS, DDoS, bastion access and security monitoring. This document describes that target and the Bicep flag that selects it.

> **Cost figures are list-price estimates** (Azure Retail Prices API, Sweden Central, USD/month, 730 h). Items marked *(est.)* were not returned by the price API or depend on traffic; verify with the Azure Pricing Calculator before committing. Not a quote.

## Deployment modes

`deployment_mode` in `infra-bicep/main.bicep`:

| Mode | What deploys |
|---|---|
| `app-only` (default) | The application stack: AKS, ACA, App Service, Functions, SQL, Cosmos, PostgreSQL, MySQL, Redis, ACR, Key Vault, storage, NAT, private endpoints, monitoring, VM tiers, backup. **No Front Door, no Premium Service Bus.** In `network_mode = 'public'` with `public_service_bus_sku = 'Standard'`, a Standard Service Bus is kept. The Front Door WAF policy and DNS zone are kept (park/unpark uses them). |
| `full` (prerequisite: register providers `Microsoft.SecurityInsights` and `Microsoft.OperationsManagement` on the subscription, or Sentinel onboarding fails with `MissingSubscriptionRegistration`) | Everything in `app-only` plus Front Door Premium (+ WAF, private-link origin), Service Bus Premium (+ private endpoint), and a hub platform in `<name>-hub-rg`: Azure Firewall Premium, DNS Private Resolver, Bastion, DDoS IP Protection, hub-spoke peering, hub DNS links, Sentinel. |

The default `app-only` matches the live environment (Front Door and Service Bus are parked). It is a change from earlier `main.bicep`, which always deployed both: re-running main no longer recreates them unless `-p deployment_mode=full`.

```
az deployment sub create -l swedencentral -f infra-bicep/main.bicep -p infra-bicep/local.bicepparam -p deployment_mode=full
```

Related options (full mode only): `hub_ddos_mode` (`None|IpProtection|Network`), `hub_firewall_tier` (`Standard|Premium`), `hub_vnet_cidr` (default `10.42.0.0/22`), `hub_deploy_bastion`, `hub_deploy_dns_resolver`, `hub_enable_sentinel`, `defender_plans` (default none).

Interplay:
- **Park/unpark** (`scripts/park-retail.ps1 -Target`) still applies in `full` (to cut cost while idle). In `app-only` there is nothing to park. Unparking in `app-only` is not needed; apps tolerate Service Bus absent.
- **`zone_redundancy`** also puts the hub Firewall, Bastion and public IPs in zones 1/2/3.
- The hub **route table is created but not attached** to spoke subnets, so enabling `full` does not change AKS/ACA egress. Attach it per subnet in a later, reviewed change (check required FQDNs and AKS egress type first).

## Architecture

```mermaid
flowchart TB
  U[Internet users] --> DDOS[DDoS IP Protection]
  DDOS --> AFD[Front Door Premium + WAF]
  AFD -- Private Link --> WEB[App Service web]
  OPS[Operators] --> BAS[Bastion]
  ONP[On-prem / VPN placeholder] --> DNSR[DNS Private Resolver]
  subgraph Hub[Hub VNet 10.42.0.0/22]
    FW[Azure Firewall Premium]
    BAS
    DNSR
  end
  subgraph Spoke[Spoke VNet 10.40.0.0/16]
    WEB --> AKS[AKS + ACA services]
    AKS --> DATA[(SQL, Cosmos, PG, MySQL, Redis)]
    AKS --> SB[Service Bus Premium]
    VMS[Loyalty / WMS VMs]
  end
  Hub <-- peering --> Spoke
  FW -. staged UDR egress .-> Spoke
  PDNS[Private DNS zones] --- Hub
  PDNS --- Spoke
  Spoke --> MON[Log Analytics + Sentinel]
  Hub --> MON
  Spoke --> BKP[Backup vaults / ASR]
```

## Components and justification

| Component | Why | Mode | Optional? |
|---|---|---|---|
| Front Door Premium + WAF | Global edge, TLS, WAF managed rules, private-link origin | full | No (core edge) |
| Service Bus Premium | Private, VNet-integrated order/fulfilment messaging | full | No for private mode |
| Azure Firewall Premium | Central egress filtering, TLS inspection, IDPS, threat intel | full | Standard tier is cheaper (~$912) |
| Hub VNet + peering | Hub-spoke isolation, home for shared services | full | No |
| DNS Private Resolver (inbound) | Resolve private-link zones from on-prem/VPN | full | Yes if no hybrid connectivity |
| Private DNS zones + hub links | Already in spoke; linked to hub | full | No |
| Public DNS zone | Custom-domain CNAME/validation (already in IaC) | both | Needs `custom_domain` |
| DDoS IP Protection (2 IPs) | Protect hub public IPs; WAF covers L7 | full | Network plan ($2,944) only for many IPs |
| Azure Bastion Basic | Browser access to VMs without public IPs | full | Yes |
| Sentinel (on existing workspace) | SIEM/SOAR on firewall, Front Door and platform logs | full | Yes ("lite": few connectors) |
| Defender for Cloud plans | Posture and workload protection | full | Yes, off by default (`defender_plans`) |
| VPN / ExpressRoute gateway | Hybrid connectivity | placeholder only (GatewaySubnet reserved) | Yes (~$140+ for VpnGw1 *(est.)*) |
| Application Gateway | Regional L7 WAF, only if Front Door is not used | not included | Alternative |
| NAT Gateway, backup, ASR | Already present | both | — |

## Monthly cost (USD, list, Sweden Central)

| Item | app-only | full | Basis |
|---|---:|---:|---|
| AKS nodes (2 x D2as_v5) | 140 | 140 | *(est.)* |
| App Service P0v3 | 65 | 65 | $0.089/h |
| Functions Flex + ACA | 30 | 30 | *(est.)* |
| SQL S0 | 15 | 15 | $0.4839/day |
| Cosmos, PostgreSQL, MySQL | 59 | 59 | *(est.)* |
| Redis Balanced B1 | 25 | 25 | $0.034/h |
| ACR Premium | 51 | 51 | ~$1.667/day |
| Private endpoints (~16) | 117 | 117 | $0.01/h each *(est.)* |
| NAT gateway + IP | 37 | 37 | |
| Storage, Key Vault, Log Analytics/App Insights | 22 | 22 | *(est.)* |
| Backup (vaults, storage) | 100 | 100 | *(est.)* |
| **App-only subtotal** | **~660** | **~660** | |
| Service Bus Premium (1 MU) + PE | – | 684 | $0.9275/h + $7 |
| Front Door Premium + WAF + traffic | – | 345 | $330 base + usage *(est.)* |
| Azure Firewall Premium + PIP + ~500 GB | – | 1,290 | $1.75/h + $0.016/GB |
| Bastion Basic | – | 139 | $0.19/h |
| DNS Private Resolver inbound | – | 180 | *(est.)* |
| DDoS IP Protection, 2 IPs | – | 398 | ~$0.2726/h per IP |
| Hub peering data | – | 10 | *(est.)* |
| Sentinel-lite (~10 GB/day ingest) | – | 60 | *(est.)* |
| **Total** | **~$660** | **~$3,770** | full = app-only + ~$3,110 |

Not in totals (optional): DDoS Network plan $2,944 (replaces IP protection), Defender plans ~$150 *(est.)*, VPN/ExpressRoute gateway, Application Gateway, DNS resolver outbound endpoint, extra Service Bus messaging units, cross-region DR. Firewall Standard instead of Premium saves ~$365.

Today's live cost is lower than app-only while compute is paused (see `docs/bicep-pause-restart.md`).

## Notes and limits

- Nothing here was deployed or what-if'd against a live subscription; the Bicep was validated with `az bicep build` only.
- `full` needs Firewall/Bastion/DDoS capacity in the subscription; Sweden Central first.
- Defender plan names must be valid `Microsoft.Security/pricings` names.
- Policy (MCAPSGovDeployPolicies) compliance for the new resources (e.g., Firewall public IP, Bastion) is unverified until a real deployment.
