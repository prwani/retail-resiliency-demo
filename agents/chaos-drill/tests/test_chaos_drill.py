import json
import tempfile
import unittest
from pathlib import Path

from chaos_drill import planning
from chaos_drill.actions import CATALOG
from chaos_drill.cli import FIX, main
from chaos_drill.engine import Context, run_one
from chaos_drill.probes import FakeClock, SimWorld
from chaos_drill.safety import Policy, SafetyViolation, command_violations, enforce

REPORT = json.loads((FIX / "assessment-report-sample.json").read_text())
CONFIG = json.loads((FIX / "config-sample.json").read_text())
SCEN = json.loads((FIX / "simulation.json").read_text())


def make_ctx(scen=None, approve=True, **kw):
    clock = FakeClock()
    world = SimWorld(scen or SCEN, clock)
    ctx = Context(Policy.from_config(CONFIG), world.run, world, clock, lambda e: approve, "sub", simulate=True, arm=world.arm, **kw)
    return ctx, world


def exp(action):
    return next(e for e in planning.build(REPORT, CONFIG)["experiments"] if e["action"] == action)


class SafetyTests(unittest.TestCase):
    def test_forbidden_commands(self):
        for cmd in (["az", "group", "delete", "-n", "x"], ["az", "keyvault", "purge", "-n", "x"],
                    ["az", "policy", "exemption", "create"], ["az", "role", "assignment", "create"],
                    ["az", "resource", "list", "--query", "[?contains(name,'fabric')]"], ["bash", "-c", "x"],
                    ["az", "fabric", "capacity", "resume"]):
            self.assertTrue(command_violations(cmd), cmd)
        self.assertFalse(command_violations(["az", "webapp", "stop", "-n", "x"]))

    def test_catalog_commands_are_clean_and_no_data_loss_flag(self):
        for e in planning.build(REPORT, CONFIG)["experiments"]:
            for cmds in planning.commands_for(e, "sub"):
                for c in cmds:
                    self.assertFalse(command_violations(c), c)
                    self.assertNotIn("--allow-data-loss", c)

    def test_allow_list_and_hub_exclusion(self):
        pol = Policy.from_config(CONFIG)
        hub = {"name": "demo-hub-web", "resourceGroup": "demo-private-rg", "module": "hub"}
        with self.assertRaises(SafetyViolation):
            enforce(pol, hub, [["az", "webapp", "stop"]])
        with self.assertRaises(SafetyViolation):
            enforce(pol, {"name": "x", "resourceGroup": "other-rg"}, [["az", "webapp", "stop"]])
        with self.assertRaises(SafetyViolation):
            enforce(pol, {"name": "demo-prod-web", "resourceGroup": "demo-private-rg"}, [["az", "webapp", "stop"]])
        pol.explicit_allow.add("demo-hub-web")
        enforce(pol, hub, [["az", "webapp", "stop"]])


class PlanningTests(unittest.TestCase):
    def test_experiments_derived_from_findings(self):
        plan = planning.build(REPORT, CONFIG)
        actions = {e["action"] for e in plan["experiments"]}
        self.assertTrue({"web-app-stop", "sql-failover-group-planned", "cosmos-failover-priority"} <= actions)
        e = plan["experiments"][0]
        for key in ("hypothesis", "steadyState", "blastRadius", "abortConditions", "rollbackDescription", "derivedFrom"):
            self.assertTrue(e[key])
        pr = [x["priority"] for x in plan["experiments"]]
        self.assertEqual(pr, sorted(pr, reverse=True))
        self.assertTrue(any(u["target"] == "demo-hub-fw" for u in plan["unmatchedTargets"]))

    def test_kind_filter_and_tier_rto(self):
        self.assertTrue(all(e["kind"] == "drill" for e in planning.build(REPORT, CONFIG, "drill")["experiments"]))
        self.assertEqual(exp("sql-failover-group-planned")["rtoTargetMinutes"], 15)


class EngineTests(unittest.TestCase):
    def test_dry_run_executes_nothing(self):
        clock = FakeClock()
        world = SimWorld(SCEN, clock)
        ctx = Context(Policy.from_config(CONFIG), world.run, world, clock, lambda e: True, "sub")
        r = run_one(exp("web-app-stop"), ctx)
        self.assertEqual(r["status"], "planned")
        self.assertEqual(world.commands, [])

    def test_declined_runs_nothing(self):
        ctx, world = make_ctx(approve=False)
        self.assertEqual(run_one(exp("web-app-stop"), ctx)["status"], "declined")
        self.assertEqual(world.commands, [])

    def test_blocked_by_policy(self):
        ctx, world = make_ctx()
        e = exp("web-app-stop")
        e["target"]["module"] = "hub"
        r = run_one(e, ctx)
        self.assertEqual(r["status"], "blocked")
        self.assertEqual(world.commands, [])

    def test_abort_triggers_rollback(self):
        ctx, world = make_ctx()
        r = run_one(exp("web-app-stop"), ctx)
        self.assertEqual(r["status"], "aborted")
        self.assertTrue(r["rolledBack"])
        self.assertEqual([c[2] for c in world.commands], ["stop", "start"])
        self.assertEqual(r["recoverySecondsAfterRollback"], 20.0)

    def test_drill_measures_rto_against_target(self):
        ctx, _ = make_ctx(lag_fn=lambda: 2.0)
        ok = run_one(exp("sql-failover-group-planned"), ctx)
        self.assertEqual((ok["verdict"], ok["measuredRtoSeconds"]), ("confirmed", 240.0))
        self.assertEqual(ok["replicationLagSecondsBeforeInjection"], 2.0)
        slow = run_one(exp("cosmos-failover-priority"), make_ctx()[0])
        self.assertEqual(slow["verdict"], "refuted")
        self.assertGreater(slow["measuredRtoSeconds"], slow["rtoTargetSeconds"])

    def test_rollback_runs_even_if_probe_raises(self):
        ctx, world = make_ctx()
        ctx.probe = type("P", (), {"calls": 0, "check": lambda s: (_ for _ in ()).throw(RuntimeError("boom")) if world.commands else True})()
        with self.assertRaises(RuntimeError):
            run_one(exp("web-app-stop"), ctx)
        self.assertEqual([c[2] for c in world.commands], ["stop", "start"])

    def test_manual_actions_are_never_executed(self):
        ctx, world = make_ctx()
        r = run_one(exp("postgres-replica-promote"), ctx)
        self.assertEqual(r["status"], "manual")
        self.assertEqual(world.commands, [])
        for name in ("postgres-replica-promote", "asr-test-failover"):
            self.assertIsNone(CATALOG[name].inject)


class CliTests(unittest.TestCase):
    def test_simulate_writes_redacted_report(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(main(["run", "--simulate", "--out", d]), 0)
            data = json.loads((Path(d) / "drill-report.json").read_text())
            self.assertEqual(data["mode"], "simulation")
            self.assertIn("rtoMeasured", data["summary"])

    def test_default_is_dry_run_and_execute_needs_allowlist(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(main(["run", "--report", str(FIX / "assessment-report-sample.json"),
                                   "--config", str(FIX / "config-sample.json"), "--out", d]), 0)
            self.assertEqual(json.loads((Path(d) / "drill-report.json").read_text())["mode"], "dry-run")
            cfg = Path(d) / "c.json"
            cfg.write_text(json.dumps({"targets": []}))
            with self.assertRaises(SystemExit):
                main(["run", "--execute", "--report", str(FIX / "assessment-report-sample.json"), "--config", str(cfg)])

    def test_simulate_and_execute_conflict(self):
        with self.assertRaises(SystemExit):
            main(["run", "--simulate", "--execute"])


if __name__ == "__main__":
    unittest.main()
