# Move one installed queue to the windowless runtime on its next task launch.
# The scheduler supplies both version arguments to opt into capture upgrades.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)]
    [ValidateSet('ZinkProbe-Select','ZinkProbe-Select-Live','ZinkProbe-Select-PreserveEdges','ZinkProbe-Select-PreserveEdges-Live')]
    [string]$TaskName,
    [string]$Root = (Join-Path $env:LOCALAPPDATA 'ZinkProbe'),
    [string]$NativeDirectory, [string]$Wheel, [string]$Python,
    [switch]$PlanOnly,
    [ValidateNotNullOrEmpty()][string]$UpgradeVersion,
    [ValidateNotNullOrEmpty()][string]$ExpectedVersion
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'Windows-QueueCommon.ps1')
$upgrade = $PSBoundParameters.ContainsKey('UpgradeVersion') -or $PSBoundParameters.ContainsKey('ExpectedVersion')
if ($upgrade -and (!$ExpectedVersion -or !$UpgradeVersion -or $PlanOnly -or !$NativeDirectory -or !$Wheel)) {
    throw 'A capture upgrade requires both versions, an extracted runtime and the corresponding wheel.'
}

function Get-BridgeSubsystem([string]$Path) {
    $file = [IO.File]::OpenRead($Path)
    try {
        $reader = New-Object IO.BinaryReader($file)
        $file.Position = 60
        $pe = $reader.ReadInt32()
        $file.Position = $pe
        if ($reader.ReadUInt32() -ne 0x4550) { throw "Invalid Windows executable: $Path" }
        $file.Position = $pe + 92
        $reader.ReadUInt16()
    } finally { $file.Dispose() }
}

function Get-CurrentBridge {
    $task = Get-ScheduledTask -TaskPath '\' -TaskName $TaskName
    $principal = $task.Principal.UserId
    if ($principal -notmatch '^S-\d-') {
        $principal = ([Security.Principal.NTAccount]$principal).Translate([Security.Principal.SecurityIdentifier]).Value
    }
    if ($principal -ne [Security.Principal.WindowsIdentity]::GetCurrent().User.Value -or
        $task.Principal.RunLevel -ne 'Limited' -or $task.Principal.LogonType -ne 'Interactive' -or
        @($task.Actions).Count -ne 1) { throw 'Expected one bridge action owned by the current signed-in account.' }
    $action = $task.Actions[0]
    if ($action.Arguments -notmatch '^"([^"]+)"( "([^"]+)" "([^"]+)" "([^"]+)" "([^"]+)" (\d+))$') {
        throw 'Unrecognized bridge arguments.'
    }
    $worker, $tail, $config, $incoming, $spool, $log, $port = 1..7 | ForEach-Object { $Matches[$_] }
    $layoutMode = if ($TaskName -like '*PreserveEdges*') { 'PreserveEdges' } else { 'Fill' }
    $mode = Split-Path (Split-Path $config -Parent) -Leaf
    # A legacy live Borderless listener can have the *capture* name and port.
    if ($upgrade -and ($mode -cne 'capture' -or $TaskName -like '*-Live')) {
        throw 'Only capture queues can be updated automatically. Leave the live listener in place.'
    }
    if ($mode -notin @('capture','live') -or ($TaskName -like '*-Live' -and $mode -ne 'live')) {
        throw 'Unrecognized queue mode.'
    }
    $layout = Get-ZinkQueueLayout ([IO.Path]::GetFullPath($Root)) $mode $layoutMode ([int]$port)
    $executable = [IO.Path]::GetFullPath($action.Execute)
    $bin = Split-Path $executable -Parent
    $runtime = Split-Path $bin -Parent
    $modern = '^' + [regex]::Escape((Join-Path $layout.data 'runtime') + '\') + '[0-9a-f]{32}$'
    if (($runtime -ne $layout.root -and $runtime -notmatch $modern) -or
        [IO.Path]::GetFullPath($action.WorkingDirectory) -ne $layout.root -or
        $executable -ne (Join-Path $runtime 'bin\zink-ipp.exe') -or
        [IO.Path]::GetFullPath($worker) -ne (Join-Path $runtime 'venv\Scripts\python.exe') -or
        [IO.Path]::GetFullPath($config) -ne (Join-Path $layout.data 'config.json') -or
        [IO.Path]::GetFullPath($incoming) -ne (Join-Path $layout.data 'incoming') -or
        [IO.Path]::GetFullPath($spool) -ne (Join-Path $layout.data 'spool') -or
        [IO.Path]::GetFullPath($log) -ne (Join-Path $layout.data 'bridge.log')) {
        throw 'The task paths do not match the selected queue installation.'
    }
    $hash = $null
    if ($upgrade) {
        if ($runtime -notmatch $modern) { throw 'Automatic updates need a dedicated capture runtime.' }
        $updates = Join-Path $runtime 'venv\.zink-updates'
        if (!(Test-Path -LiteralPath (Join-Path $updates 'queue-worker') -PathType Leaf) -or
            (Test-Path -LiteralPath (Join-Path $updates 'policy.json'))) {
            throw 'Expected a reserved queue worker without a standalone CLI update policy.'
        }
        foreach ($path in @($Root, $layout.root, $layout.data, (Split-Path $runtime -Parent), $runtime, $config,
            $bin, $executable, (Join-Path $runtime 'venv'), $updates, (Join-Path $updates 'queue-worker'),
            (Split-Path $worker -Parent), $worker, $incoming, $spool, (Join-Path $layout.data 'jobs'))) {
            if ((Get-Item -LiteralPath $path -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) {
                throw 'Automatic updates require local, unredirected capture paths.'
            }
        }
    }
    $settings = Get-Content -LiteralPath $config -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($settings.schema -ne 1 -or $settings.mode -ne $mode -or
        [IO.Path]::GetFullPath($settings.data_dir) -ne $layout.data) { throw 'Unexpected queue configuration.' }
    Assert-ZinkQueueEndpoint (Get-ZinkQueue $layout.queue) $layout
    if ($upgrade) {
        Read-ZinkCaptureConfig $layout
        if ($settings.mode -cne 'capture' -or $settings.preparation_mode -cne $layout.preparation_mode -or $settings.transport -cne 'auto' -or
            @($settings.PSObject.Properties.Name | Where-Object { $_ -cnotin 'schema','mode','data_dir','preparation_mode','transport' }).Count) {
            throw 'Unexpected capture layout or settings. Inspect before upgrading.'
        }
        $hash = (Get-FileHash -LiteralPath $config -Algorithm SHA256).Hash
    }
    [pscustomobject]@{ Action=$action; Layout=$layout; Tail=$tail; Subsystem=(Get-BridgeSubsystem $action.Execute)
        Worker=$worker; ConfigHash=$hash }
}

function Get-WorkerVersion([string]$Worker) {
    # RC1 hard-coded its diagnostic version. Read the installed wheel metadata.
    $check = @'
import sys
from importlib.metadata import version
from zink_probe.updates import _version
if _version(sys.argv[1]) >= _version(sys.argv[2]):
    raise ValueError('Expected a newer capture release')
print(version('zink-probe'))
'@
    $value = & $Worker -I -B -c $check $ExpectedVersion $UpgradeVersion
    if ($LASTEXITCODE -or !$value -or @($value).Count -ne 1) { throw 'Cannot verify the capture worker and forward upgrade versions.' }
    return $value
}

function Assert-ReadyForUpgrade($Bridge) {
    if ((Get-WorkerVersion $Bridge.Worker) -cne $ExpectedVersion) {
        throw 'Capture worker does not match the scheduled installed version.'
    }
    Assert-ZinkCaptureEmpty $Bridge.Layout
    $data = $Bridge.Layout.data
    if (@(Get-ChildItem -LiteralPath (Join-Path $data 'incoming') -Force).Count) {
        throw 'Unresolved capture data remains.'
    }
    foreach ($file in Get-ChildItem -LiteralPath (Join-Path $data 'spool') -Force) {
        if ($file.Name -ne 'queue.state' -or $file.PSIsContainer -or ($file.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw 'Unexpected native spool data. Inspect the capture queue.'
        }
        foreach ($line in [IO.File]::ReadLines($file.FullName)) {
            if ($line.StartsWith('Job ') -and $line -notmatch '\bstate="[789]"') {
                throw 'The native spool still has unfinished work.'
            }
        }
    }
    if (!(Get-ZinkListener $Bridge.Layout $Bridge.Action.Execute)) {
        throw 'Wait for the registered capture bridge to own the listener before upgrading again.'
    }
}

$mutex = New-Object Threading.Mutex($false, "Local\$TaskName")
$locked = $false
try {
    $locked = $mutex.WaitOne(0)
    if (!$locked) { throw 'Another queue setup is running.' }
    $current = Get-CurrentBridge
    if ($PlanOnly) {
        [pscustomobject]@{ Queue=$current.Layout.queue; Task=$TaskName; Windowless=($current.Subsystem -eq 2) }
        return
    }
    if ($upgrade) {
        if ($current.Subsystem -eq 2 -and (Get-WorkerVersion $current.Worker) -ceq $UpgradeVersion) {
            # A retry can follow a task switch before the scheduler saved its
            # progress. Worker metadata alone cannot identify the native build.
            $staged = Resolve-SetupFiles $NativeDirectory $Wheel
            $manifest = Join-Path $staged.Native 'SHA256.json'
            $installedBin = Split-Path $current.Action.Execute -Parent
            foreach ($entry in (Get-Content -LiteralPath $manifest -Raw | ConvertFrom-Json)) {
                $installedFile = Join-Path $installedBin $entry.Path
                if (!(Test-Path -LiteralPath $installedFile -PathType Leaf) -or
                    ((Get-Item -LiteralPath $installedFile -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) -or
                    (Get-FileHash -LiteralPath $installedFile -Algorithm SHA256).Hash -ne $entry.Hash) {
                    throw 'Capture worker version matches but the registered bridge runtime differs from the download.'
                }
            }
            Write-Output 'ZINK_CURRENT'
            return
        }
        Assert-ReadyForUpgrade $current
    } elseif ($current.Subsystem -eq 2) { Write-Output 'This bridge is already windowless.'; return }
    if ($current.Subsystem -notin 2,3) { throw 'Unrecognized bridge executable.' }
    $files = Resolve-SetupFiles $NativeDirectory $Wheel
    if ((Get-BridgeSubsystem (Join-Path $files.Native 'zink-ipp.exe')) -ne 2) {
        throw 'Choose a Windows setup bundle with a windowless bridge.'
    }
    if (!$upgrade) { $pythonPath = Resolve-SetupPython $Python }
    $newRuntime = Join-Path $current.Layout.data ('runtime\' + [guid]::NewGuid().ToString('N'))
    $bin = Join-Path $newRuntime 'bin'
    $newWorker = Join-Path $newRuntime 'venv\Scripts\python.exe'
    $newExe = Join-Path $bin 'zink-ipp.exe'
    # Work in a fresh directory. No queued file, setting or existing runtime is replaced.
    New-Item -ItemType Directory -Path $bin | Out-Null
    $registrationAttempted = $false
    try {
        Copy-Item (Join-Path $files.Native '*') $bin -Recurse
        $null = Resolve-SetupFiles $bin $files.Wheel
        $helper = Join-Path $PSScriptRoot 'schedule_queue_updates.py'
        if ($upgrade) {
            & $current.Worker -I $helper prepare-worker --destination (Join-Path $newRuntime 'venv') --wheel $files.Wheel --version $UpgradeVersion | Out-Null
            if ($LASTEXITCODE -or (Get-WorkerVersion $newWorker) -cne $UpgradeVersion) {
                throw 'Could not prepare the matching offline capture worker.'
            }
        } else {
            & $pythonPath -m venv (Join-Path $newRuntime 'venv')
            if ($LASTEXITCODE) { throw 'Could not prepare the new worker.' }
            & $newWorker -m pip install "$($files.Wheel)[images]" | Out-Host
            if ($LASTEXITCODE) { throw 'Could not install the matching queue worker.' }
            & $newWorker -I $helper reserve-worker
            if ($LASTEXITCODE) { throw 'Could not reserve the new queue worker.' }
        }

        $again = Get-CurrentBridge
        if ($again.Action.Execute -ne $current.Action.Execute -or $again.Action.Arguments -cne $current.Action.Arguments -or
            $again.ConfigHash -ne $current.ConfigHash) {
            throw 'The registered action changed during staging.'
        }
        $newAction = New-ScheduledTaskAction -Execute $newExe -Argument ('"' + $newWorker + '"' + $current.Tail) -WorkingDirectory $current.Action.WorkingDirectory
        if ($upgrade) {
            Assert-ReadyForUpgrade $again
            # Retain both generations and record only the old action. No task
            # export, private profile or job data is copied into the update.
            @{
                TaskName=$TaskName; PreviousVersion=$ExpectedVersion; NextVersion=$UpgradeVersion
                PreviousAction=$current.Action | Select-Object Execute,Arguments,WorkingDirectory
                NextExecute=$newExe; ConfigSHA256=$current.ConfigHash
            } | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $newRuntime 'previous-action.json') -Encoding UTF8
        }
        $registrationAttempted = $true
        Set-ScheduledTask -TaskPath '\' -TaskName $TaskName -Action $newAction | Out-Null
        $after = Get-CurrentBridge
        if ($after.Action.Execute -ne $newExe -or $after.Action.Arguments -cne $newAction.Arguments -or $after.Subsystem -ne 2 -or
            $after.ConfigHash -ne $current.ConfigHash) {
            throw 'Could not verify the new task action.'
        }
        if ($upgrade) { Write-Output 'ZINK_UPDATED' }
        else { Write-Output "The next launch of '$TaskName' will use the windowless bridge. Existing jobs can finish normally." }
    } catch {
        if ($registrationAttempted) {
            $actual = @((Get-ScheduledTask -TaskPath '\' -TaskName $TaskName).Actions)
            if ($actual.Count -eq 1 -and $actual[0].Execute -eq $newExe -and $actual[0].Arguments -ceq $newAction.Arguments -and
                $actual[0].WorkingDirectory -eq $newAction.WorkingDirectory) {
                Set-ScheduledTask -TaskPath '\' -TaskName $TaskName -Action $current.Action | Out-Null
                $restored = @((Get-ScheduledTask -TaskPath '\' -TaskName $TaskName).Actions)
                if ($restored.Count -ne 1 -or $restored[0].Execute -ne $current.Action.Execute -or
                    $restored[0].Arguments -cne $current.Action.Arguments -or $restored[0].WorkingDirectory -ne $current.Action.WorkingDirectory) {
                    throw 'Could not verify the restored task. Inspect the saved runtime before the next sign-in.'
                }
            }
            # A concurrent launch may still hold the staged files.
        } else {
            Remove-Item -LiteralPath $newRuntime -Recurse -Force
        }
        throw
    }
} finally {
    if ($locked) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
}
