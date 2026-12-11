# Launch the Hugo dual-localhost server (Stomach Tablet :8000 + Admin Monitor :8001)
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$Python = Join-Path (Split-Path -Parent $RepoRoot) ".venv-chatterbox\Scripts\python.exe"
if (-not (Test-Path $Python)) {
    $Python = "python"
}
Set-Location $RepoRoot
& $Python -m hugo.server.dual_host
 4                                                                                                 khjdfhjfjgkjkjjks