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
    ...(n.name === "R3" ? [["NAT rules (nftables)","nft list ruleset"],["TCP conntrack","conntrack -L -p tcp"],["Ping external host","ping -c 4 198.51.100.2"]]
      : [["Ping direct R3 link","ping -c 4 "+(n.name === "R1" ? "10.40.0.70" : "10.40.0.74")],
        ["Direct link status","ip -br link show eth0"],["Failover: disable direct link","ip link set eth0 down"],["Recovery: re-enable direct link","ip link set eth0 up"]])];
  if (n.name === "WebServer") return [
    ["TCP Server status","/lab/app/tcp-ctl.sh status"],
    ["TCP Dump SQLite DB","/lab/app/tcp-ctl.sh dump-db"],
    ["TCP List incidents (Admin)","python3 /lab/app/tcp_admin.py list"],
    ["TCP Update -> IN_PROGRESS","python3 /lab/app/tcp_admin.py update --incident-id INC-DEMO-1 --status IN_PROGRESS"],
    ["TCP Update -> RESOLVED","python3 /lab/app/tcp_admin.py update --incident-id INC-DEMO-1 --status RESOLVED"],
    ["Fault S4: Arm drop-before-ACK","/lab/app/tcp-ctl.sh arm-drop-before-ack"],
    ["Crash S6: SIGKILL TCP server","/lab/app/tcp-ctl.sh kill-hard"],
    ["TCP Start / Stop / Logs","/lab/app/tcp-ctl.sh start && /lab/app/tcp-ctl.sh logs 15"],
    ["Parent DNS status","/lab/dns/dns-ctl.sh status"],
    ["Direct Auth query (aa flag)","dig @10.40.0.58 dispatch.emergency.test +norecurse"],
    ["Direct Referral for Hospital B","dig @10.40.0.58 node.hospital-b.emergency.test +norecurse"],
    ["Migration: dispatch → Backup","/lab/dns/dns-ctl.sh switch-to-backup"],
    ["Migration: dispatch → Primary","/lab/dns/dns-ctl.sh switch-to-primary"],
    ["TTL Exp 1: change CNAME","/lab/dns/dns-ctl.sh ttl-cname-alt"],
    ["TTL Exp 2: change A → .62","/lab/dns/dns-ctl.sh ttl-a-change 10.40.0.62"],
    ["TTL Reset","/lab/dns/dns-ctl.sh ttl-reset"],
    ["Neg Cache: add negtest","/lab/dns/dns-ctl.sh neg-add negtest 10.40.0.60"],
    ["Neg Cache: del negtest","/lab/dns/dns-ctl.sh neg-del negtest"],
    ["Stop / Start Parent DNS","/lab/dns/dns-ctl.sh stop"],
  ];
  if (n.name === "HTTPclient") return [
    ["TCP Submit incident (Hospital A)",'python3 /lab/app/tcp_client.py submit --incident-id INC-DEMO-1 --origin hospital-a --category CARDIAC --priority CRITICAL --description "Demo cardiac alert" --request-id req-demo-1'],
    ["TCP List all incidents","python3 /lab/app/tcp_client.py list"],
    ["TCP Status INC-DEMO-1","python3 /lab/app/tcp_client.py status --incident-id INC-DEMO-1"],
    ["Test S2: Partial frame hold (5s)","python3 /lab/app/tcp_fault_tester.py partial-hold --incident-id INC-DEMO-P --request-id req-demo-p --hold-seconds 5"],
    ["Test S3: Coalesced + bad frames","python3 /lab/app/tcp_fault_tester.py coalesced --prefix INC-DEMO-C"],
    ["Test S1: Invalid request suite","python3 /lab/app/tcp_fault_tester.py invalid-suite"],
    ["Resolver status","/lab/dns/dns-ctl.sh status"],
    ["Dump live DNS cache","/lab/dns/dns-ctl.sh dump-cache"],
    ["Flush DNS cache","/lab/dns/dns-ctl.sh flush"],
    ["Resolve service CNAME chain","dig @10.40.0.4 reports.emergency.test"],
    ["Delegation query (Hospital B)","dig @10.40.0.4 node.hospital-b.emergency.test"],
    ["Parent Referral check","dig @10.40.0.58 node.hospital-b.emergency.test +norecurse"],
    ["TTL test (Resolver vs Auth)","dig @10.40.0.4 ttl-alias.emergency.test +noall +answer && dig @10.40.0.58 ttl-alias.emergency.test +norecurse +noall +answer"],
    ["Neg Cache test (NXDOMAIN)","dig @10.40.0.4 negtest.emergency.test"],
  ];
  if (n.name === "HTTPclientB") return [
    ["TCP Submit incident (Hospital B)",'python3 /lab/app/tcp_client.py submit --incident-id INC-DEMO-B1 --origin hospital-b --category TRAUMA --priority HIGH --description "Hospital B trauma arrival" --request-id req-demo-b1'],
    ["TCP List all incidents","python3 /lab/app/tcp_client.py list"],
    ["Backup TCP Server status","/lab/app/tcp-ctl.sh status"],
    ["Child DNS status","/lab/dns/dns-ctl.sh status"],
    ["Direct Child Auth query (aa)","dig @10.40.0.36 node.hospital-b.emergency.test +norecurse"],
    ["Stop Child DNS (Scenario 14)","/lab/dns/dns-ctl.sh stop"],
    ["Start Child DNS","/lab/dns/dns-ctl.sh start"],
    ["Resolve via Resolver","dig @10.40.0.4 dispatch.emergency.test"],
  ];
  return [...linuxGuide.slice(0,3),["Listening ports","ss -lntp"],["Ping command center","ping -c 4 10.40.0.58"]];
};
