param(
    [Parameter(Mandatory = $true)][string]$VmIp,
    [string]$VmUser = "gns3",
    [string]$ProjectFile = ""
)

$ErrorActionPreference = "Stop"

# Read local GNS3 server BasicAuth credentials from %APPDATA%\GNS3\2.2\gns3_server.ini
$iniPath = Join-Path $env:APPDATA "GNS3\2.2\gns3_server.ini"
$gnsUser = ""
$gnsPass = ""
$inServer = $false

if (Test-Path $iniPath) {
    foreach ($raw in Get-Content $iniPath) {
        $line = $raw.Trim()
        if ($line -match '^\[(.+)\]$') {
            $inServer = ($Matches[1].Trim() -ieq "Server")
            continue
        }
        if ($inServer -and $line -match '^([^=#;]+)=(.*)$') {
            $k = $Matches[1].Trim()
            $v = $Matches[2].Trim()
            if ($k -ieq "user") { $gnsUser = $v }
            elseif ($k -ieq "password") { $gnsPass = $v }
        }
    }
}

$projId = ""
if ($ProjectFile -and (Test-Path $ProjectFile)) {
    $parentName = Split-Path -Leaf (Split-Path -Parent $ProjectFile)
    if ($parentName -match '^[0-9a-fA-F-]{36}$') {
        $projId = $parentName
    }
}

$envLines = @()
if ($gnsUser) { $envLines += "GNS3_USER=$gnsUser" }
if ($gnsPass) { $envLines += "GNS3_PASS=$gnsPass" }
if ($projId)  { $envLines += "GNS3_PROJECT=$projId" }

$payload = ($envLines -join "`n") + "`n"
$payload | ssh "${VmUser}@${VmIp}" "mkdir -p ~/.config && tr -d '\r' > ~/.config/ie-p1-dashboard.env && chmod 600 ~/.config/ie-p1-dashboard.env"
if ($LASTEXITCODE -ne 0) {
    Write-Host "[Auth] Warning: Could not sync dashboard env to GNS3 VM."
    exit $LASTEXITCODE
}
Write-Host "[Auth] Synced local GNS3 server auth & project binding to GNS3 VM securely."
