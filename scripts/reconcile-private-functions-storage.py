"""Remove only the obsolete base connection that overrides the approved identity prefix."""
import argparse
import datetime as dt
import json
import os
import subprocess
import urllib.request
from pathlib import Path


SUBSCRIPTION = os.environ["HUB_SUBSCRIPTION_ID"]
SITE = (f"/subscriptions/{SUBSCRIPTION}/resourceGroups/nsretailb8fa09-private-rg/"
        "providers/Microsoft.Web/sites/nsretailb8fa09-fulfillment")


def identity_settings(settings, enable_fulfillment=False):
    expected = {
        "AzureWebJobsStorage__accountName": "nsretailb8fa09func",
        "AzureWebJobsStorage__credential": "managedidentity",
        "AzureWebJobsStorage__clientId": os.environ["FUNCTIONS_IDENTITY_CLIENT_ID"],
        "AzureWebJobs.publish_outbox.Disabled": str(not enable_fulfillment).lower(),
        "AzureWebJobs.fulfill_order.Disabled": str(not enable_fulfillment).lower(),
    }
    if any(settings.get(key) != value for key, value in expected.items()):
        raise ValueError("Host-storage identity or disabled-trigger boundary differs")
    if "AzureWebJobsStorage" in settings:
        fields = dict(part.split("=", 1) for part in settings["AzureWebJobsStorage"].split(";") if "=" in part)
        if fields.get("AccountName") != "nsretailb8fa09func" or "AccountKey" not in fields:
            raise ValueError("Unrecognized base connection; no configuration changed")
    return {key: value for key, value in settings.items() if key != "AzureWebJobsStorage"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--enable-fulfillment", action="store_true")
    args = parser.parse_args()
    token = subprocess.run([
        "az", "account", "get-access-token", "--subscription", SUBSCRIPTION,
        "--resource", "https://management.azure.com/", "--query", "accessToken", "-o", "tsv",
    ], check=True, capture_output=True, text=True).stdout.strip()

    def request(method, path, body=None, etag=None):
        headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
        if etag:
            headers["If-Match"] = etag
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(
            "https://management.azure.com" + SITE + path + "?api-version=2024-04-01",
            data=data, method=method, headers=headers)
        with urllib.request.urlopen(req, timeout=60) as response:
            return json.load(response), response.headers.get("ETag")

    current, etag = request("POST", "/config/appsettings/list", {})
    settings = current["properties"]
    after = identity_settings(settings, args.enable_fulfillment)
    if "AzureWebJobsStorage" not in settings:
        print("PRIVATE_FUNCTIONS_STORAGE_IDENTITY_ALREADY_RECONCILED")
        return
    request("PUT", "/config/appsettings", {"properties": after}, etag=etag)
    observed, _ = request("POST", "/config/appsettings/list", {})
    observed = observed["properties"]
    identity_settings(observed, args.enable_fulfillment)
    if "AzureWebJobsStorage" in observed:
        raise RuntimeError("Host-storage reconciliation did not preserve the required boundary")
    if any(observed.get(key) != value for key, value in after.items()):
        raise RuntimeError("An unrelated app setting changed during reconciliation")
    receipt = {"site": SITE, "removed_setting": "AzureWebJobsStorage",
               "identity_prefix_preserved": True, "both_triggers_disabled": not args.enable_fulfillment,
               "timestamp": dt.datetime.now(dt.timezone.utc).isoformat()}
    Path("/opt/retail/functions-storage-reconciliation.json").write_text(json.dumps(receipt, indent=2))
    print("PRIVATE_FUNCTIONS_STORAGE_IDENTITY_RECONCILED; no keys enabled, requested trigger flags preserved")


if __name__ == "__main__":
    main()
