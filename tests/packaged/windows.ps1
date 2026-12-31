# Disposable Windows runner only. Use the two verified, extracted setup ZIPs.
$ErrorActionPreference = 'Stop'
if ($env:GITHUB_ACTIONS -ne 'true' -or $env:RUNNER_OS -ne 'Windows' -or
    ($env:RUNNER_ENVIRONMENT -ne 'github-hosted' -and $env:ZINK_RUNNER_TYPE -ne 'github-hosted')) {
    throw 'This rehearsal needs a disposable GitHub-hosted Windows runner.'
}
$old = Join-Path $env:ZINK_TRIAL 'old\windows'
$new = Join-Path $env:ZINK_TRIAL 'new\windows'
. (Join-Path $new 'Windows-QueueCommon.ps1')
$python = Join-Path $env:pythonLocation 'python.exe'
$root = [IO.Path]::GetFullPath((Join-Path $env:TEMP ('zink-' + [guid]::NewGuid().ToString('N'))))
$shortcut = Join-Path ([Environment]::GetFolderPath('Programs')) 'Zink Probe.lnk'
$default = (Get-ZinkDefaultPrinter).Name
$printers = @(Get-Printer | ForEach-Object Name | Sort-Object)

function Assert-CleanHost {
    $current = @(Get-Printer | ForEach-Object Name | Sort-Object)
    if (($current -join '|') -ne ($printers -join '|') -or (Get-ZinkDefaultPrinter).Name -ne $default -or
        ($current -like 'HP Sprocket Select*') -or (Test-Path -LiteralPath $shortcut) -or
        @(Get-ScheduledTask -TaskPath '\' | Where-Object TaskName -Like 'ZinkProbe-*').Count) {
        throw 'Expected the original printer list and default, no Select queues, no tray shortcut and no Zink tasks.'
    }
}

function Get-BridgeAction {
    $task = Get-ScheduledTask -TaskPath '\' -TaskName $layout.task
    Assert-ZinkOwnsTask $task $layout
    return $task.Actions[0]
}

function Assert-Action($Actual, $Expected) {
    foreach ($field in 'Execute','Arguments','WorkingDirectory') {
        if ($Actual.$field -cne $Expected.$field) { throw "Unexpected bridge task $field." }
    }
}

function Restart-Capture($Running, $Next) {
    Assert-Action (Get-BridgeAction) $Next
    Assert-ZinkCaptureRoute $layout
    Assert-ZinkCaptureEmpty $layout
    if (!(Get-ZinkListener $layout $Running.Execute)) { throw 'Unexpected listener before restart.' }
    Stop-ScheduledTask -TaskName $layout.task -TaskPath '\'
    for ($i=0; $i -lt 30 -and (Get-ZinkListener $layout $Running.Execute); $i++) { Start-Sleep -Milliseconds 500 }
    if (Get-ZinkListener $layout $Running.Execute) { throw 'Old listener did not stop.' }
    Start-ScheduledTask -TaskName $layout.task -TaskPath '\'
    for ($i=0; $i -lt 30 -and !(Get-ZinkListener $layout $Next.Execute); $i++) { Start-Sleep -Milliseconds 500 }
    if (!(Get-ZinkListener $layout $Next.Execute)) { throw 'New listener did not start.' }
}

function Assert-History {
    foreach ($file in $history.Keys) {
        if ((Get-FileHash -LiteralPath $file).Hash -ne $history[$file]) {
            throw 'Configuration or an earlier job changed.'
        }
    }
}

function Test-Generation($Bundle, $Version, $Number) {
    Assert-History
    $action = Get-BridgeAction
    $bin = Split-Path $action.Execute -Parent
    $worker = Join-Path (Split-Path $bin -Parent) 'venv\Scripts\python.exe'
    $process = Get-ZinkListener $layout $action.Execute
    if (!$action.Arguments.StartsWith('"' + $worker + '" ') -or !$process -or
        !$process.CommandLine.EndsWith(' ' + $action.Arguments)) {
        throw 'Listener or worker does not match the selected generation.'
    }
    $installed = & $worker -I -B -c "from importlib.metadata import version; print(version('zink-probe'))"
    if ($LASTEXITCODE -or $installed -cne $Version) { throw "Expected worker $Version, got $installed." }
    $manifest = Get-Content -LiteralPath (Join-Path $Bundle 'runtime\SHA256.json') -Raw | ConvertFrom-Json
    foreach ($entry in $manifest) {
        if ((Get-FileHash -LiteralPath (Join-Path $bin $entry.Path)).Hash -ne $entry.Hash) {
            throw 'Active runtime differs from the downloaded package.'
        }
    }

    # The packaged validator sends one tagged synthetic page only after it
    # proves the loopback capture route, then waits for the matching receipt.
    & (Join-Path $Bundle 'Validate-CaptureQueue.ps1') @queueArgs
    Assert-History
    $jobs = Join-Path $layout.data 'jobs'
    $receipts = @(Get-ZinkCaptureReceipt $layout)
    $fresh = @($receipts | Where-Object { !$history.ContainsKey($_.Receipt) })
    if ($receipts.Count -ne $Number -or $fresh.Count -ne 1 -or
        @(Get-ChildItem -LiteralPath $jobs -Directory).Count -ne (2 * $Number - 1)) {
        throw "Expected one new tagged Windows capture with Bluetooth closed and no other new jobs."
    }
    # Windows rasterizes each PrintDocument afresh. Verify its actual pixels
    # and receipt here, then test byte equality with a fixed IPP input below.
    $job = Split-Path $fresh[0].Receipt -Parent
    if ($Number -eq 1) { $baseline.job = $job }
    @'
import hashlib, json, sys
from pathlib import Path
from PIL import Image, ImageChops, ImageStat

def read(folder):
    path = Path(folder)
    receipt = json.loads((path / 'result.json').read_bytes())
    prep = json.loads((path / 'preparation.json').read_bytes())
    jpeg = path / 'image.jpg'
    digest = hashlib.sha256(jpeg.read_bytes()).hexdigest()
    assert digest == receipt['sha256'] == prep['encoding']['sha256']
    assert jpeg.stat().st_size == receipt['jpeg_bytes'] == prep['encoding']['bytes']
    assert prep['geometry']['mode'] == receipt['preparation_mode'] == sys.argv[3]
    image = Image.open(jpeg)
    assert image.format == 'JPEG' and image.mode == 'RGB' and image.size == (768, 1152)
    assert ImageChops.difference(image, Image.open(path / 'preview.png')).getbbox() is None
    return image, prep, receipt

ref, old, first = read(sys.argv[1])
img, new, current = read(sys.argv[2])
diff = ImageStat.Stat(ImageChops.difference(ref, img))
print('Windows JPEG', current['sha256'], 'source', current['source_size'],
      'IPP quality', current['ipp_quality'], 'mean absolute RGB differences', diff.mean)
assert first['ipp_quality'] == current['ipp_quality'] and old['geometry'] == new['geometry']
assert max(diff.mean) <= 3, 'Windows rendering shifted by more than 3 levels per channel on average'
# Validate-CaptureQueue draws 40 x 60 red, lime and blue rectangles on a
# 228 x 343 page (hundredths of an inch). Sample inside each painted region.
left, top, right, bottom = new['geometry']['scaled_image_box']
for channel, center in enumerate((30, 75, 120)):
    x = round(left + center * (right - left) / 228)
    y = round(top + 80 * (bottom - top) / 343)
    rgb = ImageStat.Stat(img.crop((x-8, y-8, x+8, y+8))).mean
    assert rgb[channel] >= 150 and all(rgb[channel] - rgb[i] > 75 for i in range(3) if i != channel), rgb
'@ | & $worker -I -B - $baseline.job $job $layout.preparation_mode
    if ($LASTEXITCODE) { throw 'Windows capture validation failed.' }
    & $worker -I -B (Join-Path $PSScriptRoot 'direct.py') $layout.data $layout.port $layout.preparation_mode $Number
    if ($LASTEXITCODE -or @(Get-ChildItem -LiteralPath $jobs -Directory).Count -ne (2 * $Number)) {
        throw 'Expected exactly one new deterministic IPP capture.'
    }
    Assert-History
    foreach ($file in Get-ChildItem -LiteralPath $jobs -File -Recurse) {
        $history[$file.FullName] = (Get-FileHash -LiteralPath $file.FullName).Hash
    }
    Write-Host "$mode capture pair $Number, worker $installed, Bluetooth closed."
}

Assert-CleanHost
if (Test-Path -LiteralPath $root) { throw 'Temporary installation already exists.' }
foreach ($mode in 'PreserveEdges','Fill') {
    $probe = New-Object Net.Sockets.TcpListener([Net.IPAddress]::Loopback, 0)
    try { $probe.Start(); $port = $probe.LocalEndpoint.Port } finally { $probe.Stop() }
    $layout = Get-ZinkQueueLayout $root 'Capture' $mode $port
    $queueArgs = @{ Root=$root; PreparationMode=$mode; Port=$port }
    & (Join-Path $old 'Install-SelectQueue.ps1') @queueArgs -Mode Capture -Python $python
    try {
        $config = Join-Path $layout.data 'config.json'
        $history = @{}
        $baseline = @{}
        $history[$config] = (Get-FileHash -LiteralPath $config).Hash
        $original = Get-BridgeAction
        Test-Generation $old '0.1.0rc2' 1
        $listener = Get-ZinkListener $layout $original.Execute
        $options = @{
            Root=$root; TaskName=$layout.task; ExpectedVersion='0.1.0rc2'; UpgradeVersion='0.1.0rc3'
            NativeDirectory=(Join-Path $new 'runtime')
            Wheel=(Join-Path $new 'wheel\zink_probe-0.1.0rc3-py3-none-any.whl')
        }
        $upgrade = Join-Path $new 'Update-SelectBridgeWindow.ps1'
        if ((& $upgrade @options) -cne 'ZINK_UPDATED') { throw 'Expected next-launch upgrade.' }
        $next = Get-BridgeAction
        if ((& $upgrade @options) -cne 'ZINK_CURRENT') { throw 'Retry did not recognize the staged runtime.' }
        if (!$listener -or (Get-ZinkListener $layout $original.Execute).ProcessId -ne $listener.ProcessId -or
            $original.Execute -eq $next.Execute) { throw 'The handoff must preserve the running RC2 listener.' }
        Restart-Capture $original $next
        Test-Generation $new '0.1.0rc3' 2

        # Restore the recorded action only after validating it against the
        # original task and checking that RC3 is still the registered action.
        $runtime = Split-Path (Split-Path $next.Execute -Parent) -Parent
        $record = Get-Content -LiteralPath (Join-Path $runtime 'previous-action.json') -Raw | ConvertFrom-Json
        if ($record.TaskName -ne $layout.task -or $record.PreviousVersion -ne '0.1.0rc2' -or
            $record.NextVersion -ne '0.1.0rc3' -or $record.NextExecute -ne $next.Execute -or
            $record.ConfigSHA256 -ne $history[$config]) { throw 'Unexpected rollback record.' }
        $saved = $record.PreviousAction
        Assert-Action $saved $original
        Assert-Action (Get-BridgeAction) $next
        Assert-ZinkCaptureEmpty $layout
        $restore = New-ScheduledTaskAction -Execute $saved.Execute -Argument $saved.Arguments -WorkingDirectory $saved.WorkingDirectory
        Set-ScheduledTask -TaskName $layout.task -TaskPath '\' -Action $restore | Out-Null
        Restart-Capture $next $original
        Test-Generation $old '0.1.0rc2' 3
    } finally {
        & (Join-Path $old 'Remove-SelectQueue.ps1') @queueArgs -Mode Capture
    }
    Assert-CleanHost
    Assert-History
}
Write-Host 'Packaged Windows RC2 -> RC3 -> RC2 passed for both layouts. No Select queues, tasks or tray shortcut remain.'
