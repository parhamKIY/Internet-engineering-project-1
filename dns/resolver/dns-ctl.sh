#!/bin/sh
set -eu

CONF="/lab/dns/unbound.conf"
LOG="/tmp/unbound-resolver.log"

ensure_perms() {
    mkdir -p /var/lib/unbound /run
    chown -R unbound:unbound /var/lib/unbound
    touch "$LOG"
    chown unbound:unbound "$LOG"
}

case "${1:-status}" in
    start)
        ensure_perms
        unbound-checkconf "$CONF"
        if pgrep -x unbound >/dev/null 2>&1; then
            echo "Caching Resolver (unbound) is already running."
        else
            /usr/sbin/unbound -c "$CONF"
            sleep 0.4
            echo "Caching Resolver (unbound) started on 10.40.0.4:53."
        fi
        ;;
    stop)
        if pgrep -x unbound >/dev/null 2>&1; then
            unbound-control -c "$CONF" stop 2>/dev/null || pkill -x unbound || true
            sleep 0.3
            echo "Caching Resolver (unbound) stopped."
        else
            echo "Caching Resolver (unbound) is already stopped."
        fi
        ;;
    restart)
        "$0" stop
        "$0" start
        ;;
    status)
        if pgrep -x unbound >/dev/null 2>&1; then
            echo "Caching Resolver (unbound): RUNNING (PID $(pgrep -x unbound))"
            ss -lunp | grep ':53 ' || true
        else
            echo "Caching Resolver (unbound): STOPPED"
        fi
        ;;
    flush)
        unbound-control -c "$CONF" flush_zone emergency.test
        unbound-control -c "$CONF" flush_infra all
        echo "Flushed emergency.test and infra cache from Unbound."
        ;;
    dump-cache)
        unbound-control -c "$CONF" dump_cache | grep -E "emergency\.test" || echo "(cache empty for emergency.test)"
        ;;
    *)
        echo "Usage: $0 {start|stop|restart|status|flush|dump-cache}"
        exit 1
        ;;
esac
