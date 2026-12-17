# Emergency Incident & Instruction Protocol Specification

**Course:** Internet Engineering — Project 2 (University of Isfahan)  
**Purpose (Section 18):** Concise wire-level specification enabling an evaluator to write an independent client/tester against both the TCP and UDP services without depending on our client CLI.

---

## 1. Service Names, Logical Hosts, and Port Numbers

Clients resolve all endpoints dynamically via the private DNS hierarchy (Caching Resolver at `10.40.0.4:53`). No hardcoded destination IPs are used in normal operation.

| Service / Role | DNS Name(s) | Transport & Port | Host Container (Default IP) |
| --- | --- | --- | --- |
| Primary Incident Management Service | `dispatch.emergency.test` (CNAME → `center.emergency.test`)<br>`reports.emergency.test` (CNAME → `dispatch.emergency.test`) | **TCP / 9100** | `WebServer` (`10.40.0.58`) |
| Backup Incident Management Service | `backup.hospital-b.emergency.test` (`dispatch` CNAME target during migration) | **TCP / 9100** | `HTTPclientB` (`10.40.0.36`) |
| Hospital A UDP Instruction Receiver | `hospital-a.emergency.test` | **UDP / 9200** | `HTTPclient` (`10.40.0.4`) |
| Hospital B UDP Instruction Receiver | `node.hospital-b.emergency.test` | **UDP / 9200** | `HTTPclientB` (`10.40.0.36`) |
| Parent Authoritative DNS (`emergency.test`) | `ns1.emergency.test` | **UDP & TCP / 53** | `WebServer` (`10.40.0.58`) |
| Child Authoritative DNS (`hospital-b.emergency.test`) | `ns1.hospital-b.emergency.test` | **UDP & TCP / 53** | `HTTPclientB` (`10.40.0.36`) |
| Caching DNS Resolver (Unbound) | *(configured in `/etc/resolv.conf`)* | **UDP & TCP / 53** | `HTTPclient` (`10.40.0.4`) |
| External Public Entrypoint *(Bonus 17.1)* | `public.emergency.test` (`A → 198.51.100.1`) | **TCP / 9100** & **UDP / 53** (DNAT) | `R3` (`198.51.100.1`) → `WebServer` (`10.40.0.58:9100`) & Resolver (`10.40.0.4:53`) |

---

## 2. TCP Incident Management Protocol (Port `9100`)

Implemented over pure `socket.SOCK_STREAM` (`app/protocol.py`, `app/tcp_server.py`).

### 2.1 Message Framing (Section 7.2)

```
+----------------------------------+------------------------------------------+
| 4-byte unsigned big-endian int N | UTF-8 encoded JSON object (exact N bytes)|
| struct.pack(">I", N)             | 1 <= N <= 1,048,576 (1 MiB)              |
+----------------------------------+------------------------------------------+
```

- Each connection maintains an independent `FrameBuffer`.
- Partial writes, coalesced multi-frame reads, and frames split across TCP segments are buffered until all `4 + N` bytes arrive.
- Incomplete frames closed with TCP `EOF` are discarded and never committed.
- Valid framing with invalid JSON / unknown `type` / invalid fields returns an `ERROR` frame and **keeps the connection open** for subsequent valid messages.
- Corrupted framing (`N == 0` or `N > 1,048,576`) triggers `ERROR(FRAME_TOO_LARGE / INVALID_FRAME)` (when readable) and controlled closure of **only that connection**.

### 2.2 Identifiers & Validation Rules

- `request_id`: Required on every request. Pattern `^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$`. Identifies **one client operation** (preserved unchanged across retries).
- `incident_id`: Same character pattern. Identifies **one incident record** in persistent SQLite (`incidents` table).
- `priority`: One of `LOW`, `MEDIUM`, `HIGH`, `CRITICAL`.
- `status` & strict state machine: `RECEIVED` → `IN_PROGRESS` → `RESOLVED` (no skips, no rollbacks).

### 2.3 Valid Operations (`type`)

| Operation | Required `payload` Fields | Optional `payload` Fields | Behavior |
| --- | --- | --- | --- |
| `SUBMIT` | `incident_id`, `origin`, `category`, `priority`, `description` | — | Creates incident with initial status `RECEIVED`. Atomic with `processed_requests` insert (`BEGIN IMMEDIATE`). |
| `GET_STATUS` | `incident_id` | — | Returns current incident record. |
| `UPDATE` | `incident_id`, `new_status` (`IN_PROGRESS` or `RESOLVED`) | `note` (string ≤ 1024) | Transitions status strictly in order `RECEIVED → IN_PROGRESS → RESOLVED`. |
| `LIST` | — (empty `{}`) | `origin`, `status` | Returns matching incidents ordered by `created_at ASC, incident_id ASC`. |

### 2.4 Deduplication & Conflict Matrix (Section 7.6)

For mutating operations (`SUBMIT`, `UPDATE`), the server computes `SHA-256({"type": op, "payload": normalized_payload})`:
1. New `request_id` + valid payload → execute atomically, store original `ACK` in `processed_requests`, return `ACK` (`duplicate: false`).
2. Existing `request_id` + **identical** payload hash → return stored `ACK` with `"duplicate": true` without re-executing or rolling back state.
3. Existing `request_id` + **different** payload hash → reject with `ERROR` (`REQUEST_ID_CONFLICT`).
4. Concurrent identical requests → serialized via SQLite `BEGIN IMMEDIATE` + mutex; first commits (`duplicate: false`), second returns cached `ACK` (`duplicate: true`).
5. `SUBMIT` with existing `incident_id` and **new** `request_id` → reject with `ERROR` (`DUPLICATE_INCIDENT_ID`).

### 2.5 Success & Error Responses

- **Success (`ACK`)**:
  `{"type":"ACK","request_id":"...","operation":"SUBMIT|GET_STATUS|UPDATE|LIST","duplicate":false,"message":"...","data":{...},"server_host":"...","timestamp":"...Z"}`
- **Error (`ERROR`)**:
  `{"type":"ERROR","request_id":"...|null","error_code":"...","message":"...","server_host":"...","timestamp":"...Z"}`
- **Error Codes**: `INVALID_JSON`, `INVALID_ID`, `UNKNOWN_TYPE`, `INVALID_FIELDS`, `INVALID_TRANSITION`, `NOT_FOUND`, `REQUEST_ID_CONFLICT`, `DUPLICATE_INCIDENT_ID`, `FRAME_TOO_LARGE`, `INVALID_FRAME`, `INTERNAL_ERROR`.

### 2.6 Timeout & Retry Behavior (Section 7.4 & 7.5)

- Clients (`tcp_client.py`, `tcp_admin.py`) confirm success **only** on receiving an `ACK` frame matching `request_id`.
- On `ERROR` (definite protocol rejection), clients exit with status `2` (`DEFINITE_ERROR`) and **do not retry**.
- On TCP disconnect/RST, socket timeout, or DNS error, clients retry up to `--retries` (default `3`) with `--timeout` (default `4.0s`) and `--retry-delay` (default `1.5s`), **preserving the exact `request_id`**.
- If all bounded retries fail, the client reports `UNCERTAIN` (exit code `3`) and prints the `--request-id` for safe manual follow-up.

### 2.7 TCP Wire Example (Valid `SUBMIT` → `ACK`)

**Request frame body** (preceded by 4-byte length `0x000000b9` = 185 bytes):
```json
{"type":"SUBMIT","request_id":"req-ex-101","payload":{"incident_id":"INC-EX-101","origin":"hospital-a","category":"CARDIAC","priority":"CRITICAL","description":"ICU monitor failure"}}
```

**Response frame body**:
```json
{"type":"ACK","request_id":"req-ex-101","operation":"SUBMIT","duplicate":false,"message":"Incident INC-EX-101 registered with status RECEIVED","data":{"incident":{"incident_id":"INC-EX-101","origin":"hospital-a","category":"CARDIAC","priority":"CRITICAL","description":"ICU monitor failure","status":"RECEIVED","note":"","created_at":"2026-12-11T09:39:41.587Z","updated_at":"2026-12-11T09:39:41.587Z"}},"server_host":"WebServer","timestamp":"2026-12-11T09:39:41.587Z"}
```

---

## 3. UDP Emergency Instruction Protocol (Port `9200`)

Implemented independently over `socket.SOCK_DGRAM` (`app/udp_protocol.py`, `app/udp_sender.py`, `app/udp_receiver.py`). Each datagram is a single UTF-8 JSON object (`<= 8192` bytes).

### 3.1 Message Types & Fields

| `type` | Direction | Fields |
| --- | --- | --- |
| `INSTRUCTION` | Command Center → Hospital | `type`, `alert_id`, `incident_id`, `destination`, `priority` (`LOW\|MEDIUM\|HIGH\|CRITICAL`), `instruction`, `sender_host`, `attempt`, `timestamp` |
| `INSTRUCTION_ACK` | Hospital → Command Center | `type`, `alert_id`, `incident_id`, `receiver`, `receiver_host`, `status` (`"ACCEPTED"`), `duplicate` (`bool`), `message`, `timestamp` |
| `INSTRUCTION_ERROR` | Hospital → Command Center | `type`, `alert_id`, `receiver`, `receiver_host`, `error_code`, `message`, `timestamp` |

- `alert_id`: Uniquely identifies one emergency instruction. Receiver persists `(alert_id, payload_hash, execution_count, duplicate_hits)` in SQLite (`/lab/app/state/udp_receiver.db`).
- Repeated `INSTRUCTION` with identical `alert_id` + `payload_hash` does **not** re-execute (`execution_count` stays `1`, `duplicate_hits` increments) and resends `INSTRUCTION_ACK` with `"duplicate": true`.
- Repeated `alert_id` with different content returns `INSTRUCTION_ERROR` (`ALERT_ID_CONFLICT`).
- Mismatched `destination` returns `INSTRUCTION_ERROR` (`WRONG_DESTINATION`).

### 3.2 Concurrency, Timeout, Retry & ACK Validation (Sections 9.3–9.6)

- Sender (`udp_sender.py`) uses a single non-blocking UDP socket in a `select.select()` event loop, tracking per-alert timers, attempt counters, and states independently, and persists every dispatched alert to SQLite WAL (`/lab/app/state/udp_sender.db`, Bonus 17.3 & 17.4).
- On timeout (`--timeout`, default `2.0s`), sender retransmits `INSTRUCTION` with the **same `alert_id`** and incremented `attempt`, up to `--retries` (default `3`).
- After `max_retries` without valid ACK, the alert becomes `UNCONFIRMED` (exit code `3` — explicitly *not* "definitely undelivered") and remains persisted in `sent_alerts`. Running `udp_sender.py pending` inspects unresolved alerts, and `udp_sender.py resume [--alert-id <ID>]` resumes them with their **exact original `alert_id`** (both after a sender restart and after controlled service migration when `migrate_service.py` transfers `udp_sender.db*` to `HTTPclientB`).
- Sender accepts an `INSTRUCTION_ACK` **only** if all 3 match:
  1. `alert_id` exists in active task map,
  2. UDP source IP equals the DNS-resolved IP of `task.destination`, and
  3. `msg["receiver"]` equals `task.destination`.
- Duplicate ACKs after `CONFIRMED` are ignored (`DUPLICATE_ACK_IGNORED`). Late ACKs arriving after retry exhaustion (observed during `--post-linger`) are logged as `LATE_ACK_AFTER_EXHAUSTION` without triggering resends.

### 3.3 UDP Wire Example (`INSTRUCTION` → `INSTRUCTION_ACK`)

**Request datagram**:
```json
{"type":"INSTRUCTION","alert_id":"ALT-EX-1","incident_id":"INC-EX-101","destination":"hospital-a.emergency.test","priority":"CRITICAL","instruction":"Prepare cardiac resuscitation bay","sender_host":"WebServer","attempt":1,"timestamp":"2026-12-11T09:56:58.174Z"}
```

**Response datagram**:
```json
{"type":"INSTRUCTION_ACK","alert_id":"ALT-EX-1","incident_id":"INC-EX-101","receiver":"hospital-a.emergency.test","receiver_host":"HTTPclient","status":"ACCEPTED","duplicate":false,"message":"Instruction ALT-EX-1 received and executed once","timestamp":"2026-12-11T09:56:58.190Z"}
```

---

## 4. Activating Controlled Test Conditions (Section 10.3)

| Condition | Command / Tool |
| --- | --- |
| TCP fragmented/partial send + hold | `python3 /lab/app/tcp_fault_tester.py partial-hold --incident-id INC-P --request-id req-p --hold-seconds 4` |
| TCP coalesced + split + invalid-between-valid | `python3 /lab/app/tcp_fault_tester.py coalesced --prefix INC-C` |
| TCP incomplete frame + EOF | `python3 /lab/app/tcp_fault_tester.py incomplete-eof --incident-id INC-G --request-id req-g` |
| TCP oversize frame (`> 1 MiB`) | `python3 /lab/app/tcp_fault_tester.py oversize-frame` |
| TCP invalid messages suite | `python3 /lab/app/tcp_fault_tester.py invalid-suite` |
| TCP concurrent duplicate race | `python3 /lab/app/tcp_fault_tester.py concurrent-dup --op UPDATE --incident-id INC-1 --request-id req-r` |
| TCP commit then RST before App ACK | On active server: `/lab/app/tcp-ctl.sh arm-drop-before-ack` |
| TCP delayed App ACK | On active server: `/lab/app/tcp-ctl.sh arm-delay-ack 5.5` |
| TCP abrupt crash (`SIGKILL`) | On active server: `/lab/app/tcp-ctl.sh kill-hard` |
| UDP ignore first instruction | On hospital: `/lab/app/udp-ctl.sh arm-drop-first-instruction` |
| UDP execute once, drop first ACK | On hospital: `/lab/app/udp-ctl.sh arm-drop-first-ack` |
| UDP delay ACK (`N` seconds) | On hospital: `/lab/app/udp-ctl.sh arm-delay-ack 2.5` |
| UDP spoofed / wrong-endpoint ACK | `python3 /lab/app/udp_fault_tester.py spoof-ack --target-host center.emergency.test --target-port 9205 --alert-id ALT-1 --claimed-receiver hospital-a.emergency.test` |
| UDP `alert_id` content conflict | `python3 /lab/app/udp_fault_tester.py conflict-alert --dest hospital-a.emergency.test --alert-id ALT-1 --incident-id INC-1 --instruction "TAMPERED"` |
| DNS TTL / Negative Cache / Migration / Outage | On `WebServer`: `/lab/dns/dns-ctl.sh {ttl-cname-alt \| ttl-a-change \| neg-add \| switch-to-backup \| switch-to-primary \| stop}` |
| Link failure (`R1–R3`) for RIPv2 failover | Disable both ends: `ip link set eth0 down` on `R1` and `R3` (restore with `up`) |
| External DNAT access (`EXTpc`, Bonus 17.1) | From `EXTpc`: `python3 /lab/app/tcp_client.py submit --host public.emergency.test ...` (translated on `R3` via `/lab/saved-firewall.nft`) |
| UDP pending alert resume (`Bonus 17.3/17.4`) | On active sender (`WebServer` or migrated `HTTPclientB`): `python3 /lab/app/udp_sender.py pending` and `python3 /lab/app/udp_sender.py resume` |
| One-click clean presentation baseline | `python scripts/reset_lab.py` or `↺ Reset Lab` button in MedNet Ops dashboard (`POST /api/reset-lab`) |
