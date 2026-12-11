#!/bin/sh
# Clean stale Docker containers or uBridge bridges on GNS3 VM before launching GNS3 GUI
RUNNING_DOCKER="$(docker ps -q 2>/dev/null || true)"
if [ -n "$RUNNING_DOCKER" ] || pgrep -x ubridge >/dev/null 2>&1 || pgrep -x vpcs >/dev/null 2>&1; then
    echo "[VM] Stale containers or uBridge bridges detected -> restarting gns3 service..."
    sudo -n systemctl restart gns3 2>/dev/null || sudo systemctl restart gns3
    sleep 1
else
    echo "[VM] Compute state is already clean."
fi
