@echo off
setlocal
if exist "%~dp0lab-config.cmd" call "%~dp0lab-config.cmd"

for /f "usebackq tokens=1,* delims==" %%A in (`powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\find-env.ps1" -DefaultVmIp "%GNS3_VM_IP%" -DefaultVmUser "%GNS3_VM_USER%"`) do set "%%A=%%B"

if "%GNS3_EXE%"=="" goto missing_gns3

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\cleanup-windows.ps1"
if not %ERRORLEVEL%==0 goto fail_pause

echo [2/4] Ensuring GNS3 VM is running...
call "%~dp0Start-GNS3-VM.cmd"
if not %ERRORLEVEL%==0 goto fail_pause

if "%GNS3_VM_IP%"=="" for /f "usebackq tokens=1,* delims==" %%A in (`powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\find-env.ps1" -DefaultVmUser "%GNS3_VM_USER%"`) do if "%%A"=="GNS3_VM_IP" set "GNS3_VM_IP=%%B"

echo [3/4] Checking GNS3 VM compute state...
ssh -o BatchMode=yes -o ConnectTimeout=5 %GNS3_VM_USER%@%GNS3_VM_IP% "test -x /home/gns3/ie-p1-dashboard/reset-vm.sh && /home/gns3/ie-p1-dashboard/reset-vm.sh" 2>nul
if not %ERRORLEVEL%==0 echo [3/4] SSH reset skipped ^(key auth not configured or script not installed yet^), continuing...

set /a WAIT_VM=0
:wait_vm_clean
set /a WAIT_VM+=1
curl.exe --noproxy "*" -sf --max-time 2 "http://%GNS3_VM_IP%:80/v2/version" >nul 2>&1
if %ERRORLEVEL%==0 goto launch_gui
if %WAIT_VM% GEQ 15 goto fail_pause
ping -n 2 127.0.0.1 >nul
goto wait_vm_clean

:launch_gui
if not "%PROJECT_FILE%"=="" if exist "%PROJECT_FILE%" goto launch_with_project
echo [4/4] Launching GNS3 GUI...
start "" "%GNS3_EXE%"
exit /b 0

:launch_with_project
echo [4/4] Launching GNS3 GUI and opening project automatically...
echo       %PROJECT_FILE%
start "" "%GNS3_EXE%" "%PROJECT_FILE%"
exit /b 0

:missing_gns3
echo Could not locate gns3.exe automatically. Please install GNS3 or add it to PATH.
pause
exit /b 1

:fail_pause
echo.
echo Could not complete GNS3 startup. See message above.
pause
exit /b 1
