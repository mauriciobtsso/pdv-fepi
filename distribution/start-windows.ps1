$ErrorActionPreference='Stop'
Set-Location (Join-Path $PSScriptRoot '..')
function Check {if($LASTEXITCODE -ne 0){throw "Falha: $LASTEXITCODE"}}
Push-Location frontend
npm.cmd install; Check
npm.cmd run build; Check
Pop-Location
Set-Location backend
if (!(Test-Path '.venv\Scripts\python.exe')) {py -3 -m venv .venv; Check}
$python=(Resolve-Path '.venv\Scripts\python.exe').Path
& $python -m pip install -r requirements.txt; Check
$env:PDV_REQUIRE_DEVICE_ID='1'; $env:PDV_MODE='contingencia'; $env:PDV_INITIAL_CATALOG='1'
$env:PDV_DB=Join-Path $env:LOCALAPPDATA 'PDV FEPI\pdv-marketup.sqlite3'
New-Item -ItemType Directory -Force (Split-Path $env:PDV_DB) | Out-Null
& $python -c 'import os,sqlite3; from pathlib import Path; p=Path(os.environ["PDV_DB"]); assert p.exists(); c=sqlite3.connect(p); assert c.execute("select 1 from users limit 1").fetchone()' 2>$null
if ($LASTEXITCODE -ne 0) {
    $pw=Read-Host 'Crie uma senha de 6 a 12 caracteres (maiúscula, número e símbolo)' -AsSecureString
    $env:PDV_ADMIN_PASSWORD=[System.Net.NetworkCredential]::new('', $pw).Password
    & $python -c 'import os; from pdv.passwords import validate_password; validate_password(os.environ["PDV_ADMIN_PASSWORD"])'; Check
}
Write-Host 'Acervo local MarketUP — homologação. Acesse http://127.0.0.1:8000/ após Application startup complete.'
& $python -m uvicorn pdv.main:app --host 127.0.0.1 --port 8000
