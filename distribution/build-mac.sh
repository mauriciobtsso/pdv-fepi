#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
(cd frontend && npm ci && node --test tests/*.test.mjs && npm run build)
python3 -m venv .buildenv
source .buildenv/bin/activate
python -m pip install -r backend/requirements.txt 'pyinstaller>=6,<7'
(cd backend && PDV_CONNECTIVITY_DISABLED=1 python -m pytest -q)
python -m PyInstaller --noconfirm --clean --windowed --onedir --name 'PDV FEPI' --paths backend --add-data 'frontend/dist:frontend/dist' --add-data 'backend/pdv/data:pdv/data' --collect-data tzdata --collect-submodules uvicorn --collect-submodules openpyxl --collect-all reportlab --osx-bundle-identifier br.org.fepiaui.pdv distribution/desktop.py
mkdir -p release
rm -f release/smoke-mac.json
"dist/PDV FEPI.app/Contents/MacOS/PDV FEPI" --self-test "$PWD/release/smoke-mac.json"
python -c 'import json; assert json.load(open("release/smoke-mac.json"))["ok"]'
stage=$(mktemp -d); trap 'rm -rf "$stage"' EXIT
ditto 'dist/PDV FEPI.app' "$stage/PDV FEPI.app"
ln -s /Applications "$stage/Applications"
hdiutil create -volname 'PDV FEPI' -srcfolder "$stage" -format UDZO -ov "release/PDV_FEPI_0.15.0_$(uname -m).dmg"

hdiutil verify "release/PDV_FEPI_0.15.0_$(uname -m).dmg"
