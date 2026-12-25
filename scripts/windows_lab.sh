#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
case "${1:-status}" in
  start|stop|status) ;;
  *) echo 'Usage: bash scripts/windows_lab.sh [start|stop|status]'; exit 2;;
esac
powershell.exe -NoProfile -NonInteractive -Command '
$ErrorActionPreference="Stop"
$lab=Join-Path $env:LOCALAPPDATA "LibrarySeatLab"
New-Item -ItemType Directory -Force $lab | Out-Null
Copy-Item .\scripts\start_hotspot.ps1,.\scripts\start_lab.ps1,.\scripts\windows_lab.ps1 $lab
(Get-Location).ProviderPath | Set-Content "$lab\project.txt" -Encoding UTF8
& "$lab\windows_lab.ps1" -Action '"${1:-status}" < /dev/null
