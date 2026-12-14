[CmdletBinding()]
param(
    [string]$Directory,
    [switch]$LogConnection,
    [ValidateRange(1, 86400)][int]$Interval = 10
)

$ErrorActionPreference = 'Stop'
$localRoot = Join-Path $env:LOCALAPPDATA 'AroundFortyAnalytics'
if (-not $Directory) {
    $oneDriveRoots = @($env:OneDrive, $env:OneDriveConsumer, $env:OneDriveCommercial) |
        Where-Object { $_ -and (Test-Path -LiteralPath $_ -PathType Container) } |
        Select-Object -Unique
    $existing = @($oneDriveRoots | ForEach-Object { Join-Path $_ 'AroundFortyAnalytics' } |
        Where-Object { Test-Path -LiteralPath (Join-Path $_ 'captures') -PathType Container })
    if ($existing.Count -eq 1) {
        $Directory = $existing[0]
    } elseif ($existing.Count -gt 1 -or -not $oneDriveRoots) {
        throw 'Specify the shared OneDrive folder with -Directory.'
    } else {
        $Directory = Join-Path @($oneDriveRoots)[0] 'AroundFortyAnalytics'
    }
}
$Directory = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Directory)
if (-not (Test-Path -LiteralPath (Split-Path -Parent $Directory) -PathType Container)) {
    throw "The parent directory does not exist: $Directory"
}

$launcher = (Get-Command py.exe -ErrorAction Stop).Source
$python = & $launcher -3 -c 'import sys; assert sys.version_info >= (3, 10); print(sys.executable)'
if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'Install Python 3.10 or later for Windows.'
}

$runtime = Join-Path $localRoot 'recorder'
New-Item -ItemType Directory -Path $runtime -Force | Out-Null
foreach ($name in @('read_poc.py', 'record_recent.py', 'usb_statistics.py', 'keyboard_profile.py', 'aroundforty_profile.py', 'windows_usb.py')) {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot $name) -Destination $runtime -Force
}

$startup = [Environment]::GetFolderPath('Startup')
$shortcutPath = Join-Path $startup 'AroundForty Analytics.lnk'
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = $python
$recorder = Join-Path $runtime 'record_recent.py'
$shortcut.Arguments = ('-B "{0}" capture --interval {1} --directory "{2}"' -f $recorder, $Interval, $Directory.TrimEnd('\'))
if ($LogConnection) {
    $shortcut.Arguments += (' --connection-log "{0}"' -f (Join-Path $localRoot 'connection.jsonl'))
}
$shortcut.WorkingDirectory = $runtime
$shortcut.WindowStyle = 1
$shortcut.Description = 'Record AroundForty RB USB and Bluetooth LE statistics to OneDrive when signing in'
$shortcut.Save()

$installed = $shell.CreateShortcut($shortcutPath)
if ($installed.TargetPath -ne $python -or $installed.Arguments -ne $shortcut.Arguments) {
    throw 'The Startup shortcut could not be verified.'
}
Write-Output "Startup: $shortcutPath"
Write-Output "Recording: AroundFortyRB USB and Bluetooth LE statistics every $Interval seconds"
Write-Output "OneDrive: $Directory"
