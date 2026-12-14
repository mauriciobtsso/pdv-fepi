#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
command -v npm >/dev/null || { echo 'Instale Node.js LTS antes de iniciar.'; exit 1; }
command -v python3 >/dev/null || { echo 'Instale Python 3.11 ou superior.'; exit 1; }
(cd frontend && npm install && npm run build)
cd backend
[ -d .venv ] || python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
export PDV_MODE=contingencia PDV_INITIAL_CATALOG=1 PDV_REQUIRE_DEVICE_ID=1
export PDV_DB="$HOME/Library/Application Support/PDV FEPI/pdv-marketup.sqlite3"
mkdir -p "$(dirname "$PDV_DB")"
if ! python -c 'import os,sqlite3; from pathlib import Path; p=Path(os.environ["PDV_DB"]); assert p.exists(); c=sqlite3.connect(p); assert c.execute("select 1 from users limit 1").fetchone()' 2>/dev/null; then
  read -r -s -p 'Crie uma senha de 6 a 12 caracteres (maiúscula, número e símbolo): ' PDV_ADMIN_PASSWORD; echo
  export PDV_ADMIN_PASSWORD
  python -c 'import os; from pdv.passwords import validate_password; validate_password(os.environ["PDV_ADMIN_PASSWORD"])'
fi
printf '\nAcervo local MarketUP — homologação. Acesse http://127.0.0.1:8000/ após Application startup complete.\n'
exec python -m uvicorn pdv.main:app --host 127.0.0.1 --port 8000
