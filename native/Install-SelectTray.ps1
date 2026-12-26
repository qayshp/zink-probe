# One notification-area app for all Select queues under this account.
[CmdletBinding(DefaultParameterSetName='Install')]
param(
    [Parameter(ParameterSetName='Install')][string]$NativeDirectory,
    [Parameter(Mandatory=$true, ParameterSetName='Remove')][switch]$RemoveIfUnused
)
$ErrorActionPreference = 'Stop'
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$sid = $identity.User.Value
$taskName = "ZinkProbe-Tray-$sid"
$trayRoot = Join-Path $env:LOCALAPPDATA 'ZinkProbeTray'
$trayExePattern = '^' + [regex]::Escape($trayRoot + '\') + '[a-f0-9]{64}\\zink-tray\.exe$'

function Get-AccountSid([string]$Id) {
    if ($Id -match '^S-\d-') { return $Id }
    ([Security.Principal.NTAccount]$Id).Translate([Security.Principal.SecurityIdentifier]).Value
}

function Assert-TrayTask($Task) {
    $actions = @($Task.Actions)
    if ((Get-AccountSid $Task.Principal.UserId) -ne $sid -or $Task.Principal.RunLevel -ne 'Limited' -or
        $Task.Principal.LogonType -ne 'Interactive' -or $actions.Count -ne 1 -or
        $actions[0].Arguments -or $actions[0].Execute -notmatch $trayExePattern) {
        throw 'A different task is registered with the Select tray task name. Its registration was preserved.'
    }
}

function Confirm-RegularPath([string]$Path) {
    if ((Get-Item -LiteralPath $Path -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) {
        throw "Choose a regular local directory for the tray. Redirected path: $Path"
    }
}

function Get-TrayShortcutPath {
    $programs = [Environment]::GetFolderPath([Environment+SpecialFolder]::Programs)
    if ([string]::IsNullOrWhiteSpace($programs)) {
        throw 'Windows could not locate the Start Menu folder for this account.'
    }
    [IO.Directory]::CreateDirectory($programs) | Out-Null
    return (Join-Path $programs 'Zink Probe.lnk')
}

function Test-TrayShortcutOwner([string]$Path) {
    Confirm-RegularPath $Path
    $shell = New-Object -ComObject WScript.Shell
    try {
        $link = $shell.CreateShortcut($Path)
        return ($link.TargetPath -match $trayExePattern -and !$link.Arguments)
    } finally {
        [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($shell)
    }
}

function Set-TrayShortcut([string]$Exe) {
    $path = Get-TrayShortcutPath
    $shell = New-Object -ComObject WScript.Shell
    try {
        $link = $shell.CreateShortcut($path)
        $link.TargetPath = $Exe
        $link.Arguments = ''
        $link.WorkingDirectory = Split-Path -Parent $Exe
        $link.Description = 'HP Sprocket Select print queues in the notification area.'
        $link.IconLocation = (Join-Path $env:WINDIR 'System32\shell32.dll') + ',17'
        $link.Save()
    } finally {
        [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($shell)
    }
}

function Remove-TrayShortcutIfOwned {
    $programs = [Environment]::GetFolderPath([Environment+SpecialFolder]::Programs)
    if ([string]::IsNullOrWhiteSpace($programs)) { return }
    $path = Join-Path $programs 'Zink Probe.lnk'
    if (!(Test-Path -LiteralPath $path -PathType Leaf)) { return }
    if (Test-TrayShortcutOwner $path) { Remove-Item -LiteralPath $path -Force }
}

# Different queue installations can converge on the same tray at the same time.
$mutex = New-Object Threading.Mutex($false, "Local\$taskName")
$locked = $false
try {
    $locked = $mutex.WaitOne(30000)
    if (!$locked) { throw 'Another Select tray setup is still running.' }
    $task = Get-ScheduledTask -TaskPath '\' -TaskName $taskName -ErrorAction SilentlyContinue
    if ($task) { Assert-TrayTask $task }

    if ($RemoveIfUnused) {
        $bridgeNames = @('ZinkProbe-Select', 'ZinkProbe-Select-Live', 'ZinkProbe-Select-PreserveEdges', 'ZinkProbe-Select-PreserveEdges-Live')
        $bridges = @(Get-ScheduledTask -TaskPath '\' | Where-Object {
            $_.TaskName -in $bridgeNames -and (Get-AccountSid $_.Principal.UserId) -eq $sid
        })
        if ($bridges.Count) { return }
        if (!$task) { Remove-TrayShortcutIfOwned; return }
        if ($task.State -in @('Running','Queued')) { Stop-ScheduledTask -InputObject $task }
        Unregister-ScheduledTask -InputObject $task -Confirm:$false
        Remove-TrayShortcutIfOwned
        return
    }

    if (!$NativeDirectory) { $NativeDirectory = Join-Path $PSScriptRoot 'runtime' }
    $source = Join-Path $NativeDirectory 'zink-tray.exe'
    $hashes = Get-Content -LiteralPath (Join-Path $NativeDirectory 'SHA256.json') -Raw | ConvertFrom-Json
    $hash = (Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash.ToLowerInvariant()
    $entry = @($hashes | Where-Object Path -EQ 'zink-tray.exe')
    if ($entry.Count -ne 1 -or $entry[0].Hash -ne $hash) { throw 'The tray executable failed its release checksum check.' }
    $directory = Join-Path $trayRoot $hash
    $exe = Join-Path $directory 'zink-tray.exe'
    foreach ($path in @($trayRoot,$directory)) {
        [IO.Directory]::CreateDirectory($path) | Out-Null
        Confirm-RegularPath $path
    }
    if (!(Test-Path -LiteralPath $exe)) {
        # Publish a complete, verified copy before a login task can use it.
        $pending = Join-Path $directory ([guid]::NewGuid().ToString('N') + '.new')
        [IO.File]::Copy($source,$pending)
        try {
            if ((Get-FileHash -LiteralPath $pending).Hash -ne $hash) { throw 'Tray copy verification failed.' }
            [IO.File]::Move($pending,$exe)
        } finally { if ([IO.File]::Exists($pending)) { [IO.File]::Delete($pending) } }
    }
    Confirm-RegularPath $exe
    if ((Get-FileHash -LiteralPath $exe).Hash -ne $hash) { throw 'The installed tray executable differs from its expected checksum.' }

    $shortcutPath = Get-TrayShortcutPath
    $shortcutBefore = $null
    if (Test-Path -LiteralPath $shortcutPath) {
        if (!(Test-TrayShortcutOwner $shortcutPath)) {
            throw 'An unrelated Zink Probe shortcut was preserved. Rename it before installing the tray.'
        }
        $shortcutBefore = [IO.File]::ReadAllBytes($shortcutPath)
    }
    $taskChanged = $false
    $taskCreated = $false
    try {
        Set-TrayShortcut $exe
        $action = New-ScheduledTaskAction -Execute $exe
        if ($task) {
            if ($task.Actions[0].Execute -ne $exe) {
                # Running tray instances finish normally. New launches use this version.
                Set-ScheduledTask -TaskPath '\' -TaskName $taskName -Action $action | Out-Null
                $taskChanged = $true
            }
        } else {
            $trigger = New-ScheduledTaskTrigger -AtLogOn -User $identity.Name
            $principal = New-ScheduledTaskPrincipal -UserId $sid -LogonType Interactive -RunLevel Limited
            $settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
            Register-ScheduledTask -TaskPath '\' -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Description 'HP Sprocket Select print queues in the notification area.' | Out-Null
            $taskCreated = $true
        }
        if (!$task -or $task.State -notin @('Running','Queued')) {
            Start-ScheduledTask -TaskPath '\' -TaskName $taskName
        }
    } catch {
        try {
            if ($null -ne $shortcutBefore) { [IO.File]::WriteAllBytes($shortcutPath, $shortcutBefore) }
            elseif (Test-Path -LiteralPath $shortcutPath -PathType Leaf) { Remove-Item -LiteralPath $shortcutPath -Force }
        } catch {}
        if ($taskCreated) {
            Unregister-ScheduledTask -TaskName $taskName -TaskPath '\' -Confirm:$false
        } elseif ($taskChanged) {
            Set-ScheduledTask -TaskPath '\' -TaskName $taskName -Action $task.Actions | Out-Null
        }
        throw
    }
} finally {
    if ($locked) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
}
