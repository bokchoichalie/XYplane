"""Output targets. One drawing routine serves every target; only the QPainter device differs."""

from pathlib import Path

from PySide6.QtCore import QMarginsF, QRectF, QSize, QSizeF, Qt
from PySide6.QtGui import QColor, QImage, QImageWriter, QPageLayout, QPageSize, QPainter, QPdfWriter
from PySide6.QtSvg import QSvgGenerator

from xyplane.plot.render import build_scene, draw_scene

RASTER_FORMATS = {"png": "PNG", "jpg": "JPG", "jpeg": "JPG", "tif": "TIFF", "tiff": "TIFF"}
FORMATS = ("png", "svg", "pdf", "jpg", "tif")
PT_PER_INCH = 72.0
TIFF_LZW = 1
INCH_PER_M = 39.3701


def pixel_size(scene, dpi):
    """Output size in pixels of the page at the given dpi."""
    return round(scene.page_w / PT_PER_INCH * dpi), round(scene.page_h / PT_PER_INCH * dpi)


def is_transparent(fmt, transparent):
    """Whether an export in `fmt` has a transparent page. JPG has no alpha channel, so it keeps the white page."""
    return bool(transparent) and (fmt or "").lower() not in ("jpg", "jpeg")


def _new_image(w, h, dpi, transparent=False):
    image = QImage(max(w, 1), max(h, 1), QImage.Format_ARGB32)
    image.fill(Qt.transparent if transparent else QColor("#FFFFFF"))
    image.setDotsPerMeterX(round(dpi * INCH_PER_M))
    image.setDotsPerMeterY(round(dpi * INCH_PER_M))
    return image


def render_image(graph, project, dpi=300, scale_to=None):
    """The graph as a QImage on a white page. `scale_to` (width, height) overrides the size from dpi."""
    scene = build_scene(graph, project)
    w, h = scale_to or pixel_size(scene, dpi)
    image = _new_image(w, h, dpi)
    p = QPainter(image)
    try:
        draw_scene(scene, p, QRectF(0, 0, image.width(), image.height()))
    finally:
        p.end()
    return image


def paint_image(size_pt, dpi, paint_fn, transparent=False):
    """Render `paint_fn(painter, rect)` into a QImage sized by `size_pt` at `dpi`: white, or transparent when
    `paint_fn` leaves the page unpainted."""
    w_pt, h_pt = size_pt
    image = _new_image(round(w_pt / PT_PER_INCH * dpi), round(h_pt / PT_PER_INCH * dpi), dpi, transparent)
    p = QPainter(image)
    try:
        paint_fn(p, QRectF(0, 0, image.width(), image.height()))
    finally:
        p.end()
    return image


def write_painted(path, fmt, size_pt, dpi, paint_fn, title=None, transparent=False):
    """Write a drawing to `path`. fmt: 'png', 'jpg', 'tif', 'svg' or 'pdf'. `size_pt` is the page
    (width, height) in points. `paint_fn(painter, rect)` draws on `rect`: pixels for raster formats
    (size from `dpi`), points for SVG, device units for PDF. Raster formats get a white background, or a
    transparent one when `transparent` is set (not for JPG); then `paint_fn` must not paint the page itself.
    TIFF is LZW-compressed. `title` is the SVG title."""
    path = Path(path)
    fmt = (fmt or path.suffix.lstrip(".")).lower()
    w_pt, h_pt = size_pt
    if fmt in RASTER_FORMATS:
        image = paint_image(size_pt, dpi, paint_fn, is_transparent(fmt, transparent))
        if fmt in ("jpg", "jpeg"):
            image = image.convertToFormat(QImage.Format_RGB32)
        writer = QImageWriter(str(path), RASTER_FORMATS[fmt].encode())
        if RASTER_FORMATS[fmt] == "TIFF":
            writer.setCompression(TIFF_LZW)
        if not writer.write(image):
            raise OSError(f"could not write {path}")
        return path
    if fmt == "svg":
        gen = QSvgGenerator()
        gen.setFileName(str(path))
        w, h = round(w_pt), round(h_pt)
        gen.setSize(QSize(w, h))
        gen.setViewBox(QRectF(0, 0, w, h))
        gen.setResolution(round(PT_PER_INCH))
        gen.setTitle(title or path.stem)
        device, rect = gen, QRectF(0, 0, w, h)
    elif fmt == "pdf":
        writer = QPdfWriter(str(path))
        writer.setResolution(1200)
        mm = QSizeF(w_pt / PT_PER_INCH * 25.4, h_pt / PT_PER_INCH * 25.4)
        writer.setPageSize(QPageSize(mm, QPageSize.Millimeter))
        writer.setPageMargins(QMarginsF(0, 0, 0, 0), QPageLayout.Millimeter)
        device, rect = writer, None
    else:
        raise ValueError(f"unknown export format: {fmt!r}")
    p = QPainter(device)
    try:
        if rect is None:
            rect = QRectF(0, 0, device.width(), device.height())
        paint_fn(p, rect)
    finally:
        p.end()
    return path


def export(graph, project, path, fmt=None, dpi=300, transparent=False):
    """Write the graph to `path`. fmt: 'png', 'svg', 'pdf' (also 'jpg', 'tif'); by default the file extension.
    Raster formats use `dpi`. SVG and PDF are vector and keep the page size. `transparent` leaves the page
    background out (not for JPG)."""
    path = Path(path)
    fmt = (fmt or path.suffix.lstrip(".")).lower()
    if fmt not in RASTER_FORMATS and fmt not in ("svg", "pdf"):
        raise ValueError(f"unknown export format: {fmt!r}")
    scene = build_scene(graph, project)
    clear = is_transparent(fmt, transparent)
    write_painted(path, fmt, (scene.page_w, scene.page_h), dpi,
                  lambda p, rect: draw_scene(scene, p, rect, transparent=clear), title=graph.name, transparent=clear)
    return path
