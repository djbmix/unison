#!/bin/bash
# Ejecuta Unison sin compilar (para probar rápido).
set -e
cd "$(dirname "$0")"
PY="${PYTHON:-python3}"
[ -d .venv ] || { "$PY" -m venv .venv; source .venv/bin/activate; pip install --upgrade pip; pip install -r requirements.txt; }
source .venv/bin/activate
python main.py
