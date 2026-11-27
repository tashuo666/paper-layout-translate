param([switch]$Warmup)
$ErrorActionPreference = 'Stop'
$skillRoot = Split-Path -Parent $PSScriptRoot
$venvPath = Join-Path $skillRoot '.venv'
$pythonPath = Join-Path $venvPath 'Scripts\python.exe'
$uv = Get-Command uv -ErrorAction SilentlyContinue
if (-not $uv) { throw 'Install uv from https://docs.astral.sh/uv/getting-started/installation/ first.' }
if (-not (Test-Path $pythonPath)) {
    & $uv.Source venv --python 3.12 --managed-python $venvPath
    if ($LASTEXITCODE -ne 0) { throw 'Unable to create the managed Python 3.12 environment.' }
}
& $uv.Source pip install --python $pythonPath -r (Join-Path $skillRoot 'requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
& $pythonPath (Join-Path $PSScriptRoot 'paper_translate.py') doctor
if ($LASTEXITCODE -ne 0) { throw 'Engine check failed.' }
if ($Warmup) {
    & $pythonPath -m babeldoc.main --warmup
    if ($LASTEXITCODE -ne 0) { throw 'Asset warmup failed; no translation was performed.' }
}
