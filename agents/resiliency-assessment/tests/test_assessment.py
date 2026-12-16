import json
import tempfile
import unittest
from pathlib import Path

from resiliency_assessment.analyzers import ANALYZERS, tier_of
from resiliency_assessment.cli import DEFAULT_FIXTURE, main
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


class AnalysisTests(unittest.TestCase):
    def setUp(self):
        self.report = assess(fixture(), OfflineNarrator())

    def test_expected_findings(self):
        t = titles(self.report)
        for expected in ("No SQL failover group", "Cosmos DB has a single region",
                         "PostgreSQL is Burstable so cross-region replicas are unavailable",
                         "AKS node pools are not spread across zones", "Front Door has no second-region origin",
                         "No resources exist in the secondary region", "No alert rules",
                         "VNet peering to-spoke is Disconnected", "Key Vault lacks purge protection"):
            self.assertIn(expected, t)

    def test_zone_and_region_scopes_both_present(self):
        self.assertGreater(self.report["summary"]["by_scope"]["zone"], 0)
        self.assertGreater(self.report["summary"]["by_scope"]["region"], 0)

    def test_prioritized_and_tier_targets(self):
        pr = [f["priority"] for f in self.report["findings"]]
        self.assertEqual(pr, sorted(pr, reverse=True))
        top = self.report["findings"][0]
        self.assertEqual(top["tier"], 1)
        self.assertIn("rto", top["targets"])

    def test_every_area_runs(self):
        areas = {cls.area for cls in ANALYZERS}
        self.assertEqual(areas, {"compute", "data", "network-edge", "identity-secrets", "backup-dr", "observability"})
        self.assertTrue(areas <= set(self.report["summary"]["by_area"]) | {"observability"})

    def test_healthy_secondary_removes_gap(self):
        inv = fixture()
        inv.resources.append(Resource.from_dict({"id": "/x/s", "name": "dr-sql", "type": "Microsoft.Sql/servers",
                                                 "location": "norwayeast"}))
        self.assertTrue(inv.has_secondary)
        t = titles(assess(inv, OfflineNarrator()))
        self.assertNotIn("No resources exist in the secondary region", t)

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
        findings = [f for f in assess(fixture(), OfflineNarrator())["findings"] if f["area"] == "data"]
        out = n.narrate("data", findings)
        self.assertEqual(list(out.values()), ["model text"])
        self.assertEqual(seen["headers"]["Authorization"], "Bearer tok")
        self.assertNotIn("api-key", {k.lower() for k in seen["headers"]})
        self.assertIn("/openai/deployments/dep/chat/completions", seen["url"])

    def test_model_failure_falls_back_offline(self):
        def boom(*a):
            raise RuntimeError("down")

        n = AzureOpenAINarrator("https://x", "d", token_provider=lambda: "t", transport=boom)
        findings = assess(fixture(), OfflineNarrator())["findings"]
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
