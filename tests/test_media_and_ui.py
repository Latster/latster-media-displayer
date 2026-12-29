import importlib.util
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from PIL import Image
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from media_core.bounds import Rect, resolve_creation_drag, resolve_move, resolve_resize
from media_core.media import StreamingPilAnimationMedia, list_folder_images, load_media


def _ensure_qt_app():
    app = QApplication.instance()
    if app is None:
        app = QApplication(["latster-test"])
    return app


class MediaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_static_raster_and_svg_fit_modes(self):
        png_path = os.path.join(self.root, "photo.png")
        Image.new("RGB", (160, 80), (210, 40, 40)).save(png_path)
        for mode in ("cover", "contain", "stretch", "center"):
            m = load_media(png_path, 120, 90, mode)
            self.assertIsNotNone(m)
            self.assertFalse(m.is_animated)
            img = m.current_image()
            self.assertIsNotNone(img)
            self.assertEqual(img.width(), 120)
            self.assertEqual(img.height(), 90)
            m.release()

        svg_path = os.path.join(self.root, "badge.svg")
        with open(svg_path, "w", encoding="utf-8") as f:
            f.write('<svg xmlns="http://www.w3.org/2000/svg" width="40" height="40"><rect width="40" height="40" fill="#e03131"/></svg>')
        sm = load_media(svg_path, 100, 100, "contain")
        self.assertIsNotNone(sm)
        self.assertEqual(sm.current_image().width(), 100)
        self.assertEqual(sm.current_image().height(), 100)
        sm.release()

    def test_gif_webp_animation_and_folder_sorting(self):
        img_dir = os.path.join(self.root, "slides")
        os.makedirs(img_dir)
        for name in ("img10.png", "img2.jpg", "img1.webp", ".hidden.png"):
            Image.new("RGB", (48, 36), (120, 30, 30)).save(os.path.join(img_dir, name))
        listed = [os.path.basename(p) for p in list_folder_images(img_dir)]
        self.assertEqual(listed, ["img1.webp", "img2.jpg", "img10.png"])

        gif_path = os.path.join(self.root, "anim.gif")
        Image.new("RGB", (40, 40), (255, 0, 0)).save(
            gif_path, save_all=True, append_images=[Image.new("RGB", (40, 40), (0, 255, 0))], duration=80, loop=0
        )
        gm = load_media(gif_path, 96, 72, "cover")
        self.assertIsNotNone(gm)
        self.assertTrue(gm.is_animated)
        self.assertGreaterEqual(gm.next_delay_ms(), 33)
        self.assertTrue(gm.advance())
        gm.release()

        webp_path = os.path.join(self.root, "anim.webp")
        Image.new("RGB", (40, 40), (0, 0, 255)).save(
            webp_path, save_all=True, append_images=[Image.new("RGB", (40, 40), (255, 255, 0))], duration=90, loop=0
        )
        stream = StreamingPilAnimationMedia(webp_path, 96, 72, "cover")
        self.assertTrue(stream.is_animated)
        self.assertIsNotNone(stream.current_image())
        self.assertTrue(stream.advance())
        stream.release()


class QtUiSmokeTests(unittest.TestCase):
    def test_app_windows_and_pack_lifecycle(self):
        qt_app = _ensure_qt_app()
        root_dir = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
        spec = importlib.util.spec_from_file_location("lmd_qt_main", os.path.join(root_dir, "latster-media-displayer.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        with tempfile.TemporaryDirectory() as raw_tmp:
            tmp = os.path.realpath(raw_tmp)
            cfg = os.path.join(tmp, "cfg")
            data = os.path.join(tmp, "data")
            run = os.path.join(tmp, "run")
            os.makedirs(cfg)
            os.makedirs(data)
            os.makedirs(run)
            env_keys = ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_RUNTIME_DIR", "APPDATA", "LOCALAPPDATA")
            old_env = {k: os.environ.get(k) for k in env_keys}
            os.environ["XDG_CONFIG_HOME"] = cfg
            os.environ["XDG_DATA_HOME"] = data
            os.environ["XDG_RUNTIME_DIR"] = run
            os.environ["APPDATA"] = cfg
            os.environ["LOCALAPPDATA"] = data
            try:
                img_path = os.path.join(tmp, "pic.png")
                Image.new("RGB", (80, 60), (200, 40, 40)).save(img_path)

                app = mod.LatsterMediaDisplayerApp(qt_app, open_settings_on_start=True, open_new_on_start=False)
                app.open_settings()
                self.assertIsNotNone(app.settings_win)

                did = app.create_display(Rect(80, 80, 200, 150), 0)
                app.update_display(did, {"source_type": "file", "source_path": img_path}, reload_media_needed=True)
                self.assertIn(did, app.windows)

                app.start_new_display_overlay()
                self.assertIsNotNone(app.overlay_win)
                app.overlay_win._cancel()
                self.assertIsNone(app.overlay_win)

                pack_path = os.path.join(tmp, "smoke.latster")
                out, warnings = app.export_pack(pack_path, "Smoke Pack", "CI")
                self.assertEqual(out, pack_path)
                self.assertEqual(warnings, [])

                app.remove_display(did)
                self.assertEqual(len(app.windows), 0)
                app.import_pack(pack_path)
                self.assertEqual(len(app.windows), 1)
                app.revert_last_pack()
                self.assertEqual(len(app.windows), 0)

                QTimer.singleShot(50, app.quit)
                qt_app.exec()
            finally:
                for k, v in old_env.items():
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v

    def test_bounds_helpers(self):
        bound = Rect(0, 29, 1920, 1051)
        obs = [Rect(500, 300, 200, 200)]
        self.assertEqual(resolve_move(Rect(550, 350, 100, 100), Rect(350, 350, 100, 100), bound, obs), Rect(400, 350, 100, 100))
        self.assertEqual(resolve_resize(Rect(300, 350, 300, 100), Rect(300, 350, 150, 100), (False, True, False, False), bound, obs), Rect(300, 350, 200, 100))
        self.assertEqual(resolve_creation_drag(300, 350, 650, 450, bound, obs), Rect(300, 350, 200, 100))

    def test_ensure_stdio_handles_none_streams(self):
        root_dir = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
        spec = importlib.util.spec_from_file_location("lmd_stdio", os.path.join(root_dir, "latster-media-displayer.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        orig_out, orig_err = sys.stdout, sys.stderr
        try:
            sys.stdout = None
            sys.stderr = None
            mod._ensure_stdio()
            self.assertIsNotNone(sys.stdout)
            self.assertIsNotNone(sys.stderr)
            print("stdio guard ok")
        finally:
            if sys.stdout is not None and sys.stdout is not orig_out:
                sys.stdout.close()
            if sys.stderr is not None and sys.stderr is not orig_err:
                sys.stderr.close()
            sys.stdout = orig_out
            sys.stderr = orig_err


if __name__ == "__main__":
    unittest.main()
