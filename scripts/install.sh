#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP_NAME="LAZUR"
APP_SUPPORT="$HOME/Library/Application Support/LAZUR"
APPLICATIONS="/Applications/${APP_NAME}.app"

GREEN='\033[0;32m'
NC='\033[0m'
log() { echo -e "${GREEN}[LAZUR]${NC} $*"; }

log "Installing backend to Application Support..."
mkdir -p "$APP_SUPPORT"

rsync -a --delete \
  --exclude '.venv' \
  --exclude 'overlay' \
  --exclude '.git' \
  --exclude '__pycache__' \
  --exclude '*.pyc' \
  --exclude '.DS_Store' \
  "$ROOT/core" \
  "$ROOT/profiles" \
  "$ROOT/context" \
  "$ROOT/config.yaml" \
  "$ROOT/requirements.txt" \
  "$ROOT/.env.example" \
  "$APP_SUPPORT/"

if [ ! -f "$APP_SUPPORT/.env" ]; then
  cp "$APP_SUPPORT/.env.example" "$APP_SUPPORT/.env"
fi

if [ ! -d "$APP_SUPPORT/.venv" ]; then
  log "Creating Python venv..."
  python3 -m venv "$APP_SUPPORT/.venv"
fi

log "Installing Python dependencies..."
"$APP_SUPPORT/.venv/bin/pip" install -q --upgrade pip
"$APP_SUPPORT/.venv/bin/pip" install -q -r "$APP_SUPPORT/requirements.txt"

log "Building frontend..."
cd "$ROOT/overlay"
npm run build

log "Building LAZUR.app..."
export CARGO_TARGET_DIR="$ROOT/overlay/src-tauri/target"
LAZUR_DATA_DIR="$APP_SUPPORT" npm run tauri:build -- --bundles app 2>&1 || {
  # DMG can fail; .app bundle is enough for install
  if [ ! -d "$ROOT/overlay/src-tauri/target/release/bundle/macos/${APP_NAME}.app" ]; then
    exit 1
  fi
}

BUILT_APP="$ROOT/overlay/src-tauri/target/release/bundle/macos/${APP_NAME}.app"
if [ ! -d "$BUILT_APP" ]; then
  BUILT_APP=$(find "$ROOT/overlay/src-tauri/target" -name "${APP_NAME}.app" -path "*/bundle/macos/*" -newer "$ROOT/overlay/dist/index.html" | head -1)
fi
if [ -z "$BUILT_APP" ] || [ ! -d "$BUILT_APP" ]; then
  echo "ERROR: ${APP_NAME}.app not found after build"
  exit 1
fi

log "Built: $BUILT_APP"

log "Copying to Applications..."
osascript -e 'quit app "LAZUR"' 2>/dev/null || true
sleep 1
"$ROOT/scripts/stop.sh" 2>/dev/null || true

STAGING="$(mktemp -d)/LAZUR.app"
cp -R "$BUILT_APP" "$STAGING"

log "Removing old LAZUR.app copies..."
while IFS= read -r old_app; do
  [ -z "$old_app" ] && continue
  if [ "$old_app" != "$APPLICATIONS" ] && [ "$old_app" != "$STAGING" ]; then
    rm -rf "$old_app"
    log "  removed $old_app"
  fi
done < <(
  {
    mdfind "kMDItemCFBundleIdentifier == 'com.lazur.overlay'" 2>/dev/null || true
    find "$ROOT/overlay/src-tauri/target" "$HOME/Desktop" -name "LAZUR.app" -type d 2>/dev/null || true
  } | sort -u
)
rm -rf "${ROOT}/overlay/src-tauri/target/release/bundle/macos/LAZUR.app.disabled" 2>/dev/null || true

rm -rf "$APPLICATIONS"
cp -R "$STAGING" "$APPLICATIONS"
rm -rf "$STAGING"
rm -rf "$BUILT_APP" 2>/dev/null || true

log "Signing LAZUR.app (stable local certificate)..."
"$ROOT/scripts/sign-app.sh" "$APPLICATIONS"

log "════════════════════════════════════════"
log "  ${APP_NAME} installed!"
log "  Open from Applications or Spotlight"
log "════════════════════════════════════════"
log ""
log "ВАЖНО — разрешение Запись экрана:"
log "  Разрешение сохраняется между пересборками (один сертификат подписи)."
log "  Если скрин не работает — один раз: ./scripts/fix-screen-permission.sh"
log "  Запускай только /Applications/LAZUR.app."
log ""
log "Profile:    $APP_SUPPORT/context/profile.md"
log "Prompts:    $APP_SUPPORT/context/prompts/"
log "Notes:      $APP_SUPPORT/context/cases/"
log "Profiles:   $APP_SUPPORT/profiles/"
