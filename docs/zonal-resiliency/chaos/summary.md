# Zonal chaos experiments – summary (Sweden Central, Bicep deployment)

Date: 2026-12-02. Definitions: `exp*.json`; probe: `probe.ps1`. Related: [../recommendations.md](../recommendations.md), WARA report in [../../wara/summary.md](../../wara/summary.md).

> **Disclosure:** the instruction "build but do not run" arrived while experiments 1 and 3 were executing/already finished, so they were run once (results below). Nothing has been run since. All Chaos resources were then removed, so the current live state is: no experiments, no targets, no chaos role assignments. Experiment 2 was never run.

## Runbook (to run later; needs an explicit go-ahead)
1. Resume the environment (`docs/bicep-pause-restart.md`) and confirm `/healthz` is 200.
2. Onboard target + capability: `PUT <resourceId>/providers/Microsoft.Chaos/targets/<Microsoft-VirtualMachine|Microsoft-VirtualMachineScaleSet>` and `.../capabilities/Shutdown-1.0` (api-version 2023-11-01, body `{"properties":{}}`).
3. `PUT` the experiment JSON to `Microsoft.Chaos/experiments/<name>` in `retailbcp01-private-rg`; read its system-assigned `principalId` with a GET.
4. Grant "Virtual Machine Contributor" to that principal scoped to the single VM / VMSS only.
5. Run `probe.ps1`, then `POST .../experiments/<name>/start`; wait for status Success and for the resource to be running.
6. Remove the role assignment, the experiment, then the target. Re-pause the environment.

## Steady state (defined before running)
- Front Door `/healthz` returns 200 (< 5 s), probed every 5 s.
- Front Door `/` returns 200 (observed; EasyAuth challenge applies to `/api/*`).
- Target resource returns to `running`; AKS nodes Ready and `orders` pod Running.
- **Not measurable:** order flow / lost or duplicated orders. Checkout needs a real Entra customer sign-in; no token was fabricated. A signed-in or in-VNet order test is a follow-up.

## Experiments
| # | Experiment | Result |
|---|---|---|
| 1 | VM shutdown 1.0 (abrupt, 5 min) on `retailbcp01-wmsapp` (Tier 1 WMS; stand-in for losing its zone) | VM stopped 14:49, running again 14:54:41 (~5.5 min, chaos auto-restart; status Success). Front Door `/healthz` and `/`: 64/64 200, max 4.1 s. **No storefront impact; WMS app tier itself was down for the whole fault with no redundancy** (single non-zonal VM). |
| 2 | VMSS shutdown 2.0 with zone filter `zones=[1]` on AKS VMSS | **Not run.** The VMSS and its nodes are non-zonal (zones=None), so the zone filter would match no targets and the experiment would fail. Definition kept for when pools are zonal. |
| 3 | VMSS shutdown 1.0 (abrupt, 5 min) of AKS node instance 12 (1 of 2 nodes) | Status Success (09:27:33–09:33:48 UTC). `/healthz`: 81/82 200, one 10 s timeout at 09:33:27 (end of fault); `/`: 82/82 200. `orders` pod was rescheduled (new pod name, Running); both nodes Ready afterwards. |

## Expected vs observed
- Zone-scoped faults cannot be exercised: VMs and the AKS pool are non-zonal, so a real zone loss cannot be simulated; a zone outage could take out everything in the zone at once (VMs, both AKS nodes, ACA env, non-ZR plans).
- Storefront `/healthz` stayed up in both faults, but it is not a deep health check (it does not exercise WMS or orders), so it understates impact.
- `orders` runs a single replica: pod was recreated rather than failing over (brief gap not visible through `/healthz`).
- 1-node loss on a 2-node pool was tolerated; zone loss with a single-zone pool would not be.
- DB/Redis zonal faults not run: Azure SQL (S0) and Cosmos zone redundancy are blocked on this subscription; PG/MySQL B1ms and Redis B1 have HA disabled (no HA to fail over).

## Follow-ups
1. Zonal VMs (WMS app/db, loyalty) and 3-zone AKS pool (needs recreation – user decision, see `../recommendations.md`); then run exp 2 as designed.
2. Run `orders` with ≥2 replicas and a PodDisruptionBudget.
3. Build a signed-in/in-VNet order-flow probe to measure loss/duplication and add a deep health endpoint.
4. Request Cosmos AZ capability; move SQL to vCore for zone redundancy.

## Cleanup
Chaos experiments, targets/capabilities and both temporary "Virtual Machine Contributor" assignments were removed. No code of the simulator or WARA tooling was modified.
