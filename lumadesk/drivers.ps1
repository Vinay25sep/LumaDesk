# Finds a driver for one USB device on Windows Update and installs it. Nothing else is installed.
# Exit codes: 0 installed, 2 none available, 3 failed, 4 installed but the PC must restart.
param([Parameter(Mandatory)][string]$Ids, [switch]$SearchOnly)
$ErrorActionPreference = 'Stop'
try {
    $wanted = $Ids.Split('|')
    & "$env:SystemRoot\System32\pnputil.exe" /scan-devices | Out-Null
    $session = New-Object -ComObject Microsoft.Update.Session
    $session.ClientApplicationID = 'LumaDesk'
    $searcher = $session.CreateUpdateSearcher()
    $searcher.ServerSelection = 2                      # Windows Update itself
    $chosen = New-Object -ComObject Microsoft.Update.UpdateColl
    foreach ($update in $searcher.Search("IsInstalled=0 and Type='Driver'").Updates) {
        if ($wanted -contains $update.DriverHardwareID) {
            if (-not $update.EulaAccepted) { $update.AcceptEula() }
            [void]$chosen.Add($update)
        }
    }
    if ($chosen.Count -eq 0) { exit 2 }
    if ($SearchOnly) { exit 0 }
    $get = $session.CreateUpdateDownloader(); $get.Updates = $chosen
    if ($get.Download().ResultCode -notin 2, 3) { exit 3 }
    $put = $session.CreateUpdateInstaller(); $put.Updates = $chosen
    $done = $put.Install()
    if ($done.ResultCode -notin 2, 3) { exit 3 }
    & "$env:SystemRoot\System32\pnputil.exe" /scan-devices | Out-Null
    if ($done.RebootRequired) { exit 4 }
    exit 0
} catch { exit 3 }
