# Runbook: running chaos experiments and DR drills

Run this only after the workload is unparked and healthy (see the park/unpark runbook). Do not run it while parked.

## Preconditions

1. Workload unparked; storefront returns 200 through Front Door.
2. A DR-capable state exists: secondary-region resources and data replication as described in the DR plan. If the
   assessment reports missing standbys, the drills will correctly refute the hypotheses; fix those first or accept it.
3. `az login` (device code if needed) as an identity with Contributor on the workload resource groups only.
4. A recent assessment report (`agents/resiliency-assessment`, JSON).
5. A git-ignored `chaos-drill.config.json` with `allowedResourceGroups` set to the workload groups only (never the hub),
   `storefrontUrls`, and per-target `params` (failover group, servers, regions, origin names).
6. Agree a time window; tell anyone using the demo. Fabric capacities and the Fabric DR OneDrive switch are out of scope.

## Steps

1. Review the plan, executing nothing:
   `python -m chaos_drill plan --report <assessment.json> --config chaos-drill.config.json`
2. Dry run to read the exact commands:
   `python -m chaos_drill run --report <assessment.json> --config chaos-drill.config.json --kind chaos`
3. Run chaos first, one experiment at a time:
   `... run --execute --only CHX-001` and answer `yes` only after reading the blast radius and rollback.
4. Then drills: `... run --execute --kind drill --only DRL-002`. Planned SQL failover and Cosmos priority swaps
   change the active region; the agent fails back as its rollback step. Watch the storefront in your own browser.
5. Manual drills (PostgreSQL replica promote, Site Recovery test failover): follow the steps listed in the report;
   record times and compare with the tier targets.
6. Review `reports/drill-report.md`: verdicts, measured RTO versus target, rollback status, artifacts to clean up.

## If something goes wrong

- The engine aborts on its own conditions and rolls back; check "Rolled back" in the report.
- If a rollback failed, run the inverse command shown in the report manually (for example `az webapp start`, or
  `az sql failover-group set-primary` back to the original server) and confirm the storefront returns 200.
- Never use `--allow-data-loss`; escalate instead.

## After the drill

Delete restore copies and test failovers yourself (the agent never deletes). Update the DR plan with measured RTO and
RPO. Park the workload again if you are done. Keep reports local; they can contain resource names.

## Readiness gate

Run the assessment first (or pass `--assess`). The plan then lists, per experiment, ready or BLOCKED with remediation. Blocked experiments cannot be approved or executed; build the missing DR capability (for example a secondary Front Door origin, a SQL failover group, a second Cosmos region, a PostgreSQL replica), re-run the assessment and the plan. A run with nothing runnable exits with code 2.
Config tips: give web apps `params.edgeProfile` and `params.originGroup` so the Front Door check can be verified; facts that cannot be read count as missing. Offline: `--facts fixtures/facts-partial.json`.

