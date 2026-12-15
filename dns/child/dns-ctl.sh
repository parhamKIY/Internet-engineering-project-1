#!/bin/sh
set -eu

CONF="/lab/dns/named.conf"
ZONE="/lab/dns/db.hospital-b.emergency.test"
LOG="/tmp/named-child.log"

ensure_perms() {
    mkdir -p /run/named /var/cache/bind
    chown -R bind:bind /run/named /var/cache/bind
    touch "$LOG"
    chown bind:bind "$LOG"
}

case "${1:-status}" in
    start)
        ensure_perms
        named-checkconf "$CONF"
        named-checkzone hospital-b.emergency.test "$ZONE" >/dev/null
        if pgrep -x named >/dev/null 2>&1; then
            echo "Child BIND9 (named) is already running."
        else
            /usr/sbin/named -u bind -4 -c "$CONF"
            sleep 0.4
            echo "Child BIND9 (named) started on 10.40.0.36:53."
        fi
        ;;
    stop)
        if pgrep -x named >/dev/null 2>&1; then
            rndc stop 2>/dev/null || pkill -x named || true
            sleep 0.3
            echo "Child BIND9 (named) stopped."
        else
            echo "Child BIND9 (named) is already stopped."
        fi
        ;;
    restart)
        "$0" stop
        "$0" start
        ;;
    status)
        if pgrep -x named >/dev/null 2>&1; then
            echo "Child BIND9 (named): RUNNING (PID $(pgrep -x named))"
            ss -lunp | grep ':53 ' || true
        else
            echo "Child BIND9 (named): STOPPED"
        fi
        ;;
    reload)
        named-checkzone hospital-b.emergency.test "$ZONE"
        rndc reload hospital-b.emergency.test
        ;;
    *)
        echo "Usage: $0 {start|stop|restart|status|reload}"
        exit 1
        ;;
esac
