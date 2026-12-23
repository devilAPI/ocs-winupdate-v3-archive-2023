
$ErrorActionPreference = 'SilentlyContinue'
$rows = @()
$err = ''
$lastSearch = ''
$lastInstall = ''
$svcState = 'not found'

try {
    $au = New-Object -ComObject 'Microsoft.Update.AutoUpdate'
    $res = $au.Results
    if ($res.LastSearchSuccessDate) { $lastSearch = $res.LastSearchSuccessDate.ToString('s') }
    if ($res.LastInstallationSuccessDate) { $lastInstall = $res.LastInstallationSuccessDate.ToString('s') }
} catch {
    $err = $_.Exception.Message
}

$svc = Get-Service -Name wuauserv -ErrorAction SilentlyContinue
if ($svc) { $svcState = $svc.Status.ToString() }
$pending = Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired'

$ops = @{ 1 = 'Installation'; 2 = 'Uninstallation'; 3 = 'Other' }
$stats = @{ 1 = 'In progress'; 2 = 'Succeeded'; 3 = 'Succeeded with errors'; 4 = 'Failed'; 5 = 'Aborted' }
$seen = @{}

function New-Row {
    param($kb, $title, $date, $op, $st, $rc, $url, $desc, $src)
    [ordered]@{
        KB = $kb; TITLE = $title; DATE = $date; OPERATION = $op
        STATUS = $st; RESULT_CODE = $rc; SUPPORT_URL = $url
        DESCRIPTION = $desc; SOURCE = $src
        LAST_SEARCH = $lastSearch; LAST_INSTALL = $lastInstall
        PENDING_REBOOT = [string]$pending; SERVICE_STATE = $svcState
        ERROR = $err
    }
}

try {
    $session = New-Object -ComObject 'Microsoft.Update.Session'
    $searcher = $session.CreateUpdateSearcher()
    $count = $searcher.GetTotalHistoryCount()
    $history = $searcher.QueryHistory(0, $count)
    foreach ($u in $history) {
        $kb = ''
        if ($u.Title -match '(KB[0-9]{6,7})') { $kb = $Matches[1] }
        if (-not $kb) { continue }
        $seen[$kb] = $true
        $op = [string]$ops[[int]$u.Operation]
        if (-not $op) { $op = 'Other' }
        $st = [string]$stats[[int]$u.ResultCode]
        if (-not $st) { $st = 'Unknown' }
        $dt = ''
        if ($u.Date) { $dt = $u.Date.ToString('s') }
        $rows += New-Row $kb ([string]$u.Title) $dt $op $st ([string]$u.ResultCode) ([string]$u.SupportUrl) ([string]$u.Description) 'history'
    }
} catch {
    $err = ($err + ' ' + $_.Exception.Message).Trim()
}

try {
    foreach ($hf in (Get-HotFix)) {
        if ($hf.HotFixID -and -not $seen.ContainsKey($hf.HotFixID)) {
            $dt = ''
            if ($hf.InstalledOn) { $dt = $hf.InstalledOn.ToString('s') }
            $rows += New-Row ([string]$hf.HotFixID) ([string]$hf.Description) $dt 'Installation' 'Succeeded' '2' '' 'Installed hotfix not present in the update history' 'hotfix'
        }
    }
} catch {
    $err = ($err + ' ' + $_.Exception.Message).Trim()
}

if ($rows.Count -eq 0) {
    # state-only row so the machine still reports its machine-level state
    $rows += New-Row '' '' '' '' '' '' '' '' 'none'
}

$rows | ConvertTo-Json -Depth 3
