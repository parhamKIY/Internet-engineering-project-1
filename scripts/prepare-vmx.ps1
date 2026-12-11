$ErrorActionPreference = 'SilentlyContinue'
$vmrun = 'C:\software\vmware\vmrun.exe'
$vmx = Join-Path $env:USERPROFILE 'Documents\Virtual Machines\GNS3 VM\GNS3 VM.vmx'

$running = & $vmrun list 2>$null
if ($running -match 'GNS3 VM\.vmx') {
    Write-Host '[VM] GNS3 VM process is already running in VMware.'
    exit 0
}

Remove-Item -Recurse -Force ($vmx + '.lck')

if (Test-Path $vmx) {
    $lines = Get-Content $vmx | Where-Object { $_ -notmatch '^vhv\.enable\s*=' }
    $lines += 'vhv.enable = "FALSE"'
    [IO.File]::WriteAllLines($vmx, $lines, [Text.UTF8Encoding]::new($false))
    Write-Host '[VM] VMX verified (vhv.enable = FALSE) and stale locks cleared.'
}
exit 0
