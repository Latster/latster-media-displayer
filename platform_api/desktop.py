import ctypes
import ctypes.util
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

_X11_MOD_MAP = {
    "ctrl": 1 << 2,
    "control": 1 << 2,
    "alt": 1 << 3,
    "shift": 1 << 0,
    "super": 1 << 6,
    "meta": 1 << 6,
    "win": 1 << 6,
}

_WIN_KEY_MAP = {
    "SPACE": 0x20,
    "RETURN": 0x0D,
    "ENTER": 0x0D,
    "TAB": 0x09,
    "BACKSPACE": 0x08,
    "ESC": 0x1B,
    "ESCAPE": 0x1B,
    "INS": 0x2D,
    "INSERT": 0x2D,
    "DEL": 0x2E,
    "DELETE": 0x2E,
    "HOME": 0x24,
    "END": 0x23,
    "PGUP": 0x21,
    "PAGEUP": 0x21,
    "PGDOWN": 0x22,
    "PGDN": 0x22,
    "PAGEDOWN": 0x22,
    "LEFT": 0x25,
    "UP": 0x26,
    "RIGHT": 0x27,
    "DOWN": 0x28,
    "-": 0xBD,
    "MINUS": 0xBD,
    "=": 0xBB,
    "EQUAL": 0xBB,
    "[": 0xDB,
    "BRACKETLEFT": 0xDB,
    "]": 0xDD,
    "BRACKETRIGHT": 0xDD,
    ";": 0xBA,
    "SEMICOLON": 0xBA,
    "'": 0xDE,
    "APOSTROPHE": 0xDE,
    ",": 0xBC,
    "COMMA": 0xBC,
    ".": 0xBE,
    "PERIOD": 0xBE,
    "/": 0xBF,
    "SLASH": 0xBF,
    "\\": 0xDC,
    "BACKSLASH": 0xDC,
    "`": 0xC0,
    "QUOTELEFT": 0xC0,
}

_X11_KEY_ALIASES = {
    "ENTER": "Return",
    "RETURN": "Return",
    "ESC": "Escape",
    "ESCAPE": "Escape",
    "INS": "Insert",
    "INSERT": "Insert",
    "DEL": "Delete",
    "DELETE": "Delete",
    "PGUP": "Page_Up",
    "PAGEUP": "Page_Up",
    "PGDOWN": "Page_Down",
    "PGDN": "Page_Down",
    "PAGEDOWN": "Page_Down",
    "LEFT": "Left",
    "UP": "Up",
    "RIGHT": "Right",
    "DOWN": "Down",
    "SPACE": "space",
    "TAB": "Tab",
    "BACKSPACE": "BackSpace",
    "HOME": "Home",
    "END": "End",
    "-": "minus",
    "=": "equal",
    "[": "bracketleft",
    "]": "bracketright",
    ";": "semicolon",
    "'": "apostrophe",
    ",": "comma",
    ".": "period",
    "/": "slash",
    "\\": "backslash",
    "`": "grave",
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
        user32 = ctypes.windll.user32
        gwl_exstyle = -20
        ws_ex_toolwindow = 0x00000080
        ws_ex_noactivate = 0x08000000
        style = user32.GetWindowLongW(hwnd, gwl_exstyle)
        if is_overlay:
            desired = style | ws_ex_toolwindow
            if desired != style:
                user32.SetWindowLongW(hwnd, gwl_exstyle, desired)
            user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002)
        else:
            desired = style | ws_ex_toolwindow | ws_ex_noactivate
            if desired != style:
                user32.SetWindowLongW(hwnd, gwl_exstyle, desired)
            user32.SetWindowPos(hwnd, 1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
    except Exception:
        pass


def apply_desktop_widget_hints(widget, is_overlay=False, wm_name=APP_NAME, wm_class="Latster Media Displayer"):
    from PySide6.QtCore import Qt

    flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
    if is_overlay:
        flags |= Qt.WindowType.WindowStaysOnTopHint
        if IS_LINUX and os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            flags |= Qt.WindowType.BypassWindowManagerHint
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
                        "_NET_WM_STATE_BELOW,_NET_WM_STATE_SKIP_TASKBAR,_NET_WM_STATE_SKIP_PAGER",
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=0.3,
                )
                subprocess.run(
                    [
                        "xprop", "-id", str(int(xid)),
                        "-f", "_NET_WM_DESKTOP", "32c",
                        "-set", "_NET_WM_DESKTOP", "4294967295",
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


def _list_x11_client_xids(prop="_NET_CLIENT_LIST"):
    try:
        res = subprocess.run(
            ["xprop", "-root", prop],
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
    for xid in _list_x11_client_xids("_NET_CLIENT_LIST"):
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


def _rects_overlap_raw(a, b):
    return a[0] < b[0] + b[2] and a[0] + a[2] > b[0] and a[1] < b[1] + b[3] and a[1] + a[3] > b[1]


def _rect_grid_covered(rect, blockers):
    if not blockers or rect[2] <= 0 or rect[3] <= 0:
        return False
    rx, ry, rw, rh = rect
    fracs = (0.1, 0.3, 0.5, 0.7, 0.9)
    covered = 0
    for fx in fracs:
        px = rx + rw * fx
        for fy in fracs:
            py = ry + rh * fy
            if any(bx <= px < bx + bw and by <= py < by + bh for bx, by, bw, bh in blockers):
                covered += 1
    return covered >= 22


def _compute_obscured_linux(targets, own):
    stack = _list_x11_client_xids("_NET_CLIENT_LIST_STACKING")
    if not stack:
        return set()
    blockers = {did: [] for did in targets}
    target_xids = {int(xid) for xid, _rect in targets.values() if xid}

    for xid in reversed(stack):
        if xid in own or xid in target_xids:
            continue
        geom = _query_x11_geometry(xid)
        if geom is None or geom[2] < 16 or geom[3] < 16:
            continue
        hit_dids = [did for did in targets if _rects_overlap_raw(targets[did][1], geom)]
        if not hit_dids:
            continue
        _classes, states, wm_state, wtypes = _query_x11_props(xid)
        if wm_state in ("iconic", "withdrawn") or "_NET_WM_STATE_HIDDEN" in states:
            continue
        if "_NET_WM_WINDOW_TYPE_DOCK" in wtypes or "_NET_WM_WINDOW_TYPE_DESKTOP" in wtypes:
            continue
        if "_NET_WM_STATE_BELOW" in states:
            continue
        for did in hit_dids:
            blockers[did].append(geom)

    return {did for did, (_xid, rect) in targets.items() if _rect_grid_covered(rect, blockers[did])}


def _compute_obscured_windows(targets, own):
    try:
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        dwmapi = getattr(ctypes.windll, "dwmapi", None)
        blockers = {did: [] for did in targets}
        finished = set()
        target_by_hwnd = {}
        for did, (hwnd, _rect) in targets.items():
            if hwnd:
                target_by_hwnd.setdefault(int(hwnd), []).append(did)

        rect_buf = wintypes.RECT()
        cloaked = wintypes.DWORD()
        enum_proc_t = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def _cb(hwnd, _lp):
            hid = int(hwnd)
            if hid in target_by_hwnd:
                finished.update(target_by_hwnd[hid])
                if len(finished) == len(targets):
                    return False
            if hid in own or not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
                return True
            if dwmapi is not None:
                cloaked.value = 0
                if dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked)) == 0:
                    if cloaked.value:
                        return True
            if not user32.GetWindowRect(hwnd, ctypes.byref(rect_buf)):
                return True
            bw = rect_buf.right - rect_buf.left
            bh = rect_buf.bottom - rect_buf.top
            if bw < 16 or bh < 16:
                return True
            geom = (rect_buf.left, rect_buf.top, bw, bh)
            for did in targets:
                if did not in finished and _rects_overlap_raw(targets[did][1], geom):
                    blockers[did].append(geom)
            return True

        cb = enum_proc_t(_cb)
        user32.EnumWindows(cb, 0)
        return {did for did, (_hwnd, rect) in targets.items() if _rect_grid_covered(rect, blockers[did])}
    except Exception:
        return set()


def compute_obscured_displays(targets, own_xids=None):
    if not targets or os.environ.get("QT_QPA_PLATFORM") == "offscreen":
        return set()
    own = set(int(x) for x in (own_xids or ()) if x)
    if IS_LINUX:
        return _compute_obscured_linux(targets, own)
    if IS_WINDOWS:
        return _compute_obscured_windows(targets, own)
    return set()


def resolve_autostart_exec(script_path, default_icon=""):
    if IS_LINUX and str(script_path).startswith("/opt/latster/") and os.path.isfile(SYSTEM_BIN):
        return SYSTEM_BIN, SYSTEM_ICON_NAME
    return script_path, default_icon


def _launcher_installed(apps_dir, script_path):
    if os.path.isfile(os.path.join(apps_dir, "latster.desktop")):
        return True
    if os.path.isfile("/usr/share/applications/latster.desktop"):
        return True
    if script_path:
        sibling = os.path.join(os.path.dirname(str(script_path)), "..", "latster-launcher", "latster.py")
        if os.path.isfile(sibling):
            return True
    return False


def ensure_desktop_entry(script_path, icon_file=""):
    if not IS_LINUX:
        return
    data_home = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    apps_dir = os.path.join(data_home, "applications")
    desktop_file = os.path.join(apps_dir, f"{APP_NAME}.desktop")
    launcher_present = _launcher_installed(apps_dir, script_path)

    if os.path.isfile(SYSTEM_DESKTOP_FILE):
        if not launcher_present:
            try:
                if os.path.isfile(desktop_file):
                    with open(desktop_file, encoding="utf-8") as f:
                        if "NoDisplay=true" in f.read():
                            os.remove(desktop_file)
                            subprocess.run(
                                ["update-desktop-database", apps_dir],
                                stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL,
                                timeout=2,
                            )
            except Exception:
                pass
            return
        exec_line = f"Exec={SYSTEM_BIN} %f"
        icon_val = SYSTEM_ICON_NAME
    else:
        target = str(script_path or "")
        if getattr(sys, "frozen", False) or (target and not target.endswith(".py")):
            exec_line = f'Exec="{target}" %f' if " " in target else f"Exec={target} %f"
        else:
            exec_line = f'Exec=python3 "{target}" %f'
        icon_val = icon_file or SYSTEM_ICON_NAME

    lines = [
        "[Desktop Entry]",
        "Type=Application",
        "Name=Latster Media Displayer",
        "Comment=Latster desktop media display widgets",
        exec_line,
        f"Icon={icon_val}",
        "Terminal=false",
        "Categories=Graphics;Utility;",
        "MimeType=application/x-latster;",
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


def shutdown_signal_handlers(notifier):
    if os.name == "posix":
        try:
            signal.set_wakeup_fd(-1)
        except (ValueError, OSError):
            pass
    if notifier is None:
        return
    try:
        notifier.setEnabled(False)
    except Exception:
        pass
    for s in getattr(notifier, "_keepalive", ()):
        try:
            s.close()
        except OSError:
            pass
    try:
        notifier._keepalive = ()
        notifier.deleteLater()
    except Exception:
        pass


def _parse_hotkey_spec(key):
    if not key:
        return set(), ""
    tokens = re.findall(r"<([^>]+)>|([^+<>]+)", str(key))
    mods = set()
    key_part = ""
    for bracketed, plain in tokens:
        tok = (bracketed or plain).strip()
        if not tok:
            continue
        low = tok.lower()
        if low in _HOTKEY_MOD_MAP:
            mods.add(low)
        else:
            key_part = tok
    return mods, key_part


def _parse_windows_hotkey(key):
    mods_set, key_part = _parse_hotkey_spec(key)
    if not key_part:
        return 0, 0
    mods = 0
    for m in mods_set:
        mods |= _HOTKEY_MOD_MAP[m]
    vk = 0
    upper = key_part.upper()
    if len(upper) == 1 and ("A" <= upper <= "Z" or "0" <= upper <= "9"):
        vk = ord(upper)
    elif upper.startswith("F") and upper[1:].isdigit():
        num = int(upper[1:])
        if 1 <= num <= 24:
            vk = 0x70 + num - 1
    elif upper in _WIN_KEY_MAP:
        vk = _WIN_KEY_MAP[upper]
    if not vk:
        return 0, 0
    return mods, vk


def _parse_x11_hotkey(key):
    mods_set, key_part = _parse_hotkey_spec(key)
    if not key_part:
        return 0, ""
    mods = 0
    for m in mods_set:
        mods |= _X11_MOD_MAP.get(m, 0)
    upper = key_part.upper()
    if len(key_part) == 1 and key_part.isalnum():
        sym_name = key_part.lower()
    elif upper.startswith("F") and upper[1:].isdigit():
        sym_name = upper
    elif upper in _X11_KEY_ALIASES:
        sym_name = _X11_KEY_ALIASES[upper]
    else:
        sym_name = key_part
    return mods, sym_name


class _X11KeyEvent(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_int),
        ("serial", ctypes.c_ulong),
        ("send_event", ctypes.c_int),
        ("display", ctypes.c_void_p),
        ("window", ctypes.c_ulong),
        ("root", ctypes.c_ulong),
        ("subwindow", ctypes.c_ulong),
        ("time", ctypes.c_ulong),
        ("x", ctypes.c_int),
        ("y", ctypes.c_int),
        ("x_root", ctypes.c_int),
        ("y_root", ctypes.c_int),
        ("state", ctypes.c_uint),
        ("keycode", ctypes.c_uint),
        ("same_screen", ctypes.c_int),
        ("_pad", ctypes.c_byte * 96),
    ]


class HotkeyManager:
    def __init__(self):
        self.bound_hotkey = None
        self.status = "off"
        self._win_filter = None
        self._hotkey_id = 1
        self._x11_state = None

    def suspend(self):
        if IS_WINDOWS and self.bound_hotkey:
            try:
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
        if self._x11_state is not None:
            lib, dpy, root, keycode, mods, notifier, _cb = self._x11_state
            self._x11_state = None
            try:
                notifier.setEnabled(False)
                notifier.deleteLater()
            except Exception:
                pass
            try:
                for extra in (0, 2, 16, 18):
                    lib.XUngrabKey(dpy, keycode, mods | extra, root)
                lib.XSync(dpy, False)
                lib.XCloseDisplay(dpy)
            except Exception:
                pass
        self.bound_hotkey = None

    def apply(self, key, callback):
        self.suspend()
        if not key:
            self.status = "off"
            return self.status
        if IS_WINDOWS:
            return self._apply_windows(key, callback)
        if IS_LINUX and not is_wayland() and os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            return self._apply_x11(key, callback)
        self.status = "unsupported"
        return self.status

    def _apply_windows(self, key, callback):
        mods, vk = _parse_windows_hotkey(key)
        if not vk:
            self.status = "failed"
            return self.status
        try:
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

    def _apply_x11(self, key, callback):
        mods, sym_name = _parse_x11_hotkey(key)
        if not sym_name:
            self.status = "failed"
            return self.status
        x11_path = ctypes.util.find_library("X11")
        if not x11_path:
            self.status = "unsupported"
            return self.status
        dpy = None
        lib = None
        try:
            from PySide6.QtCore import QCoreApplication, QSocketNotifier

            if QCoreApplication.instance() is None:
                self.status = "failed"
                return self.status

            lib = ctypes.CDLL(x11_path)
            lib.XOpenDisplay.argtypes = [ctypes.c_char_p]
            lib.XOpenDisplay.restype = ctypes.c_void_p
            lib.XCloseDisplay.argtypes = [ctypes.c_void_p]
            lib.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
            lib.XDefaultRootWindow.restype = ctypes.c_ulong
            lib.XStringToKeysym.argtypes = [ctypes.c_char_p]
            lib.XStringToKeysym.restype = ctypes.c_ulong
            lib.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
            lib.XKeysymToKeycode.restype = ctypes.c_uint
            lib.XGrabKey.argtypes = [
                ctypes.c_void_p, ctypes.c_int, ctypes.c_uint,
                ctypes.c_ulong, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            ]
            lib.XUngrabKey.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_uint, ctypes.c_ulong]
            lib.XConnectionNumber.argtypes = [ctypes.c_void_p]
            lib.XConnectionNumber.restype = ctypes.c_int
            lib.XPending.argtypes = [ctypes.c_void_p]
            lib.XPending.restype = ctypes.c_int
            lib.XNextEvent.argtypes = [ctypes.c_void_p, ctypes.POINTER(_X11KeyEvent)]
            lib.XSync.argtypes = [ctypes.c_void_p, ctypes.c_int]

            err_proc_t = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)
            lib.XSetErrorHandler.argtypes = [err_proc_t]
            lib.XSetErrorHandler.restype = ctypes.c_void_p

            dpy = lib.XOpenDisplay(None)
            if not dpy:
                self.status = "unsupported"
                return self.status

            keysym = lib.XStringToKeysym(sym_name.encode("ascii"))
            if not keysym:
                lib.XCloseDisplay(dpy)
                self.status = "failed"
                return self.status

            keycode = lib.XKeysymToKeycode(dpy, keysym)
            if not keycode:
                lib.XCloseDisplay(dpy)
                self.status = "failed"
                return self.status

            root = lib.XDefaultRootWindow(dpy)
            x11_err = [False]

            def _on_x11_err(_dpy, _evt):
                x11_err[0] = True
                return 0

            err_cb = err_proc_t(_on_x11_err)
            prev_handler = lib.XSetErrorHandler(err_cb)
            for extra in (0, 2, 16, 18):
                lib.XGrabKey(dpy, int(keycode), mods | extra, root, 0, 1, 1)
            lib.XSync(dpy, False)
            lib.XSetErrorHandler.argtypes = [ctypes.c_void_p]
            lib.XSetErrorHandler(prev_handler)

            if x11_err[0]:
                for extra in (0, 2, 16, 18):
                    lib.XUngrabKey(dpy, int(keycode), mods | extra, root)
                lib.XSync(dpy, False)
                lib.XCloseDisplay(dpy)
                self.status = "failed"
                return self.status

            fd = lib.XConnectionNumber(dpy)
            notifier = QSocketNotifier(fd, QSocketNotifier.Type.Read)
            ev = _X11KeyEvent()
            wanted_mods = mods & ~18

            def _on_x11_event(_fd):
                while lib.XPending(dpy) > 0:
                    lib.XNextEvent(dpy, ctypes.byref(ev))
                    if ev.type == 2 and ev.keycode == keycode and (ev.state & ~18) == wanted_mods:
                        callback()

            notifier.activated.connect(_on_x11_event)
            self._x11_state = (lib, dpy, root, int(keycode), mods, notifier, err_cb)
            self.bound_hotkey = key
            self.status = "ok"
            return self.status
        except Exception:
            if lib is not None and dpy:
                try:
                    lib.XCloseDisplay(dpy)
                except Exception:
                    pass
            self.status = "failed"
            return self.status
