#!/bin/sh
# Control script for Hospital UDP Emergency Instruction Receiver (/lab/app/udp-ctl.sh)
set -e

APP_DIR="/lab/app"
STATE_DIR="$APP_DIR/state"
LOG_DIR="$APP_DIR/logs"
PID_FILE="/run/emergency-udp-receiver.pid"
DB_FILE="$STATE_DIR/udp_receiver.db"
SENDER_DB_FILE="$STATE_DIR/udp_sender.db"
LOG_FILE="$LOG_DIR/udp_receiver.log"
PORT="9200"

mkdir -p "$STATE_DIR" "$LOG_DIR"

HOST_SHORT="$(hostname)"
case "$HOST_SHORT" in
    HTTPclient)  RECEIVER_NAME="hospital-a.emergency.test" ;;
    HTTPclientB) RECEIVER_NAME="node.hospital-b.emergency.test" ;;
    WebServer)   RECEIVER_NAME="center.emergency.test" ;;
    *)           RECEIVER_NAME="${HOST_SHORT}.emergency.test" ;;
esac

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
        echo "UDP Receiver already running (pid=$(cat "$PID_FILE")) as $RECEIVER_NAME:$PORT."
        return 0
    fi
    rm -f "$PID_FILE"
    nohup python3 "$APP_DIR/udp_receiver.py" \
        --bind 0.0.0.0 \
        --port "$PORT" \
        --receiver-name "$RECEIVER_NAME" \
        --db "$DB_FILE" \
        --log "$LOG_FILE" \
        --state-dir "$STATE_DIR" \
        >/dev/null 2>&1 &
    pid=$!
    echo "$pid" > "$PID_FILE"
    sleep 0.4
    if kill -0 "$pid" 2>/dev/null; then
        echo "UDP Receiver started on $HOST_SHORT ($RECEIVER_NAME:$PORT, pid=$pid)."
    else
        echo "ERROR: UDP Receiver failed to start! Check $LOG_FILE." >&2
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
        echo "UDP Receiver stopped (pid=$pid)."
    else
        pkill -TERM -f "udp_receiver.py" 2>/dev/null || true
        rm -f "$PID_FILE"
        echo "UDP Receiver stopped."
    fi
}

case "${1:-status}" in
    start)
        start_srv
        ;;
    stop)
        stop_srv
        ;;
    restart)
        stop_srv
        start_srv
        ;;
    status)
        if is_running; then
            echo "UDP Receiver RUNNING (pid=$(cat "$PID_FILE")) on $HOST_SHORT ($RECEIVER_NAME:$PORT)"
            ss -lnup 2>/dev/null | grep ":$PORT" || true
        else
            echo "UDP Receiver STOPPED on $HOST_SHORT"
            exit 1
        fi
        ;;
    arm-drop-first-instruction)
        touch "$STATE_DIR/udp_fault_drop_first_inst"
        echo "ARMED one-shot fault (Scenario 7): next incoming UDP INSTRUCTION will be ignored (not processed, no ACK)."
        ;;
    arm-drop-first-ack)
        touch "$STATE_DIR/udp_fault_drop_first_ack"
        echo "ARMED one-shot fault (Scenario 8): next UDP INSTRUCTION will execute ONCE, first ACK suppressed."
        ;;
    arm-delay-ack)
        sec="${2:-2.2}"
        echo "$sec" > "$STATE_DIR/udp_fault_delay_ack"
        echo "ARMED one-shot fault (Scenario 9): next UDP INSTRUCTION_ACK will be delayed by ${sec}s."
        ;;
    clear-faults)
        rm -f "$STATE_DIR/udp_fault_drop_first_inst" "$STATE_DIR/udp_fault_drop_first_ack" "$STATE_DIR/udp_fault_delay_ack"
        echo "Cleared all armed UDP receiver fault triggers."
        ;;
    dump-db)
        echo "=== received_alerts ($RECEIVER_NAME) ==="
        sqlite3 -header -column "$DB_FILE" "SELECT alert_id, incident_id, priority, execution_count AS execs, duplicate_hits AS dups, first_seen_at FROM received_alerts ORDER BY first_seen_at;" 2>/dev/null || echo "(empty)"
        ;;
    reset-db)
        was_up=0
        if is_running; then
            was_up=1
            stop_srv
        fi
        rm -f "$DB_FILE" "${DB_FILE}-wal" "${DB_FILE}-shm" \
              "$STATE_DIR/udp_fault_drop_first_inst" "$STATE_DIR/udp_fault_drop_first_ack" "$STATE_DIR/udp_fault_delay_ack"
        echo "Reset UDP receiver SQLite store and cleared fault triggers."
        if [ "$was_up" -eq 1 ]; then
            start_srv
        fi
        ;;
    logs)
        tail -n "${2:-30}" "$LOG_FILE" 2>/dev/null || echo "(no receiver log yet)"
        ;;
    sender-logs)
        tail -n "${2:-30}" "$LOG_DIR/udp_sender.log" 2>/dev/null || echo "(no sender log yet)"
        ;;
    sender-dump-db)
        echo "=== sent_alerts ($HOST_SHORT) ==="
        sqlite3 -header -column "$SENDER_DB_FILE" "SELECT alert_id, incident_id, destination, status, attempts_sent AS attempts, ack_duplicate AS dup_ack, updated_at FROM sent_alerts ORDER BY created_at;" 2>/dev/null || echo "(empty)"
        ;;
    sender-checkpoint-db)
        if [ -f "$SENDER_DB_FILE" ]; then
            sqlite3 "$SENDER_DB_FILE" "PRAGMA wal_checkpoint(TRUNCATE);" >/dev/null 2>&1 || true
            echo "Checkpointed $SENDER_DB_FILE."
        else
            echo "(no sender db)"
        fi
        ;;
    sender-reset-db)
        rm -f "$SENDER_DB_FILE" "${SENDER_DB_FILE}-wal" "${SENDER_DB_FILE}-shm"
        echo "Reset UDP sender SQLite store ($SENDER_DB_FILE)."
        ;;
    *)
        echo "Usage: $0 {start|stop|restart|status|arm-drop-first-instruction|arm-drop-first-ack|arm-delay-ack [sec]|clear-faults|dump-db|reset-db|logs|sender-logs|sender-dump-db|sender-checkpoint-db|sender-reset-db}"
        exit 1
        ;;
esac
