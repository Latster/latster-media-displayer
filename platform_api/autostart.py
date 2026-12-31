import os
import plistlib
import sys

from .paths import APP_NAME, IS_MACOS, IS_WINDOWS, autostart_dir

WINDOWS_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
WINDOWS_VALUE_NAME = "LatsterMediaDisplayer"


def autostart_path(app_name=APP_NAME):
    if IS_WINDOWS:
        return f"HKCU\\{WINDOWS_RUN_KEY}\\{WINDOWS_VALUE_NAME}"
    if IS_MACOS:
        return os.path.join(autostart_dir(), f"com.latster.{app_name}.plist")
    return os.path.join(autostart_dir(), f"{app_name}.desktop")


def is_autostart_enabled(app_name=APP_NAME):
    if IS_WINDOWS:
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, WINDOWS_RUN_KEY, 0, winreg.KEY_READ) as key:
                winreg.QueryValueEx(key, WINDOWS_VALUE_NAME)
                return True
        except Exception:
            return False
    return os.path.isfile(autostart_path(app_name))


def _windows_autostart_command(script_path):
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --background'
    py_exe = sys.executable
    if py_exe.lower().endswith("python.exe"):
        pythonw = py_exe[:-10] + "pythonw.exe"
        if os.path.isfile(pythonw):
            py_exe = pythonw
    if str(script_path).endswith(".py"):
        return f'"{py_exe}" "{script_path}" --background'
    return f'"{script_path}" --background'


def _set_windows_autostart(enabled, script_path):
    try:
        import winreg
    except ImportError:
        return False
    try:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, WINDOWS_RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if not enabled:
                try:
                    winreg.DeleteValue(key, WINDOWS_VALUE_NAME)
                except FileNotFoundError:
                    pass
                return True
            cmd = _windows_autostart_command(script_path)
            winreg.SetValueEx(key, WINDOWS_VALUE_NAME, 0, winreg.REG_SZ, cmd)
            return True
    except OSError:
        return False


def _set_macos_autostart(enabled, script_path, app_name):
    path = autostart_path(app_name)
    if not enabled:
        try:
            if os.path.exists(path):
                os.remove(path)
            return True
        except OSError:
            return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if getattr(sys, "frozen", False):
        args = [sys.executable, "--background"]
    elif str(script_path).endswith(".py"):
        args = [sys.executable, script_path, "--background"]
    else:
        args = [script_path, "--background"]
    payload = {
        "Label": f"com.latster.{app_name}",
        "ProgramArguments": args,
        "RunAtLoad": True,
    }
    tmp = path + ".tmp"
    try:
        with open(tmp, "wb") as f:
            plistlib.dump(payload, f)
        os.replace(tmp, path)
        return True
    except OSError:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        return False


def _set_linux_autostart(enabled, script_path, icon_path, app_name):
    path = autostart_path(app_name)
    if not enabled:
        try:
            if os.path.exists(path):
                os.remove(path)
            return True
        except OSError:
            return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    target = str(script_path or "")
    if target.endswith(".py"):
        exec_line = f'Exec=python3 "{target}" --background'
    elif target:
        exec_line = f'Exec="{target}" --background' if " " in target else f"Exec={target} --background"
    elif getattr(sys, "frozen", False):
        exe = sys.executable
        exec_line = f'Exec="{exe}" --background' if " " in exe else f"Exec={exe} --background"
    else:
        exec_line = f'Exec=python3 "{script_path}" --background'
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


def set_autostart(enabled, script_path, icon_path="", app_name=APP_NAME):
    if IS_WINDOWS:
        return _set_windows_autostart(enabled, script_path)
    if IS_MACOS:
        return _set_macos_autostart(enabled, script_path, app_name)
    return _set_linux_autostart(enabled, script_path, icon_path, app_name)
