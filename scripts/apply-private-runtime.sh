#!/usr/bin/env bash
set -euo pipefail
umask 077
approved_hash=${1:?Provide the reviewed runtime saved-plan SHA256}
echo "$approved_hash  /opt/retail/private.tfplan" | sha256sum -c -
cd /opt/retail
scope=${2:-}
case "$scope" in
  "") python3 scripts/review-private-runtime-plan.py ;;
  --enable-mysql-history) python3 scripts/review-private-runtime-plan.py "$scope" ;;
  *) echo "Unapproved runtime scope" >&2; exit 2 ;;
esac
python3 - <<'PY'
import json
import subprocess
from pathlib import Path
root = Path("/opt/retail")
plan = json.loads((root / "plan.json").read_text())
if plan["variables"]["enable_fulfillment"]["value"] and not plan["variables"]["provision_mysql_history"]["value"]:
    staging = json.loads((root / "dataset-blob-staging-evidence.json").read_text())
    if staging["fingerprint"] != "f714c01fa1c1f08b9686594df8a69b6d7dc58318c89bbe3d1ab20853ddaf235b":
        raise ValueError("Unexpected volume baseline")
    for role in ["orders", "profile", "catalog"]:
        lines = (root / f"dataset-load-{role}.log").read_text().splitlines()
        if not lines or lines[-1] != f"PRIVATE_AZURE_DATASET_ROLE_VERIFIED:{role}":
            raise ValueError("Fulfillment requires completed cloud readback for: " + role)
    print("PRIVATE_VOLUME_BASELINE_READBACK_GUARD_PASS")
    subprocess.run(["bash", "scripts/verify-private-functions-host.sh"], check=True)
PY
bash scripts/scan-private-images.sh > runtime-artifact-gate.log 2>&1
grep '^PRIVATE_LAB_ARTIFACT_GATE_PASS' runtime-artifact-gate.log
bash scripts/scan-private-storefront.sh
export ARM_USE_MSI=true
export ARM_SUBSCRIPTION_ID=${HUB_SUBSCRIPTION_ID:?set HUB_SUBSCRIPTION_ID}
export ARM_TENANT_ID=${AZURE_TENANT_ID:?set AZURE_TENANT_ID}
cd infra
if ! terraform apply -input=false -no-color -parallelism=4 \
  /opt/retail/private.tfplan > /opt/retail/runtime-apply.log 2>&1; then
  tail -n 55 /opt/retail/runtime-apply.log
  echo PRIVATE_RUNTIME_APPLY_FAILED
  exit 1
fi
cd /opt/retail
python3 - <<'PY'
import json
import subprocess
from pathlib import Path
plan = json.loads(Path("plan.json").read_text())
if not plan["variables"]["provision_mysql_history"]["value"]:
    command = ["python3", "scripts/reconcile-private-functions-storage.py"]
    if plan["variables"]["enable_fulfillment"]["value"]:
        command.append("--enable-fulfillment")
    subprocess.run(command, check=True)
else:
    print("PRIVATE_HISTORY_SCOPE_FUNCTIONS_UNCHANGED")
PY
cd infra
terraform output -json > /opt/retail/outputs.json
echo PRIVATE_RUNTIME_APPLY_COMPLETE
