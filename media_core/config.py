import json
import os
import uuid

APP_NAME = "latster-media-displayer"
FIT_MODES = ("cover", "contain", "stretch", "center")
SOURCE_TYPES = ("none", "file", "folder")

RANGES = {
    "width": (64, 7680),
    "height": (64, 4320),
    "x": (-20000, 20000),
    "y": (-20000, 20000),
    "monitor": (-1, 15),
    "corner_radius": (0, 240),
    "interval_minutes": (0, 1440),
    "interval_seconds": (0, 59),
}

GLOBAL_DEFAULTS = {
    "displays": [],
    "default_fit_mode": "cover",
    "default_corner_radius": 16,
    "default_interval_minutes": 1,
    "default_interval_seconds": 0,
    "autostart": False,
    "pause_when_obscured": True,
    "hotkey": "",
}


def _config_dir():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, APP_NAME)


def data_dir():
    base = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, APP_NAME)


def packs_dir():
    return os.path.join(data_dir(), "packs")


def backups_dir():
    return os.path.join(_config_dir(), "backups")


def config_path():
    return os.path.join(_config_dir(), "config.json")


def autostart_path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "autostart", f"{APP_NAME}.desktop")


def is_autostart_enabled():
    return os.path.isfile(autostart_path())


def set_autostart(enabled, script_path, icon_path=""):
    path = autostart_path()
    if not enabled:
        try:
            if os.path.exists(path):
                os.remove(path)
            return True
        except OSError:
            return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    exec_line = (
        f'Exec=python3 "{script_path}" --background'
        if str(script_path).endswith(".py")
        else f'Exec="{script_path}" --background'
    )
    lines = [
        "[Desktop Entry]",
        "Type=Application",
        "Name=Latster Media Displayer",
        "Comment=Desktop media display widgets",
        exec_line,
        f"Icon={icon_path}" if icon_path else "",
        "Terminal=false",
        "X-GNOME-Autostart-enabled=true",
    ]
    content = "\n".join(line for line in lines if line) + "\n"
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(content)
        os.replace(tmp, path)
        return True
    except OSError:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        return False


def _clamp_int(val, lo, hi, fallback):
    try:
        v = int(round(float(val)))
        return max(lo, min(hi, v))
    except (TypeError, ValueError):
        return fallback


def default_display(index=1, x=100, y=100, width=320, height=220, monitor=-1,
                    fit_mode="cover", corner_radius=16, interval_minutes=1, interval_seconds=0):
    return {
        "id": uuid.uuid4().hex[:8],
        "name": f"Display {index}",
        "x": int(x),
        "y": int(y),
        "width": int(width),
        "height": int(height),
        "monitor": int(monitor),
        "source_type": "none",
        "source_path": "",
        "fit_mode": fit_mode if fit_mode in FIT_MODES else "cover",
        "corner_radius": _clamp_int(corner_radius, *RANGES["corner_radius"], 16),
        "interval_minutes": _clamp_int(interval_minutes, *RANGES["interval_minutes"], 1),
        "interval_seconds": _clamp_int(interval_seconds, *RANGES["interval_seconds"], 0),
        "locked": False,
        "visible": True,
    }


def sanitize_display(raw, index=1):
    base = default_display(index=index)
    if not isinstance(raw, dict):
        return base
    out = dict(base)
    raw_id = raw.get("id")
    if isinstance(raw_id, str) and raw_id.strip():
        out["id"] = raw_id.strip()[:32]
    raw_name = raw.get("name")
    if isinstance(raw_name, str) and raw_name.strip():
        out["name"] = raw_name.strip()[:64]
    for key in ("x", "y", "width", "height", "monitor", "corner_radius", "interval_minutes", "interval_seconds"):
        lo, hi = RANGES[key]
        out[key] = _clamp_int(raw.get(key), lo, hi, base[key])
    if out["interval_minutes"] == 0 and out["interval_seconds"] == 0:
        out["interval_seconds"] = 5
    src_type = raw.get("source_type")
    out["source_type"] = src_type if src_type in SOURCE_TYPES else "none"
    src_path = raw.get("source_path")
    out["source_path"] = src_path if isinstance(src_path, str) else ""
    if not out["source_path"]:
        out["source_type"] = "none"
    fit = raw.get("fit_mode")
    out["fit_mode"] = fit if fit in FIT_MODES else "cover"
    for key in ("locked", "visible"):
        val = raw.get(key)
        if isinstance(val, bool):
            out[key] = val
    return out


def total_interval_seconds(disp):
    mins = _clamp_int(disp.get("interval_minutes"), *RANGES["interval_minutes"], 1)
    secs = _clamp_int(disp.get("interval_seconds"), *RANGES["interval_seconds"], 0)
    return max(1, mins * 60 + secs)


def sanitize_config(raw):
    out = dict(GLOBAL_DEFAULTS)
    if not isinstance(raw, dict):
        raw = {}
    fit = raw.get("default_fit_mode")
    if fit in FIT_MODES:
        out["default_fit_mode"] = fit
    for key in ("default_corner_radius", "default_interval_minutes", "default_interval_seconds"):
        map_key = key.replace("default_", "")
        lo, hi = RANGES[map_key]
        out[key] = _clamp_int(raw.get(key), lo, hi, GLOBAL_DEFAULTS[key])
    if out["default_interval_minutes"] == 0 and out["default_interval_seconds"] == 0:
        out["default_interval_seconds"] = 5
    for key in ("autostart", "pause_when_obscured"):
        val = raw.get(key)
        if isinstance(val, bool):
            out[key] = val
    hk = raw.get("hotkey")
    out["hotkey"] = hk if isinstance(hk, str) else ""
    raw_displays = raw.get("displays")
    displays = []
    seen_ids = set()
    if isinstance(raw_displays, list):
        for idx, item in enumerate(raw_displays, start=1):
            d = sanitize_display(item, idx)
            while d["id"] in seen_ids:
                d["id"] = uuid.uuid4().hex[:8]
            seen_ids.add(d["id"])
            displays.append(d)
    out["displays"] = displays
    return out


def load_config():
    try:
        with open(config_path(), encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError):
        raw = {}
    cfg = sanitize_config(raw)
    if is_autostart_enabled():
        cfg["autostart"] = True
    return cfg


def save_config(cfg):
    clean = sanitize_config(cfg)
    path = config_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(clean, f, indent=2)
            f.write("\n")
        os.replace(tmp, path)
        return True
    except OSError:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        return False
