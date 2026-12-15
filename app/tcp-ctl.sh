#!/bin/sh
# Control script for TCP Emergency Incident Server (/lab/app/tcp-ctl.sh)
set -e

APP_DIR="/lab/app"
STATE_DIR="$APP_DIR/state"
LOG_DIR="$APP_DIR/logs"
PID_FILE="/run/incident-tcp-server.pid"
DB_FILE="$STATE_DIR/incidents.db"
LOG_FILE="$LOG_DIR/tcp_server.log"
PORT="9100"

mkdir -p "$STATE_DIR" "$LOG_DIR"

is_running() {
    if [ -f "$PID_FILE" ]; then
        pid=$(cat "$PID_FILE" 2>/dev/null || true)
        if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
            return 0
        fi
    fi
    return 1
}

start_srv() {
    if is_running; then
        echo "TCP Incident Server already running (pid=$(cat "$PID_FILE")) on port $PORT."
        return 0
    fi
    rm -f "$PID_FILE"
    nohup python3 "$APP_DIR/tcp_server.py" \
        --bind 0.0.0.0 \
        --port "$PORT" \
        --db "$DB_FILE" \
        --log "$LOG_FILE" \
        --state-dir "$STATE_DIR" \
        --name "$(hostname)" \
        >/dev/null 2>&1 &
    pid=$!
    echo "$pid" > "$PID_FILE"
    sleep 0.5
    if kill -0 "$pid" 2>/dev/null; then
        echo "TCP Incident Server started on $(hostname):$PORT (pid=$pid, db=$DB_FILE)."
    else
        echo "ERROR: TCP Incident Server failed to start! Check $LOG_FILE." >&2
        exit 1
    fi
}

stop_srv() {
    if is_running; then
        pid=$(cat "$PID_FILE")
        kill -TERM "$pid" 2>/dev/null || true
        i=0
        while kill -0 "$pid" 2>/dev/null && [ "$i" -lt 20 ]; do
            sleep 0.1
            i=$((i + 1))
        done
        kill -9 "$pid" 2>/dev/null || true
        rm -f "$PID_FILE"
        echo "TCP Incident Server stopped gracefully (pid=$pid)."
    else
        pkill -TERM -f "tcp_server.py" 2>/dev/null || true
        rm -f "$PID_FILE"
        echo "TCP Incident Server stopped."
    fi
}

kill_hard() {
    if is_running; then
        pid=$(cat "$PID_FILE")
        kill -9 "$pid" 2>/dev/null || true
        rm -f "$PID_FILE"
        echo "TCP Incident Server KILLED abruptly with SIGKILL (pid=$pid) for Scenario 6 crash test."
    else
        pkill -9 -f "tcp_server.py" 2>/dev/null || true
        rm -f "$PID_FILE"
        echo "TCP Incident Server SIGKILL sent."
    fi
}

case "${1:-status}" in
    start)
        start_srv
        ;;
    stop)
        stop_srv
        ;;
    kill-hard)
        kill_hard
        ;;
    restart)
        stop_srv
        start_srv
        ;;
    status)
        if is_running; then
            echo "TCP Incident Server RUNNING (pid=$(cat "$PID_FILE")) on $(hostname):$PORT"
            ss -lntp 2>/dev/null | grep ":$PORT" || true
        else
            echo "TCP Incident Server STOPPED on $(hostname)"
            exit 1
        fi
        ;;
    arm-drop-before-ack)
        touch "$STATE_DIR/fault_drop_before_ack"
        echo "ARMED one-shot fault: server will commit to SQLite then reset TCP BEFORE sending App ACK."
        ;;
    arm-delay-ack)
        sec="${2:-5.5}"
        echo "$sec" > "$STATE_DIR/fault_delay_ack"
        echo "ARMED one-shot fault: server will delay App ACK by ${sec}s after commit."
        ;;
    clear-faults)
        rm -f "$STATE_DIR/fault_drop_before_ack" "$STATE_DIR/fault_delay_ack"
        echo "Cleared all armed TCP server fault triggers."
        ;;
    dump-db)
        echo "=== incidents ==="
        sqlite3 -header -column "$DB_FILE" "SELECT incident_id, origin, category, priority, status, updated_at FROM incidents ORDER BY created_at;" 2>/dev/null || echo "(empty)"
        echo "=== processed_requests ==="
        sqlite3 -header -column "$DB_FILE" "SELECT request_id, operation, substr(payload_hash,1,12) AS hash, created_at FROM processed_requests ORDER BY created_at;" 2>/dev/null || echo "(empty)"
        ;;
    checkpoint-db)
        if [ -f "$DB_FILE" ]; then
            sqlite3 "$DB_FILE" "PRAGMA wal_checkpoint(TRUNCATE);"
            echo "Checkpointed SQLite WAL into $DB_FILE."
        else
            echo "No database file at $DB_FILE."
        fi
        ;;
    reset-db)
        was_up=0
        if is_running; then
            was_up=1
            stop_srv
        fi
        rm -f "$DB_FILE" "${DB_FILE}-wal" "${DB_FILE}-shm" "$STATE_DIR/fault_drop_before_ack" "$STATE_DIR/fault_delay_ack"
        echo "Reset SQLite database and cleared fault triggers."
        if [ "$was_up" -eq 1 ]; then
            start_srv
        fi
        ;;
    logs)
        tail -n "${2:-30}" "$LOG_FILE" 2>/dev/null || echo "(no server log yet)"
        ;;
    *)
        echo "Usage: $0 {start|stop|kill-hard|restart|status|arm-drop-before-ack|arm-delay-ack [sec]|clear-faults|dump-db|checkpoint-db|reset-db|logs [n]}"
        exit 1
        ;;
esac
