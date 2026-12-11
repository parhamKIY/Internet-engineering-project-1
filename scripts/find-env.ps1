param(
    [string]$DefaultVmIp = "192.168.86.128",
    [string]$DefaultVmUser = "gns3"
)

$ErrorActionPreference = "SilentlyContinue"

function First-Existing($paths) {
    foreach ($p in $paths) {
        if ($p -and (Test-Path $p)) { return $p }
    }
    return ""
}

# 1. Resolve GNS3 VM IP (prefer lab-config value; fallback to gns3_controller.ini remote compute IP)
$vmIp = $DefaultVmIp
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

# 2. Auto-detect vmrun.exe (VMware Workstation)
$vmrunCmd = (Get-Command vmrun.exe -ErrorAction SilentlyContinue).Source
$vmrun = First-Existing @(
    "C:\software\vmware\vmrun.exe",
    "C:\Program Files (x86)\VMware\VMware Workstation\vmrun.exe",
    "C:\Program Files\VMware\VMware Workstation\vmrun.exe",
    $vmrunCmd
)

# 3. Auto-detect GNS3 VM.vmx
$vmRoot = Join-Path $env:USERPROFILE "Documents\Virtual Machines"
$vmxCandidates = @(
    (Join-Path $vmRoot "GNS3 VM\GNS3 VM.vmx")
)
if (Test-Path $vmRoot) {
    $foundVmx = Get-ChildItem $vmRoot -Filter "*GNS3*.vmx" -Recurse -Depth 2 | Select-Object -First 1
    if ($foundVmx) { $vmxCandidates += $foundVmx.FullName }
}
$vmx = First-Existing $vmxCandidates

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
