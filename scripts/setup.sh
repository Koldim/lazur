#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

log()  { echo -e "${GREEN}[LAZUR]${NC} $*"; }
warn() { echo -e "${YELLOW}[LAZUR]${NC} $*"; }
err()  { echo -e "${RED}[LAZUR]${NC} $*" >&2; }

# ── 1. Homebrew deps ──────────────────────────────────────────────
log "Checking Homebrew dependencies..."

install_brew() {
  if brew list "$1" &>/dev/null; then
    log "  ✓ $1 already installed"
  else
    log "  Installing $1..."
    brew install "$2"
  fi
}

if ! command -v brew &>/dev/null; then
  err "Homebrew not found. Install from https://brew.sh"
  exit 1
fi

install_brew ollama    ollama

log "Installing BlackHole 2ch (requires sudo password)..."
if brew list blackhole-2ch &>/dev/null; then
  log "  ✓ blackhole-2ch already installed"
else
  if brew install --cask blackhole-2ch; then
    log "  ✓ blackhole-2ch installed (reboot may be required)"
  else
    warn "  BlackHole install failed (needs sudo). Install manually:"
    warn "    brew install --cask blackhole-2ch"
    warn "  LAZUR will work with mic-only until BlackHole is set up."
  fi
fi

# ── 2. Ollama service ─────────────────────────────────────────────
OLLAMA_BIN="$(brew --prefix ollama 2>/dev/null)/bin/ollama"
OLLAMA_BIN="${OLLAMA_BIN:-ollama}"

log "Starting Ollama service..."
if ! pgrep -f "ollama serve" &>/dev/null; then
  OLLAMA_FLASH_ATTENTION=1 OLLAMA_KV_CACHE_TYPE=q8_0 "$OLLAMA_BIN" serve &>/dev/null &
  sleep 3
  log "  ✓ Ollama started"
else
  log "  ✓ Ollama already running"
fi

# ── 3. Pull LLM model ─────────────────────────────────────────────
MODEL="${LAZUR_LLM_MODEL:-batiai/qwen3.6-35b:iq4}"
log "Pulling LLM model: $MODEL (this may take a while, ~19 GB)..."
"$OLLAMA_BIN" pull "$MODEL"
log "  ✓ Model ready: $MODEL"

# ── 4. Python venv ────────────────────────────────────────────────
log "Setting up Python virtual environment..."
if [ ! -d ".venv" ]; then
  python3 -m venv .venv
fi
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
log "  ✓ Python deps installed"

# ── 5. Overlay UI (optional) ─────────────────────────────────────
if [ -d "$ROOT/overlay" ] && command -v npm &>/dev/null; then
  log "Installing overlay dependencies..."
  (cd "$ROOT/overlay" && npm install --silent)
  python3 "$ROOT/scripts/generate_icons.py" 2>/dev/null || true
  log "  ✓ Overlay deps installed"
fi

# ── 6. Pre-download STT model (mlx-whisper) ───────────────────────
log "Pre-downloading Whisper model (large-v3-turbo)..."
python3 -c "
from huggingface_hub import snapshot_download
snapshot_download('mlx-community/whisper-large-v3-turbo')
print('Whisper model cached.')
"
log "  ✓ Whisper model cached"

# ── 7. Pre-download Silero VAD ────────────────────────────────────
log "Pre-downloading Silero VAD..."
python3 -c "
import torch
model, utils = torch.hub.load('snakers4/silero-vad', 'silero_vad', trust_repo=True)
print('Silero VAD cached.')
"
log "  ✓ Silero VAD cached"

# ── 8. Config files ───────────────────────────────────────────────
if [ ! -f .env ]; then
  cp .env.example .env
  log "  ✓ Created .env from .env.example"
fi

if [ ! -f context/profile.md ] && [ -f context/profile.example.md ]; then
  cp context/profile.example.md context/profile.md
  log "  ✓ Created context/profile.md from example"
fi

# ── 9. Smoke test ─────────────────────────────────────────────────
log "Running LLM smoke test..."
RESPONSE=$(curl -sf http://localhost:11434/api/generate \
  -d "{\"model\":\"$MODEL\",\"prompt\":\"Say exactly: LAZUR ready\",\"stream\":false,\"options\":{\"think\":false}}" \
  | python3 -c "import sys,json; print(json.load(sys.stdin).get('response',''))" 2>/dev/null)
if echo "$RESPONSE" | grep -qi "lazur"; then
  log "  ✓ LLM smoke test passed: $RESPONSE"
else
  warn "  LLM responded but unexpected output: $RESPONSE"
fi

# ── Done ──────────────────────────────────────────────────────────
echo ""
log "═══════════════════════════════════════════"
log "  LAZUR setup complete!"
log "═══════════════════════════════════════════"
echo ""
log "Next steps:"
echo "  1. Configure BlackHole audio (see README.md)"
echo "  2. Fill in context/profile.md (gitignored)"
echo "  3. Run: ./scripts/dev.sh"
echo ""
