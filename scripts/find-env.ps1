param(
    [string]$DefaultVmIp = "",
    [string]$DefaultVmUser = "gns3"
)

$ErrorActionPreference = "SilentlyContinue"
if (-not $DefaultVmUser) { $DefaultVmUser = "gns3" }

function First-Existing($paths) {
    foreach ($p in $paths) {
        if ($p -and (Test-Path $p)) { return $p }
    }
    return ""
}

function Find-IpFromVmwareLeases($macColon) {
    if (-not $macColon) { return "" }
    $leaseFiles = @(
        "C:\ProgramData\VMware\vmnetdhcp.leases",
        "C:\ProgramData\VMware\vmnetdhcp.leases~"
    )
    $target = $macColon.Trim().ToLower()
    $bestIp = ""
    foreach ($lf in $leaseFiles) {
        if (-not (Test-Path $lf)) { continue }
        $curIp = ""
        foreach ($line in Get-Content $lf) {
            if ($line -match '^\s*lease\s+(\d+\.\d+\.\d+\.\d+)\s*\{') {
                $curIp = $Matches[1]
            } elseif ($curIp -and $line -match 'hardware\s+ethernet\s+([0-9a-fA-F:]+);') {
                if ($Matches[1].ToLower() -eq $target) {
                    $bestIp = $curIp
                }
            } elseif ($line -match '^\s*\}') {
                $curIp = ""
            }
        }
        if ($bestIp) { return $bestIp }
    }
    return ""
}

# 1. Auto-detect vmrun.exe (VMware Workstation)
$vmrunCmd = (Get-Command vmrun.exe -ErrorAction SilentlyContinue).Source
$vmrun = First-Existing @(
    "C:\software\vmware\vmrun.exe",
    "C:\Program Files (x86)\VMware\VMware Workstation\vmrun.exe",
    "C:\Program Files\VMware\VMware Workstation\vmrun.exe",
    $vmrunCmd
)

# 2. Auto-detect GNS3 VM.vmx (local Documents, OneDrive Documents, and VMware inventory)
$vmRoots = @(
    (Join-Path $env:USERPROFILE "Documents\Virtual Machines"),
    (Join-Path $env:USERPROFILE "OneDrive\Documents\Virtual Machines")
)
$vmxCandidates = @()
foreach ($vr in $vmRoots) {
    $vmxCandidates += (Join-Path $vr "GNS3 VM\GNS3 VM.vmx")
    if (Test-Path $vr) {
        $foundVmx = Get-ChildItem $vr -Filter "*GNS3*.vmx" -Recurse -Depth 2 | Select-Object -First 1
        if ($foundVmx) { $vmxCandidates += $foundVmx.FullName }
    }
}
$invPath = Join-Path $env:APPDATA "VMware\inventory.vmls"
if (Test-Path $invPath) {
    foreach ($line in Get-Content $invPath) {
        if ($line -match '^\s*vmlist\d+\.config\s*=\s*"([^"]*GNS3[^"]*\.vmx)"') {
            $vmxCandidates += $Matches[1]
        }
    }
}
$vmx = First-Existing $vmxCandidates

# Extract VMX MAC address once (used for ARP and VMware DHCP lease lookup)
$vmxMac = ""
if ($vmx -and (Test-Path $vmx)) {
    $macLine = Get-Content $vmx | Select-String '^ethernet0\.(?:generatedAddress|address)\s*=\s*"([^"]+)"' | Select-Object -First 1
    if ($macLine) { $vmxMac = $macLine.Matches[0].Groups[1].Value.Trim() }
}

# 3. Resolve GNS3 VM IP:
#    (a) explicit DefaultVmIp in lab-config.cmd
#    (b) vmrun getGuestIPAddress (when VM is running with VMware Tools)
#    (c) ARP neighbor table matching VMX MAC
#    (d) VMware vmnetdhcp.leases matching VMX MAC (works offline & without VMware Tools)
#    (e) GNS3 gns3_controller.ini remote compute IP
$vmIp = $DefaultVmIp.Trim()
if ((-not $vmIp) -and $vmrun -and $vmx) {
    $guestIp = (& $vmrun getGuestIPAddress $vmx 2>$null | Select-Object -First 1)
    if ($guestIp -match '^\d{1,3}(\.\d{1,3}){3}$') {
        $vmIp = $guestIp.Trim()
    }
}
if ((-not $vmIp) -and $vmxMac) {
    $macDash = ($vmxMac -replace ':', '-').ToUpper()
    $neigh = Get-NetNeighbor -AddressFamily IPv4 | Where-Object {
        $_.LinkLayerAddress -eq $macDash -and $_.IPAddress -match '^\d+\.\d+\.\d+\.\d+$' -and $_.State -ne 'Unreachable'
    } | Select-Object -First 1
    if ($neigh) { $vmIp = $neigh.IPAddress }
}
if ((-not $vmIp) -and $vmxMac) {
    $leaseIp = Find-IpFromVmwareLeases $vmxMac
    if ($leaseIp) { $vmIp = $leaseIp }
}
$ctrlIni = Join-Path $env:APPDATA "GNS3\2.2\gns3_controller.ini"
if ((-not $vmIp) -and (Test-Path $ctrlIni)) {
    try {
        $json = Get-Content $ctrlIni -Raw | ConvertFrom-Json
        foreach ($c in $json.computes) {
            if ($c.host -and $c.host -ne "127.0.0.1" -and $c.host -ne "localhost") {
                $vmIp = $c.host
                break
            }
        }
    } catch {}
}

# 4. Auto-detect gns3.exe
$gns3Cmd = (Get-Command gns3.exe -ErrorAction SilentlyContinue).Source
$gns3Exe = First-Existing @(
    "C:\software\gns3\gns3.exe",
    "C:\Program Files\GNS3\gns3.exe",
    "C:\Program Files (x86)\GNS3\gns3.exe",
    $gns3Cmd
)

# 5. Auto-detect imported IE-P2 / IE-P1 .gns3 project file under %USERPROFILE%\GNS3\projects
$projRoot = Join-Path $env:USERPROFILE "GNS3\projects"
$projFile = ""
$knownProj = Join-Path $projRoot "30f952ba-b6bf-48a1-b4a3-ed3555a81f97\IE-P1-1-1-1-1-1.gns3"
if (Test-Path $knownProj) {
    $projFile = $knownProj
} elseif (Test-Path $projRoot) {
    $cand = Get-ChildItem $projRoot -Filter "*.gns3" -Recurse -Depth 2 |
        Where-Object { $_.Name -match "IE-P2|IE-P1" } |
        Sort-Object LastWriteTime -Descending |
        Select-Object -First 1
    if ($cand) { $projFile = $cand.FullName }
}

Write-Output "GNS3_VM_IP=$vmIp"
Write-Output "GNS3_VM_USER=$DefaultVmUser"
Write-Output "VMRUN=$vmrun"
Write-Output "VMX=$vmx"
Write-Output "GNS3_EXE=$gns3Exe"
Write-Output "PROJECT_FILE=$projFile"
