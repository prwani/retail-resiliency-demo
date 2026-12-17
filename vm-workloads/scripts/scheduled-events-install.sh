#!/bin/bash
# Run Command body for Linux VMs: installs the scheduled-events poller as a systemd service. Idempotent.
# __POLLER_B64__ and __APPROVE__ are replaced by Bicep (vm-scheduled-events.bicep).
set -euo pipefail
install -d -m 0755 /opt/scheduled-events
echo '__POLLER_B64__' | base64 -d > /opt/scheduled-events/poller.py
chmod 0755 /opt/scheduled-events/poller.py
EXTRA=""
if [ "__APPROVE__" = "true" ]; then EXTRA=" --approve-early"; fi
cat > /etc/systemd/system/azscheduledevents.service <<EOF
[Unit]
Description=Azure Scheduled Events poller
After=network-online.target

[Service]
ExecStart=/usr/bin/python3 /opt/scheduled-events/poller.py${EXTRA}
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now azscheduledevents.service
sleep 5
echo "service=$(systemctl is-active azscheduledevents.service)"
