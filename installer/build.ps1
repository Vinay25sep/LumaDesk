# Builds dist\LumaDesk-Setup-<version>.exe. Needs Python 3.12+ and Inno Setup 6 (winget install JRSoftware.InnoSetup).
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot; Set-Location $root
function Invoke-Step($exe) { & $exe @args; if ($LASTEXITCODE) { throw "$exe failed with code $LASTEXITCODE" } }

$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw 'Inno Setup 6 was not found.' }
$py = "$root\.venv-build\Scripts\python.exe"
if (-not (Test-Path $py)) { Invoke-Step python -m venv .venv-build }
Invoke-Step $py -m pip install -q --disable-pip-version-check -r requirements.txt 'pyinstaller>=6.22'
Invoke-Step $py -m unittest discover -s tests
Invoke-Step $py installer\prepare.py
Invoke-Step $py -m PyInstaller --noconfirm --clean --log-level WARN --distpath dist --workpath build\work installer\LumaDesk.spec
$version = [regex]::Match([IO.File]::ReadAllText("$root\lumadesk\__init__.py"), '__version__ = "([\d.]+)"').Groups[1].Value
Invoke-Step $iscc /Qp "/DVersion=$version" installer\LumaDesk.iss
Get-Item "dist\LumaDesk-Setup-$version.exe" | ForEach-Object { "{0}  {1:N1} MB" -f $_.FullName, ($_.Length / 1MB) }
