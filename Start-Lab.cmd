@echo off
setlocal
set "PROJECT_FILE=%USERPROFILE%\GNS3\projects\30f952ba-b6bf-48a1-b4a3-ed3555a81f97\IE-P1-1-1-1-1-1.gns3"
set "GNS3_VM_IP=192.168.86.128"

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\cleanup-windows.ps1"
if not %ERRORLEVEL%==0 goto fail_pause

echo [2/4] Ensuring GNS3 VM is running...
call "%~dp0Start-GNS3-VM.cmd"
if not %ERRORLEVEL%==0 goto fail_pause

echo [3/4] Checking GNS3 VM compute state...
ssh -o BatchMode=yes -o ConnectTimeout=5 gns3@%GNS3_VM_IP% "/home/gns3/ie-p1-dashboard/reset-vm.sh"
if not %ERRORLEVEL%==0 echo [3/4] Warning: SSH check skipped, continuing...

set /a WAIT_VM=0
:wait_vm_clean
set /a WAIT_VM+=1
curl.exe --noproxy "*" -sf --max-time 2 "http://%GNS3_VM_IP%:80/v2/version" >nul 2>&1
if %ERRORLEVEL%==0 goto launch_gui
if %WAIT_VM% GEQ 15 goto fail_pause
timeout /t 1 /nobreak >nul
goto wait_vm_clean

:launch_gui
if exist "%PROJECT_FILE%" goto launch_with_project
echo [4/4] Launching GNS3 GUI...
start "" "C:\software\gns3\gns3.exe"
exit /b 0

:launch_with_project
echo [4/4] Launching GNS3 GUI and opening project automatically...
start "" "C:\software\gns3\gns3.exe" "%PROJECT_FILE%"
exit /b 0

:fail_pause
echo.
echo Could not complete GNS3 startup. See message above.
pause
exit /b 1
