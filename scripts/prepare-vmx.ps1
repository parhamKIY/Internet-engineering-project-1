param(
    [string]$VmrunPath = "",
    [string]$VmxPath = ""
)

$ErrorActionPreference = 'SilentlyContinue'
if (-not $VmxPath) {
    $VmxPath = Join-Path $env:USERPROFILE 'Documents\Virtual Machines\GNS3 VM\GNS3 VM.vmx'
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

if (Test-Path $VmxPath) {
    $lines = Get-Content $VmxPath | Where-Object { $_ -notmatch '^vhv\.enable\s*=' }
    $lines += 'vhv.enable = "FALSE"'
    [IO.File]::WriteAllLines($VmxPath, $lines, [Text.UTF8Encoding]::new($false))
    Write-Host '[VM] VMX verified (vhv.enable = FALSE) and stale locks cleared.'
}
exit 0
