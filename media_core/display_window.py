import math

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, QSize, QTimer, Qt
from PySide6.QtGui import QColor, QCursor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from platform_api.desktop import apply_below_layer, apply_desktop_widget_hints, window_native_id
from platform_api.paths import IS_WINDOWS

from .bounds import (
    Rect,
    clamp_rect_to_bound,
    pick_monitor_workarea,
    resolve_move,
    resolve_resize,
)
from .config import total_interval_seconds
from .media import list_folder_images, load_media

DISPLAY_QSS = """
QWidget#empty-card {
    background-color: rgba(17, 20, 28, 205);
    border: 1px solid rgba(255, 255, 255, 38);
    border-radius: 14px;
}
QLabel#empty-title {
    color: #eef2f7;
    font-weight: 700;
    font-size: 13px;
    background: transparent;
}
QLabel#empty-sub {
    color: rgba(238, 242, 247, 160);
    font-size: 11px;
    background: transparent;
}
QPushButton#attach-primary {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #e03131, stop:1 #991b1b);
    border: none;
    border-radius: 9px;
    padding: 6px 12px;
    color: #ffffff;
    font-weight: 700;
    font-size: 12px;
}
QPushButton#attach-primary:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #f03e3e, stop:1 #b02121);
}
QPushButton#attach-secondary {
    background: rgba(255, 255, 255, 22);
    border: 1px solid rgba(255, 255, 255, 40);
    border-radius: 9px;
    padding: 6px 12px;
    color: #eef2f7;
    font-weight: 600;
    font-size: 12px;
}
QPushButton#attach-secondary:hover {
    background: rgba(255, 255, 255, 38);
    border-color: rgba(224, 49, 49, 160);
}
QPushButton.corner-btn {
    min-width: 24px;
    max-width: 24px;
    min-height: 24px;
    max-height: 24px;
    padding: 0;
    border: none;
    border-radius: 12px;
    background: rgba(12, 15, 21, 185);
    color: #eef2f7;
    font-size: 12px;
    font-weight: 700;
}
QPushButton.corner-btn:hover {
    background: rgba(255, 255, 255, 55);
}
QPushButton#corner-close:hover {
    background: rgba(224, 49, 49, 220);
}
QMenu {
    background: #141822;
    color: #eef2f7;
    border: 1px solid rgba(255, 255, 255, 30);
    border-radius: 8px;
    padding: 4px;
}
QMenu::item {
    padding: 6px 16px;
    border-radius: 5px;
}
QMenu::item:selected {
    background: rgba(224, 49, 49, 180);
    color: #ffffff;
}
QMenu::separator {
    height: 1px;
    background: rgba(255, 255, 255, 20);
    margin: 4px 8px;
}
"""


def _vector_icon(kind, size, color_hex):
    scale = 2
    pm = QPixmap(size * scale, size * scale)
    pm.setDevicePixelRatio(scale)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    col = QColor(color_hex)
    s = float(size)

    if kind == "close":
        pen = QPen(col, max(1.5, s * 0.11), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawLine(QPointF(s * 0.28, s * 0.28), QPointF(s * 0.72, s * 0.72))
        p.drawLine(QPointF(s * 0.72, s * 0.28), QPointF(s * 0.28, s * 0.72))
    elif kind == "gear":
        pen = QPen(col, max(1.4, s * 0.10), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        cx, cy = s * 0.50, s * 0.50
        p.drawEllipse(QPointF(cx, cy), s * 0.18, s * 0.18)
        for i in range(8):
            ang = i * math.pi / 4.0
            p.drawLine(
                QPointF(cx + math.cos(ang) * s * 0.24, cy + math.sin(ang) * s * 0.24),
                QPointF(cx + math.cos(ang) * s * 0.34, cy + math.sin(ang) * s * 0.34),
            )
    elif kind in ("lock", "unlock"):
        pen = QPen(col, max(1.4, s * 0.10), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        if kind == "lock":
            p.drawArc(QRectF(s * 0.33, s * 0.20, s * 0.34, s * 0.30), 0, 180 * 16)
            p.drawLine(QPointF(s * 0.33, s * 0.35), QPointF(s * 0.33, s * 0.46))
            p.drawLine(QPointF(s * 0.67, s * 0.35), QPointF(s * 0.67, s * 0.46))
        else:
            p.drawArc(QRectF(s * 0.42, s * 0.18, s * 0.34, s * 0.28), 0, 180 * 16)
            p.drawLine(QPointF(s * 0.42, s * 0.32), QPointF(s * 0.42, s * 0.46))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(col)
        p.drawRoundedRect(QRectF(s * 0.26, s * 0.46, s * 0.48, s * 0.34), 2.0, 2.0)
    elif kind == "image":
        pen = QPen(col, max(1.3, s * 0.095), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(s * 0.16, s * 0.20, s * 0.68, s * 0.60), 1.8, 1.8)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(col)
        p.drawEllipse(QPointF(s * 0.35, s * 0.38), s * 0.065, s * 0.065)
        p.drawPolygon(QPolygonF([
            QPointF(s * 0.22, s * 0.72),
            QPointF(s * 0.44, s * 0.50),
            QPointF(s * 0.58, s * 0.62),
            QPointF(s * 0.68, s * 0.48),
            QPointF(s * 0.78, s * 0.72),
        ]))

    p.end()
    return QIcon(pm)


class ResizeGrip(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(14, 14)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = QPen(QColor(255, 255, 255, 165), 1.6)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        for offset in (4, 9):
            painter.drawLine(13 - offset, 13, 13, 13 - offset)


class DisplayWindow(QWidget):
    _EDGE_CURSORS = {
        (True, False, True, False): Qt.CursorShape.SizeFDiagCursor,
        (False, True, False, True): Qt.CursorShape.SizeFDiagCursor,
        (False, True, True, False): Qt.CursorShape.SizeBDiagCursor,
        (True, False, False, True): Qt.CursorShape.SizeBDiagCursor,
        (True, False, False, False): Qt.CursorShape.SizeHorCursor,
        (False, True, False, False): Qt.CursorShape.SizeHorCursor,
        (False, False, True, False): Qt.CursorShape.SizeVerCursor,
        (False, False, False, True): Qt.CursorShape.SizeVerCursor,
    }

    def __init__(self, app, disp_cfg):
        super().__init__(None)
        self.app = app
        self.disp_id = disp_cfg["id"]
        self.cfg = dict(disp_cfg)

        self.media = None
        self.folder_files = []
        self.folder_index = 0
        self.obscured = False
        self.hovering = False

        self.drag_mode = None
        self.drag_edges = (False, False, False, False)
        self.drag_start_root = QPoint(0, 0)
        self.drag_start_rect = None
        self.drag_cur_rect = None
        self.drag_bound = None
        self.drag_obstacles = []

        self._anim_timer = QTimer(self)
        self._anim_timer.setSingleShot(True)
        self._anim_timer.timeout.connect(self._on_anim_tick)

        self._slideshow_timer = QTimer(self)
        self._slideshow_timer.timeout.connect(self._on_slideshow_tick)

        self.setWindowTitle(self.cfg["name"])
        self.setMinimumSize(64, 64)
        self.setMouseTracking(True)
        self.setStyleSheet(DISPLAY_QSS)
        apply_desktop_widget_hints(self, is_overlay=False)

        self._build_overlay_ui()
        self._apply_geometry(self.cfg["x"], self.cfg["y"], self.cfg["width"], self.cfg["height"])
        self.reload_media()
        self.sync_visibility()

    def _build_overlay_ui(self):
        self.empty_box = QWidget(self)
        self.empty_box.setObjectName("empty-card")
        self.empty_box.setMouseTracking(True)
        ev = QVBoxLayout(self.empty_box)
        ev.setContentsMargins(14, 12, 14, 12)
        ev.setSpacing(6)

        self.empty_title = QLabel(self.cfg["name"], self.empty_box)
        self.empty_title.setObjectName("empty-title")
        self.empty_title.setMouseTracking(True)
        self.empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.empty_sub = QLabel(f"{self.cfg['width']} × {self.cfg['height']} px", self.empty_box)
        self.empty_sub.setObjectName("empty-sub")
        self.empty_sub.setMouseTracking(True)
        self.empty_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)
        btn_file = QPushButton("Attach Image / GIF", self.empty_box)
        btn_file.setObjectName("attach-primary")
        btn_file.clicked.connect(lambda: self.app.pick_file_for_display(self.disp_id))

        btn_folder = QPushButton("Folder", self.empty_box)
        btn_folder.setObjectName("attach-secondary")
        btn_folder.clicked.connect(lambda: self.app.pick_folder_for_display(self.disp_id))

        btn_row.addWidget(btn_file)
        btn_row.addWidget(btn_folder)
        ev.addWidget(self.empty_title)
        ev.addWidget(self.empty_sub)
        ev.addLayout(btn_row)
        self.empty_box.adjustSize()

        self.mini_attach = QPushButton("+ Attach", self)
        self.mini_attach.setObjectName("attach-primary")
        self.mini_attach.clicked.connect(lambda: self.app.pick_file_for_display(self.disp_id))
        self.mini_attach.adjustSize()

        self.toolbar = QWidget(self)
        tb_layout = QHBoxLayout(self.toolbar)
        tb_layout.setContentsMargins(0, 0, 0, 0)
        tb_layout.setSpacing(4)

        self.btn_attach = self._corner_button("image", "Attach Image / GIF", lambda: self.app.pick_file_for_display(self.disp_id))
        self.btn_settings = self._corner_button("gear", "Display Settings", lambda: self.app.open_settings(self.disp_id))
        self.btn_lock = self._corner_button("unlock", "Lock / Unlock", lambda: self.app.toggle_lock_display(self.disp_id))
        self.btn_close = self._corner_button("close", "Remove Display", lambda: self.app.remove_display(self.disp_id))
        self.btn_close.setObjectName("corner-close")

        tb_layout.addWidget(self.btn_attach)
        tb_layout.addWidget(self.btn_settings)
        tb_layout.addWidget(self.btn_lock)
        tb_layout.addWidget(self.btn_close)
        self.toolbar.adjustSize()
        self.toolbar.hide()

        self.grip = ResizeGrip(self)
        self.grip.hide()

    def _corner_button(self, icon_kind, tooltip, callback):
        btn = QPushButton(self.toolbar)
        btn.setProperty("class", "corner-btn")
        btn.setIcon(_vector_icon(icon_kind, 13, "#eef2f7"))
        btn.setIconSize(QSize(13, 13))
        btn.setToolTip(tooltip)
        btn.clicked.connect(callback)
        return btn

    def _layout_children(self):
        w = max(1, self.width())
        h = max(1, self.height())

        self.empty_box.adjustSize()
        ew, eh = self.empty_box.width(), self.empty_box.height()
        self.empty_box.move((w - ew) // 2, (h - eh) // 2)

        self.mini_attach.adjustSize()
        mw, mh = self.mini_attach.width(), self.mini_attach.height()
        self.mini_attach.move((w - mw) // 2, (h - mh) // 2)

        self.toolbar.adjustSize()
        self.toolbar.move(max(4, w - self.toolbar.width() - 8), 8)
        self.grip.move(max(0, w - self.grip.width() - 8), max(0, h - self.grip.height() - 8))

    def current_rect(self):
        return Rect(int(self.cfg["x"]), int(self.cfg["y"]), int(self.cfg["width"]), int(self.cfg["height"]))

    def window_xid(self):
        return window_native_id(self)

    def _sync_empty_prompt(self):
        w = int(self.cfg["width"])
        h = int(self.cfg["height"])
        is_empty = self.media is None
        self.empty_box.adjustSize()
        min_large_w = max(268, self.empty_box.width() + 28)
        min_large_h = max(128, self.empty_box.height() + 28)
        large = w >= min_large_w and h >= min_large_h
        self.empty_box.setVisible(is_empty and large)
        self.mini_attach.setVisible(is_empty and not large)

    def _apply_geometry(self, x, y, w, h):
        self.cfg["x"] = int(x)
        self.cfg["y"] = int(y)
        self.cfg["width"] = int(w)
        self.cfg["height"] = int(h)
        self.setGeometry(int(x), int(y), int(w), int(h))
        self.empty_sub.setText(f"{int(w)} × {int(h)} px")
        self._sync_empty_prompt()
        self._layout_children()

    def _update_lock_ui(self):
        locked = bool(self.cfg.get("locked"))
        self.btn_lock.setIcon(_vector_icon("lock" if locked else "unlock", 13, "#e03131" if locked else "#eef2f7"))
        self.btn_lock.setProperty("locked", "true" if locked else "false")
        self.btn_lock.style().unpolish(self.btn_lock)
        self.btn_lock.style().polish(self.btn_lock)
        self.grip.setVisible(self.hovering and not locked)

    def sync_visibility(self):
        if self.cfg.get("visible", True):
            was_visible = self.isVisible()
            self.show()
            if was_visible:
                apply_below_layer(self)
            self.setGeometry(int(self.cfg["x"]), int(self.cfg["y"]), int(self.cfg["width"]), int(self.cfg["height"]))
            self._update_lock_ui()
            self._sync_empty_prompt()
            self._layout_children()
            self._sync_anim_timer()
        else:
            self._anim_timer.stop()
            self.hide()

    def update_from_config(self, new_cfg, reload_media_needed=False):
        old_w, old_h = self.cfg["width"], self.cfg["height"]
        old_fit = self.cfg["fit_mode"]
        old_src = (self.cfg["source_type"], self.cfg["source_path"])
        old_interval = total_interval_seconds(self.cfg)
        self.cfg = dict(new_cfg)
        self.setWindowTitle(self.cfg["name"])
        self.empty_title.setText(self.cfg["name"])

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
        self.update()

    def _release_media(self):
        self._anim_timer.stop()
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
            self._slideshow_timer.stop()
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
            self._slideshow_timer.stop()
            self.folder_files = []
            self.folder_index = 0

        self._sync_empty_prompt()
        self._sync_anim_timer()
        if hasattr(self.app, "_sync_obscure_timer"):
            self.app._sync_obscure_timer()
        self.update()

    def _reset_slideshow_timer(self):
        self._slideshow_timer.stop()
        if self.cfg.get("source_type") == "folder" and len(self.folder_files) > 1:
            sec = total_interval_seconds(self.cfg)
            self._slideshow_timer.start(sec * 1000)

    def _on_slideshow_tick(self):
        if self.cfg.get("source_type") != "folder":
            self._slideshow_timer.stop()
            return
        current_path = self.folder_files[self.folder_index] if self.folder_files else ""
        refreshed = list_folder_images(self.cfg.get("source_path", ""))
        self.folder_files = refreshed
        if not self.folder_files:
            self._release_media()
            self._sync_empty_prompt()
            self.update()
            self._slideshow_timer.stop()
            return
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
        if hasattr(self.app, "_sync_obscure_timer"):
            self.app._sync_obscure_timer()
        self.update()

    def _sync_anim_timer(self):
        self._anim_timer.stop()
        if self.media is None or not self.media.is_animated:
            return
        if not self.cfg.get("visible", True) or not self.isVisible():
            return
        if self.obscured and self.app.cfg.get("pause_when_obscured", True):
            return
        delay = self.media.next_delay_ms()
        if delay is not None:
            self._anim_timer.start(delay)

    def set_obscured(self, obscured):
        obscured = bool(obscured)
        if self.obscured == obscured:
            return
        self.obscured = obscured
        self._sync_anim_timer()

    def _on_anim_tick(self):
        if self.media is None or not self.media.is_animated:
            return
        if not self.cfg.get("visible", True) or (self.obscured and self.app.cfg.get("pause_when_obscured", True)):
            return
        if not self.media.advance():
            self._anim_timer.stop()
            return
        self.update()
        delay = self.media.next_delay_ms()
        if delay is not None:
            self._anim_timer.start(delay)

    def changeEvent(self, event):
        if event.type() == QEvent.Type.WindowStateChange:
            self.set_obscured(bool(self.windowState() & Qt.WindowState.WindowMinimized))
        if IS_WINDOWS and event.type() in (QEvent.Type.WindowStateChange, QEvent.Type.ActivationChange):
            if self.isVisible() and self.cfg.get("visible", True):
                apply_below_layer(self)
        super().changeEvent(event)

    def hideEvent(self, event):
        self._anim_timer.stop()
        super().hideEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        apply_below_layer(self)
        self._sync_anim_timer()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._layout_children()

    def _resize_edges_at(self, x, y):
        if self.cfg.get("locked"):
            return (False, False, False, False)
        w = self.width()
        h = self.height()
        m = 12
        return (x < m, x >= w - m, y < m, y >= h - m)

    def enterEvent(self, event):
        self.hovering = True
        self.toolbar.show()
        self.grip.setVisible(not bool(self.cfg.get("locked")))
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.hovering = False
        self.toolbar.hide()
        self.grip.hide()
        if self.drag_mode is None:
            self.unsetCursor()
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or self.cfg.get("locked"):
            super().mousePressEvent(event)
            return
        pos = event.position().toPoint()
        edges = self._resize_edges_at(pos.x(), pos.y())
        cur = self.current_rect()
        _, bound = pick_monitor_workarea(cur, self.cfg.get("monitor", -1))
        self.drag_bound = bound
        self.drag_obstacles = self.app.obstacles_for(self.disp_id)
        self.drag_start_root = event.globalPosition().toPoint()
        self.drag_start_rect = cur
        self.drag_cur_rect = cur

        if any(edges):
            self.drag_mode = "resize"
            self.drag_edges = edges
        else:
            self.drag_mode = "move"
            self.drag_edges = (False, False, False, False)
        self.grabMouse()
        event.accept()

    def mouseMoveEvent(self, event):
        if self.drag_mode is None:
            pos = event.position().toPoint()
            edges = self._resize_edges_at(pos.x(), pos.y())
            cursor_shape = self._EDGE_CURSORS.get(edges)
            if cursor_shape is not None:
                self.setCursor(cursor_shape)
            else:
                self.unsetCursor()
            super().mouseMoveEvent(event)
            return

        gpos = event.globalPosition().toPoint()
        dx = gpos.x() - self.drag_start_root.x()
        dy = gpos.y() - self.drag_start_root.y()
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
            self.update()
        event.accept()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or self.drag_mode is None:
            super().mouseReleaseEvent(event)
            return
        mode = self.drag_mode
        self.drag_mode = None
        self.releaseMouse()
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
        event.accept()

    def paintEvent(self, _event):
        w = float(self.width())
        h = float(self.height())
        if w <= 1 or h <= 1:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        radius = max(0.0, min(float(self.cfg.get("corner_radius", 16)), w / 2.0, h / 2.0))
        clip_path = QPainterPath()
        clip_path.addRoundedRect(QRectF(0.0, 0.0, w, h), radius, radius)

        painter.save()
        painter.setClipPath(clip_path)

        pm = self.media.current_pixmap() if self.media is not None else None
        img = self.media.current_image() if (self.media is not None and pm is None) else None
        if pm is not None and not pm.isNull():
            painter.drawPixmap(QRectF(0.0, 0.0, w, h), pm, QRectF(0.0, 0.0, pm.width(), pm.height()))
        elif img is not None and not img.isNull():
            painter.drawImage(QRectF(0.0, 0.0, w, h), img, QRectF(0.0, 0.0, img.width(), img.height()))
        else:
            painter.fillRect(QRectF(0.0, 0.0, w, h), QColor(15, 20, 28, 155))
            grad = QLinearGradient(0.0, 0.0, w, h)
            grad.setColorAt(0.0, QColor(224, 49, 49, 26))
            grad.setColorAt(1.0, QColor(10, 12, 20, 6))
            painter.fillRect(QRectF(0.0, 0.0, w, h), grad)

        painter.restore()

        if self.hovering or self.media is None:
            border_path = QPainterPath()
            border_r = max(0.0, min(radius, (w - 1.0) / 2.0, (h - 1.0) / 2.0))
            border_path.addRoundedRect(QRectF(0.5, 0.5, max(1.0, w - 1.0), max(1.0, h - 1.0)), border_r, border_r)
            color = QColor(224, 49, 49, 200) if self.hovering else QColor(255, 255, 255, 42)
            painter.setPen(QPen(color, 1.2))
            painter.drawPath(border_path)

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        lock_label = "Unlock Position & Size" if self.cfg.get("locked") else "Lock Position & Size"
        menu.addAction("Attach Image / GIF…", lambda: self.app.pick_file_for_display(self.disp_id))
        menu.addAction("Attach Folder…", lambda: self.app.pick_folder_for_display(self.disp_id))
        menu.addSeparator()
        menu.addAction("Display Settings…", lambda: self.app.open_settings(self.disp_id))
        menu.addAction(lock_label, lambda: self.app.toggle_lock_display(self.disp_id))
        menu.addAction("Hide Display", lambda: self.app.update_display(self.disp_id, {"visible": False}))
        menu.addAction("Remove Display", lambda: self.app.remove_display(self.disp_id))
        menu.addSeparator()
        menu.addAction("Quit All", lambda: self.app.quit())
        menu.exec(event.globalPos())
        if self.drag_mode is None and not self.rect().contains(self.mapFromGlobal(QCursor.pos())):
            self.hovering = False
            self.toolbar.hide()
            self.grip.hide()
            self.unsetCursor()
            self.update()

    def closeEvent(self, event):
        self._anim_timer.stop()
        self._slideshow_timer.stop()
        self._release_media()
        super().closeEvent(event)
