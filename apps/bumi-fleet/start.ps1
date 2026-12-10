param([switch]$Server, [int]$Port = 8765)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$bundledPython = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python313\python.exe'
$launchArguments = @('desktop.py')
if ($Server) {
    $customerData = Join-Path $env:LOCALAPPDATA 'HanRuiShan\FleetControl'
    $launchArguments = @('server.py', '--port', "$Port", '--data-dir', $customerData)
    Write-Host "HanRuiShan authenticated preview: http://127.0.0.1:$Port"
} else {
    Write-Host 'Opening HanRuiShan desktop launcher (simulation).'
}
if (Test-Path -LiteralPath $bundledPython) {
    & $bundledPython @launchArguments
} elseif (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3 @launchArguments
} else {
    & python @launchArguments
}
