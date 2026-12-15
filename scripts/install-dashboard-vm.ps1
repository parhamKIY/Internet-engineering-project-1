param(
    [Parameter(Mandatory = $true)][string]$VmIp,
    [string]$VmUser = "gns3"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$dashDir = Join-Path $root "dashboard"

if (-not (Test-Path $dashDir)) {
    Write-Host "[Setup] dashboard/ directory not found at $dashDir"
    exit 1
}

Write-Host "[Setup] Installing MedNet Ops dashboard on ${VmUser}@${VmIp}:/home/gns3/ie-p1-dashboard ..."

# Build a clean POSIX tar stream in memory with LF endings for scripts and deploy in one SSH call
# Find a real Python binary (skip Windows Store App Execution Alias stub under WindowsApps)
$py = $null
foreach ($name in @("python", "python3", "py")) {
    $cand = Get-Command $name -ErrorAction SilentlyContinue
    if ($cand -and ($cand.Source -notmatch '\\Microsoft\\WindowsApps\\')) {
        & $cand.Source --version *> $null
        if ($LASTEXITCODE -eq 0) {
            $py = $cand
            break
        }
    }
}

if ($py) {
    $pyCode = @'
import io, os, pathlib, subprocess, sys, tarfile
dash = pathlib.Path(sys.argv[1])
target = sys.argv[2]
buf = io.BytesIO()
with tarfile.open(fileobj=buf, mode="w") as tf:
    for root, dirs, files in os.walk(dash):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for fn in files:
            if fn.endswith(".pyc"):
                continue
            fp = pathlib.Path(root) / fn
            rel = fp.relative_to(dash).as_posix()
            data = fp.read_bytes()
            if fp.suffix.lower() in (".sh", ".py", ".html", ".css", ".js"):
                data = data.replace(b"\r\n", b"\n")
            info = tarfile.TarInfo(name=rel)
            info.size = len(data)
            info.mode = 0o755 if fp.suffix.lower() == ".sh" else 0o644
            tf.addfile(info, io.BytesIO(data))
subprocess.run(
    ["ssh", target, "mkdir -p /home/gns3/ie-p1-dashboard && tar -xf - -C /home/gns3/ie-p1-dashboard && chmod 755 /home/gns3/ie-p1-dashboard/run.sh /home/gns3/ie-p1-dashboard/reset-vm.sh"],
    input=buf.getvalue(),
    check=True,
)
print("[Setup] MedNet Ops dashboard installed on GNS3 VM successfully.")
'@
    $pyCode | & $py.Source - $dashDir "${VmUser}@${VmIp}"
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} else {
    # Fallback using native Windows tar.exe + ssh (no Python required on Windows!)
    ssh "${VmUser}@${VmIp}" "mkdir -p /home/gns3/ie-p1-dashboard"
    tar.exe -cf - -C "$dashDir" --exclude="__pycache__" . | ssh "${VmUser}@${VmIp}" "tar -xf - -C /home/gns3/ie-p1-dashboard && sed -i 's/\r$//' /home/gns3/ie-p1-dashboard/run.sh /home/gns3/ie-p1-dashboard/reset-vm.sh && chmod 755 /home/gns3/ie-p1-dashboard/run.sh /home/gns3/ie-p1-dashboard/reset-vm.sh"
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    Write-Host "[Setup] MedNet Ops dashboard installed on GNS3 VM successfully."
}
