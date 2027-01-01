"use strict";

const linuxGuide = [["Interface status","ip -br link"],["IP addresses","ip -br addr"],["Routing table","ip route"],["Neighbors","ip neigh"]];
const gateway = {PCA1:"10.40.0.1",PCA2:"10.40.0.1",PCB1:"10.40.0.33",PCB2:"10.40.0.33",GuestPC:"10.40.0.49"};

window.labGuide = n => {
  if (!n || n.console_type === "none") return [];
  if (n.node_type === "vpcs") return [["Current IP and gateway","show ip"],
    ...(gateway[n.name] ? [["Test the gateway","ping "+gateway[n.name]]] : []),
    ["Ping command center","ping 10.40.0.58"],["Ping external host","ping 198.51.100.2"],["Save VPCS config","save"]];
  if (n.router) return [...linuxGuide,
    ["RIPv2 status",'vtysh -c "show ip rip status"'],["RIP routes",'vtysh -c "show ip route rip"'],
    ["FRR running config",'vtysh -c "show running-config"'],["IPv4 forwarding","cat /proc/sys/net/ipv4/ip_forward"],
    ["Route to command center","ip route get 10.40.0.58"],["Route to external network","ip route get 198.51.100.2"],
    ...(n.name === "R3" ? [["NAT rules (nftables)","nft list ruleset"],["TCP conntrack","conntrack -L -p tcp"],["Ping external host","ping -c 4 198.51.100.2"],
        ["Failover: disable R1–R3 (eth0)","ip link set eth0 down"],["Recovery: enable R1–R3 (eth0)","ip link set eth0 up"],
        ["Failover: disable R2–R3 (eth1)","ip link set eth1 down"],["Recovery: enable R2–R3 (eth1)","ip link set eth1 up"]]
      : [["Ping direct R3 link","ping -c 4 "+(n.name === "R1" ? "10.40.0.70" : "10.40.0.74")],
        ["Direct link status","ip -br link show eth0"],["Failover: disable direct link","ip link set eth0 down"],["Recovery: re-enable direct link","ip link set eth0 up"]])];
  if (n.name === "WebServer") return [
    ["TCP Server status","/lab/app/tcp-ctl.sh status"],
    ["TCP Dump SQLite DB","/lab/app/tcp-ctl.sh dump-db"],
    ["TCP Reset / Flush DB","/lab/app/tcp-ctl.sh reset-db"],
    ["TCP List incidents (Admin)","python3 /lab/app/tcp_admin.py list"],
    ["TCP Update -> IN_PROGRESS","python3 /lab/app/tcp_admin.py update --incident-id INC-DEMO-1 --status IN_PROGRESS"],
    ["TCP Update -> RESOLVED","python3 /lab/app/tcp_admin.py update --incident-id INC-DEMO-1 --status RESOLVED"],
    ["Fault S4: Arm drop-before-ACK","/lab/app/tcp-ctl.sh arm-drop-before-ack"],
    ["Test S5: Concurrent UPDATE race","python3 /lab/app/tcp_fault_tester.py concurrent-dup --op UPDATE --incident-id INC-DEMO-1 --request-id req-race-demo --new-status IN_PROGRESS"],
    ["Crash S6: SIGKILL TCP server","/lab/app/tcp-ctl.sh kill-hard"],
    ["TCP Start / Stop / Logs","/lab/app/tcp-ctl.sh start && /lab/app/tcp-ctl.sh logs 15"],
    ["S17: Stop TCP server","/lab/app/tcp-ctl.sh stop"],
    ["S17: Start TCP server","/lab/app/tcp-ctl.sh start"],
    ["UDP Send alert -> Hospital A",'python3 /lab/app/udp_sender.py send --dest hospital-a.emergency.test --alert-id ALT-DEMO-A --incident-id INC-DEMO-1 --priority CRITICAL --instruction "Prepare Trauma Bay 1"'],
    ["UDP Send alert -> Hospital B",'python3 /lab/app/udp_sender.py send --dest node.hospital-b.emergency.test --alert-id ALT-DEMO-B --incident-id INC-DEMO-1 --priority HIGH --instruction "Standby surgical team"'],
    ["UDP Concurrent batch (A + B)",'python3 /lab/app/udp_sender.py batch --alerts-json \'[{"alert_id":"ALT-B1","incident_id":"INC-DEMO-1","destination":"hospital-a.emergency.test","priority":"CRITICAL","instruction":"Batch alert A"},{"alert_id":"ALT-B2","incident_id":"INC-DEMO-1","destination":"node.hospital-b.emergency.test","priority":"HIGH","instruction":"Batch alert B"}]\''],
    ["UDP Sender logs","/lab/app/udp-ctl.sh sender-logs 20"],
    ["Bonus 17.3/17.4: UDP Pending DB","python3 /lab/app/udp_sender.py pending --all"],
    ["Bonus 17.3: Resume UNCONFIRMED UDP","python3 /lab/app/udp_sender.py resume"],
    ["Parent DNS status","/lab/dns/dns-ctl.sh status"],
    ["Direct Auth query (aa flag)","dig @10.40.0.58 dispatch.emergency.test +norecurse"],
    ["Direct Referral for Hospital B","dig @10.40.0.58 node.hospital-b.emergency.test +norecurse"],
    ["Migration: dispatch → Backup","/lab/dns/dns-ctl.sh switch-to-backup"],
    ["Migration: dispatch → Primary","/lab/dns/dns-ctl.sh switch-to-primary"],
    ["TTL Exp 1: change CNAME","/lab/dns/dns-ctl.sh ttl-cname-alt"],
    ["TTL Exp 2: change A → .62","/lab/dns/dns-ctl.sh ttl-a-change 10.40.0.62"],
    ["TTL Reset","/lab/dns/dns-ctl.sh ttl-reset"],
    ["S13: Add negtest (10.40.0.60)","/lab/dns/dns-ctl.sh neg-add negtest 10.40.0.60"],
    ["S13: Del negtest","/lab/dns/dns-ctl.sh neg-del negtest"],
    ["S15: Stop Parent DNS","/lab/dns/dns-ctl.sh stop"],
    ["S15: Start Parent DNS","/lab/dns/dns-ctl.sh start"],
  ];
  if (n.name === "HTTPclient") return [
    ["TCP Submit incident (Hospital A)",'python3 /lab/app/tcp_client.py submit --incident-id INC-DEMO-1 --origin hospital-a --category CARDIAC --priority CRITICAL --description "Demo cardiac alert" --request-id req-demo-1'],
    ["TCP List all incidents","python3 /lab/app/tcp_client.py list"],
    ["TCP Status INC-DEMO-1","python3 /lab/app/tcp_client.py status --incident-id INC-DEMO-1"],
    ["Test S2: Partial frame hold (5s)","python3 /lab/app/tcp_fault_tester.py partial-hold --incident-id INC-DEMO-P --request-id req-demo-p --hold-seconds 5"],
    ["Test S3: Coalesced + bad frames","python3 /lab/app/tcp_fault_tester.py coalesced --prefix INC-DEMO-C"],
    ["Test S5: Request-ID conflict",'python3 /lab/app/tcp_client.py submit --incident-id INC-DEMO-1 --origin hospital-a --category CARDIAC --priority LOW --description "TAMPERED" --request-id req-demo-1'],
    ["Test S15: Hold TCP across DNS stop","python3 /lab/app/tcp_client.py hold-session --pause 10 --incident-id INC-DEMO-S15"],
    ["S16: Submit failover test (req-s16)",'python3 /lab/app/tcp_client.py submit --incident-id INC-S16 --origin hospital-a --category TRAUMA --priority CRITICAL --description "Failover test" --request-id req-s16 --timeout 2.0 --retries 1'],
    ["S17: Ping WebServer (10.40.0.58)","ping -c 3 10.40.0.58"],
    ["UDP Receiver status & DB","/lab/app/udp-ctl.sh status && /lab/app/udp-ctl.sh dump-db"],
    ["UDP Reset / Flush DB","/lab/app/udp-ctl.sh reset-db"],
    ["Fault S7: Drop 1st UDP instruction","/lab/app/udp-ctl.sh arm-drop-first-instruction"],
    ["Fault S8: Drop 1st UDP ACK","/lab/app/udp-ctl.sh arm-drop-first-ack"],
    ["Fault S9: Delay UDP ACK (2.5s)","/lab/app/udp-ctl.sh arm-delay-ack 2.5"],
    ["Fault S10: Stop / Start UDP Receiver","/lab/app/udp-ctl.sh stop"],
    ["Resolver status & cache dump","/lab/dns/dns-ctl.sh status && /lab/dns/dns-ctl.sh dump-cache"],
    ["Flush DNS cache","/lab/dns/dns-ctl.sh flush"],
    ["S12: Query ttl-alias (Resolver)","dig @10.40.0.4 ttl-alias.emergency.test"],
    ["S12: Direct ttl-alias (Auth .58)","dig @10.40.0.58 ttl-alias.emergency.test +norecurse"],
    ["S13: Query negtest (NXDOMAIN)","dig @10.40.0.4 negtest.emergency.test"],
    ["S13: Direct negtest (Auth .58)","dig @10.40.0.58 negtest.emergency.test +norecurse"],
    ["S14: Query Parent center","dig @10.40.0.4 center.emergency.test"],
    ["S14: Delegation node (Hospital B)","dig @10.40.0.4 node.hospital-b.emergency.test"],
    ["S14: Child backup (uncached)","dig @10.40.0.4 backup.hospital-b.emergency.test"],
    ["S15/S17: Query dispatch (.58/.36)","dig @10.40.0.4 dispatch.emergency.test"],
    ["Resolve service CNAME chain","dig @10.40.0.4 reports.emergency.test"],
    ["Parent Referral check","dig @10.40.0.58 node.hospital-b.emergency.test +norecurse"],
  ];
  if (n.name === "HTTPclientB") return [
    ["TCP Submit incident (Hospital B)",'python3 /lab/app/tcp_client.py submit --incident-id INC-DEMO-B1 --origin hospital-b --category TRAUMA --priority HIGH --description "Hospital B trauma arrival" --request-id req-demo-b1'],
    ["TCP List all incidents","python3 /lab/app/tcp_client.py list"],
    ["Backup TCP Server start/status","/lab/app/tcp-ctl.sh start && /lab/app/tcp-ctl.sh status"],
    ["Backup TCP Server stop","/lab/app/tcp-ctl.sh stop"],
    ["Backup TCP Dump SQLite DB","/lab/app/tcp-ctl.sh dump-db"],
    ["Backup TCP Reset / Flush DB","/lab/app/tcp-ctl.sh reset-db"],
    ["Backup Admin: update -> IN_PROGRESS","python3 /lab/app/tcp_admin.py update --incident-id INC-MIG-1 --status IN_PROGRESS"],
    ["Backup UDP Send -> Hospital A",'python3 /lab/app/udp_sender.py send --dest hospital-a.emergency.test --alert-id ALT-MIG-1 --incident-id INC-MIG-1 --priority CRITICAL --instruction "Issued from Backup Command Center (Hospital B)"'],
    ["Bonus 17.4: List migrated UDP pending","python3 /lab/app/udp_sender.py pending --all"],
    ["Bonus 17.4: Resume migrated UDP alerts","python3 /lab/app/udp_sender.py resume"],
    ["UDP Receiver status & DB","/lab/app/udp-ctl.sh status && /lab/app/udp-ctl.sh dump-db"],
    ["UDP Reset / Flush DB","/lab/app/udp-ctl.sh reset-db"],
    ["Fault S9: Send spoofed wrong-endpoint ACK","python3 /lab/app/udp_fault_tester.py spoof-ack --target-host center.emergency.test --target-port 9205 --alert-id ALT-DEMO-A --claimed-receiver hospital-a.emergency.test"],
    ["Fault S10: Stop / Start UDP Receiver","/lab/app/udp-ctl.sh stop"],
    ["Child DNS status","/lab/dns/dns-ctl.sh status"],
    ["Direct Child Auth query (aa)","dig @10.40.0.36 node.hospital-b.emergency.test +norecurse"],
    ["S14: Stop Child DNS","/lab/dns/dns-ctl.sh stop"],
    ["S14: Start Child DNS","/lab/dns/dns-ctl.sh start"],
    ["Resolve via Resolver","dig @10.40.0.4 dispatch.emergency.test"],
  ];
  if (n.name === "EXTpc") return [
    ["Bonus 17.1: Resolve public.emergency.test","dig @198.51.100.1 public.emergency.test"],
    ["Bonus 17.1: External TCP LIST via R3 DNAT","python3 /lab/app/tcp_client.py list --host public.emergency.test"],
    ["Bonus 17.1: External TCP SUBMIT via R3 DNAT",'python3 /lab/app/tcp_client.py submit --host public.emergency.test --incident-id INC-EXT-DEMO --origin external-ems --category TRAUMA --priority HIGH --description "External ambulance report via R3 DNAT" --request-id req-ext-demo'],
    ...linuxGuide.slice(0,3),
  ];
  return [...linuxGuide.slice(0,3),["Listening ports","ss -lntp"],["Ping command center","ping -c 4 10.40.0.58"]];
};

window.scenarioGuide = n => {
  if (!n || n.console_type === "none") return [];
  if (n.router) return [
    ["S16: Show RIP routes",'vtysh -c "show ip route rip"'],
    ...(n.name === "R3" ? [
      ["S16: Failover — disable R1–R3 (eth0)","ip link set eth0 down"],
      ["S16: Recovery — enable R1–R3 (eth0)","ip link set eth0 up"],
      ["S16: Failover — disable R2–R3 (eth1)","ip link set eth1 down"],
      ["S16: Recovery — enable R2–R3 (eth1)","ip link set eth1 up"],
    ] : [
      ["S16: Failover — disable direct link (eth0)","ip link set eth0 down"],
      ["S16: Recovery — enable direct link (eth0)","ip link set eth0 up"],
    ]),
  ];
  if (n.name === "WebServer") return [
    ["S4: Arm drop-before-ACK","/lab/app/tcp-ctl.sh arm-drop-before-ack"],
    ["S5: Concurrent UPDATE race","python3 /lab/app/tcp_fault_tester.py concurrent-dup --op UPDATE --incident-id INC-DEMO-1 --request-id req-race-demo --new-status IN_PROGRESS"],
    ["S6: SIGKILL TCP server","/lab/app/tcp-ctl.sh kill-hard"],
    ["S6/S17: Start TCP server","/lab/app/tcp-ctl.sh start"],
    ["S12: TTL Reset (alias -> target .58)","/lab/dns/dns-ctl.sh ttl-reset"],
    ["S12 Exp 1: Change CNAME (ttl-alias -> ttl-alt)","/lab/dns/dns-ctl.sh ttl-cname-alt"],
    ["S12 Exp 2: Change A only (ttl-target -> .62)","/lab/dns/dns-ctl.sh ttl-a-change 10.40.0.62"],
    ["S13: Add negtest (10.40.0.60)","/lab/dns/dns-ctl.sh neg-add negtest 10.40.0.60"],
    ["S13: Delete negtest","/lab/dns/dns-ctl.sh neg-del negtest"],
    ["S15: Stop Parent DNS","/lab/dns/dns-ctl.sh stop"],
    ["S15: Start Parent DNS","/lab/dns/dns-ctl.sh start"],
    ["S16/S17: UDP Send alert -> Hospital A",'python3 /lab/app/udp_sender.py send --dest hospital-a.emergency.test --alert-id ALT-DEMO-A --incident-id INC-DEMO-1 --priority CRITICAL --instruction "Prepare Trauma Bay 1"'],
    ["S17: Stop TCP server (only L7 TCP)","/lab/app/tcp-ctl.sh stop"],
    ["S17: TCP server status","/lab/app/tcp-ctl.sh status"],
  ];
  if (n.name === "HTTPclient") return [
    ["S2: Partial frame hold (5s)","python3 /lab/app/tcp_fault_tester.py partial-hold --incident-id INC-DEMO-P --request-id req-demo-p --hold-seconds 5"],
    ["S3: Coalesced + bad frames","python3 /lab/app/tcp_fault_tester.py coalesced --prefix INC-DEMO-C"],
    ["S5: Request-ID conflict",'python3 /lab/app/tcp_client.py submit --incident-id INC-DEMO-1 --origin hospital-a --category CARDIAC --priority LOW --description "TAMPERED" --request-id req-demo-1'],
    ["S7: Drop 1st UDP instruction","/lab/app/udp-ctl.sh arm-drop-first-instruction"],
    ["S8: Drop 1st UDP ACK","/lab/app/udp-ctl.sh arm-drop-first-ack"],
    ["S9: Delay UDP ACK (2.5s)","/lab/app/udp-ctl.sh arm-delay-ack 2.5"],
    ["S10: Stop UDP Receiver","/lab/app/udp-ctl.sh stop"],
    ["S10: Start UDP Receiver","/lab/app/udp-ctl.sh start"],
    ["S12–S15: Flush DNS cache","/lab/dns/dns-ctl.sh flush"],
    ["S12: Query ttl-alias via Resolver (.4)","dig @10.40.0.4 ttl-alias.emergency.test"],
    ["S12: Direct ttl-alias from Auth (.58)","dig @10.40.0.58 ttl-alias.emergency.test +norecurse"],
    ["S12: Compare Auth (.58) then Resolver (.4)","dig @10.40.0.58 ttl-alias.emergency.test +norecurse && dig @10.40.0.4 ttl-alias.emergency.test"],
    ["S12/S13: Dump Resolver live cache","/lab/dns/dns-ctl.sh dump-cache"],
    ["S13: Query negtest via Resolver (.4)","dig @10.40.0.4 negtest.emergency.test"],
    ["S13: Direct negtest from Auth (.58)","dig @10.40.0.58 negtest.emergency.test +norecurse"],
    ["S13: Compare Auth (.58) then Resolver (.4)","dig @10.40.0.58 negtest.emergency.test +norecurse && dig @10.40.0.4 negtest.emergency.test"],
    ["S14: Query Parent center.emergency.test","dig @10.40.0.4 center.emergency.test"],
    ["S14: Query cached Child node.hospital-b","dig @10.40.0.4 node.hospital-b.emergency.test"],
    ["S14: Query uncached Child backup.hospital-b","dig @10.40.0.4 backup.hospital-b.emergency.test"],
    ["S15: Query dispatch.emergency.test","dig @10.40.0.4 dispatch.emergency.test"],
    ["S15: Hold TCP session across DNS stop (10s)","python3 /lab/app/tcp_client.py hold-session --pause 10 --incident-id INC-DEMO-S15"],
    ["S15/S17: TCP List all incidents","python3 /lab/app/tcp_client.py list"],
    ["S16: Submit failover test (req-s16)",'python3 /lab/app/tcp_client.py submit --incident-id INC-S16 --origin hospital-a --category TRAUMA --priority CRITICAL --description "Failover test" --request-id req-s16 --timeout 2.0 --retries 1'],
    ["S17: Ping WebServer IP (10.40.0.58)","ping -c 3 10.40.0.58"],
    ["S17: Check UDP Receiver status & DB","/lab/app/udp-ctl.sh status && /lab/app/udp-ctl.sh dump-db"],
  ];
  if (n.name === "HTTPclientB") return [
    ["S9: Spoof wrong-endpoint UDP ACK","python3 /lab/app/udp_fault_tester.py spoof-ack --target-host center.emergency.test --target-port 9205 --alert-id ALT-DEMO-A --claimed-receiver hospital-a.emergency.test"],
    ["S14: Stop Child DNS","/lab/dns/dns-ctl.sh stop"],
    ["S14: Start Child DNS","/lab/dns/dns-ctl.sh start"],
    ["S14: Child DNS status","/lab/dns/dns-ctl.sh status"],
  ];
  return [];
};
