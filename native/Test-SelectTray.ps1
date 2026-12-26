[CmdletBinding()]
param([switch]$TestUiLifecycle, [switch]$InspectInstalled, [switch]$CheckRelease)
$ErrorActionPreference = 'Stop'
$work = Join-Path ([IO.Path]::GetTempPath()) ('zink-tray-' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $work | Out-Null
try {
    $project = Get-Content -LiteralPath (Join-Path (Split-Path -Parent $PSScriptRoot) 'pyproject.toml') -Raw
    $match = [regex]::Match($project, '(?m)^version\s*=\s*"([^"]+)"\s*$')
    if (!$match.Success -or $match.Groups[1].Value -notmatch '^(?:0|[1-9][0-9]{0,8})\.(?:0|[1-9][0-9]{0,8})\.(?:0|[1-9][0-9]{0,8})(?:rc[1-9][0-9]{0,8})?$') {
        throw 'Could not read a release version from pyproject.toml.'
    }
    $version = $match.Groups[1].Value
    $versionSource = Join-Path $work 'TrayVersion.cs'
    [IO.File]::WriteAllText($versionSource, '[assembly: System.Reflection.AssemblyInformationalVersion("' + $version + '")]' + "`r`n")
    $csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
    $test = Join-Path $work 'TrayTests.exe'
    & $csc /nologo /target:exe /main:SelectTrayTests "/out:$test" /r:System.dll /r:System.Core.dll /r:System.Drawing.dll /r:System.Windows.Forms.dll /r:Microsoft.CSharp.dll (Join-Path $PSScriptRoot 'SelectTray.cs') (Join-Path $PSScriptRoot 'Test-SelectTray.cs') $versionSource
    if ($LASTEXITCODE) { throw 'Select tray test compilation failed.' }
    $checks = @('--expected-version', $version)
    if ($TestUiLifecycle) { $checks += '--ui-lifecycle' }
    if ($InspectInstalled) { $checks += '--inspect-installed' }
    # Explicitly opt into fetching public release metadata through an installed worker.
    if ($CheckRelease) { $checks += '--check-release' }
    & $test @checks
    if ($LASTEXITCODE) { throw 'Select tray tests failed.' }
} finally { Remove-Item -LiteralPath $work -Recurse -Force }
