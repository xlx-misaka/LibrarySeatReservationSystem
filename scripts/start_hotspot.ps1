param([string]$KeyFile = (Join-Path $PSScriptRoot "..\data\hardware\hotspot.key"))
# Windows 11 24H2+，仅本次会话使用，不覆盖系统保存的热点配置。
$ErrorActionPreference = "Stop"
$ni = [Windows.Networking.Connectivity.NetworkInformation,Windows.Networking.Connectivity,ContentType=WindowsRuntime]
$tm = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager,Windows.Networking.NetworkOperators,ContentType=WindowsRuntime]
$profile = $ni::GetInternetConnectionProfile()
if (!$profile) { throw "No upstream network" }
$manager = $tm::CreateFromConnectionProfile($profile)
if ($manager.TetheringOperationalState -ne "Off") { throw "Hotspot is already active" }
$config = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringSessionAccessPointConfiguration,Windows.Networking.NetworkOperators,ContentType=WindowsRuntime]::new()
$config.Ssid = "LibrarySeatLab"
$config.Passphrase = (Get-Content -Raw -LiteralPath $keyFile).Trim()
$config.Band = "TwoPointFourGigahertz"
$config.AuthenticationKind = "Wpa2"
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$op = $manager.StartTetheringAsync($config)
$type = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringOperationResult,Windows.Networking.NetworkOperators,ContentType=WindowsRuntime]
$method = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq "AsTask" -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and $_.GetGenericArguments().Count -eq 1
} | Select-Object -First 1
$task = $method.MakeGenericMethod($type).Invoke($null,@($op))
if (!$task.Wait(30000)) { throw "Hotspot timeout" }
$task.Result | Select-Object Status,AdditionalErrorMessage
$manager.TetheringOperationalState
