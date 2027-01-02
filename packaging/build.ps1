# Build dist\NHL 24 Icehouse.exe (one file, no console).
#   powershell -ExecutionPolicy Bypass -File packaging\build.ps1 [-Dist folder]
param([string]$Dist = 'dist')
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$py = Join-Path $root '.venv\Scripts\python.exe'
$exe = Join-Path $root "$Dist\NHL 24 Icehouse.exe"
if (Get-Process -Name 'NHL 24 Icehouse' -ErrorAction SilentlyContinue | Where-Object Path -eq $exe) { throw "Close $exe first." }
if (-not (Test-Path $py)) { python -m venv .venv }
& $py -m pip install --quiet --disable-pip-version-check "pywebview==6.2.1" pyinstaller pillow pytest
if ($LASTEXITCODE -ne 0) { throw "could not install the build tools" }
& $py -m pytest -q
if ($LASTEXITCODE -ne 0) { throw "tests failed" }
New-Item -ItemType Directory -Force build | Out-Null
$web = Join-Path $root 'icehouse\web'
# ICEHOUSE's roster tools go in as one zip; the launcher unpacks it on first use (icehouse/roster.py)
$helper = Join-Path $root 'helper\out'
if (-not (Test-Path (Join-Path $helper 'icehouse-engine.exe'))) { throw 'Run packaging\build_helper.ps1 first.' }
if (Get-ChildItem $helper -Recurse -Filter 'oo2core*') { throw 'Oodle is in helper\out. It must never be packed.' }
& $py packaging\zip_helper.py $helper build\helper.zip
if ($LASTEXITCODE -ne 0) { throw "could not pack the helper" }
# Our build of the engine goes in too, so the first set-up needs no download
$engine = @(Get-Item (Join-Path $root 'engine-build\NHL24-PC-v*-icehouse.zip') -ErrorAction SilentlyContinue)
if ($engine.Count -ne 1) { throw 'Run packaging\build_engine.ps1 first (one engine zip in engine-build).' }
# What online play needs besides the engine (packaging\zip_online.py), when it is there
$online = Join-Path $root 'build\icehouse-online.zip'
$more = if (Test-Path $online) { @('--add-data', "$online;.") } else { @() }
# The address of the server that has the mod packages (icehouse/feed.py), when it is there: one line of text
$mods = Join-Path $root 'build\mods-server.txt'
if (Test-Path $mods) { $more += @('--add-data', "$mods;.") }
# The switches for Ones Now and World of CHEL (icehouse/chel.py), when they are there
$chel = Join-Path $root 'build\chel-patches.xml'
if (Test-Path $chel) { $more += @('--add-data', "$chel;.") }
& $py -m PyInstaller @more --noconfirm --clean --onefile --noconsole --name 'NHL 24 Icehouse' --icon "$root\packaging\icon.ico" --add-data "$web;icehouse\web" --add-data "$root\icehouse\editions;icehouse\editions" `
    --add-data "$root\build\helper.zip;." --add-data "$root\build\helper.zip.sha256;." --add-data "$($engine[0].FullName);." --add-data "$root\THIRD-PARTY.txt;." --version-file "$root\build\version.txt" `
    --paths $root --distpath $Dist --workpath (Join-Path $env:TEMP 'icehouse-pyinstaller') --specpath build --log-level WARN packaging\icehouse_main.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }
Get-FileHash $exe | Format-List Hash, Path             # the release is this one file (packaging\release.py)
