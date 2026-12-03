#!/usr/bin/env bash
# Reset LAZUR Screen Recording permission and open macOS privacy settings.
set -euo pipefail

APP="/Applications/LAZUR.app"
BUNDLE_ID="com.lazur.overlay"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUILD_APP="$ROOT/overlay/src-tauri/target/release/bundle/macos/LAZUR.app"

echo "[LAZUR] Найденные копии LAZUR.app:"
FOUND=0
while IFS= read -r path; do
  [ -z "$path" ] && continue
  echo "  - $path"
  FOUND=1
done < <(
  {
    mdfind "kMDItemCFBundleIdentifier == '$BUNDLE_ID'" 2>/dev/null || true
    find "$HOME/Desktop" "$HOME/Downloads" "$ROOT" -name "LAZUR.app" -type d 2>/dev/null || true
    [ -d "$APP" ] && echo "$APP"
  } | sort -u
)
if [ "$FOUND" -eq 0 ]; then
  echo "  (не найдено — сначала ./scripts/install.sh)"
fi

echo ""
echo "[LAZUR] Останавливаю LAZUR..."
osascript -e 'quit app "LAZUR"' 2>/dev/null || true
sleep 1

echo "[LAZUR] Сбрасываю разрешение Запись экрана для $BUNDLE_ID..."
if tccutil reset ScreenCapture "$BUNDLE_ID" 2>/dev/null; then
  echo "[LAZUR]   ✓ TCC сброшен"
else
  echo "[LAZUR]   ! tccutil недоступен (нужен Full Disk Access для Terminal/Cursor)"
  echo "[LAZUR]   Удали LAZUR вручную в Настройках → Конфиденциальность → Запись экрана"
fi

echo ""
echo "[LAZUR] Удаляю дубликаты LAZUR.app..."
for stale_app in \
  "$BUILD_APP" \
  "$ROOT/overlay/src-tauri/target/release/bundle/macos/LAZUR.app" \
  "$ROOT/overlay/src-tauri/target/debug/bundle/macos/LAZUR.app"
do
  if [ -d "$stale_app" ] && [ "$stale_app" != "$APP" ]; then
    rm -rf "$stale_app"
    echo "[LAZUR]   ✓ удалён $stale_app"
  fi
done
rm -rf "${BUILD_APP}.disabled" 2>/dev/null || true

echo ""
echo "[LAZUR] Открываю Настройки → Запись экрана..."
open "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture" \
  2>/dev/null || open "x-apple.systempreferences:com.apple.settings.PrivacySecurity.extension?Privacy_ScreenRecording" \
  2>/dev/null || true

echo ""
echo "Сделай так:"
echo "  1. В списке удали ВСЕ старые LAZUR / lazur-overlay (минус у каждого)."
echo "  2. Запускай ТОЛЬКО из Applications: $APP"
echo "  3. НЕ запускай LAZUR из папки target/.../bundle/macos (это старая сборка)."
echo "  4. Открой LAZUR из Applications — включи LAZUR в списке (без повторного системного окна)."
echo "  5. Сделай тестовый скрин (⎘) и проверь, что в транскрипте появился SCREEN."

if [ ! -d "$APP" ]; then
  echo ""
  echo "[LAZUR] ! $APP не найден — сначала запусти ./scripts/install.sh"
  exit 1
fi
