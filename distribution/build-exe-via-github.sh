#!/bin/bash
# Run from macOS/Linux. Creates a NEW PRIVATE repo after explicit confirmation.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$PWD"
VERSION=0.15.0
command -v gh >/dev/null || { echo 'Instale o GitHub CLI: brew install gh'; exit 1; }
command -v git >/dev/null || { echo 'Instale git.'; exit 1; }
command -v python3 >/dev/null || { echo 'Instale Python 3.'; exit 1; }
gh auth status --hostname github.com >/dev/null 2>&1 || { echo 'Autentique primeiro: gh auth login --hostname github.com --web'; exit 1; }
echo 'A compilação enviará uma cópia do código e do catálogo institucional para um NOVO repositório PRIVADO no seu GitHub.'
echo 'Não serão enviados o banco instalado, chaves, senhas, relatórios de produção ou arquivos do Drive. O GitHub Actions usa sua franquia de minutos.'
read -r -p 'Digite FEPI para autorizar a criação do repositório privado e a compilação: ' confirm
[[ "$confirm" == FEPI ]] || { echo 'Cancelado.'; exit 1; }
stage=$(mktemp -d); trap 'rm -rf "$stage"' EXIT
python3 - "$ROOT" "$stage" <<'PY'
from pathlib import Path
from shutil import copytree,copy2,ignore_patterns
import sys
src,dst=map(Path,sys.argv[1:])
ignore=ignore_patterns('__pycache__','.pytest_cache','.venv','.buildenv','node_modules','dist','build','release','.env','*.sqlite3*','*.auth.json','*.local.json','*.pem','*.key','*.fernet')
for sub in ['backend/pdv','backend/tests','frontend/src','frontend/public','frontend/tests','distribution','.github/workflows']:
    copytree(src/sub,dst/sub,ignore=ignore)
for file in ['backend/requirements.txt','frontend/index.html','frontend/package.json','frontend/vite.config.js','.gitignore']:
    (dst/file).parent.mkdir(parents=True,exist_ok=True);copy2(src/file,dst/file)
if (src/'frontend/package-lock.json').is_file():copy2(src/'frontend/package-lock.json',dst/'frontend/package-lock.json')
# Required by packaged-app validation; prevent accidental staging of build outputs.
for p in dst.rglob('*'):
    if p.is_file() and ('.sqlite' in p.name.lower() or p.suffix.lower() in {'.pem','.key','.fernet'}):raise SystemExit('Arquivo sensível excluído: '+p.name)
PY
repo="PDV-FEPI-build-${VERSION//./-}-$(date +%Y%m%d-%H%M%S)"
cd "$stage"
git init -b main
git add -A
git -c user.name='FEPI Build' -c user.email='build@users.noreply.github.com' commit -m "PDV FEPI ${VERSION} — build privado"
# No tokens are requested or printed. gh configures the authenticated Git transport.
gh auth setup-git
gh repo create "$repo" --private --source . --remote origin --push
fullrepo=$(gh repo view --json nameWithOwner --jq .nameWithOwner)
[[ $(gh repo view "$fullrepo" --json isPrivate --jq .isPrivate) == true ]] || { echo 'Repositório não privado: interrompido.'; exit 1; }
sha=$(git rev-parse HEAD)
echo "Repositório privado: https://github.com/$fullrepo"
for i in $(seq 1 15); do
  if gh workflow view build-windows.yml --repo "$fullrepo" >/dev/null 2>&1; then break; fi
  sleep 3
done
gh workflow run build-windows.yml --repo "$fullrepo" --ref main
run=''
for i in $(seq 1 30); do
  run=$(gh run list --repo "$fullrepo" --workflow build-windows.yml --event workflow_dispatch --commit "$sha" --limit 1 --json databaseId --jq '.[0].databaseId // empty')
  [[ -n "$run" ]] && break
  sleep 3
done
[[ -n "$run" ]] || { echo "Abra https://github.com/$fullrepo/actions e confira a execução."; exit 1; }
mkdir -p "$ROOT/release"
if ! gh run watch "$run" --repo "$fullrepo" --exit-status; then
  gh run view "$run" --repo "$fullrepo" --log-failed > "$ROOT/release/windows-build-falha.log" || true
  echo "Falha no build. Veja https://github.com/$fullrepo/actions/runs/$run e release/windows-build-falha.log"; exit 1
fi
out="$ROOT/release/windows-${VERSION}-${run}"
gh run download "$run" --repo "$fullrepo" --name "PDV-FEPI-Windows-${VERSION}" --dir "$out"
python3 - "$out" "$VERSION" <<'PY'
from pathlib import Path
import hashlib,json,sys,shutil
p=Path(sys.argv[1]);v=sys.argv[2];exe=p/f'PDV_FEPI_{v}.exe'
if not exe.is_file() or exe.open('rb').read(2)!=b'MZ':raise SystemExit('EXE ausente ou inválido')
if not json.loads((p/'smoke-windows.json').read_text(encoding='utf-8-sig'))['ok']:raise SystemExit('Teste nativo falhou')
h=hashlib.sha256(exe.read_bytes()).hexdigest()
if h!=(p/'SHA256-windows.txt').read_text().split()[0].lower():raise SystemExit('Hash divergente')
shutil.copy2(exe,p.parent/exe.name)
print('EXE verificado:',p.parent/exe.name,'\nSHA-256:',h)
PY
[[ $(uname) == Darwin ]] && open "$ROOT/release" || true
