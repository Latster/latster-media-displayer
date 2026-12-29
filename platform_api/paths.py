import os
import sys
import tempfile

APP_NAME = "latster-media-displayer"
IS_WINDOWS = sys.platform.startswith("win")
IS_MACOS = sys.platform == "darwin"
IS_LINUX = sys.platform.startswith("linux")

_DEFAULT_ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))


def app_root_dir(anchor_file=None):
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass and os.path.isdir(meipass):
            return meipass
        return os.path.dirname(os.path.realpath(sys.executable))
    if anchor_file:
        return os.path.dirname(os.path.realpath(anchor_file))
    return _DEFAULT_ROOT


def assets_dir(anchor_file=None):
    found = asset_path("latster_logo.png", anchor_file=anchor_file)
    if found:
        return os.path.dirname(found)
    return os.path.join(app_root_dir(anchor_file), "assets")


def asset_path(filename, anchor_file=None):
    roots = []
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            roots.append(meipass)
        roots.append(os.path.dirname(os.path.realpath(sys.executable)))
    if anchor_file:
        roots.append(os.path.dirname(os.path.realpath(anchor_file)))
    roots.append(_DEFAULT_ROOT)
    seen = set()
    for root in roots:
        if not root or root in seen:
            continue
        seen.add(root)
        for candidate in (os.path.join(root, "assets", filename), os.path.join(root, filename)):
            if os.path.isfile(candidate):
                return candidate
    return None


def config_dir(app_name=APP_NAME):
    if IS_WINDOWS:
        base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Roaming")
        return os.path.join(base, "Latster", app_name)
    if IS_MACOS:
        return os.path.join(os.path.expanduser("~"), "Library", "Application Support", "Latster", app_name)
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, app_name)


def data_dir(app_name=APP_NAME):
    if IS_WINDOWS:
        base = (
            os.environ.get("LOCALAPPDATA")
            or os.environ.get("APPDATA")
            or os.path.join(os.path.expanduser("~"), "AppData", "Local")
        )
        return os.path.join(base, "Latster", app_name)
    if IS_MACOS:
        return os.path.join(os.path.expanduser("~"), "Library", "Application Support", "Latster", app_name)
    base = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, app_name)


def cache_dir(app_name=APP_NAME):
    if IS_WINDOWS:
        base = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
        return os.path.join(base, "Latster", app_name, "Cache")
    if IS_MACOS:
        return os.path.join(os.path.expanduser("~"), "Library", "Caches", "Latster", app_name)
    base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(base, app_name)


def runtime_dir(app_name=APP_NAME):
    if IS_LINUX:
        return os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()
    return os.path.join(cache_dir(app_name), "run")


def lock_file_path(app_name=APP_NAME):
    return os.path.join(runtime_dir(app_name), f"{app_name}.ipc.json")


def legacy_pid_file_path(app_name=APP_NAME):
    return os.path.join(runtime_dir(app_name), f"{app_name}.pid")


def config_path(app_name=APP_NAME):
    return os.path.join(config_dir(app_name), "config.json")


def packs_dir(app_name=APP_NAME):
    return os.path.join(data_dir(app_name), "packs")


def backups_dir(app_name=APP_NAME):
    return os.path.join(config_dir(app_name), "backups")


def autostart_dir():
    if IS_WINDOWS:
        return ""
    if IS_MACOS:
        return os.path.join(os.path.expanduser("~"), "Library", "LaunchAgents")
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "autostart")
