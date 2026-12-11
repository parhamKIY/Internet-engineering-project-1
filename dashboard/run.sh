#!/bin/sh
# Portable MedNet Ops dashboard launcher on GNS3 VM
pkill -f "/home/gns3/ie-p1-dashboard/server.py" 2>/dev/null || true
for i in 1 2 3 4 5 6 7 8 9 10; do
    pgrep -f "/home/gns3/ie-p1-dashboard/server.py" >/dev/null 2>&1 || break
    sleep 0.2
done

if [ -f "$HOME/.config/ie-p1-dashboard.env" ]; then
    set -a
    . "$HOME/.config/ie-p1-dashboard.env"
    set +a
fi

PY=""
for cand in \
    /home/gns3/.venv/gns3server-venv/bin/python3 \
    /usr/share/gns3/gns3-server/bin/python3 \
    /usr/bin/python3 \
    "$(command -v python3 2>/dev/null || true)"; do
    if [ -n "$cand" ] && [ -x "$cand" ] && "$cand" -c "import aiohttp" >/dev/null 2>&1; then
        PY="$cand"
        break
    fi
done

if [ -z "$PY" ]; then
    echo "ERROR: Could not find a python3 with aiohttp installed on GNS3 VM." >&2
    exit 1
fi

exec "$PY" /home/gns3/ie-p1-dashboard/server.py
