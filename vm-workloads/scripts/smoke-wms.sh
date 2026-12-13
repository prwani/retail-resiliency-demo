#!/bin/bash
# WMS in-guest smoke test. Run on the DB VM (checks data disk, PostgreSQL, grants, replication) or the app VM (checks the API/UI), e.g.:
#   az vm run-command invoke -g <rg> -n <name>-wmsdb  --command-id RunShellScript --scripts @vm-workloads/scripts/smoke-wms.sh --parameters db
#   az vm run-command invoke -g <rg> -n <name>-wmsapp --command-id RunShellScript --scripts @vm-workloads/scripts/smoke-wms.sh --parameters app
# On the standby DB VM use the "standby" role. Exits non-zero on failure.
ROLE=${1:-db}
FAIL=0
ok() { echo "PASS $1"; }
bad() { echo "FAIL $1"; FAIL=1; }
chk() { local n=$1; shift; if "$@" >/dev/null 2>&1; then ok "$n"; else bad "$n"; fi; }

case "$ROLE" in
  db|standby)
    chk "data disk mounted at /pgdata" mountpoint -q /pgdata
    chk "wms-postgres active" systemctl is-active --quiet wms-postgres
    chk "accepting connections" sudo -u postgres pg_isready -h localhost
    if [ "$ROLE" = db ]; then
      chk "not in recovery (primary)" bash -c "[ \"\$(sudo -u postgres psql -tAc 'select pg_is_in_recovery()')\" = f ]"
      chk "wms_app can write (grants)" sudo -u postgres psql -d wms -v ON_ERROR_STOP=1 -c \
        "set role wms_app; begin; insert into movement(sku, location_code, delta, reason) values ('SMOKE','A-01-01',0,'adjustment'); rollback;"
      chk "wms_app can read tables and sequences" sudo -u postgres psql -d wms -v ON_ERROR_STOP=1 -c \
        "set role wms_app; select count(*) from stock; select has_sequence_privilege('wms_app','movement_id_seq','USAGE');"
      chk "ASR pre/post scripts installed" test -x /usr/local/ASR/Scripts/PreScript.sh -a -x /usr/local/ASR/Scripts/PostScript.sh
      N=$(sudo -u postgres psql -tAc "select count(*) from pg_stat_replication where state='streaming'" 2>/dev/null)
      echo "INFO streaming standbys: ${N:-0} (0 is fine until a standby is deployed)"
    else
      chk "in recovery (streaming replica)" bash -c "[ \"\$(sudo -u postgres psql -tAc 'select pg_is_in_recovery()')\" = t ]"
      chk "receiving WAL" bash -c "[ \"\$(sudo -u postgres psql -tAc 'select count(*) from pg_stat_wal_receiver')\" -ge 1 ]"
    fi ;;
  app)
    chk "docker container running" bash -c "docker ps --filter name=wms --filter status=running -q | grep -q ."
    chk "/healthz (DB reachable with wms_app)" curl -sf http://localhost:8080/healthz
    chk "app identity cannot read the replication-password vault (least privilege)" bash -c '
      CID=$(grep -o "CID=[0-9a-f-]*" /usr/local/sbin/wms-app-start.sh | head -1 | cut -d= -f2)
      VAULT=$(grep -o "VAULT=[A-Za-z0-9-]*" /usr/local/sbin/wms-app-start.sh | head -1 | cut -d= -f2 | sed "s/wmskv$/wmsrk/")
      T=$(curl -s -H Metadata:true "http://169.254.169.254/metadata/identity/oauth2/token?api-version=2018-02-01&client_id=${CID}&resource=https://vault.azure.net" | jq -r .access_token)
      [ "$(curl -s -o /dev/null -w "%{http_code}" -H "Authorization: Bearer $T" "https://${VAULT}.vault.azure.net/secrets/wms-db-replication-password?api-version=7.4")" = 403 ]'
    chk "UI served" bash -c "curl -sf http://localhost:8080/ | grep -qi 'Warehouse management'"
    chk "receipt then pick round trip" bash -c '
      H="Content-Type: application/json"
      curl -sf -X POST -H "$H" -d "{\"sku\":\"SMOKE\",\"location_code\":\"A-01-01\",\"quantity\":5}" http://localhost:8080/api/receipts &&
      curl -sf -X POST -H "$H" -d "{\"sku\":\"SMOKE\",\"location_code\":\"A-01-01\",\"quantity\":2}" http://localhost:8080/api/picks &&
      curl -sf http://localhost:8080/api/stock/SMOKE | grep -q "\"total\""' ;;
  *) echo "unknown role $ROLE"; exit 2 ;;
esac
[ "$FAIL" -eq 0 ] && echo "WMS smoke test ($ROLE) passed." || { echo "WMS smoke test ($ROLE) FAILED."; exit 1; }
