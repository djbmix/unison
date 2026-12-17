#!/bin/bash
# Compila Unison.app en macOS (Intel o Apple Silicon).
set -e
cd "$(dirname "$0")"

PY="${PYTHON:-python3}"
if ! "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)'; then
  echo "Necesitas Python 3.9 o superior. Instala uno desde https://www.python.org/downloads/macos/"
  exit 1
fi

echo "==> Creando entorno virtual"
"$PY" -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt pyinstaller

echo "==> Generando icono"
export QT_QPA_PLATFORM=offscreen
python tools/make_icon.py
iconutil -c icns build/Unison.iconset -o build/Unison.icns

echo "==> Compilando Unison.app"
unset QT_QPA_PLATFORM
pyinstaller --noconfirm --clean --windowed \
  --name Unison \
  --icon build/Unison.icns \
  --osx-bundle-identifier com.unison.app \
  main.py

echo
echo "Listo: dist/Unison.app"
echo "Cópiala a /Applications o ábrela con: open dist/Unison.app"
