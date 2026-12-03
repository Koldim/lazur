#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP_SUPPORT="$HOME/Library/Application Support/LAZUR"

if [ -x "$APP_SUPPORT/.venv/bin/python" ]; then
  PYTHON="$APP_SUPPORT/.venv/bin/python"
elif [ -x "$ROOT/.venv/bin/python" ]; then
  PYTHON="$ROOT/.venv/bin/python"
else
  echo "[LAZUR] Python venv не найден. Запусти ./scripts/setup.sh"
  exit 1
fi

exec "$PYTHON" "$ROOT/scripts/check-audio.py" "$@"
