"""Add Cosmos JSONL and upload the native dump directory to the db-native container.

Usage (in the retail image): backup-upload-native.py <local stamp dir>
Environment: BACKUP_ACCOUNT, COSMOS_ENDPOINT, COSMOS_DATABASE.
"""
import hashlib, json, os, sys
from datetime import datetime, timezone

from azure.storage.blob import BlobServiceClient

from retail.cloud import credential

directory = sys.argv[1]
stamp = os.path.basename(directory.rstrip("/"))
identity = credential()
container = BlobServiceClient(f"https://{os.environ['BACKUP_ACCOUNT']}.blob.core.windows.net", identity).get_container_client("db-native")

from azure.cosmos import CosmosClient
database = CosmosClient(os.environ["COSMOS_ENDPOINT"], identity).get_database_client(os.environ["COSMOS_DATABASE"])
for item in database.list_containers():
    path = os.path.join(directory, f"cosmos-{item['id']}.jsonl")
    with open(path, "w", encoding="utf-8") as out:
        for document in database.get_container_client(item["id"]).read_all_items():
            out.write(json.dumps({k: v for k, v in document.items() if not k.startswith("_")}, sort_keys=True) + "\n")

files = []
for name in sorted(os.listdir(directory)):
    path = os.path.join(directory, name)
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    with open(path, "rb") as handle:
        container.upload_blob(f"{stamp}/{name}", handle, overwrite=True, max_concurrency=4)
    files.append({"blob": f"{stamp}/{name}", "bytes": os.path.getsize(path), "sha256": digest.hexdigest()})
    print("uploaded", name, files[-1]["bytes"], flush=True)

container.upload_blob(f"{stamp}/manifest.json", json.dumps(
    {"stamp": stamp, "exported_at": datetime.now(timezone.utc).isoformat(), "files": files}, indent=2), overwrite=True)
