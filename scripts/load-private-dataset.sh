#!/usr/bin/env bash
set -euo pipefail
[[ "${1:-}" == "--confirm-synthetic-load" ]] || {
  echo 'Explicit --confirm-synthetic-load required.' >&2; exit 2;
}
role=${2:?Provide orders, profile, history or catalog}
case "$role" in orders|profile|history|catalog) ;; *) echo 'Unapproved load role' >&2; exit 2 ;; esac
cd /opt/retail
root="/opt/retail/load-inputs/$role"
[[ -s dataset-blob-staging-evidence.json && -s "$root/manifest.json" ]]
[[ -s /opt/retail/retail/datasets.py ]]
echo "Starting Blob-sourced, checkpoint-resumable Azure load: $role"
docker run --rm --name "retail-load-$role" --cpus=0.6 --memory=1g \
  --network host --read-only --tmpfs /tmp:rw,noexec,nosuid,size=32m \
  --tmpfs /data:rw,noexec,nosuid,size=8m,uid=10001,gid=10001 \
  --cap-drop ALL --security-opt no-new-privileges \
  -v "$root:/data/input" -v /opt/retail/load-targets.json:/targets.json:ro \
  -v /opt/retail/retail/datasets.py:/app/retail/datasets.py:ro \
  --env POSTGRES_USER=nsretailb8fa09-lab-admins \
  --env MYSQL_USER=nsretailb8fa09-lab-admins \
  --env POSTGRES_SSL_ROOT_CERT=/etc/ssl/certs/ca-certificates.crt \
  --entrypoint python \
  nsretailb8fa09acr.azurecr.io/retail-orders@sha256:c75b58fd75345061180d6187230d1c1ec5667c6a9884e2f1cb2d1d3330c82c87 \
  -u -m retail.datasets load-azure --output /data/input --targets /targets.json \
  --role "$role" --subscription-id ${HUB_SUBSCRIPTION_ID:?set HUB_SUBSCRIPTION_ID} \
  --confirm-azure-write --catalog-writes-per-second 20
echo "PRIVATE_AZURE_DATASET_ROLE_VERIFIED:$role"
