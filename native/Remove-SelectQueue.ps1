# Unregister one explicitly selected Windows queue; retain every private file.
[CmdletBinding(SupportsShouldProcess)]
param(
    [ValidateSet('Capture','Live')][string]$Mode = 'Capture',
    [ValidateSet('Fill','PreserveEdges')][string]$PreparationMode = 'Fill',
    [string]$Root = (Join-Path $env:LOCALAPPDATA 'ZinkProbe'),
    [int]$Port = 0
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'Windows-QueueCommon.ps1')
$null = Get-ZinkWindowsAdmin
$layout = Get-ZinkQueueLayout ([IO.Path]::GetFullPath($Root)) $Mode $PreparationMode $Port
$mutex = New-Object Threading.Mutex($false, "Local\$($layout.task)")
$locked = $false
try {
    $locked = $mutex.WaitOne(0)
    if (!$locked) { throw 'Another setup or removal is already running for this queue.' }
    $queue = Get-ZinkQueue $layout.queue
    $task = Get-ScheduledTask -TaskName $layout.task -TaskPath '\' -ErrorAction SilentlyContinue
    if (!$queue -and !$task) {
        if ($PSCmdlet.ShouldProcess('Sprocket Select tray', 'Remove its registration if unused')) {
            & (Join-Path $PSScriptRoot 'Install-SelectTray.ps1') -RemoveIfUnused
        }
        Write-Output 'This managed queue and task are already absent.'
        return
    }
    if ($task) { Assert-ZinkOwnsTask $task $layout }
    if (@(Get-ChildItem -LiteralPath (Join-Path $layout.data 'incoming') -Filter '*.rgb' -ErrorAction SilentlyContinue).Count) {
        throw 'The bridge has an active or unresolved raster. Check its job receipt and status before removing the queue.'
    }
    if ($queue) {
        if (!$task) { throw 'No managed bridge task was found for the existing queue. Inspect its ownership before removing it.' }
        Assert-ZinkQueueEndpoint $queue $layout
        if (@(Get-PrintJob -PrinterName $layout.queue).Count) { throw 'Finish or cancel the selected queue jobs before removing it.' }
        if ((Get-ZinkDefaultPrinter).Name -eq $layout.queue) {
            throw 'Select a different Windows default printer before removing this queue.'
        }
    }
    if ($PSCmdlet.ShouldProcess($layout.queue, 'Remove the queue and its managed bridge task')) {
        if ($queue) { Remove-Printer -Name $layout.queue }
        if ($task) {
            Stop-ScheduledTask -TaskName $layout.task -TaskPath '\'
            Unregister-ScheduledTask -TaskName $layout.task -TaskPath '\' -Confirm:$false
        }
        & (Join-Path $PSScriptRoot 'Install-SelectTray.ps1') -RemoveIfUnused
        Write-Output "Private captures and job journals are retained at $($layout.data)."
    }
} finally {
    if ($locked) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
}
