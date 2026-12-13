#!/usr/bin/env bash
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq ca-certificates curl gnupg unzip python3 python3-venv git jq
install -m 0755 -d /etc/apt/keyrings
curl --fail --silent --show-error https://packages.microsoft.com/keys/microsoft.asc |
  gpg --dearmor --yes -o /etc/apt/keyrings/microsoft.gpg
echo "deb [arch=amd64 signed-by=/etc/apt/keyrings/microsoft.gpg] https://packages.microsoft.com/repos/azure-cli/ noble main" > /etc/apt/sources.list.d/azure-cli.list
curl --fail --silent --show-error https://apt.releases.hashicorp.com/gpg |
  gpg --dearmor --yes -o /etc/apt/keyrings/hashicorp.gpg
echo "deb [arch=amd64 signed-by=/etc/apt/keyrings/hashicorp.gpg] https://apt.releases.hashicorp.com noble main" > /etc/apt/sources.list.d/hashicorp.list
apt-get update -qq
apt-get install -y -qq azure-cli terraform
mkdir -p /opt/retail
chmod 700 /opt/retail
az login --identity --allow-no-subscriptions --output none
az account set --subscription ${HUB_SUBSCRIPTION_ID:?set HUB_SUBSCRIPTION_ID}
getent ahostsv4 nsretailb8fa09state.blob.core.windows.net
az storage container show --account-name nsretailb8fa09state --name tfstate \
  --auth-mode login --query name --output tsv
terraform version
