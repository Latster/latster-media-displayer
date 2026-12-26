import math

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk

from .bounds import (
    Rect,
    full_virtual_geometry,
    pick_monitor_for_point,
    point_in_obstacles,
    resolve_creation_drag,
)


def _rounded_path(cr, x, y, w, h, r):
    r = max(0.0, min(float(r), w / 2.0, h / 2.0))
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


class SelectionOverlay(Gtk.Window):
    def __init__(self, obstacles, on_confirm, on_cancel, min_w=64, min_h=64):
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.obstacles = list(obstacles)
        self.on_confirm = on_confirm
        self.on_cancel = on_cancel
        self.min_w = min_w
        self.min_h = min_h

        self.virtual = full_virtual_geometry()
        self.anchor = None
        self.click_mode = False
        self.dragging = False
        self.current_rect = None
        self.current_monitor = 0
        self.current_bound = None
        self._closed = False
        self._grab_seat = None

        self.set_title("Latster Select Display Area")
        self.set_decorated(False)
        self.set_resizable(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_keep_above(True)
        self.set_app_paintable(True)
        self.stick()

        visual = self.get_screen().get_rgba_visual()
        if visual is not None:
            self.set_visual(visual)

        self.area = Gtk.DrawingArea()
        self.area.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
        )
        self.area.connect("draw", self._on_draw)
        self.area.connect("button-press-event", self._on_press)
        self.area.connect("button-release-event", self._on_release)
        self.area.connect("motion-notify-event", self._on_motion)
        self.add(self.area)

        self.add_events(Gdk.EventMask.KEY_PRESS_MASK)
        self.connect("key-press-event", self._on_key)
        self.connect("realize", self._on_realize)
        self.connect("map-event", self._on_map)
        self.connect("destroy", self._on_destroy)

        self.move(self.virtual.x, self.virtual.y)
        self.set_default_size(self.virtual.w, self.virtual.h)
        self.resize(self.virtual.w, self.virtual.h)

    def _on_realize(self, *_):
        win = self.get_window()
        if win is not None:
            win.set_cursor(Gdk.Cursor.new_from_name(self.get_display(), "crosshair"))

    def _on_map(self, *_):
        self.move(self.virtual.x, self.virtual.y)
        self.resize(self.virtual.w, self.virtual.h)
        self.present_with_time(Gdk.CURRENT_TIME)

    def _on_destroy(self, *_):
        self._ungrab()
        if not self._closed:
            self._closed = True
            if self.on_cancel:
                self.on_cancel()

    def _grab(self):
        win = self.get_window()
        if win is None or self._grab_seat is not None:
            return
        seat = self.get_display().get_default_seat()
        if seat is not None:
            status = seat.grab(
                win, Gdk.SeatCapabilities.POINTER, True,
                Gdk.Cursor.new_from_name(self.get_display(), "crosshair"),
                None, None, None
            )
            if status == Gdk.GrabStatus.SUCCESS:
                self._grab_seat = seat

    def _ungrab(self):
        if self._grab_seat is not None:
            try:
                self._grab_seat.ungrab()
            except Exception:
                pass
            self._grab_seat = None

    def _cancel(self):
        if self._closed:
            return
        self._closed = True
        self._ungrab()
        self.destroy()
        if self.on_cancel:
            self.on_cancel()

    def _finish(self, rect, mon_idx):
        if self._closed:
            return
        self._closed = True
        self._ungrab()
        self.destroy()
        if self.on_confirm:
            self.on_confirm(rect, mon_idx)

    def _on_key(self, _w, event):
        if event.keyval == Gdk.KEY_Escape:
            self._cancel()
            return True
        return False

    def _update_selection(self, rx, ry):
        if self.anchor is None or self.current_bound is None:
            return
        ax, ay = self.anchor
        self.current_rect = resolve_creation_drag(
            ax, ay, rx, ry, self.current_bound, self.obstacles
        )
        self.area.queue_draw()

    def _on_press(self, _w, event):
        if event.button == 3:
            self._cancel()
            return True
        if event.button != 1:
            return False
        rx, ry = int(round(event.x_root)), int(round(event.y_root))
        if self.click_mode and self.anchor is not None:
            self._update_selection(rx, ry)
            if self.current_rect and self.current_rect.w >= self.min_w and self.current_rect.h >= self.min_h:
                self._finish(self.current_rect, self.current_monitor)
            else:
                self.anchor = None
                self.click_mode = False
                self.current_rect = None
                self.area.queue_draw()
            return True

        mon_idx, bound = pick_monitor_for_point(rx, ry)
        if not (bound.x <= rx < bound.x2 and bound.y <= ry < bound.y2):
            return True
        if point_in_obstacles(rx, ry, self.obstacles):
            return True
        self.current_monitor = mon_idx
        self.current_bound = bound
        self.anchor = (rx, ry)
        self.dragging = True
        self.click_mode = False
        self.current_rect = Rect(rx, ry, 0, 0)
        self._grab()
        self.area.queue_draw()
        return True

    def _on_motion(self, _w, event):
        if self.anchor is not None and (self.dragging or self.click_mode):
            self._update_selection(int(round(event.x_root)), int(round(event.y_root)))
        return True

    def _on_release(self, _w, event):
        if event.button != 1 or not self.dragging:
            return False
        self.dragging = False
        self._ungrab()
        rx, ry = int(round(event.x_root)), int(round(event.y_root))
        self._update_selection(rx, ry)
        if self.current_rect and self.current_rect.w >= self.min_w and self.current_rect.h >= self.min_h:
            self._finish(self.current_rect, self.current_monitor)
            return True
        ax, ay = self.anchor
        if abs(rx - ax) < 8 and abs(ry - ay) < 8:
            self.click_mode = True
            self.area.queue_draw()
            return True
        self.anchor = None
        self.current_rect = None
        self.area.queue_draw()
        return True

    def _draw_pill(self, cr, cx, cy, text, bg=(0.067, 0.078, 0.11, 0.90), border=(0.878, 0.192, 0.192, 0.8)):
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(12.5)
        ext = cr.text_extents(text)
        pw = ext.width + 22
        ph = 28
        px = cx - pw / 2.0
        py = cy - ph / 2.0
        _rounded_path(cr, px, py, pw, ph, 14)
        cr.set_source_rgba(*bg)
        cr.fill_preserve()
        cr.set_line_width(1.2)
        cr.set_source_rgba(*border)
        cr.stroke()
        cr.set_source_rgba(0.95, 0.96, 0.98, 1.0)
        cr.move_to(px + 11 - ext.x_bearing, py + (ph - ext.height) / 2.0 - ext.y_bearing)
        cr.show_text(text)

    def _on_draw(self, _w, cr):
        win_x, win_y = self.get_position()
        alloc = self.get_allocation()

        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0.04, 0.05, 0.08, 0.42)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)

        cr.save()
        cr.translate(-win_x, -win_y)

        for o in self.obstacles:
            _rounded_path(cr, o.x, o.y, o.w, o.h, 8)
            cr.set_source_rgba(0.88, 0.19, 0.19, 0.16)
            cr.fill_preserve()
            cr.set_line_width(1.5)
            cr.set_source_rgba(0.88, 0.19, 0.19, 0.55)
            cr.stroke()

        if self.current_rect and self.current_rect.w > 1 and self.current_rect.h > 1:
            r = self.current_rect
            cr.set_source_rgba(0.88, 0.19, 0.19, 0.18)
            cr.rectangle(r.x, r.y, r.w, r.h)
            cr.fill()

            cr.set_line_width(2.0)
            cr.set_source_rgba(0.92, 0.25, 0.25, 0.96)
            cr.rectangle(r.x + 1, r.y + 1, max(1, r.w - 2), max(1, r.h - 2))
            cr.stroke()

            badge_y = r.y - 20 if r.y - 36 > win_y else r.y + r.h + 20
            badge_x = max(win_x + 70, min(r.x + r.w / 2.0, win_x + alloc.width - 70))
            hint = f"{r.w} × {r.h} px"
            if r.w < self.min_w or r.h < self.min_h:
                hint += f" (min {self.min_w}×{self.min_h})"
            self._draw_pill(cr, badge_x, badge_y, hint)

        cr.restore()

        msg = (
            "Move to size and click to place • Right-click or Esc to cancel"
            if self.click_mode
            else "Drag to draw a display area (or click start & end) • Esc to cancel"
        )
        self._draw_pill(cr, alloc.width / 2.0, 32, msg, bg=(0.05, 0.06, 0.09, 0.92), border=(1, 1, 1, 0.18))
        return False
