#!/usr/bin/env bash
set -euo pipefail

SHORTCUT='<Control><Alt>d'
SHORTCUT_LABEL='Ctrl+Alt+D'

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP="$(cd "$HERE/.." && pwd)/latster-media-displayer.py"

DO_DEPS=1
DO_SHORTCUT=1
for arg in "$@"; do
  case "$arg" in
    --no-deps)     DO_DEPS=0 ;;
    --no-shortcut) DO_SHORTCUT=0 ;;
    -h|--help)
      printf 'Usage: %s [--no-deps] [--no-shortcut] [-h|--help]\n' "${0##*/}"
      printf '  --no-deps      Skip system package installation\n'
      printf '  --no-shortcut  Skip shortcut setup and auto-launch\n'
      exit 0
      ;;
    *)             echo "Unknown option: $arg" >&2; exit 1 ;;
  esac
done

if [ -t 1 ] && [ -z "${NO_COLOR:-}" ]; then
  BOLD=$'\033[1m'; DIM=$'\033[2m'; GREEN=$'\033[1;32m'; YELLOW=$'\033[1;33m'; CYAN=$'\033[1;36m'; RESET=$'\033[0m'
  KEYCAP=$'\033[1;30;42m'
else
  BOLD=''; DIM=''; GREEN=''; YELLOW=''; CYAN=''; RESET=''; KEYCAP=''
fi

say()  { printf '\n%s==>%s %s%s%s\n' "$CYAN" "$RESET" "$BOLD" "$*" "$RESET"; }
ok()   { printf '  %s✓%s %s\n' "$GREEN" "$RESET" "$*"; }
warn() { printf '  %s!%s %s\n' "$YELLOW" "$RESET" "$*" >&2; }
line() { printf '      %s\n' "$*"; }
lower() { printf '%s' "$1" | tr '[:upper:]' '[:lower:]'; }

[ -f "$APP" ] || { echo "Can't find $APP (run this from the repo)." >&2; exit 1; }
chmod +x "$APP"

install_deps() {
  local sudo=""
  if [ "$(id -u)" -ne 0 ]; then
    if command -v sudo >/dev/null 2>&1; then sudo="sudo"; else
      warn "Not root and sudo is missing, skipping dependency install."; return 0
    fi
  fi

  if command -v apt-get >/dev/null 2>&1; then
    $sudo apt-get update
    $sudo apt-get install -y python3-gi python3-gi-cairo gir1.2-gtk-3.0 python3-pil gir1.2-keybinder-3.0
  elif command -v dnf >/dev/null 2>&1; then
    $sudo dnf install -y python3-gobject python3-cairo gtk3 python3-pillow keybinder3
  elif command -v pacman >/dev/null 2>&1; then
    $sudo pacman -S --needed --noconfirm python-gobject python-cairo gtk3 python-pillow libkeybinder3
  else
    warn "Unsupported package manager. Install PyGObject (python3-gi), GTK 3, Pillow, and keybinder3 (optional)."
  fi
}

install_desktop_entry() {
  local root apps_dir icon_path
  root="$(cd "$HERE/.." && pwd)"
  apps_dir="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
  if [ -f "$apps_dir/latster.desktop" ] || [ -f "$root/../latster-launcher/latster.py" ]; then
    rm -f "$apps_dir/latster-media-displayer.desktop"
    command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$apps_dir" >/dev/null 2>&1 || true
    return 0
  fi
  icon_path="$root/assets/latster_logo.png"
  mkdir -p "$apps_dir"
  cat > "$apps_dir/latster-media-displayer.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Latster Media Displayer
Comment=Latster desktop media display widgets
Exec=python3 "$APP"
Icon=$icon_path
Terminal=false
Categories=Graphics;Utility;
StartupNotify=true
StartupWMClass=latster-media-displayer
EOF
  if [ -f "$apps_dir/latster.desktop" ]; then
    printf 'NoDisplay=true\n' >> "$apps_dir/latster-media-displayer.desktop"
  fi
  command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$apps_dir" >/dev/null 2>&1 || true
}

set_gnome_shortcut() {
  local schema=org.gnome.settings-daemon.plugins.media-keys
  local path=/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/latster-media-displayer/
  local key="$schema.custom-keybinding:$path"

  python3 - "$schema" "$path" <<'PY'
import ast, subprocess, sys
schema, path = sys.argv[1:3]
cur = subprocess.check_output(["gsettings", "get", schema, "custom-keybindings"], text=True).strip()
cur = ast.literal_eval(cur.replace("@as ", ""))
if path not in cur:
    cur.append(path)
subprocess.run(["gsettings", "set", schema, "custom-keybindings", str(cur)], check=True)
PY

  gsettings set "$key" name 'Latster Media Displayer'
  gsettings set "$key" command "python3 '$APP' toggle"
  gsettings set "$key" binding "$SHORTCUT"
}

if [ "$DO_DEPS" -eq 1 ]; then
  say "Installing dependencies"
  install_deps
fi

say "Checking"
if python3 -c 'import gi; gi.require_version("Gtk", "3.0"); from gi.repository import Gtk' 2>/dev/null; then
  ok "GTK 3 + PyGObject"
else
  warn "PyGObject / GTK 3 not importable."
fi

if [ "$DO_SHORTCUT" -eq 1 ]; then
  desktop="$(lower "${XDG_CURRENT_DESKTOP:-}")"
  session="$(lower "${XDG_SESSION_TYPE:-}")"
  if [ "$session" = "wayland" ] && [[ "$desktop" == *gnome* ]] && command -v gsettings >/dev/null 2>&1; then
    set_gnome_shortcut
    ok "Desktop shortcut set: $SHORTCUT_LABEL"
  fi
fi

install_desktop_entry
ok "Desktop icon registered"
printf '\n  Open app:     python3 %s\n  New display:  python3 %s new\n  Toggle all:   python3 %s toggle\n\n' "$APP" "$APP" "$APP"
