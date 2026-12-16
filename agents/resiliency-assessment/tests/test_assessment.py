import json
import tempfile
import unittest
from pathlib import Path

from resiliency_assessment.tiers import tier_of
from resiliency_assessment.tools import load_azqr, load_wara, run_azqr
from resiliency_assessment.plan import load_plan, run as plan_run
from resiliency_assessment.cli import DEFAULT_FIXTURE, FIXTURES, main
from resiliency_assessment.discovery import ReadOnlyViolation, assert_read_only, discover_fixture, discover_live
from resiliency_assessment.graph import Graph
from resiliency_assessment.llm import AzureOpenAINarrator, OfflineNarrator
from resiliency_assessment.models import Inventory, Resource, redact
from resiliency_assessment.synthesizer import assess


def fixture():
    return discover_fixture(DEFAULT_FIXTURE)


def titles(report):
    return {f["title"] for f in report["findings"]}


class ReadOnlyTests(unittest.TestCase):
    def test_allows_reads(self):
        assert_read_only(["az", "graph", "query", "-q", "Resources"])
        assert_read_only(["az", "sql", "db", "show", "-n", "x"])
        assert_read_only(["az", "resource", "list", "-g", "rg"])

    def test_rejects_mutations(self):
        for cmd in (["az", "group", "delete", "-n", "x"], ["az", "sql", "failover-group", "set-primary"],
                    ["az", "vm", "stop"], ["bash", "-c", "x"], ["az", "foo", "bar"]):
            with self.assertRaises(ReadOnlyViolation):
                assert_read_only(cmd)

    def test_live_discovery_uses_graph_for_both_modules(self):
        calls = []

        def runner(args):
            calls.append(args)
            return {"data": [{"id": "/x/a", "name": "a", "type": "Microsoft.Web/sites", "location": "SwedenCentral"}]}

        inv = discover_live({"workload": {"subscription": "s1", "resourceGroups": ["rg1"]},
                             "hub": {"subscription": "s2", "resourceGroups": ["hub"]}}, runner)
        self.assertEqual([r.module for r in inv.resources], ["workload", "hub"])
        self.assertEqual(inv.resources[0].location, "swedencentral")
        self.assertTrue(all(c[1:3] == ["graph", "query"] for c in calls))


PLAN = load_plan(FIXTURES / "dr-plan-sample.md")


def run_report(inv=None, azqr=True, wara=True, plan=True):
    rows = {"azqr": load_azqr(FIXTURES / "azqr-sample.json") if azqr else [],
            "wara": load_wara(FIXTURES / "wara-sample.json") if wara else []}
    return assess(inv or fixture(), OfflineNarrator(), rows, PLAN if plan else [])


class ToolIngestTests(unittest.TestCase):
    @staticmethod
    def skipIfMissing():
        try:
            import openpyxl
        except ImportError:
            raise unittest.SkipTest('openpyxl not installed')
        return openpyxl

    def test_adapters_normalize_rows(self):
        a, w = load_azqr(FIXTURES / "azqr-sample.json"), load_wara(FIXTURES / "wara-sample.json")
        self.assertEqual(len(a), 5)
        self.assertEqual(len(w), 3)
        self.assertTrue(all(r["source"] in ("azqr", "wara") for r in a + w))

    def test_wara_xlsx(self):
        openpyxl = self.skipIfMissing()
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "ImpactedResources"
        ws.append(["recommendationId", "id", "name", "type"])
        ws.append(["r1", "/subscriptions/<SUB>/resourceGroups/g/providers/Microsoft.Sql/servers/demo-sql/databases/orders",
                   "orders", "Microsoft.Sql/servers/databases"])
        rs = wb.create_sheet("Recommendations")
        rs.append(["recommendationId", "description", "impact"])
        rs.append(["r1", "Enable zone redundancy", "High"])
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "analyzer.xlsx"
            wb.save(p)
            rows = load_wara(p)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["source"], "wara")

    def test_run_azqr_command_and_guard(self):
        seen = []
        with tempfile.TemporaryDirectory() as d:
            run_azqr("sub", ["rg1"], Path(d), runner=lambda args: seen.append(args))
        self.assertEqual(seen[0][:2], ["azqr", "scan"])
        self.assertIn("--json", seen[0])
        self.assertIn("--resource-group", seen[0])

    def test_tool_findings_are_cited_and_corroborated(self):
        report = run_report()
        sql = [f for f in report["findings"] if f["source"] != "agent" and "SQL" in f["title"]]
        self.assertTrue(sql)
        merged = [f for f in report["findings"] if len(set(f["sources"])) > 1]
        self.assertTrue(merged)
        self.assertTrue(all(f["citations"] for f in merged))

    def test_no_per_resource_rules_in_agent(self):
        report = run_report(azqr=False, wara=False)
        self.assertFalse([f for f in report["findings"] if f["area"] in ("compute", "data", "backup-dr", "identity-secrets")])
        self.assertEqual({f["id"] for f in report["findings"] if f["area"] == "gap"}, {"GAP-AZQR", "GAP-WARA"})


class ReasoningTests(unittest.TestCase):
    def test_journey_and_peering_findings(self):
        report = run_report()
        ids = {f["id"] for f in report["findings"]}
        self.assertTrue({"PATH-001", "PATH-006"} <= ids)
        peer = [f for f in report["findings"] if "Disconnected" in f["title"]]
        self.assertEqual(peer[0]["area"], "failure-path")

    def test_plan_parsing_and_verification(self):
        self.assertEqual(len(PLAN), 8)
        self.assertEqual(PLAN[0]["tier"], 1)
        report = run_report()
        plan_f = [f for f in report["findings"] if f["area"] == "dr-plan"]
        self.assertTrue(plan_f)
        self.assertTrue(report["drillCandidates"]["unverifiablePlanRows"])

    def test_sql_keyword_does_not_match_other_databases(self):
        rows = [{"service": "PostgreSQL replica", "tier": 2, "standby": "x"}]
        findings, _ = plan_run(fixture(), rows)
        self.assertFalse([f for f in findings if "SQL `orders`" in f.title])

    def test_prioritized_and_tier_targets(self):
        report = run_report()
        pr = [f["priority"] for f in report["findings"]]
        self.assertEqual(pr, sorted(pr, reverse=True))
        self.assertIn("rto", report["findings"][0]["targets"])

    def test_tier_mapping(self):
        mk = lambda n, t: Resource.from_dict({"id": n, "name": n, "type": t})
        self.assertEqual(tier_of(mk("c", "Microsoft.DocumentDB/databaseAccounts")), 1)
        self.assertEqual(tier_of(mk("pg", "Microsoft.DBforPostgreSQL/flexibleServers")), 2)
        self.assertEqual(tier_of(mk("f", "Microsoft.CognitiveServices/accounts")), 3)

class GraphTests(unittest.TestCase):
    def test_blast_radius_and_spof(self):
        g = Graph(fixture())
        radius = g.blast_radius("demo-sql")
        self.assertIn("demo-aks", radius)
        self.assertIn("demo-sql-pe", radius)
        self.assertNotIn("demo-sql", radius)
        self.assertTrue(any(s["resource"] == "demo-sql" for s in g.single_points_of_failure(tier_of)))

    def test_zone_scope(self):
        z = Graph(fixture()).zone_scope("1")
        self.assertEqual(z["pinned"], ["demo-hub-fw"])


class NarratorTests(unittest.TestCase):
    def test_azure_openai_uses_bearer_token_no_key_and_merges(self):
        seen = {}

        def transport(url, headers, body):
            seen.update(url=url, headers=headers)
            ids = json.loads(body["messages"][1]["content"])["findings"]
            return {"choices": [{"message": {"content": json.dumps(
                {"narratives": {ids[0]["id"]: "model text", "bogus": "ignored"}})}}]}

        n = AzureOpenAINarrator("https://example.openai.azure.com/", "dep", token_provider=lambda: "tok", transport=transport)
        findings = [f for f in run_report()["findings"] if f["area"] == "data"]
        out = n.narrate("data", findings)
        self.assertEqual(list(out.values()), ["model text"])
        self.assertEqual(seen["headers"]["Authorization"], "Bearer tok")
        self.assertNotIn("api-key", {k.lower() for k in seen["headers"]})
        self.assertIn("/openai/deployments/dep/chat/completions", seen["url"])

    def test_model_failure_falls_back_offline(self):
        def boom(*a):
            raise RuntimeError("down")

        n = AzureOpenAINarrator("https://x", "d", token_provider=lambda: "t", transport=boom)
        findings = run_report()["findings"]
        self.assertEqual(set(n.narrate("data", findings)), {f["id"] for f in findings})


class ReportTests(unittest.TestCase):
    def test_redact_masks_guids(self):
        guid = "-".join(["a" * 8, "b" * 4, "c" * 4, "d" * 4, "e" * 12])
        self.assertEqual(redact(f"/subscriptions/{guid}/x"), "/subscriptions/<GUID>/x")

    def test_cli_writes_reports(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(main(["--offline", "--out", d]), 0)
            data = json.loads((Path(d) / "assessment.json").read_text())
            self.assertEqual(data["mode"], "offline")
            md = (Path(d) / "assessment.md").read_text()
            self.assertIn("Prioritized findings", md)
            self.assertIn("Read-only assessment", md)


if __name__ == "__main__":
    unittest.main()
