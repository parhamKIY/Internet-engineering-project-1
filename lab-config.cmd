@echo off
rem ========================================================================
rem  Local GNS3 VM configuration
rem  Leave GNS3_VM_IP empty to auto-discover the active GNS3 VM IP on ANY
rem  machine (via vmrun, VMware DHCP leases / ARP, or gns3_controller.ini).
rem  Only set an explicit IP here if you want to override auto-discovery.
rem ========================================================================
set "GNS3_VM_IP="
set "GNS3_VM_USER=gns3"
