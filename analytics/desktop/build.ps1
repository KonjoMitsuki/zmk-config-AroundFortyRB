# Build in an isolated directory on a local Windows volume, including for WSL checkouts.
[CmdletBinding()]
param([switch]$PrepareOnly)
$ErrorActionPreference = 'Stop'
$work = Join-Path $env:TEMP 'AroundFortyRB-Desktop-Build'
$python = Join-Path $work 'venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    py -3 -m venv (Join-Path $work 'venv')
    if ($LASTEXITCODE) { throw 'Cannot create build environment.' }
}
& $python -m pip install -q --only-binary=:all: --disable-pip-version-check -r (Join-Path $PSScriptRoot 'requirements.txt')
if ($LASTEXITCODE) { throw 'Cannot install build dependencies.' }
if ($PrepareOnly) { return }
$root = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot "..\.."))
$destination = Join-Path $root 'build'
New-Item -ItemType Directory -Force -Path $destination | Out-Null
Push-Location $work
try {
    & $python -B (Join-Path $PSScriptRoot 'main.py') --self-test (Join-Path $destination 'desktop-preview')
    if ($LASTEXITCODE) { throw 'Desktop UI test failed.' }
    & $python -B -m PyInstaller --noconfirm --onefile --windowed --name Keyscope --icon (Join-Path $destination "desktop-preview/keyscope.ico") --log-level WARN --paths (Join-Path $root 'analytics/tools') (Join-Path $PSScriptRoot 'main.py')
    if ($LASTEXITCODE) { throw 'Desktop build failed.' }
    $result = Start-Process -Wait -PassThru -FilePath (Join-Path $work 'dist/Keyscope.exe') -ArgumentList '--self-test packaged-test'
    if ($result.ExitCode) {
        if (Test-Path 'self-test-error.txt') { Get-Content 'self-test-error.txt' }
        throw 'Executable self-test failed.'
    }
    Copy-Item -LiteralPath (Join-Path $work 'dist/Keyscope.exe') -Destination $destination -Force
} finally {
    Pop-Location
}
