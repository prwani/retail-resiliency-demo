import http.cookiejar
import json
import os
import secrets
import socket
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from retail.service import Handler, Runtime


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.runtimes, cls.servers, cls.threads, ports = {}, [], [], {}
        reservations = []
        for role in ["web", "orders", "payment", "platform", "profile", "history"]:
            sock = socket.socket()
            sock.bind(("127.0.0.1", 0))
            ports[role] = sock.getsockname()[1]
            reservations.append(sock)
        for sock in reservations:
            sock.close()
        cls.key = secrets.token_urlsafe(32)
        for role in ports:
            runtime = Runtime(role, Path(cls.temp.name), ports, cls.key, simulations=True)
            server = ThreadingHTTPServer(("127.0.0.1", ports[role]), Handler)
            server.app = runtime
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            cls.runtimes[role] = runtime
            cls.servers.append(server)
            cls.threads.append(thread)
        cls.base = f"http://127.0.0.1:{ports['web']}"
        cls.ports = ports
        cls.worker = Runtime("worker", Path(cls.temp.name), ports, cls.key, simulations=True)

    @classmethod
    def tearDownClass(cls):
        for server in cls.servers:
            server.shutdown()
            server.server_close()
        for thread in cls.threads:
            thread.join()
        cls.temp.cleanup()

    def setUp(self):
        self.client = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        for runtime in self.runtimes.values():
            runtime.cache.clear()
        self.worker.cache.clear()
        self.runtimes["web"].state.set_runtime("fault", {"name": "none", "until": 0})

    def request(self, path, body=None, headers=None, client=None):
        headers = {"Content-Type": "application/json", **(headers or {})}
        request = urllib.request.Request(self.base + path, headers=headers,
            data=json.dumps(body).encode() if body is not None else None)
        try:
            with (client or self.client).open(request, timeout=15) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as error:
            return error.code, json.load(error)

    def fault(self, name):
        token = self.request("/api/bootstrap")[1]["simulation_token"]
        return self.request("/api/simulation", {"name": name, "seconds": 90},
                            {"X-Simulation-Token": token})

    def checkout(self, **kw):
        body = {"items": [{"id": "bottle", "quantity": 1}], "key": secrets.token_hex(16), **kw}
        return body, self.request("/api/checkout", body)

    def test_business_journey_and_read_only_support(self):
        self.assertEqual(self.request("/api/products")[0], 200)
        self.assertEqual(self.request("/api/cart", {"items": [{"id": "bottle", "quantity": 1}]})[0], 200)
        body, (status, result) = self.checkout()
        self.assertEqual(status, 200)
        self.assertEqual(result["order"]["status"], "paid")
        # Drain the outbox/message loops; receipts make cross-test redelivery safe.
        for _ in range(10):
            self.worker.worker_once()
            current = self.request("/api/orders/" + result["order"]["id"])[1]["order"]
            if current["status"] == "fulfilled":
                break
        self.assertEqual(current["status"], "fulfilled")
        self.assertEqual(len(current["notifications"]), 1)
        support = self.request("/api/support", {"message": current["id"]})
        self.assertEqual(support[0], 200)
        self.assertIn("fulfilled", support[1]["answer"])
        other = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.assertEqual(self.request("/api/orders/" + current["id"], client=other)[0], 404)
        self.assertEqual(self.request("/api/support", {"message": current["id"]}, client=other)[0], 404)

    def test_payment_outage_recovers_same_order_without_second_stock_change(self):
        self.fault("payment")
        body, (status, first) = self.checkout()
        self.assertEqual(status, 200)
        self.assertTrue(first["retryable"])
        self.assertEqual(first["order"]["status"], "payment_pending")
        self.fault("none")
        status, second = self.request("/api/checkout", body)
        self.assertEqual(second["order"]["id"], first["order"]["id"])
        self.assertEqual(second["order"]["status"], "paid")
        self.assertEqual(self.request("/api/orders/" + first["order"]["id"] + "/retry", {})[1]["order"]["id"],
                         first["order"]["id"])

    def test_broker_outage_preserves_paid_order_and_recovers(self):
        self.fault("messaging")
        body, (_, result) = self.checkout()
        self.assertEqual(result["order"]["status"], "paid")
        with self.assertRaises(Exception) as context:
            self.worker.worker_once()
        self.assertIn("messaging", str(context.exception))
        self.fault("none")

    def test_profile_and_history_failures_do_not_block_checkout(self):
        for dependency in ["profile", "history"]:
            self.fault(dependency)
            self.assertEqual(self.request("/api/" + dependency)[0], 503)
            _, (_, result) = self.checkout()
            self.assertEqual(result["order"]["status"], "paid")

    def test_invalid_simulation_and_cross_origin_rejected(self):
        self.assertEqual(self.request("/api/simulation", {"name": "payment"})[0], 403)
        self.assertEqual(self.request("/api/cart", {"items": []}, {"Origin": "https://evil.example"})[0], 403)
        self.assertEqual(self.fault("arbitrary-cloud-command")[0], 400)

    def test_edge_origin_uses_explicit_allowlist_not_origin_host_or_forwarded_headers(self):
        runtime = self.runtimes["web"]
        allowed_host = f"127.0.0.1:{self.ports['web']}"
        with patch.object(runtime, "azure", True), patch.object(
                runtime, "public_origins", {"https://store.example"}), patch.dict(
                os.environ, {"RETAIL_ALLOWED_HOSTS": allowed_host}), patch.object(
                Handler, "web", return_value={"accepted": True}):
            self.assertEqual(self.request("/api/cart", {}, {"Origin": "https://store.example"})[0], 200)
            self.assertEqual(self.request("/api/cart", {}, {"Origin": f"https://{allowed_host}"})[0], 403)
            self.assertEqual(self.request("/api/cart", {}, {
                "Origin": "https://attacker.example", "X-Forwarded-Host": "attacker.example"})[0], 403)

    def test_azure_storefront_rejects_missing_or_unsafe_public_origin_configuration(self):
        for origin in ["", "http://store.example", "https://store.example/path",
                       "https://*.example", "https://user@store.example"]:
            with self.subTest(origin=origin), patch.dict(os.environ, {"RETAIL_PUBLIC_ORIGINS": origin}):
                with self.assertRaisesRegex(ValueError, "RETAIL_PUBLIC_ORIGINS"):
                    Runtime("web", Path(self.temp.name), {}, azure=True)

    def test_support_registry_routes_are_reachable_owned_and_web_only(self):
        web = self.runtimes["web"]
        customer = secrets.token_hex(16)
        self.assertIsNone(web.call("orders", "/support-state", customer=customer)["state"])
        state = web.call("orders", "/support-state", {"conversation": "conv-owned"}, customer=customer)["state"]
        self.assertEqual(state["conversation"], "conv-owned")
        self.assertIsNone(web.call("orders", "/support-state", customer=secrets.token_hex(16))["state"])
        self.assertIsInstance(web.call("orders", "/internal/support-expired")["customers"], list)
        from retail.storage import Problem
        with self.assertRaises(Problem) as denied:
            self.runtimes["payment"].call("orders", "/internal/support-expired")
        self.assertEqual(denied.exception.status, 401)
        self.assertIsNone(web.call("orders", "/support-state", {
            "conversation": "conv-owned", "delete": True}, customer=customer)["state"])

    def test_payment_role_is_not_authorized_to_browse_customer_orders(self):
        runtime = self.runtimes["payment"]
        from retail.storage import Problem
        with self.assertRaises(Problem) as context:
            runtime.call("orders", "/orders", customer="a" * 32)
        self.assertEqual(context.exception.status, 401)

    def test_signing_key_and_identity_faults_affect_uncached_paths(self):
        self.fault("vault")
        _, (_, pending) = self.checkout()
        self.assertTrue(pending["retryable"])
        self.assertIn("vault", pending["warning"])
        self.fault("none")
        self.fault("identity")
        for runtime in self.runtimes.values():
            runtime.cache.clear()
        self.assertEqual(self.request("/api/products")[0], 503)

    def test_cart_cache_and_support_faults_are_real_path_failures(self):
        self.fault("cache")
        self.assertEqual(self.request("/api/cart", {"items": []})[0], 503)
        self.fault("none")
        self.fault("support")
        self.assertEqual(self.request("/api/support", {"message": "hello"})[0], 503)

    def test_large_catalog_uses_customer_visible_cursor_and_category_pages(self):
        from sqlalchemy import insert
        from retail.database import products
        with self.runtimes["orders"].store.transaction() as connection:
            connection.execute(insert(products), [{"id": f"volume-{index:04d}", "name": f"Synthetic item {index}",
                "description": "Catalog paging test", "category": "Electronics", "price_cents": 100,
                "stock": 10, "art": "headphones"} for index in range(96)])
        _, first = self.request("/api/products")
        self.assertEqual(len(first["products"]), 24)
        self.assertTrue(first["next_after"])
        _, second = self.request("/api/products?after=" + first["next_after"])
        self.assertEqual(len(second["products"]), 24)
        self.assertFalse({row["id"] for row in first["products"]} & {row["id"] for row in second["products"]})
        _, filtered = self.request("/api/products?category=Electronics")
        self.assertTrue(all(row["category"] == "Electronics" for row in filtered["products"]))


if __name__ == "__main__":
    unittest.main()
