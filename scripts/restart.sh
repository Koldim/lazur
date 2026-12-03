#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP_SUPPORT="$HOME/Library/Application Support/LAZUR"

echo "[LAZUR] Останавливаю старые процессы..."
"$ROOT/scripts/stop.sh" 2>/dev/null || true

# Закрыть LAZUR.app если запущен (чтобы не было двух серверов)
osascript -e 'quit app "LAZUR"' 2>/dev/null || true
sleep 1

# Убить зависшие curl/соединения
pkill -f "curl.*8765" 2>/dev/null || true

if [ -d "$APP_SUPPORT" ]; then
  echo "[LAZUR] Синхронизация backend в Application Support..."
  mkdir -p "$APP_SUPPORT"
  rsync -a --delete \
    --exclude '__pycache__' \
    --exclude '*.pyc' \
    --exclude '.DS_Store' \
    "$ROOT/core" \
    "$ROOT/profiles" \
    "$ROOT/context" \
    "$ROOT/config.yaml" \
    "$APP_SUPPORT/"
fi

echo "[LAZUR] Запуск сервера..."
if [ -x "$APP_SUPPORT/.venv/bin/python" ]; then
  cd "$APP_SUPPORT"
  source "$APP_SUPPORT/.venv/bin/activate"
else
  cd "$ROOT"
  source .venv/bin/activate
fi

OLLAMA_BIN="$(brew --prefix ollama 2>/dev/null)/bin/ollama"
OLLAMA_BIN="${OLLAMA_BIN:-ollama}"
if ! pgrep -f "ollama serve" &>/dev/null; then
  OLLAMA_FLASH_ATTENTION=1 OLLAMA_KV_CACHE_TYPE=q8_0 \
    "$OLLAMA_BIN" serve &>/dev/null &
  sleep 2
fi

python -m core.main &
PID=$!
sleep 2

if curl -sf --max-time 3 http://127.0.0.1:8765/ping >/dev/null; then
  echo "[LAZUR] Сервер запущен (PID $PID)"
  echo "[LAZUR] Проверка: curl http://127.0.0.1:8765/health"
  curl -s --max-time 3 http://127.0.0.1:8765/health
  echo ""
  echo "[LAZUR] Теперь открой LAZUR.app или: cd overlay && LAZUR_DATA_DIR=$ROOT npm run tauri:dev"
else
  echo "[LAZUR] ОШИБКА: сервер не отвечает"
  kill $PID 2>/dev/null || true
  exit 1
fi
