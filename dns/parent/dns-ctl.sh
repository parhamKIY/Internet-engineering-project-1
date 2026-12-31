#!/bin/sh
set -eu

CONF="/lab/dns/named.conf"
ZONE="/lab/dns/db.emergency.test"
LOG="/tmp/named-parent.log"

ensure_perms() {
    mkdir -p /run/named /var/cache/bind
    chown -R bind:bind /run/named /var/cache/bind
    touch "$LOG"
    chown bind:bind "$LOG"
}

bump_serial() {
    python3 - "$ZONE" <<'PY'
import re, sys
from pathlib import Path
p = Path(sys.argv[1])
txt = p.read_text(encoding="utf-8")
def inc(m):
    return f"{m.group(1)}{int(m.group(2)) + 1}{m.group(3)}"
new_txt, count = re.subn(r"(\s+)(\d{10})(\s*;\s*Serial)", inc, txt, count=1)
if count != 1:
    raise SystemExit("Could not find 10-digit Serial line in zone file")
p.write_text(new_txt, encoding="utf-8")
PY
}

reload_zone() {
    named-checkzone emergency.test "$ZONE"
    if pgrep -x named >/dev/null 2>&1; then
        rndc reload emergency.test
    else
        echo "named is not running; zone validated and saved."
    fi
}

case "${1:-status}" in
    start)
        ensure_perms
        named-checkconf "$CONF"
        named-checkzone emergency.test "$ZONE" >/dev/null
        if pgrep -x named >/dev/null 2>&1; then
            echo "Parent BIND9 (named) is already running."
        else
            /usr/sbin/named -u bind -4 -c "$CONF"
            sleep 0.4
            echo "Parent BIND9 (named) started on 10.40.0.58:53."
        fi
        ;;
    stop)
        if pgrep -x named >/dev/null 2>&1; then
            rndc stop 2>/dev/null || pkill -x named || true
            sleep 0.3
            echo "Parent BIND9 (named) stopped."
        else
            echo "Parent BIND9 (named) is already stopped."
        fi
        ;;
    restart)
        "$0" stop
        "$0" start
        ;;
    status)
        if pgrep -x named >/dev/null 2>&1; then
            echo "Parent BIND9 (named): RUNNING (PID $(pgrep -x named))"
            ss -lunp | grep ':53 ' || true
        else
            echo "Parent BIND9 (named): STOPPED"
        fi
        ;;
    reload)
        bump_serial
        reload_zone
        ;;
    # === [IE_P2 Sec 12.2 & 13.2] DNS Service Migration Switch (dispatch CNAME -> Backup / Primary) ===
    switch-to-backup)
        sed -i 's/^dispatch[[:space:]]\+30[[:space:]]\+IN[[:space:]]\+CNAME.*/dispatch        30  IN  CNAME   backup.hospital-b.emergency.test./' "$ZONE"
        bump_serial
        reload_zone
        echo "dispatch.emergency.test -> backup.hospital-b.emergency.test."
        ;;
    switch-to-primary)
        sed -i 's/^dispatch[[:space:]]\+30[[:space:]]\+IN[[:space:]]\+CNAME.*/dispatch        30  IN  CNAME   center.emergency.test./' "$ZONE"
        bump_serial
        reload_zone
        echo "dispatch.emergency.test -> center.emergency.test."
        ;;
    # === [/IE_P2 Sec 12.2 & 13.2] ===

    # === [IE_P2 Sec 5.6 & 11.12] Independent TTL Experiment Hooks (CNAME=30s vs A=90s) ===
    ttl-cname-alt)
        sed -i 's/^ttl-alias[[:space:]]\+30[[:space:]]\+IN[[:space:]]\+CNAME.*/ttl-alias       30  IN  CNAME   ttl-alt.emergency.test./' "$ZONE"
        bump_serial
        reload_zone
        echo "ttl-alias -> ttl-alt.emergency.test. (10.40.0.4)"
        ;;
    ttl-a-change)
        NEW_IP="${2:-10.40.0.62}"
        sed -i "s/^ttl-target[[:space:]]\+90[[:space:]]\+IN[[:space:]]\+A.*/ttl-target      90  IN  A       ${NEW_IP}/" "$ZONE"
        bump_serial
        reload_zone
        echo "ttl-target -> ${NEW_IP}"
        ;;
    ttl-reset)
        sed -i 's/^ttl-alias[[:space:]]\+30[[:space:]]\+IN[[:space:]]\+CNAME.*/ttl-alias       30  IN  CNAME   ttl-target.emergency.test./' "$ZONE"
        sed -i 's/^ttl-target[[:space:]]\+90[[:space:]]\+IN[[:space:]]\+A.*/ttl-target      90  IN  A       10.40.0.58/' "$ZONE"
        bump_serial
        reload_zone
        echo "TTL test records reset (ttl-alias -> ttl-target -> 10.40.0.58)"
        ;;
    # === [/IE_P2 Sec 5.6 & 11.12] ===

    # === [IE_P2 Sec 5.7 & 11.13] Negative Caching Test Hooks (add/remove record after NXDOMAIN) ===
    neg-add)
        NAME="${2:-negtest}"
        IP="${3:-10.40.0.60}"
        grep -v "^${NAME}[[:space:]]" "$ZONE" > "${ZONE}.tmp"
        printf "%-15s 90  IN  A       %s\n" "$NAME" "$IP" >> "${ZONE}.tmp"
        mv "${ZONE}.tmp" "$ZONE"
        bump_serial
        reload_zone
        echo "Added ${NAME}.emergency.test -> ${IP}"
        ;;
    neg-del)
        NAME="${2:-negtest}"
        grep -v "^${NAME}[[:space:]]" "$ZONE" > "${ZONE}.tmp"
        mv "${ZONE}.tmp" "$ZONE"
        bump_serial
        reload_zone
        echo "Removed ${NAME}.emergency.test"
        ;;
    # === [/IE_P2 Sec 5.7 & 11.13] ===
    *)
        echo "Usage: $0 {start|stop|restart|status|reload|switch-to-backup|switch-to-primary|ttl-cname-alt|ttl-a-change [ip]|ttl-reset|neg-add [name] [ip]|neg-del [name]}"
        exit 1
        ;;
esac
