#!/bin/bash
cd "$(dirname "$0")"
command -v python3 >/dev/null || { echo "Installez Python 3 : https://www.python.org/downloads/"; exit 1; }
[ -d .venv ] || python3 -m venv .venv
source .venv/bin/activate
pip install -q -r requirements-local.txt
python app.py
