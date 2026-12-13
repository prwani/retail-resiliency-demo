"""Download one backup stamp from blob to a local directory (runner, managed identity).

Usage (in the retail image): backup-fetch.py <csv|db-native> <stamp|latest> <local dir>
"""
import os, sys

from azure.storage.blob import BlobServiceClient

from retail.cloud import credential

name, stamp, target = sys.argv[1:4]
container = BlobServiceClient(f"https://{os.environ['BACKUP_ACCOUNT']}.blob.core.windows.net", credential()).get_container_client(name)
if stamp == "latest":
    stamp = sorted({b.name.split("/")[0] for b in container.list_blobs() if b.name.endswith("/manifest.json")})[-1]
for blob in container.list_blobs(name_starts_with=stamp + "/"):
    path = os.path.join(target, os.path.relpath(blob.name, stamp))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as out:
        container.download_blob(blob.name).readinto(out)
    print(blob.name, blob.size)
