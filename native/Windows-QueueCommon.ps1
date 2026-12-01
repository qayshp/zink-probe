# Shared by the Windows queue installer, remover and capture validator.
function Get-ZinkQueueLayout([string]$Root, [string]$Mode, [string]$PreparationMode, [int]$Port) {
    $preserve = $PreparationMode -eq 'PreserveEdges'
    $layout = if ($preserve) { 'preserve-edges' } else { 'fill' }
    $profileRoot = if ($preserve) { Join-Path $Root 'preserve-edges' } else { $Root }
    $task = if ($preserve) { 'ZinkProbe-Select-PreserveEdges' } else { 'ZinkProbe-Select' }
    $base = if ($preserve) { 'HP Sprocket Select (Preserve edges)' } else { 'HP Sprocket Select' }
    $modeName = $Mode.ToLowerInvariant()
    if ($Mode -eq 'Live') { $task += '-Live' }
    $queue = if ($Mode -eq 'Live') { $base } else { "$base (capture)" }
    if (!$Port) {
        $Port = if ($preserve) { 8632 } else { 8631 }
        if ($Mode -eq 'Live') { $Port += 10 }
    }
    if ($Port -lt 1024 -or $Port -gt 65535) { throw 'Choose a local port between 1024 and 65535.' }
    @{
        queue = $queue
        task = $task
        root = $profileRoot
        data = (Join-Path $profileRoot $modeName)
        port = $Port
        url = "http://127.0.0.1:$Port/ipp/print"
        preparation_mode = $layout
        requires_existing_borderless_live = ($preserve -and $Mode -eq 'Live')
    }
}

function Get-ZinkQueue([string]$Name) {
    Get-Printer | Where-Object Name -EQ $Name
}

function Get-ZinkQueueEndpoint($Queue) {
    if (!$Queue -or $Queue.DriverName -ne 'Microsoft IPP Class Driver') {
        throw 'The named queue does not use the Microsoft IPP Class Driver.'
    }
    if ($Queue.PortName -match '^https?://|^ipp://') { return $Queue.PortName }
    $port = Get-PrinterPort -Name $Queue.PortName
    # Windows 11 directed IPP uses the WSD monitor even for literal loopback.
    # Follow the queue's real port to its IPP device, which records its URL.
    $guidPattern = '[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}'
    if ($port.PortMonitor -ne 'WSD Port Monitor' -or $port.Name -notmatch "^WSD-$guidPattern$") {
        throw 'Cannot verify the exact IPP address for this Windows queue.'
    }
    $portPath = 'HKLM:\SYSTEM\CurrentControlSet\Control\Print\Monitors\WSD Port\Ports'
    $device = Get-ItemProperty -LiteralPath "$portPath\$($port.Name)" -Name 'Printer UUID'
    if ($device.'Printer UUID' -notmatch "^$guidPattern$") {
        throw 'Cannot verify the Windows IPP device associated with this queue.'
    }
    (Get-PnpDeviceProperty -InstanceId ('SWD\IPP\' + $device.'Printer UUID') -KeyName '{656A3BB3-ECC0-43FD-8477-4AE0404A96CD} 4102').Data
}

function Assert-ZinkQueueEndpoint($Queue, $Layout) {
    $endpoint = Get-ZinkQueueEndpoint $Queue
    if ($endpoint -cnotin @($Layout.url, "ipp://127.0.0.1:$($Layout.port)/ipp/print")) {
        throw "Queue '$($Layout.queue)' does not point to $($Layout.url)."
    }
}

function Get-ZinkListener($Layout, [string]$Exe) {
    $listeners = @(Get-NetTCPConnection -State Listen -LocalPort $Layout.port -ErrorAction SilentlyContinue)
    if ($listeners.Count -ne 1 -or $listeners[0].LocalAddress -ne '127.0.0.1') { return }
    $listener = $listeners[0]
    $process = @(Get-CimInstance Win32_Process -Filter "ProcessId = $($listener.OwningProcess)")
    if ($process.Count -ne 1 -or $process[0].Name -ne 'zink-ipp.exe' -or !$process[0].ExecutablePath) { return }
    if ($Exe -and $process[0].ExecutablePath -ne $Exe) { return }
    $configPath = Join-Path $Layout.data 'config.json'
    # Installer-generated arguments are quoted and the final argument is the port.
    $configArg = [regex]::Escape('"' + $configPath + '"')
    if ($process[0].CommandLine -notmatch "(^|\s)$configArg\s" -or $process[0].CommandLine -notmatch "\s$($Layout.port)$") { return }
    return $process[0]
}

function Read-ZinkCaptureConfig($Layout) {
    $path = Join-Path $Layout.data 'config.json'
    if (!(Test-Path -LiteralPath $path -PathType Leaf)) { throw "Capture configuration is missing at $path." }
    $config = Get-Content -LiteralPath $path -Raw | ConvertFrom-Json
    if ($config.schema -ne 1 -or $config.mode -ne 'capture' -or $config.data_dir -ne $Layout.data -or
        $config.address -or $config.device_id -or $config.adapter -or $config.journal_path -or $config.live_after_ns) {
        throw 'Validation requires the exact capture-only configuration without printer credentials.'
    }
}

function Assert-ZinkCaptureRoute($Layout) {
    Read-ZinkCaptureConfig $Layout
    Assert-ZinkQueueEndpoint (Get-ZinkQueue $Layout.queue) $Layout
    if (!(Get-ZinkListener $Layout)) {
        throw "The capture bridge does not own the loopback listener on port $($Layout.port). Check the scheduled task and bridge.log."
    }
}

function Assert-ZinkCaptureEmpty($Layout) {
    if (@(Get-PrintJob -PrinterName $Layout.queue).Count) {
        throw "Finish or cancel jobs in '$($Layout.queue)' before continuing."
    }
    if (@(Get-ChildItem -LiteralPath (Join-Path $Layout.data 'incoming') -Filter '*.rgb' -ErrorAction SilentlyContinue).Count) {
        throw 'An unresolved capture raster remains. Inspect the capture queue before continuing.'
    }
    foreach ($job in Get-ChildItem -LiteralPath (Join-Path $Layout.data 'jobs') -Directory -ErrorAction SilentlyContinue) {
        $receipt = Join-Path $job.FullName 'result.json'
        if (!(Test-Path -LiteralPath $receipt -PathType Leaf) -or
            (Get-Content -LiteralPath $receipt -Raw | ConvertFrom-Json).state -ne 'captured') {
            throw 'An incomplete capture worker record remains. Inspect the capture queue before continuing.'
        }
    }
}

function Get-ZinkCaptureReceipt($Layout, [string]$Tag) {
    foreach ($job in Get-ChildItem -LiteralPath (Join-Path $Layout.data 'jobs') -Directory -ErrorAction SilentlyContinue) {
        $receiptPath = Join-Path $job.FullName 'result.json'
        if (!(Test-Path -LiteralPath $receiptPath -PathType Leaf)) { continue }
        try { $receipt = Get-Content -LiteralPath $receiptPath -Raw | ConvertFrom-Json }
        catch { continue } # A different worker may still be writing its receipt.
        if ($receipt.capture_tag -notmatch '^[0-9a-f]{32}$' -or ($Tag -and $receipt.capture_tag -cne $Tag)) { continue }
        $preview = Join-Path $job.FullName 'preview.png'
        if ($receipt.schema -eq 1 -and $receipt.local_id -eq $job.Name -and $receipt.mode -eq 'capture' -and
            $receipt.state -eq 'captured' -and $false -eq $receipt.bluetooth_opened -and
            $receipt.preparation_mode -eq $Layout.preparation_mode -and (Test-Path -LiteralPath $preview -PathType Leaf)) {
            [pscustomobject]@{ Receipt = $receiptPath; Preview = $preview; Job = $receipt.local_id }
        }
    }
}

function Get-ZinkWindowsAdmin {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    if (!$principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw 'Open Windows PowerShell as administrator under the same account that will print.'
    }
    return $identity
}

function Get-ZinkDefaultPrinter {
    Get-CimInstance Win32_Printer -Filter 'Default = TRUE'
}

function Restore-ZinkDefaultPrinter($Default) {
    if (!$Default -or (Get-ZinkDefaultPrinter).Name -eq $Default.Name) { return }
    $result = Invoke-CimMethod -InputObject $Default -MethodName SetDefaultPrinter
    if ($result.ReturnValue -ne 0 -or (Get-ZinkDefaultPrinter).Name -ne $Default.Name) {
        throw "Windows changed the default printer and could not restore '$($Default.Name)'. Select it again in Windows Settings."
    }
}

function Assert-ZinkOwnsTask($Task, $Layout) {
    $actions = @($Task.Actions)
    $config = [regex]::Escape('"' + (Join-Path $Layout.data 'config.json') + '"')
    $runtime = Join-Path $Layout.data 'runtime'
    $expected = [regex]::Escape($runtime + [IO.Path]::DirectorySeparatorChar)
    if ($actions.Count -ne 1 -or $actions[0].Execute -notmatch "^$expected[a-f0-9]{32}\\bin\\zink-ipp\.exe$" -or
        $actions[0].Arguments -notmatch "(^|\s)$config\s" -or $actions[0].Arguments -notmatch "\s$($Layout.port)$") {
        throw "Task '$($Layout.task)' is not managed by this installation. Inspect it before making changes."
    }
}
