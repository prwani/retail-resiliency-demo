"""Explicit, bounded archived demo seed owned by an existing real checkout."""
import argparse
import hashlib
import json
import os
import re
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import func, insert, select

from retail.database import Store, history, orders
from retail.datasets import approved_target, canonical, table_evidence


def demo_rows(customer, spec=None):
    if not re.fullmatch(r"[a-f0-9]{64}", customer):
        raise ValueError("Use the actual BFF customer context from an authenticated checkout")
    if spec is None:
        spec = json.loads((Path(__file__).resolve().parent.parent / "data" / "history-demo-seed-v1.json").read_text())
    if spec["version"] != 1 or spec["count"] != 60 or spec["label"] != "DEMO-HIST-V1":
        raise ValueError("Only the approved bounded version1 demo seed is supported")
    prefix = spec["label"] + "-" + hashlib.sha256(customer.encode()).hexdigest()[:16].upper() + "-"
    first = int(datetime.fromisoformat(spec["first_created_utc"].replace("Z", "+00:00")).timestamp())
    last = int(datetime.fromisoformat(spec["last_created_utc"].replace("Z", "+00:00")).timestamp())
    statuses = spec["statuses"]
    return [{"id": prefix + f"{index + 1:02d}", "session_id": customer,
             "status": statuses[index % len(statuses)],
             "total_cents": spec["total_cents_base"] + (index * spec["total_cents_step"] % spec["total_cents_modulus"]),
             "created": float(first + (last - first) * index // 59)}
            for index in range(60)]


def seed(engine, customer, spec=None):
    rows = demo_rows(customer, spec)
    prefix = rows[0]["id"].rsplit("-", 1)[0] + "-"
    with engine.begin() as connection:
        existing = [dict(row) for row in connection.execute(select(history).where(
            history.c.id.startswith(prefix, autoescape=True)).order_by(history.c.id)).mappings()]
        expected = {row["id"]: row for row in rows}
        if any(row != expected.get(row["id"]) for row in existing):
            raise ValueError("Existing demo namespace conflicts; no overwrite or reassignment is permitted")
        before = connection.execute(select(func.count()).select_from(history)).scalar_one()
        found = {row["id"] for row in existing}
        missing = [row for row in rows if row["id"] not in found]
        if missing:
            connection.execute(insert(history), missing)
        actual = [dict(row) for row in connection.execute(select(history).where(
            history.c.id.startswith(prefix, autoescape=True)).order_by(history.c.id)).mappings()]
        after = connection.execute(select(func.count()).select_from(history)).scalar_one()
        if actual != rows or after != before + len(missing):
            raise ValueError("Demo seed content/count verification failed")
    return {"seed_version": 1, "label": "DEMO-HIST-V1", "demo_rows": len(rows),
            "inserted": len(missing), "total_before": before, "total_after": after,
            "start_utc": datetime.fromtimestamp(rows[0]["created"], timezone.utc).isoformat().replace("+00:00", "Z"),
            "end_utc": datetime.fromtimestamp(rows[-1]["created"], timezone.utc).isoformat().replace("+00:00", "Z"),
            "logical_sha256": hashlib.sha256("".join(canonical(row) + "\n" for row in rows).encode()).hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-demo-seed", action="store_true", required=True)
    parser.add_argument("--targets", type=Path, required=True)
    parser.add_argument("--subscription-id", required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--demo-manifest", type=Path, required=True)
    parser.add_argument("--source-order-id", required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    demo_spec = json.loads(args.demo_manifest.read_text())
    if not re.fullmatch(r"ORD-[A-F0-9]{16}", args.source_order_id) or args.source_order_id.startswith("ORD-57218778"):
        parser.error("Use the exact nonfixture order created by the approved user's checkout")
    from retail.cloud import credential, relational_engine, sql_engine
    identity = credential()
    token = identity.get_token("https://management.azure.com/.default").token
    config = json.loads(args.targets.read_text())
    for role, prefix in [("orders", "SQL"), ("history", "MYSQL")]:
        target, names = approved_target(config, role, args.subscription_id)
        parent = target["resource_id"].rsplit("/databases/", 1)[0]
        for resource_id in [target["resource_id"], parent]:
            request = urllib.request.Request("https://management.azure.com" + resource_id +
                "?api-version=" + target["api_version"], headers={"Authorization": "Bearer " + token})
            with urllib.request.urlopen(request, timeout=30) as response:
                resource = json.load(response)
            if resource["id"].lower() != resource_id.lower():
                raise ValueError("ARM target does not match the explicitly approved database")
        if role == "history" and (names[1] != "history" or
                                  resource["properties"]["network"]["publicNetworkAccess"] != "Disabled"):
            raise ValueError("Demo seed requires the existing private history database")
        os.environ[prefix + ("_SERVER" if role == "orders" else "_HOST")] = resource["properties"]["fullyQualifiedDomainName"]
        os.environ[prefix + "_DATABASE"] = names[1]
    sql = sql_engine(identity)
    try:
        with sql.connect() as connection:
            source = connection.execute(select(orders.c.session_id, orders.c.status).where(
                orders.c.id == args.source_order_id)).mappings().one()
        if source["status"] != "fulfilled":
            raise ValueError("Source checkout must be the verified fulfilled real order")
        customer = source["session_id"]
        demo_rows(customer, demo_spec)
    finally:
        sql.dispose()
    manifest = json.loads(args.manifest.read_text())
    expected = manifest["stores"]["history"]["history"]
    if (manifest["fingerprint"] != "f714c01fa1c1f08b9686594df8a69b6d7dc58318c89bbe3d1ab20853ddaf235b"
            or expected != {"rows": 250000, "sha256_logical":
                           "041ad932311e6f91a55a69232963e2f98a908303fdac4bfab0b65ebc83171464"}):
        raise ValueError("Only the reviewed original historical fixture is supported")
    engine = relational_engine("history", identity)
    try:
        store = Store(engine=engine, initialize=False)
        if table_evidence(store, history, manifest["spec"]) != expected:
            raise ValueError("Original historical fixture does not match before demo seed")
        if args.verify_only:
            print("PRIVATE_OWNED_HISTORY_DEMO_SEED_PREFLIGHT_PASS",
                  json.dumps({"demo_rows": len(demo_rows(customer, demo_spec)), "original_fixture": expected,
                              "customer_binding": "existing authenticated checkout session_id",
                              "mutation": False}))
            return
        result = seed(engine, customer, demo_spec)
        if table_evidence(store, history, manifest["spec"]) != expected:
            raise ValueError("Original historical fixture differs after demo seed")
        replay = seed(engine, customer, demo_spec)
        if replay["inserted"] != 0 or replay["logical_sha256"] != result["logical_sha256"]:
            raise ValueError("Idempotent replay did not preserve the exact demo seed")
        result.update(original_fixture=expected, original_fixture_unchanged=True,
                      customer_binding="existing authenticated checkout session_id",
                      replay_inserted=0, queue_dispatch=False, live_orders_mutated=False,
                      demo_manifest_sha256=hashlib.sha256(
                          args.demo_manifest.read_bytes().replace(b"\r\n", b"\n")).hexdigest())
        args.evidence.write_text(json.dumps(result, indent=2) + "\n")
        print("PRIVATE_OWNED_HISTORY_DEMO_SEED_VERIFIED", json.dumps(result))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
