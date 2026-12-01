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
$root = Join-Path $env:TEMP ('zink-setup-test-' + [guid]::NewGuid().ToString('N'))
$portProbe = New-Object Net.Sockets.TcpListener([Net.IPAddress]::Loopback, 0)
try {
    $portProbe.Start()
    $port = $portProbe.LocalEndpoint.Port
} finally { $portProbe.Stop() }
$layout = Get-ZinkQueueLayout $root 'Capture' 'PreserveEdges' $port
$argsCommon = @{ Root = $root; PreparationMode = 'PreserveEdges'; Port = $port }
if (!$Python) { $Python = Get-Command python.exe -CommandType Application | Select-Object -First 1 -ExpandProperty Source }
if (!$Python) { throw 'Choose one Windows Python interpreter with -Python.' }
$default = (Get-ZinkDefaultPrinter).Name
$otherPrinters = @(Get-Printer | ForEach-Object Name | Sort-Object)
if ($otherPrinters -contains $layout.queue -or (Get-ScheduledTask -TaskName $layout.task -ErrorAction SilentlyContinue)) {
    throw 'This integration test requires an unused Preserve edges capture name on a disposable Windows runner.'
}
function Assert-Unregistered {
    if ((Get-ZinkQueue $layout.queue) -or (Get-ScheduledTask -TaskName $layout.task -ErrorAction SilentlyContinue)) {
        throw 'The test capture queue or task was left registered.'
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
    & $installer @argsCommon -Python $python
    & $validator @argsCommon
    $receipt = Get-ZinkCaptureReceipt $layout
    if (@($receipt).Count -ne 1) { throw 'Expected exactly one captured synthetic page.' }
    & $remover @argsCommon
    Assert-Unregistered
    if (!(Test-Path -LiteralPath $receipt.Receipt) -or !(Test-Path -LiteralPath $receipt.Preview)) { throw 'Removal deleted capture history.' }
    & $remover @argsCommon
} finally {
    if (Get-ScheduledTask -TaskName $layout.task -ErrorAction SilentlyContinue) { & $remover @argsCommon }
}
Write-Output 'Windows capture installation, rollback, retry, single-page receipt and safe removal passed.'
