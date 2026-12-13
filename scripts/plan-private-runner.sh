#!/usr/bin/env bash
set -euo pipefail
umask 077
az login --identity --allow-no-subscriptions --output none
az account set --subscription ${HUB_SUBSCRIPTION_ID:?set HUB_SUBSCRIPTION_ID}
export ARM_USE_MSI=true
export ARM_SUBSCRIPTION_ID=${HUB_SUBSCRIPTION_ID:?set HUB_SUBSCRIPTION_ID}
export ARM_TENANT_ID=${AZURE_TENANT_ID:?set AZURE_TENANT_ID}
cd /opt/retail/infra
terraform init -input=false -no-color \
  -backend-config=subscription_id="$ARM_SUBSCRIPTION_ID" \
  -backend-config=tenant_id="$ARM_TENANT_ID" \
  -backend-config=resource_group_name=nsretailb8fa09-state-rg \
  -backend-config=storage_account_name=nsretailb8fa09state \
  -backend-config=container_name=tfstate \
  -backend-config=key=retail-private.tfstate \
  -backend-config=use_azuread_auth=true \
  -backend-config=use_msi=true > /opt/retail/init.log 2>&1
terraform state list > /opt/retail/state-addresses.txt
if ! grep -qx azurerm_resource_group.retail /opt/retail/state-addresses.txt; then
  terraform import -input=false -no-color azurerm_resource_group.retail \
    "/subscriptions/$ARM_SUBSCRIPTION_ID/resourceGroups/nsretailb8fa09-private-rg" \
    > /opt/retail/import.log 2>&1
fi
terraform validate -no-color
if ! terraform plan -input=false -no-color -out=/opt/retail/private.tfplan > /opt/retail/plan.log 2>&1; then
  tail -n 60 /opt/retail/plan.log
  exit 1
fi
terraform show -json /opt/retail/private.tfplan > /opt/retail/plan.json
python3 - <<'PY'
import collections,json
with open('/opt/retail/plan.json') as stream:
    plan=json.load(stream)
changes=plan.get('resource_changes',[])
print('Resource actions:',dict(collections.Counter(','.join(x['change']['actions']) for x in changes)))
print('Resource types:',dict(collections.Counter(x['type'] for x in changes if x['change']['actions']!=['no-op'])))
if any('delete' in item['change']['actions'] for item in changes):
    raise SystemExit('Deletion/replacement is not approved.')
PY
sha256sum /opt/retail/private.tfplan
echo 'PRIVATE_PLAN_READY; no apply performed.'
