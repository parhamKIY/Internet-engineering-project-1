param(
    [switch]$CheckOnly
)

$ErrorActionPreference = 'SilentlyContinue'
$gns3Dir = Join-Path $env:APPDATA 'GNS3\2.2'
$iniPath = Join-Path $gns3Dir 'gns3_server.ini'

if ($CheckOnly) {
    $procs = Get-Process gns3, gns3server, ubridge, vpcs, dynamips
    $listeners = Get-NetTCPConnection -LocalPort 3080 -State Listen | Select-Object -ExpandProperty OwningProcess -Unique
    Write-Host "[CheckOnly] GNS3 processes: $($procs.Count), Port 3080 listeners: $($listeners -join ',')"
    exit 0
}

# 1. Try graceful shutdown of local GNS3 server first so open projects close cleanly
$gnsProcs = Get-Process gns3, gns3server, ubridge, vpcs, dynamips
if ($gnsProcs) {
    Write-Host "[1/4] Closing existing GNS3 session gracefully..."
    if (Test-Path $iniPath) {
        $ini = Get-Content $iniPath
        $uMatch = $ini | Select-String '^user\s*=\s*(.+)$'
        $pMatch = $ini | Select-String '^password\s*=\s*(.+)$'
        if ($uMatch -and $pMatch) {
            $u = $uMatch.Matches[0].Groups[1].Value.Trim()
            $p = $pMatch.Matches[0].Groups[1].Value.Trim()
            if ($u -and $p) {
                & curl.exe --noproxy '*' -s --max-time 2 -u "${u}:${p}" -X POST "http://127.0.0.1:3080/v2/shutdown" | Out-Null
                # Wait up to 25s for gns3server to gracefully stop GNS3 VM and release port 3080
                for ($w = 0; $w -lt 25; $w++) {
                    $srv = Get-Process gns3server -ErrorAction SilentlyContinue
                    $portBusy = Get-NetTCPConnection -LocalPort 3080 -State Listen -ErrorAction SilentlyContinue
                    if (-not $srv -and -not $portBusy) { break }
                    Start-Sleep -Seconds 1
                }
            }
        }
    }

    # Force-stop any remaining GNS3 / emulator processes
    $stillRunning = Get-Process gns3, gns3server, ubridge, vpcs, dynamips
    if ($stillRunning) {
        Write-Host "[1/4] Stopping remaining GNS3 processes: $(($stillRunning | Select-Object -ExpandProperty Name -Unique) -join ', ')"
        $stillRunning | Stop-Process -Force
        Start-Sleep -Milliseconds 700
    }
}

# 2. Free TCP port 3080 if any lingering process is still holding it
$listeners = Get-NetTCPConnection -LocalPort 3080 -State Listen | Select-Object -ExpandProperty OwningProcess -Unique
foreach ($procId in $listeners) {
    if ($procId -gt 4) {
        $proc = Get-Process -Id $procId
        Write-Host "[1/4] Releasing TCP port 3080 held by $($proc.Name) (PID $procId)..."
        Stop-Process -Id $procId -Force
    }
}
for ($i = 0; $i -lt 10; $i++) {
    if (-not (Get-NetTCPConnection -LocalPort 3080 -State Listen)) { break }
    Start-Sleep -Milliseconds 500
}

# 3. Remove stale PID lock files so 'Another GNS3 is running' never triggers
Remove-Item -Force (Join-Path $gns3Dir 'gns3_gui.pid'), (Join-Path $gns3Dir 'gns3_server.pid')

# 4. Verify port 3080 is now free
$stillBusy = Get-NetTCPConnection -LocalPort 3080 -State Listen
if ($stillBusy) {
    Write-Host "[1/4] WARNING: Port 3080 is still occupied. Try running Start-Lab.cmd as Administrator."
    exit 1
}

Write-Host "[1/4] Windows GNS3 state and port 3080 are clean."
exit 0
