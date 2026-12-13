#!/usr/bin/env bash
set -euo pipefail
umask 077
cd /opt/retail
subscription=${HUB_SUBSCRIPTION_ID:?set HUB_SUBSCRIPTION_ID}
account=nsretailb8fa09func
container=retail-fixture-f714c01f
source=/opt/retail/dataset-generated/retail-v1
destination=/opt/retail/dataset-from-blob/retail-v1
[[ -s "$source/blob-manifest.json" ]] || {
  echo 'Verified dataset generation has not completed; see dataset-generation.log.' >&2
  exit 1
}
az storage account show --subscription "$subscription" -g nsretailb8fa09-private-rg \
  -n "$account" --query '{public:publicNetworkAccess,keys:allowSharedKeyAccess,anonymous:allowBlobPublicAccess}' \
  -o json > dataset-storage-boundaries.json
python3 - <<'PY'
import json
from pathlib import Path
if json.loads(Path("dataset-storage-boundaries.json").read_text()) != {
    "public": "Disabled", "keys": False, "anonymous": False
}:
    raise SystemExit("Private/keyless staging account boundary failed")
PY
az storage container create --subscription "$subscription" --account-name "$account" \
  --name "$container" --public-access off --auth-mode login -o none
az storage blob upload-batch --subscription "$subscription" --account-name "$account" \
  --auth-mode login --destination "$container" --source "$source" \
  --overwrite false --validate-content --no-progress -o none
mkdir -p "$destination"
az storage blob download-batch --subscription "$subscription" --account-name "$account" \
  --auth-mode login --source "$container" --destination "$destination" \
  --overwrite true --no-progress -o none
python3 - <<'PY'
import hashlib
import json
from pathlib import Path
source = Path("/opt/retail/dataset-generated/retail-v1")
target = Path("/opt/retail/dataset-from-blob/retail-v1")
if (source / "blob-manifest.json").read_bytes() != (target / "blob-manifest.json").read_bytes():
    raise SystemExit("Blob manifest changed in transit")
manifest = json.loads((target / "blob-manifest.json").read_text())
for name, expected in manifest["files"].items():
    if name not in {"orders.db", "profile.db", "history.db", "catalog.jsonl", "dataset-spec.json", "manifest.json"}:
        raise SystemExit("Unexpected staged data filename")
    with (target / name).open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    if actual != expected["sha256"] or (target / name).stat().st_size != expected["bytes"]:
        raise SystemExit(f"Blob round-trip verification failed: {name}")
evidence = {"container": "retail-fixture-f714c01f", "account": "nsretailb8fa09func",
            "fingerprint": manifest["fingerprint"], "files": manifest["files"],
            "authentication": "runner managed identity", "private_endpoint": True}
Path("/opt/retail/dataset-blob-staging-evidence.json").write_text(json.dumps(evidence, indent=2))
print("PRIVATE_BLOB_STAGING_ROUNDTRIP_VERIFIED",
      sum(item["bytes"] for item in manifest["files"].values()), "bytes")
PY
chown -R 10001:10001 /opt/retail/dataset-from-blob
