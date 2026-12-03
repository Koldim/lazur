#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

source .venv/bin/activate

OLLAMA_BIN="$(brew --prefix ollama 2>/dev/null)/bin/ollama"
OLLAMA_BIN="${OLLAMA_BIN:-ollama}"

if ! pgrep -f "ollama serve" &>/dev/null; then
  echo "[LAZUR] Starting Ollama..."
  OLLAMA_FLASH_ATTENTION=1 OLLAMA_KV_CACHE_TYPE=q8_0 \
    "$OLLAMA_BIN" serve &>/dev/null &
  sleep 2
fi

cleanup() {
  echo "[LAZUR] Shutting down..."
  kill "$CORE_PID" 2>/dev/null || true
  kill "$OVERLAY_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

# When running via dev.sh, overlay auto-starts backend — skip duplicate
if [ "${LAZUR_SKIP_CORE:-}" != "1" ] && [ ! -d "$ROOT/overlay/node_modules" ]; then
  echo "[LAZUR] Starting core server on :8765..."
  python -m core.main &
  CORE_PID=$!
  sleep 1
fi

if [ -d "$ROOT/overlay/node_modules" ]; then
  echo "[LAZUR] Starting overlay (backend auto-starts)..."
  cd "$ROOT/overlay"
  LAZUR_DATA_DIR="$ROOT" npm run tauri:dev &
  OVERLAY_PID=$!
  echo "[LAZUR] Overlay PID: $OVERLAY_PID"
  wait "$OVERLAY_PID"
else
  echo "[LAZUR] Overlay not installed. Run: cd overlay && npm install"
  [ -n "${CORE_PID:-}" ] && wait "$CORE_PID"
fi
