#!/usr/bin/env bash
# Start PDF Studio locally. Usage: ./run.sh  (PORT=9000 ./run.sh to change port)
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -d .venv ]; then
  python3 -m venv .venv
fi
. .venv/bin/activate
pip install -q --upgrade pip
pip install -q -r requirements.txt

echo "PDF Studio → http://127.0.0.1:${PORT:-8000}"
exec uvicorn backend.main:app --host 0.0.0.0 --port "${PORT:-8000}"
