"""Engine-neutral export of every table/container to gzip CSV plus a manifest.

Runs in the retail image on the in-VNet runner (managed identity, no shared key).
Tables are discovered from the live databases, so new tables are included
automatically. Environment: BACKUP_ACCOUNT, SQL_SERVER, SQL_DATABASE,
POSTGRES_HOST/DATABASE/USER, MYSQL_HOST/DATABASE/USER, COSMOS_ENDPOINT/COSMOS_DATABASE,
optional BACKUP_STAMP, SCHEMA_VERSION, BACKUP_SOURCES (comma list: sql,postgres,mysql,cosmos).
"""
import csv, gzip, hashlib, json, os, sys, tempfile
from datetime import datetime, timezone

from azure.storage.blob import BlobServiceClient
from sqlalchemy import inspect, text

from retail.cloud import credential, relational_engine

STAMP = os.environ.get("BACKUP_STAMP") or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
SCHEMA_VERSION = os.environ.get("SCHEMA_VERSION", "retail-v1")
SOURCES = os.environ.get("BACKUP_SOURCES", "sql,postgres,mysql,cosmos").split(",")
identity = credential()
blobs = BlobServiceClient(f"https://{os.environ['BACKUP_ACCOUNT']}.blob.core.windows.net", identity)
container = blobs.get_container_client("csv")
tmp = tempfile.mkdtemp(prefix="bkp-")
manifest = {"stamp": STAMP, "schema_version": SCHEMA_VERSION,
            "exported_at": datetime.now(timezone.utc).isoformat(), "tables": []}


QUOTE = {"sql": "[{}]", "postgres": '"{}"', "mysql": "`{}`"}


def cell(value):
    if value is None:
        return ""
    if isinstance(value, (bytes, bytearray)):
        return value.hex()
    if isinstance(value, (dict, list)):
        return json.dumps(value, separators=(",", ":"), sort_keys=True)
    return value


def finish(source, name, path, columns, rows):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    blob = f"{STAMP}/{source}/{name}.csv.gz"
    with open(path, "rb") as handle:
        container.upload_blob(blob, handle, overwrite=True, max_concurrency=4)
    os.remove(path)
    manifest["tables"].append({"source": source, "table": name, "columns": columns, "rows": rows,
                               "sha256": digest.hexdigest(), "blob": blob,
                               "bytes": container.get_blob_client(blob).get_blob_properties().size})
    print(f"{source}.{name}: {rows} rows", flush=True)


def export_sql_engine(source, engine):
    schema = "public" if source == "postgres" else None
    for name in sorted(inspect(engine).get_table_names(schema=schema)):
        path = os.path.join(tmp, f"{source}-{name}.csv.gz")
        rows = 0
        with engine.connect().execution_options(stream_results=True) as conn, \
                gzip.open(path, "wt", newline="", encoding="utf-8") as out:
            result = conn.execute(text("SELECT * FROM " + QUOTE[source].format(name)))
            columns = list(result.keys())
            writer = csv.writer(out)
            writer.writerow(columns)
            for row in result:
                writer.writerow([cell(v) for v in row])
                rows += 1
        finish(source, name, path, columns, rows)


def export_cosmos():
    from azure.cosmos import CosmosClient
    database = CosmosClient(os.environ["COSMOS_ENDPOINT"], identity).get_database_client(os.environ["COSMOS_DATABASE"])
    for item in database.list_containers():
        name = item["id"]
        documents = list(database.get_container_client(name).read_all_items())
        columns = sorted({k for d in documents for k in d if not k.startswith("_")})
        path = os.path.join(tmp, f"cosmos-{name}.csv.gz")
        with gzip.open(path, "wt", newline="", encoding="utf-8") as out:
            writer = csv.writer(out)
            writer.writerow(columns)
            for d in documents:
                # JSON-encode every value so types round-trip exactly on restore
                writer.writerow([json.dumps(d[c], sort_keys=True) if c in d else "" for c in columns])
        finish("cosmos", name, path, columns, len(documents))


if "sql" in SOURCES:
    export_sql_engine("sql", relational_engine("orders", identity))
if "postgres" in SOURCES:
    export_sql_engine("postgres", relational_engine("profile", identity))
if "mysql" in SOURCES:
    export_sql_engine("mysql", relational_engine("history", identity))
if "cosmos" in SOURCES:
    export_cosmos()

container.upload_blob(f"{STAMP}/manifest.json", json.dumps(manifest, indent=2), overwrite=True)
print("manifest", f"{STAMP}/manifest.json", "tables", len(manifest["tables"]))
