param([ValidateSet("start","stop","status")][string]$Action="status")
$ErrorActionPreference="Stop"
$project=(Get-Content -Raw -LiteralPath "$PSScriptRoot\project.txt").Trim()
$ni=[Windows.Networking.Connectivity.NetworkInformation,Windows.Networking.Connectivity,ContentType=WindowsRuntime]
$tm=[Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager,Windows.Networking.NetworkOperators,ContentType=WindowsRuntime]
if($Action -eq "stop"){
    foreach($name in @("server","broker")){
        $pidFile="$PSScriptRoot\$name.pid"
        if(!(Test-Path $pidFile)){continue}
        $target=[int](Get-Content $pidFile)
        $proc=Get-CimInstance Win32_Process -Filter "ProcessId=$target"
        $file=if($name -eq "server"){"server\app.py"}else{"scripts\lan_broker.py"}
        if($proc -and $proc.CommandLine.Contains("$project\$file") -and $proc.ExecutablePath -eq "$PSScriptRoot\venv\Scripts\python.exe"){
            $children=Get-CimInstance Win32_Process -Filter "ParentProcessId=$target"
            foreach($child in $children){
                if($child.CommandLine.Contains("$project\$file")){ Stop-Process -Id $child.ProcessId }
            }
            Stop-Process -Id $target -ErrorAction SilentlyContinue
        }
    }
    Write-Output "Check ports below. Turn off Mobile hotspot in Windows when finished."
    Get-NetTCPConnection -LocalPort 1883,5000 -State Listen -ErrorAction SilentlyContinue
    return
}
$manager=$tm::CreateFromConnectionProfile($ni::GetInternetConnectionProfile())
if($Action -eq "start"){
    if($manager.TetheringOperationalState -eq "Off"){
        & "$PSScriptRoot\start_hotspot.ps1" -KeyFile "$project\data\hardware\hotspot.key"
    }
    $boardIP=$null
    for($i=0;$i -lt 45 -and !$boardIP;$i++){
        $board=$manager.GetTetheringClients() | Where-Object {$_.MacAddress -eq "1c:29:04:63:b1:f0"}
        $boardIP=$board.HostNames | ForEach-Object {$_.DisplayName} | Where-Object {$_ -like "192.168.137.*"} | Select-Object -First 1
        if(!$boardIP){Start-Sleep -Seconds 1}
    }
    if(!$boardIP){ throw "B board not connected. Check power and LibrarySeatLab hotspot." }
    Write-Output "B IP $boardIP"
    & "$PSScriptRoot\start_lab.ps1" -Project $project -BoardIP $boardIP
}
$manager.TetheringOperationalState
Get-NetTCPConnection -LocalPort 1883,5000 -ErrorAction SilentlyContinue | Select-Object LocalAddress,LocalPort,RemoteAddress,State | Format-Table
$s=Invoke-RestMethod http://127.0.0.1:5000/api/status -TimeoutSec 4
$s | Select-Object state,online,fresh,desired,actual,a,b | Format-List
Write-Output "Mobile URL (Hotspot): http://192.168.137.1:5000/"
if($Action -eq "start"){Start-Process "http://127.0.0.1:5000/"}
