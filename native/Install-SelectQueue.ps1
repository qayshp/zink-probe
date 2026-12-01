# Run in Windows PowerShell as administrator under the account that will print.
[CmdletBinding()]
param(
    [string]$NativeDirectory,
    [string]$Wheel,
    [string]$Python,
    [ValidateSet('Capture','Live')][string]$Mode = 'Capture',
    [ValidateSet('Fill','PreserveEdges')][string]$PreparationMode = 'Fill',
    [string]$DeviceConfig,
    [string]$Root = (Join-Path $env:LOCALAPPDATA 'ZinkProbe'),
    [int]$Port = 0,
    [int]$CapturePort = 0,
    [switch]$PlanOnly,
    [switch]$Preflight
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'Windows-QueueCommon.ps1')
$Root = [IO.Path]::GetFullPath($Root)
$layout = Get-ZinkQueueLayout $Root $Mode $PreparationMode $Port
if ($PlanOnly) {
    $layout | ConvertTo-Json
    return
}

function Assert-PathWritable([string]$Path) {
    if (!(Test-Path -LiteralPath $Path -PathType Container)) { throw "The installation parent is missing: $Path" }
    if ((Get-Item -LiteralPath $Path).Attributes -band [IO.FileAttributes]::ReparsePoint) {
        throw "Choose a regular local installation directory. $Path is redirected."
    }
    # Ask Windows for permission to create files/directories without writing a probe file.
    if (!('ZinkDirectoryAccess' -as [type])) {
        Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
using Microsoft.Win32.SafeHandles;
public static class ZinkDirectoryAccess {
    [DllImport("kernel32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
    public static extern SafeFileHandle CreateFile(string path, uint access, uint share,
        IntPtr security, uint disposition, uint flags, IntPtr template);
}
'@
    }
    $handle = [ZinkDirectoryAccess]::CreateFile($Path, 6, 7, [IntPtr]::Zero, 3, 0x02000000, [IntPtr]::Zero)
    try { if ($handle.IsInvalid) { throw "Windows does not allow this account to create files and directories in $Path." } }
    finally { $handle.Dispose() }
}

function New-PrivateDirectory([string]$Path, $Identity) {
    if (Test-Path -LiteralPath $Path -PathType Container) { return }
    $acl = New-Object Security.AccessControl.DirectorySecurity
    $acl.SetAccessRuleProtection($true, $false)
    foreach ($sid in @($Identity.User, 'S-1-5-18', 'S-1-5-32-544')) {
        $securityId = New-Object Security.Principal.SecurityIdentifier([string]$sid)
        $rule = New-Object Security.AccessControl.FileSystemAccessRule($securityId, 'FullControl', 'ContainerInherit,ObjectInherit', 'None', 'Allow')
        $acl.AddAccessRule($rule)
    }
    [IO.Directory]::CreateDirectory($Path, $acl) | Out-Null
}

function Resolve-SetupPython([string]$Path) {
    if (!$Path) {
        $launcher = Get-Command py.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($launcher) {
            $Path = & $launcher.Source -3 -c 'import sys; print(sys.executable)' 2>$null
            if ($LASTEXITCODE) { $Path = '' }
        }
    }
    if (!$Path) {
        $command = Get-Command python.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        $Path = $command.Source
    }
    if (!$Path -or !(Test-Path -LiteralPath $Path -PathType Leaf) -or (Get-Item -LiteralPath $Path).Length -eq 0) {
        throw 'Install 64-bit desktop Python 3.11 or later, then reopen Windows PowerShell or supply -Python with the full python.exe path.'
    }
    $Path = (Get-Item -LiteralPath $Path).FullName
    $details = & $Path -c "import ensurepip, json, platform, struct, sys, venv; print(json.dumps([sys.version_info.major, sys.version_info.minor, struct.calcsize('P') * 8, platform.machine(), sys.platform]))"
    if ($LASTEXITCODE) { throw 'The selected Python could not verify its version and venv support. Select a 64-bit desktop Python 3.11 or later with -Python.' }
    $info = $details | ConvertFrom-Json
    if ($info[0] -ne 3 -or $info[1] -lt 11 -or $info[2] -ne 64 -or $info[3] -notin @('AMD64','ARM64') -or $info[4] -ne 'win32') {
        throw 'The Windows queue requires desktop Python 3.11 or later on x64 or ARM64. Select it with -Python.'
    }
    return $Path
}

function Resolve-SetupFiles([string]$Native, [string]$Package) {
    if (!$Native) { $Native = Join-Path $PSScriptRoot 'runtime' }
    if (!(Test-Path -LiteralPath $Native -PathType Container)) { throw 'Extract the setup bundle before running the installer, or supply -NativeDirectory.' }
    if (!$Package) {
        $wheels = @(Get-ChildItem -LiteralPath (Join-Path $PSScriptRoot 'wheel') -File -Filter 'zink_probe-*.whl' -ErrorAction SilentlyContinue)
        if ($wheels.Count -ne 1) { throw 'Expected one matching zink_probe wheel in the extracted wheel folder. You can supply -Wheel.' }
        $Package = $wheels[0].FullName
    }
    if (!(Test-Path -LiteralPath $Package -PathType Leaf) -or (Split-Path -Leaf $Package) -notlike 'zink_probe-*.whl') {
        throw 'Choose the matching zink_probe wheel file from the Windows setup download.'
    }
    $Native = (Get-Item -LiteralPath $Native).FullName
    $exe = Join-Path $Native 'zink-ipp.exe'
    $checksumPath = Join-Path $Native 'SHA256.json'
    if (!(Test-Path -LiteralPath $exe -PathType Leaf) -or !(Test-Path -LiteralPath $checksumPath -PathType Leaf)) {
        throw 'The extracted runtime must include zink-ipp.exe and SHA256.json.'
    }
    $hashes = Get-Content -LiteralPath $checksumPath -Raw | ConvertFrom-Json
    if ($hashes.Path -notcontains 'zink-ipp.exe') { throw 'The runtime checksum list is incomplete. Extract the setup download again.' }
    foreach ($entry in $hashes) {
        if ([IO.Path]::IsPathRooted($entry.Path) -or $entry.Path -match '(^|[/\\])\.\.([/\\]|$)') { throw 'The runtime contains an invalid checksum path.' }
        $file = Join-Path $Native $entry.Path
        if (!(Test-Path -LiteralPath $file -PathType Leaf) -or (Get-FileHash -LiteralPath $file).Hash -ne $entry.Hash) {
            throw "The runtime file $($entry.Path) is missing or does not match its checksum. Extract the setup download again."
        }
    }
    $version = & $exe --version
    if ($LASTEXITCODE -or $version -notlike 'zink-ipp *') { throw 'The bundled bridge could not start. This x64 build needs Windows 11 x64 or ARM64 with x64 emulation.' }
    @{ Native = $Native; Wheel = (Get-Item -LiteralPath $Package).FullName }
}

function Assert-PortAvailable([int]$Number) {
    if (Get-NetTCPConnection -State Listen -LocalPort $Number -ErrorAction SilentlyContinue) {
        throw "Port $Number is already in use. Choose a free -Port without stopping the existing application."
    }
    $probe = New-Object Net.Sockets.TcpListener([Net.IPAddress]::Loopback, $Number)
    try {
        $probe.ExclusiveAddressUse = $true
        $probe.Start()
    } catch { throw "Windows could not reserve local port $Number. Choose another port or check Windows port reservations." }
    finally { $probe.Stop() }
}

$identity = Get-ZinkWindowsAdmin
if ($PSVersionTable.PSEdition -ne 'Desktop' -or ![Environment]::Is64BitProcess) {
    throw 'Run this installer from 64-bit Windows PowerShell (powershell.exe), on Windows 11.'
}
if ([int](Get-CimInstance Win32_OperatingSystem).BuildNumber -lt 22000) { throw 'The IPP queue installer requires Windows 11.' }
if ($Root -notmatch '^[a-zA-Z]:\\' -or $Root.Contains('"') -or $Root -match '[^\x20-\x7E]' -or $layout.data.Length -gt 150) {
    throw 'Choose a short local drive path made of ASCII characters, with no quotes, for the installation.'
}
$addPrinter = Get-Command Add-Printer -ErrorAction SilentlyContinue
if (!$addPrinter -or !$addPrinter.Parameters.ContainsKey('IppURL')) { throw 'This Windows installation lacks the Add-Printer IPP option. Update Windows and run Windows PowerShell.' }
Get-Command Get-PnpDeviceProperty, Register-ScheduledTask, Get-NetTCPConnection | Out-Null
if ((Get-Service Spooler).Status -ne 'Running') { throw 'Start the Windows Print Spooler service before installing the queue.' }

# Serialize setup/removal by the queue profile, across administrative PowerShell sessions.
$mutex = New-Object Threading.Mutex($false, "Local\$($layout.task)")
$locked = $false
try {
    $locked = $mutex.WaitOne(0)
    if (!$locked) { throw 'Another setup or removal is already running for this queue.' }
    foreach ($directory in @((Split-Path -Parent $Root), $Root, $layout.root, $layout.data) | Select-Object -Unique) {
        if (Test-Path -LiteralPath $directory) { Assert-PathWritable $directory }
        elseif ($directory -eq (Split-Path -Parent $Root)) { throw "The installation parent is missing: $directory" }
    }
    if (Get-ZinkQueue $layout.queue) { throw "Windows already has '$($layout.queue)'. This setup preserves existing queues." }
    if (Get-ScheduledTask -TaskName $layout.task -TaskPath '\' -ErrorAction SilentlyContinue) {
        throw "Task '$($layout.task)' already exists. Inspect or remove the existing managed queue first."
    }
    Assert-PortAvailable $layout.port
    $files = Resolve-SetupFiles $NativeDirectory $Wheel
    $Python = Resolve-SetupPython $Python
    $config = @{
        schema = 1
        mode = $Mode.ToLowerInvariant()
        data_dir = $layout.data
        transport = 'auto'
        preparation_mode = $layout.preparation_mode
    }
    if ($Mode -eq 'Live') {
        if (!$DeviceConfig -or !(Test-Path -LiteralPath $DeviceConfig -PathType Leaf)) {
            throw 'Live activation needs a private profile from zink enroll. Supply it with -DeviceConfig.'
        }
        $device = Get-Content -LiteralPath $DeviceConfig -Raw | ConvertFrom-Json
        if (($device.schema -and $device.schema -ne 1) -or $device.address -notmatch '^([0-9a-f]{2}:){5}[0-9a-f]{2}$' -or $device.device_id -notmatch '^[0-9a-f]{32}$' -or
            ($device.transport -and $device.transport -ne 'windows') -or ($device.adapter -and $device.adapter -notmatch '^([0-9a-f]{2}:){5}[0-9a-f]{2}$')) {
            throw 'Use a Windows enrollment profile with a valid Classic Bluetooth address and device ID.'
        }
        $capture = Get-ZinkQueueLayout $Root 'Capture' $PreparationMode $CapturePort
        Assert-ZinkCaptureRoute $capture
        Assert-ZinkCaptureEmpty $capture
        if (!(Get-ZinkCaptureReceipt $capture)) { throw 'Run Validate-CaptureQueue.ps1 successfully before enabling the live queue.' }
        $config.address = $device.address
        $config.device_id = $device.device_id
        if ($device.adapter) { $config.adapter = $device.adapter }
        if ($layout.requires_existing_borderless_live) {
            $borderless = Get-Content -LiteralPath (Join-Path $Root 'live/config.json') -Raw | ConvertFrom-Json
            if ($borderless.schema -ne 1 -or $borderless.mode -ne 'live' -or $borderless.address -ne $device.address -or $borderless.device_id -ne $device.device_id) {
                throw 'The existing borderless live queue must use the same enrolled printer.'
            }
            $config.journal_path = if ($borderless.journal_path) { $borderless.journal_path } else { Join-Path $borderless.data_dir 'jobs.sqlite' }
            if (![IO.Path]::IsPathRooted($config.journal_path)) { throw 'The shared job journal must have an absolute path.' }
        }
    }
    $configPath = Join-Path $layout.data 'config.json'
    $retained = Test-Path -LiteralPath $configPath -PathType Leaf
    if ($retained) {
        $existing = Get-Content -LiteralPath $configPath -Raw | ConvertFrom-Json
        foreach ($key in @($config.Keys) + @('address','device_id','adapter','journal_path') | Select-Object -Unique) {
            if ($config[$key] -ne $existing.$key) { throw "Retained configuration differs in '$key'. Use the existing setup options or a different root." }
        }
        if ($Mode -eq 'Live' -and $existing.live_after_ns -le 0) { throw 'The retained live activation timestamp is invalid.' }
        if ($Mode -eq 'Live' -and @(Get-ChildItem -LiteralPath (Join-Path $layout.data 'incoming') -Filter '*.rgb' -ErrorAction SilentlyContinue).Count) {
            throw 'A retained live raster requires investigation before restoring this queue.'
        }
    }
    $default = Get-ZinkDefaultPrinter
    if ($Preflight) {
        $layout + @{ checks = 'passed'; python = $Python } | ConvertTo-Json
        return
    }

    foreach ($privateRoot in @($Root, $layout.root, $layout.data) | Select-Object -Unique) {
        New-PrivateDirectory $privateRoot $identity
    }
    $runtime = Join-Path $layout.data ('runtime/' + [guid]::NewGuid().ToString('N'))
    $bin = Join-Path $runtime 'bin'
    $venv = Join-Path $runtime 'venv'
    $venvPython = Join-Path $venv 'Scripts/python.exe'
    $taskAttempted = $false
    $queueAttempted = $false
    $exe = Join-Path $bin 'zink-ipp.exe'
    try {
        New-Item -ItemType Directory -Path $bin -Force | Out-Null
        Copy-Item (Join-Path $files.Native '*') $bin -Recurse
        & $Python -m venv $venv
        if ($LASTEXITCODE) { throw 'Python could not create the private virtual environment.' }
        & $venvPython -m pip install "$($files.Wheel)[images]" | Out-Host
        if ($LASTEXITCODE) { throw 'Python dependencies could not install. Check the configured package index and try setup again.' }
        & $venvPython -I (Join-Path $PSScriptRoot 'schedule_queue_updates.py') reserve-worker
        if ($LASTEXITCODE) { throw 'Could not reserve the private print worker environment.' }
        foreach ($directoryName in @('incoming','jobs','spool')) {
            New-Item -ItemType Directory -Path (Join-Path $layout.data $directoryName) -Force | Out-Null
        }
        if (!$retained) {
            if ($Mode -eq 'Live') {
                $epoch = [DateTime]::Parse('1970-01-01T00:00:00Z').ToUniversalTime()
                $config.live_after_ns = [long](([DateTime]::UtcNow.Ticks - $epoch.Ticks) * 100)
            }
            $pending = Join-Path $runtime 'config.new'
            $config | ConvertTo-Json | Set-Content -LiteralPath $pending -Encoding UTF8
            Move-Item -LiteralPath $pending -Destination $configPath
        }

        # A new mode gets its own task and endpoint. A failed live setup leaves
        # the running capture service untouched.
        $arguments = '"{0}" "{1}" "{2}" "{3}" "{4}" {5}' -f $venvPython,$configPath,(Join-Path $layout.data 'incoming'),(Join-Path $layout.data 'spool'),(Join-Path $layout.data 'bridge.log'),$layout.port
        $action = New-ScheduledTaskAction -Execute $exe -Argument $arguments -WorkingDirectory $layout.root
        $trigger = New-ScheduledTaskTrigger -AtLogOn -User $identity.Name
        $taskPrincipal = New-ScheduledTaskPrincipal -UserId $identity.Name -LogonType Interactive -RunLevel Limited
        $settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
        $taskAttempted = $true
        Register-ScheduledTask -TaskName $layout.task -TaskPath '\' -Action $action -Trigger $trigger -Principal $taskPrincipal -Settings $settings -Description 'Local IPP bridge for HP Sprocket Select. One page and one copy.' | Out-Null
        Start-ScheduledTask -TaskName $layout.task -TaskPath '\'
        $listener = $null
        for ($i=0; $i -lt 30 -and !$listener; $i++) {
            Start-Sleep -Milliseconds 500
            $listener = Get-ZinkListener $layout $exe
        }
        if (!$listener) { throw "The bridge did not open its loopback listener. Check $(Join-Path $layout.data 'bridge.log')." }

        $queueAttempted = $true
        Add-Printer -Name $layout.queue -IppURL $layout.url
        # Windows may return while the PnP device is still being registered.
        for ($i=0; $i -lt 20; $i++) {
            $queue = Get-ZinkQueue $layout.queue
            try { Assert-ZinkQueueEndpoint $queue $layout; break }
            catch {
                if ($i -eq 19) { throw }
                Start-Sleep -Milliseconds 500
            }
        }
        Restore-ZinkDefaultPrinter $default
    } catch {
        $failure = $_
        try {
            if ($queueAttempted) {
                $queue = Get-ZinkQueue $layout.queue
                if ($queue) {
                    Assert-ZinkQueueEndpoint $queue $layout
                    if (@(Get-PrintJob -PrinterName $layout.queue).Count -or
                        @(Get-ChildItem -LiteralPath (Join-Path $layout.data 'incoming') -Filter '*.rgb' -ErrorAction SilentlyContinue).Count) {
                        throw 'The new queue has active or unresolved work. Leave it running for inspection.'
                    }
                    Remove-Printer -Name $layout.queue
                }
            }
            if ($taskAttempted) {
                $task = Get-ScheduledTask -TaskName $layout.task -TaskPath '\' -ErrorAction SilentlyContinue
                if ($task) {
                    Assert-ZinkOwnsTask $task $layout
                    if ($task.Actions[0].Execute -ne $exe) { throw 'The task now points to a different installation.' }
                    Stop-ScheduledTask -TaskName $layout.task -TaskPath '\'
                    Unregister-ScheduledTask -TaskName $layout.task -TaskPath '\' -Confirm:$false
                }
            }
            if ($default) { Restore-ZinkDefaultPrinter $default }
            if (Test-Path -LiteralPath $runtime -PathType Container) { Remove-Item -LiteralPath $runtime -Recurse -Force }
            Write-Warning "Setup rolled back its new registration. Data at $($layout.data) was kept. You can run setup again."
        } catch {
            Write-Warning "Setup stopped and needs inspection before retrying: $_. Retained data: $($layout.data)."
        }
        throw $failure
    }
    $queue | Select-Object Name,DriverName,PortName,PrinterStatus
    Write-Output "Mode: $Mode. Local data: $($layout.data). Python: $venvPython"
    if ($Mode -eq 'Capture') { Write-Output 'Next, run Validate-CaptureQueue.ps1 to preview one synthetic page without paper.' }
    else { Write-Output 'The live queue is ready for an explicit one-page Print action. Setup submitted no job.' }
} finally {
    if ($locked) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
}
