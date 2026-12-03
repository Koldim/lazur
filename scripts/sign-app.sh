#!/usr/bin/env bash
# Sign LAZUR.app with a stable local identity so macOS Screen Recording
# permission survives rebuilds. If identity is unavailable, skip re-signing
# (preserves Tauri bundle signature — ad-hoc re-sign invalidates TCC grants).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP="${1:-/Applications/LAZUR.app}"
# Set LAZUR_CODESIGN_IDENTITY to a keychain identity. Do not commit it.
# Example: export LAZUR_CODESIGN_IDENTITY="YOUR_SIGNING_IDENTITY"
IDENTITY_NAME="${LAZUR_CODESIGN_IDENTITY:-LAZUR Local Signing}"
SIGN_DIR="${LAZUR_SIGNING_DIR:-$ROOT/.signing}"
ENTITLEMENTS="$ROOT/overlay/src-tauri/Entitlements.plist"

if [ ! -d "$APP" ]; then
  echo "ERROR: app not found: $APP" >&2
  exit 1
fi

ensure_identity() {
  if security find-identity -v -p codesigning 2>/dev/null | grep -Fq "$IDENTITY_NAME"; then
    return 0
  fi

  echo "[sign] Creating local code signing identity: $IDENTITY_NAME"
  mkdir -p "$SIGN_DIR"

  cat > "$SIGN_DIR/openssl.cnf" <<EOF
[ req ]
default_bits = 2048
prompt = no
default_md = sha256
distinguished_name = dn
x509_extensions = codesign
[ dn ]
CN = ${IDENTITY_NAME}
[ codesign ]
basicConstraints = critical,CA:FALSE
keyUsage = critical,digitalSignature
extendedKeyUsage = critical,codeSigning
EOF

  openssl req -x509 -newkey rsa:2048 \
    -keyout "$SIGN_DIR/lazur.key" \
    -out "$SIGN_DIR/lazur.crt" \
    -days 3650 -nodes \
    -config "$SIGN_DIR/openssl.cnf" 2>/dev/null

  openssl pkcs12 -export \
    -out "$SIGN_DIR/lazur.p12" \
    -inkey "$SIGN_DIR/lazur.key" \
    -in "$SIGN_DIR/lazur.crt" \
    -passout pass: 2>/dev/null

  security import "$SIGN_DIR/lazur.p12" \
    -k "$HOME/Library/Keychains/login.keychain-db" \
    -P "" -T /usr/bin/codesign -T /usr/bin/security -A 2>&1 || true

  security set-key-partition-list -S apple-tool:,apple:,codesign: -s -k "" \
    "$HOME/Library/Keychains/login.keychain-db" 2>/dev/null || true

  security find-identity -v -p codesigning 2>/dev/null | grep -Fq "$IDENTITY_NAME"
}

if ! ensure_identity; then
  echo "[sign] No stable identity — keeping Tauri bundle signature (no re-sign)"
  exit 0
fi

echo "[sign] Signing $APP as $IDENTITY_NAME"

BIN=$(find "$APP/Contents/MacOS" -maxdepth 1 -type f | head -1)
if [ -n "$BIN" ]; then
  codesign --force --sign "$IDENTITY_NAME" \
    --identifier com.lazur.overlay \
    --entitlements "$ENTITLEMENTS" \
    --timestamp=none \
    "$BIN"
fi

codesign --force --sign "$IDENTITY_NAME" \
  --identifier com.lazur.overlay \
  --entitlements "$ENTITLEMENTS" \
  --timestamp=none \
  "$APP"

codesign --verify --deep --strict "$APP" 2>/dev/null || codesign --verify "$APP"
echo "[sign] OK"
