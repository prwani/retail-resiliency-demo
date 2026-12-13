"""Reconcile an uploaded package against SCM completion and actual ARM function indexing."""
import argparse
import hashlib
import json
import os
import subprocess
import urllib.request
from pathlib import Path
from uuid import UUID


def verify_record(record, functions, deployment_id):
    if (record.get("id") != deployment_id or record.get("status") != 4
            or record.get("complete") is not True or record.get("active") is not True):
        raise ValueError("The exact Functions deployment is not complete and active")
    expected = {"fulfill_order": "serviceBusTrigger", "publish_outbox": "timerTrigger"}
    indexed = {}
    for function in functions:
        properties = function["properties"]
        name = function["name"].rsplit("/", 1)[-1]
        if name in expected:
            bindings = properties["config"]["bindings"]
            if (properties.get("isDisabled") is not True
                    or expected[name] not in {binding["type"] for binding in bindings}):
                raise ValueError("Expected indexed binding with its trigger still disabled: " + name)
            indexed[name] = expected[name]
    if indexed != expected:
        raise ValueError("Both expected functions must actually be indexed")
    return indexed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("deployment_id")
    args = parser.parse_args()
    deployment_id = str(UUID(args.deployment_id))
    expected_hash = "e4d6a115401430d4a14001e740831a08db3d6cfccdd23d6c709bafdaf99fe7c8"
    actual_hash = hashlib.sha256(Path("retail-functions.zip").read_bytes()).hexdigest()
    if actual_hash != expected_hash:
        raise ValueError("Local publication artifact changed")
    token = subprocess.run([
        "az", "account", "get-access-token", "--subscription",
        os.environ["HUB_SUBSCRIPTION_ID"], "--resource", "https://management.azure.com/",
        "--query", "accessToken", "-o", "tsv",
    ], check=True, capture_output=True, text=True).stdout.strip()

    def get(url):
        request = urllib.request.Request(url, headers={"Authorization": "Bearer " + token})
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.load(response)

    record = get("https://nsretailb8fa09-fulfillment.scm.azurewebsites.net/api/deployments/" + deployment_id)
    functions = get("https://management.azure.com/subscriptions/" + os.environ["HUB_SUBSCRIPTION_ID"] + "/"
                    "resourceGroups/nsretailb8fa09-private-rg/providers/Microsoft.Web/sites/"
                    "nsretailb8fa09-fulfillment/functions?api-version=2024-04-01")["value"]
    indexed = verify_record(record, functions, deployment_id)
    receipt = {"status": "Succeeded", "sha256": actual_hash, "deployment_id": deployment_id,
               "verification": "SCM complete/active status 4 and ARM indexed bindings",
               "functions_disabled": indexed}
    Path("functions-publication.json").write_text(json.dumps(receipt, indent=2))
    print("PRIVATE_FUNCTIONS_PACKAGE_PUBLISHED; both indexed triggers remain disabled")


if __name__ == "__main__":
    main()
