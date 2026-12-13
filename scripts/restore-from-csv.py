"""Idempotent restore from the engine-neutral CSV backup, plus row-count verification.

Runs in the retail image on the in-VNet runner (managed identity). Target schemas must exist
(created by the normal schema bootstrap / retail.database metadata); this script only loads data.

  restore-from-csv.py --stamp <stamp|latest> [--only sql,postgres,mysql,cosmos] [--replace] [--verify-only]

Default is safe: a table already holding exactly the manifest row count is skipped, an empty table
is loaded, and a non-empty table with a different count is reported and left untouched unless
--replace is given (then it is emptied and reloaded). Exit status is non-zero if any table's final
row count differs from the manifest.
Environment: BACKUP_ACCOUNT plus the same database variables as backup-export-csv.py.
"""
import argparse, csv, datetime, gzip, hashlib, io, json, os, sys

from azure.storage.blob import BlobServiceClient
from sqlalchemy import Boolean, DateTime, Date, Float, Integer, LargeBinary, MetaData, Numeric, JSON, Table, text
from sqlalchemy import inspect

from retail.cloud import credential, relational_engine

csv.field_size_limit(sys.maxsize)
parser = argparse.ArgumentParser()
parser.add_argument("--stamp", default="latest")
parser.add_argument("--only", default="sql,postgres,mysql,cosmos")
parser.add_argument("--replace", action="store_true")
parser.add_argument("--verify-only", action="store_true")
args = parser.parse_args()

identity = credential()
container = BlobServiceClient(f"https://{os.environ['BACKUP_ACCOUNT']}.blob.core.windows.net", identity).get_container_client("csv")
stamp = args.stamp
if stamp == "latest":
    stamp = sorted({b.name.split("/")[0] for b in container.list_blobs() if b.name.endswith("/manifest.json")})[-1]
manifest = json.loads(container.download_blob(f"{stamp}/manifest.json").readall())
sources = args.only.split(",")
print(f"restore stamp={stamp} schema={manifest['schema_version']} tables={len(manifest['tables'])}", flush=True)

engines = {}


def engine(source):
    if source not in engines:
        engines[source] = relational_engine({"sql": "orders", "postgres": "profile", "mysql": "history"}[source], identity)
    return engines[source]


def convert(column, value):
    if value == "":
        return None
    kind = column.type
    if isinstance(kind, Boolean):
        return value.lower() in ("1", "true", "t")
    if isinstance(kind, Integer):
        return int(value)
    if isinstance(kind, (Float, Numeric)):
        return float(value) if isinstance(kind, Float) else __import__("decimal").Decimal(value)
    if isinstance(kind, DateTime):
        return datetime.datetime.fromisoformat(value)
    if isinstance(kind, Date):
        return datetime.date.fromisoformat(value)
    if isinstance(kind, LargeBinary):
        return bytes.fromhex(value)
    if isinstance(kind, JSON):
        return json.loads(value)
    return value


def rows_of(entry):
    data = container.download_blob(entry["blob"]).readall()
    if hashlib.sha256(data).hexdigest() != entry["sha256"]:
        raise SystemExit(f"checksum mismatch for {entry['blob']}")
    return csv.DictReader(io.TextIOWrapper(gzip.GzipFile(fileobj=io.BytesIO(data)), encoding="utf-8", newline=""))


def count(source, name):
    with engine(source).connect() as conn:
        quote = {"sql": "[{}]", "postgres": '"{}"', "mysql": "`{}`"}[source]
        return conn.execute(text("SELECT COUNT(*) FROM " + quote.format(name))).scalar()


def load_relational(entry):
    source, name = entry["source"], entry["table"]
    eng = engine(source)
    schema = "public" if source == "postgres" else None
    if name not in inspect(eng).get_table_names(schema=schema):
        print(f"{source}.{name}: MISSING table (run schema bootstrap first)")
        return
    present = count(source, name)
    if present == entry["rows"] and not args.replace:
        print(f"{source}.{name}: already {present} rows, skipped")
        return
    if present and not args.replace:
        print(f"{source}.{name}: has {present} rows != manifest {entry['rows']}; use --replace to overwrite")
        return
    table = Table(name, MetaData(), autoload_with=eng, schema=schema)
    columns = {c.name: c for c in table.columns}
    with eng.begin() as conn:
        if present:
            conn.execute(table.delete())
        batch = []
        for row in rows_of(entry):
            batch.append({k: convert(columns[k], v) for k, v in row.items() if k in columns})
            if len(batch) >= 5000:
                conn.execute(table.insert(), batch)
                batch = []
        if batch:
            conn.execute(table.insert(), batch)
    print(f"{source}.{name}: loaded {entry['rows']} rows")


def load_cosmos(entry):
    from azure.cosmos import CosmosClient
    database = CosmosClient(os.environ["COSMOS_ENDPOINT"], identity).get_database_client(os.environ["COSMOS_DATABASE"])
    target = database.get_container_client(entry["table"])
    present = sum(1 for _ in target.query_items("SELECT c.id FROM c", enable_cross_partition_query=True))
    if present == entry["rows"] and not args.replace:
        print(f"cosmos.{entry['table']}: already {present} documents, skipped")
        return
    for row in rows_of(entry):
        target.upsert_item({k: json.loads(v) for k, v in row.items() if v != ""})
    print(f"cosmos.{entry['table']}: upserted {entry['rows']} documents")


def final_count(entry):
    if entry["source"] == "cosmos":
        from azure.cosmos import CosmosClient
        database = CosmosClient(os.environ["COSMOS_ENDPOINT"], identity).get_database_client(os.environ["COSMOS_DATABASE"])
        return next(iter(database.get_container_client(entry["table"]).query_items(
            "SELECT VALUE COUNT(1) FROM c", enable_cross_partition_query=True)))
    return count(entry["source"], entry["table"])


selected = [t for t in manifest["tables"] if t["source"] in sources]
if not args.verify_only:
    for entry in selected:
        (load_cosmos if entry["source"] == "cosmos" else load_relational)(entry)

failed = 0
print("verification (live vs manifest)")
for entry in selected:
    try:
        live = final_count(entry)
    except Exception as error:
        live = f"error: {type(error).__name__}"
    ok = live == entry["rows"]
    failed += not ok
    print(f"  {'OK ' if ok else 'BAD'} {entry['source']}.{entry['table']}: live={live} manifest={entry['rows']}")
sys.exit(1 if failed else 0)
