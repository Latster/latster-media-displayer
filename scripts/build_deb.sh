#!/usr/bin/env bash
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
APP_NAME="latster-media-displayer"

RAW_VERSION="${1:-}"
if [ -z "$RAW_VERSION" ]; then
  if command -v git >/dev/null 2>&1 && git -C "$ROOT" describe --tags --abbrev=0 >/dev/null 2>&1; then
    RAW_VERSION="$(git -C "$ROOT" describe --tags --abbrev=0)"
  else
    RAW_VERSION="0.1.0"
  fi
fi

VERSION="${RAW_VERSION#v}"
VERSION="$(printf '%s' "$VERSION" | tr -cd '0-9A-Za-z.+~-')"
if [ -z "$VERSION" ] || ! [[ "$VERSION" =~ ^[0-9] ]]; then
  echo "Invalid Debian version: '$RAW_VERSION' -> '$VERSION'" >&2
  exit 1
fi

DIST_DIR="${2:-${DIST_DIR:-$ROOT/dist/$APP_NAME}}"
if [ ! -x "$DIST_DIR/$APP_NAME" ]; then
  if command -v pyinstaller >/dev/null 2>&1; then
    pyinstaller --noconfirm --distpath "$ROOT/dist" --workpath "$ROOT/build/pyinstaller" "$ROOT/packaging/latster.spec"
  else
    echo "Missing PyInstaller bundle at $DIST_DIR/$APP_NAME (run pyinstaller packaging/latster.spec first)." >&2
    exit 1
  fi
fi

STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT

APP_DIR="$STAGE/opt/latster/$APP_NAME"
mkdir -p \
  "$STAGE/DEBIAN" \
  "$APP_DIR" \
  "$STAGE/usr/bin" \
  "$STAGE/usr/share/applications" \
  "$STAGE/usr/share/icons/hicolor/256x256/apps" \
  "$STAGE/usr/share/mime/packages"

cp -a "$DIST_DIR/." "$APP_DIR/"
chmod 0755 "$APP_DIR/$APP_NAME"

cat > "$STAGE/usr/bin/$APP_NAME" <<'EOF'
#!/bin/sh
exec /opt/latster/latster-media-displayer/latster-media-displayer "$@"
EOF
chmod 0755 "$STAGE/usr/bin/$APP_NAME"

install -m 0644 "$ROOT/debian/$APP_NAME.desktop" "$STAGE/usr/share/applications/$APP_NAME.desktop"
install -m 0644 "$ROOT/debian/$APP_NAME.xml" "$STAGE/usr/share/mime/packages/$APP_NAME.xml"
install -m 0644 "$ROOT/assets/latster_logo.png" "$STAGE/usr/share/icons/hicolor/256x256/apps/$APP_NAME.png"

INSTALLED_SIZE="$(du -sk "$STAGE" | awk '{print $1}')"
sed "s/^Version:.*/Version: $VERSION/" "$ROOT/debian/control" > "$STAGE/DEBIAN/control"
printf 'Installed-Size: %s\n' "$INSTALLED_SIZE" >> "$STAGE/DEBIAN/control"

install -m 0755 "$ROOT/debian/postinst" "$STAGE/DEBIAN/postinst"
install -m 0755 "$ROOT/debian/prerm" "$STAGE/DEBIAN/prerm"
install -m 0755 "$ROOT/debian/postrm" "$STAGE/DEBIAN/postrm"
find "$STAGE" -type d -exec chmod 0755 {} +

OUT_DEB="$ROOT/${APP_NAME}_${VERSION}_amd64.deb"
dpkg-deb --build --root-owner-group "$STAGE" "$OUT_DEB"
printf 'Built %s\n' "$OUT_DEB"
