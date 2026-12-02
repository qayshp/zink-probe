# Move one installed queue to the windowless runtime on its next task launch.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)]
    [ValidateSet('ZinkProbe-Select','ZinkProbe-Select-Live','ZinkProbe-Select-PreserveEdges','ZinkProbe-Select-PreserveEdges-Live')]
    [string]$TaskName,
    [string]$Root = (Join-Path $env:LOCALAPPDATA 'ZinkProbe'),
    [string]$NativeDirectory, [string]$Wheel, [string]$Python,
    [switch]$PlanOnly
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'Windows-QueueCommon.ps1')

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
    $settings = Get-Content -LiteralPath $config -Raw | ConvertFrom-Json
    if ($settings.schema -ne 1 -or $settings.mode -ne $mode -or
        [IO.Path]::GetFullPath($settings.data_dir) -ne $layout.data) { throw 'Unexpected queue configuration.' }
    Assert-ZinkQueueEndpoint (Get-ZinkQueue $layout.queue) $layout
    [pscustomobject]@{ Action=$action; Layout=$layout; Tail=$tail; Subsystem=(Get-BridgeSubsystem $action.Execute) }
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
    if ($current.Subsystem -eq 2) { Write-Output 'This bridge is already windowless.'; return }
    if ($current.Subsystem -ne 3) { throw 'Unrecognized bridge executable.' }
    $files = Resolve-SetupFiles $NativeDirectory $Wheel
    if ((Get-BridgeSubsystem (Join-Path $files.Native 'zink-ipp.exe')) -ne 2) {
        throw 'Choose a Windows setup bundle with a windowless bridge.'
    }
    $pythonPath = Resolve-SetupPython $Python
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
        & $pythonPath -m venv (Join-Path $newRuntime 'venv')
        if ($LASTEXITCODE) { throw 'Could not prepare the new worker.' }
        & $newWorker -m pip install "$($files.Wheel)[images]" | Out-Host
        if ($LASTEXITCODE) { throw 'Could not install the matching queue worker.' }
        & $newWorker -I (Join-Path $PSScriptRoot 'schedule_queue_updates.py') reserve-worker
        if ($LASTEXITCODE) { throw 'Could not reserve the new queue worker.' }

        $again = Get-CurrentBridge
        if ($again.Action.Execute -ne $current.Action.Execute -or $again.Action.Arguments -cne $current.Action.Arguments) {
            throw 'The registered action changed during staging.'
        }
        $newAction = New-ScheduledTaskAction -Execute $newExe -Argument ('"' + $newWorker + '"' + $current.Tail) -WorkingDirectory $current.Action.WorkingDirectory
        $registrationAttempted = $true
        Set-ScheduledTask -TaskPath '\' -TaskName $TaskName -Action $newAction | Out-Null
        $after = Get-CurrentBridge
        if ($after.Action.Execute -ne $newExe -or $after.Action.Arguments -cne $newAction.Arguments -or $after.Subsystem -ne 2) {
            throw 'Could not verify the new task action.'
        }
        Write-Output "The next launch of '$TaskName' will use the windowless bridge. Existing jobs can finish normally."
    } catch {
        if ($registrationAttempted) {
            $actual = (Get-ScheduledTask -TaskPath '\' -TaskName $TaskName).Actions[0]
            if ($actual.Execute -eq $newExe -and $actual.Arguments -ceq $newAction.Arguments) {
                Set-ScheduledTask -TaskPath '\' -TaskName $TaskName -Action $current.Action | Out-Null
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
