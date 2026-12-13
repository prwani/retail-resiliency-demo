# Region selection assessment (Azure/AzRegionSelection)

Run date 2026-12-02, subscription `<WORKLOAD_SUBSCRIPTION_ID>`. Read-only on Azure; nothing was created or changed.
Tool: `Azure/AzRegionSelection` at commit `5c38257` (cloned to a temp folder, code unmodified; `git status` shows only generated outputs). Raw outputs are in `raw/`.

## What was run

| Stage | Result |
|---|---|
| 1-Collect `Get-AzureServices.ps1` (resource-group scope, no cost) | OK for `retailbcp01-private-rg`, `retailbcp01-sim-rg`, `retail-shared-identity-rg`; 171 resources merged into `resources.json` (local-only, not committed because it contains subscription IDs). Subscription scope was avoided because it contains unrelated workloads. |
| 2-AvailabilityCheck `Get-AvailabilityInformation.ps1` | OK (18 min). |
| 2-AvailabilityCheck `Get-Region.ps1` | OK for swedencentral, norwayeast, germanywestcentral, polandcentral, northeurope, westeurope, francecentral, switzerlandnorth, uksouth, italynorth. |
| 3-CostInformation `Perform-RegionComparison.ps1` | **Failed**, exact error: `Write-Error: No meter IDs found in ..\1-Collect\resources.json. Please run the Get-AzureServices.ps1 collection script first.` Meter IDs are only produced with `-includeCost $true`, which needs the `Az.CostManagement` module (PowerShell Gallery, not an approved feed, not installed) and Cost Management Reader access. No cost output exists. |
| 7-Report `Get-Report.ps1` | Not run: needs `ImportExcel` (PowerShell Gallery, not installed) and the cost file. |

I did not use the PowerShell Gallery. To get the cost and report stages, approve `Az.CostManagement` and `ImportExcel` from the PowerShell Gallery (or provide them another way).

The tool provides no latency, no capacity and no subscription-restriction data. It checks offering and SKU listings only (VM, disks, SQL DB, PG/MySQL flexible, storage). Everything else is just "resource type offered in region".

## Tool results

- 45 resource types, 53 checks per region: **0 unavailable in every region tested**, including Norway East, Germany West Central and Poland Central.
- One gap: **Norway East, PostgreSQL Flexible Server `Standard_B1ms`** is not confirmed. The tool's PG data has 0 SKUs for norwayeast (Sweden Central 549, Germany West Central 549, Poland Central 213; B1ms present in those three).
- VM SKUs (D2as_v5, D2s_v5, D4s_v5) are shown as available in every region, **which contradicts the subscription restrictions** below. The tool does not read `restrictions` for this subscription.

## Supplementary read-only check (not part of the tool)

`az vm list-skus` for the subscription (`raw/vm-sku-restriction-check.txt`), unrestricted VM SKUs returned per region:

| Region | SKUs usable | D2as_v5 / D2s_v5 / D4s_v5 |
|---|---|---|
| swedencentral | 1052 | all OK |
| northeurope | 145 | none |
| westeurope | 777 (514 restricted) | none |
| norwayeast, germanywestcentral, polandcentral, francecentral, uksouth, switzerlandnorth, italynorth | 0 | none (region closed to compute) |

## Recommendations

**(a) Primary: Sweden Central (keep).** Passes all 53 tool checks, is the only candidate with usable compute for this subscription, and has regional gpt-5.1 Standard (earlier research). No better region exists for this subscription.

**(b) Non-paired DR for a Sweden Central primary** (ranked, all need a VM/region access request for VM-backed parts, AKS nodes and the VMs; none is a pair of Sweden Central):

1. **Germany West Central.** Tool: all 53 checks pass including PG B1ms (549 SKUs). Moderate latency, EU Data Boundary, DataZone gpt options (earlier research).
2. **Norway East.** Lowest latency and same cost profile per earlier research, but the tool shows PG `Standard_B1ms` unconfirmed (0 PG SKUs listed). Verify PG capability before choosing it. The prior plan of record ranked it first.
3. **Poland Central.** Passes all checks; PG SKU list is smaller (213), still has B1ms. Unpaired.
4. Not recommended without checking: North Europe, West Europe, France Central, UK South, Switzerland North, Italy North pass the tool but are restricted or closed to compute (above), so they are no better than the three above.

Ranking caveat: items 1 and 2 are close. Germany West Central is placed first because the tool found no gaps, while the earlier research placed Norway East first on latency (unmeasured). Both regions behave the same on compute access.

Compute is blocked in all DR candidates today, so a DR drill cannot place VMs/AKS nodes until the access request is granted. Until then, DR in Sweden Central only (or non-VM services in the secondary) is the working option.

## Comparison with earlier research (`docs/dr/review-pack.md` section 10)

| Topic | Earlier research | This run | Verdict |
|---|---|---|---|
| Service availability in Norway East / Germany West Central / Poland Central | Listed | All listed | Agree |
| VM SKUs in those regions | NotAvailableForSubscription | Tool says available; `az vm list-skus` confirms 0 usable | **Tool disagrees; the tool is wrong for this subscription** (it ignores restrictions). Earlier research stands. |
| PostgreSQL SKU capability in Norway East | "Coarsely checked" | 0 PG SKUs listed, B1ms unconfirmed | **New flag**, not caught earlier. Needs a direct check. |
| DR order | Norway East, Germany West Central, Poland Central | Germany West Central first on tool data only | **Mild disagreement**, driven by the PG gap and not by latency. |
| Poland South | Invisible, no-go | Not evaluated (not in subscription locations) | Agree |
| Other EU regions | Not checked | Compute closed or restricted | New info, none better |
| Latency, cost, capacity | Latency unmeasured; cost not done | Not provided by the tool; cost stage failed (above) | Open |

## Caveats

- Availability is offering-level, not live capacity.
- Cost comparison and Excel report not produced (feed restriction above).
- Region list tested was chosen by me (nearby EU regions), not the tool's full list; `Availability_Mapping.json` was not kept in the repo because of size, the per-region files were.
- Raw provider dumps (3-12 MB) were left out of `raw/`.

## Tool reference

Tool: https://github.com/Azure/AzRegionSelection (MIT). Only outputs generated by running it are kept here; none of its source, scripts or docs are copied into this repo. To reproduce, clone it and follow its wiki.
