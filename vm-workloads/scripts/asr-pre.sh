#!/bin/bash
# ASR app-consistent snapshot, pre-script: flush PostgreSQL and freeze the data volume.
# A watchdog thaws after 30 s no matter what, so a missed post-script cannot stall the database.
sudo -u postgres psql -qAt -c "CHECKPOINT;" || exit 1
fsfreeze -f /pgdata || exit 1
( sleep 30; fsfreeze -u /pgdata 2>/dev/null ) &
exit 0
