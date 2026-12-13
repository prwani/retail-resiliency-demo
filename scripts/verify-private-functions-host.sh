#!/usr/bin/env bash
set -euo pipefail
cd /opt/retail
docker run -i --rm --network host --read-only --tmpfs /tmp:rw,noexec,nosuid,size=32m \
  --cap-drop ALL --security-opt no-new-privileges -e HUB_SUBSCRIPTION_ID -e FUNCTIONS_IDENTITY_CLIENT_ID --entrypoint python \
  nsretailb8fa09acr.azurecr.io/retail-orders@sha256:c75b58fd75345061180d6187230d1c1ec5667c6a9884e2f1cb2d1d3330c82c87 \
  - <<'PY'
import json
import os
import urllib.request
from azure.identity import ManagedIdentityCredential

token = ManagedIdentityCredential().get_token("https://management.azure.com/.default").token
site = ("https://management.azure.com/subscriptions/" + os.environ["HUB_SUBSCRIPTION_ID"] + "/"
        "resourceGroups/nsretailb8fa09-private-rg/providers/Microsoft.Web/sites/"
        "nsretailb8fa09-fulfillment")

def arm_post(path):
    request = urllib.request.Request(
        site + path + "?api-version=2024-04-01", data=b"{}",
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)

settings = arm_post("/config/appsettings/list")["properties"]
if "AzureWebJobsStorage" in settings:
    raise RuntimeError("Base host-storage connection still overrides the identity configuration")
expected = {
    "AzureWebJobsStorage__accountName": "nsretailb8fa09func",
    "AzureWebJobsStorage__credential": "managedidentity",
    "AzureWebJobsStorage__clientId": os.environ["FUNCTIONS_IDENTITY_CLIENT_ID"],
}
if any(settings.get(key) != value for key, value in expected.items()):
    raise RuntimeError("Host-storage managed-identity boundary differs")
key = arm_post("/host/default/listkeys")["masterKey"]

def host_get(path):
    request = urllib.request.Request(
        "https://nsretailb8fa09-fulfillment.azurewebsites.net/admin/" + path,
        headers={"x-functions-key": key})
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)

status = host_get("host/status")
if status.get("state") != "Running":
    raise RuntimeError("Private Functions host is not Running")
functions = host_get("functions")
if {function["name"] for function in functions} != {"publish_outbox", "fulfill_order"}:
    raise RuntimeError("Live host does not expose exactly the two expected functions")
flags = {settings.get("AzureWebJobs." + name + ".Disabled") for name in ("publish_outbox", "fulfill_order")}
if len(flags) != 1 or not flags <= {"true", "false"}:
    raise RuntimeError("Trigger activation flags differ or are invalid")
print("PRIVATE_FUNCTIONS_HOST_RUNNING", status.get("version"),
      "live_functions=" + ",".join(sorted(function["name"] for function in functions)),
      "triggers_disabled=" + next(iter(flags)))
PY
