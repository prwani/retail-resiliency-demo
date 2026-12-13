import http.cookiejar
import json
import os
import secrets
import socket
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from retail import accounts
from retail.service import Handler, Runtime
from retail.storage import Problem

PASSWORD = "correct-horse-battery"


class AccountUnitTests(unittest.TestCase):
    def test_password_hash_roundtrip_and_unknown_account(self):
        stored = accounts.hash_password(PASSWORD)
        self.assertTrue(stored.startswith("scrypt$") and PASSWORD not in stored)
        self.assertTrue(accounts.verify_password(PASSWORD, stored))
        self.assertFalse(accounts.verify_password("wrong-password-123", stored))
        self.assertFalse(accounts.verify_password(PASSWORD, None))

    def test_policy_and_email(self):
        for bad in ["short", "x" * 129, "aaaaaaaaaaaa", "alice-secret-1", "password1234"]:
            with self.assertRaises(Problem):
                accounts.check_password_policy(bad, "alice@example.com")
        accounts.check_password_policy(PASSWORD, "alice@example.com")
        self.assertEqual(accounts.normalize_email(" Alice@Example.COM "), "alice@example.com")
        with self.assertRaises(Problem):
            accounts.normalize_email("not-an-email")

    def test_session_tamper_expiry_and_short_secret(self):
        sessions = accounts.Sessions("s" * 40)
        token, body = sessions.issue("uid", "a@b.co", "A")
        self.assertEqual(sessions.read(token)["uid"], "uid")
        self.assertIsNone(sessions.read(token[:-1] + ("0" if token[-1] != "0" else "1")))
        self.assertIsNone(accounts.Sessions("t" * 40).read(token))
        with patch("time.time", return_value=time.time() + accounts.SESSION_SECONDS + 5):
            self.assertIsNone(sessions.read(token))
        with self.assertRaises(ValueError):
            accounts.Sessions("short")

    def test_throttle(self):
        throttle = accounts.Throttle(limit=2, window=60)
        throttle.check("c"); throttle.check("c")
        with self.assertRaises(Problem):
            throttle.check("c")
        throttle.check("other")


class SeedTests(unittest.TestCase):
    def test_seed_is_idempotent_and_keeps_passwords_in_vault(self):
        import importlib.util
        from retail.database import Store
        spec = importlib.util.spec_from_file_location("seed", Path(__file__).parent.parent / "scripts" / "seed-test-users.py")
        seed = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(seed)

        class Vault(dict):
            def get_secret(self, name):
                return type("S", (), {"value": self[name]})()

            def set_secret(self, name, value):
                self[name] = value

        with tempfile.TemporaryDirectory() as temp:
            store, vault = Store(Path(temp) / "s.db"), Vault()
            self.assertEqual(len(seed.seed(store, vault)), 5)
            self.assertEqual(seed.seed(store, vault), [])
            self.assertEqual(len(vault), 5)
            row = store.user_by_email("shopper1@retail-test.example.com")
            self.assertTrue(accounts.verify_password(vault["retail-testuser-1-password"], row["pw_hash"]))

    def test_adopting_existing_profile_keeps_its_customer_key(self):
        import importlib.util
        from retail.database import Store
        spec = importlib.util.spec_from_file_location("seed2", Path(__file__).parent.parent / "scripts" / "seed-test-users.py")
        seed = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(seed)

        class Vault(dict):
            def get_secret(self, name):
                return type("S", (), {"value": self[name]})()

            def set_secret(self, name, value):
                self[name] = value

        with tempfile.TemporaryDirectory() as temp:
            store = Store(Path(temp) / "a.db")
            old = "ab" * 32
            store.profile(old, {"display_name": "Old Shopper", "preference": "Home"})
            self.assertEqual(len(seed.seed(store, Vault(), 3, adopt=True)), 1)
            row = store.user_by_email("shopper1@retail-test.example.com")
            self.assertEqual((row["customer"], row["display_name"]), (old, "Old Shopper"))
            self.assertEqual(seed.seed(store, Vault(), 3, adopt=True), [])


class LocalAuthHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = patch.dict(os.environ, {"RETAIL_AUTH_MODE": "local", "RETAIL_SESSION_SECRET": "k" * 48})
        cls.env.start()
        cls.temp = tempfile.TemporaryDirectory()
        cls.servers, ports, reservations = [], {}, []
        for role in ["web", "orders", "payment", "platform", "profile", "history"]:
            sock = socket.socket()
            sock.bind(("127.0.0.1", 0))
            ports[role] = sock.getsockname()[1]
            reservations.append(sock)
        for sock in reservations:
            sock.close()
        key = secrets.token_urlsafe(32)
        for role in ports:
            server = ThreadingHTTPServer(("127.0.0.1", ports[role]), Handler)
            server.app = Runtime(role, Path(cls.temp.name), ports, key)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            cls.servers.append(server)
        cls.base = f"http://127.0.0.1:{ports['web']}"
        cls.web = cls.servers[0].app

    @classmethod
    def tearDownClass(cls):
        for server in cls.servers:
            server.shutdown()
            server.server_close()
        cls.temp.cleanup()
        cls.env.stop()

    def setUp(self):
        self.jar = http.cookiejar.CookieJar()
        self.client = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.web.throttle.hits.clear()

    def call(self, path, body=None, headers=None):
        request = urllib.request.Request(self.base + path, headers={"Content-Type": "application/json", **(headers or {})},
                                         data=json.dumps(body).encode() if body is not None else None)
        try:
            with self.client.open(request, timeout=15) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as error:
            return error.code, json.load(error)

    def register(self, email):
        status, value = self.call("/api/auth/register", {"email": email, "password": PASSWORD, "display_name": "Alice"})
        self.assertEqual(status, 200, value)
        return value["csrf"]

    def test_anonymous_requests_are_rejected_and_csrf_is_enforced(self):
        self.assertEqual(self.call("/api/products")[0], 401)
        csrf = self.register("csrf@example.com")
        self.assertEqual(self.call("/api/products")[0], 200)
        self.assertEqual(self.call("/api/profile", {"display_name": "A", "preference": "Home"})[0], 403)
        status, _ = self.call("/api/profile", {"display_name": "A", "preference": "Home"}, {"X-CSRF-Token": csrf})
        self.assertEqual(status, 200)
        cookie = next(c for c in self.jar if c.name == "retail_auth")
        self.assertTrue(cookie.has_nonstandard_attr("HttpOnly"))
        self.call("/api/auth/logout", {}, {"X-CSRF-Token": csrf})
        self.assertEqual(self.call("/api/auth/session")[1]["signed_in"], False)

    def test_login_failures_lock_the_account_and_customers_are_isolated(self):
        csrf = self.register("lock@example.com")
        self.call("/api/profile", {"display_name": "Lock User", "preference": "Home"}, {"X-CSRF-Token": csrf})
        status, duplicate = self.call("/api/auth/register", {"email": "LOCK@example.com", "password": PASSWORD})
        self.assertEqual(status, 409)
        other = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        for _ in range(accounts.MAX_FAILURES):
            self.client = other
            self.assertEqual(self.call("/api/auth/login", {"email": "lock@example.com", "password": "wrong-password-1"})[0], 401)
        self.assertEqual(self.call("/api/auth/login", {"email": "lock@example.com", "password": PASSWORD})[0], 429)
        self.register("second@example.com")
        status, value = self.call("/api/profile")
        self.assertNotEqual(value["profile"]["display_name"], "Lock User")

    def test_weak_password_unknown_user_and_registration_switch(self):
        self.assertEqual(self.call("/api/auth/register", {"email": "w@example.com", "password": "short"})[0], 400)
        self.assertEqual(self.call("/api/auth/login", {"email": "nobody@example.com", "password": PASSWORD})[0], 401)
        with patch.dict(os.environ, {"RETAIL_ALLOW_REGISTRATION": "0"}):
            self.assertEqual(self.call("/api/auth/register", {"email": "c@example.com", "password": PASSWORD})[0], 403)

    def test_login_rate_limit_per_client(self):
        for _ in range(20):
            self.call("/api/auth/login", {"email": "nobody@example.com", "password": PASSWORD})
        self.assertEqual(self.call("/api/auth/login", {"email": "nobody@example.com", "password": PASSWORD})[0], 429)


if __name__ == "__main__":
    unittest.main()
