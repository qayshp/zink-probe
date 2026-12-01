# Sends a synthetic page only after proving the Windows queue targets the
# running loopback capture bridge. No Bluetooth or paper is used.
[CmdletBinding()]
param(
    [string]$Root = (Join-Path $env:LOCALAPPDATA 'ZinkProbe'),
    [ValidateSet('Fill','PreserveEdges')][string]$PreparationMode = 'Fill',
    [int]$Port = 0,
    [ValidateSet('Portrait','Landscape','MultipageRejection')][string]$Test = 'Portrait',
    [switch]$CheckOnly
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
. (Join-Path $PSScriptRoot 'Windows-QueueCommon.ps1')
$layout = Get-ZinkQueueLayout ([IO.Path]::GetFullPath($Root)) 'Capture' $PreparationMode $Port
$queueName = $layout.queue
Assert-ZinkCaptureRoute $layout
Assert-ZinkCaptureEmpty $layout
if ($CheckOnly) {
    Write-Output "Verified capture route: $queueName -> $($layout.url)"
    return
}
# Deliberate failure can leave a Windows spooler entry or diagnostic file.
# Keep it off the onboarding queue and require a separate explicit local root.
if ($Test -eq 'MultipageRejection' -and (!$PSBoundParameters.ContainsKey('Root') -or !$Port)) {
    throw 'MultipageRejection is developer-only. Use a separate capture installation on a disposable Windows test account or VM, with an explicit -Root and -Port.'
}
Add-Type -AssemblyName System.Drawing
function Send-CapturePage([string]$DocumentName, [bool]$Landscape, [int]$Pages) {
    $doc = New-Object System.Drawing.Printing.PrintDocument
    try {
        $doc.PrinterSettings.PrinterName = $queueName
        $doc.PrintController = New-Object System.Drawing.Printing.StandardPrintController
        $doc.DocumentName = $DocumentName
        $doc.PrinterSettings.Copies = 1
        $paper = @($doc.PrinterSettings.PaperSizes | Where-Object { $_.Width -ge 227 -and $_.Width -le 230 -and $_.Height -ge 341 -and $_.Height -le 344 })
        if ($paper.Count -ne 1) { throw 'Windows did not expose the expected 58 x 87 mm paper.' }
        $doc.DefaultPageSettings.PaperSize = $paper[0]
        $doc.DefaultPageSettings.Landscape = $landscape
        $doc.DefaultPageSettings.Color = $true
        $doc.DefaultPageSettings.Margins = New-Object System.Drawing.Printing.Margins(0,0,0,0)
        $drawing = @{ pageNumber = 0 }
        $doc.add_PrintPage({
            param($sender,$e)
            $e.Graphics.Clear([Drawing.Color]::White)
            $font = New-Object Drawing.Font('Arial',12)
            try {
                $e.Graphics.DrawString('CAPTURE ONLY', $font, [Drawing.Brushes]::Black, 10, 12)
                $e.Graphics.FillRectangle([Drawing.Brushes]::Red,10,50,40,60)
                $e.Graphics.FillRectangle([Drawing.Brushes]::Lime,55,50,40,60)
                $e.Graphics.FillRectangle([Drawing.Brushes]::Blue,100,50,40,60)
                $e.Graphics.DrawRectangle([Drawing.Pens]::Black,5,5,($e.PageBounds.Width-10),($e.PageBounds.Height-10))
                $e.Graphics.DrawString("$($e.PageBounds.Width) x $($e.PageBounds.Height)", $font, [Drawing.Brushes]::Black,10,120)
            } finally { $font.Dispose() }
            $drawing.pageNumber++
            $e.HasMorePages = $drawing.pageNumber -lt $Pages
        }.GetNewClosure())
        # Recheck immediately before the spooler can accept a page.
        Assert-ZinkCaptureRoute $layout
        $doc.Print()
    } finally { $doc.Dispose() }
}
$tag = [guid]::NewGuid().ToString('N')
$title = "ZinkCapture-$tag"
$pages = if ($Test -eq 'MultipageRejection') { 2 } else { 1 }
$default = Get-ZinkDefaultPrinter
try {
    try { Send-CapturePage $title ($Test -eq 'Landscape') $pages }
    catch {
        if ($Test -ne 'MultipageRejection') { throw }
        Write-Warning "The spooler returned an error: $_"
    }

    $deadline = [DateTime]::UtcNow.AddSeconds(60)
    do {
        $result = @(Get-ZinkCaptureReceipt $layout $tag)
        $pending = @(Get-PrintJob -PrinterName $queueName)
        if ($Test -eq 'MultipageRejection') {
            if ($result.Count) { throw 'The two-page test unexpectedly produced a captured page.' }
            # The spooler may drop an aborted job. Require the bridge's
            # explicit rejection for this exact synthetic title.
            $log = Join-Path $layout.data 'bridge.log'
            if ((Test-Path -LiteralPath $log) -and (Select-String -LiteralPath $log -SimpleMatch "Capture validation $tag rejected multiple pages." -Quiet)) {
                Write-Output 'The capture bridge rejected the deliberate two-page test. Inspect this development queue for retained diagnostics.'
                return
            }
        } elseif ($result.Count -eq 1 -and !$pending.Count) {
            # A receipt can become visible slightly before its raw page is removed.
            $raw = Join-Path $layout.data "incoming/$($result[0].Job).rgb"
            if (!(Test-Path -LiteralPath $raw)) {
                Assert-ZinkCaptureEmpty $layout
                Write-Output "Capture successful. Preview: $($result[0].Preview)"
                Write-Output "Receipt: $($result[0].Receipt)"
                Write-Output 'The capture queue is clear. No photo was sent over Bluetooth.'
                return
            }
        } elseif ($result.Count -gt 1) { throw 'More than one receipt matched this validation page.' }
        Start-Sleep -Milliseconds 500
    } while ([DateTime]::UtcNow -lt $deadline)
    throw "Windows validation timed out without a verified $Test result. Check the named capture queue and $($layout.data) before retrying."
} finally {
    Restore-ZinkDefaultPrinter $default
}
