@echo off
setlocal
set "GNS3_VM_IP=192.168.86.128"

call "%~dp0Start-GNS3-VM.cmd"
if not %ERRORLEVEL%==0 goto fail_pause

powershell -NoProfile -Command "try { $c = New-Object System.Net.Sockets.TcpClient; $ar = $c.BeginConnect('127.0.0.1', 3080, $null, $null); if ($ar.AsyncWaitHandle.WaitOne(1500)) { $c.EndConnect($ar); $c.Close(); exit 0 } } catch {} exit 1"
if not %ERRORLEVEL%==0 goto no_gns3

echo Releasing any previous dashboard tunnel on port 38120...
powershell -NoProfile -Command "$ErrorActionPreference='SilentlyContinue'; $pids = Get-NetTCPConnection -LocalPort 38120 -State Listen | Select-Object -ExpandProperty OwningProcess -Unique; foreach ($procId in $pids) { if ($procId -gt 4) { Stop-Process -Id $procId -Force } }"

echo Starting MedNet Ops Dashboard at http://127.0.0.1:38120/ ...
echo Keep this window open while using the dashboard. Press Ctrl+C to stop.
start "" /b cmd /c "timeout /t 2 /nobreak >nul & start http://127.0.0.1:38120/"
ssh -t -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -R 38100:127.0.0.1:3080 -L 38120:127.0.0.1:38120 gns3@%GNS3_VM_IP% "/home/gns3/ie-p1-dashboard/run.sh"
if not %ERRORLEVEL%==0 goto fail_pause
exit /b 0

:no_gns3
echo Local GNS3 server on port 3080 is not running yet.
echo Please open GNS3 GUI first using Start-Lab.cmd, then re-run Start-Dashboard.cmd.
goto fail_pause

:fail_pause
echo.
echo Dashboard stopped or encountered an error.
pause
exit /b 1
