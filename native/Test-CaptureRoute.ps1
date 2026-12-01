# Offline read-only routing test. No real Windows print or Bluetooth APIs run.
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'Windows-QueueCommon.ps1')
$root = Join-Path ([IO.Path]::GetTempPath()) ('zink-route-test-' + [guid]::NewGuid().ToString('N'))
$layout = Get-ZinkQueueLayout $root 'Capture' 'Fill' 0
$configPath = Join-Path $layout.data 'config.json'
$validator = Join-Path $PSScriptRoot 'Validate-CaptureQueue.ps1'
$routeFixture = @{ rawEndpoint = $layout.url; configArg = $configPath; printingReached = $false }
$testPort = 'WSD-11111111-2222-3333-4444-555555555555'
$testUuid = '66666666-7777-8888-9999-aaaaaaaaaaaa'
function Get-Printer { [pscustomobject]@{ Name = $layout.queue; DriverName = 'Microsoft IPP Class Driver'; PortName = $testPort } }
function Get-PrinterPort($Name) {
    if ($Name -ne $testPort) { throw 'The installed port was not queried.' }
    [pscustomobject]@{ Name = $Name; PortMonitor = 'WSD Port Monitor' }
}
function Get-ItemProperty($LiteralPath, $Name) {
    if (!$LiteralPath.EndsWith("\$testPort") -or $Name -ne 'Printer UUID') { throw 'The real port-to-device mapping was not queried.' }
    [pscustomobject]@{ 'Printer UUID' = $testUuid }
}
function Get-PnpDeviceProperty($InstanceId, $KeyName) {
    if ($InstanceId -ne "SWD\IPP\$testUuid" -or $KeyName -ne '{656A3BB3-ECC0-43FD-8477-4AE0404A96CD} 4102') { throw 'The installed IPP endpoint property was not queried.' }
    [pscustomobject]@{ Data = $routeFixture.rawEndpoint }
}
function Get-NetTCPConnection($State, $LocalPort) { [pscustomobject]@{ LocalAddress = '127.0.0.1'; OwningProcess = 124 } }
function Get-CimInstance($Class, $Filter) {
    [pscustomobject]@{ Name = 'zink-ipp.exe'; ExecutablePath = 'zink-ipp.exe'; CommandLine = "zink-ipp.exe python `"$($routeFixture.configArg)`" x x x $($layout.port)" }
}
function Get-PrintJob($PrinterName) {}
function Add-Type($AssemblyName) { $routeFixture.printingReached = $true; throw 'The test reached drawing and could submit a page.' }

function Assert-Rejected([string]$Message) {
    try { & $validator -Root $root }
    catch {
        if ($_.Exception.Message -notlike "*$Message*" -or $routeFixture.printingReached) { throw }
        return
    }
    throw 'The validator should have stopped before a print could be submitted.'
}

try {
    New-Item -ItemType Directory -Path $layout.data -Force | Out-Null
    @{ schema = 1; data_dir = $layout.data; mode = 'capture' } | ConvertTo-Json | Set-Content -LiteralPath $configPath
    $routeFixture.rawEndpoint = 'http://127.0.0.1:8641/ipp/print'
    Assert-Rejected 'does not point'
    $routeFixture.rawEndpoint = 'http://127.0.0.1:8631/other'
    Assert-Rejected 'does not point'
    $routeFixture.rawEndpoint = $layout.url
    $routeFixture.configArg = Join-Path $root 'live/config.json'
    Assert-Rejected 'does not own'
    $routeFixture.configArg = $configPath
    $output = & $validator -Root $root -CheckOnly
    if ($output -notlike 'Verified capture route:*' -or $routeFixture.printingReached) { throw 'The correct route was not accepted without printing.' }

    $jobId = [guid]::NewGuid().ToString('D')
    $tag = [guid]::NewGuid().ToString('N')
    $job = Join-Path $layout.data "jobs/$jobId"
    New-Item -ItemType Directory -Path $job -Force | Out-Null
    Set-Content -LiteralPath (Join-Path $job 'preview.png') -Value 'test placeholder'
    @{ schema = 1; local_id = $jobId; mode = 'capture'; state = 'captured'; preparation_mode = 'fill'; capture_tag = $tag; bluetooth_opened = $false } |
        ConvertTo-Json | Set-Content -LiteralPath (Join-Path $job 'result.json')
    if (Get-ZinkCaptureReceipt $layout ([guid]::NewGuid().ToString('N'))) { throw 'An unrelated receipt unexpectedly matched.' }
    if ((Get-ZinkCaptureReceipt $layout $tag).Job -ne $jobId) { throw 'The expected receipt did not match.' }
} finally {
    if (Test-Path -LiteralPath $root) { Remove-Item -LiteralPath $root -Force -Recurse }
}
Write-Output 'Offline capture route and exact receipt checks passed.'
