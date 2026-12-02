$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = "C:\Users\huahuo\AppData\Local\Programs\Python\Python310\python.exe"
$port = 4182

$listener = Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue
if (-not $listener) {
    $env:HANABI_GH_TOKEN = (& gh auth token).Trim()
    Start-Process -FilePath $python `
        -ArgumentList @((Join-Path $root "share_server.py")) `
        -WorkingDirectory $root `
        -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $root "share-server-out.log") `
        -RedirectStandardError (Join-Path $root "share-server-err.log")
    Remove-Item Env:HANABI_GH_TOKEN
    Start-Sleep -Seconds 2
}

Start-Process "http://127.0.0.1:4182/developer.html?mode=developer&v=local-fast-model"
