#!/bin/bash
# ASR app-consistent snapshot, post-script: thaw the data volume.
fsfreeze -u /pgdata 2>/dev/null
exit 0
