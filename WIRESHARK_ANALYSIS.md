# Wireshark Packet & Traffic Analysis Guide (Section 14)

This guide maps every required traffic category in **Section 14 (`IE_P2.pdf`, page 27)** to the actual `.pcap` captures in `captures/`, exact Wireshark display filters, observed frame evidence, and required conceptual explanations.

---

## 1. Capture Inventory & Section 14 Mapping

| # | Traffic Category (Section 14) | Capture File | Wireshark Display Filter | Key Evidence to Inspect |
|---|---|---|---|---|
| 1 | **DNS Query & Response** (name, type, answer, TTL) | `captures/scenario11_dns_delegation.pcap` | `dns` | Frames **1–6**: cold resolution of `node.hospital-b.emergency.test`; Frames **7–8**: cached reply (`TTL=86s`) without querying Parent/Child again. |
| 2 | **DNS Referral** (delegation to subdomain NS) | `captures/scenario11_dns_delegation.pcap` | `dns && ip.addr == 10.40.0.58` | **Frame 3** (`10.40.0.58:53 → 10.40.0.4`): `NOERROR`, `Answer=0`, `Authority=1` (`hospital-b.emergency.test NS ns1.hospital-b.emergency.test`), `Additional=2` (Glue `10.40.0.36`). **Frame 4–5**: Resolver queries `10.40.0.36` directly and receives `[AA]` answer. |
| 3 | **DNS Negative Response (`NXDOMAIN`) & Cache** | `captures/scenario13_dns_negative_cache.pcap` | `dns.qry.name == "negtest.emergency.test"` | **Frames 1–4**: initial query returns `RCODE=3 (NXDOMAIN)` (`[AA]`) + SOA `minimum=30s`. Immediately after `neg-add`, direct `@10.40.0.58` (**Frames 17–18**) returns `NOERROR [AA]` (`10.40.0.60`) while Resolver `@10.40.0.4` (**Frames 19–20**) serves cached `NXDOMAIN` with zero upstream traffic; after 30s expiry (**Frames 21–24**) Resolver fetches `NOERROR` (`10.40.0.60`). |
| 4 | **TCP Handshake** | `captures/scenario2_3_tcp_framing.pcap` | `tcp.flags.syn == 1` | Frames **1–3** (`10.40.0.4:60672 → 10.40.0.58:9100`: `SYN`, `SYN/ACK`, `ACK`), Frames **8–10** (`10.40.0.36:37974 → 9100`), Frames **27–29**, **52–54**. |
| 5 | **Concurrent TCP Streams** | `captures/scenario2_3_tcp_framing.pcap` | `tcp.port == 9100` | Interleaved `tcp.stream`s: stream `10.40.0.4:60672` sends 2-byte + partial frame (**Frames 4, 6**) and holds for 3s; meanwhile stream `10.40.0.36:37974` (**Frames 8–17**) completes handshake, `SUBMIT INC-CAP-B`, receives `ACK SUBMIT (req-cap-b)` (**Frame 13**), and closes cleanly; then stream `60672` finishes (**Frames 18–26**). |
| 6 | **TCP Data Transfer (Seq/Ack)** | `captures/scenario2_3_tcp_framing.pcap` | `tcp.stream == 2 && tcp.len > 0` | Multiple `PSH/ACK` segments carrying coalesced (`[2 frames]`), split-boundary (`+partial` in **Frame 36**, continuation in **Frame 39**), and 4-frame batch (**Frame 42**) payloads with advancing `Seq` and `Ack` numbers. |
| 7 | **TCP Retransmission** (transport layer) | `captures/scenario16_13_1_13_3_rip_failover.pcap` *(during link cut)* | `tcp.analysis.retransmission` | Visible if a TCP segment is sent while `R1–R3` is cut before RIPv2 converges (transport-layer resend of the same `Seq` bytes, unlike app-level new connection retry). |
| 8 | **TCP Connection Termination** (normal & abnormal) | `captures/scenario2_3_tcp_framing.pcap` & `captures/scenario4_tcp_retry_ack.pcap` | `tcp.flags.fin == 1 \|\| tcp.flags.reset == 1` | **Normal (`FIN/ACK`)**: `scenario2_3` Frames **15–17**, **24–26**, **58–61** (oversize frame closes cleanly after `ERROR FRAME_TOO_LARGE` in **Frame 57**). **Abnormal (`RST/ACK`)**: `scenario4` **Frame 6** (`9100 → 43666 RST/ACK`) and **Frame 22** (`9100 → 57446 RST/ACK`) injected right after server SQLite commit! |
| 9 | **Application ACK** | `captures/scenario4_tcp_retry_ack.pcap` | `tcp.port == 9100 && tcp.len > 0` | Compare **Frame 5** (kernel TCP `ACK` for `seq 196`, `len=0`) vs **Frame 6** (`RST/ACK`, no App ACK!) vs **Frame 12** & **Frame 28** (`479B` JSON `ACK [DUP] SUBMIT` sent by `tcp_server.py` after reconnect). |
| 10 | **UDP Datagram** | `captures/scenario7_8_udp_retry_dedup.pcap` | `udp.port == 9200` | **Frames 1–3**: `10.40.0.58:35760 → 10.40.0.4:9200` (`INSTRUCTION ALT-S7`) and reply `10.40.0.4:9200 → 35760` (`ALERT ACK ALT-S7`). |
| 11 | **UDP Application Retransmission** | `captures/scenario7_8_udp_retry_dedup.pcap` & `scenario9_10_udp_concurrent_faults.pcap` | `udp.port == 9200 \|\| udp.port == 9205` | `scenario7_8` **Frames 4–6**: `ALT-S8` try `#1` at `+7.12s`, timeout `1.5s`, try `#2` at `+8.63s` (same `alert_id="ALT-S8"`, `attempt=2`), reply `ALERT ACK [DUP] ALT-S8`. `scenario9_10` **Frames 1–7**: concurrent `ALT-S9-A` & `ALT-S9-B`, plus spoofed ACKs (`Frames 4–6`) from wrong ID / wrong IP `10.40.0.36`, and delayed ACK (`Frame 7` at `+6.03s`). |
| 12 | **RIPv2 Routing & Path Change** | `captures/scenario16_13_1_13_3_rip_failover.pcap` | `rip \|\| tcp.port == 9100 \|\| udp.port == 9200` | **Frames 1–5 & 16–20**: `UDP/520` RIPv2 Request/Response (`10.40.0.73` / `10.40.0.74 ↔ 224.0.0.9`) during `R1–R3` cut. **Frames 6–15**: post-convergence TCP retry (`req-s13-1` → `ACK [DUP]`) traversing `R2`. **Frames 26–27**: controlled UDP restart (`ALT-S13-3A` → `ALERT ACK [DUP]`) traversing `R2`. |
| 13 | **Traffic Before & After Migration** | `captures/scenario12_13_2_migration.pcap` | `dns \|\| tcp.port == 9100 \|\| udp.port == 9200` | **Frames 1–24**: pre-migration traffic to `10.40.0.58:9100` (ending in `RST/ACK` **Frame 24**). **Frames 45–46**: stale DNS retry hitting closed `10.40.0.58:9100` (`RST/ACK`). **Frames 47–50**: post-TTL DNS resolution (`dispatch → backup.hospital-b → 10.40.0.36`). **Frames 51–100**: migrated TCP traffic to `10.40.0.36:9100` (`HTTPclientB`). **Frames 105–106**: UDP alert `ALT-MIG-1` from `10.40.0.36 → 10.40.0.4:9200`. |

---

## 2. Key Conceptual Distinctions Required in Evaluation (Section 14)

1. **TCP Transport `ACK` vs. Application `ACK` (`scenario4_tcp_retry_ack.pcap`)**:
   - In **Frame 4**, Hospital A sends `SUBMIT INC-S4-UNC` (`195` bytes). In **Frame 5**, WebServer's Linux kernel immediately sends a zero-payload **TCP `ACK`** confirming receipt into the OS receive buffer.
   - Then `tcp_server.py` commits to SQLite and triggers `arm-drop-before-ack`, sending **`RST/ACK` in Frame 6** *before* sending any Application `ACK`. Thus TCP-level `ACK` (or `sendall()` returning) **does not prove** the client knows the operation succeeded; only the JSON `ACK` frame (**Frame 12** on retry) confirms it at the application layer.
2. **TCP Segment Count ≠ Application Message Count (`scenario2_3_tcp_framing.pcap`)**:
   - A single application message (`INC-CAP-A`) was split across **3 TCP segments** (**Frames 4, 6, 18/20**), while **Frame 30** packed **2 full application frames** into 1 TCP segment (`[2 frames]`), and **Frame 42** packed **4 frames** into 1 segment. `FrameBuffer` reassembles exact `4 + N` byte boundaries regardless of segmentation or coalescing.
3. **UDP Application Retransmission vs. TCP Transport Retransmission**:
   - **TCP Retransmission** is automatic inside the OS kernel (`Seq`/`Ack` byte stream, invisible to `recv()`, only valid within an open socket).
   - **UDP Application Retransmission** (`scenario7_8_udp_retry_dedup.pcap`) is driven explicitly by `udp_sender.py` (`select()` timer), increments the application field `"attempt": 2` while keeping `"alert_id"` identical, and requires application-level deduplication (`udp_receiver.db`) on the hospital side so `execution_count` stays `1`.
4. **Client → Resolver vs. Resolver → Authoritative DNS Traffic (`scenario11_dns_delegation.pcap`)**:
   - **Frames 1 & 6** (`10.40.0.58 ↔ 10.40.0.4`) have `RD=1, RA=1` (recursive client query to Caching Resolver).
   - **Frames 2–5** (`10.40.0.4 ↔ 10.40.0.58` and `10.40.0.4 ↔ 10.40.0.36`) are iterative queries (`RD=0`) from Unbound to the Parent and Child Authoritative servers, showing the Referral (`NS` + Glue) and `[AA]` authoritative answer.
   - **Frames 7–8** show a cache hit where only Client ↔ Resolver packets exist and zero packets reach `10.40.0.58` or `10.40.0.36`.
