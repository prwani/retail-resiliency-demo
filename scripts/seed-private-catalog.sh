#!/usr/bin/env bash
set -euo pipefail
[[ "${1:-}" == "--confirm-synthetic-seed" ]] || {
  echo "Explicit --confirm-synthetic-seed is required." >&2
  exit 2
}
subscription=${HUB_SUBSCRIPTION_ID:?set HUB_SUBSCRIPTION_ID}
group=nsretailb8fa09-private-rg
account=nsretailb8fa09-catalog
principal=${RETAIL_RUNNER_PRINCIPAL_ID:?set RETAIL_RUNNER_PRINCIPAL_ID}
assignment=${RETAIL_SEED_ASSIGNMENT_ID:?set RETAIL_SEED_ASSIGNMENT_ID}
resource="/subscriptions/$subscription/resourceGroups/$group/providers/Microsoft.DocumentDB/databaseAccounts/$account"
cleanup() {
  az cosmosdb sql role assignment delete --subscription "$subscription" \
    --resource-group "$group" --account-name "$account" \
    --role-assignment-id "$assignment" --yes --output none
}
az cosmosdb sql role assignment create --subscription "$subscription" \
  --resource-group "$group" --account-name "$account" \
  --role-assignment-id "$assignment" --principal-id "$principal" \
  --role-definition-id "$resource/sqlRoleDefinitions/00000000-0000-0000-0000-000000000002" \
  --scope "$resource/dbs/retail/colls/products" --output none
trap cleanup EXIT
docker run --rm --network host --entrypoint python \
  --env COSMOS_ENDPOINT="https://$account.documents.azure.com:443/" \
  --env COSMOS_DATABASE=retail \
  nsretailb8fa09acr.azurecr.io/retail-orders:lab20261127 -c '
import time
from azure.cosmos.exceptions import CosmosHttpResponseError
from azure.identity import ManagedIdentityCredential
from retail.cloud import CosmosCatalog
from retail.storage import PRODUCTS
identity = ManagedIdentityCredential()
for attempt in range(8):
    try:
        catalog = CosmosCatalog(identity)
        for row in PRODUCTS:
            catalog.container.upsert_item(dict(zip(
                ["id", "name", "description", "category", "price_cents", "stock", "art"], row)))
        observed = catalog.descriptions([row[0] for row in PRODUCTS])
        assert set(observed) == {row[0] for row in PRODUCTS}
        print("PRIVATE_COSMOS_SYNTHETIC_SEED_VERIFIED", len(observed))
        break
    except CosmosHttpResponseError as error:
        if error.status_code != 403 or attempt == 7:
            raise
        print("Waiting for scoped initializer-role propagation (403).", flush=True)
        time.sleep(15)
'
cleanup
trap - EXIT
echo "TEMPORARY_COSMOS_WRITER_REMOVED; serving catalog identity remains read-only"
