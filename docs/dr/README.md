# Disaster recovery: plan, drill SOP and backlog

Status: **Phase 1 design only.** Nothing described here has been provisioned,
failed over or tested. All numbers are targets or list-price estimates, not
measurements. Evidence gathered on 2026-11-30 was read-only (region metadata,
quota usage, resource-provider locations, Azure retail prices, Microsoft Learn).

| Document | Purpose |
|---|---|
| [dr-plan.md](dr-plan.md) | Per-component inventory and DR strategy, RPO/RTO, consistency order, network/identity/DNS design, two secondary-region tracks |
| [dr-cost-estimate.md](dr-cost-estimate.md) | Secondary-region standby and 24 h drill cost, with unverified items flagged |
| [dr-drill-sop.md](dr-drill-sop.md) | Parameterized drill runbook: pre-checks, Chaos Studio, failover, 24 h run, failback, validation, gates |
| [cross-subscription.md](cross-subscription.md) | Same-subscription vs cross-subscription DR per component, and recommendation |
| [client-simulator.md](client-simulator.md) | Playwright client-simulator design for the before / during / after periods |
| [implementation-backlog.md](implementation-backlog.md) | Ordered Bicep-first work items, then Terraform parity; permissions and quota |

## Ground rules (inherited, non-negotiable)

* **Bicep leads** (subscription `<WORKLOAD_SUBSCRIPTION_ID>`, `infra-bicep`,
  RG `retailbcp01-private-rg`, Sweden Central). Terraform
  (`<HUB_SUBSCRIPTION_ID>`, RG `nsretailb8fa09-private-rg`) catches up afterwards.
  Both environments are currently **paused**; the plan never restarts anything without a gate approval.
* Sweden Central is primary and is checked first for anything regional.
* MCAPSGovDeployPolicies/MCAPSGovDenyPolicies are honored: no exemptions, no
  `SecurityControl=Ignore`-style tags, private-only data services, Entra-only data-plane auth.
* No tenant-wide Graph grants, no guest identities, no secrets in repo/chat/logs,
  payments remain honestly mocked, `retail/auth.py` is not changed.
* Package feeds: PyPI `https://packagefeedproxy.microsoft.io/pypi/simple`, NuGet
  `https://packagefeedproxy.microsoft.io/nuget/v3/index.json` only. Containers via `az acr build`.
* Deployments are verified by the user in **their own Firefox**, never the Copilot app browser.

## Two secondary-region tracks

| | Track A: paired | Track B: non-paired |
|---|---|---|
| Region | **Sweden South** (the actual Azure pair of Sweden Central, verified) | **Norway East** (fallback: Germany West Central, then North Europe) |
| Availability today | **Blocked**: not returned by any resource provider, no compute-usage endpoint; restricted region needing an access request | Available; 3 AZs; 100 vCPU and D*as*v5 quota free in both subscriptions |
| Lead IaC | Bicep (after access granted) | Bicep first |
| Verdict | Try after access is granted; if denied, record "blocked" with evidence, do not substitute | Run first |

The SOP and IaC are parameterized by `secondaryRegion` and `secondaryProfile`
(`paired` or `nonpaired`). Proposed sequence: Track B on Bicep, then Track A on
Bicep when access is granted, then Terraform parity for both.

## Tiered objectives (latest direction)

Tier 1 (catalog + place order): warm standby, RTO <= 15 min, RPO seconds. Tier 2 (profile, history, fulfillment): continuous replication, cold compute, RTO <= 4 h. Decisions 3 and 4 below are revised: Service Bus is not replicated (created on demand, SQL outbox is the truth, about USD 680/mo saved); PostgreSQL General Purpose plus cross-region replica is recommended; standby is about USD 600-800/month. Still pending: drill window, approvers, cost ceiling.

**Review entry point: [review-pack.md](review-pack.md)** (targets per component, measurement method, results template, access request draft, open decisions). No DR implementation or drill happens until explicit user go-ahead.

## Decisions needed from the user

1. **Sweden South access (Track A)**: authorize an access request for both subscriptions? If denied, Track A is documented as blocked.
2. **Secondary region for Track B**: confirm Norway East (fallback Germany West Central).
3. **Cost envelope**: confirm roughly USD 1.2-1.3k/month standby (about USD 300-350 for a 7-day drill window) plus USD 160/month primary PostgreSQL uplift. Service Bus Premium alone is about USD 680 (USD 880 in Sweden South) per month; approve provisioning the secondary namespace only for the drill week.
4. **PostgreSQL**: approve Burstable to General Purpose (D2ds_v5) in primary for a real cross-region replica, or accept backup/restore (RPO hours).
5. **Redis cart**: accept cart loss on failover (independent cache in region 2) instead of Active geo-replication (not supported on Balanced B1; needs a recreate).
6. **MySQL history**: accept rebuild-from-versioned-dataset (static data, RPO nil) instead of a General Purpose cross-region replica.
7. **Simulator sign-in**: customer sign-in is Entra with the app session; no guest or MFA-exempt accounts are allowed. Approve operator device-code sign-in for N synthetic member users at each re-auth point (about every 8 h in the 24 h run), and the simulator host (user workstation vs a VM in a third region).
8. **Browser engine**: approve Playwright Chromium via the installed Edge channel (no download) and/or the Playwright Firefox build download (CDN outside the approved feeds).
9. **AKS chaos**: AKS has `disableLocalAccounts: true`, which blocks classic Chaos Mesh faults. Accept node-scale-set Shutdown plus the Chaos Studio AKS extension (preview, to be validated) instead of enabling local accounts.
10. **Provider registration**: allow `Microsoft.Chaos` registration (currently `NotRegistered`) and chaos target onboarding in the Bicep subscription only, with resource-scoped roles.
11. **App changes**: allow a small non-auth outbox/fulfillment reconciliation script if Service Bus is not geo-replicated (never touching `retail/auth.py`).
12. **Drill window**: pick the prep + 24 h window and the approvers/on-call named in the SOP.
