param([switch]$CheckOnly)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$python = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python313\python.exe'
$version = & $python -c "from product import PRODUCT_VERSION; print(PRODUCT_VERSION.split('-')[0])"
if ($LASTEXITCODE -ne 0 -or $version -notmatch '^\d+\.\d+\.\d+$') { throw 'Invalid product version.' }
Write-Host "Build metadata: HanRuiShan Fleet $version"
if ($CheckOnly) { return }
& $python -m nuitka --mode=onefile --zig --enable-plugin=tk-inter --windows-console-mode=disable --include-data-dir=static=static --output-dir=build --output-filename=HanRuiShan-Fleet-Demo.exe --company-name=HanRuiShan --product-name=HanRuiShan-Fleet "--file-version=$version" "--product-version=$version" --assume-yes-for-downloads desktop.py
if ($LASTEXITCODE -ne 0) { throw 'EXE compilation failed.' }
