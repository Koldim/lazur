#!/usr/bin/env bash
# Stop all LAZUR-related processes (app, backend, ollama)

set -euo pipefail

echo "[LAZUR] Останавливаю LAZUR.app..."
osascript -e 'quit app "LAZUR"' 2>/dev/null || true
sleep 1

echo "[LAZUR] Останавливаю backend (порт 8765)..."
PIDS=$(lsof -ti :8765 2>/dev/null || true)
if [ -n "$PIDS" ]; then
  kill $PIDS 2>/dev/null || true
  sleep 0.5
  PIDS=$(lsof -ti :8765 2>/dev/null || true)
  if [ -n "$PIDS" ]; then
    kill -9 $PIDS 2>/dev/null || true
  fi
  echo "[LAZUR]   ✓ backend остановлен"
else
  echo "[LAZUR]   ✓ backend не запущен"
fi

# Kill stray lazur-overlay / python core.main from LAZUR
pkill -f "lazur-overlay" 2>/dev/null || true
pkill -f "core.main" 2>/dev/null || true

echo "[LAZUR] Останавливаю Ollama..."
osascript -e 'quit app "Ollama"' 2>/dev/null || true
if command -v brew >/dev/null 2>&1; then
  brew services stop ollama 2>/dev/null || true
fi
pkill -f "ollama serve" 2>/dev/null || true
pkill -f "ollama runner" 2>/dev/null || true
echo "[LAZUR]   ✓ Ollama остановлен"

echo "[LAZUR] Готово — все процессы LAZUR остановлены"
