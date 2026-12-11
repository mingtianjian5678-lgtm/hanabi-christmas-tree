$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = "C:\Users\huahuo\AppData\Local\Programs\Python\Python310\python.exe"
$port = 4182

$credentialInput = "protocol=https`nhost=github.com`n`n"
$credentialLines = $credentialInput | & git credential fill 2>$null
$passwordLine = $credentialLines |
    Where-Object { $_ -like "password=*" } |
    Select-Object -First 1
if (-not $passwordLine) {
    throw "GitHub credential is unavailable. Please sign in to GitHub in Git Credential Manager."
}

$listeners = Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue
foreach ($listener in $listeners) {
    $process = Get-CimInstance Win32_Process -Filter "ProcessId=$($listener.OwningProcess)" -ErrorAction SilentlyContinue
    if ($process -and $process.CommandLine -match "share_server\.py") {
        Stop-Process -Id $listener.OwningProcess -Force
    }
}

if (-not (Test-Path $python)) {
    throw "Python 3.10 was not found at $python"
}

$env:HANABI_GH_TOKEN = $passwordLine.Substring("password=".Length)
try {
    Start-Process -FilePath $python `
        -ArgumentList @((Join-Path $root "share_server.py")) `
        -WorkingDirectory $root `
        -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $root "share-server-out.log") `
        -RedirectStandardError (Join-Path $root "share-server-err.log")
} finally {
    Remove-Item Env:HANABI_GH_TOKEN -ErrorAction SilentlyContinue
}

$ready = $false
for ($attempt = 0; $attempt -lt 20; $attempt++) {
    Start-Sleep -Milliseconds 250
    try {
        $response = Invoke-WebRequest -Uri "http://127.0.0.1:$port/developer.html" -UseBasicParsing -TimeoutSec 2
        if ($response.StatusCode -eq 200) {
            $ready = $true
            break
        }
    } catch {}
}
if (-not $ready) {
    throw "The local Hanabi server did not start. See share-server-err.log for details."
}

Start-Process "http://127.0.0.1:$port/developer.html?mode=developer&v=github-short-share-20261212"
