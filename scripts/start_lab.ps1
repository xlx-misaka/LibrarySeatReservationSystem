param([string]$Project = (Split-Path $PSScriptRoot), [string]$BoardIP = "192.168.137.209")
$ErrorActionPreference = "Stop"
$lab = Join-Path $env:LOCALAPPDATA "LibrarySeatLab"
$py = Join-Path $lab "venv\Scripts\python.exe"
$env:COAP_URL = "coap://${BoardIP}:5683"
$env:SEAT_DB = Join-Path $lab "live.sqlite"
$env:MQTT_HOST = "127.0.0.1"
$env:MQTT_PORT = "1883"
$env:WEB_HOST = "0.0.0.0"
$env:WEB_PORT = "5000"
$env:PYTHONUTF8 = "1"
$env:PYTHONUNBUFFERED = "1"
if (!(Test-Path $py)) { throw "Install Windows environment first" }
if (!(Get-NetIPAddress -IPAddress 192.168.137.1 -ErrorAction SilentlyContinue)) { throw "Hotspot not ready" }
foreach ($name in @("broker","server")) {
    $port = if ($name -eq "broker") {1883} else {5000}
    if (Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue) {
        Write-Output "Port $port already in use, skipping $name"
        continue
    }
    $cmd = if ($name -eq "broker") {
        '"{0}\scripts\lan_broker.py" 192.168.137.1' -f $Project
    } else {
        '"{0}\server\app.py"' -f $Project
    }
    $proc = Start-Process $py -ArgumentList $cmd -WorkingDirectory $lab -PassThru -WindowStyle Hidden -RedirectStandardOutput "$lab\$name.out" -RedirectStandardError "$lab\$name.err"
    $proc.Id | Set-Content "$lab\$name.pid"
    Start-Sleep -Seconds 2
    if ($proc.HasExited) { Get-Content "$lab\$name.err" -Tail 15; throw "$name failed" }
    Write-Output "$name pid $($proc.Id)"
}
