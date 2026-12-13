import contextlib
import io
import importlib.util
import tempfile
import fake_ids  # noqa: F401  (sets fake env IDs before retail imports)
import unittest
from pathlib import Path

from sqlalchemy import func, select, update

from retail import database as db
from retail.datasets import (INTENDED_SUBSCRIPTION, approved_target, customer, generate,
                              azure_fixture_row, open_local, read_verified, snapshot, table_evidence)
from retail.storage import Problem


class DatasetTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.spec = {"version": 1, "seed": "test-volume", "orders": 500, "profiles": 20,
                     "history": 40, "products": 8, "batch_size": 37, "as_of_epoch": 1767225600}

    def generate(self, root):
        with contextlib.redirect_stdout(io.StringIO()):
            return generate(root, self.spec)

    def test_reproducible_relational_business_fixture_and_idempotent_resume(self):
        first = self.generate(self.root / "first")
        repeated = self.generate(self.root / "first")
        independent = self.generate(self.root / "second")
        self.assertEqual(first["business_records"], 568)
        self.assertEqual(first["stores"], repeated["stores"])
        self.assertEqual(first["stores"], independent["stores"])
        self.assertEqual(first["catalog_sha256"], independent["catalog_sha256"])
        self.assertEqual(first["stores"]["orders"]["outbox"]["rows"], 490)
        self.assertEqual(first["stores"]["orders"]["notifications"]["rows"], 400)
        read_verified(self.root / "first")

    def test_mutated_restore_fails_manifest_verification(self):
        self.generate(self.root / "dataset")
        store = open_local(self.root / "dataset", "orders")
        with store.transaction() as connection:
            connection.execute(update(db.orders).values(total_cents=db.orders.c.total_cents + 1))
        store.engine.dispose()
        with self.assertRaises(Problem) as error:
            read_verified(self.root / "dataset")
        self.assertEqual(error.exception.code, "dataset_changed")

    def test_owned_demo_history_seed_is_exact_idempotent_and_preserves_other_data(self):
        path = Path(__file__).resolve().parent.parent / "scripts" / "seed-private-history.py"
        spec = importlib.util.spec_from_file_location("owned_demo_seed", path)
        seed = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(seed)
        store = db.Store(self.root / "demo.db")
        customer_id = "a" * 64
        original = {"id": "HIST-ORIGINAL", "session_id": "b" * 64, "status": "fulfilled",
                    "total_cents": 7900, "created": 1767225600.25}
        with store.engine.begin() as connection:
            connection.execute(db.history.insert(), original)
        first = seed.seed(store.engine, customer_id)
        self.assertEqual(first["demo_rows"], 60)
        self.assertEqual(first["inserted"], 60)
        self.assertEqual(first["total_after"], 61)
        self.assertEqual(seed.seed(store.engine, customer_id)["inserted"], 0)
        with store.engine.connect() as connection:
            rows = list(connection.execute(select(db.history).where(
                db.history.c.session_id == customer_id).order_by(db.history.c.created)).mappings())
            self.assertEqual(len(rows), 60)
            self.assertGreaterEqual(rows[-1]["created"] - rows[0]["created"], 690 * 86400)
            self.assertTrue(all(row["id"].startswith("DEMO-HIST-V1-") for row in rows))
            self.assertEqual({row["status"] for row in rows},
                             {"fulfilled", "returned", "refunded", "cancelled"})
            self.assertTrue(all(1900 <= row["total_cents"] < 49900 for row in rows))
            self.assertEqual(dict(connection.execute(select(db.history).where(
                db.history.c.id == original["id"])).mappings().one()), original)
            self.assertEqual(connection.execute(select(func.count()).select_from(db.orders)).scalar_one(), 0)
            self.assertEqual(connection.execute(select(func.count()).select_from(db.outbox)).scalar_one(), 0)
        with store.engine.begin() as connection:
            connection.execute(update(db.history).where(db.history.c.id == rows[0]["id"]).values(total_cents=1))
        with self.assertRaisesRegex(ValueError, "conflicts"):
            seed.seed(store.engine, customer_id)
        with self.assertRaises(ValueError):
            seed.demo_rows("guessed-user")
        store.engine.dispose()

    def test_azure_import_suppresses_only_fixture_pending_outbox_without_changing_source(self):
        manifest = self.generate(self.root / "dataset")
        source = open_local(self.root / "dataset", "orders")
        target = db.Store(self.root / "imported.db")
        with source.engine.connect() as connection, target.transaction() as destination:
            rows = list(connection.execute(select(db.outbox)).mappings())
            self.assertTrue(any(row["published"] is None for row in rows))
            destination.execute(db.outbox.insert(), [azure_fixture_row(db.outbox, row) for row in rows])
        self.assertEqual(table_evidence(target, db.outbox, self.spec),
                         table_evidence(source, db.outbox, self.spec, azure_import=True))
        self.assertEqual(table_evidence(source, db.outbox, self.spec),
                         manifest["stores"]["orders"]["outbox"])
        self.assertIsNone(target.claim())
        published = next(row for row in rows if row["published"] is not None)
        self.assertEqual(azure_fixture_row(db.outbox, published), dict(published))
        original = {"id": "new-order", "status": "paid"}
        self.assertEqual(azure_fixture_row(db.orders, original), original)
        source.engine.dispose()
        target.engine.dispose()

    def test_sqlite_backup_readback_matches_every_table_digest(self):
        self.generate(self.root / "source")
        restored = snapshot(self.root / "source", self.root / "backup")
        self.assertTrue(restored["snapshot_verified"])
        self.assertEqual(restored["business_records"], 568)
        with self.assertRaises(FileExistsError):
            snapshot(self.root / "source", self.root / "backup")

    def test_seeded_pending_order_can_use_real_application_retry(self):
        self.generate(self.root / "dataset")
        store = open_local(self.root / "dataset", "orders")
        orders = store.list_orders(customer(self.spec, 98))
        pending = next(order for order in orders if order["status"] == "payment_pending")
        original = store.retry_request(pending["id"], customer(self.spec, 98))
        retried = store.reserve(customer(self.spec, 98), original["key"], original["items"], original["decline"])
        self.assertEqual(retried["id"], pending["id"])
        store.engine.dispose()

    def test_inventory_pages_are_bounded_stable_and_category_filtered(self):
        self.generate(self.root / "dataset")
        store = open_local(self.root / "dataset", "orders")
        first = store.products(limit=3)
        second = store.products(after=first[-1]["id"], limit=3)
        self.assertEqual(len(first), 3)
        self.assertEqual(len(second), 3)
        self.assertFalse({row["id"] for row in first} & {row["id"] for row in second})
        self.assertTrue(all(row["category"] == "Home" for row in store.products(limit=24, category="Home")))
        store.engine.dispose()

    def test_conflicting_generation_parameters_never_overwrite_existing_dataset(self):
        self.generate(self.root / "dataset")
        self.spec = {**self.spec, "orders": 501}
        with self.assertRaises(Problem):
            self.generate(self.root / "dataset")

    def test_exact_subscription_resource_and_provider_scope_are_required(self):
        resource = f"/subscriptions/{INTENDED_SUBSCRIPTION}/resourceGroups/lab/providers/Microsoft.Sql/servers/shop/databases/orders"
        config = {"subscription_id": INTENDED_SUBSCRIPTION, "targets": {
            "orders": {"resource_id": resource, "api_version": "2023-08-01"}}}
        self.assertEqual(approved_target(config, "orders", INTENDED_SUBSCRIPTION)[1], ("shop", "orders"))
        with self.assertRaises(Problem):
            approved_target(config, "orders", "00000000-0000-0000-0000-000000000000")
        config["targets"]["orders"]["resource_id"] = resource.rsplit("/databases/", 1)[0]
        with self.assertRaises(Problem):
            approved_target(config, "orders", INTENDED_SUBSCRIPTION)


if __name__ == "__main__":
    unittest.main()
