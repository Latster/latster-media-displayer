import os
import re
import subprocess
from dataclasses import dataclass

import gi

gi.require_version("Gdk", "3.0")
from gi.repository import Gdk

DESKTOP_WIDGET_CLASSES = {"latster-music-widget", "conky"}
OWN_WIDGET_CLASSES = {"latster-media-displayer", "latster media displayer"}


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    w: int
    h: int

    @property
    def x2(self):
        return self.x + self.w

    @property
    def y2(self):
        return self.y + self.h

    @property
    def cx(self):
        return self.x + self.w / 2.0

    @property
    def cy(self):
        return self.y + self.h / 2.0


def rects_overlap(a, b):
    return a.x < b.x2 and a.x2 > b.x and a.y < b.y2 and a.y2 > b.y


def overlap_area(a, b):
    ox = max(0, min(a.x2, b.x2) - max(a.x, b.x))
    oy = max(0, min(a.y2, b.y2) - max(a.y, b.y))
    return ox * oy


def monitor_workareas():
    display = Gdk.Display.get_default()
    if display is None:
        return [(0, Rect(0, 0, 1920, 1080))]
    out = []
    for i in range(display.get_n_monitors()):
        wa = display.get_monitor(i).get_workarea()
        out.append((i, Rect(wa.x, wa.y, wa.width, wa.height)))
    return out or [(0, Rect(0, 0, 1920, 1080))]


def monitor_geometries():
    display = Gdk.Display.get_default()
    if display is None:
        return [Rect(0, 0, 1920, 1080)]
    out = []
    for i in range(display.get_n_monitors()):
        g = display.get_monitor(i).get_geometry()
        out.append(Rect(g.x, g.y, g.width, g.height))
    return out or [Rect(0, 0, 1920, 1080)]


def full_virtual_workarea():
    areas = [r for _, r in monitor_workareas()]
    x1 = min(r.x for r in areas)
    y1 = min(r.y for r in areas)
    x2 = max(r.x2 for r in areas)
    y2 = max(r.y2 for r in areas)
    return Rect(x1, y1, x2 - x1, y2 - y1)


def full_virtual_geometry():
    geos = monitor_geometries()
    x1 = min(r.x for r in geos)
    y1 = min(r.y for r in geos)
    x2 = max(r.x2 for r in geos)
    y2 = max(r.y2 for r in geos)
    return Rect(x1, y1, x2 - x1, y2 - y1)


def pick_monitor_for_point(px, py):
    areas = monitor_workareas()
    for idx, r in areas:
        if r.x <= px < r.x2 and r.y <= py < r.y2:
            return idx, r
    display = Gdk.Display.get_default()
    if display is not None:
        prim = display.get_primary_monitor()
        if prim is not None:
            wa = prim.get_workarea()
            for idx, r in areas:
                if r.x == wa.x and r.y == wa.y and r.w == wa.width and r.h == wa.height:
                    return idx, r
    return areas[0]


def pick_monitor_workarea(rect=None, monitor_idx=-1):
    areas = monitor_workareas()
    if 0 <= monitor_idx < len(areas):
        return areas[monitor_idx][0], areas[monitor_idx][1]
    if rect is not None:
        for idx, r in areas:
            if r.x <= rect.cx < r.x2 and r.y <= rect.cy < r.y2:
                return idx, r
        best = max(areas, key=lambda item: overlap_area(rect, item[1]))
        if overlap_area(rect, best[1]) > 0:
            return best[0], best[1]
    return pick_monitor_for_point(0, 0)


def clamp_rect_to_bound(rect, bound, min_w=64, min_h=64):
    w = max(min(min_w, bound.w), min(rect.w, bound.w))
    h = max(min(min_h, bound.h), min(rect.h, bound.h))
    x = max(bound.x, min(rect.x, bound.x2 - w))
    y = max(bound.y, min(rect.y, bound.y2 - h))
    return Rect(int(x), int(y), int(w), int(h))


def _query_x11_props(xid):
    try:
        res = subprocess.run(
            ["xprop", "-id", str(int(xid)), "WM_CLASS", "_NET_WM_STATE", "WM_STATE"],
            capture_output=True,
            text=True,
            timeout=0.4,
        )
        if res.returncode != 0:
            return set(), set(), ""
    except (OSError, subprocess.SubprocessError):
        return set(), set(), ""
    classes = set()
    states = set()
    wm_state = ""
    for line in res.stdout.splitlines():
        if line.startswith("WM_CLASS"):
            classes.update(s.strip().lower() for s in re.findall(r'"([^"]*)"', line) if s.strip())
        elif line.startswith("_NET_WM_STATE"):
            rhs = line.split("=", 1)[1] if "=" in line else ""
            states.update(tok.strip() for tok in rhs.split(",") if tok.strip())
        elif "window state:" in line:
            wm_state = line.split(":", 1)[1].strip().lower()
    return classes, states, wm_state


def _is_fullscreen_background(rect):
    for g in monitor_geometries():
        if rect.w >= g.w * 0.95 and rect.h >= g.h * 0.95 and overlap_area(rect, g) >= g.w * g.h * 0.9:
            return True
    return False


def detect_external_desktop_widgets(own_xids=None):
    own = set(own_xids or ())
    screen = Gdk.Screen.get_default()
    if screen is None:
        return []
    obstacles = []
    try:
        stack = screen.get_window_stack()
    except Exception:
        stack = []
    for win in stack:
        try:
            xid = win.get_xid()
        except Exception:
            continue
        if xid in own:
            continue
        try:
            hint = win.get_type_hint()
            if hint == Gdk.WindowTypeHint.DOCK:
                continue
            classes, states, wm_state = _query_x11_props(xid)
            if classes & OWN_WIDGET_CLASSES:
                continue
            if wm_state in ("iconic", "withdrawn") or "_NET_WM_STATE_HIDDEN" in states:
                continue
            is_below = "_NET_WM_STATE_BELOW" in states
            is_desktop_widget = is_below or bool(classes & DESKTOP_WIDGET_CLASSES)
            if hint == Gdk.WindowTypeHint.DESKTOP:
                is_desktop_widget = True
            if not is_desktop_widget:
                continue
            ext = win.get_frame_extents()
            r = Rect(ext.x, ext.y, ext.width, ext.height)
            if r.w < 16 or r.h < 16 or _is_fullscreen_background(r):
                continue
            obstacles.append(r)
        except Exception:
            continue
    return obstacles


def all_obstacles(displays, exclude_id=None, own_xids=None, live_rects=None):
    obs = []
    live = live_rects or {}
    for d in displays:
        did = d.get("id")
        if did == exclude_id or not d.get("visible", True):
            continue
        if did in live:
            obs.append(live[did])
        else:
            obs.append(Rect(int(d["x"]), int(d["y"]), int(d["width"]), int(d["height"])))
    obs.extend(detect_external_desktop_widgets(own_xids=own_xids))
    return obs


def _clamp_x_move(x, y, w, h, prev_x, bound, obstacles):
    x = max(bound.x, min(x, bound.x2 - w))
    if x == prev_x:
        return x
    for o in obstacles:
        if y < o.y2 and y + h > o.y:
            if x > prev_x and prev_x + w <= o.x and x + w > o.x:
                x = min(x, o.x - w)
            elif x < prev_x and prev_x >= o.x2 and x < o.x2:
                x = max(x, o.x2)
    return max(bound.x, min(x, bound.x2 - w))


def _clamp_y_move(x, y, w, h, prev_y, bound, obstacles):
    y = max(bound.y, min(y, bound.y2 - h))
    if y == prev_y:
        return y
    for o in obstacles:
        if x < o.x2 and x + w > o.x:
            if y > prev_y and prev_y + h <= o.y and y + h > o.y:
                y = min(y, o.y - h)
            elif y < prev_y and prev_y >= o.y2 and y < o.y2:
                y = max(y, o.y2)
    return max(bound.y, min(y, bound.y2 - h))


def _clear_of_all(rect, obstacles):
    return all(not rects_overlap(rect, o) for o in obstacles)


def find_nearest_free_rect(rect, bound, obstacles, min_w=64, min_h=64):
    base = clamp_rect_to_bound(rect, bound, min_w=min_w, min_h=min_h)
    if _clear_of_all(base, obstacles):
        return base
    candidates_x = {base.x, bound.x, bound.x2 - base.w}
    candidates_y = {base.y, bound.y, bound.y2 - base.h}
    for o in obstacles:
        candidates_x.add(o.x - base.w)
        candidates_x.add(o.x2)
        candidates_y.add(o.y - base.h)
        candidates_y.add(o.y2)
    valid_xs = [x for x in candidates_x if bound.x <= x <= bound.x2 - base.w]
    valid_ys = [y for y in candidates_y if bound.y <= y <= bound.y2 - base.h]
    best = None
    best_dist = None
    for x in valid_xs:
        for y in valid_ys:
            cand = Rect(x, y, base.w, base.h)
            if _clear_of_all(cand, obstacles):
                dist = (x - base.x) ** 2 + (y - base.y) ** 2
                if best_dist is None or dist < best_dist:
                    best = cand
                    best_dist = dist
    return best


def resolve_move(target, prev, bound, obstacles, min_w=64, min_h=64):
    clamped = clamp_rect_to_bound(target, bound, min_w=min_w, min_h=min_h)
    prev_c = clamp_rect_to_bound(prev, bound, min_w=min_w, min_h=min_h)
    nx = _clamp_x_move(clamped.x, prev_c.y, clamped.w, clamped.h, prev_c.x, bound, obstacles)
    ny = _clamp_y_move(nx, clamped.y, clamped.w, clamped.h, prev_c.y, bound, obstacles)
    cand = Rect(nx, ny, clamped.w, clamped.h)
    if _clear_of_all(cand, obstacles):
        return cand
    ny_first = _clamp_y_move(prev_c.x, clamped.y, clamped.w, clamped.h, prev_c.y, bound, obstacles)
    nx_second = _clamp_x_move(clamped.x, ny_first, clamped.w, clamped.h, prev_c.x, bound, obstacles)
    cand2 = Rect(nx_second, ny_first, clamped.w, clamped.h)
    if _clear_of_all(cand2, obstacles):
        return cand2
    if _clear_of_all(prev_c, obstacles):
        return prev_c
    free = find_nearest_free_rect(clamped, bound, obstacles, min_w=min_w, min_h=min_h)
    return free if free is not None else prev_c


def resolve_resize(target, prev, edges, bound, obstacles, min_w=64, min_h=64):
    left, right, top, bottom = edges
    x1 = max(bound.x, min(target.x, prev.x2 - min_w)) if left else prev.x
    x2 = min(bound.x2, max(target.x2, prev.x + min_w)) if right else prev.x2
    y1 = max(bound.y, min(target.y, prev.y2 - min_h)) if top else prev.y
    y2 = min(bound.y2, max(target.y2, prev.y + min_h)) if bottom else prev.y2

    for o in obstacles:
        if y1 < o.y2 and y2 > o.y:
            if left and x1 < o.x2 and prev.x >= o.x2:
                x1 = max(x1, o.x2)
            if right and x2 > o.x and prev.x2 <= o.x:
                x2 = min(x2, o.x)

    if x2 - x1 < min_w:
        if left and not right:
            x1 = prev.x
        elif right and not left:
            x2 = prev.x2
        else:
            x1, x2 = prev.x, prev.x2

    for o in obstacles:
        if x1 < o.x2 and x2 > o.x:
            if top and y1 < o.y2 and prev.y >= o.y2:
                y1 = max(y1, o.y2)
            if bottom and y2 > o.y and prev.y2 <= o.y:
                y2 = min(y2, o.y)

    if y2 - y1 < min_h:
        if top and not bottom:
            y1 = prev.y
        elif bottom and not top:
            y2 = prev.y2
        else:
            y1, y2 = prev.y, prev.y2

    cand = Rect(int(x1), int(y1), int(x2 - x1), int(y2 - y1))
    if cand.w >= min_w and cand.h >= min_h and _clear_of_all(cand, obstacles):
        return cand
    return prev


def resolve_creation_drag(ax, ay, cx, cy, bound, obstacles):
    ax = max(bound.x, min(int(ax), bound.x2))
    ay = max(bound.y, min(int(ay), bound.y2))
    cx = max(bound.x, min(int(cx), bound.x2))
    cy = max(bound.y, min(int(cy), bound.y2))

    for _ in range(3):
        x1, x2 = min(ax, cx), max(ax, cx)
        y1, y2 = min(ay, cy), max(ay, cy)
        changed = False
        for o in obstacles:
            if y1 < o.y2 and y2 > o.y:
                if cx >= ax and ax <= o.x and cx > o.x:
                    cx = o.x
                    changed = True
                elif cx < ax and ax >= o.x2 and cx < o.x2:
                    cx = o.x2
                    changed = True
        x1, x2 = min(ax, cx), max(ax, cx)
        for o in obstacles:
            if x1 < o.x2 and x2 > o.x:
                if cy >= ay and ay <= o.y and cy > o.y:
                    cy = o.y
                    changed = True
                elif cy < ay and ay >= o.y2 and cy < o.y2:
                    cy = o.y2
                    changed = True
        if not changed:
            break

    cand = Rect(int(min(ax, cx)), int(min(ay, cy)), int(abs(cx - ax)), int(abs(cy - ay)))
    if not _clear_of_all(cand, obstacles):
        for o in obstacles:
            if rects_overlap(cand, o):
                if abs(cx - ax) >= abs(cy - ay):
                    if cy >= ay and ay <= o.y:
                        cy = min(cy, o.y)
                    elif cy < ay and ay >= o.y2:
                        cy = max(cy, o.y2)
                else:
                    if cx >= ax and ax <= o.x:
                        cx = min(cx, o.x)
                    elif cx < ax and ax >= o.x2:
                        cx = max(cx, o.x2)
                cand = Rect(int(min(ax, cx)), int(min(ay, cy)), int(abs(cx - ax)), int(abs(cy - ay)))
    return cand


def point_in_obstacles(px, py, obstacles):
    return any(o.x <= px < o.x2 and o.y <= py < o.y2 for o in obstacles)
