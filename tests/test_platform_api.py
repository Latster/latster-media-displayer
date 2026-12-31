import json
import os
import plistlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from platform_api import autostart, desktop, paths, single_instance


def _posix_str(p):
    return str(p).replace("\\", "/")


class PlatformPathsTests(unittest.TestCase):
    def test_linux_xdg_paths(self):
        env = {
            "XDG_CONFIG_HOME": "/xdg/cfg",
            "XDG_DATA_HOME": "/xdg/data",
            "XDG_CACHE_HOME": "/xdg/cache",
            "XDG_RUNTIME_DIR": "/xdg/run",
        }
        with mock.patch.dict(os.environ, env, clear=False), \
             mock.patch.object(paths, "IS_WINDOWS", False), \
             mock.patch.object(paths, "IS_MACOS", False), \
             mock.patch.object(paths, "IS_LINUX", True):
            self.assertEqual(
                _posix_str(paths.config_dir("latster-media-displayer")),
                "/xdg/cfg/latster-media-displayer",
            )
            self.assertEqual(
                _posix_str(paths.data_dir("latster-media-displayer")),
                "/xdg/data/latster-media-displayer",
            )
            self.assertEqual(
                _posix_str(paths.cache_dir("latster-media-displayer")),
                "/xdg/cache/latster-media-displayer",
            )
            self.assertEqual(
                _posix_str(paths.runtime_dir("latster-media-displayer")),
                "/xdg/run",
            )
            self.assertEqual(
                _posix_str(paths.autostart_dir()),
                "/xdg/cfg/autostart",
            )

    def test_windows_paths(self):
        env = {"APPDATA": "/win/roaming", "LOCALAPPDATA": "/win/local"}
        with mock.patch.dict(os.environ, env, clear=False), \
             mock.patch.object(paths, "IS_WINDOWS", True), \
             mock.patch.object(paths, "IS_MACOS", False), \
             mock.patch.object(paths, "IS_LINUX", False):
            self.assertEqual(
                _posix_str(paths.config_dir("latster-media-displayer")),
                "/win/roaming/Latster/latster-media-displayer",
            )
            self.assertEqual(
                _posix_str(paths.data_dir("latster-media-displayer")),
                "/win/local/Latster/latster-media-displayer",
            )
            self.assertEqual(
                _posix_str(paths.cache_dir("latster-media-displayer")),
                "/win/local/Latster/latster-media-displayer/Cache",
            )

    def test_macos_paths(self):
        with mock.patch.object(paths, "IS_WINDOWS", False), \
             mock.patch.object(paths, "IS_MACOS", True), \
             mock.patch.object(paths, "IS_LINUX", False), \
             mock.patch("os.path.expanduser", return_value="/Users/alex"):
            self.assertEqual(
                _posix_str(paths.config_dir("latster-media-displayer")),
                "/Users/alex/Library/Application Support/Latster/latster-media-displayer",
            )
            self.assertEqual(
                _posix_str(paths.cache_dir("latster-media-displayer")),
                "/Users/alex/Library/Caches/Latster/latster-media-displayer",
            )
            self.assertEqual(
                _posix_str(paths.autostart_dir()),
                "/Users/alex/Library/LaunchAgents",
            )

    def test_frozen_asset_resolution(self):
        with tempfile.TemporaryDirectory() as tmp:
            assets_dir = os.path.join(tmp, "assets")
            os.makedirs(assets_dir)
            logo = os.path.join(assets_dir, "latster_logo.png")
            with open(logo, "wb") as f:
                f.write(b"PNG")
            with mock.patch.object(sys, "frozen", True, create=True), \
                 mock.patch.object(sys, "_MEIPASS", tmp, create=True):
                self.assertEqual(paths.asset_path("latster_logo.png"), logo)
                self.assertEqual(paths.assets_dir(), assets_dir)


class AutostartTests(unittest.TestCase):
    def test_linux_autostart_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": tmp}, clear=False), \
                 mock.patch.object(autostart, "IS_WINDOWS", False), \
                 mock.patch.object(autostart, "IS_MACOS", False), \
                 mock.patch.object(paths, "IS_WINDOWS", False), \
                 mock.patch.object(paths, "IS_MACOS", False), \
                 mock.patch.object(paths, "IS_LINUX", True):
                self.assertFalse(autostart.is_autostart_enabled("latster-media-displayer"))
                ok = autostart.set_autostart(True, "/opt/latster/latster-media-displayer/latster-media-displayer.py", "latster")
                self.assertTrue(ok)
                self.assertTrue(autostart.is_autostart_enabled("latster-media-displayer"))
                with open(autostart.autostart_path("latster-media-displayer"), encoding="utf-8") as f:
                    content = f.read()
                self.assertIn("--background", content)
                self.assertTrue(autostart.set_autostart(False, "/opt/x.py"))
                self.assertFalse(autostart.is_autostart_enabled("latster-media-displayer"))

    def test_macos_autostart_plist(self):
        with tempfile.TemporaryDirectory() as tmp:
            plist_path = os.path.join(tmp, "com.latster.latster-media-displayer.plist")
            with mock.patch.object(autostart, "IS_WINDOWS", False), \
                 mock.patch.object(autostart, "IS_MACOS", True), \
                 mock.patch.object(autostart, "autostart_path", return_value=plist_path):
                self.assertTrue(autostart.set_autostart(True, "/Applications/Latster.py"))
                with open(plist_path, "rb") as f:
                    data = plistlib.load(f)
                self.assertTrue(data["RunAtLoad"])
                self.assertIn("--background", data["ProgramArguments"])
                self.assertTrue(autostart.set_autostart(False, "/Applications/Latster.py"))
                self.assertFalse(os.path.exists(plist_path))


class SingleInstanceTests(unittest.TestCase):
    def test_ipc_roundtrip_and_stale_cleanup(self):
        with tempfile.TemporaryDirectory() as tmp:
            lock_p = os.path.join(tmp, "app.ipc.json")
            pid_p = os.path.join(tmp, "app.pid")
            received = []
            with mock.patch.object(single_instance, "lock_file_path", return_value=lock_p), \
                 mock.patch.object(single_instance, "legacy_pid_file_path", return_value=pid_p), \
                 mock.patch.object(os, "getpid", return_value=999999):
                srv = single_instance.SingleInstanceServer(
                    "latster-media-displayer",
                    on_command=lambda cmd: received.append(cmd),
                )
                port = srv.start()
                self.assertGreater(port, 0)
            try:
                with mock.patch.object(single_instance, "lock_file_path", return_value=lock_p):
                    for cmd in ("toggle", "settings", "new", "reload", "quit"):
                        self.assertTrue(single_instance.send_command(cmd, "latster-media-displayer"))
                try:
                    from PySide6.QtCore import QCoreApplication
                    app = QCoreApplication.instance()
                    if app is not None:
                        app.processEvents()
                except Exception:
                    pass
                self.assertEqual(received, ["toggle", "settings", "new", "reload", "quit"])
            finally:
                with mock.patch.object(os, "getpid", return_value=999999):
                    srv.stop()
            self.assertFalse(os.path.exists(lock_p))

            with open(lock_p, "w", encoding="utf-8") as f:
                json.dump({"port": 59999, "token": "bad", "pid": 888888}, f)
            with mock.patch.object(single_instance, "lock_file_path", return_value=lock_p):
                self.assertFalse(single_instance.send_command("toggle", "latster-media-displayer", timeout=0.2))
            self.assertFalse(os.path.exists(lock_p))


class DesktopHelpersTests(unittest.TestCase):
    def test_non_linux_helpers_safe(self):
        with mock.patch.object(desktop, "IS_LINUX", False), \
             mock.patch.object(desktop, "IS_WINDOWS", False):
            self.assertFalse(desktop.is_wayland())
            self.assertEqual(desktop.detect_external_desktop_widgets(), [])
            hk = desktop.HotkeyManager()
            self.assertEqual(hk.apply("<Control><Alt>d", lambda: None), "unsupported")

        with mock.patch.object(desktop, "IS_LINUX", False), \
             mock.patch.object(desktop, "IS_WINDOWS", True):
            hk_win = desktop.HotkeyManager()
            status = hk_win.apply("<Control><Alt>d", lambda: None)
            self.assertIn(status, ("ok", "failed"))
            hk_win.suspend()

    def test_linux_autostart_respects_system_bin_when_frozen(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": tmp}, clear=False), \
                 mock.patch.object(autostart, "IS_WINDOWS", False), \
                 mock.patch.object(autostart, "IS_MACOS", False), \
                 mock.patch.object(paths, "IS_WINDOWS", False), \
                 mock.patch.object(paths, "IS_MACOS", False), \
                 mock.patch.object(paths, "IS_LINUX", True), \
                 mock.patch.object(sys, "frozen", True, create=True), \
                 mock.patch.object(sys, "executable", "/opt/latster/latster-media-displayer/latster-media-displayer"):
                ok = autostart.set_autostart(True, "/usr/bin/latster-media-displayer", "latster-media-displayer")
                self.assertTrue(ok)
                with open(autostart.autostart_path("latster-media-displayer"), encoding="utf-8") as f:
                    content = f.read()
                self.assertIn("Exec=/usr/bin/latster-media-displayer --background", content)

    def test_ensure_desktop_entry_nodisplay_with_launcher(self):
        with tempfile.TemporaryDirectory() as tmp:
            apps = os.path.join(tmp, "applications")
            os.makedirs(apps)
            with open(os.path.join(apps, "latster.desktop"), "w", encoding="utf-8") as f:
                f.write("[Desktop Entry]\nName=Latster\n")
            with mock.patch.dict(os.environ, {"XDG_DATA_HOME": tmp}, clear=False), \
                 mock.patch.object(desktop, "IS_LINUX", True), \
                 mock.patch.object(desktop, "SYSTEM_DESKTOP_FILE", os.path.join(tmp, "missing.desktop")):
                desktop.ensure_desktop_entry("/tmp/latster-media-displayer.py", "/tmp/logo.png")
                df = os.path.join(apps, "latster-media-displayer.desktop")
                self.assertTrue(os.path.isfile(df))
                with open(df, encoding="utf-8") as f:
                    content = f.read()
                self.assertIn("NoDisplay=true", content)
                self.assertIn("StartupWMClass=latster-media-displayer", content)
                self.assertIn("%f", content)

    def test_parse_windows_hotkey_and_occlusion_grid(self):
        mods, vk = desktop._parse_windows_hotkey("Ctrl+Shift+PgUp")
        self.assertEqual(mods, 0x0002 | 0x0004)
        self.assertEqual(vk, 0x21)
        self.assertTrue(desktop._rect_grid_covered((100, 100, 200, 200), [(0, 0, 500, 500)]))
        self.assertTrue(
            desktop._rect_grid_covered((100, 100, 200, 200), [(100, 100, 100, 200), (200, 100, 100, 200)])
        )
        self.assertFalse(desktop._rect_grid_covered((100, 100, 200, 200), [(100, 100, 50, 50)]))

        with mock.patch.object(desktop, "_list_x11_client_xids", return_value=[101, 202]), \
             mock.patch.object(desktop, "_query_x11_geometry", return_value=(50, 50, 400, 400)), \
             mock.patch.object(desktop, "_query_x11_props", return_value=({"latster-media-displayer"}, set(), "normal", {"_NET_WM_WINDOW_TYPE_NORMAL"})):
            obscured = desktop._compute_obscured_linux({"d1": (101, (100, 100, 200, 200))}, {101})
            self.assertEqual(obscured, {"d1"})


if __name__ == "__main__":
    unittest.main()
