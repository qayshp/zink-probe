# Integration test for a disposable Windows runner. Registers only a loopback
# Capture queue under the runner account and never configures Bluetooth.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$SetupDirectory,
    [string]$Python
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'Windows-QueueCommon.ps1')
$installer = Join-Path $SetupDirectory 'Install-SelectQueue.ps1'
$validator = Join-Path $SetupDirectory 'Validate-CaptureQueue.ps1'
$remover = Join-Path $SetupDirectory 'Remove-SelectQueue.ps1'
$migrate = Join-Path $SetupDirectory 'Update-SelectBridgeWindow.ps1'
# The host can expose TEMP as an 8.3 alias. Use the same canonical path that
# setup writes to the task, including when verifying its quoted arguments.
$root = [IO.Path]::GetFullPath((Join-Path $env:TEMP ('zink-setup-test-' + [guid]::NewGuid().ToString('N'))))
$portProbe = New-Object Net.Sockets.TcpListener([Net.IPAddress]::Loopback, 0)
try {
    $portProbe.Start()
    $port = $portProbe.LocalEndpoint.Port
} finally { $portProbe.Stop() }
$layout = Get-ZinkQueueLayout $root 'Capture' 'PreserveEdges' $port
$argsCommon = @{ Root = $root; PreparationMode = 'PreserveEdges'; Port = $port }
$fill = Get-ZinkQueueLayout $root 'Capture' 'Fill' 0
$fillArgs = @{ Root = $root; PreparationMode = 'Fill'; Port = $fill.port }
$trayName = 'ZinkProbe-Tray-' + [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
$shortcutPath = Join-Path ([Environment]::GetFolderPath('Programs')) 'Zink Probe.lnk'
if (!$Python) { $Python = Get-Command python.exe -CommandType Application | Select-Object -First 1 -ExpandProperty Source }
if (!$Python) { throw 'Choose one Windows Python interpreter with -Python.' }
$default = (Get-ZinkDefaultPrinter).Name
$otherPrinters = @(Get-Printer | ForEach-Object Name | Sort-Object)
if ($otherPrinters -contains $layout.queue -or $otherPrinters -contains $fill.queue -or
    @(Get-ScheduledTask -TaskPath '\' | Where-Object TaskName -In @($layout.task,$fill.task,$trayName)).Count -or
    (Test-Path -LiteralPath $shortcutPath -PathType Leaf)) {
    throw 'This integration test requires unused Select capture queues, tray and Start Menu shortcut on a disposable Windows runner.'
}
foreach ($name in 'zink-ipp.exe','zink-tray.exe') {
    $bytes = [IO.File]::ReadAllBytes((Resolve-Path (Join-Path $SetupDirectory "runtime/$name")).Path)
    $pe = [BitConverter]::ToInt32($bytes,0x3c)
    if ([BitConverter]::ToUInt32($bytes,$pe) -ne 0x4550 -or [BitConverter]::ToUInt16($bytes,($pe + 92)) -ne 2) {
        throw "$name must be a Windows GUI-subsystem executable."
    }
}
function Assert-Unregistered {
    if (@(Get-ScheduledTask -TaskPath '\' | Where-Object TaskName -In @($layout.task,$fill.task,$trayName)).Count) {
        throw 'A test queue task or shared tray task was left registered.'
    }
    if (Test-Path -LiteralPath $shortcutPath -PathType Leaf) {
        throw 'The test tray Start Menu shortcut was left behind.'
    }
    if ((Get-ZinkDefaultPrinter).Name -ne $default) { throw 'Setup changed the default printer.' }
    $currentPrinters = @(Get-Printer | ForEach-Object Name | Sort-Object)
    if (($otherPrinters -join "`n") -ne ($currentPrinters -join "`n")) { throw 'Setup changed an unrelated Windows queue.' }
}

function Assert-UpgradeRefused([hashtable]$Options, [string]$Reason) {
    try {
        & $migrate @Options
        throw 'The capture update unexpectedly succeeded.'
    } catch {
        if ($_.Exception.Message -notlike $Reason) { throw }
    }
}

function Test-CaptureUpgrade {
    $registered = Get-ScheduledTask -TaskName $layout.task -TaskPath '\'
    $installed = $registered.Actions[0]
    $listener = Get-ZinkListener $layout $installed.Execute
    $configPath = Join-Path $layout.data 'config.json'
    $configHash = (Get-FileHash -LiteralPath $configPath).Hash
    $package = Resolve-SetupFiles (Join-Path $SetupDirectory 'runtime') (Get-ChildItem (Join-Path $SetupDirectory 'wheel\*.whl')).FullName
    $version = (Split-Path $package.Wheel -Leaf).Split('-')[1]
    $options = @{
        Root=$root; TaskName=$layout.task; ExpectedVersion='0.0.0'; UpgradeVersion=$version
        Wheel=$package.Wheel; NativeDirectory=$package.Native
    }
    # Simulate the legacy task whose name looks like a capture but whose
    # command line points into live data. No live queue is registered.
    $liveFixture = @{
        Principal=$registered.Principal
        Actions=@(@{Arguments=$installed.Arguments.Replace('\capture\', '\live\')})
    }
    function Get-ScheduledTask { $liveFixture }
    try { Assert-UpgradeRefused $options '*Only capture queues*' }
    finally { Remove-Item Function:\Get-ScheduledTask }

    # Only this disposable worker reports an older release. Preserve the
    # installed package and use the exact, unmodified candidate wheel.
    $oldRuntime = Split-Path (Split-Path $installed.Execute -Parent) -Parent
    $metadata = Join-Path $oldRuntime "venv\Lib\site-packages\zink_probe-$version.dist-info\METADATA"
    $original = [IO.File]::ReadAllBytes($metadata)
    try {
        $older = [Text.Encoding]::UTF8.GetString($original).Replace("Version: $version", 'Version: 0.0.0')
        [IO.File]::WriteAllText($metadata, $older, (New-Object Text.UTF8Encoding($false)))
        $wrong = $options.Clone()
        $wrong.ExpectedVersion = '0.0.0rc1'
        Assert-UpgradeRefused $wrong '*does not match the scheduled installed version*'
        $pending = Join-Path $layout.data 'incoming\pending.rgb'
        New-Item -ItemType File -Path $pending | Out-Null
        try { Assert-UpgradeRefused $options '*unresolved capture raster*' }
        finally { Remove-Item -LiteralPath $pending }

        # Inject a failure after Task Scheduler accepted the new action.
        # The second call restoring the original must succeed.
        function Set-ScheduledTask($TaskName, $TaskPath, $Action) {
            ScheduledTasks\Set-ScheduledTask -TaskName $TaskName -TaskPath $TaskPath -Action $Action
            if ($Action.Execute -ne $installed.Execute) { throw 'Injected task switch failure' }
        }
        try { Assert-UpgradeRefused $options '*Injected task switch failure*' }
        finally { Remove-Item Function:\Set-ScheduledTask }
        $restored = (Get-ScheduledTask -TaskName $layout.task -TaskPath '\').Actions[0]
        if ($restored.Execute -ne $installed.Execute -or $restored.Arguments -cne $installed.Arguments) {
            throw 'Failed upgrade did not restore the previous capture task.'
        }
        if ((& $migrate @options) -cne 'ZINK_UPDATED') { throw 'Capture upgrade did not switch the next launch.' }
        # The registered bridge has not started yet. Change its bytes without
        # changing its PE subsystem or the matching worker version.
        $pendingExe = (Get-ScheduledTask -TaskName $layout.task -TaskPath '\').Actions[0].Execute
        if ($pendingExe -eq $installed.Execute) { throw 'Expected a new bridge path.' }
        $pendingBytes = [IO.File]::ReadAllBytes($pendingExe)
        try {
            [IO.File]::AppendAllText($pendingExe, 'test')
            Assert-UpgradeRefused $options '*registered bridge runtime differs*'
        } finally { [IO.File]::WriteAllBytes($pendingExe, $pendingBytes) }
        if ((& $migrate @options) -cne 'ZINK_CURRENT') { throw 'Repeated update was not idempotent.' }
    } finally { [IO.File]::WriteAllBytes($metadata, $original) }

    $next = (Get-ScheduledTask -TaskName $layout.task -TaskPath '\').Actions[0]
    $nextRuntime = Split-Path (Split-Path $next.Execute -Parent) -Parent
    $record = Get-Content -LiteralPath (Join-Path $nextRuntime 'previous-action.json') -Raw | ConvertFrom-Json
    if ($next.Execute -eq $installed.Execute -or $record.PreviousAction.Execute -ne $installed.Execute -or
        $record.PreviousAction.Arguments -cne $installed.Arguments -or $record.NextExecute -ne $next.Execute -or
        $record.ConfigSHA256 -ne $configHash -or (Get-FileHash -LiteralPath $configPath).Hash -ne $configHash -or
        !$listener -or (Get-ZinkListener $layout $installed.Execute).ProcessId -ne $listener.ProcessId) {
        throw 'Unexpected runtime, rollback record, configuration or listener change.'
    }
    # Only this disposable CI test restarts the listener and submits a capture.
    Stop-ScheduledTask -TaskName $layout.task -TaskPath '\'
    for ($i=0; $i -lt 30 -and (Get-ZinkListener $layout $installed.Execute); $i++) { Start-Sleep -Milliseconds 500 }
    Start-ScheduledTask -TaskName $layout.task -TaskPath '\'
    for ($i=0; $i -lt 30 -and !(Get-ZinkListener $layout $next.Execute); $i++) { Start-Sleep -Milliseconds 500 }
    if (!(Get-ZinkListener $layout $next.Execute)) { throw 'The upgraded capture bridge did not start.' }
    & $validator @argsCommon
    if (@(Get-ZinkCaptureReceipt $layout).Count -ne 3 -or (Get-FileHash -LiteralPath $receipt.Receipt).Hash -ne $receiptHash) {
        throw 'Expected one more capture and the untouched original receipt after the upgrade.'
    }
}

& $installer @argsCommon -Python $python -Preflight
if (Test-Path -LiteralPath $root) { throw 'Preflight created an installation directory.' }
Assert-Unregistered
try {
    # This disposable account was checked for conflicting shortcuts above.
    $trayInstaller = Join-Path $SetupDirectory 'Install-SelectTray.ps1'
    $foreign = (New-Object -ComObject WScript.Shell).CreateShortcut($shortcutPath)
    $foreign.TargetPath = Join-Path $env:WINDIR 'System32\notepad.exe'
    $foreign.Save()
    $before = (Get-FileHash -LiteralPath $shortcutPath).Hash
    try {
        try {
            & $trayInstaller
            throw 'Tray setup accepted a foreign Start Menu shortcut.'
        } catch {
            if ($_.Exception.Message -notlike '*unrelated Zink Probe shortcut*') { throw }
        }
        & $trayInstaller -RemoveIfUnused
        if ((Get-FileHash -LiteralPath $shortcutPath).Hash -ne $before) {
            throw 'Tray setup changed an unrelated Start Menu shortcut.'
        }
    } finally {
        if ((Get-FileHash -LiteralPath $shortcutPath).Hash -eq $before) {
            Remove-Item -LiteralPath $shortcutPath
        }
    }
    Assert-Unregistered
    # Fail at registration, after the real task and capture listener started.
    function Add-Printer([string]$Name, [string]$IppURL) { throw 'Injected spooler failure for rollback test' }
    try {
        & $installer @argsCommon -Python $python
        throw 'The injected installation failure did not propagate.'
    } catch {
        if ($_.Exception.Message -notlike '*Injected spooler failure for rollback test*') { throw }
    } finally {
        Remove-Item Function:\Add-Printer
    }
    Assert-Unregistered
    if (!(Test-Path -LiteralPath (Join-Path $layout.data 'config.json'))) { throw 'Rollback removed retained capture data.' }
    if (@(Get-ChildItem -LiteralPath (Join-Path $layout.data 'runtime') -Directory).Count) { throw 'Rollback left its staged runtime behind.' }

    # A disposable, unsigned console-subsystem copy stands in for an older
    # deployment. Both binaries retain mainCRTStartup and the same CLI.
    $consoleRuntime = Join-Path $root 'fixture-console'
    Copy-Item -LiteralPath (Join-Path $SetupDirectory 'runtime') -Destination $consoleRuntime -Recurse
    $consoleExe = Join-Path $consoleRuntime 'zink-ipp.exe'
    $bytes = [IO.File]::ReadAllBytes($consoleExe)
    $pe = [BitConverter]::ToInt32($bytes,0x3c)
    $bytes[$pe + 92] = 3
    [IO.File]::WriteAllBytes($consoleExe,$bytes)
    $manifest = Join-Path $consoleRuntime 'SHA256.json'
    $checksums = Get-Content -LiteralPath $manifest -Raw | ConvertFrom-Json
    ($checksums | Where-Object Path -EQ 'zink-ipp.exe').Hash = (Get-FileHash -LiteralPath $consoleExe).Hash
    $checksums | ConvertTo-Json | Set-Content -LiteralPath $manifest -Encoding UTF8
    & $installer @argsCommon -Python $python -NativeDirectory $consoleRuntime
    & $validator @argsCommon
    $receipt = Get-ZinkCaptureReceipt $layout
    if (@($receipt).Count -ne 1) { throw 'Expected exactly one captured synthetic page.' }
    $receiptHash = (Get-FileHash -LiteralPath $receipt.Receipt).Hash

    # Exercise the wheel's lightweight update helper from the installed worker.
    $workerTask = Get-ScheduledTask -TaskPath '\' -TaskName $layout.task
    $workerPython = [regex]::Match($workerTask.Actions[0].Arguments, '^"([^"]+)"').Groups[1].Value
    if (!$workerPython -or !(Test-Path -LiteralPath $workerPython -PathType Leaf)) {
        throw 'Could not find the installed queue worker Python.'
    }
    $checkFixture = Join-Path ([IO.Path]::GetTempPath()) ('zink-worker-check-' + [guid]::NewGuid().ToString('N') + '.py')
    $checkSource = @'
import hashlib
import io
import json
import runpy
import sys

from zink_probe import updates

payload = b"fixture setup"
tag = "v9.9.9"
asset = "zink-windows-setup-x64.zip"
url = f"{updates._RELEASES}/download/{tag}/{asset}"
release = {
    "draft": False,
    "prerelease": False,
    "tag_name": tag,
    "assets": [
        {
            "name": asset,
            "state": "uploaded",
            "size": len(payload),
            "digest": "sha256:" + hashlib.sha256(payload).hexdigest(),
            "browser_download_url": url,
        }
    ],
}


def open_release(request_url, hosts, *, accept):
    if request_url == updates._LATEST:
        return io.BytesIO(json.dumps(release).encode())
    raise AssertionError(f"Unexpected update URL: {request_url}")


updates._open = open_release
sys.argv = [
    "zink_probe.update_check",
    "--target",
    "windows-setup",
    "--installed-version",
    "0.1.0",
    "--channel",
    "stable",
]
try:
    runpy.run_module("zink_probe.update_check", run_name="__main__", alter_sys=True)
except SystemExit as error:
    if error.code not in (0, None):
        raise
if "zink_probe.unified_cli" in sys.modules:
    raise AssertionError("Update helper loaded the full CLI")
'@
    try {
        [IO.File]::WriteAllText($checkFixture, $checkSource, (New-Object Text.UTF8Encoding($false)))
        $checkOutput = & $workerPython -I $checkFixture 2>&1 | Out-String
        if ($LASTEXITCODE) { throw "Installed queue worker update check failed: $checkOutput" }
        $check = $checkOutput | ConvertFrom-Json
        if ($check.ok -ne $true -or $check.status -ne 'available' -or
            $check.target -ne 'windows-setup' -or $check.installed_version -ne '0.1.0' -or
            $check.latest_version -ne '9.9.9') {
            throw "Unexpected installed queue worker update check result: $checkOutput"
        }
    } finally {
        Remove-Item -LiteralPath $checkFixture -Force -ErrorAction SilentlyContinue
    }
    $oldExe = (Get-ScheduledTask -TaskName $layout.task -TaskPath '\').Actions[0].Execute
    $oldProcess = Get-ZinkListener $layout $oldExe
    if (!$oldProcess) {
        $listeners = @(Get-NetTCPConnection -State Listen -LocalPort $layout.port -ErrorAction SilentlyContinue)
        foreach ($listener in $listeners) {
            $ownerProcess = Get-CimInstance Win32_Process -Filter "ProcessId = $($listener.OwningProcess)"
            Write-Warning "Listener $($listener.LocalAddress):$($listener.LocalPort) belongs to PID $($listener.OwningProcess), executable '$($ownerProcess.ExecutablePath)'."
            if ($ownerProcess.Name -eq 'zink-ipp.exe') { Write-Warning "Synthetic bridge arguments: $($ownerProcess.CommandLine)" }
        }
        throw "The console fixture must own port $($layout.port) before migration. Expected '$oldExe' with data at '$($layout.data)'; found $($listeners.Count) listeners."
    }
    & $migrate -TaskName $layout.task -Root $root -PlanOnly
    if ((Get-ScheduledTask -TaskName $layout.task -TaskPath '\').Actions[0].Execute -ne $oldExe) { throw 'Plan changed the bridge task.' }
    & $migrate -TaskName $layout.task -Root $root -Python $python
    $newExe = (Get-ScheduledTask -TaskName $layout.task -TaskPath '\').Actions[0].Execute
    if ($newExe -eq $oldExe -or (Get-ZinkListener $layout $oldExe).ProcessId -ne $oldProcess.ProcessId) {
        throw 'Migration must change the next launch while leaving the current bridge running.'
    }
    if ((Get-FileHash -LiteralPath $receipt.Receipt).Hash -ne $receiptHash) { throw 'Migration changed a receipt.' }
    Stop-ScheduledTask -TaskName $layout.task -TaskPath '\'
    for ($i=0; $i -lt 30 -and (Get-ZinkListener $layout $oldExe); $i++) { Start-Sleep -Milliseconds 500 }
    Start-ScheduledTask -TaskName $layout.task -TaskPath '\'
    for ($i=0; $i -lt 30 -and !(Get-ZinkListener $layout $newExe); $i++) { Start-Sleep -Milliseconds 500 }
    if (!(Get-ZinkListener $layout $newExe)) { throw 'The migrated capture bridge failed to reopen its queue.' }
    & $validator @argsCommon
    if (@(Get-ZinkCaptureReceipt $layout).Count -ne 2 -or (Get-FileHash -LiteralPath $receipt.Receipt).Hash -ne $receiptHash) {
        throw 'Expected two captures and the unchanged original receipt after restart.'
    }
    Test-CaptureUpgrade
    $tray = Get-ScheduledTask -TaskPath '\' -TaskName $trayName
    if ($tray.Actions[0].Execute -notlike '*\zink-tray.exe') { throw 'The shared tray action is missing.' }
    if (!(Test-Path -LiteralPath $shortcutPath -PathType Leaf)) { throw 'The shared tray Start Menu shortcut is missing.' }
    $shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($shortcutPath)
    if ($shortcut.TargetPath -ne $tray.Actions[0].Execute) { throw 'The tray Start Menu shortcut points to the wrong executable.' }
    # Both layouts share a login task. Removing the first keeps the tray available.
    & $installer @fillArgs -Python $python
    if ((Get-ScheduledTask -TaskPath '\' -TaskName $trayName).Actions[0].Execute -ne $tray.Actions[0].Execute) {
        throw 'The second capture queue replaced the first tray action.'
    }
    $shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($shortcutPath)
    if ($shortcut.TargetPath -ne $tray.Actions[0].Execute) { throw 'The second setup changed the tray Start Menu shortcut.' }
    & $remover @argsCommon
    if (!(Get-ScheduledTask -TaskPath '\' -TaskName $trayName)) { throw 'Removing the first queue removed the shared tray.' }
    if (!(Test-Path -LiteralPath $shortcutPath -PathType Leaf)) { throw 'Removing the first queue removed the tray Start Menu shortcut.' }
    & $remover @fillArgs
    Assert-Unregistered
    if (!(Test-Path -LiteralPath $receipt.Receipt) -or !(Test-Path -LiteralPath $receipt.Preview)) { throw 'Removal deleted capture history.' }
    & $remover @argsCommon
} finally {
    if (Get-ScheduledTask -TaskName $layout.task -ErrorAction SilentlyContinue) { & $remover @argsCommon }
    if (Get-ScheduledTask -TaskName $fill.task -ErrorAction SilentlyContinue) { & $remover @fillArgs }
}
Write-Output 'Windows capture installation, rollback, next-launch upgrade, worker update check, tray shortcut, capture receipts and safe removal passed.'
