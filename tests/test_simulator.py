import asyncio
import json
import tempfile
import unittest
from pathlib import Path

from simulator.appinsights import parse_connection_string, to_envelope
from simulator.config import RunConfig, UserCredential, load_credentials, parse_outage, validate_base_url
from simulator.events import make_event, read_events
from simulator.metrics import find_incidents, order_integrity, percentile, summarize
from simulator.runner import Simulator, recover_pending, set_phase, PhaseSource


def ev(epoch, action, status="ok", user="user1", phase="baseline", **kw):
    return make_event("r", phase, user, action, status, latency_ms=kw.pop("latency_ms", 10), now=epoch, **kw)


def checkout(epoch, key, oid, user="user1", **kw):
    return [ev(epoch - 0.1, "checkout_intent", "info", user=user, checkout_key=key, items=[{"id": "p", "quantity": 1}], **kw),
            ev(epoch, "checkout", order_id=oid, checkout_key=key, order_status="paid", user=user)]


def reconcile(epoch, orders, user="user1"):
    return ev(epoch, "reconcile", "info", user=user, complete=True, server_orders=orders)


class MetricTests(unittest.TestCase):
    def test_percentile_nearest_rank(self):
        values = list(range(1, 101))
        self.assertEqual([percentile(values, p) for p in (50, 95, 99)], [50, 95, 99])
        self.assertIsNone(percentile([], 50))

    def test_availability_excludes_degraded_and_info(self):
        events = [ev(1, "browse"), ev(2, "browse", "fail", error_class="timeout"),
                  ev(3, "support", "degraded"), ev(4, "reconcile", "info")]
        overall = summarize(events)["overall"]
        self.assertEqual((overall["actions"], overall["availability_pct"], overall["degraded"]), (2, 50.0, 1))

    def test_incident_time_to_recover(self):
        events = [ev(0, "browse"), ev(10, "browse", "fail"), ev(11, "browse", "fail"), ev(12, "browse", "fail"),
                  ev(20, "browse"), ev(21, "browse"), ev(22, "browse")]
        (incident,) = find_incidents(events)
        self.assertEqual(incident["time_to_recover_s"], 10)
        self.assertEqual(incident["failures"], 3)

    def test_blip_and_flap_are_not_separate_incidents(self):
        events = [ev(1, "b", "fail"), ev(2, "b"), ev(3, "b"), ev(4, "b"), ev(5, "b", "fail"), ev(6, "b", "fail"),
                  ev(7, "b"), ev(8, "b", "fail"), ev(9, "b"), ev(10, "b"), ev(11, "b")]
        incidents = find_incidents(events)
        self.assertEqual(len(incidents), 1)
        self.assertEqual(incidents[0]["failures"], 3)

    def test_unrecovered_incident(self):
        events = [ev(i, "b", "fail") for i in range(5)]
        self.assertFalse(find_incidents(events)[0]["recovered"])

    def test_phase_first_failure_to_success(self):
        events = [ev(1, "b", phase="during-drill"), ev(5, "b", "fail", phase="during-drill"),
                  ev(9, "b", phase="during-drill")]
        self.assertEqual(summarize(events)["by_phase"]["during-drill"]["time_to_first_success_s"], 4)


class OrderIntegrityTests(unittest.TestCase):
    def test_lost_order_detected_from_readback(self):
        events = checkout(10, "k1", "ORD-1") + checkout(11, "k2", "ORD-2")
        events.append(reconcile(20, [{"id": "ORD-1", "idem_key": "k1", "status": "fulfilled", "created": 10}]))
        result = order_integrity(events)
        self.assertEqual([x["order_id"] for x in result["details"]["lost"]], ["ORD-2"])
        self.assertEqual((result["orders_placed"], result["orders_acknowledged"], result["orders_confirmed_fulfilled"]), (2, 2, 1))

    def test_duplicate_orders_for_one_key(self):
        events = checkout(10, "k1", "ORD-1")
        events.append(reconcile(20, [{"id": "ORD-1", "idem_key": "k1", "status": "paid", "created": 10},
                                     {"id": "ORD-9", "idem_key": "k1", "status": "paid", "created": 15}]))
        result = order_integrity(events)
        self.assertEqual(result["duplicate_orders"], 1)
        self.assertEqual(result["details"]["duplicates"][0]["order_ids"], ["ORD-1", "ORD-9"])

    def test_uncertain_checkout_resolved_late_or_unresolved(self):
        events = [ev(1, "checkout_intent", "info", checkout_key="a", items=[{"id": "p", "quantity": 1}]),
                  ev(2, "checkout", "fail", checkout_key="a", error_class="timeout"),
                  ev(3, "checkout_intent", "info", checkout_key="b", items=[{"id": "p", "quantity": 1}]),
                  ev(4, "checkout", "fail", checkout_key="b", error_class="timeout"),
                  reconcile(30, [{"id": "ORD-A", "idem_key": "a", "status": "paid", "created": 2}])]
        result = order_integrity(events)
        self.assertEqual(result["orders_resolved_late"], 1)
        self.assertEqual(result["orders_unresolved_after_retry"], 1)
        self.assertEqual(result["orders_lost"], 0)

    def test_no_readback_means_no_loss_claims(self):
        result = order_integrity(checkout(10, "k1", "ORD-1"))
        self.assertFalse(result["reconciliation_complete"])
        self.assertEqual(result["orders_lost"], 0)

    def test_expected_decline_not_counted_as_placed(self):
        events = [ev(1, "checkout_intent", "info", checkout_key="d", items=[{"id": "p", "quantity": 1}], decline=True),
                  ev(2, "checkout", checkout_key="d", order_id="ORD-D", order_status="payment_declined")]
        result = order_integrity(events + [reconcile(9, [{"id": "ORD-D", "idem_key": "d", "status": "payment_declined", "created": 2}])])
        self.assertEqual((result["orders_placed"], result["orders_lost"], result["orders_declined_expected"]), (0, 0, 1))

    def test_unattributed_server_orders(self):
        events = checkout(10, "k1", "ORD-1") + [ev(11, "browse"), reconcile(20, [
            {"id": "ORD-1", "idem_key": "k1", "status": "paid", "created": 10},
            {"id": "ORD-X", "idem_key": "other", "status": "paid", "created": 12}])]
        self.assertEqual(order_integrity(events)["unattributed_server_orders"], 1)

    def test_pending_recovery_for_resume(self):
        events = checkout(1, "done", "ORD-1") + [
            ev(5, "checkout_intent", "info", checkout_key="open", items=[{"id": "p", "quantity": 2}], decline=False)]
        self.assertEqual(recover_pending(events), {"user1": {"open": ([{"id": "p", "quantity": 2}], False)}})


class ConfigTests(unittest.TestCase):
    def test_base_url_rules(self):
        self.assertEqual(validate_base_url("https://x.azurefd.net/"), "https://x.azurefd.net")
        for bad in ("http://example.com", "https://u:p@x.net", "ftp://x"):
            with self.assertRaises(ValueError):
                validate_base_url(bad)

    def test_outage_parse(self):
        self.assertEqual(parse_outage("5-9.5"), (5.0, 9.5))
        with self.assertRaises(ValueError):
            parse_outage("9-5")

    def test_credentials_from_env_and_never_in_repr(self):
        env = {"SIM_USER_1_NAME": "a@example.test", "SIM_USER_1_PASSWORD": "s3cret", "SIM_USER_2_STORAGE_STATE": "s.json"}
        users = load_credentials(3, env)
        self.assertEqual([u.username for u in users], ["a@example.test", ""])
        self.assertNotIn("s3cret", repr(users[0]))

    def test_auth_auto_resolution(self):
        self.assertEqual(RunConfig(base_url="http://127.0.0.1:4173").resolved_auth(), "none")
        self.assertEqual(RunConfig(base_url="https://x.azurefd.net").resolved_auth(), "app")

    def test_phase_file_overrides_default(self):
        with tempfile.TemporaryDirectory() as d:
            source = PhaseSource(d, "baseline")
            self.assertEqual(source.current(), "baseline")
            set_phase(d, "during-drill")
            self.assertEqual(source.current(), "during-drill")
            with self.assertRaises(ValueError):
                set_phase(d, "bogus")


class AppInsightsTests(unittest.TestCase):
    def test_connection_string_and_envelope(self):
        self.assertIsNone(parse_connection_string("InstrumentationKey=k;IngestionEndpoint=http://insecure"))
        key, url = parse_connection_string("InstrumentationKey=abc;IngestionEndpoint=https://x.in.applicationinsights.azure.com/")
        self.assertEqual(url, "https://x.in.applicationinsights.azure.com/v2/track")
        envelope = to_envelope(ev(1, "browse", http_status=200), key)
        self.assertEqual(envelope["data"]["baseData"]["name"], "sim.browse")
        self.assertEqual(envelope["data"]["baseData"]["measurements"], {"latency_ms": 10.0})


class MockRunTests(unittest.TestCase):
    def run_mock(self, directory, **kw):
        config = RunConfig(out_dir=Path(directory), run_id="t", users=2, duration_s=kw.pop("duration", 6), ramp_s=0.2,
                           think_s=0.05, mock=True, seed=5, **kw)
        asyncio.run(Simulator(config).run())
        return read_events(config.run_dir / "events.jsonl"), config

    def test_clean_run_has_no_loss_and_stamps_phase(self):
        with tempfile.TemporaryDirectory() as d:
            events, _ = self.run_mock(d, phase="post-failback")
            self.assertTrue({e["phase"] for e in events} == {"post-failback"})
            orders = summarize(events)["orders"]
            self.assertGreater(orders["orders_placed"], 0)
            self.assertEqual((orders["orders_lost"], orders["duplicate_orders"], orders["orders_unresolved_after_retry"]), (0, 0, 0))

    def test_outage_creates_incident_and_loss_is_detected(self):
        with tempfile.TemporaryDirectory() as d:
            events, _ = self.run_mock(d, duration=9, mock_outage=(2, 5), mock_lose=2)
            summary = summarize(events)
            self.assertTrue(summary["incidents"])
            self.assertEqual(summary["orders"]["orders_lost"], 2)
            self.assertEqual(summary["orders"]["duplicate_orders"], 0)

    def test_existing_run_requires_resume_and_resume_appends(self):
        with tempfile.TemporaryDirectory() as d:
            _, config = self.run_mock(d, duration=2)
            before = len(read_events(config.run_dir / "events.jsonl"))
            with self.assertRaises(SystemExit):
                asyncio.run(Simulator(config).run())
            config.resume = True
            asyncio.run(Simulator(config).run())
            self.assertGreater(len(read_events(config.run_dir / "events.jsonl")), before)
            self.assertEqual(len(json.loads((config.run_dir / "run.json").read_text())["segments"]), 2)


if __name__ == "__main__":
    unittest.main()


class ContainerPlanTests(unittest.TestCase):
    ENV = {"SIM_BASE_URL": "https://example.test", "SIM_RUN_ID": "drill", "SIM_DURATION": "1000", "SIM_OUT": ""}

    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = dict(self.ENV, SIM_OUT=self.tmp.name)

    def test_fresh_run_uses_full_duration_without_resume(self):
        from simulator.container import plan
        argv, _ = plan(self.env, now=100)
        self.assertEqual(argv[argv.index("--duration") + 1], "1000")
        self.assertNotIn("--resume", argv)
        self.assertIn("--phase", argv)

    def test_restart_resumes_with_remaining_time(self):
        from pathlib import Path
        from simulator.container import plan
        run = Path(self.tmp.name) / "drill"
        run.mkdir()
        (run / "deadline.txt").write_text("1100")
        (run / "run.json").write_text("{}")
        (run / "phase.txt").write_text("during-drill")
        argv, _ = plan(self.env, now=400)
        self.assertEqual(argv[argv.index("--duration") + 1], "700")
        self.assertIn("--resume", argv)
        self.assertNotIn("--phase", argv)

    def test_finished_window_and_bad_config(self):
        from pathlib import Path
        from simulator.container import ConfigError, plan
        run = Path(self.tmp.name) / "drill"
        run.mkdir()
        (run / "deadline.txt").write_text("200")
        self.assertIsNone(plan(self.env, now=300)[0])
        with self.assertRaises(ConfigError):
            plan({"SIM_RUN_ID": "x"}, now=0)
