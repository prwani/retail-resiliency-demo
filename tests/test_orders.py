import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from retail.database import Store
from retail.storage import Problem


class OrderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "orders.db"
        self.store = Store(self.path)
        self.customer = "a" * 32

    def tearDown(self):
        self.store.engine.dispose()
        self.temp.cleanup()

    def reserve(self, key="checkout-001", **kw):
        return self.store.reserve(self.customer, key, [{"id": "headphones", "quantity": 1}], **kw)

    def test_idempotent_reservation_after_restart(self):
        first = self.reserve()
        second = Store(self.path).reserve(self.customer, "checkout-001", [{"id": "headphones", "quantity": 1}])
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(next(p["stock"] for p in self.store.products() if p["id"] == "headphones"), 23)

    def test_key_cannot_change_cart_or_payment_choice(self):
        self.reserve()
        with self.assertRaises(Problem) as ctx:
            self.reserve(decline=True)
        self.assertEqual(ctx.exception.status, 409)

    def test_concurrent_stock_cannot_oversell(self):
        def reserve(index):
            try:
                self.store.reserve(str(index), f"checkout-{index}", [{"id": "lamp", "quantity": 5}])
                return True
            except Problem as error:
                self.assertEqual(error.code, "out_of_stock")
                return False
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(reserve, range(8)))
        self.assertEqual(sum(results), 2)
        self.assertEqual(next(p["stock"] for p in self.store.products() if p["id"] == "lamp"), 2)

    def test_partial_reservation_rolls_back(self):
        with self.assertRaises(Problem):
            self.store.reserve(self.customer, "checkout-002",
                               [{"id": "headphones", "quantity": 2}, {"id": "missing", "quantity": 1}])
        self.assertEqual(next(p["stock"] for p in self.store.products() if p["id"] == "headphones"), 24)

    def test_declined_payment_releases_stock_once(self):
        order = self.reserve(decline=True)
        self.store.finalize(order["id"], "declined", "receipt")
        self.store.finalize(order["id"], "declined", "receipt")
        self.assertEqual(next(p["stock"] for p in self.store.products() if p["id"] == "headphones"), 24)
        self.assertIsNone(self.store.claim())

    def test_invalid_payment_never_marks_paid(self):
        order = self.reserve()
        with self.assertRaises(Problem):
            self.store.finalize(order["id"], "unknown", "receipt")
        self.assertEqual(self.store.order(order["id"], self.customer)["status"], "payment_pending")

    def test_payment_commit_and_outbox_survive_restart(self):
        order = self.reserve()
        self.store.finalize(order["id"], "approved", "MOCK-receipt")
        reopened = Store(self.path)
        delivery = reopened.claim()
        self.assertEqual(delivery["order_id"], order["id"])
        self.assertEqual(reopened.order(order["id"], self.customer)["status"], "paid")

    def test_duplicate_delivery_and_lost_ack_have_one_business_effect(self):
        order = self.reserve()
        self.store.finalize(order["id"], "approved", "receipt")
        first = self.store.claim(lease_seconds=-1)
        second = self.store.claim()
        self.assertEqual(first["event_id"], second["event_id"])
        with self.assertRaises(Problem):
            self.store.published(first)
        self.store.fulfill(second)
        self.store.fulfill(second)
        self.store.published(second)
        self.assertEqual(self.store.metrics()["notifications"], 1)
        self.assertEqual(self.store.order(order["id"], self.customer)["status"], "fulfilled")

    def test_broker_is_durable_and_ack_is_lease_bound(self):
        delivery = {"event_id": "event-001", "order_id": "order-001"}
        self.store.enqueue(delivery)
        self.store.enqueue(delivery)
        old = self.store.receive(lease_seconds=-1)
        new = Store(self.path).receive()
        self.assertEqual(new["event_id"], old["event_id"])
        with self.assertRaises(Problem):
            self.store.complete(old)
        self.store.complete(new)
        self.assertIsNone(self.store.receive())

    def test_cannot_read_other_customer_order(self):
        order = self.reserve()
        with self.assertRaises(Problem) as ctx:
            self.store.order(order["id"], "other")
        self.assertEqual(ctx.exception.status, 404)

    def test_mock_payment_retries_return_original_receipt(self):
        first = self.store.payment("order1", 100, False, "original")
        second = self.store.payment("order1", 100, False, "rotated")
        self.assertEqual(first, second)
        with self.assertRaises(Problem):
            self.store.payment("order1", 100, True, "original")

    def test_cart_ttl_expiry_does_not_remove_order(self):
        order = self.reserve()
        self.store.cache_put(self.customer, [{"id": "headphones", "quantity": 1}], ttl=-1)
        self.assertEqual(self.store.cache_get(self.customer), [])
        self.assertEqual(self.store.order(order["id"], self.customer)["id"], order["id"])

    def test_server_retry_preserves_original_payment_intent(self):
        order = self.reserve(decline=True)
        request = Store(self.path).retry_request(order["id"], self.customer)
        self.assertTrue(request["decline"])
        self.assertEqual(self.store.reserve(self.customer, request["key"], request["items"],
                                          request["decline"])["id"], order["id"])
        with self.assertRaises(Problem):
            self.store.retry_request(order["id"], "someone-else")

    def test_conversation_registry_survives_cache_loss_and_requires_matching_delete(self):
        self.store.support_state(self.customer, {"conversation": "conv-demo"})
        reopened = Store(self.path)
        self.assertEqual(reopened.support_state(self.customer)["conversation"], "conv-demo")
        with self.assertRaises(Problem):
            reopened.support_state(self.customer, {"conversation": "different", "delete": True})
        reopened.support_state(self.customer, {"conversation": "conv-demo", "delete": True})
        self.assertIsNone(self.store.support_state(self.customer))

    def test_fault_automatically_expires(self):
        self.store.set_runtime("fault", {"name": "cache", "until": time.time() - 1})
        self.assertFalse(self.store.fault("cache"))


if __name__ == "__main__":
    unittest.main()
