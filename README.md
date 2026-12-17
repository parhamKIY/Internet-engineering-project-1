# Fault-Tolerant Distributed Emergency Incident Management System

**University of Isfahan · Internet Engineering · Project 2**

A fault-tolerant distributed emergency management system built with **pure TCP & UDP socket programming**, a **hierarchical private DNS infrastructure** (`BIND9` + `Unbound`), **atomic SQLite WAL persistence**, **RIPv2 dynamic failover**, and a live web operations dashboard (**MedNet Ops**).

- [Protocol Specification (Section 18)](PROTOCOL_SPEC.md)
- [Wireshark Packet Analysis Guide (Section 14)](WIRESHARK_ANALYSIS.md)
- [Persian Technical Walkthrough (Phases 0–4, Word)](IE_P2_Walkthrough_FA.docx)
- [Assignment Specification (Persian PDF)](IE_P2.pdf)
- [Teammate Handoff & Runbook (Persian)](HANDOFF.md)

---

## 1. Architecture & Network Plan

Built directly atop the Project 1 triangular `RIPv2` backbone (`R1`, `R2`, `R3` running FRR):

| Node | Subnet / IP | Role in Project 2 |
| --- | --- | --- |
| **WebServer** (Command Center) | `10.40.0.58/29` (GW `10.40.0.57`) | Primary TCP Incident Server (`:9100`), UDP Instruction Sender (`udp_sender.py`), Parent Authoritative DNS (`emergency.test`, BIND9) |
| **HTTPclient** (Hospital A) | `10.40.0.4/27` (GW `10.40.0.1`) | Hospital A TCP Client, UDP Instruction Receiver (`:9200`), Caching DNS Resolver (`10.40.0.4:53`, Unbound) |
| **HTTPclientB** (Hospital B) | `10.40.0.36/28` (GW `10.40.0.33`) | Hospital B TCP Client, UDP Instruction Receiver (`:9200`), Child Authoritative DNS (`hospital-b.emergency.test`, BIND9), Backup TCP Service Host (`:9100`) |
| **EXTpc** (External Network) | `198.51.100.2/30` (GW `198.51.100.1`) | External pure-socket TCP client accessing `public.emergency.test:9100` via `R3` `nftables` DNAT *(Bonus 17.1)* |
| **R1 / R2 / R3** | `10.40.0.64/30`, `.68/30`, `.72/30` | Triangular `RIPv2` routers (`R1–R3` direct `eth0↔eth0`, `R2–R3` `eth0↔eth1`, `R1–R2` `eth1↔eth1`) |

### Hierarchical Private DNS (`emergency.test`)

- **Parent Authoritative (`WebServer`, `10.40.0.58`)**: `SOA`, `NS` (`ns1.emergency.test`), `A` (`ns1`, `center`, `hospital-a`), `CNAME` (`dispatch -> center`, `reports -> dispatch`, TTL `30s`), real delegation `hospital-b.emergency.test NS ns1.hospital-b.emergency.test` + Glue `A` (`10.40.0.36`).
- **Child Authoritative (`HTTPclientB`, `10.40.0.36`)**: `SOA`, `NS`, `A` (`ns1`, `node`, `backup` in `hospital-b.emergency.test`).
- **Caching Resolver (`HTTPclient`, `10.40.0.4`)**: Unbound (`prefetch: no`, `serve-expired: no`, `cache-max-negative-ttl: 60`) configured *only* with a `stub-zone` for `emergency.test -> 10.40.0.58` so child queries traverse real DNS delegation & referrals.

---

## 2. Repository Layout

```
app/            Pure-socket TCP server/client/admin/fault-tester, UDP sender/receiver/fault-tester, SQLite storage, ctl scripts
dns/            BIND9 parent & child zone configs + Unbound resolver config + ctl scripts
dashboard/      MedNet Ops web dashboard with live packet decoder (DNS, INCIDENT, ALERT, RIP) and node quick-commands
docker/         Dockerfile.linux (monet-ie-linux:2 image with bind9, unbound, dig, sqlite3, tcpdump)
lab/            Portable GNS3 project (IE-P2-Lab.gns3project)
scripts/        Auto-discovery, deployment, verification (DNS/TCP/UDP/Phase 4), migration, and walkthrough builder
tests/          Local loopback real-socket integration test suite (no GNS3 VM required)
captures/       Wireshark .pcap evidence files for evaluation scenarios
logs/           Captured verification run transcripts
```

---

## 3. Quick Start & Running the Lab

### A. Run Local Protocol Integration Tests (No GNS3 VM Needed)

```powershell
python -m unittest discover -s tests -v
```

### B. First-Time GNS3 VM Setup on a Fresh Windows Machine

1. Import `GNS3 VM.ova` into **VMware Workstation**, then in GNS3 enable `Preferences → GNS3 VM` (or update `GNS3_VM_IP` in `lab-config.cmd`).
2. Load the two lab Docker images onto GNS3 VM:
   ```sh
   sudo docker image load -i monet-ie-p2-images.tar.gz
   ```
3. In GNS3 GUI: `File → Import portable project` and select `lab/IE-P2-Lab.gns3project` (if running on Windows with GNS3 VM, ensure node `compute_id` is `"vm"`).
4. Launch with `Start-Lab.cmd`, start all 17 nodes inside GNS3, and then open the live web UI with `Start-Dashboard.cmd` (`http://127.0.0.1:38120/`). Keep the `Start-Dashboard.cmd` window open and do not re-run `Start-Lab.cmd` while using the dashboard (shutting down `gns3server` also stops GNS3 VM).
   - Portable Windows helpers in `scripts/` auto-detect `GNS3 VM.vmx` (including OneDrive `Documents\Virtual Machines`), detect VM guest IP via `vmrun` or MAC/ARP, skip the Microsoft Store `python.exe` stub, strip CRLF from `.env`, and wait cleanly for port `3080` shutdown.

### C. Deploy & Verify All 4 Phases on the Running Lab

```powershell
# Deploy latest configs & app code into containers (auto-discovers live Project ID)
python scripts/deploy_dns.py
python scripts/deploy_tcp.py
python scripts/deploy_udp.py
python scripts/deploy_bonus.py    # R3 External DNAT + EXTpc client (Bonus 17.1)

# Run automated verification suites
python scripts/verify_dns.py      # Scenarios 11-14 + TTL + Negative Caching
python scripts/verify_tcp.py      # Scenarios 1-6, 15, 17
python scripts/verify_udp.py      # Scenarios 7-10 + S17 independence
python scripts/verify_phase4.py   # Scenarios 12, 13.1-13.3, 16 + Bonus 17.3 (Receiver)
python scripts/verify_bonus.py    # Bonus 17.1 (R3 DNAT), 17.3 (Sender), 17.4 (Migration Resume)

# Manual controlled migration & 1-command presentation reset
python scripts/migrate_service.py to-backup
python scripts/migrate_service.py status
python scripts/migrate_service.py to-primary --sync-back --flush-resolver
python scripts/reset_lab.py       # Restore clean presentation baseline (links, DNS, TCP/UDP, faults)
```

---

## 4. Section 16 Acceptance Criteria Checklist (All 24 Requirements)

| # | Requirement | Status | Implementation & Evidence |
|---|---|---|---|
| 1 | DNS Infrastructure | ✅ Implemented & Verified | `dns/parent/`, `dns/child/`, `logs/phase1_dns_verification.log` |
| 2 | DNS Delegation | ✅ Implemented & Verified | Parent referral + Glue (`ns1.hospital-b`), `captures/scenario11_dns_delegation.pcap` |
| 3 | DNS Caching & TTL | ✅ Implemented & Verified | Independent `CNAME=30s` vs `A=90s` (`verify_dns.py` S12) |
| 4 | Negative Caching | ✅ Implemented & Verified | `NXDOMAIN` cached for 30s SOA minimum (`verify_dns.py` S13) |
| 5 | Name Resolution (No Static IPs) | ✅ Implemented & Verified | `dispatch.emergency.test` / `reports.emergency.test` via `/etc/resolv.conf` |
| 6 | TCP Protocol | ✅ Implemented & Verified | `SUBMIT`, `GET_STATUS`, `UPDATE`, `LIST`, `ACK`, `ERROR` (`app/protocol.py`) |
| 7 | Concurrent Connections | ✅ Implemented & Verified | Per-connection threads (`app/tcp_server.py`), S2 in `verify_tcp.py` |
| 8 | Message Framing | ✅ Implemented & Verified | 4-byte length prefix + `FrameBuffer`, `captures/scenario2_3_tcp_framing.pcap` |
| 9 | Error Handling | ✅ Implemented & Verified | Invalid JSON/fields/state rejected without stopping server (`invalid-suite`) |
| 10 | Application ACK | ✅ Implemented & Verified | JSON `ACK` required; `RST` before ACK yields `UNCERTAIN` (`scenario4_tcp_retry_ack.pcap`) |
| 11 | TCP Retries | ✅ Implemented & Verified | Bounded retries preserving `request_id` (`app/tcp_client.py`) |
| 12 | Duplicate Detection | ✅ Implemented & Verified | Full Section 7.6 5-case matrix (`app/storage.py`) |
| 13 | Persistent Storage | ✅ Implemented & Verified | SQLite WAL + `synchronous=FULL`; survives `SIGTERM` & `SIGKILL` (S6) |
| 14 | UDP Communication | ✅ Implemented & Verified | Independent UDP `:9200` (`app/udp_sender.py`, `app/udp_receiver.py`) |
| 15 | UDP Retries | ✅ Implemented & Verified | Bounded timeout/retry preserving `alert_id` (`scenario7_8_udp_retry_dedup.pcap`) |
| 16 | UDP Deduplication | ✅ Implemented & Verified | `received_alerts` SQLite table (`exec_count=1`, `ALERT_ID_CONFLICT`) |
| 17 | Concurrent UDP Alerts | ✅ Implemented & Verified | `select()` event loop + strict IP/receiver ACK check (`scenario9_10_udp_concurrent_faults.pcap`) |
| 18 | DNS Outage | ✅ Implemented & Verified | S14 (child outage) & S15 (parent outage vs warm/cold cache) |
| 19 | Link Failure (`RIPv2`) | ✅ Implemented & Verified | S16 & S13.1/S13.3 (`R1–R3` `eth0` failover & convergence, `logs/phase4_migration_combined.log`) |
| 20 | Controlled Service Migration | ✅ Implemented & Verified | `dispatch` CNAME switched to `backup.hospital-b.emergency.test` (`captures/scenario12_13_2_migration.pcap`) |
| 21 | Post-Migration Data & Dedup | ✅ Implemented & Verified | SQLite state transferred; pre-migration incidents & `request_id`s preserved (S12.3 in `verify_phase4.py`) |
| 22 | Combined Scenarios (13.1–13.3) | ✅ Implemented & Verified | S13.1 (`R1–R3` cut+retry), S13.2 (migration+stale DNS), S13.3 (UDP+link cut) (`scenario16_13_1_13_3_rip_failover.pcap`) |
| 23 | Packet Analysis (Wireshark) | ✅ Documented (`WIRESHARK_ANALYSIS.md`) | All 13 Section 14 rows mapped to PCAPs & display filters |
| 24 | Evaluator Controlled Faults | ✅ Implemented & Verified | `tcp-ctl.sh`, `udp-ctl.sh`, `dns-ctl.sh`, `*_fault_tester.py`, `tests/` |

---

## 5. Bonus Extensions (Section 17) & MedNet Ops Live Presentation Console

| Bonus / Feature | Status | Implementation & Evidence |
|---|---|---|
| **17.1 External Network Access via `R3` NAT/DNAT** | ✅ Implemented & Verified | Persistent `nftables` `PREROUTING` DNAT in `dns/r3/saved-firewall.nft` (`198.51.100.1:9100 → 10.40.0.58:9100` & `198.51.100.1:53/udp → 10.40.0.4:53`), `public.emergency.test` (`A 198.51.100.1`), pure-socket TCP client on `EXTpc` (`198.51.100.2`), dual-side PCAPs (`captures/bonus17_1_extpc_dnat_outside.pcap` & `inside.pcap`) + `conntrack` proof (`logs/phase5_bonus_verification.log`) |
| **17.3 UDP Sender & Receiver Persistent State** | ✅ Implemented & Verified | SQLite WAL (`synchronous=FULL`) on both Hospital receivers (`/lab/app/state/udp_receiver.db`) and Command Center sender (`/lab/app/state/udp_sender.db`, `udp_sender.py pending` & `resume`) |
| **17.4 UDP Pending Alert Recovery Across Migration** | ✅ Implemented & Verified | `scripts/migrate_service.py` checkpoints and transfers `udp_sender.db*` alongside `incidents.db*`; `HTTPclientB` resumes pre-migration `UNCONFIRMED` alerts with original `alert_id` while Hospital A deduplicates cleanly (`execution_count=1`, `ack_duplicate=true`, `captures/bonus17_4_udp_migration_resume.pcap`) |
| **MedNet Ops Live P2 Monitor & 1-Click Reset Lab** | ✅ Implemented & Verified | Live passive monitoring of Parent/Child DNS, Unbound cache TTL (`unbound-control`), active TCP Primary/Backup + SQLite count + armed fault badges, UDP Hospital A/B receivers, R3 External DNAT status, decoded `INCIDENT`/`ALERT` Frame Inspector, and 1-click `↺ Reset Lab` (`POST /api/reset-lab` / `scripts/reset_lab.py`) |
