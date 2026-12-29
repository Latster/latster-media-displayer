import os
import re
import signal
import subprocess
import webbrowser

from .paths import APP_NAME, IS_LINUX

SYSTEM_DESKTOP_FILE = f"/usr/share/applications/{APP_NAME}.desktop"
SYSTEM_BIN = f"/usr/bin/{APP_NAME}"
SYSTEM_ICON_NAME = APP_NAME

DESKTOP_WIDGET_CLASSES = {"latster-music-widget", "conky"}
OWN_WIDGET_CLASSES = {"latster-media-displayer", "latster media displayer"}


def configure_display_backend():
    if IS_LINUX:
        os.environ["GDK_BACKEND"] = "x11"


def is_wayland():
    return IS_LINUX and os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland"


def apply_desktop_widget_hints(window, is_overlay=False, wm_name=APP_NAME, wm_class="Latster Media Displayer"):
    window.set_decorated(False)
    window.set_skip_taskbar_hint(True)
    window.set_skip_pager_hint(True)
    if IS_LINUX:
        if hasattr(window, "stick"):
            window.stick()
        if not is_overlay and hasattr(window, "set_wmclass"):
            window.set_wmclass(wm_name, wm_class)
    if is_overlay:
        window.set_keep_above(True)
    else:
        window.set_keep_below(True)


def apply_below_layer(window):
    window.set_keep_below(True)


def window_native_id(widget):
    win = widget.get_window() if widget is not None else None
    if win is not None and hasattr(win, "get_xid"):
        try:
            return win.get_xid()
        except Exception:
            return None
    return None


def _query_x11_props(xid):
    try:
        res = subprocess.run(
            ["xprop", "-id", str(int(xid)), "WM_CLASS", "_NET_WM_STATE", "WM_STATE"],
            capture_output=True,
            text=True,
            timeout=0.4,
        )
        if res.returncode != 0:
            return set(), set(), ""
    except (OSError, subprocess.SubprocessError):
        return set(), set(), ""
    classes = set()
    states = set()
    wm_state = ""
    for line in res.stdout.splitlines():
        if line.startswith("WM_CLASS"):
            classes.update(s.strip().lower() for s in re.findall(r'"([^"]*)"', line) if s.strip())
        elif line.startswith("_NET_WM_STATE"):
            rhs = line.split("=", 1)[1] if "=" in line else ""
            states.update(tok.strip() for tok in rhs.split(",") if tok.strip())
        elif "window state:" in line:
            wm_state = line.split(":", 1)[1].strip().lower()
    return classes, states, wm_state


def detect_external_desktop_widgets(own_xids=None, rect_cls=None, is_fullscreen_fn=None):
    if not IS_LINUX:
        return []
    import gi
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk

    own = set(own_xids or ())
    screen = Gdk.Screen.get_default()
    if screen is None:
        return []
    obstacles = []
    try:
        stack = screen.get_window_stack()
    except Exception:
        stack = []
    for win in stack:
        try:
            xid = win.get_xid()
        except Exception:
            continue
        if xid in own:
            continue
        try:
            hint = win.get_type_hint()
            if hint == Gdk.WindowTypeHint.DOCK:
                continue
            classes, states, wm_state = _query_x11_props(xid)
            if classes & OWN_WIDGET_CLASSES:
                continue
            if wm_state in ("iconic", "withdrawn") or "_NET_WM_STATE_HIDDEN" in states:
                continue
            is_below = "_NET_WM_STATE_BELOW" in states
            is_desktop_widget = is_below or bool(classes & DESKTOP_WIDGET_CLASSES)
            if hint == Gdk.WindowTypeHint.DESKTOP:
                is_desktop_widget = True
            if not is_desktop_widget:
                continue
            ext = win.get_frame_extents()
            r = rect_cls(ext.x, ext.y, ext.width, ext.height) if rect_cls else (ext.x, ext.y, ext.width, ext.height)
            if ext.width < 16 or ext.height < 16:
                continue
            if is_fullscreen_fn is not None and is_fullscreen_fn(r):
                continue
            obstacles.append(r)
        except Exception:
            continue
    return obstacles


def resolve_autostart_exec(script_path, default_icon=""):
    if IS_LINUX and str(script_path).startswith("/opt/latster/") and os.path.isfile(SYSTEM_BIN):
        return SYSTEM_BIN, SYSTEM_ICON_NAME
    return script_path, default_icon


def ensure_desktop_entry(script_path, icon_file=""):
    if not IS_LINUX or os.path.isfile(SYSTEM_DESKTOP_FILE):
        return
    data_home = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    apps_dir = os.path.join(data_home, "applications")
    desktop_file = os.path.join(apps_dir, f"{APP_NAME}.desktop")
    icon_val = icon_file or "latster"
    launcher_present = os.path.isfile(os.path.join(apps_dir, "latster.desktop"))
    lines = [
        "[Desktop Entry]",
        "Type=Application",
        "Name=Latster Media Displayer",
        "Comment=Latster desktop media display widgets",
        f'Exec=python3 "{script_path}"',
        f"Icon={icon_val}",
        "Terminal=false",
        "Categories=Graphics;Utility;",
        "StartupNotify=true",
        f"StartupWMClass={APP_NAME}",
    ]
    if launcher_present:
        lines.append("NoDisplay=true")
    content = "\n".join(lines) + "\n"
    try:
        if os.path.isfile(desktop_file):
            with open(desktop_file, encoding="utf-8") as f:
                if f.read() == content:
                    return
        os.makedirs(apps_dir, exist_ok=True)
        tmp = desktop_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(content)
        os.replace(tmp, desktop_file)
        subprocess.run(
            ["update-desktop-database", apps_dir],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=2,
        )
    except Exception:
        pass


def open_url(window, url):
    try:
        import gi
        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gdk, Gtk
        Gtk.show_uri_on_window(window, url, Gdk.CURRENT_TIME)
    except Exception:
        webbrowser.open(url)


def install_signal_handlers(on_command):
    if IS_LINUX:
        from gi.repository import GLib
        try:
            import gi
            gi.require_version("GLibUnix", "2.0")
            from gi.repository import GLibUnix
        except Exception:
            GLibUnix = None

        sig_to_cmd = {
            signal.SIGUSR1: "toggle",
            signal.SIGUSR2: "settings",
            signal.SIGHUP: "new",
            signal.SIGWINCH: "reload",
            signal.SIGTERM: "quit",
            signal.SIGINT: "quit",
        }
        for sig, cmd in sig_to_cmd.items():
            if GLibUnix is not None:
                try:
                    GLibUnix.signal_add(GLib.PRIORITY_DEFAULT, sig, lambda *_a, c=cmd: on_command(c) or True, None)
                    continue
                except TypeError:
                    try:
                        GLibUnix.signal_add(GLib.PRIORITY_DEFAULT, sig, lambda *_a, c=cmd: on_command(c) or True)
                        continue
                    except TypeError:
                        pass
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, lambda c=cmd: on_command(c) or True)
        return

    for sig_name in ("SIGINT", "SIGTERM"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                signal.signal(sig, lambda *_args: on_command("quit"))
            except (OSError, ValueError):
                pass


class HotkeyManager:
    def __init__(self):
        self.bound_hotkey = None
        self.status = "off"
        self._keybinder = None
        if IS_LINUX:
            try:
                import gi
                gi.require_version("Keybinder", "3.0")
                from gi.repository import Keybinder
                Keybinder.init()
                self._keybinder = Keybinder
            except Exception:
                self._keybinder = None

    def suspend(self):
        if self.bound_hotkey and self._keybinder is not None:
            try:
                self._keybinder.unbind(self.bound_hotkey)
            except Exception:
                pass
        self.bound_hotkey = None

    def apply(self, key, callback):
        self.suspend()
        if not IS_LINUX:
            self.status = "unsupported"
            return self.status
        if not key:
            self.status = "off"
            return self.status
        if self._keybinder is None:
            self.status = "missing"
            return self.status
        try:
            ok = bool(self._keybinder.bind(key, lambda *_: callback()))
        except Exception:
            ok = False
        if ok:
            self.bound_hotkey = key
        self.status = "ok" if ok else "failed"
        return self.status
