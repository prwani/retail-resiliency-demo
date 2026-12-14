import json
import os
import sys
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import components as C  # noqa: E402
import hub as HUB  # noqa: E402
import server  # noqa: E402
from azure_client import LookupFailure  # noqa: E402


class FakeReader:
    """Serves canned ARM JSON; paths not in `data` fail like a 404."""
    def __init__(self, data, fail_all=False):
        self.data, self.fail_all, self.calls = data, fail_all, []

    def _token(self, sub, refresh=False):
        return "x"

    def get(self, sub, path):
        self.calls.append(path)
        if self.fail_all:
            raise LookupFailure("forbidden (needs Reader)")
        for key, val in self.data.items():
            if key in path:
                return val
        raise LookupFailure("resource not found")


def by_id(doc):
    return {c["id"]: c for c in doc["components"]}


class EvaluatorTests(unittest.TestCase):
    def test_servicebus_zone_redundant_and_replica(self):
        card = C.ev_servicebus({"main": {"location": "swedencentral", "sku": {"name": "Premium"},
            "properties": {"status": "Active", "zoneRedundant": True, "publicNetworkAccess": "Disabled",
                           "geoDataReplication": {"locations": [{"locationName": "swedencentral"},
                                                                {"locationName": "norwayeast"}]}}}})
        self.assertEqual(card["state"], "healthy")
        texts = [b["text"] for b in card["badges"]]
        self.assertIn("Zone-redundant", texts)
        self.assertIn("Replica: norwayeast", texts)

    def test_servicebus_no_zone_is_degraded(self):
        card = C.ev_servicebus({"main": {"location": "swedencentral", "sku": {"name": "Standard"},
            "properties": {"status": "Active", "zoneRedundant": False, "publicNetworkAccess": "Enabled"}}})
        self.assertEqual(card["state"], "degraded")

    def test_stopped_web_is_unavailable(self):
        card = C.ev_web({"main": {"properties": {"state": "Stopped", "publicNetworkAccess": "Disabled"}}})
        self.assertEqual(card["state"], "unavailable")

    def test_lookup_failure_is_unknown(self):
        card = C.ev_aks({"main": LookupFailure("forbidden (needs Reader)")})
        self.assertEqual(card["state"], "unknown")
        self.assertIn("forbidden", card["badges"][0]["text"])

    def test_sql_geo_replica_via_failover_group(self):
        r = {"server": {"location": "swedencentral", "properties": {"state": "Ready", "publicNetworkAccess": "Disabled"}},
             "db": {"sku": {"name": "S0", "capacity": 10},
                    "properties": {"status": "Online", "zoneRedundant": False}},
             "links": {"value": []},
             "failover": {"value": [{"properties": {"partnerServers": [{"location": "North Europe"}]}}]}}
        card = C.ev_sql(r)
        self.assertIn("Replica: northeurope", [b["text"] for b in card["badges"]])

    def test_sql_secondary_lookup_failure_is_marked(self):
        r = {"server": {"location": "swedencentral", "properties": {"state": "Ready", "publicNetworkAccess": "Disabled"}},
             "db": {"properties": {"status": "Online", "zoneRedundant": True}},
             "links": LookupFailure("x"), "failover": LookupFailure("x")}
        self.assertTrue(any("lookup failed" in b["text"] for b in C.ev_sql(r)["badges"]))

    def test_mysql_card(self):
        card = C.ev_mysql({"main": {"location": "Sweden Central", "sku": {"name": "B1ms"},
                                    "properties": {"state": "Ready", "highAvailability": {"mode": "Disabled"},
                                                   "network": {"publicNetworkAccess": "Disabled"}}},
                           "replicas": {"value": []}})
        self.assertEqual(card["state"], "degraded")
        self.assertTrue(any("Public access disabled" in b["text"] for b in card["badges"]))

    def test_optional_vm_missing_and_stopped_are_off(self):
        self.assertEqual(C.ev_vm({"main": LookupFailure("resource not found")})["state"], "off")
        stopped = {"properties": {"instanceView": {"statuses": [{"code": "PowerState/deallocated"}]}}}
        self.assertEqual(C.ev_vm({"main": stopped})["state"], "off")
        self.assertEqual(C.ev_vm({"main": LookupFailure("forbidden (needs Reader)")})["state"], "unknown")

    def test_foundry_flags_missing_private_endpoint(self):
        acct = {"sku": {"name": "S0"}, "properties": {"provisioningState": "Succeeded", "publicNetworkAccess": "Disabled"}}
        card = C.ev_foundry({"main": acct, "nsg": {}})
        self.assertTrue(any(b["text"] == "No private endpoint" for b in card["badges"]))
        self.assertEqual(C.ev_foundry_project({"main": {"value": []}})["state"], "off")

    def test_history_disabled_is_off_not_failed(self):
        card = C.ev_history({"main": {"properties": {"state": "Disabled"}}})
        self.assertEqual(card["state"], "off")

    def test_storage_redundancy(self):
        card = C.ev_storage({"main": {"sku": {"name": "Standard_GZRS"},
            "properties": {"provisioningState": "Succeeded", "publicNetworkAccess": "Disabled",
                           "statusOfPrimary": "available"}}})
        self.assertEqual(card["state"], "healthy")
        self.assertIn("Geo-replicated (secondary region)", [b["text"] for b in card["badges"]])

    def test_aca_internal_environment(self):
        r = {"main": {"properties": {"runningStatus": "Running", "template": {"scale": {"minReplicas": 1, "maxReplicas": 2}},
                                     "configuration": {"ingress": {"external": True}}}},
             "env": {"properties": {"zoneRedundant": True, "vnetConfiguration": {"internal": True}}}}
        texts = [b["text"] for b in C.ev_aca(r)["badges"]]
        self.assertIn("Internal ingress", texts)


class CollectTests(unittest.TestCase):
    dep = {"id": "t", "label": "T", "subscription": "s", "resourceGroup": "rg", "prefix": "pfx", "region": "swedencentral"}

    def test_all_lookups_fail_gives_unknown_cards(self):
        doc = server.collect(FakeReader({}, fail_all=True), self.dep)
        cards = by_id(doc)
        self.assertEqual(cards["aks"]["state"], "unknown")
        self.assertEqual(cards["users"]["state"], "healthy")
        self.assertEqual(len(doc["components"]), len(C.COMPONENTS))

    def test_only_get_requests_and_prefix_substitution(self):
        reader = FakeReader({})
        server.collect(reader, self.dep)
        self.assertTrue(any("/resourceGroups/rg/providers/Microsoft.ContainerService/managedClusters/pfx-aks" in p
                            for p in reader.calls))
        self.assertFalse(hasattr(reader, "post"))


class ServingTests(unittest.TestCase):
    DEP = {"id": "t", "label": "T", "subscription": "s", "resourceGroup": "rg", "region": "swedencentral", "prefix": "p"}

    def test_live_without_dr_defaults_to_primary(self):
        doc = server.collect(FakeReader({}), self.DEP)
        self.assertFalse(doc["dr"]["deployed"])
        self.assertEqual(doc["serving"]["overall"], "primary")
        self.assertIsNone(doc["serving"]["banner"])
        self.assertTrue(all(c["serving"]["region"] in ("primary", "none") for c in doc["components"] if "serving" in c))

    def test_mock_ready_has_dr_counterparts_primary_serving(self):
        doc = server.mock_doc("dr-ready", self.DEP)
        self.assertTrue(doc["dr"]["deployed"])
        self.assertEqual(doc["serving"]["tiers"], {"1": "primary", "2": "primary", "3": "primary"})
        sql = next(c for c in doc["components"] if c["id"] == "sql")
        self.assertEqual(sql["tier"]["n"], 1)
        self.assertTrue(sql["dr"]["deployed"])

    def test_mock_failover_flips_tier1_only_and_shows_banner(self):
        doc = server.mock_doc("failover", self.DEP)
        self.assertEqual(doc["serving"]["tiers"]["1"], "dr")
        self.assertEqual(doc["serving"]["tiers"]["2"], "primary")
        self.assertIn("Tier 1", doc["serving"]["banner"])
        self.assertEqual(next(c for c in doc["components"] if c["id"] == "sql")["serving"]["region"], "dr")

    def test_mock_no_dr_collapses(self):
        self.assertFalse(server.mock_doc("no-dr", self.DEP)["dr"]["deployed"])

    def test_sql_secondary_and_frontdoor_priority_mean_dr_serves(self):
        import dr
        ctx = {"rg": LookupFailure("resource not found"), "asr": LookupFailure("resource not found"), "resources": [],
               "planned_region": "norwayeast", "details": {}}
        fg = {"value": [{"properties": {"replicationRole": "Secondary", "replicationState": "CATCH_UP",
                                        "partnerServers": [{"location": "Norway East"}]}}]}
        v = dr.dr_view("sql", {"failover": fg}, ctx)
        self.assertIs(v["serving"], True)
        self.assertEqual(dr.serving_of({"state": "healthy"}, v)["region"], "dr")
        o = {"value": [{"name": "web", "properties": {"enabledState": "Enabled", "priority": 1}},
                       {"name": "web-dr", "properties": {"enabledState": "Enabled", "priority": 2}}]}
        self.assertIs(dr.dr_view("frontdoor", {"origins": o}, ctx)["serving"], False)
        o["value"][0]["properties"]["enabledState"] = "Disabled"
        self.assertIs(dr.dr_view("frontdoor", {"origins": o}, ctx)["serving"], True)

class HubTests(unittest.TestCase):
    DEP = {"id": "b", "label": "B", "subscription": "ws", "resourceGroup": "wrg", "prefix": "wp", "region": "swedencentral",
           "hub": {"subscription": "hs", "resourceGroup": "hrg", "prefix": "hp", "region": "swedencentral"}}

    def test_no_hub_config_means_no_hub_section(self):
        self.assertIsNone(server.collect(FakeReader({}), CollectTests.dep)["hub"])

    def test_missing_hub_rg_is_not_deployed_without_errors(self):
        doc = server.collect(FakeReader({}), self.DEP)["hub"]
        self.assertFalse(doc["deployed"])
        self.assertEqual(doc["state"], "off")
        self.assertEqual(len(doc["components"]), len(HUB.HUB_COMPONENTS))
        self.assertTrue(all(c["status"] == "Not deployed" for c in doc["components"]))

    def test_hub_lookup_failure_is_unknown_not_not_deployed(self):
        doc = server.collect(FakeReader({}, fail_all=True), self.DEP)["hub"]
        self.assertTrue(doc["lookupFailed"])
        self.assertEqual(doc["state"], "unknown")

    def test_deployed_hub_reads_hub_subscription_and_workload_sentinel(self):
        ready = {"properties": {"provisioningState": "Succeeded"}}
        reader = FakeReader({"hrg?": {"name": "hrg"}, "azureFirewalls/hp-hub-fw": {**ready, "zones": ["1", "2"],
                              "properties": {"provisioningState": "Succeeded", "sku": {"tier": "Premium"},
                                             "firewallPolicy": {"id": "x"}}},
                             "virtualNetworks/hp-hub-vnet/virtualNetworkPeerings/to-spoke":
                                 {"properties": {"peeringState": "Disconnected"}},
                             "virtualNetworks/hp-hub-vnet": {**ready, "properties": {"provisioningState": "Succeeded",
                                                              "addressSpace": {"addressPrefixes": ["10.0.0.0/22"]}}},
                             "onboardingStates/default": {"name": "default"}})
        doc = server.collect(reader, self.DEP)["hub"]
        cards = {c["id"]: c for c in doc["components"]}
        self.assertTrue(doc["deployed"])
        self.assertEqual(cards["hfw"]["state"], "healthy")
        self.assertEqual(cards["hvnet"]["state"], "degraded")  # peering not Connected
        self.assertEqual(cards["hsentinel"]["status"], "Onboarded")
        self.assertTrue(any("/subscriptions/ws/resourceGroups/wrg/" in p and "onboardingStates" in p for p in reader.calls))
        self.assertTrue(any("/subscriptions/hs/resourceGroups/hrg/" in p and "azureFirewalls/hp-hub-fw" in p
                            for p in reader.calls))

    def test_ddos_unprotected_ip_is_flagged(self):
        card = HUB.ev_ddos({"fwpip": {"properties": {}}, "bastionpip": {"properties": {"ddosSettings": {"protectionMode": "Enabled"}}},
                            "vnet": {"properties": {}}})
        self.assertEqual(card["state"], "degraded")

    def test_mock_hub_fixtures(self):
        dep = ServingTests.DEP
        self.assertTrue(server.mock_doc("dr-ready", dep)["hub"]["deployed"])
        self.assertEqual(server.mock_doc("failover", dep)["hub"]["state"], "degraded")
        self.assertFalse(server.mock_doc("no-dr", dep)["hub"]["deployed"])


class RenderSmokeTests(unittest.TestCase):
    """Regression: the page went blank because app.js threw at load (const used before definition)."""

    def test_app_renders_for_each_scenario(self):
        import shutil, subprocess, tempfile
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        here = os.path.dirname(os.path.abspath(__file__))
        dep = ServingTests.DEP
        docs = [server.mock_doc(s, dep) for s in ("failover", "dr-ready", "no-dr")] + [server.collect(FakeReader({}), dep),
                server.collect(FakeReader({}), HubTests.DEP)]
        for doc in docs:
            with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
                json.dump(doc, tf)
            try:
                p = subprocess.run([node, os.path.join(here, "render_smoke.js"),
                                    os.path.join(here, "..", "static", "app.js"), tf.name],
                                   capture_output=True, text=True, timeout=30)
            finally:
                os.unlink(tf.name)
            self.assertEqual(p.returncode, 0, p.stderr + p.stdout)


class IconTests(unittest.TestCase):
    def test_every_icon_referenced_by_ui_is_bundled(self):
        import re
        root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static")
        js = open(os.path.join(root, "app.js"), encoding="utf-8").read()
        block = re.search(r"const ICON_BY_ID = \{(.*?)\};", js, re.S).group(1)
        names = set(re.findall(r':\s*"([a-z]+)"', block))
        self.assertGreaterEqual(len(names), 10)
        for n in names:
            self.assertTrue(os.path.isfile(os.path.join(root, "icons", n + ".svg")), n)


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app = server.App([CollectTests.dep], FakeReader({}, fail_all=True))
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(app))
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def _get(self, path):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}") as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def test_endpoints(self):
        self.assertEqual(self._get("/api/health")[0], 200)
        code, body = self._get("/api/status?deployment=t")
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)["deployment"]["id"], "t")
        self.assertEqual(self._get("/api/status?deployment=nope")[0], 404)
        self.assertEqual(self._get("/")[0], 200)
        self.assertEqual(self._get("/../server.py")[0], 404)

    def test_post_rejected(self):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/api/status", data=b"{}", method="POST")
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(req)
        self.assertEqual(cm.exception.code, 405)


if __name__ == "__main__":
    unittest.main()
