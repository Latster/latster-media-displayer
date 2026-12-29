import os
import re
import signal
import socket
import subprocess
import sys
import webbrowser

from .paths import APP_NAME, IS_LINUX, IS_WINDOWS

SYSTEM_DESKTOP_FILE = f"/usr/share/applications/{APP_NAME}.desktop"
SYSTEM_BIN = f"/usr/bin/{APP_NAME}"
SYSTEM_ICON_NAME = APP_NAME

DESKTOP_WIDGET_CLASSES = {"latster-music-widget", "conky"}
OWN_WIDGET_CLASSES = {"latster-media-displayer", "latster media displayer"}

_HOTKEY_MOD_MAP = {
    "ctrl": 0x0002,
    "control": 0x0002,
    "alt": 0x0001,
    "shift": 0x0004,
    "super": 0x0008,
    "meta": 0x0008,
    "win": 0x0008,
}


def configure_display_backend():
    if IS_LINUX and not os.environ.get("QT_QPA_PLATFORM"):
        os.environ["QT_QPA_PLATFORM"] = "xcb"


def is_wayland():
    return IS_LINUX and os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland"


def _win32_pin_desktop(hwnd, is_overlay):
    if not IS_WINDOWS or not hwnd:
        return
    try:
        import ctypes
        user32 = ctypes.windll.user32
        gwl_exstyle = -20
        ws_ex_toolwindow = 0x00000080
        ws_ex_noactivate = 0x08000000
        style = user32.GetWindowLongW(hwnd, gwl_exstyle)
        if is_overlay:
            user32.SetWindowLongW(hwnd, gwl_exstyle, style | ws_ex_toolwindow)
            user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002)
        else:
            user32.SetWindowLongW(hwnd, gwl_exstyle, style | ws_ex_toolwindow | ws_ex_noactivate)
            user32.SetWindowPos(hwnd, 1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
    except Exception:
        pass


def apply_desktop_widget_hints(widget, is_overlay=False, wm_name=APP_NAME, wm_class="Latster Media Displayer"):
    from PySide6.QtCore import Qt

    flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
    if is_overlay:
        flags |= Qt.WindowType.WindowStaysOnTopHint
    else:
        flags |= Qt.WindowType.WindowStaysOnBottomHint
        flags |= Qt.WindowType.WindowDoesNotAcceptFocus
        widget.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

    widget.setWindowFlags(flags)
    widget.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
    if IS_WINDOWS:
        hwnd = window_native_id(widget)
        if hwnd:
            _win32_pin_desktop(hwnd, is_overlay)


def apply_below_layer(widget):
    from PySide6.QtCore import Qt

    flags = widget.windowFlags()
    if not (flags & Qt.WindowType.WindowStaysOnBottomHint):
        widget.setWindowFlags((flags & ~Qt.WindowType.WindowStaysOnTopHint) | Qt.WindowType.WindowStaysOnBottomHint)
    if IS_WINDOWS:
        hwnd = window_native_id(widget)
        if hwnd:
            _win32_pin_desktop(hwnd, is_overlay=False)
    elif IS_LINUX and os.environ.get("QT_QPA_PLATFORM") != "offscreen":
        xid = window_native_id(widget)
        if xid:
            try:
                subprocess.run(
                    [
                        "xprop", "-id", str(int(xid)),
                        "-f", "_NET_WM_STATE", "32a",
                        "-set", "_NET_WM_STATE",
                        "_NET_WM_STATE_BELOW,_NET_WM_STATE_STICKY,_NET_WM_STATE_SKIP_TASKBAR,_NET_WM_STATE_SKIP_PAGER",
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=0.3,
                )
            except (OSError, subprocess.SubprocessError):
                pass


def window_native_id(widget):
    if widget is None:
        return None
    try:
        wid = widget.internalWinId()
        if wid:
            return int(wid)
    except Exception:
        pass
    return None


def _query_x11_props(xid):
    try:
        res = subprocess.run(
            ["xprop", "-id", str(int(xid)), "WM_CLASS", "_NET_WM_STATE", "WM_STATE", "_NET_WM_WINDOW_TYPE"],
            capture_output=True,
            text=True,
            timeout=0.4,
        )
        if res.returncode != 0:
            return set(), set(), "", set()
    except (OSError, subprocess.SubprocessError):
        return set(), set(), "", set()
    classes = set()
    states = set()
    wtypes = set()
    wm_state = ""
    for line in res.stdout.splitlines():
        if line.startswith("WM_CLASS"):
            classes.update(s.strip().lower() for s in re.findall(r'"([^"]*)"', line) if s.strip())
        elif line.startswith("_NET_WM_STATE"):
            rhs = line.split("=", 1)[1] if "=" in line else ""
            states.update(tok.strip() for tok in rhs.split(",") if tok.strip())
        elif line.startswith("_NET_WM_WINDOW_TYPE"):
            rhs = line.split("=", 1)[1] if "=" in line else ""
            wtypes.update(tok.strip() for tok in rhs.split(",") if tok.strip())
        elif "window state:" in line:
            wm_state = line.split(":", 1)[1].strip().lower()
    return classes, states, wm_state, wtypes


def _query_x11_geometry(xid):
    try:
        res = subprocess.run(
            ["xwininfo", "-id", str(int(xid))],
            capture_output=True,
            text=True,
            timeout=0.4,
        )
        if res.returncode != 0:
            return None
    except (OSError, subprocess.SubprocessError):
        return None
    vals = {}
    for line in res.stdout.splitlines():
        s = line.strip()
        if s.startswith("Absolute upper-left X:"):
            vals["x"] = int(s.split(":", 1)[1].strip())
        elif s.startswith("Absolute upper-left Y:"):
            vals["y"] = int(s.split(":", 1)[1].strip())
        elif s.startswith("Width:"):
            vals["w"] = int(s.split(":", 1)[1].strip())
        elif s.startswith("Height:"):
            vals["h"] = int(s.split(":", 1)[1].strip())
    if len(vals) == 4:
        return vals["x"], vals["y"], vals["w"], vals["h"]
    return None


def _list_x11_client_xids():
    try:
        res = subprocess.run(
            ["xprop", "-root", "_NET_CLIENT_LIST"],
            capture_output=True,
            text=True,
            timeout=0.4,
        )
        if res.returncode != 0:
            return []
        return [int(tok, 16) for tok in re.findall(r"0x[0-9a-fA-F]+", res.stdout)]
    except (OSError, subprocess.SubprocessError, ValueError):
        return []


def detect_external_desktop_widgets(own_xids=None, rect_cls=None, is_fullscreen_fn=None):
    if not IS_LINUX or os.environ.get("QT_QPA_PLATFORM") == "offscreen":
        return []
    own = set(own_xids or ())
    obstacles = []
    for xid in _list_x11_client_xids():
        if xid in own:
            continue
        classes, states, wm_state, wtypes = _query_x11_props(xid)
        if "_NET_WM_WINDOW_TYPE_DOCK" in wtypes:
            continue
        if classes & OWN_WIDGET_CLASSES:
            continue
        if wm_state in ("iconic", "withdrawn") or "_NET_WM_STATE_HIDDEN" in states:
            continue
        is_below = "_NET_WM_STATE_BELOW" in states
        is_desktop_type = "_NET_WM_WINDOW_TYPE_DESKTOP" in wtypes
        is_desktop_widget = is_below or is_desktop_type or bool(classes & DESKTOP_WIDGET_CLASSES)
        if not is_desktop_widget:
            continue
        geom = _query_x11_geometry(xid)
        if geom is None:
            continue
        x, y, w, h = geom
        if w < 16 or h < 16:
            continue
        r = rect_cls(x, y, w, h) if rect_cls else (x, y, w, h)
        if is_fullscreen_fn is not None and is_fullscreen_fn(r):
            continue
        obstacles.append(r)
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
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        if QDesktopServices.openUrl(QUrl(url)):
            return
    except Exception:
        pass
    webbrowser.open(url)


def install_signal_handlers(on_command):
    from PySide6.QtCore import QSocketNotifier

    if IS_LINUX:
        sig_to_cmd = {
            signal.SIGUSR1: "toggle",
            signal.SIGUSR2: "settings",
            signal.SIGHUP: "new",
            signal.SIGWINCH: "reload",
            signal.SIGTERM: "quit",
            signal.SIGINT: "quit",
        }
    else:
        sig_to_cmd = {}
        for name in ("SIGINT", "SIGTERM"):
            sig = getattr(signal, name, None)
            if sig is not None:
                sig_to_cmd[sig] = "quit"

    if not sig_to_cmd:
        return None

    if os.name == "posix":
        rsock, wsock = socket.socketpair()
        rsock.setblocking(False)
        wsock.setblocking(False)
        signal.set_wakeup_fd(wsock.fileno(), warn_on_full_buffer=False)
        for sig in sig_to_cmd:
            signal.signal(sig, lambda *_args: None)

        notifier = QSocketNotifier(rsock.fileno(), QSocketNotifier.Type.Read)

        def on_readable(_fd):
            try:
                data = rsock.recv(64)
            except OSError:
                return
            for b in data:
                cmd = sig_to_cmd.get(b)
                if cmd:
                    on_command(cmd)

        notifier.activated.connect(on_readable)
        notifier._keepalive = (rsock, wsock)
        return notifier

    for sig, cmd in sig_to_cmd.items():
        try:
            signal.signal(sig, lambda *_args, c=cmd: on_command(c))
        except (OSError, ValueError):
            pass
    return None


def _parse_windows_hotkey(accel):
    txt = str(accel or "").strip()
    if not txt:
        return 0, 0
    mods = 0
    key_part = ""
    cleaned = txt.replace("<", "").replace(">", "+")
    tokens = [t.strip() for t in cleaned.split("+") if t.strip()]
    for tok in tokens:
        low = tok.lower()
        if low in _HOTKEY_MOD_MAP:
            mods |= _HOTKEY_MOD_MAP[low]
        else:
            key_part = tok
    if not key_part:
        return 0, 0
    vk = 0
    upper = key_part.upper()
    if len(upper) == 1 and ("A" <= upper <= "Z" or "0" <= upper <= "9"):
        vk = ord(upper)
    elif upper.startswith("F") and upper[1:].isdigit():
        num = int(upper[1:])
        if 1 <= num <= 24:
            vk = 0x70 + num - 1
    elif upper == "SPACE":
        vk = 0x20
    if not vk:
        return 0, 0
    return mods, vk


class HotkeyManager:
    def __init__(self):
        self.bound_hotkey = None
        self.status = "off"
        self._win_filter = None
        self._hotkey_id = 1

    def suspend(self):
        if IS_WINDOWS and self.bound_hotkey:
            try:
                import ctypes
                ctypes.windll.user32.UnregisterHotKey(None, self._hotkey_id)
            except Exception:
                pass
            if self._win_filter is not None:
                try:
                    from PySide6.QtCore import QCoreApplication
                    app = QCoreApplication.instance()
                    if app is not None:
                        app.removeNativeEventFilter(self._win_filter)
                except Exception:
                    pass
                self._win_filter = None
        self.bound_hotkey = None

    def apply(self, key, callback):
        self.suspend()
        if not key:
            self.status = "off"
            return self.status
        if IS_WINDOWS:
            return self._apply_windows(key, callback)
        self.status = "unsupported"
        return self.status

    def _apply_windows(self, key, callback):
        mods, vk = _parse_windows_hotkey(key)
        if not vk:
            self.status = "failed"
            return self.status
        try:
            import ctypes
            from ctypes import wintypes
            from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication

            app = QCoreApplication.instance()
            if app is None:
                self.status = "failed"
                return self.status

            if not ctypes.windll.user32.RegisterHotKey(None, self._hotkey_id, mods | 0x4000, vk):
                self.status = "failed"
                return self.status

            hotkey_id = self._hotkey_id

            class _WinHotkeyFilter(QAbstractNativeEventFilter):
                def nativeEventFilter(self, event_type, message):
                    if event_type == b"windows_generic_MSG" or event_type == "windows_generic_MSG":
                        msg = wintypes.MSG.from_address(int(message))
                        if msg.message == 0x0312 and msg.wParam == hotkey_id:
                            callback()
                            return True, 0
                    return False, 0

            self._win_filter = _WinHotkeyFilter()
            app.installNativeEventFilter(self._win_filter)
            self.bound_hotkey = key
            self.status = "ok"
            return self.status
        except Exception:
            self.status = "failed"
            return self.status
