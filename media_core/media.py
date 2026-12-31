import math
import os
import re

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QGuiApplication, QImage, QImageIOHandler, QImageReader, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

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
        for fmt in QImageReader.supportedImageFormats():
            exts.add(bytes(fmt).decode("ascii", errors="ignore").lower())
    except Exception:
        pass
    if Image is not None:
        try:
            Image.init()
            for ext in Image.EXTENSION:
                exts.add(ext.lstrip(".").lower())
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


def _pil_to_qimage(pil_img, dst_w, dst_h, fit_mode, fast=False):
    dst_w = max(1, int(dst_w))
    dst_h = max(1, int(dst_h))
    src_w, src_h = pil_img.size
    if src_w <= 0 or src_h <= 0:
        return None
    if fit_mode == "center":
        crop_w = min(src_w, dst_w)
        crop_h = min(src_h, dst_h)
        if crop_w < src_w or crop_h < src_h:
            sx1 = (src_w - crop_w) // 2
            sy1 = (src_h - crop_h) // 2
            pil_img = pil_img.crop((sx1, sy1, sx1 + crop_w, sy1 + crop_h))
    rgba = pil_img.convert("RGBA")
    src_w, src_h = rgba.size
    if src_w <= 0 or src_h <= 0:
        return None
    dx, dy, dw, dh = compute_draw_box(src_w, src_h, dst_w, dst_h, fit_mode)
    tw = max(1, int(round(dw)))
    th = max(1, int(round(dh)))
    resampling = Image.Resampling.BILINEAR if fast else Image.Resampling.LANCZOS

    if fit_mode != "center" and (tw != src_w or th != src_h):
        rgba = rgba.resize((tw, th), resampling)
        src_w, src_h = tw, th

    if src_w == dst_w and src_h == dst_h and int(round(dx)) == 0 and int(round(dy)) == 0:
        canvas = rgba
    else:
        canvas = Image.new("RGBA", (dst_w, dst_h), (0, 0, 0, 0))
        ox = int(round((dst_w - src_w) / 2.0))
        oy = int(round((dst_h - src_h) / 2.0))
        canvas.paste(rgba, (ox, oy))

    raw = canvas.tobytes("raw", "RGBA")
    return QImage(raw, dst_w, dst_h, dst_w * 4, QImage.Format.Format_RGBA8888).copy()


def _qimage_to_target(src_img, dst_w, dst_h, fit_mode):
    if src_img is None or src_img.isNull():
        return None
    dst_w = max(1, int(dst_w))
    dst_h = max(1, int(dst_h))
    out = QImage(dst_w, dst_h, QImage.Format.Format_ARGB32_Premultiplied)
    out.fill(Qt.GlobalColor.transparent)
    dx, dy, dw, dh = compute_draw_box(src_img.width(), src_img.height(), dst_w, dst_h, fit_mode)
    painter = QPainter(out)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    painter.drawImage(QRectF(dx, dy, dw, dh), src_img, QRectF(0, 0, src_img.width(), src_img.height()))
    painter.end()
    return out


def _load_svg_qimage(path, dst_w, dst_h, fit_mode):
    renderer = QSvgRenderer(path)
    if not renderer.isValid():
        return None
    sz = renderer.defaultSize()
    orig_w = max(1, sz.width()) if sz.isValid() else dst_w
    orig_h = max(1, sz.height()) if sz.isValid() else dst_h
    dx, dy, dw, dh = compute_draw_box(orig_w, orig_h, dst_w, dst_h, fit_mode)
    out = QImage(max(1, int(dst_w)), max(1, int(dst_h)), QImage.Format.Format_ARGB32_Premultiplied)
    out.fill(Qt.GlobalColor.transparent)
    painter = QPainter(out)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    renderer.render(painter, QRectF(dx, dy, dw, dh))
    painter.end()
    return out


def _load_static_qimage(path, dst_w, dst_h, fit_mode):
    ext = os.path.splitext(path)[1].lstrip(".").lower()
    if ext == "svg":
        svg_img = _load_svg_qimage(path, dst_w, dst_h, fit_mode)
        if svg_img is not None:
            return svg_img

    if Image is not None:
        try:
            with Image.open(path) as img:
                if ImageOps is not None:
                    img = ImageOps.exif_transpose(img)
                return _pil_to_qimage(img, dst_w, dst_h, fit_mode, fast=False)
        except Exception:
            pass

    reader = QImageReader(path)
    reader.setAutoTransform(True)
    orig = reader.size()
    xform = reader.transformation()
    rotated = bool(xform & QImageIOHandler.Transformation.TransformationRotate90)
    if orig.isValid() and fit_mode != "center":
        eff_w = orig.height() if rotated else orig.width()
        eff_h = orig.width() if rotated else orig.height()
        _, _, dw, dh = compute_draw_box(eff_w, eff_h, dst_w, dst_h, fit_mode)
        tw, th = max(1, int(math.ceil(dw))), max(1, int(math.ceil(dh)))
        if tw < eff_w and th < eff_h:
            reader.setScaledSize(QSize(th, tw) if rotated else QSize(tw, th))
    qimg = reader.read()
    return _qimage_to_target(qimg, dst_w, dst_h, fit_mode)


class StaticMedia:
    def __init__(self, path, image):
        self.path = path
        self.image = image
        self._pixmap = None
        self.is_animated = False

    def current_image(self):
        return self.image

    def current_pixmap(self):
        if self._pixmap is None and self.image is not None and QGuiApplication.instance() is not None:
            self._pixmap = QPixmap.fromImage(self.image)
        return self._pixmap

    def next_delay_ms(self):
        return None

    def advance(self):
        return False

    def release(self):
        self.image = None
        self._pixmap = None


class CachedAnimationMedia:
    def __init__(self, path, frames, delays):
        self.path = path
        self.frames = frames
        self.delays = delays
        self._cached_index = -1
        self._cached_pixmap = None
        self.index = 0
        self.is_animated = len(frames) > 1

    def current_image(self):
        return self.frames[self.index] if self.frames else None

    def current_pixmap(self):
        if not self.frames or QGuiApplication.instance() is None:
            return None
        if self._cached_index != self.index or self._cached_pixmap is None:
            self._cached_pixmap = QPixmap.fromImage(self.frames[self.index])
            self._cached_index = self.index
        return self._cached_pixmap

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
        self._cached_index = -1
        self._cached_pixmap = None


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
        self.image = None
        self._pixmap = None
        self.delay_ms = 100
        self._load_frame(0)

    def _load_frame(self, idx):
        self.img.seek(idx)
        self.delay_ms = max(MIN_FRAME_DELAY_MS, int(self.img.info.get("duration", 100) or 100))
        self.image = _pil_to_qimage(self.img, self.dst_w, self.dst_h, self.fit_mode, fast=True)
        self._pixmap = None

    def current_image(self):
        return self.image

    def current_pixmap(self):
        if self._pixmap is None and self.image is not None and QGuiApplication.instance() is not None:
            self._pixmap = QPixmap.fromImage(self.image)
        return self._pixmap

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
        return self.image is not None

    def release(self):
        self.image = None
        self._pixmap = None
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
                qimg = _pil_to_qimage(frame, dst_w, dst_h, fit_mode, fast=True)
                if qimg is not None:
                    frames.append(qimg)
            if len(frames) > 1:
                return CachedAnimationMedia(path, frames, delays)
    except Exception:
        return None
    return None


def load_media(path, dst_w, dst_h, fit_mode="cover"):
    if not path or not os.path.isfile(path):
        return None
    dst_w = max(1, int(dst_w))
    dst_h = max(1, int(dst_h))
    ext = os.path.splitext(path)[1].lstrip(".").lower()

    if ext in ("gif", "webp"):
        pil_anim = _try_load_pil_animation(path, dst_w, dst_h, fit_mode)
        if pil_anim is not None:
            return pil_anim

    qimg = _load_static_qimage(path, dst_w, dst_h, fit_mode)
    if qimg is None or qimg.isNull():
        return None
    return StaticMedia(path, qimg)
