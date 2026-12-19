# Builds Xclude on your own Windows PC.
# Run from the project folder in PowerShell:
#   powershell -ExecutionPolicy Bypass -File windows\build.ps1
# Needs Python 3.11 or 3.12 (python.org) and, for the installer, Inno Setup 6
# (https://jrsoftware.org/isdl.php). Without Inno Setup you still get dist\Xclude\Xclude.exe.
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

if (-not (Test-Path .venv-build)) { py -3.12 -m venv .venv-build; if ($LASTEXITCODE) { python -m venv .venv-build } }
$py = ".venv-build\Scripts\python.exe"

& $py -m pip install --upgrade pip
& $py -m pip install -r windows\requirements-build.txt
if ($LASTEXITCODE) { throw "pip install failed" }

& $py windows\make_brand_assets.py
& $py windows\fetch_models.py
if ($LASTEXITCODE) { throw "model download failed" }

& $py -m PyInstaller windows\Xclude.spec --noconfirm --clean
if ($LASTEXITCODE) { throw "PyInstaller failed" }

Write-Host "Checking the packaged app (takes up to a minute)..."
$p = Start-Process dist\Xclude\Xclude.exe -ArgumentList "--self-test" -Wait -PassThru
Get-Content "$env:LOCALAPPDATA\Xclude\xclude.log" -Tail 8
if ($p.ExitCode -ne 0) { throw "Self-test failed, see the log above" }

$iscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
if (Test-Path $iscc) {
  & $iscc windows\installer.iss
  Write-Host "`nInstaller: windows\Output\" -ForegroundColor Green
} else {
  Write-Host "`nInno Setup not found, skipped the installer. App folder: dist\Xclude\" -ForegroundColor Yellow
}
