# SPDX-License-Identifier: GPL-3.0-only
# Installs Squawk for the current Windows user (no admin needed). Windows counterpart of
# install.sh (Linux); both follow the same steps.
#   %LOCALAPPDATA%\Squawk\{app,venv}       program files and virtualenv
#   %LOCALAPPDATA%\Squawk\squawk.cmd       console launcher (shows log output)
#   Start menu\Programs\Squawk.lnk         menu entry (pythonw: no console window)
# Usage: powershell -ExecutionPolicy Bypass -File install.ps1             install or update
#        powershell -ExecutionPolicy Bypass -File install.ps1 -Uninstall
param([switch]$Uninstall)
$ErrorActionPreference = "Stop"

$Src     = $PSScriptRoot
$Prefix  = Join-Path $env:LOCALAPPDATA "Squawk"
$Shortcut = Join-Path ([Environment]::GetFolderPath("Programs")) "Squawk.lnk"
# Qt keeps the web engine profile in %APPDATA%\Squawk\Squawk and the tile cache in
# %LOCALAPPDATA%\Squawk\Squawk; the settings file is %APPDATA%\Squawk\Squawk.ini.
$WebProfile = Join-Path ([Environment]::GetFolderPath("ApplicationData")) "Squawk\Squawk"

if ($Uninstall) {
    # program, launchers, menu entry, plus the web engine profile and tile cache
    foreach ($p in @($Prefix, $Shortcut, $WebProfile)) {
        if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Recurse -Force }
    }
    Write-Host "Squawk removed. Settings remain in $env:APPDATA\Squawk\Squawk.ini."
    exit 0
}

# Python 3.10+: prefer the py launcher, else python on PATH.
$Py = $null
foreach ($cand in @(@("py", "-3"), @("python"))) {
    if (Get-Command $cand[0] -ErrorAction SilentlyContinue) {
        & $cand[0] $cand[1..9] -c "import sys; sys.exit(sys.version_info < (3, 10))" 2>$null
        if ($LASTEXITCODE -eq 0) { $Py = $cand; break }
    }
}
if (-not $Py) {
    Write-Error "Python 3.10+ is required (https://www.python.org/downloads/windows/)."
}
function Invoke-Py { & $Py[0] $Py[1..9] @args; if ($LASTEXITCODE) { throw "python failed" } }

Write-Host "==> Copying program files to $Prefix\app"
$App = Join-Path $Prefix "app"
New-Item -ItemType Directory -Force -Path $Prefix | Out-Null
if (Test-Path -LiteralPath $App) { Remove-Item -LiteralPath $App -Recurse -Force }
New-Item -ItemType Directory -Force -Path (Join-Path $App "tests") | Out-Null
foreach ($d in @("squawk", "web", "packaging", "LICENSE")) {
    Copy-Item -LiteralPath (Join-Path $Src $d) -Destination $App -Recurse
}
Copy-Item -LiteralPath (Join-Path $Src "tests\fixtures") -Destination (Join-Path $App "tests") -Recurse  # used by --mock
Get-ChildItem -LiteralPath $App -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force

# No system Qt packages to reuse on Windows (unlike install.sh on Linux): PySide6 incl.
# QtWebEngine comes from PyPI (about 600 MB). Wheels only, no build scripts run.
Write-Host "==> Creating the virtualenv and installing PySide6 from PyPI (large download)"
$Venv = Join-Path $Prefix "venv"
if (Test-Path -LiteralPath $Venv) { Remove-Item -LiteralPath $Venv -Recurse -Force }
Invoke-Py -m venv $Venv
$VPy = Join-Path $Venv "Scripts\python.exe"
& $VPy -m pip install --quiet --upgrade pip; if ($LASTEXITCODE) { throw "pip failed" }
& $VPy -m pip install --quiet --only-binary=:all: -r (Join-Path $Src "requirements.txt")
if ($LASTEXITCODE) { throw "pip install failed" }

Write-Host "==> Writing launcher $Prefix\squawk.cmd"
@"
@echo off
rem If the map stays blank on your GPU: set QTWEBENGINE_CHROMIUM_FLAGS=--disable-gpu
cd /d "$App" && "$VPy" -m squawk %*
"@ | Set-Content -LiteralPath (Join-Path $Prefix "squawk.cmd") -Encoding ASCII

Write-Host "==> Creating Start menu entry"
$ws = New-Object -ComObject WScript.Shell
$lnk = $ws.CreateShortcut($Shortcut)
$lnk.TargetPath = Join-Path $Venv "Scripts\pythonw.exe"
$lnk.Arguments = "-m squawk"
$lnk.WorkingDirectory = $App
$lnk.IconLocation = Join-Path $App "packaging\squawk.ico"
$lnk.Description = "Live ADS-B flight tracker"
$lnk.Save()

Write-Host "Done. Start Squawk from the Start menu, or run: $Prefix\squawk.cmd"
