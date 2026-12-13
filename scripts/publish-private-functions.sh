#!/usr/bin/env bash
set -euo pipefail
umask 077
cd /opt/retail
echo 'e4d6a115401430d4a14001e740831a08db3d6cfccdd23d6c709bafdaf99fe7c8  retail-functions.zip' |
  sha256sum -c -
getent ahostsv4 nsretailb8fa09-fulfillment.scm.azurewebsites.net
if [[ "${1:-}" == "--verify-existing" && $# -eq 2 ]]; then
  exec python3 scripts/verify-private-functions.py "$2"
fi
[[ $# -eq 0 ]] || { echo 'Unexpected publication arguments' >&2; exit 2; }
if ! az functionapp deployment source config-zip \
  --subscription ${HUB_SUBSCRIPTION_ID:?set HUB_SUBSCRIPTION_ID} \
  --resource-group nsretailb8fa09-private-rg --name nsretailb8fa09-fulfillment \
  --src retail-functions.zip --build-remote false --timeout 600 \
  -o json > functions-publish-result.json 2> functions-publish.log; then
  echo 'PRIVATE_FUNCTIONS_CLI_INCOMPLETE: inspect SCM deployment status before retrying.'
  echo 'Reconcile an uploaded deployment with --verify-existing <deployment-id>.'
  tail -n 12 functions-publish.log | sed -E 's/(sig=)[^& ]+/\1REDACTED/g'
  exit 1
fi
python3 - <<'PY'
import json
from pathlib import Path
result = json.loads(Path("functions-publish-result.json").read_text())
print("FUNCTIONS_DEPLOYMENT_RESULT", {
    key: result.get(key) for key in ["id", "status", "complete", "active", "deploymentId"]
})
if result.get("status") not in [4, "Succeeded", "Success"]:
    raise SystemExit("Package submission is not verified successful publication")
import subprocess
subprocess.run(["python3", "scripts/verify-private-functions.py",
                result.get("id", result.get("deploymentId"))], check=True)
PY
