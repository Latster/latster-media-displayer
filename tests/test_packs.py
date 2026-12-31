import json
import os
import stat
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

from PIL import Image

from media_core.config import load_config, packs_dir, save_config
from media_core.packs import (
    PackError,
    _validate_archive_members,
    export_pack,
    has_backup,
    import_pack,
    list_backups,
    revert_last_pack,
)


class PackTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.realpath(self.tmp.name)
        self.env_keys = ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "APPDATA", "LOCALAPPDATA")
        self.orig_env = {k: os.environ.get(k) for k in self.env_keys}
        self.cfg_home = os.path.join(self.root, "cfg")
        self.data_home = os.path.join(self.root, "data")
        os.environ["XDG_CONFIG_HOME"] = self.cfg_home
        os.environ["XDG_DATA_HOME"] = self.data_home
        os.environ["APPDATA"] = self.cfg_home
        os.environ["LOCALAPPDATA"] = self.data_home

    def tearDown(self):
        for k, v in self.orig_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def _make_image(self, path, color=(200, 40, 40)):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        Image.new("RGB", (64, 48), color).save(path)

    def test_export_import_roundtrip_file_and_folder(self):
        src_dir = os.path.join(self.root, "src")
        single_file = os.path.join(src_dir, "hero.png")
        folder_dir = os.path.join(src_dir, "slides")
        self._make_image(single_file, (220, 20, 20))
        self._make_image(os.path.join(folder_dir, "1.png"), (10, 200, 20))
        self._make_image(os.path.join(folder_dir, "2.jpg"), (20, 20, 220))
        with open(os.path.join(folder_dir, "ignore.txt"), "w", encoding="utf-8") as f:
            f.write("not an image")

        export_cfg = {
            "displays": [
                {
                    "id": "disp1",
                    "name": "Hero",
                    "x": 50,
                    "y": 60,
                    "width": 300,
                    "height": 200,
                    "source_type": "file",
                    "source_path": single_file,
                    "fit_mode": "contain",
                    "corner_radius": 24,
                },
                {
                    "id": "disp2",
                    "name": "Gallery",
                    "x": 400,
                    "y": 60,
                    "width": 320,
                    "height": 220,
                    "source_type": "folder",
                    "source_path": folder_dir,
                    "fit_mode": "cover",
                    "interval_minutes": 2,
                    "interval_seconds": 30,
                },
            ],
            "default_fit_mode": "contain",
            "default_corner_radius": 20,
            "default_interval_minutes": 3,
            "default_interval_seconds": 15,
            "pause_when_obscured": False,
            "autostart": True,
            "hotkey": "<Control><Alt>m",
        }

        pack_path = os.path.join(self.root, "out", "Crimson Pack.latster")
        written, warnings = export_pack(export_cfg, pack_path, "Crimson Pack", "Latster")
        self.assertEqual(written, pack_path)
        self.assertEqual(warnings, [])
        self.assertTrue(os.path.isfile(pack_path))

        with zipfile.ZipFile(pack_path, "r") as zf:
            names = set(zf.namelist())
            self.assertIn("manifest.json", names)
            self.assertIn("media_displayer/config.json", names)
            self.assertIn("media_displayer/assets/disp1/hero.png", names)
            self.assertIn("media_displayer/assets/disp2/1.png", names)
            self.assertIn("media_displayer/assets/disp2/2.jpg", names)
            self.assertNotIn("media_displayer/assets/disp2/ignore.txt", names)

            manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
            self.assertEqual(manifest["format_version"], 1)
            self.assertEqual(manifest["pack_name"], "Crimson Pack")
            self.assertEqual(manifest["author"], "Latster")
            self.assertEqual(manifest["apps"], ["media_displayer"])

            packed_cfg = json.loads(zf.read("media_displayer/config.json").decode("utf-8"))
            self.assertNotIn("autostart", packed_cfg)
            self.assertNotIn("hotkey", packed_cfg)
            self.assertEqual(packed_cfg["displays"][0]["source_path"], "media_displayer/assets/disp1/hero.png")
            self.assertEqual(packed_cfg["displays"][1]["source_path"], "media_displayer/assets/disp2")

        user_cfg = {
            "displays": [{"id": "old1", "name": "Old", "x": 10, "y": 20, "width": 200, "height": 150}],
            "autostart": False,
            "hotkey": "<Control><Alt>d",
        }
        save_config(user_cfg)

        res = import_pack(pack_path, current_cfg=load_config())
        imported = res["config"]
        self.assertFalse(imported["autostart"])
        self.assertEqual(imported["hotkey"], "<Control><Alt>d")
        self.assertEqual(imported["default_fit_mode"], "contain")
        self.assertEqual(imported["default_corner_radius"], 20)
        self.assertEqual(imported["default_interval_minutes"], 3)
        self.assertEqual(imported["default_interval_seconds"], 15)
        self.assertFalse(imported["pause_when_obscured"])
        self.assertEqual(len(imported["displays"]), 2)

        pack_dir = os.path.realpath(os.path.join(packs_dir(), "crimson-pack"))
        self.assertEqual(os.path.realpath(res["pack_dir"]), pack_dir)
        d1, d2 = imported["displays"]
        self.assertEqual(d1["source_type"], "file")
        self.assertEqual(
            os.path.realpath(d1["source_path"]),
            os.path.realpath(os.path.join(pack_dir, "media_displayer", "assets", "disp1", "hero.png")),
        )
        self.assertTrue(os.path.isfile(d1["source_path"]))
        self.assertEqual(d2["source_type"], "folder")
        self.assertEqual(
            os.path.realpath(d2["source_path"]),
            os.path.realpath(os.path.join(pack_dir, "media_displayer", "assets", "disp2")),
        )
        self.assertTrue(os.path.isdir(d2["source_path"]))
        self.assertTrue(os.path.isfile(os.path.join(d2["source_path"], "1.png")))
        self.assertTrue(os.path.isfile(os.path.join(d2["source_path"], "2.jpg")))

    def test_export_warns_on_missing_sources(self):
        cfg = {
            "displays": [
                {
                    "id": "miss1",
                    "name": "MissingFile",
                    "source_type": "file",
                    "source_path": os.path.join(self.root, "nope.png"),
                },
                {
                    "id": "miss2",
                    "name": "MissingDir",
                    "source_type": "folder",
                    "source_path": os.path.join(self.root, "nodir"),
                },
            ]
        }
        pack_path = os.path.join(self.root, "missing.latster")
        _, warnings = export_pack(cfg, pack_path, "Missing Test", "Tester")
        self.assertEqual(len(warnings), 2)
        with zipfile.ZipFile(pack_path, "r") as zf:
            packed_cfg = json.loads(zf.read("media_displayer/config.json").decode("utf-8"))
            self.assertEqual(packed_cfg["displays"][0]["source_type"], "none")
            self.assertEqual(packed_cfg["displays"][1]["source_type"], "none")

    def test_tolerates_sibling_folders_in_shared_pack(self):
        pack_path = os.path.join(self.root, "shared.latster")
        img_path = os.path.join(self.root, "art.png")
        self._make_image(img_path)
        with zipfile.ZipFile(pack_path, "w") as zf:
            zf.writestr("manifest.json", json.dumps({
                "format_version": 1,
                "pack_name": "Shared Suite",
                "author": "Latster",
                "apps": ["music_widget", "media_displayer"],
            }))
            zf.writestr("music_widget/config.json", json.dumps({"theme": "red"}))
            zf.writestr("wallpaper/bg.txt", "ignored")
            zf.writestr("media_displayer/config.json", json.dumps({
                "displays": [{
                    "id": "w1",
                    "name": "Shared Display",
                    "source_type": "file",
                    "source_path": "assets/w1/art.png",
                }]
            }))
            zf.write(img_path, arcname="media_displayer/assets/w1/art.png")

        res = import_pack(pack_path)
        self.assertEqual(len(res["config"]["displays"]), 1)
        self.assertTrue(os.path.isfile(res["config"]["displays"][0]["source_path"]))
        self.assertFalse(os.path.exists(os.path.join(res["pack_dir"], "music_widget")))
        self.assertFalse(os.path.exists(os.path.join(res["pack_dir"], "wallpaper")))

    def test_zip_slip_and_symlink_rejection(self):
        slip_pack = os.path.join(self.root, "slip.latster")
        with zipfile.ZipFile(slip_pack, "w") as zf:
            zf.writestr("manifest.json", json.dumps({"format_version": 1, "pack_name": "Evil"}))
            zf.writestr("media_displayer/config.json", json.dumps({"displays": []}))
            zf.writestr("../../evil.txt", "pwn")
        with self.assertRaises(PackError):
            import_pack(slip_pack)

        cfg_slip_pack = os.path.join(self.root, "cfg_slip.latster")
        with zipfile.ZipFile(cfg_slip_pack, "w") as zf:
            zf.writestr("manifest.json", json.dumps({"format_version": 1, "pack_name": "Evil2"}))
            zf.writestr("media_displayer/config.json", json.dumps({
                "displays": [{"id": "a", "source_type": "file", "source_path": "../../../etc/passwd"}]
            }))
        with self.assertRaises(PackError):
            import_pack(cfg_slip_pack)

        sym_pack = os.path.join(self.root, "sym.latster")
        with zipfile.ZipFile(sym_pack, "w") as zf:
            zf.writestr("manifest.json", json.dumps({"format_version": 1, "pack_name": "Sym"}))
            zf.writestr("media_displayer/config.json", json.dumps({"displays": []}))
            zi = zipfile.ZipInfo("media_displayer/assets/a/link.png")
            zi.create_system = 3
            zi.external_attr = (stat.S_IFLNK | 0o777) << 16
            zf.writestr(zi, "/etc/passwd")
        with self.assertRaises(PackError):
            import_pack(sym_pack)

        zi = zipfile.ZipInfo("media_displayer/assets/a/ok.png")
        zi.orig_filename = "../../evil.png"

        class _FakeZip:
            def infolist(self_inner):
                return [zi]

        with self.assertRaises(PackError):
            _validate_archive_members(_FakeZip())

    def test_missing_media_displayer_or_manifest_raises(self):
        no_md = os.path.join(self.root, "music_only.latster")
        with zipfile.ZipFile(no_md, "w") as zf:
            zf.writestr("manifest.json", json.dumps({
                "format_version": 1,
                "pack_name": "Music Only",
                "apps": ["music_widget"],
            }))
            zf.writestr("music_widget/config.json", json.dumps({"theme": "green"}))
        with self.assertRaises(PackError):
            import_pack(no_md)

        no_manifest = os.path.join(self.root, "no_manifest.latster")
        with zipfile.ZipFile(no_manifest, "w") as zf:
            zf.writestr("media_displayer/config.json", json.dumps({"displays": []}))
        with self.assertRaises(PackError):
            import_pack(no_manifest)

    def test_backup_and_revert_last_pack(self):
        original = {
            "displays": [{"id": "orig1", "name": "Original", "x": 120, "y": 140, "width": 250, "height": 180}],
            "default_corner_radius": 12,
            "hotkey": "<Control><Alt>k",
            "autostart": False,
        }
        save_config(original)
        self.assertFalse(has_backup())

        pack_path = os.path.join(self.root, "swap.latster")
        with zipfile.ZipFile(pack_path, "w") as zf:
            zf.writestr("manifest.json", json.dumps({"format_version": 1, "pack_name": "Swap"}))
            zf.writestr("media_displayer/config.json", json.dumps({
                "displays": [{"id": "new1", "name": "NewOne", "x": 10, "y": 10, "width": 400, "height": 300}],
                "default_corner_radius": 40,
            }))

        import_pack(pack_path)
        self.assertTrue(has_backup())
        self.assertEqual(len(list_backups()), 1)
        cur = load_config()
        self.assertEqual(cur["displays"][0]["id"], "new1")
        self.assertEqual(cur["default_corner_radius"], 40)
        self.assertEqual(cur["hotkey"], "<Control><Alt>k")

        reverted = revert_last_pack()
        self.assertFalse(has_backup())
        self.assertEqual(reverted["displays"][0]["id"], "orig1")
        self.assertEqual(reverted["default_corner_radius"], 12)
        self.assertEqual(load_config()["displays"][0]["id"], "orig1")

        with self.assertRaises(PackError):
            revert_last_pack()

    def test_windows_backslash_archive_and_drive_letter_rejection(self):
        img_path = os.path.join(self.root, "win.png")
        self._make_image(img_path, (30, 180, 90))
        win_pack = os.path.join(self.root, "win_sep.latster")
        with zipfile.ZipFile(win_pack, "w") as zf:
            zf.writestr("manifest.json", json.dumps({"format_version": 1, "pack_name": "Win Pack"}))
            zf.writestr("media_displayer\\config.json", json.dumps({
                "displays": [{
                    "id": "d1",
                    "name": "Win",
                    "source_type": "file",
                    "source_path": "media_displayer\\assets\\d1\\win.png",
                }]
            }))
            zf.write(img_path, arcname="media_displayer\\assets\\d1\\win.png")

        res = import_pack(win_pack)
        self.assertEqual(len(res["config"]["displays"]), 1)
        self.assertTrue(os.path.isfile(res["config"]["displays"][0]["source_path"]))

        drive_pack = os.path.join(self.root, "drive.latster")
        with zipfile.ZipFile(drive_pack, "w") as zf:
            zf.writestr("manifest.json", json.dumps({"format_version": 1, "pack_name": "Drive"}))
            zf.writestr("media_displayer/config.json", json.dumps({"displays": []}))
            zf.writestr("C:\\evil.txt", "bad")
        with self.assertRaises(PackError):
            import_pack(drive_pack)

    def test_stale_pack_pruning(self):
        img1 = os.path.join(self.root, "a.png")
        img2 = os.path.join(self.root, "b.png")
        self._make_image(img1, (200, 10, 10))
        self._make_image(img2, (10, 10, 200))

        p1 = os.path.join(self.root, "p1.latster")
        p2 = os.path.join(self.root, "p2.latster")
        export_pack({"displays": [{"id": "d1", "source_type": "file", "source_path": img1}]}, p1, "Pack One")
        export_pack({"displays": [{"id": "d2", "source_type": "file", "source_path": img2}]}, p2, "Pack Two")

        import_pack(p1)
        d_one = os.path.join(packs_dir(), "pack-one")
        self.assertTrue(os.path.isdir(d_one))

        import_pack(p2)
        d_two = os.path.join(packs_dir(), "pack-two")
        self.assertTrue(os.path.isdir(d_two))
        self.assertTrue(os.path.isdir(d_one))

        revert_last_pack()
        self.assertTrue(os.path.isdir(d_one))
        self.assertFalse(os.path.exists(d_two))


if __name__ == "__main__":
    unittest.main()
