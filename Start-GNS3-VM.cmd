@echo off
setlocal
set "VMRUN=C:\software\vmware\vmrun.exe"
set "VMX=%USERPROFILE%\Documents\Virtual Machines\GNS3 VM\GNS3 VM.vmx"
set "GNS3_VM_IP=192.168.86.128"

echo [VM] Checking GNS3 VM at %GNS3_VM_IP%...
curl.exe --noproxy "*" -sf --max-time 2 "http://%GNS3_VM_IP%:80/v2/version" >nul 2>&1
if %ERRORLEVEL%==0 goto vm_ready

echo [VM] Preparing VMX configuration and cleaning stale locks...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\prepare-vmx.ps1"

echo [VM] Starting GNS3 VM in headless mode...
"%VMRUN%" -T ws start "%VMX%" nogui
if not %ERRORLEVEL%==0 goto vm_fail

echo [VM] Waiting for GNS3 VM API at http://%GNS3_VM_IP%:80 ...
set /a TRIES=0
:wait_loop
set /a TRIES+=1
curl.exe --noproxy "*" -sf --max-time 2 "http://%GNS3_VM_IP%:80/v2/version" >nul 2>&1
if %ERRORLEVEL%==0 goto vm_started
if %TRIES% GEQ 45 goto vm_timeout
timeout /t 2 /nobreak >nul
goto wait_loop

:vm_started
echo [VM] GNS3 VM is up and ready at http://%GNS3_VM_IP%:80
exit /b 0

:vm_ready
echo [VM] GNS3 VM is already running and ready at http://%GNS3_VM_IP%:80
exit /b 0

:vm_timeout
echo [VM] Timed out waiting for GNS3 VM API at http://%GNS3_VM_IP%:80.
exit /b 1

:vm_fail
echo [VM] Failed to start GNS3 VM. Check VMware Workstation.
exit /b 1
