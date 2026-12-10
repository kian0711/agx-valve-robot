$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$python = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python313\python.exe'
& $python -m nuitka --mode=onefile --zig --enable-plugin=tk-inter --windows-console-mode=disable --include-data-dir=static=static --output-dir=build --output-filename=HanRuiShan-Fleet-Demo.exe --company-name=HanRuiShan --product-name=HanRuiShan-Fleet --file-version=0.3.0 --product-version=0.3.0 --assume-yes-for-downloads desktop.py
if ($LASTEXITCODE -ne 0) { throw 'EXE compilation failed.' }
