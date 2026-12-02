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
if (!$Python) { $Python = Get-Command python.exe -CommandType Application | Select-Object -First 1 -ExpandProperty Source }
if (!$Python) { throw 'Choose one Windows Python interpreter with -Python.' }
$default = (Get-ZinkDefaultPrinter).Name
$otherPrinters = @(Get-Printer | ForEach-Object Name | Sort-Object)
if ($otherPrinters -contains $layout.queue -or $otherPrinters -contains $fill.queue -or
    @(Get-ScheduledTask -TaskPath '\' | Where-Object TaskName -In @($layout.task,$fill.task,$trayName)).Count) {
    throw 'This integration test requires unused Select capture queues and tray on a disposable Windows runner.'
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
    if ((Get-ZinkDefaultPrinter).Name -ne $default) { throw 'Setup changed the default printer.' }
    $currentPrinters = @(Get-Printer | ForEach-Object Name | Sort-Object)
    if (($otherPrinters -join "`n") -ne ($currentPrinters -join "`n")) { throw 'Setup changed an unrelated Windows queue.' }
}
& $installer @argsCommon -Python $python -Preflight
if (Test-Path -LiteralPath $root) { throw 'Preflight created an installation directory.' }
Assert-Unregistered
try {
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
    $tray = Get-ScheduledTask -TaskPath '\' -TaskName $trayName
    if ($tray.Actions[0].Execute -notlike '*\zink-tray.exe') { throw 'The shared tray action is missing.' }
    # Both layouts share a login task. Removing the first keeps the tray available.
    & $installer @fillArgs -Python $python
    if ((Get-ScheduledTask -TaskPath '\' -TaskName $trayName).Actions[0].Execute -ne $tray.Actions[0].Execute) {
        throw 'The second capture queue replaced the first tray action.'
    }
    & $remover @argsCommon
    if (!(Get-ScheduledTask -TaskPath '\' -TaskName $trayName)) { throw 'Removing the first queue removed the shared tray.' }
    & $remover @fillArgs
    Assert-Unregistered
    if (!(Test-Path -LiteralPath $receipt.Receipt) -or !(Test-Path -LiteralPath $receipt.Preview)) { throw 'Removal deleted capture history.' }
    & $remover @argsCommon
} finally {
    if (Get-ScheduledTask -TaskName $layout.task -ErrorAction SilentlyContinue) { & $remover @argsCommon }
    if (Get-ScheduledTask -TaskName $fill.task -ErrorAction SilentlyContinue) { & $remover @fillArgs }
}
Write-Output 'Windows capture installation, rollback, retry, single-page receipt and safe removal passed.'
