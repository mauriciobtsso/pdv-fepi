$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
function Check { if ($LASTEXITCODE -ne 0) { throw "Falha de compilação: $LASTEXITCODE" } }
Push-Location frontend
npm.cmd ci; Check
node --test; Check
npm.cmd run build; Check
Pop-Location
if (Get-Command python -ErrorAction SilentlyContinue) { python -m venv .buildenv; Check } else { py -3 -m venv .buildenv; Check }
$python = (Resolve-Path '.buildenv\Scripts\python.exe').Path
& $python -m pip install -r backend/requirements.txt 'pyinstaller>=6,<7'; Check
Push-Location backend
$env:PDV_CONNECTIVITY_DISABLED = "1"
& $python -m pytest -q; Check
Remove-Item Env:PDV_CONNECTIVITY_DISABLED -ErrorAction SilentlyContinue
Pop-Location
& $python -m PyInstaller --noconfirm --clean --windowed --onefile --name PDV_FEPI --paths backend --add-data 'frontend/dist;frontend/dist' --add-data 'backend/pdv/data;pdv/data' --collect-data tzdata --collect-submodules uvicorn --collect-submodules openpyxl --collect-all reportlab distribution/desktop.py; Check
New-Item -ItemType Directory -Force release | Out-Null
Copy-Item dist/PDV_FEPI.exe release/PDV_FEPI_0.15.0.exe

$exe = (Resolve-Path 'release/PDV_FEPI_0.15.0.exe').Path
$smoke = Join-Path (Resolve-Path 'release').Path 'smoke-windows.json'
Remove-Item $smoke -ErrorAction SilentlyContinue
$process = Start-Process -FilePath $exe -ArgumentList @('--self-test', ('"' + $smoke + '"')) -PassThru -Wait
if ($process.ExitCode -ne 0 -or !(Test-Path $smoke)) { throw 'Falha no teste do executável empacotado' }
if (!(Get-Content $smoke -Raw | ConvertFrom-Json).ok) { throw 'Teste de inicialização do executável falhou' }

Get-FileHash $exe -Algorithm SHA256 | ForEach-Object { $_.Hash.ToLower() + "  PDV_FEPI_0.15.0.exe" } | Set-Content -Encoding ascii release/SHA256-windows.txt
