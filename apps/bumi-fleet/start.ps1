param([int]$Port = 8765)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$bundledPython = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python313\python.exe'
Write-Host "Bumi Fleet - SIMULATION http://127.0.0.1:$Port"
if (Test-Path -LiteralPath $bundledPython) {
    & $bundledPython server.py --port $Port
} elseif (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3 server.py --port $Port
} else {
    & python server.py --port $Port
}
