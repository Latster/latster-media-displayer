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
from media_core.media import CachedAnimationMedia, StreamingPilAnimationMedia, list_folder_images, load_media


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

    def test_exif_qimage_fallback_and_center_crop(self):
        _ensure_qt_app()
        rot_jpg = os.path.join(self.root, "rot.jpg")
        img = Image.new("RGB", (200, 100), (220, 40, 40))
        exif = img.getexif()
        exif[274] = 6
        img.save(rot_jpg, exif=exif)

        from unittest import mock
        from media_core import media as media_mod
        with mock.patch.object(media_mod, "Image", None):
            m = load_media(rot_jpg, 50, 100, "contain")
            self.assertIsNotNone(m)
            q = m.current_image()
            self.assertEqual((q.width(), q.height()), (50, 100))
            m.release()

        big_png = os.path.join(self.root, "big.png")
        Image.new("RGB", (800, 600), (10, 120, 200)).save(big_png)
        cm = load_media(big_png, 120, 90, "center")
        self.assertEqual((cm.current_image().width(), cm.current_image().height()), (120, 90))
        cm.release()

    def test_cached_animation_single_pixmap(self):
        _ensure_qt_app()
        from PySide6.QtGui import QImage
        f0 = QImage(32, 32, QImage.Format.Format_ARGB32_Premultiplied)
        f1 = QImage(32, 32, QImage.Format.Format_ARGB32_Premultiplied)
        cam = CachedAnimationMedia("a.gif", [f0, f1], [80, 80])
        p0 = cam.current_pixmap()
        self.assertIsNotNone(p0)
        self.assertEqual(cam._cached_index, 0)
        cam.advance()
        p1 = cam.current_pixmap()
        self.assertIsNotNone(p1)
        self.assertEqual(cam._cached_index, 1)
        cam.release()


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
                qt_app.processEvents()
                btns = app.settings_win.nav_buttons
                self.assertEqual(len(btns), 4)
                for i, btn in enumerate(btns):
                    self.assertGreaterEqual(btn.height(), 32)
                    if i > 0:
                        prev = btns[i - 1]
                        self.assertGreaterEqual(btn.y(), prev.y() + prev.height())
                btns[2].click()
                self.assertEqual(app.settings_win.stack.currentIndex(), 2)
                btns[0].click()
                self.assertEqual(app.settings_win.stack.currentIndex(), 0)
                self.assertFalse(app.settings_win.spin_w.keyboardTracking())
                self.assertFalse(app.settings_win.spin_h.keyboardTracking())
                self.assertFalse(app.settings_win.spin_radius.keyboardTracking())
                self.assertFalse(app.settings_win.spin_secs.keyboardTracking())
                self.assertFalse(app.settings_win.spin_def_secs.keyboardTracking())

                did = app.create_display(Rect(80, 80, 220, 160), 0)
                w1 = app.windows[did]
                for btn in (w1.btn_attach, w1.btn_settings, w1.btn_lock, w1.btn_close):
                    self.assertEqual(btn.text(), "")
                    self.assertFalse(btn.icon().isNull())
                self.assertEqual(w1.btn_lock.property("locked"), "false")
                app.toggle_lock_display(did)
                self.assertEqual(w1.btn_lock.property("locked"), "true")
                self.assertFalse(w1.btn_lock.icon().isNull())
                self.assertFalse(w1.empty_box.isVisible())
                self.assertTrue(w1.mini_attach.isVisible())
                self.assertGreaterEqual(w1.mini_attach.x(), 12)
                self.assertLessEqual(w1.mini_attach.x() + w1.mini_attach.width(), w1.width() - 12)

                app.update_display(did, {"width": 420, "height": 260})
                qt_app.processEvents()
                self.assertTrue(w1.empty_box.isVisible())
                self.assertGreaterEqual(w1.empty_box.x(), 14)
                self.assertLessEqual(w1.empty_box.x() + w1.empty_box.width(), w1.width() - 14)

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
