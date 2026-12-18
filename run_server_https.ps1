# Launch Hugo Central Brain over HTTPS on port 8000 for physical Wi-Fi /tablet mic & camera
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$Python = Join-Path (Split-Path -Parent $RepoRoot) ".venv-chatterbox\Scripts\python.exe"
if (-not (Test-Path $Python)) {
    $Python = "python"
}
Set-Location $RepoRoot

if (-not (Test-Path "data\cert.pem") -or -not (Test-Path "data\key.pem")) {
    & $Python scripts\gen_dev_cert.py
}

if (-not $env:HUGO_MOCK_SERIAL) { $env:HUGO_MOCK_SERIAL = "false" }
& $Python -m uvicorn hugo.server.app:create_app --factory --host 0.0.0.0 --port 8000 --ssl-keyfile data\key.pem --ssl-certfile data\cert.pem
# Start Hugo Central Brain over HTTPS so a Wi-Fi tablet gets full Camera & Mic access
$ErrorActionPreference = "Stop"
if (!(Test-Path "certs\cert.pem") -or !(Test-Path "certs\key.pem")) {
    ..\.venv-chatterbox\Scripts\python.exe scripts\gen_cert.py
}
..\.venv-chatterbox\Scripts\python.exe -m uvicorn hugo.server.app:create_app --factory --host 0.0.0.0 --port 8000 --ssl-keyfile certs\key.pem --ssl-certfile certs\cert.pem

