from PySide6.QtCore import QPoint, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from platform_api.desktop import apply_desktop_widget_hints

from .bounds import (
    Rect,
    full_virtual_geometry,
    pick_monitor_for_point,
    point_in_obstacles,
    resolve_creation_drag,
)


class SelectionOverlay(QWidget):
    def __init__(self, obstacles, on_confirm, on_cancel, min_w=64, min_h=64):
        super().__init__(None)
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
        self._kbd_grabbed = False

        self.setWindowTitle("Latster Select Display Area")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.CrossCursor)
        apply_desktop_widget_hints(self, is_overlay=True)
        self.setGeometry(self.virtual.x, self.virtual.y, self.virtual.w, self.virtual.h)

    def showEvent(self, event):
        super().showEvent(event)
        self.setGeometry(self.virtual.x, self.virtual.y, self.virtual.w, self.virtual.h)
        self.raise_()
        self.activateWindow()
        self.setFocus()
        if not self._kbd_grabbed:
            try:
                self.grabKeyboard()
                self._kbd_grabbed = True
            except Exception:
                pass

    def _release_grabs(self):
        if self._kbd_grabbed:
            self._kbd_grabbed = False
            try:
                self.releaseKeyboard()
            except Exception:
                pass
        try:
            self.releaseMouse()
        except Exception:
            pass

    def closeEvent(self, event):
        self._release_grabs()
        if not self._closed:
            self._closed = True
            if self.on_cancel:
                self.on_cancel()
        super().closeEvent(event)

    def _cancel(self):
        if self._closed:
            return
        self._closed = True
        self._release_grabs()
        self.close()
        if self.on_cancel:
            self.on_cancel()

    def _finish(self, rect, mon_idx):
        if self._closed:
            return
        self._closed = True
        self._release_grabs()
        self.close()
        if self.on_confirm:
            self.on_confirm(rect, mon_idx)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self._cancel()
            event.accept()
            return
        super().keyPressEvent(event)

    def _update_selection(self, rx, ry):
        if self.anchor is None or self.current_bound is None:
            return
        ax, ay = self.anchor
        self.current_rect = resolve_creation_drag(ax, ay, rx, ry, self.current_bound, self.obstacles)
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.RightButton:
            self._cancel()
            event.accept()
            return
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return

        gpos = event.globalPosition().toPoint()
        rx, ry = gpos.x(), gpos.y()

        if self.click_mode and self.anchor is not None:
            self._update_selection(rx, ry)
            if self.current_rect and self.current_rect.w >= self.min_w and self.current_rect.h >= self.min_h:
                self._finish(self.current_rect, self.current_monitor)
            else:
                self.anchor = None
                self.click_mode = False
                self.current_rect = None
                self.update()
            event.accept()
            return

        mon_idx, bound = pick_monitor_for_point(rx, ry)
        if not (bound.x <= rx < bound.x2 and bound.y <= ry < bound.y2):
            event.accept()
            return
        if point_in_obstacles(rx, ry, self.obstacles):
            event.accept()
            return

        self.current_monitor = mon_idx
        self.current_bound = bound
        self.anchor = (rx, ry)
        self.dragging = True
        self.click_mode = False
        self.current_rect = Rect(rx, ry, 0, 0)
        self.grabMouse()
        self.update()
        event.accept()

    def mouseMoveEvent(self, event):
        if self.anchor is not None and (self.dragging or self.click_mode):
            gpos = event.globalPosition().toPoint()
            self._update_selection(gpos.x(), gpos.y())
        event.accept()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or not self.dragging:
            super().mouseReleaseEvent(event)
            return
        self.dragging = False
        self.releaseMouse()
        gpos = event.globalPosition().toPoint()
        rx, ry = gpos.x(), gpos.y()
        self._update_selection(rx, ry)
        if self.current_rect and self.current_rect.w >= self.min_w and self.current_rect.h >= self.min_h:
            self._finish(self.current_rect, self.current_monitor)
            event.accept()
            return
        ax, ay = self.anchor
        if abs(rx - ax) < 8 and abs(ry - ay) < 8:
            self.click_mode = True
            self.update()
            event.accept()
            return
        self.anchor = None
        self.current_rect = None
        self.update()
        event.accept()

    def _draw_pill(self, painter, cx, cy, text, bg, border):
        font = QFont("Sans", 10, QFont.Weight.Bold)
        painter.setFont(font)
        fm = QFontMetrics(font)
        tw = fm.horizontalAdvance(text)
        th = fm.height()
        pw = tw + 24
        ph = max(28, th + 10)
        px = cx - pw / 2.0
        py = cy - ph / 2.0

        path = QPainterPath()
        path.addRoundedRect(QRectF(px, py, pw, ph), 14.0, 14.0)
        painter.fillPath(path, bg)
        painter.setPen(QPen(border, 1.2))
        painter.drawPath(path)

        painter.setPen(QColor(242, 245, 250))
        painter.drawText(QRectF(px, py, pw, ph), Qt.AlignmentFlag.AlignCenter, text)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        painter.fillRect(self.rect(), QColor(10, 13, 20, 108))

        origin = self.mapToGlobal(QPoint(0, 0))
        win_x, win_y = origin.x(), origin.y()

        painter.save()
        painter.translate(-win_x, -win_y)

        for o in self.obstacles:
            opath = QPainterPath()
            opath.addRoundedRect(QRectF(o.x, o.y, o.w, o.h), 8.0, 8.0)
            painter.fillPath(opath, QColor(224, 49, 49, 42))
            painter.setPen(QPen(QColor(224, 49, 49, 140), 1.5))
            painter.drawPath(opath)

        if self.current_rect and self.current_rect.w > 1 and self.current_rect.h > 1:
            r = self.current_rect
            painter.fillRect(QRectF(r.x, r.y, r.w, r.h), QColor(224, 49, 49, 48))
            painter.setPen(QPen(QColor(235, 64, 64, 245), 2.0))
            painter.drawRect(QRectF(r.x + 1.0, r.y + 1.0, max(1.0, r.w - 2.0), max(1.0, r.h - 2.0)))

            badge_y = r.y - 20 if r.y - 36 > win_y else r.y + r.h + 20
            badge_x = max(win_x + 70, min(r.x + r.w / 2.0, win_x + self.width() - 70))
            hint = f"{r.w} × {r.h} px"
            if r.w < self.min_w or r.h < self.min_h:
                hint += f" (min {self.min_w}×{self.min_h})"
            self._draw_pill(painter, badge_x, badge_y, hint, QColor(17, 20, 28, 232), QColor(224, 49, 49, 205))

        painter.restore()

        msg = (
            "Move to size and click to place • Right-click or Esc to cancel"
            if self.click_mode
            else "Drag to draw a display area (or click start & end) • Esc to cancel"
        )
        self._draw_pill(
            painter,
            self.width() / 2.0,
            32.0,
            msg,
            QColor(12, 15, 22, 235),
            QColor(255, 255, 255, 48),
        )
