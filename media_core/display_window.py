import math
import os

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk

from .bounds import (
    Rect,
    clamp_rect_to_bound,
    pick_monitor_workarea,
    resolve_move,
    resolve_resize,
)
from .config import total_interval_seconds
from .media import list_folder_images, load_media


def rounded_rect_path(cr, x, y, w, h, r):
    r = max(0.0, min(float(r), w / 2.0, h / 2.0))
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


DISPLAY_CSS = """
.latster-display, .latster-display.background {
    background: transparent;
    background-image: none;
}

.latster-display .empty-card {
    background-color: rgba(17, 20, 28, 0.78);
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-radius: 14px;
    padding: 12px 14px;
}

.latster-display .empty-title {
    color: #eef2f7;
    font-weight: 700;
    font-size: 13px;
}

.latster-display .empty-sub {
    color: rgba(238, 242, 247, 0.62);
    font-size: 11px;
}

.latster-display button.attach-btn {
    background-image: linear-gradient(135deg, #e03131, #991b1b);
    border: none;
    border-radius: 10px;
    padding: 6px 12px;
    color: #ffffff;
    font-weight: 700;
    font-size: 12px;
    box-shadow: 0 2px 8px rgba(0, 0, 0, 0.35);
}

.latster-display button.attach-btn:hover {
    opacity: 0.92;
}

.latster-display button.attach-secondary {
    background: rgba(255, 255, 255, 0.08);
    border: 1px solid rgba(255, 255, 255, 0.15);
    border-radius: 10px;
    padding: 6px 12px;
    color: #eef2f7;
    font-weight: 600;
    font-size: 12px;
}

.latster-display button.attach-secondary:hover {
    background: rgba(255, 255, 255, 0.15);
    border-color: rgba(224, 49, 49, 0.60);
}

.latster-display .hover-bar {
    opacity: 0;
    transition: opacity 160ms ease;
}

.latster-display.hovering .hover-bar {
    opacity: 1;
}

.latster-display button.corner-btn {
    min-width: 24px;
    min-height: 24px;
    padding: 0;
    border: none;
    border-radius: 12px;
    background: rgba(12, 15, 21, 0.72);
    color: #eef2f7;
}

.latster-display button.corner-btn:hover {
    background: rgba(224, 49, 49, 0.85);
}

.latster-display button.corner-btn.locked {
    color: #e03131;
    opacity: 1;
}

.latster-display #resize-grip {
    color: rgba(255, 255, 255, 0.65);
    opacity: 0;
    transition: opacity 160ms ease;
}

.latster-display.hovering #resize-grip {
    opacity: 1;
}
"""


class ResizeGrip(Gtk.DrawingArea):
    def __init__(self):
        super().__init__()
        self.set_name("resize-grip")
        self.set_size_request(14, 14)
        self.set_halign(Gtk.Align.END)
        self.set_valign(Gtk.Align.END)
        self.set_margin_end(8)
        self.set_margin_bottom(8)
        self.connect("draw", self.on_draw)

    def on_draw(self, _w, cr):
        ctx = self.get_style_context()
        col = ctx.get_color(Gtk.StateFlags.NORMAL)
        cr.set_source_rgba(col.red, col.green, col.blue, col.alpha)
        cr.set_line_width(1.5)
        cr.set_line_cap(1)
        for offset in (4, 9):
            cr.move_to(13 - offset, 13)
            cr.line_to(13, 13 - offset)
            cr.stroke()


class DisplayWindow(Gtk.Window):
    _EDGE_CURSORS = {
        (True, False, True, False): "nwse-resize",
        (False, True, False, True): "nwse-resize",
        (False, True, True, False): "nesw-resize",
        (True, False, False, True): "nesw-resize",
        (True, False, False, False): "ew-resize",
        (False, True, False, False): "ew-resize",
        (False, False, True, False): "ns-resize",
        (False, False, False, True): "ns-resize",
    }

    _css_loaded = False

    def __init__(self, app, disp_cfg):
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.app = app
        self.disp_id = disp_cfg["id"]
        self.cfg = dict(disp_cfg)

        self.media = None
        self.folder_files = []
        self.folder_index = 0
        self.anim_timer = 0
        self.slideshow_timer = 0
        self.resize_render_timer = 0
        self.obscured = False
        self.hovering = False

        self.drag_mode = None
        self.drag_edges = (False, False, False, False)
        self.drag_start_root = (0, 0)
        self.drag_start_rect = None
        self.drag_cur_rect = None
        self.drag_bound = None
        self.drag_obstacles = []
        self._grab_seat = None

        self.set_title(self.cfg["name"])
        self.set_decorated(False)
        self.set_resizable(True)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_accept_focus(False)
        self.set_focus_on_map(False)
        self.set_app_paintable(True)
        self.stick()
        self.set_keep_below(True)
        self.set_wmclass("latster-media-displayer", "Latster Media Displayer")

        geom = Gdk.Geometry()
        geom.min_width = 64
        geom.min_height = 64
        self.set_geometry_hints(None, geom, Gdk.WindowHints.MIN_SIZE)

        visual = self.get_screen().get_rgba_visual()
        if visual is not None:
            self.set_visual(visual)

        if not DisplayWindow._css_loaded:
            css = Gtk.CssProvider()
            css.load_from_data(DISPLAY_CSS.encode())
            Gtk.StyleContext.add_provider_for_screen(
                self.get_screen(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )
            DisplayWindow._css_loaded = True

        self.get_style_context().add_class("latster-display")

        self.overlay = Gtk.Overlay()
        self.canvas = Gtk.DrawingArea()
        self.canvas.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
            | Gdk.EventMask.ENTER_NOTIFY_MASK
            | Gdk.EventMask.LEAVE_NOTIFY_MASK
            | Gdk.EventMask.VISIBILITY_NOTIFY_MASK
        )
        self.canvas.connect("draw", self._on_draw)
        self.canvas.connect("button-press-event", self._on_press)
        self.canvas.connect("button-release-event", self._on_release)
        self.canvas.connect("motion-notify-event", self._on_motion)
        self.canvas.connect("enter-notify-event", self._on_enter)
        self.canvas.connect("leave-notify-event", self._on_leave)
        self.canvas.connect("visibility-notify-event", self._on_visibility)
        self.overlay.add(self.canvas)

        self._build_overlay_ui()
        self.add(self.overlay)

        self.connect("enter-notify-event", self._on_enter)
        self.connect("leave-notify-event", self._on_leave)
        self.connect("delete-event", lambda *_: True)
        self.connect("destroy", self._on_destroy)

        self._apply_geometry(self.cfg["x"], self.cfg["y"], self.cfg["width"], self.cfg["height"])
        self.reload_media()
        self.sync_visibility()

    def _build_overlay_ui(self):
        self.empty_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.empty_box.get_style_context().add_class("empty-card")
        self.empty_box.set_halign(Gtk.Align.CENTER)
        self.empty_box.set_valign(Gtk.Align.CENTER)

        self.empty_title = Gtk.Label(label=self.cfg["name"])
        self.empty_title.get_style_context().add_class("empty-title")
        self.empty_sub = Gtk.Label(label=f"{self.cfg['width']} × {self.cfg['height']} px")
        self.empty_sub.get_style_context().add_class("empty-sub")

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        btn_row.set_halign(Gtk.Align.CENTER)
        btn_file = Gtk.Button(label="Attach Image / GIF")
        btn_file.get_style_context().add_class("attach-btn")
        btn_file.connect("clicked", lambda *_: self.app.pick_file_for_display(self.disp_id))

        btn_folder = Gtk.Button(label="Folder")
        btn_folder.get_style_context().add_class("attach-secondary")
        btn_folder.connect("clicked", lambda *_: self.app.pick_folder_for_display(self.disp_id))

        btn_row.pack_start(btn_file, False, False, 0)
        btn_row.pack_start(btn_folder, False, False, 0)

        self.empty_box.pack_start(self.empty_title, False, False, 0)
        self.empty_box.pack_start(self.empty_sub, False, False, 0)
        self.empty_box.pack_start(btn_row, False, False, 0)
        self.overlay.add_overlay(self.empty_box)

        self.mini_attach = Gtk.Button(label="+ Attach")
        self.mini_attach.get_style_context().add_class("attach-btn")
        self.mini_attach.set_halign(Gtk.Align.CENTER)
        self.mini_attach.set_valign(Gtk.Align.CENTER)
        self.mini_attach.connect("clicked", lambda *_: self.app.pick_file_for_display(self.disp_id))
        self.overlay.add_overlay(self.mini_attach)

        self.toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self.toolbar.get_style_context().add_class("hover-bar")
        self.toolbar.set_halign(Gtk.Align.END)
        self.toolbar.set_valign(Gtk.Align.START)
        self.toolbar.set_margin_top(8)
        self.toolbar.set_margin_end(8)

        self.btn_attach = self._corner_button("insert-image-symbolic", "Attach Image / GIF",
                                              lambda *_: self.app.pick_file_for_display(self.disp_id))
        self.btn_settings = self._corner_button("emblem-system-symbolic", "Display Settings",
                                                lambda *_: self.app.open_settings(self.disp_id))
        self.btn_lock = self._corner_button("changes-allow-symbolic", "Lock / Unlock",
                                            lambda *_: self.app.toggle_lock_display(self.disp_id))
        self.btn_close = self._corner_button("window-close-symbolic", "Remove Display",
                                             lambda *_: self.app.remove_display(self.disp_id))

        self.toolbar.pack_start(self.btn_attach, False, False, 0)
        self.toolbar.pack_start(self.btn_settings, False, False, 0)
        self.toolbar.pack_start(self.btn_lock, False, False, 0)
        self.toolbar.pack_start(self.btn_close, False, False, 0)
        self.overlay.add_overlay(self.toolbar)

        self.grip = ResizeGrip()
        self.overlay.add_overlay(self.grip)

    def _corner_button(self, icon_name, tooltip, callback):
        btn = Gtk.Button()
        btn.set_image(Gtk.Image.new_from_icon_name(icon_name, Gtk.IconSize.MENU))
        btn.set_tooltip_text(tooltip)
        btn.get_style_context().add_class("corner-btn")
        btn.connect("clicked", callback)
        return btn

    def current_rect(self):
        return Rect(int(self.cfg["x"]), int(self.cfg["y"]), int(self.cfg["width"]), int(self.cfg["height"]))

    def window_xid(self):
        win = self.get_window()
        if win is not None and hasattr(win, "get_xid"):
            try:
                return win.get_xid()
            except Exception:
                return None
        return None

    def _sync_empty_prompt(self):
        w = int(self.cfg["width"])
        h = int(self.cfg["height"])
        is_empty = self.media is None
        large = w >= 170 and h >= 110
        self.empty_box.set_visible(is_empty and large)
        self.mini_attach.set_visible(is_empty and not large)

    def _apply_geometry(self, x, y, w, h):
        self.cfg["x"] = int(x)
        self.cfg["y"] = int(y)
        self.cfg["width"] = int(w)
        self.cfg["height"] = int(h)
        self.resize(int(w), int(h))
        self.move(int(x), int(y))
        self.empty_sub.set_text(f"{int(w)} × {int(h)} px")
        self._sync_empty_prompt()

    def _update_lock_ui(self):
        locked = bool(self.cfg.get("locked"))
        ctx = self.btn_lock.get_style_context()
        if locked:
            ctx.add_class("locked")
            self.btn_lock.set_image(Gtk.Image.new_from_icon_name("changes-prevent-symbolic", Gtk.IconSize.MENU))
            self.grip.hide()
        else:
            ctx.remove_class("locked")
            self.btn_lock.set_image(Gtk.Image.new_from_icon_name("changes-allow-symbolic", Gtk.IconSize.MENU))
            self.grip.show()

    def sync_visibility(self):
        if self.cfg.get("visible", True):
            self.show_all()
            self.set_keep_below(True)
            self.move(int(self.cfg["x"]), int(self.cfg["y"]))
            self._update_lock_ui()
            self._sync_empty_prompt()
            self._sync_anim_timer()
        else:
            self._stop_anim_timer()
            self.hide()

    def update_from_config(self, new_cfg, reload_media_needed=False):
        old_w, old_h = self.cfg["width"], self.cfg["height"]
        old_fit = self.cfg["fit_mode"]
        old_src = (self.cfg["source_type"], self.cfg["source_path"])
        old_interval = total_interval_seconds(self.cfg)
        self.cfg = dict(new_cfg)
        self.set_title(self.cfg["name"])
        self.empty_title.set_text(self.cfg["name"])

        self._apply_geometry(self.cfg["x"], self.cfg["y"], self.cfg["width"], self.cfg["height"])
        self._update_lock_ui()
        self.sync_visibility()

        new_src = (self.cfg["source_type"], self.cfg["source_path"])
        size_changed = (old_w != self.cfg["width"] or old_h != self.cfg["height"])
        fit_changed = old_fit != self.cfg["fit_mode"]
        if reload_media_needed or new_src != old_src or size_changed or fit_changed:
            self.reload_media(keep_folder_index=(new_src == old_src))
        elif total_interval_seconds(self.cfg) != old_interval:
            self._reset_slideshow_timer()
        self.canvas.queue_draw()

    def _stop_anim_timer(self):
        if self.anim_timer:
            GLib.source_remove(self.anim_timer)
            self.anim_timer = 0

    def _stop_slideshow_timer(self):
        if self.slideshow_timer:
            GLib.source_remove(self.slideshow_timer)
            self.slideshow_timer = 0

    def _release_media(self):
        self._stop_anim_timer()
        if self.media is not None:
            self.media.release()
            self.media = None

    def reload_media(self, keep_folder_index=False):
        self._release_media()
        src_type = self.cfg.get("source_type", "none")
        src_path = self.cfg.get("source_path", "")
        w = max(1, int(self.cfg["width"]))
        h = max(1, int(self.cfg["height"]))
        fit = self.cfg.get("fit_mode", "cover")

        if src_type == "file" and src_path:
            self._stop_slideshow_timer()
            self.folder_files = []
            self.folder_index = 0
            self.media = load_media(src_path, w, h, fit)
        elif src_type == "folder" and src_path:
            self.folder_files = list_folder_images(src_path)
            if not keep_folder_index or self.folder_index >= len(self.folder_files):
                self.folder_index = 0
            if self.folder_files:
                self.media = load_media(self.folder_files[self.folder_index], w, h, fit)
            self._reset_slideshow_timer()
        else:
            self._stop_slideshow_timer()
            self.folder_files = []
            self.folder_index = 0

        self._sync_empty_prompt()
        self._sync_anim_timer()
        self.canvas.queue_draw()

    def _reset_slideshow_timer(self):
        self._stop_slideshow_timer()
        if self.cfg.get("source_type") == "folder" and len(self.folder_files) > 1:
            sec = total_interval_seconds(self.cfg)
            self.slideshow_timer = GLib.timeout_add_seconds(sec, self._on_slideshow_tick)

    def _on_slideshow_tick(self):
        if self.cfg.get("source_type") != "folder":
            self.slideshow_timer = 0
            return False
        current_path = self.folder_files[self.folder_index] if self.folder_files else ""
        refreshed = list_folder_images(self.cfg.get("source_path", ""))
        self.folder_files = refreshed
        if not self.folder_files:
            self._release_media()
            self._sync_empty_prompt()
            self.canvas.queue_draw()
            self.slideshow_timer = 0
            return False
        if current_path in self.folder_files:
            self.folder_index = (self.folder_files.index(current_path) + 1) % len(self.folder_files)
        else:
            self.folder_index = 0
        self._release_media()
        self.media = load_media(
            self.folder_files[self.folder_index],
            self.cfg["width"],
            self.cfg["height"],
            self.cfg["fit_mode"],
        )
        self._sync_empty_prompt()
        self._sync_anim_timer()
        self.canvas.queue_draw()
        return True

    def _sync_anim_timer(self):
        self._stop_anim_timer()
        if self.media is None or not self.media.is_animated:
            return
        if not self.cfg.get("visible", True):
            return
        if self.obscured and self.app.cfg.get("pause_when_obscured", True):
            return
        delay = self.media.next_delay_ms()
        if delay is not None:
            self.anim_timer = GLib.timeout_add(delay, self._on_anim_tick)

    def _on_anim_tick(self):
        self.anim_timer = 0
        if self.media is None or not self.media.is_animated:
            return False
        if not self.cfg.get("visible", True) or (self.obscured and self.app.cfg.get("pause_when_obscured", True)):
            return False
        if self.media.advance():
            self.canvas.queue_draw()
        delay = self.media.next_delay_ms()
        if delay is not None:
            self.anim_timer = GLib.timeout_add(delay, self._on_anim_tick)
        return False

    def _on_visibility(self, _w, event):
        self.obscured = event.state == Gdk.VisibilityState.FULLY_OBSCURED
        self._sync_anim_timer()
        return False

    def _resize_edges_at(self, x, y):
        if self.cfg.get("locked"):
            return (False, False, False, False)
        w = self.cfg["width"]
        h = self.cfg["height"]
        m = 12
        return (x < m, x >= w - m, y < m, y >= h - m)

    def _on_enter(self, _w, _event):
        self.hovering = True
        self.get_style_context().add_class("hovering")
        self.canvas.queue_draw()
        return False

    def _on_leave(self, _w, event):
        if event.detail != Gdk.NotifyType.INFERIOR:
            self.hovering = False
            self.get_style_context().remove_class("hovering")
            win = self.canvas.get_window()
            if win is not None and self.drag_mode is None:
                win.set_cursor(None)
            self.canvas.queue_draw()
        return False

    def _grab_pointer(self):
        win = self.canvas.get_window()
        if win is None or self._grab_seat is not None:
            return
        seat = self.get_display().get_default_seat()
        if seat is not None:
            status = seat.grab(win, Gdk.SeatCapabilities.POINTER, False, None, None, None, None)
            if status == Gdk.GrabStatus.SUCCESS:
                self._grab_seat = seat

    def _ungrab_pointer(self):
        if self._grab_seat is not None:
            try:
                self._grab_seat.ungrab()
            except Exception:
                pass
            self._grab_seat = None

    def _on_press(self, _w, event):
        if event.button == 3:
            self._show_menu(event)
            return True
        if event.button != 1:
            return False
        if self.cfg.get("locked"):
            return False

        edges = self._resize_edges_at(event.x, event.y)
        cur = self.current_rect()
        _, bound = pick_monitor_workarea(cur, self.cfg.get("monitor", -1))
        self.drag_bound = bound
        self.drag_obstacles = self.app.obstacles_for(self.disp_id)
        self.drag_start_root = (int(round(event.x_root)), int(round(event.y_root)))
        self.drag_start_rect = cur
        self.drag_cur_rect = cur

        if any(edges):
            self.drag_mode = "resize"
            self.drag_edges = edges
        else:
            self.drag_mode = "move"
            self.drag_edges = (False, False, False, False)
        self._grab_pointer()
        return True

    def _on_motion(self, _w, event):
        if self.drag_mode is None:
            win = self.canvas.get_window()
            if win is not None:
                edges = self._resize_edges_at(event.x, event.y)
                cursor_name = self._EDGE_CURSORS.get(edges)
                win.set_cursor(Gdk.Cursor.new_from_name(self.get_display(), cursor_name) if cursor_name else None)
            return False

        rx, ry = int(round(event.x_root)), int(round(event.y_root))
        sx, sy = self.drag_start_root
        dx, dy = rx - sx, ry - sy
        sr = self.drag_start_rect
        prev = self.drag_cur_rect or sr

        if self.drag_mode == "move":
            target = Rect(sr.x + dx, sr.y + dy, sr.w, sr.h)
            _, mon_bound = pick_monitor_workarea(target, -1)
            clamped_target = clamp_rect_to_bound(target, mon_bound)
            resolved = resolve_move(clamped_target, prev, mon_bound, self.drag_obstacles)
            self.drag_bound = mon_bound
        else:
            left, right, top, bottom = self.drag_edges
            nx1 = sr.x + dx if left else sr.x
            nx2 = sr.x2 + dx if right else sr.x2
            ny1 = sr.y + dy if top else sr.y
            ny2 = sr.y2 + dy if bottom else sr.y2
            target = Rect(nx1, ny1, max(64, nx2 - nx1), max(64, ny2 - ny1))
            resolved = resolve_resize(target, prev, self.drag_edges, self.drag_bound, self.drag_obstacles)

        if resolved != prev:
            self.drag_cur_rect = resolved
            self._apply_geometry(resolved.x, resolved.y, resolved.w, resolved.h)
            self.canvas.queue_draw()
        return True

    def _on_release(self, _w, event):
        if event.button != 1 or self.drag_mode is None:
            return False
        mode = self.drag_mode
        self.drag_mode = None
        self._ungrab_pointer()
        final = self.drag_cur_rect or self.current_rect()
        start_rect = self.drag_start_rect or final
        size_changed = (final.w, final.h) != (start_rect.w, start_rect.h)
        mon_idx, _ = pick_monitor_workarea(final, -1)
        self.app.update_display(
            self.disp_id,
            {
                "x": final.x,
                "y": final.y,
                "width": final.w,
                "height": final.h,
                "monitor": mon_idx,
            },
            reload_media_needed=(mode == "resize" and size_changed),
        )
        return True

    def _on_draw(self, _w, cr):
        alloc = self.canvas.get_allocation()
        w, h = float(alloc.width), float(alloc.height)
        if w <= 1 or h <= 1:
            return False

        radius = float(self.cfg.get("corner_radius", 16))
        cr.save()
        rounded_rect_path(cr, 0, 0, w, h, radius)
        cr.clip()

        surface = self.media.current_surface() if self.media is not None else None
        if surface is not None:
            sw, sh = float(surface.get_width()), float(surface.get_height())
            if sw > 0 and sh > 0:
                if sw != w or sh != h:
                    cr.save()
                    cr.scale(w / sw, h / sh)
                    cr.set_source_surface(surface, 0, 0)
                    cr.get_source().set_filter(cairo.FILTER_BILINEAR)
                    cr.paint()
                    cr.restore()
                else:
                    cr.set_source_surface(surface, 0, 0)
                    cr.paint()
        else:
            cr.set_source_rgba(0.06, 0.08, 0.11, 0.60)
            cr.paint()
            pat = cairo.LinearGradient(0, 0, w, h)
            pat.add_color_stop_rgba(0, 0.88, 0.19, 0.19, 0.10)
            pat.add_color_stop_rgba(1, 0.04, 0.05, 0.08, 0.02)
            cr.set_source(pat)
            cr.paint()

        cr.restore()

        if self.hovering or surface is None:
            rounded_rect_path(cr, 0.5, 0.5, max(1.0, w - 1.0), max(1.0, h - 1.0), radius)
            cr.set_line_width(1.2)
            if self.hovering:
                cr.set_source_rgba(0.88, 0.19, 0.19, 0.78)
            else:
                cr.set_source_rgba(1.0, 1.0, 1.0, 0.16)
            cr.stroke()

        return False

    def _show_menu(self, event):
        menu = Gtk.Menu()
        lock_label = "Unlock Position & Size" if self.cfg.get("locked") else "Lock Position & Size"
        items = [
            ("Attach Image / GIF…", lambda *_: self.app.pick_file_for_display(self.disp_id)),
            ("Attach Folder…", lambda *_: self.app.pick_folder_for_display(self.disp_id)),
            None,
            ("Display Settings…", lambda *_: self.app.open_settings(self.disp_id)),
            (lock_label, lambda *_: self.app.toggle_lock_display(self.disp_id)),
            ("Hide Display", lambda *_: self.app.update_display(self.disp_id, {"visible": False})),
            ("Remove Display", lambda *_: self.app.remove_display(self.disp_id)),
            None,
            ("Quit All", lambda *_: self.app.quit()),
        ]
        for entry in items:
            if entry is None:
                menu.append(Gtk.SeparatorMenuItem())
                continue
            label, cb = entry
            item = Gtk.MenuItem(label=label)
            item.connect("activate", cb)
            menu.append(item)
        menu.show_all()
        menu.popup_at_pointer(event)

    def _on_destroy(self, *_):
        self._ungrab_pointer()
        self._stop_slideshow_timer()
        self._release_media()
