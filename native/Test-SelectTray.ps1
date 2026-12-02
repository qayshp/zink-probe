[CmdletBinding()]
param([switch]$TestUiLifecycle, [switch]$InspectInstalled)
$ErrorActionPreference = 'Stop'
$work = Join-Path ([IO.Path]::GetTempPath()) ('zink-tray-' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $work | Out-Null
try {
    $csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
    $test = Join-Path $work 'TrayTests.exe'
    & $csc /nologo /target:exe /main:SelectTrayTests "/out:$test" /r:System.dll /r:System.Core.dll /r:System.Drawing.dll /r:System.Windows.Forms.dll /r:Microsoft.CSharp.dll (Join-Path $PSScriptRoot 'SelectTray.cs') (Join-Path $PSScriptRoot 'Test-SelectTray.cs')
    if ($LASTEXITCODE) { throw 'Select tray test compilation failed.' }
    $checks = @()
    if ($TestUiLifecycle) { $checks += '--ui-lifecycle' }
    if ($InspectInstalled) { $checks += '--inspect-installed' }
    & $test @checks
    if ($LASTEXITCODE) { throw 'Select tray tests failed.' }
} finally { Remove-Item -LiteralPath $work -Recurse -Force }
