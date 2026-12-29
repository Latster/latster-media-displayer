#!/usr/bin/env python3
import argparse
import os
import sys
import urllib.parse

sys.dont_write_bytecode = not os.access(os.path.dirname(os.path.realpath(__file__)), os.W_OK)
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

from platform_api.desktop import (
    HotkeyManager,
    configure_display_backend,
    ensure_desktop_entry,
    install_signal_handlers,
    resolve_autostart_exec,
    window_native_id,
)
from platform_api.paths import APP_NAME
from platform_api.single_instance import SingleInstanceServer, send_command

configure_display_backend()

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import GLib, Gtk

from latster_settings import SettingsWindow, load_logo_pixbuf, logo_path
from media_core.bounds import (
    Rect,
    all_obstacles,
    clamp_rect_to_bound,
    find_nearest_free_rect,
    pick_monitor_workarea,
    rects_overlap,
)
from media_core.config import (
    default_display,
    load_config,
    sanitize_config,
    sanitize_display,
    save_config,
    set_autostart,
)
from media_core.display_window import DisplayWindow
from media_core.media import SUPPORTED_EXTENSIONS
from media_core.overlay import SelectionOverlay
from media_core.packs import (
    PackError,
    export_pack as export_latster_pack,
    import_pack as import_latster_pack,
    revert_last_pack as revert_latster_pack,
)

SCRIPT_PATH = os.path.realpath(__file__)


class LatsterMediaDisplayerApp:
    def __init__(self, open_settings_on_start=True, open_new_on_start=False):
        self.cfg = load_config()
        self.windows = {}
        self.settings_win = None
        self.overlay_win = None
        self.save_source = 0
        self.hotkeys = HotkeyManager()
        self.hotkey_status = "off"

        icon = load_logo_pixbuf(48)
        if icon is not None:
            Gtk.Window.set_default_icon(icon)

        self._normalize_initial_displays()
        self._sync_windows()
        self.apply_hotkey()

        if open_new_on_start:
            GLib.idle_add(self.start_new_display_overlay)
        elif open_settings_on_start:
            GLib.idle_add(self.open_settings)

    def _normalize_initial_displays(self):
        placed = []
        changed = False
        for idx, d in enumerate(self.cfg.get("displays", []), start=1):
            r = Rect(d["x"], d["y"], d["width"], d["height"])
            mon_idx, bound = pick_monitor_workarea(r, d.get("monitor", -1))
            clamped = clamp_rect_to_bound(r, bound)
            if any(rects_overlap(clamped, o) for o in placed):
                free = find_nearest_free_rect(clamped, bound, placed)
                if free is not None:
                    clamped = free
            if (clamped.x, clamped.y, clamped.w, clamped.h, mon_idx) != (
                d["x"], d["y"], d["width"], d["height"], d["monitor"]
            ):
                d["x"], d["y"], d["width"], d["height"], d["monitor"] = (
                    clamped.x, clamped.y, clamped.w, clamped.h, mon_idx
                )
                changed = True
            if d.get("visible", True):
                placed.append(clamped)
        if changed:
            self.schedule_save()

    def _own_xids(self):
        xids = set()
        for win in self.windows.values():
            xid = win.window_xid()
            if xid is not None:
                xids.add(xid)
        for win in (self.settings_win, self.overlay_win):
            xid = window_native_id(win)
            if xid is not None:
                xids.add(xid)
        return xids

    def _live_rects(self):
        return {did: win.current_rect() for did, win in self.windows.items()}

    def obstacles_for(self, exclude_id=None):
        return all_obstacles(
            self.cfg.get("displays", []),
            exclude_id=exclude_id,
            own_xids=self._own_xids(),
            live_rects=self._live_rects(),
        )

    def _sync_windows(self, force_reload=False):
        wanted_ids = {d["id"] for d in self.cfg.get("displays", [])}
        for did in list(self.windows.keys()):
            if did not in wanted_ids:
                win = self.windows.pop(did)
                win.destroy()
        for d in self.cfg.get("displays", []):
            did = d["id"]
            if did not in self.windows:
                self.windows[did] = DisplayWindow(self, d)
            elif force_reload:
                self.windows[did].update_from_config(d, reload_media_needed=True)

    def _find_display(self, disp_id):
        for idx, d in enumerate(self.cfg.get("displays", [])):
            if d["id"] == disp_id:
                return idx, d
        return -1, None

    def schedule_save(self):
        if self.save_source:
            GLib.source_remove(self.save_source)
        self.save_source = GLib.timeout_add(350, self._flush_save)

    def _flush_save(self):
        self.save_source = 0
        save_config(self.cfg)
        return False

    def _flush_pending_save(self):
        if self.save_source:
            GLib.source_remove(self.save_source)
            self.save_source = 0
        save_config(self.cfg)

    def reload_from_disk(self):
        if self.save_source:
            GLib.source_remove(self.save_source)
            self.save_source = 0
        self.cfg = load_config()
        self._normalize_initial_displays()
        self._sync_windows(force_reload=True)
        self._sync_settings_ui()

    def export_pack(self, out_path, pack_name, author=""):
        self._flush_pending_save()
        return export_latster_pack(self.cfg, out_path, pack_name, author=author)

    def import_pack(self, pack_path):
        self._flush_pending_save()
        result = import_latster_pack(pack_path, current_cfg=self.cfg)
        self.cfg = result["config"]
        self._normalize_initial_displays()
        self._sync_windows(force_reload=True)
        self._sync_settings_ui()
        return result

    def revert_last_pack(self):
        self._flush_pending_save()
        restored = revert_latster_pack(current_cfg=self.cfg)
        self.cfg = restored
        self._normalize_initial_displays()
        self._sync_windows(force_reload=True)
        self._sync_settings_ui()
        return restored

    def open_settings(self, disp_id=None):
        if self.settings_win is None:
            self.settings_win = SettingsWindow(self, selected_id=disp_id)
            self.settings_win.connect("destroy", self._on_settings_closed)
        else:
            if disp_id:
                self.settings_win.sync_from_config(disp_id)
            self.settings_win.present()
        return False

    def _on_settings_closed(self, *_):
        self.settings_win = None
        if not self.cfg.get("displays") and self.overlay_win is None:
            self.quit()

    def _sync_settings_ui(self, focus_id=None):
        if self.settings_win is not None:
            self.settings_win.sync_from_config(focus_id)

    def start_new_display_overlay(self, *_):
        if self.overlay_win is not None:
            self.overlay_win.present()
            return False
        if self.settings_win is not None:
            self.settings_win.hide()
        obs = self.obstacles_for(exclude_id=None)

        def on_confirm(rect, mon_idx):
            self.overlay_win = None
            self.create_display(rect, mon_idx)
            if self.settings_win is not None:
                self.settings_win.present()

        def on_cancel():
            self.overlay_win = None
            if self.settings_win is not None:
                self.settings_win.present()

        self.overlay_win = SelectionOverlay(obs, on_confirm=on_confirm, on_cancel=on_cancel)
        self.overlay_win.show_all()
        return False

    def create_display(self, rect, mon_idx):
        idx = len(self.cfg["displays"]) + 1
        d = default_display(
            index=idx,
            x=rect.x,
            y=rect.y,
            width=rect.w,
            height=rect.h,
            monitor=mon_idx,
            fit_mode=self.cfg.get("default_fit_mode", "cover"),
            corner_radius=self.cfg.get("default_corner_radius", 16),
            interval_minutes=self.cfg.get("default_interval_minutes", 1),
            interval_seconds=self.cfg.get("default_interval_seconds", 0),
        )
        self.cfg["displays"].append(d)
        self._sync_windows()
        self.schedule_save()
        self._sync_settings_ui(d["id"])
        return d["id"]

    def update_display(self, disp_id, changes, reload_media_needed=False):
        idx, d = self._find_display(disp_id)
        if d is None:
            return
        merged = sanitize_display({**d, **changes}, idx + 1)

        if any(k in changes for k in ("x", "y", "width", "height", "monitor")):
            r = Rect(merged["x"], merged["y"], merged["width"], merged["height"])
            mon_idx, bound = pick_monitor_workarea(r, merged.get("monitor", -1))
            clamped = clamp_rect_to_bound(r, bound)
            obs = self.obstacles_for(exclude_id=disp_id)
            if any(rects_overlap(clamped, o) for o in obs):
                free = find_nearest_free_rect(clamped, bound, obs)
                if free is not None:
                    clamped = free
                else:
                    clamped = Rect(d["x"], d["y"], d["width"], d["height"])
            merged["x"], merged["y"], merged["width"], merged["height"] = (
                clamped.x, clamped.y, clamped.w, clamped.h
            )
            merged["monitor"] = mon_idx

        self.cfg["displays"][idx] = merged
        win = self.windows.get(disp_id)
        if win is not None:
            win.update_from_config(merged, reload_media_needed=reload_media_needed)
        self.schedule_save()
        self._sync_settings_ui(disp_id)

    def toggle_lock_display(self, disp_id):
        _, d = self._find_display(disp_id)
        if d is not None:
            self.update_display(disp_id, {"locked": not d.get("locked", False)})

    def remove_display(self, disp_id):
        idx, _ = self._find_display(disp_id)
        if idx < 0:
            return
        self.cfg["displays"].pop(idx)
        win = self.windows.pop(disp_id, None)
        if win is not None:
            win.destroy()
        self.schedule_save()
        self._sync_settings_ui()

    def update_global(self, changes):
        self.cfg = sanitize_config({**self.cfg, **changes})
        self.schedule_save()
        self._sync_settings_ui()

    def set_autostart_enabled(self, enabled):
        target_exec, icon_val = resolve_autostart_exec(SCRIPT_PATH, default_icon=logo_path() or "")
        ok = set_autostart(bool(enabled), target_exec, icon_path=icon_val)
        self.cfg["autostart"] = bool(enabled) if ok else self.cfg.get("autostart", False)
        self.schedule_save()
        self._sync_settings_ui()

    def toggle_all_displays(self):
        displays = self.cfg.get("displays", [])
        if not displays:
            self.open_settings()
            return
        any_visible = any(d.get("visible", True) for d in displays)
        target = not any_visible
        for d in displays:
            d["visible"] = target
            win = self.windows.get(d["id"])
            if win is not None:
                win.update_from_config(d)
        self.schedule_save()
        self._sync_settings_ui()

    def pick_file_for_display(self, disp_id, parent=None):
        dialog = Gtk.FileChooserDialog(
            title="Choose Image or GIF",
            parent=parent or self.settings_win,
            action=Gtk.FileChooserAction.OPEN,
        )
        dialog.add_buttons(
            Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL,
            Gtk.STOCK_OPEN, Gtk.ResponseType.OK,
        )
        img_filter = Gtk.FileFilter()
        img_filter.set_name("All Supported Images & GIFs")
        for ext in sorted(SUPPORTED_EXTENSIONS):
            img_filter.add_pattern(f"*.{ext}")
            img_filter.add_pattern(f"*.{ext.upper()}")
        dialog.add_filter(img_filter)
        all_filter = Gtk.FileFilter()
        all_filter.set_name("All Files")
        all_filter.add_pattern("*")
        dialog.add_filter(all_filter)

        resp = dialog.run()
        chosen = dialog.get_filename() if resp == Gtk.ResponseType.OK else None
        dialog.destroy()
        if chosen:
            self.update_display(
                disp_id,
                {"source_type": "file", "source_path": chosen},
                reload_media_needed=True,
            )

    def pick_folder_for_display(self, disp_id, parent=None):
        dialog = Gtk.FileChooserDialog(
            title="Choose Image Folder",
            parent=parent or self.settings_win,
            action=Gtk.FileChooserAction.SELECT_FOLDER,
        )
        dialog.add_buttons(
            Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL,
            Gtk.STOCK_OPEN, Gtk.ResponseType.OK,
        )
        resp = dialog.run()
        chosen = dialog.get_filename() if resp == Gtk.ResponseType.OK else None
        dialog.destroy()
        if chosen:
            self.update_display(
                disp_id,
                {"source_type": "folder", "source_path": chosen},
                reload_media_needed=True,
            )

    def suspend_hotkey(self):
        self.hotkeys.suspend()

    def apply_hotkey(self):
        self.hotkey_status = self.hotkeys.apply(self.cfg.get("hotkey", ""), self.toggle_all_displays)

    def handle_command(self, cmd):
        if cmd == "toggle":
            self.toggle_all_displays()
        elif cmd == "settings":
            self.open_settings()
        elif cmd == "new":
            self.start_new_display_overlay()
        elif cmd == "reload":
            self.reload_from_disk()
        elif cmd == "quit":
            self.quit()
        return False

    def quit(self, *_):
        self.suspend_hotkey()
        if self.save_source:
            GLib.source_remove(self.save_source)
            self.save_source = 0
        save_config(self.cfg)
        for win in list(self.windows.values()):
            win.destroy()
        self.windows.clear()
        Gtk.main_quit()


def _resolve_cli_pack_path(raw_target):
    if raw_target.startswith("file://"):
        return urllib.parse.unquote(urllib.parse.urlparse(raw_target).path)
    return raw_target


def _looks_like_pack_arg(arg):
    if not arg:
        return False
    low = arg.lower()
    return low.endswith(".latster") or low.endswith(".zip") or low.startswith("file://")


def main():
    parser = argparse.ArgumentParser(prog="latster-media-displayer")
    parser.add_argument("command", nargs="?")
    parser.add_argument("target", nargs="?")
    parser.add_argument("--background", action="store_true")
    args = parser.parse_args()

    valid_cmds = ("new", "settings", "toggle", "quit", "import")
    bare_pack = False
    if args.command is not None and args.command not in valid_cmds:
        if _looks_like_pack_arg(args.command) and args.target is None:
            args.target = args.command
            args.command = "import"
            bare_pack = True
        else:
            parser.error(f"invalid command: {args.command!r} (choose from {', '.join(valid_cmds)})")

    if args.command == "import":
        if not args.target:
            parser.error("import requires a path to a .latster pack")
        pack_file = _resolve_cli_pack_path(args.target)
        try:
            res = import_latster_pack(pack_file)
        except PackError as exc:
            print(f"latster-media-displayer: {exc}", file=sys.stderr)
            return 1
        pname = res["manifest"].get("pack_name", "pack")
        print(f"Imported '{pname}' from {pack_file}")
        if send_command("reload", APP_NAME):
            return 0
        if not bare_pack:
            return 0
        args.command = "settings"

    if args.command == "quit":
        send_command("quit", APP_NAME)
        return 0

    if args.command in ("toggle", "settings", "new") and send_command(args.command, APP_NAME):
        return 0
    if args.command is None and not args.background and send_command("settings", APP_NAME):
        return 0

    GLib.set_prgname(APP_NAME)
    GLib.set_application_name("Latster Media Displayer")
    ensure_desktop_entry(SCRIPT_PATH, icon_file=logo_path() or "")

    app = LatsterMediaDisplayerApp(
        open_settings_on_start=(not args.background and args.command != "new"),
        open_new_on_start=(args.command == "new"),
    )
    ipc = SingleInstanceServer(APP_NAME, on_command=app.handle_command, dispatch=GLib.idle_add)
    ipc.start()
    install_signal_handlers(app.handle_command)

    try:
        Gtk.main()
    finally:
        ipc.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
