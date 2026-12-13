"""Reproducible, bounded-memory synthetic fixtures; cloud writes require a separate explicit gate."""
import argparse
from contextlib import closing
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import sqlite3
import time
import urllib.request
from pathlib import Path

from sqlalchemy import func, insert, select, update

from retail import database as db
from retail.storage import Problem


VERSION = 1
INTENDED_SUBSCRIPTION = (os.environ.get("RETAIL_LOAD_SUBSCRIPTION") or os.environ.get("HUB_SUBSCRIPTION_ID", "")).lower()
TABLES = {
    "orders": [db.products, db.orders, db.payment_intents, db.payments, db.outbox, db.receipts, db.notifications],
    "profile": [db.profiles], "history": [db.history],
}


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def tag(spec):
    return hashlib.sha256(spec["seed"].encode()).hexdigest()[:8]


def fingerprint(spec):
    return hashlib.sha256(canonical(spec).encode()).hexdigest()


def customer(spec, index):
    return tag(spec) + format(index % spec["profiles"], "056x")


def product(spec, index):
    category = ["Everyday", "Home", "Electronics"][index % 3]
    return {"id": f"SEED-{tag(spec)}-P{index:08d}", "name": f"Synthetic {category} item {index:08d}",
        "category": category, "price_cents": 1500 + index % 200 * 125, "stock": 100000 + index,
        "art": ["backpack", "bottle", "headphones", "keyboard", "lamp", "speaker"][index % 6],
        "description": "Synthetic backup/DR catalog fixture. " + hashlib.sha256(
            f'{spec["seed"]}:description:{index}'.encode()).hexdigest() * 4}


def order_bundle(spec, index):
    oid, event = "ORD-" + tag(spec).upper() + f"{index:08X}", tag(spec) + f"{index:024x}"
    status = "fulfilled" if index % 100 < 80 else ("paid" if index % 100 < 98 else "payment_pending")
    items = []
    for offset in range(1 + index % 3):
        p = product(spec, (index * 7 + offset) % spec["products"])
        items.append({"id": p["id"], "name": p["name"], "price_cents": p["price_cents"], "quantity": 1 + index % 2})
    cart = [{"id": item["id"], "quantity": item["quantity"]} for item in items]
    cart.sort(key=lambda item: item["id"])
    decline = status == "payment_pending" and index % 2 == 0
    created = float(spec["as_of_epoch"] - index % (150 * 86400) - 300)
    total = sum(item["price_cents"] * item["quantity"] for item in items)
    receipt = "MOCK-SEED-" + event[:20]
    order = {"id": oid, "session_id": customer(spec, index),
        "idem_key": f"seed-{tag(spec)}-{index}", "fingerprint": hashlib.sha256(
            json.dumps([cart, decline], sort_keys=True).encode()).hexdigest(),
        "status": status, "total_cents": total, "items": json.dumps(items),
        "created": created, "updated": created + (120 if status == "fulfilled" else 60),
        "payment_receipt": receipt if status != "payment_pending" else None}
    result = {"orders": [order], "payment_intents": [{"order_id": oid, "decline": int(decline)}]}
    if status != "payment_pending":
        result["payments"] = [{"order_id": oid, "amount": total, "decline": 0, "outcome": "approved", "receipt": receipt}]
        result["outbox"] = [{"id": event, "order_id": oid, "created": created + 60,
            "lease_until": 0., "token": None, "attempts": 1 if status == "fulfilled" else 0,
            "published": created + 90 if status == "fulfilled" else None}]
    if status == "fulfilled":
        result["receipts"] = [{"event_id": event, "order_id": oid, "created": created + 120}]
        result["notifications"] = [{"order_id": oid, "message": "Synthetic fulfilled order; no shipment.",
                                     "created": created + 120}]
    return result


def namespace(table, spec):
    if table.name == "products":
        return table.c.id, f"SEED-{tag(spec)}-P"
    if table.name == "profiles":
        return table.c.id, tag(spec)
    if table.name == "history":
        return table.c.id, "HIST-" + tag(spec).upper()
    if table.name in {"outbox", "receipts"}:
        return table.c["id" if table.name == "outbox" else "event_id"], tag(spec)
    return table.c["id" if table.name == "orders" else "order_id"], "ORD-" + tag(spec).upper()


def azure_fixture_row(table, row):
    row = dict(row)
    if table.name == "outbox" and row["published"] is None:
        row["published"] = row["created"] + 30
    return row


def table_evidence(store, table, spec, *, azure_import=False):
    column, prefix = namespace(table, spec)
    query = select(table).where(column.startswith(prefix, autoescape=True)).order_by(column)
    digest, count = hashlib.sha256(), 0
    with store.engine.connect() as connection:
        for row in connection.execution_options(stream_results=True).execute(query).mappings():
            value = azure_fixture_row(table, row) if azure_import else dict(row)
            digest.update((canonical(value) + "\n").encode())
            count += 1
    return {"rows": count, "sha256_logical": digest.hexdigest()}


def checkpoint(store, key, spec):
    with store.engine.connect() as connection:
        row = connection.execute(select(db.dataset_loads).where(db.dataset_loads.c.key == key)).mappings().first()
    if row and row["fingerprint"] != fingerprint(spec):
        raise Problem(409, "dataset_conflict", "This dataset namespace belongs to different generation parameters.")
    return row["cursor"] if row else 0


def commit_batch(store, key, cursor, spec, batches):
    with store.transaction() as connection:
        for table, rows in batches:
            if rows:
                connection.execute(insert(table), rows)
        exists = connection.scalar(select(db.dataset_loads.c.key).where(db.dataset_loads.c.key == key))
        values = {"cursor": cursor, "fingerprint": fingerprint(spec)}
        if exists:
            connection.execute(update(db.dataset_loads).where(db.dataset_loads.c.key == key).values(**values))
        else:
            connection.execute(insert(db.dataset_loads).values(key=key, **values))


def batches_for(spec, role, start, end):
    result = {table.name: [] for table in TABLES[role]}
    for index in range(start, end):
        if role == "orders":
            for name, rows in order_bundle(spec, index).items():
                result[name].extend(rows)
        elif role == "profile":
            result["profiles"].append({"id": customer(spec, index), "display_name": f"Synthetic shopper {index:08d}",
                                      "preference": ["Everyday", "Home", "Electronics"][index % 3]})
        else:
            result["history"].append({"id": "HIST-" + tag(spec).upper() + f"{index:08X}",
                "session_id": customer(spec, index), "status": "fulfilled",
                "total_cents": 1500 + index % 300 * 125,
                "created": float(spec["as_of_epoch"] - (210 + index % 520) * 86400)})
    return [(table, result[table.name]) for table in TABLES[role] if result[table.name]]


def open_local(root, role, create=False):
    path = root / f"{role}.db"
    if not create and not path.is_file():
        raise Problem(404, "dataset_missing", f"Missing generated dataset file: {path.name}")
    store = db.Store(path, initialize=False)
    if create:
        db.metadata.create_all(store.engine, tables=[*TABLES[role], db.dataset_loads])
    return store


def evidence(root, spec):
    result = {"spec": spec, "fingerprint": fingerprint(spec), "stores": {}}
    for role, tables in TABLES.items():
        store = open_local(root, role)
        result["stores"][role] = {table.name: table_evidence(store, table, spec) for table in tables}
        store.engine.dispose()
    result["business_records"] = sum(result["stores"][role][table]["rows"] for role, table in
        [("orders", "orders"), ("orders", "products"), ("profile", "profiles"), ("history", "history")])
    result["total_relational_rows"] = sum(item["rows"] for tables in result["stores"].values() for item in tables.values())
    catalog = root / "catalog.jsonl"
    result["catalog_sha256"] = file_hash(catalog)
    result["local_file_bytes"] = {name: (root / name).stat().st_size for name in
        ["orders.db", "profile.db", "history.db", "catalog.jsonl"]}
    return result


def file_hash(path):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def generate(root, spec):
    root.mkdir(parents=True, exist_ok=True)
    marker = root / "dataset-spec.json"
    if marker.exists():
        if json.loads(marker.read_text()) != spec:
            raise Problem(409, "dataset_conflict", "Use a different output directory for different generation parameters.")
    else:
        if any(root.iterdir()):
            raise Problem(409, "directory_not_empty", "Refusing an unrecognized nonempty output directory.")
        with marker.open("x", encoding="utf-8") as output:
            output.write(canonical(spec))
    for role in TABLES:
        store = open_local(root, role, create=True)
        if role == "orders":
            key = "generate:products"
            for start in range(checkpoint(store, key, spec), spec["products"], spec["batch_size"]):
                end = min(start + spec["batch_size"], spec["products"])
                commit_batch(store, key, end, spec, [(db.products, [product(spec, index) for index in range(start, end)])])
        count = spec[{"orders": "orders", "profile": "profiles", "history": "history"}[role]]
        key = "generate:" + role
        for start in range(checkpoint(store, key, spec), count, spec["batch_size"]):
            end = min(start + spec["batch_size"], count)
            commit_batch(store, key, end, spec, batches_for(spec, role, start, end))
            if end % 100000 == 0 or end == count:
                print(f"{role}: {end:,}/{count:,}", flush=True)
        with store.engine.connect() as connection:
            connection.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")
        store.engine.dispose()
    # Catalog is a bounded-memory, replace-in-place export of the same inventory IDs.
    temporary = root / "catalog.jsonl.tmp"
    with temporary.open("w", encoding="utf-8", newline="\n") as output:
        for index in range(spec["products"]):
            output.write(canonical(product(spec, index)) + "\n")
    temporary.replace(root / "catalog.jsonl")
    result = evidence(root, spec)
    (root / "manifest.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def read_verified(root):
    expected = json.loads((root / "manifest.json").read_text())
    actual = evidence(root, expected["spec"])
    if any(actual[key] != expected[key] for key in ["stores", "business_records", "catalog_sha256"]):
        raise Problem(409, "dataset_changed", "Dataset count/content does not match the saved manifest.")
    return expected


def snapshot(root, destination):
    expected = read_verified(root)
    if destination.resolve() == root.resolve():
        raise Problem(400, "snapshot_target", "A snapshot must use a separate new directory.")
    destination.mkdir(parents=True, exist_ok=False)
    for role in TABLES:
        uri = (root / f"{role}.db").resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as source, closing(
                sqlite3.connect(destination / f"{role}.db")) as target:
            source.backup(target)
    for name in ["dataset-spec.json", "catalog.jsonl", "manifest.json"]:
        shutil.copyfile(root / name, destination / name)
    restored = read_verified(destination)
    return {"snapshot_verified": True, "business_records": restored["business_records"],
            "fingerprint": expected["fingerprint"], "destination": str(destination),
            "scope": "Local SQLite backup/readback only; not Azure backup, replication or a DR result."}


def approved_target(config, role, subscription):
    if config.get("subscription_id", "").lower() != subscription.lower():
        raise Problem(403, "subscription_mismatch", "The target file must match the explicitly approved subscription.")
    target = config["targets"][role]
    base = rf"/subscriptions/{re.escape(subscription)}/resourceGroups/[^/]+/providers/"
    paths = {"orders": r"Microsoft\.Sql/servers/([^/]+)/databases/([^/]+)",
        "profile": r"Microsoft\.DBforPostgreSQL/flexibleServers/([^/]+)/databases/([^/]+)",
        "history": r"Microsoft\.DBforMySQL/flexibleServers/([^/]+)/databases/([^/]+)",
        "catalog": r"Microsoft\.DocumentDB/databaseAccounts/([^/]+)/sqlDatabases/([^/]+)/containers/products"}
    match = re.fullmatch(base + paths[role], target["resource_id"], re.IGNORECASE)
    if not match or not re.fullmatch(r"\d{4}-\d{2}-\d{2}(?:-preview)?", target["api_version"]):
        raise Problem(403, "target_not_allowlisted", "Use an exact database/container ARM ID and explicit provider API version.")
    return target, match.groups()


def load_azure(root, config, role, subscription, writes_per_second):
    """Only invoked after the explicit CLI approval gate; never invoked by local generation."""
    manifest = read_verified(root)
    spec = manifest["spec"]
    target, names = approved_target(config, role, subscription)
    from retail.cloud import credential, relational_engine, sql_engine
    identity = credential()
    arm_token = identity.get_token("https://management.azure.com/.default").token
    def arm(resource_id):
        request = urllib.request.Request("https://management.azure.com" + resource_id +
            "?api-version=" + target["api_version"], headers={"Authorization": "Bearer " + arm_token})
        with urllib.request.urlopen(request, timeout=30) as response:
            resource = json.load(response)
        if resource.get("id", "").lower() != resource_id.lower():
            raise Problem(403, "target_mismatch", "ARM did not confirm the exact allowlisted target.")
        return resource
    arm(target["resource_id"])
    parent = re.split(r"/(?:sqlDatabases|databases)/", target["resource_id"], flags=re.IGNORECASE)[0]
    server = arm(parent)
    if role == "catalog":
        from azure.cosmos import CosmosClient
        client = CosmosClient(server["properties"]["documentEndpoint"], identity)
        container = client.get_database_client(names[1]).get_container_client("products")
        with (root / "catalog.jsonl").open(encoding="utf-8") as source:
            for line in source:
                start = time.monotonic()
                container.upsert_item(json.loads(line))
                time.sleep(max(0, 1 / writes_per_second - (time.monotonic() - start)))
        # Compare actual loaded fields, not just HTTP status or attempted request count.
        fields = ",".join("c." + name for name in product(spec, 0))
        rows = container.query_items("SELECT " + fields +
            " FROM c WHERE STARTSWITH(c.id,@prefix) ORDER BY c.id",
            parameters=[{"name": "@prefix", "value": f"SEED-{tag(spec)}-P"}], enable_cross_partition_query=True)
        digest, count = hashlib.sha256(), 0
        for row in rows:
            digest.update((canonical(row) + "\n").encode())
            count += 1
        if count != spec["products"] or digest.hexdigest() != manifest["catalog_sha256"]:
            raise Problem(409, "cloud_verification_failed", "Cosmos content differs from the generated catalog.")
        return {"role": role, "verified_rows": count}
    host = server["properties"]["fullyQualifiedDomainName"]
    prefix = {"orders": "SQL", "profile": "POSTGRES", "history": "MYSQL"}[role]
    os.environ[prefix + ("_SERVER" if role == "orders" else "_HOST")] = host
    os.environ[prefix + "_DATABASE"] = names[1]
    engine = sql_engine(identity, bulk=True) if role == "orders" else relational_engine(role, identity)
    target_store = db.Store(engine=engine, initialize=False)
    source = open_local(root, role)
    verified = {}
    for table in TABLES[role]:
        column, starts = namespace(table, spec)
        key = f"load:{tag(spec)}:{table.name}"
        cursor = checkpoint(target_store, key, spec)
        query = select(table).where(column.startswith(starts, autoescape=True)).order_by(column).offset(cursor)
        with source.engine.connect() as connection:
            result = connection.execute(query).mappings()
            while rows := result.fetchmany(spec["batch_size"]):
                cursor += len(rows)
                commit_batch(target_store, key, cursor, spec, [(table, [azure_fixture_row(table, row) for row in rows])])
        actual = table_evidence(target_store, table, spec)
        expected = (table_evidence(source, table, spec, azure_import=True)
                    if table.name == "outbox" else manifest["stores"][role][table.name])
        if actual != expected:
            raise Problem(409, "cloud_verification_failed", f"Loaded {table.name} differs from its manifest.")
        verified[table.name] = actual
        print(f"Verified Azure {role}/{table.name}: {actual['rows']:,}", flush=True)
    source.engine.dispose()
    engine.dispose()
    return {"role": role, "verified_tables": verified}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["generate", "verify", "snapshot", "load-azure"])
    parser.add_argument("--output", type=Path, default=Path(".local") / "datasets" / "retail-v1")
    parser.add_argument("--seed", default="northstar-volume-v1")
    parser.add_argument("--orders", type=int, default=1000000)
    parser.add_argument("--profiles", type=int, default=100000)
    parser.add_argument("--history", type=int, default=250000)
    parser.add_argument("--products", type=int, default=10000)
    parser.add_argument("--batch-size", type=int, default=1000)
    parser.add_argument("--as-of", default="2026-01-01T00:00:00+00:00")
    parser.add_argument("--targets", type=Path)
    parser.add_argument("--destination", type=Path)
    parser.add_argument("--role", choices=[*TABLES, "catalog"])
    parser.add_argument("--subscription-id", default=INTENDED_SUBSCRIPTION)
    parser.add_argument("--confirm-azure-write", action="store_true")
    parser.add_argument("--catalog-writes-per-second", type=int, default=5)
    args = parser.parse_args()
    lock = args.output.with_name(args.output.name + ".operation.lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    try:
        with lock.open("x", encoding="ascii") as output:
            output.write(str(os.getpid()))
    except FileExistsError:
        parser.error(f"{lock} exists. Stop the owning operation before removing its specific stale lock.")
    try:
        if args.command == "generate":
            counts = [args.orders, args.profiles, args.history, args.products]
            if any(not 1 <= value <= 100000000 for value in counts) or not 1 <= args.batch_size <= 5000:
                parser.error("Use positive counts up to 100 million and batch-size 1 to 5000.")
            if not 3 <= args.products or not 1 <= len(args.seed) <= 64:
                parser.error("Use at least three products and a seed of 1 to 64 characters.")
            moment = dt.datetime.fromisoformat(args.as_of)
            if moment.tzinfo is None:
                parser.error("--as-of must specify a timezone.")
            spec = {"version": VERSION, "seed": args.seed, "orders": args.orders, "profiles": args.profiles,
                "history": args.history, "products": args.products, "batch_size": args.batch_size,
                "as_of_epoch": int(moment.timestamp())}
            result = generate(args.output, spec)
        elif args.command == "verify":
            result = read_verified(args.output)
        elif args.command == "snapshot":
            if not args.destination:
                parser.error("Use --destination with a separate new snapshot directory.")
            result = snapshot(args.output, args.destination)
        else:
            if not args.confirm_azure_write or not args.targets or not args.role:
                parser.error("Azure loading requires --confirm-azure-write, --targets and --role after deployment approval.")
            if args.subscription_id.lower() != INTENDED_SUBSCRIPTION:
                parser.error("This lab loader is bound to the user-selected subscription; revise the reviewed contract to change it.")
            if not 1 <= args.catalog_writes_per_second <= 100:
                parser.error("Catalog writes per second must be 1 to 100.")
            result = load_azure(args.output, json.loads(args.targets.read_text()), args.role,
                                args.subscription_id, args.catalog_writes_per_second)
        print(json.dumps(result, indent=2))
    except Problem as error:
        parser.exit(1, f"{error.code}: {error.message}\n")
    finally:
        lock.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
