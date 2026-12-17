@echo off
setlocal
if exist "%~dp0lab-config.cmd" call "%~dp0lab-config.cmd"

for /f "usebackq tokens=1,* delims==" %%A in (`powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\find-env.ps1" -DefaultVmIp "%GNS3_VM_IP%" -DefaultVmUser "%GNS3_VM_USER%"`) do set "%%A=%%B"

if "%GNS3_VM_IP%"=="" goto boot_vm

echo [VM] Checking GNS3 VM at %GNS3_VM_IP%...
curl.exe --noproxy "*" -sf --max-time 2 "http://%GNS3_VM_IP%:80/v2/version" >nul 2>&1
if %ERRORLEVEL%==0 goto vm_ready

:boot_vm
if "%VMRUN%"=="" goto missing_vmrun
if "%VMX%"=="" goto missing_vmx

echo [VM] Preparing VMX configuration and cleaning stale locks...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\prepare-vmx.ps1" -VmrunPath "%VMRUN%" -VmxPath "%VMX%"

echo [VM] Starting GNS3 VM in headless mode...
"%VMRUN%" -T ws start "%VMX%" nogui
if not %ERRORLEVEL%==0 goto vm_fail

if not "%GNS3_VM_IP%"=="" goto wait_api
echo [VM] Detecting GNS3 VM guest IP address...
set /a IP_TRIES=0
:wait_ip_loop
set /a IP_TRIES+=1
for /f "usebackq tokens=1,* delims==" %%A in (`powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\find-env.ps1" -DefaultVmUser "%GNS3_VM_USER%"`) do if "%%A"=="GNS3_VM_IP" set "GNS3_VM_IP=%%B"
if not "%GNS3_VM_IP%"=="" goto wait_api
if %IP_TRIES% GEQ 30 goto missing_ip
ping -n 3 127.0.0.1 >nul
goto wait_ip_loop

:wait_api
echo [VM] Waiting for GNS3 VM API at http://%GNS3_VM_IP%:80 ...
set /a TRIES=0
:wait_loop
set /a TRIES+=1
curl.exe --noproxy "*" -sf --max-time 2 "http://%GNS3_VM_IP%:80/v2/version" >nul 2>&1
if %ERRORLEVEL%==0 goto vm_started
if %TRIES% GEQ 45 goto vm_timeout
ping -n 3 127.0.0.1 >nul
goto wait_loop

:vm_started
echo [VM] GNS3 VM is up and ready at http://%GNS3_VM_IP%:80
exit /b 0

:vm_ready
echo [VM] GNS3 VM is already running and ready at http://%GNS3_VM_IP%:80
exit /b 0

:missing_ip
echo [VM] Could not determine GNS3 VM IP. Set GNS3_VM_IP in lab-config.cmd.
exit /b 1

:missing_vmrun
echo [VM] GNS3 VM is not reachable at %GNS3_VM_IP% and vmrun.exe was not found.
echo [VM] Please start GNS3 VM manually in VMware/VirtualBox and verify GNS3_VM_IP in lab-config.cmd.
exit /b 1

:missing_vmx
echo [VM] GNS3 VM is not reachable at %GNS3_VM_IP% and GNS3 VM.vmx was not found in Documents\Virtual Machines.
echo [VM] Please start GNS3 VM manually and verify GNS3_VM_IP in lab-config.cmd.
exit /b 1

:vm_timeout
echo [VM] Timed out waiting for GNS3 VM API at http://%GNS3_VM_IP%:80.
echo [VM] Verify GNS3_VM_IP in lab-config.cmd matches the IP shown on the GNS3 VM screen.
exit /b 1

:vm_fail
echo [VM] Failed to start GNS3 VM. Check VMware Workstation.
exit /b 1
