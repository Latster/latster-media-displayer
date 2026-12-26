import math
import os
import re

import cairo
import gi

gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, GLib

try:
    from PIL import Image, ImageOps, ImageSequence
except ImportError:
    Image = None
    ImageOps = None
    ImageSequence = None

MIN_FRAME_DELAY_MS = 33
ANIMATION_BUDGET_BYTES = 24 * 1024 * 1024


def _supported_extensions():
    exts = {
        "png", "jpg", "jpeg", "gif", "webp", "bmp", "tif", "tiff",
        "svg", "ico", "avif", "heic", "heif", "jxl", "tga", "qoi",
        "pnm", "ppm", "pgm", "pbm", "xpm", "xbm", "dds", "jp2",
    }
    try:
        for fmt in GdkPixbuf.Pixbuf.get_formats():
            for ext in fmt.get_extensions():
                exts.add(ext.lower())
    except Exception:
        pass
    return frozenset(exts)


SUPPORTED_EXTENSIONS = _supported_extensions()


def natural_sort_key(name):
    parts = re.split(r"(\d+)", name.casefold())
    out = []
    for p in parts:
        out.append((0, int(p)) if p.isdigit() else (1, p))
    return out


def list_folder_images(folder_path):
    if not folder_path or not os.path.isdir(folder_path):
        return []
    files = []
    try:
        entries = os.listdir(folder_path)
    except OSError:
        return []
    for name in sorted(entries, key=natural_sort_key):
        if name.startswith("."):
            continue
        full = os.path.join(folder_path, name)
        if not os.path.isfile(full):
            continue
        ext = os.path.splitext(name)[1].lstrip(".").lower()
        if ext in SUPPORTED_EXTENSIONS:
            files.append(full)
    return files


def compute_draw_box(src_w, src_h, dst_w, dst_h, fit_mode):
    if src_w <= 0 or src_h <= 0 or dst_w <= 0 or dst_h <= 0:
        return 0.0, 0.0, float(dst_w), float(dst_h)
    if fit_mode == "stretch":
        return 0.0, 0.0, float(dst_w), float(dst_h)
    if fit_mode == "center":
        x = (dst_w - src_w) / 2.0
        y = (dst_h - src_h) / 2.0
        return x, y, float(src_w), float(src_h)
    sx = dst_w / float(src_w)
    sy = dst_h / float(src_h)
    scale = max(sx, sy) if fit_mode == "cover" else min(sx, sy)
    w = src_w * scale
    h = src_h * scale
    x = (dst_w - w) / 2.0
    y = (dst_h - h) / 2.0
    return x, y, w, h


def pixbuf_to_target_surface(pb, dst_w, dst_h, fit_mode):
    dst_w = max(1, int(dst_w))
    dst_h = max(1, int(dst_h))
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, dst_w, dst_h)
    cr = cairo.Context(surface)
    src_w, src_h = pb.get_width(), pb.get_height()
    dx, dy, dw, dh = compute_draw_box(src_w, src_h, dst_w, dst_h, fit_mode)
    if dw <= 0 or dh <= 0:
        return surface
    cr.save()
    cr.translate(dx, dy)
    cr.scale(dw / float(src_w), dh / float(src_h))
    Gdk.cairo_set_source_pixbuf(cr, pb, 0, 0)
    pattern = cr.get_source()
    if dw != src_w or dh != src_h:
        pattern.set_filter(cairo.FILTER_BILINEAR)
    cr.paint()
    cr.restore()
    surface.flush()
    return surface


def _pil_to_pixbuf(pil_img):
    rgba = pil_img.convert("RGBA")
    w, h = rgba.size
    data = GLib.Bytes.new(rgba.tobytes())
    return GdkPixbuf.Pixbuf.new_from_bytes(
        data, GdkPixbuf.Colorspace.RGB, True, 8, w, h, w * 4
    )


def _load_static_pixbuf(path, dst_w, dst_h, fit_mode):
    try:
        fmt, orig_w, orig_h = GdkPixbuf.Pixbuf.get_file_info(path)
    except Exception:
        fmt, orig_w, orig_h = None, 0, 0

    is_svg = fmt is not None and fmt.get_name() == "svg"
    try:
        if is_svg:
            if fit_mode == "stretch":
                pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, dst_w, dst_h, False)
            elif fit_mode == "center":
                pb = GdkPixbuf.Pixbuf.new_from_file(path)
            else:
                _, _, dw, dh = compute_draw_box(max(1, orig_w), max(1, orig_h), dst_w, dst_h, fit_mode)
                pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(
                    path, max(1, int(round(dw))), max(1, int(round(dh))), True
                )
        elif orig_w > 0 and orig_h > 0 and fit_mode != "center":
            max_target = max(dst_w, dst_h)
            if fit_mode == "cover":
                scale = max(dst_w / float(orig_w), dst_h / float(orig_h))
                tw = max(1, int(math.ceil(orig_w * scale)))
                th = max(1, int(math.ceil(orig_h * scale)))
            elif fit_mode == "contain":
                scale = min(dst_w / float(orig_w), dst_h / float(orig_h))
                tw = max(1, int(math.ceil(orig_w * scale)))
                th = max(1, int(math.ceil(orig_h * scale)))
            else:
                tw, th = dst_w, dst_h
            if tw < orig_w and th < orig_h and max_target > 0:
                pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, tw, th, fit_mode != "stretch")
            else:
                pb = GdkPixbuf.Pixbuf.new_from_file(path)
        else:
            pb = GdkPixbuf.Pixbuf.new_from_file(path)
        oriented = pb.apply_embedded_orientation()
        if oriented is not None:
            pb = oriented
        return pb
    except Exception:
        if Image is None:
            return None
        try:
            with Image.open(path) as img:
                if ImageOps is not None:
                    img = ImageOps.exif_transpose(img)
                return _pil_to_pixbuf(img)
        except Exception:
            return None


class StaticMedia:
    def __init__(self, path, surface):
        self.path = path
        self.surface = surface
        self.is_animated = False

    def current_surface(self):
        return self.surface

    def next_delay_ms(self):
        return None

    def advance(self):
        return False

    def release(self):
        self.surface = None


class CachedAnimationMedia:
    def __init__(self, path, frames, delays):
        self.path = path
        self.frames = frames
        self.delays = delays
        self.index = 0
        self.is_animated = len(frames) > 1

    def current_surface(self):
        return self.frames[self.index] if self.frames else None

    def next_delay_ms(self):
        if not self.is_animated:
            return None
        return max(MIN_FRAME_DELAY_MS, int(self.delays[self.index]))

    def advance(self):
        if not self.is_animated:
            return False
        self.index = (self.index + 1) % len(self.frames)
        return True

    def release(self):
        self.frames = []
        self.delays = []


def _advance_timeval(tv, delay_ms):
    tv.tv_usec += max(1, int(delay_ms)) * 1000
    tv.tv_sec += tv.tv_usec // 1000000
    tv.tv_usec %= 1000000


class StreamingPixbufAnimationMedia:
    def __init__(self, path, anim, dst_w, dst_h, fit_mode):
        self.path = path
        self.anim = anim
        self.tv = GLib.TimeVal()
        self.tv.tv_sec = 1000
        self.tv.tv_usec = 0
        self.iter = anim.get_iter(self.tv)
        self.dst_w = dst_w
        self.dst_h = dst_h
        self.fit_mode = fit_mode
        self.is_animated = True
        self.surface = self._render_current()

    def _render_current(self):
        pb = self.iter.get_pixbuf()
        if pb is None:
            return None
        return pixbuf_to_target_surface(pb, self.dst_w, self.dst_h, self.fit_mode)

    def current_surface(self):
        return self.surface

    def next_delay_ms(self):
        delay = self.iter.get_delay_time()
        if delay < 0:
            return None
        return max(MIN_FRAME_DELAY_MS, int(delay))

    def advance(self):
        if self.iter is None:
            return False
        delay = self.iter.get_delay_time()
        if delay < 0:
            return False
        _advance_timeval(self.tv, delay)
        self.iter.advance(self.tv)
        self.surface = self._render_current()
        return self.surface is not None

    def release(self):
        self.surface = None
        self.iter = None
        self.anim = None


class StreamingPilAnimationMedia:
    def __init__(self, path, dst_w, dst_h, fit_mode):
        self.path = path
        self.dst_w = dst_w
        self.dst_h = dst_h
        self.fit_mode = fit_mode
        self.img = Image.open(path)
        self.n_frames = max(1, getattr(self.img, "n_frames", 1))
        self.index = 0
        self.is_animated = self.n_frames > 1
        self.surface = None
        self.delay_ms = 100
        self._load_frame(0)

    def _load_frame(self, idx):
        self.img.seek(idx)
        self.delay_ms = max(MIN_FRAME_DELAY_MS, int(self.img.info.get("duration", 100) or 100))
        pb = _pil_to_pixbuf(self.img)
        self.surface = pixbuf_to_target_surface(pb, self.dst_w, self.dst_h, self.fit_mode)

    def current_surface(self):
        return self.surface

    def next_delay_ms(self):
        if not self.is_animated:
            return None
        return self.delay_ms

    def advance(self):
        if not self.is_animated or self.img is None:
            return False
        self.index = (self.index + 1) % self.n_frames
        try:
            self._load_frame(self.index)
        except Exception:
            return False
        return self.surface is not None

    def release(self):
        self.surface = None
        if self.img is not None:
            try:
                self.img.close()
            except Exception:
                pass
            self.img = None


def _try_load_pil_animation(path, dst_w, dst_h, fit_mode):
    if Image is None or ImageSequence is None:
        return None
    try:
        with Image.open(path) as img:
            if not getattr(img, "is_animated", False):
                return None
            n_frames = getattr(img, "n_frames", 1)
            if n_frames <= 1:
                return None
            est_bytes = n_frames * dst_w * dst_h * 4
            if est_bytes > ANIMATION_BUDGET_BYTES:
                return StreamingPilAnimationMedia(path, dst_w, dst_h, fit_mode)
            frames = []
            delays = []
            for frame in ImageSequence.Iterator(img):
                delay = frame.info.get("duration", 100)
                delays.append(max(MIN_FRAME_DELAY_MS, int(delay or 100)))
                pb = _pil_to_pixbuf(frame)
                frames.append(pixbuf_to_target_surface(pb, dst_w, dst_h, fit_mode))
            if len(frames) > 1:
                return CachedAnimationMedia(path, frames, delays)
    except Exception:
        return None
    return None


def _try_load_gdk_animation(path, dst_w, dst_h, fit_mode):
    try:
        anim = GdkPixbuf.PixbufAnimation.new_from_file(path)
    except Exception:
        return None
    if anim is None or anim.is_static_image():
        return None

    frame_budget = max(2, ANIMATION_BUDGET_BYTES // max(1, dst_w * dst_h * 4))
    tv = GLib.TimeVal()
    tv.tv_sec = 1000
    tv.tv_usec = 0
    it = anim.get_iter(tv)
    frames = []
    delays = []
    first_sig = None
    while len(frames) <= frame_budget:
        delay = it.get_delay_time()
        if delay < 0:
            break
        pb = it.get_pixbuf()
        if pb is None:
            break
        sig = (pb.get_width(), pb.get_height(), hash(pb.get_pixels()[:512]))
        if first_sig is None:
            first_sig = sig
        elif len(frames) >= 2 and sig == first_sig:
            break
        frames.append(pixbuf_to_target_surface(pb, dst_w, dst_h, fit_mode))
        delays.append(max(MIN_FRAME_DELAY_MS, int(delay)))
        _advance_timeval(tv, delay)
        it.advance(tv)

    if len(frames) <= 1:
        return None
    if len(frames) > frame_budget:
        frames.clear()
        return StreamingPixbufAnimationMedia(path, anim, dst_w, dst_h, fit_mode)
    return CachedAnimationMedia(path, frames, delays)


def load_media(path, dst_w, dst_h, fit_mode="cover"):
    if not path or not os.path.isfile(path):
        return None
    dst_w = max(1, int(dst_w))
    dst_h = max(1, int(dst_h))
    ext = os.path.splitext(path)[1].lstrip(".").lower()

    if ext == "gif":
        pil_anim = _try_load_pil_animation(path, dst_w, dst_h, fit_mode)
        if pil_anim is not None:
            return pil_anim
        gdk_anim = _try_load_gdk_animation(path, dst_w, dst_h, fit_mode)
        if gdk_anim is not None:
            return gdk_anim
    elif ext == "webp":
        pil_anim = _try_load_pil_animation(path, dst_w, dst_h, fit_mode)
        if pil_anim is not None:
            return pil_anim

    pb = _load_static_pixbuf(path, dst_w, dst_h, fit_mode)
    if pb is None:
        return None
    surface = pixbuf_to_target_surface(pb, dst_w, dst_h, fit_mode)
    return StaticMedia(path, surface)
