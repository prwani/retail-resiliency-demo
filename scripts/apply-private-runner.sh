#!/usr/bin/env bash
set -euo pipefail
umask 077
approved_hash=${1:?Provide the reviewed saved-plan SHA256}
echo "$approved_hash  /opt/retail/private.tfplan" | sha256sum -c -
python3 /opt/retail/scripts/review-private-plan.py > /opt/retail/apply-boundaries.log
az login --identity --allow-no-subscriptions --output none
az account set --subscription ${HUB_SUBSCRIPTION_ID:?set HUB_SUBSCRIPTION_ID}
export ARM_USE_MSI=true
export ARM_SUBSCRIPTION_ID=${HUB_SUBSCRIPTION_ID:?set HUB_SUBSCRIPTION_ID}
export ARM_TENANT_ID=${AZURE_TENANT_ID:?set AZURE_TENANT_ID}
cd /opt/retail/infra
if ! terraform apply -input=false -no-color -parallelism=4 \
  /opt/retail/private.tfplan > /opt/retail/apply.log 2>&1; then
  tail -n 45 /opt/retail/apply.log
  echo "PRIVATE_INFRASTRUCTURE_APPLY_FAILED; state preserved"
  exit 1
fi
terraform output -json > /opt/retail/outputs.json
tail -n 25 /opt/retail/apply.log
echo "PRIVATE_INFRASTRUCTURE_APPLY_COMPLETE; application release not performed"
