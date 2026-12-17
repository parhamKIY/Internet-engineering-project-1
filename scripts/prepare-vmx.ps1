param(
    [string]$VmrunPath = "",
    [string]$VmxPath = ""
)

$ErrorActionPreference = 'SilentlyContinue'
if (-not $VmxPath) {
    $VmxPath = Join-Path $env:USERPROFILE 'Documents\Virtual Machines\GNS3 VM\GNS3 VM.vmx'
}

# 1. Ensure VMware Authorization Service (VMAuthdService) is running; otherwise vmrun fails with "Unknown error".
$authSvc = Get-Service -Name 'VMAuthdService' -ErrorAction SilentlyContinue
if ($authSvc -and $authSvc.Status -ne 'Running') {
    Write-Host '[VM] VMware Authorization Service (VMAuthdService) is stopped; starting it...'
    try {
        Start-Service -Name 'VMAuthdService' -ErrorAction Stop
    } catch {
        try {
            Start-Process -FilePath 'sc.exe' -ArgumentList 'start VMAuthdService' -Verb RunAs -Wait -WindowStyle Hidden -ErrorAction Stop
            Start-Sleep -Seconds 1
        } catch {
            Write-Host '[VM] Could not start VMAuthdService automatically. Please open VMware Workstation or run as Administrator.'
        }
    }
}

if ($VmrunPath -and (Test-Path $VmrunPath)) {
    $running = & $VmrunPath list 2>$null
    if ($running -match [regex]::Escape((Split-Path -Leaf $VmxPath))) {
        Write-Host '[VM] GNS3 VM process is already running in VMware.'
        exit 0
    }
}

if (Test-Path ($VmxPath + '.lck')) {
    Remove-Item -Recurse -Force ($VmxPath + '.lck')
}

# 2. Adaptive Hyper-V guard:
# On Windows 10/11 machines with Hyper-V / WSL2 active (HypervisorPresent = True),
# VMware Workstation refuses to boot a VM with vhv.enable = "TRUE".
# On machines without Hyper-V, leave vhv.enable untouched.
$hyperVActive = $false
try {
    $cs = Get-CimInstance Win32_ComputerSystem -ErrorAction Stop
    if ($cs.HypervisorPresent) { $hyperVActive = $true }
} catch {}

if ($hyperVActive -and (Test-Path $VmxPath)) {
    $raw = Get-Content $VmxPath -Raw
    if ($raw -notmatch '(?m)^vhv\.enable\s*=\s*"FALSE"\s*$') {
        $lines = Get-Content $VmxPath | Where-Object { $_ -notmatch '^vhv\.enable\s*=' }
        $lines += 'vhv.enable = "FALSE"'
        [IO.File]::WriteAllLines($VmxPath, $lines, [Text.UTF8Encoding]::new($false))
        Write-Host '[VM] Hyper-V/WSL2 detected -> enforced vhv.enable = "FALSE" and cleared stale locks.'
        exit 0
    }
}

Write-Host '[VM] VMX ready and stale locks cleared.'
exit 0
