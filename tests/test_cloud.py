import os
import importlib.util
import fake_ids  # noqa: F401  (sets fake env IDs before retail imports)
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from retail.cloud import relational_engine


class HistoryBootstrapTests(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parent.parent / "scripts" / "bootstrap-private-history.py"
        spec = importlib.util.spec_from_file_location("bootstrap_history", path)
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)
        self.connection = Mock()
        self.engine = Mock()
        self.engine.begin.return_value.__enter__ = Mock(return_value=self.connection)
        self.engine.begin.return_value.__exit__ = Mock(return_value=False)
        self.client = "dddddddd-dddd-4ddd-8ddd-dddddddddddd"
        self.principal = "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee"
        self.grants = [("GRANT USAGE ON *.* TO 'nsretailb8fa09-history'@'%'",),
                       ("GRANT SELECT ON `history`.`history` TO 'nsretailb8fa09-history'@'%'",)]
        self.connection.exec_driver_sql.side_effect = lambda sql: self.grants if (sql % {}).startswith("SHOW GRANTS") else None

    def test_create_and_replay_keep_history_reader_scope(self):
        for existing in (None, "aad_auth:" + self.principal):
            with self.subTest(existing=existing), patch.object(self.module.metadata, "create_all"):
                self.connection.execute.return_value.scalar.side_effect = [existing, 1]
                self.connection.exec_driver_sql.reset_mock()
                result = self.module.bootstrap(self.engine, "nsretailb8fa09-history", self.client, self.principal)
                self.assertEqual(len(result["grants"]), 2)
                statements = [call.args[0] for call in self.connection.exec_driver_sql.call_args_list]
                self.assertEqual(any(sql.startswith("CREATE AADUSER") for sql in statements), existing is None)
                if existing is None:
                    self.assertTrue(any(self.client in sql for sql in statements if sql.startswith("CREATE AADUSER")))
                self.assertFalse(any("GRANT INSERT" in sql or "GRANT ALL" in sql for sql in statements))

    def test_bad_binding_or_extra_privileges_stop_bootstrap(self):
        for binding, grants in [("another-client", self.grants),
                                ("aad_auth:" + self.principal, [("GRANT ALL PRIVILEGES ON *.* TO 'reader'@'%'",)])]:
            with self.subTest(binding=binding, grants=grants), patch.object(self.module.metadata, "create_all"):
                self.connection.execute.return_value.scalar.side_effect = [binding]
                self.grants = grants
                with self.assertRaises(ValueError):
                    self.module.bootstrap(self.engine, "nsretailb8fa09-history", self.client, self.principal)

    def test_invalid_identity_is_rejected_before_database_changes(self):
        with patch.object(self.module.metadata, "create_all") as create:
            for name, client in [("reader';DROP USER x", self.client), ("reader", "not-a-uuid")]:
                with self.subTest(name=name), self.assertRaises(ValueError):
                    self.module.bootstrap(self.engine, name, client, self.principal)
            create.assert_not_called()

    def test_live_identity_binding_supports_both_explicit_environment_names(self):
        tenant = fake_ids.TENANT_ID
        for subscription, name in [
            (fake_ids.HUB_SUBSCRIPTION_ID, "nsretailb8fa09-history"),
            (fake_ids.WORKLOAD_SUBSCRIPTION_ID, "retailbcp01-history"),
        ]:
            resource_id = (f"/subscriptions/{subscription}/resourceGroups/lab-rg/providers/"
                           f"Microsoft.ManagedIdentity/userAssignedIdentities/{name}")
            identity = {"id": resource_id, "name": name,
                        "type": "Microsoft.ManagedIdentity/userAssignedIdentities",
                        "properties": {"clientId": self.client, "principalId": self.principal,
                                       "tenantId": tenant}}
            with self.subTest(name=name):
                self.assertEqual(self.module.identity_binding(identity, resource_id, subscription, tenant),
                                 (name, self.client, self.principal))
                with self.assertRaises(ValueError):
                    self.module.identity_binding(identity, resource_id, subscription, self.client)
                with self.assertRaises(ValueError):
                    self.module.identity_binding({**identity, "name": "another-principal"},
                                                 resource_id, subscription, tenant)


class PostgresTrustTests(unittest.TestCase):
    def test_uses_actual_system_bundle_without_weakening_verification(self):
        environment = {"POSTGRES_USER": "profile", "POSTGRES_HOST": "db.example",
                       "POSTGRES_DATABASE": "profiles"}
        for override in (None, "/mounted/custom-ca.pem"):
            with self.subTest(override=override), patch.dict(os.environ, environment, clear=True), \
                    patch("retail.cloud.ssl.get_default_verify_paths",
                          return_value=SimpleNamespace(cafile="/os/trusted.pem")), \
                    patch("retail.cloud.create_engine") as create, \
                    patch("retail.cloud.event.listens_for", return_value=lambda callback: callback):
                if override is not None:
                    os.environ["POSTGRES_SSL_ROOT_CERT"] = override
                relational_engine("profile", Mock())
                self.assertEqual(create.call_args.args[0].query,
                                 {"sslmode": "verify-full",
                                  "sslrootcert": override or "/os/trusted.pem"})

    def test_missing_trust_bundle_fails_before_connecting(self):
        with patch.dict(os.environ, {}, clear=True), \
                patch("retail.cloud.ssl.get_default_verify_paths",
                      return_value=SimpleNamespace(cafile=None)), \
                patch("retail.cloud.create_engine") as create:
            with self.assertRaisesRegex(RuntimeError, "requires an available system CA"):
                relational_engine("profile", Mock())
            create.assert_not_called()
