"""Reference renderer and text measurer for the browser build, backed by the real Qt.

Run it under an interpreter that has the real PySide6 and keep `web/py` off its path: the stand-in package has the
same name. One JSON request per line on stdin, one JSON reply per line on stdout. See fakehost.py for the client.
"""

import html.parser
import json
import math
import os
import re
import sys
import traceback

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if sys.platform == "win32" and os.environ["QT_QPA_PLATFORM"] == "offscreen":
    # The offscreen plugin has no font database of its own on Windows; without this every family falls back to a
    # placeholder face with no descent.
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

from PySide6.QtCore import QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import (QBrush, QColor, QConicalGradient, QFont, QFontDatabase, QFontMetricsF, QGradient,  # noqa: E402
                           QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient,
                           QTransform)
from PySide6.QtSvg import QSvgRenderer  # noqa: E402

KAPPA = 0.5522847498
DEFAULT_PEN = ["#000000", 1, 1, 1, 2, 0, 0, 0]
DEFAULT_FONT = '12px "Segoe UI", sans-serif'
UI_FONT = '12px "Segoe UI Variable Text", "Segoe UI", system-ui, sans-serif'
PERIODS = 8
BAYER = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5]
DENSITY = [0.94, 0.88, 0.63, 0.5, 0.37, 0.12, 0.06]
INK = "#0B2242"
PANEL = "#F8FAFD"
FORMAT = QImage.Format.Format_ARGB32_Premultiplied

_app = None


def app():
    global _app
    if _app is None:
        _app = QGuiApplication.instance() or QGuiApplication(["qtserver"])
    return _app


# ------------------------------------------------------------------------------------------------- fonts

_WEIGHTS = [(100, QFont.Weight.Thin), (200, QFont.Weight.ExtraLight), (300, QFont.Weight.Light),
            (400, QFont.Weight.Normal), (500, QFont.Weight.Medium), (600, QFont.Weight.DemiBold),
            (700, QFont.Weight.Bold), (800, QFont.Weight.ExtraBold), (900, QFont.Weight.Black)]
_STRETCH = {"ultra-condensed": 50, "extra-condensed": 62, "condensed": 75, "semi-condensed": 87,
            "semi-expanded": 112, "expanded": 125, "extra-expanded": 150, "ultra-expanded": 200}
_GENERIC = {"serif": QFont.StyleHint.Serif, "sans-serif": QFont.StyleHint.SansSerif,
            "monospace": QFont.StyleHint.Monospace, "ui-monospace": QFont.StyleHint.Monospace,
            "cursive": QFont.StyleHint.Cursive, "fantasy": QFont.StyleHint.Fantasy,
            "system-ui": QFont.StyleHint.SansSerif}
_SIZE = re.compile(r"(\d+(?:\.\d+)?)px")
_FAMILY = re.compile(r'\s*(?:"([^"]*)"|\'([^\']*)\'|([^,"\']+))\s*(?:,|$)')
_font_cache = {}


def parse_font(css):
    """The QFont for a css font string of the form QFont._css() produces."""
    f = _font_cache.get(css)
    if f is not None:
        return f
    app()
    m = _SIZE.search(css)
    if m:
        head, size, tail = css[:m.start()].split(), float(m.group(1)), css[m.end():]
    else:
        head, size, tail = [], 12.0, css
    font = QFont()
    for word in head:
        if word in ("italic", "oblique"):
            font.setStyle(QFont.Style.StyleItalic if word == "italic" else QFont.Style.StyleOblique)
        elif word == "small-caps":
            font.setCapitalization(QFont.Capitalization.SmallCaps)
        elif word == "bold":
            font.setWeight(QFont.Weight.Bold)
        elif word.isdigit():
            n = int(word)
            font.setWeight(min(_WEIGHTS, key=lambda e: abs(e[0] - n))[1])
        elif word in _STRETCH:
            font.setStretch(_STRETCH[word])
    families = []
    hint = None
    for a, b, c in _FAMILY.findall(tail):
        name = (a or b or c).strip()
        if not name:
            continue
        if c and name.lower() in _GENERIC:
            hint = hint or _GENERIC[name.lower()]
        else:
            families.append(name)
    if families:
        font.setFamily(families[0])
        font.setFamilies(families)
    if hint is not None:
        font.setStyleHint(hint)
    if abs(size - round(size)) < 1e-6:
        font.setPixelSize(max(1, int(round(size))))
    else:
        dpi = QGuiApplication.primaryScreen().logicalDotsPerInchY() or 96.0
        font.setPointSizeF(size * 72.0 / dpi)
    _font_cache[css] = font
    return font


def font_px(css):
    m = _SIZE.search(css)
    return float(m.group(1)) if m else 12.0


def measure(css, text):
    fm = QFontMetricsF(parse_font(css))
    if not text:
        return [0.0, fm.ascent(), fm.descent(), 0.0, 0.0, fm.leading()]
    return [fm.horizontalAdvance(text), fm.ascent(), fm.descent(), max(0.0, -fm.rightBearing(text[-1])),
            max(0.0, -fm.tightBoundingRect(text).top()), fm.leading()]


# ------------------------------------------------------------------------------------------------- paths

def rect_path(x, y, w, h):
    return [0, x, y, 1, x + w, y, 1, x + w, y + h, 1, x, y + h, 3]


def ellipse_path(cx, cy, rx, ry):
    kx, ky = rx * KAPPA, ry * KAPPA
    return [0, cx + rx, cy,
            2, cx + rx, cy + ky, cx + kx, cy + ry, cx, cy + ry,
            2, cx - kx, cy + ry, cx - rx, cy + ky, cx - rx, cy,
            2, cx - rx, cy - ky, cx - kx, cy - ry, cx, cy - ry,
            2, cx + kx, cy - ry, cx + rx, cy - ky, cx + rx, cy,
            3]


def round_rect_path(x, y, w, h, rx, ry):
    rx = max(0, min(rx, w / 2))
    ry = max(0, min(ry, h / 2))
    if rx == 0 or ry == 0:
        return rect_path(x, y, w, h)
    kx, ky = rx * KAPPA, ry * KAPPA
    r, b = x + w, y + h
    return [0, x + rx, y,
            1, r - rx, y,
            2, r - rx + kx, y, r, y + ry - ky, r, y + ry,
            1, r, b - ry,
            2, r, b - ry + ky, r - rx + kx, b, r - rx, b,
            1, x + rx, b,
            2, x + rx - kx, b, x, b - ry + ky, x, b - ry,
            1, x, y + ry,
            2, x, y + ry - ky, x + rx - kx, y, x + rx, y,
            3]


def poly_path(pts, close):
    out = []
    for i in range(0, len(pts) - 1, 2):
        out += [0 if i == 0 else 1, pts[i], pts[i + 1]]
    if close and out:
        out.append(3)
    return out


def lines_path(pts):
    out = []
    for i in range(0, len(pts) - 3, 4):
        out += [0, pts[i], pts[i + 1], 1, pts[i + 2], pts[i + 3]]
    return out


def path_box(p):
    xs, ys = [], []
    i = 0
    while i < len(p):
        c = p[i]
        i += 1
        n = 2 if c in (0, 1) else 6 if c == 2 else 0
        for k in range(0, n, 2):
            xs.append(p[i + k])
            ys.append(p[i + k + 1])
        i += n
    if not xs:
        return [0, 0, 0, 0]
    return [min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)]


def to_qpath(p, eo=False):
    path = QPainterPath()
    path.setFillRule(Qt.FillRule.OddEvenFill if eo else Qt.FillRule.WindingFill)
    i = 0
    while i < len(p):
        c = p[i]
        i += 1
        if c == 0:
            path.moveTo(p[i], p[i + 1])
            i += 2
        elif c == 1:
            path.lineTo(p[i], p[i + 1])
            i += 2
        elif c == 2:
            path.cubicTo(p[i], p[i + 1], p[i + 2], p[i + 3], p[i + 4], p[i + 5])
            i += 6
        elif c == 3:
            path.closeSubpath()
        else:
            break
    return path


def point_path(x, y, pen):
    w = pen[1] if pen[1] > 0 else 1
    return ellipse_path(x, y, w / 2, w / 2) if pen[2] == 2 else rect_path(x - w / 2, y - w / 2, w, w)


# ------------------------------------------------------------------------------------------------- colors, paints

_RGBA = re.compile(r"^rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*(?:,\s*([\d.]+)\s*)?\)$")


def color(css):
    if isinstance(css, (list, tuple)):
        return QColor(0, 0, 0)
    s = str(css).strip()
    if s.startswith("#"):
        h = s[1:]
        try:
            if len(h) == 3:
                return QColor(*[int(c * 2, 16) for c in h])
            if len(h) == 4:
                r, g, b, a = [int(c * 2, 16) for c in h]
                return QColor(r, g, b, a)
            if len(h) == 6:
                return QColor(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
            if len(h) == 8:
                return QColor(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), int(h[6:8], 16))
        except ValueError:
            pass
        return QColor(0, 0, 0)
    m = _RGBA.match(s)
    if m:
        a = float(m.group(4)) if m.group(4) is not None else 1.0
        return QColor(round(float(m.group(1))), round(float(m.group(2))), round(float(m.group(3))),
                      round(max(0.0, min(1.0, a)) * 255))
    if s == "transparent":
        return QColor(0, 0, 0, 0)
    c = QColor(s)
    return c if c.isValid() else QColor(0, 0, 0)


_hatch_cache = {}


def hatch_image(style, fg, bg):
    key = (style, fg, bg)
    img = _hatch_cache.get(key)
    if img is not None:
        return img
    if style <= 8:
        img = QImage(4, 4, FORMAT)
        img.fill(color(bg) if bg else Qt.GlobalColor.transparent)
        level = DENSITY[style - 2] * 16
        c = color(fg)
        for i in range(16):
            if BAYER[i] < level:
                img.setPixelColor(i % 4, i // 4, c)
    else:
        img = QImage(8, 8, FORMAT)
        img.fill(color(bg) if bg else Qt.GlobalColor.transparent)
        q = QPainter(img)
        q.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = QPen(color(fg))
        pen.setWidthF(1)
        q.setPen(pen)
        if style in (9, 11):
            q.drawLine(QPointF(0, 4.5), QPointF(8, 4.5))
        if style in (10, 11):
            q.drawLine(QPointF(4.5, 0), QPointF(4.5, 8))
        if style in (12, 14):
            q.drawLine(QPointF(0, 8), QPointF(8, 0))
            q.drawLine(QPointF(-1, 1), QPointF(1, -1))
            q.drawLine(QPointF(7, 9), QPointF(9, 7))
        if style in (13, 14):
            q.drawLine(QPointF(0, 0), QPointF(8, 8))
            q.drawLine(QPointF(-1, 7), QPointF(1, 9))
            q.drawLine(QPointF(7, -1), QPointF(9, 1))
        q.end()
    _hatch_cache[key] = img
    return img


_SPREAD = [QGradient.Spread.PadSpread, QGradient.Spread.ReflectSpread, QGradient.Spread.RepeatSpread]


def set_stops(g, stops):
    last = 0.0
    out = []
    for i in range(0, len(stops) - 1, 2):
        last = min(1.0, max(last, float(stops[i])))
        out.append((last, color(stops[i + 1])))
    g.setStops(out)


def paint_brush(paint, bo, box):
    """The QBrush of a display-list paint; `box` is the bounding box that object-bounding mode refers to."""
    if isinstance(paint, str):
        return QBrush(color(paint))
    if not paint:
        return QBrush(Qt.BrushStyle.NoBrush)
    if paint[0] == "h":
        return QBrush(hatch_image(paint[1], paint[2], paint[3]))

    def mp(mode, x, y):
        return (box[0] + x * box[2], box[1] + y * box[3]) if mode == 2 else (x, y)

    kind = paint[1]
    if kind == 0:
        _, _, x1, y1, x2, y2, spread, mode, stops = paint
        a, b = mp(mode, x1, y1), mp(mode, x2, y2)
        g = QLinearGradient(a[0], a[1], b[0], b[1])
    elif kind == 1:
        _, _, cx, cy, r, fx, fy, fr, spread, mode, stops = paint
        c, f = mp(mode, cx, cy), mp(mode, fx, fy)
        scale = max(box[2], box[3]) if mode == 2 else 1
        g = QRadialGradient(QPointF(c[0], c[1]), r * scale, QPointF(f[0], f[1]), fr * scale)
    else:
        _, _, cx, cy, angle, spread, mode, stops = paint
        c = mp(mode, cx, cy)
        g = QConicalGradient(QPointF(c[0], c[1]), angle)
    if kind != 2:
        g.setSpread(_SPREAD[spread] if 0 <= spread < 3 else _SPREAD[0])
    set_stops(g, stops)
    return QBrush(g)


_COMP = {"source-over": "SourceOver", "destination-over": "DestinationOver", "source-in": "SourceIn",
         "destination-in": "DestinationIn", "source-out": "SourceOut", "destination-out": "DestinationOut",
         "source-atop": "SourceAtop", "destination-atop": "DestinationAtop", "xor": "Xor", "lighter": "Plus",
         "copy": "Source", "multiply": "Multiply", "screen": "Screen", "overlay": "Overlay", "darken": "Darken",
         "lighten": "Lighten", "color-dodge": "ColorDodge", "color-burn": "ColorBurn", "hard-light": "HardLight",
         "soft-light": "SoftLight", "difference": "Difference", "exclusion": "Exclusion"}


def comp_mode(name):
    return getattr(QPainter.CompositionMode, "CompositionMode_" + _COMP.get(name, "SourceOver"))


# ------------------------------------------------------------------------------------------------- images

_images = {}


def _local(url):
    if url.startswith("file:///"):
        url = url[8:]
    elif url.startswith("file://"):
        url = url[7:]
    return url


def svg_renderer(url):
    path = _local(url).partition("\x00")[0]
    key = (url, "svg")
    if key not in _images:
        renderer = QSvgRenderer(path) if os.path.isfile(path) else None
        _images[key] = renderer if renderer is not None and renderer.isValid() else None
    return _images[key]


def load_image(url, k):
    """(raster, factor, natural width, natural height) of an image file, or None. SVG is rasterized `k` times larger."""
    # After a mark that no path contains comes the version of a file that was written again.
    path = _local(url).partition("\x00")[0]
    key = (url, k if path.lower().endswith(".svg") else 1)
    if key in _images:
        return _images[key]
    result = None
    try:
        if os.path.isfile(path):
            if path.lower().endswith(".svg"):
                r = QSvgRenderer(path)
                if r.isValid():
                    size = r.defaultSize()
                    iw, ih = max(1, size.width()), max(1, size.height())
                    img = QImage(max(1, math.ceil(iw * k)), max(1, math.ceil(ih * k)), FORMAT)
                    img.fill(Qt.GlobalColor.transparent)
                    q = QPainter(img)
                    r.render(q, QRectF(0, 0, img.width(), img.height()))
                    q.end()
                    result = (img, img.width() / iw, iw, ih)
            else:
                img = QImage(path)
                if not img.isNull():
                    result = (img.convertToFormat(FORMAT), 1.0, img.width(), img.height())
    except Exception:
        result = None
    _images[key] = result
    return result


# ------------------------------------------------------------------------------------------------- disabled look

_gray_tables = {}


def gray_table(css):
    """The table of js/paint.js: from black over the background colour to white."""
    found = _gray_tables.get(css)
    if found is None:
        m = re.fullmatch(r"#([0-9a-fA-F]{2})([0-9a-fA-F]{2})([0-9a-fA-F]{2})", css or "")
        bg = [int(v, 16) for v in m.groups()] if m else [255, 255, 255]
        rows = [bytes([(v * (i << 1)) >> 8 for i in range(128)] + [min(v + (i << 1), 255) for i in range(128)])
                for v in bg]
        r, g, b = bg
        intensity = (77 * r + 150 * g + 28 * b) // 255
        far = 191
        if (r - far > g and r - far > b) or (g - far > r and g - far > b) or (b - far > r and b - far > g):
            intensity = min(255, intensity + 91)
        elif intensity <= 128:
            intensity -= 51
        found = _gray_tables[css] = (rows, 130 - int(intensity / 3))
    return found


def gray_pixels(image, css):
    (reds, greens, blues), offset = gray_table(css)
    plain = image.convertToFormat(QImage.Format.Format_ARGB32)
    data = bytearray(plain.constBits())
    for i in range(0, len(data), 4):
        if data[i + 3]:
            at = ((data[i + 2] * 11 + data[i + 1] * 16 + data[i] * 5) >> 5) // 3 + offset
            data[i], data[i + 1], data[i + 2] = blues[at], greens[at], reds[at]
    out = QImage(bytes(data), plain.width(), plain.height(), plain.bytesPerLine(), QImage.Format.Format_ARGB32)
    return out.convertToFormat(FORMAT)


# ------------------------------------------------------------------------------------------------- replay

def make_state():
    return {"T": (1, 0, 0, 1, 0, 0), "pen": DEFAULT_PEN, "brush": 0, "font": DEFAULT_FONT, "flags": 0,
            "spacing": 0.0, "opacity": 1.0, "aa": 0, "smooth": 0, "comp": "source-over", "bo": (0, 0), "clips": ()}


def qt_matrix(m):
    return QTransform(m[0], m[1], m[2], m[3], m[4], m[5])


def compose(b, T):
    """The canvas matrix `base * T`: T applies first."""
    return (b[0] * T[0] + b[2] * T[1], b[1] * T[0] + b[3] * T[1],
            b[0] * T[2] + b[2] * T[3], b[1] * T[2] + b[3] * T[3],
            b[0] * T[4] + b[2] * T[5] + b[4], b[1] * T[4] + b[3] * T[5] + b[5])


def det(T):
    return abs(T[0] * T[3] - T[1] * T[2])


class Replayer:
    def __init__(self, p, base, extent, base_clip=None):
        self.p = p
        self.base = tuple(base)
        self.extent = extent
        self.base_clip = base_clip
        self.applied = None

    def run(self, ops):
        p = self.p
        p.save()
        try:
            self.interpret(ops)
        finally:
            p.restore()

    def interpret(self, ops):
        st = make_state()
        stack = []
        for o in ops:
            c = o[0]
            if c == "s":
                stack.append(dict(st))
            elif c == "r":
                if stack:
                    st = stack.pop()
            elif c == "z":
                st = make_state()
                stack = []
            elif c == "T":
                st["T"] = tuple(o[1:7])
            elif c == "p":
                st["pen"] = o[1]
            elif c == "b":
                st["brush"] = o[1]
            elif c == "f":
                st["font"], st["flags"], st["spacing"] = o[1], o[2], o[3]
            elif c == "o":
                st["opacity"] = o[1]
            elif c == "a":
                st["aa"] = o[1]
                st["smooth"] = o[2]
            elif c == "m":
                st["comp"] = o[1]
            elif c == "bo":
                st["bo"] = (o[1], o[2])
            elif c == "c":
                st["clips"] = self._clip(st, o[1], (o[3], bool(o[2])))
            elif c == "cr":
                st["clips"] = self._clip(st, o[1], (rect_path(o[2], o[3], o[4], o[5]), False))
            elif c == "cn":
                st["clips"] = ()
            elif c == "L":
                self.shape(st, lines_path(o[1:5]), False, False, True)
            elif c == "LS":
                self.shape(st, lines_path(o[1]), False, False, True)
            elif c == "R":
                self.shape(st, rect_path(*o[1:5]), False, True, True)
            elif c == "RR":
                self.shape(st, round_rect_path(*o[1:7]), False, True, True)
            elif c == "E":
                self.shape(st, ellipse_path(*o[1:5]), False, True, True)
            elif c == "PG":
                self.shape(st, poly_path(o[1], True), bool(o[2]), True, True)
            elif c == "PL":
                self.shape(st, poly_path(o[1], False), False, False, True)
            elif c == "PT":
                if st["pen"]:
                    pts = o[1]
                    for i in range(0, len(pts) - 1, 2):
                        self.paint_shape(st, point_path(pts[i], pts[i + 1], st["pen"]), False, st["pen"][0])
            elif c == "P":
                self.shape(st, o[1], bool(o[2]), True, True)
            elif c == "PS":
                self.shape(st, o[1], False, False, True)
            elif c == "FR":
                self.paint_shape(st, rect_path(*o[1:5]), False, o[5])
            elif c == "FP":
                self.paint_shape(st, o[1], bool(o[2]), o[3])
            elif c == "SP":
                self.stroke_with(st, o[1], o[2])
            elif c == "t":
                self.text(st, o[1], o[2], o[3])
            elif c == "I":
                self.image(st, o)
            elif c == "N":
                self.nested(st, o)
            elif c == "fill":
                self.fill_all(st, o[1])

    @staticmethod
    def _clip(st, op, entry):
        return (entry,) if op == 0 else st["clips"] + (entry,)

    # Rebuilds the clip from the base clip when it changed; the rest of the state is set again for every op.
    def sync(self, st):
        p = self.p
        if self.applied is not st["clips"]:
            p.setClipping(False)
            p.setWorldTransform(QTransform())
            if self.base_clip is not None:
                p.setClipPath(self.base_clip, Qt.ClipOperation.ReplaceClip)
            p.setWorldTransform(qt_matrix(self.base))
            for path, eo in st["clips"]:
                p.setClipPath(to_qpath(path, eo), Qt.ClipOperation.IntersectClip)
            self.applied = st["clips"]
        p.setWorldTransform(qt_matrix(compose(self.base, st["T"])))
        p.setOpacity(st["opacity"])
        p.setCompositionMode(comp_mode(st["comp"]))
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, bool(st["smooth"]))
        p.setBrushOrigin(QPointF(st["bo"][0], st["bo"][1]))

    def make_pen(self, st, pen, box):
        cosmetic = bool(pen[7])
        w = pen[1] if (not cosmetic and pen[1] > 0) else 1 / math.sqrt(det(st["T"]) or 1)
        q = QPen()
        q.setBrush(paint_brush(pen[0], st["bo"], box))
        q.setWidthF(w)
        q.setCapStyle([Qt.PenCapStyle.FlatCap, Qt.PenCapStyle.SquareCap, Qt.PenCapStyle.RoundCap][pen[2]]
                      if 0 <= pen[2] <= 2 else Qt.PenCapStyle.FlatCap)
        q.setJoinStyle([Qt.PenJoinStyle.SvgMiterJoin, Qt.PenJoinStyle.BevelJoin, Qt.PenJoinStyle.RoundJoin][pen[3]]
                       if 0 <= pen[3] <= 2 else Qt.PenJoinStyle.SvgMiterJoin)
        q.setMiterLimit(pen[4] if pen[4] > 0 else 2)
        if pen[5]:
            d = [float(v) for v in pen[5]]
            if len(d) % 2:
                d += d
            q.setDashPattern(d)
            q.setDashOffset(pen[6] or 0)
        return q

    def shape(self, st, path, eo, do_fill, do_stroke):
        self.sync(st)
        p = self.p
        qp = to_qpath(path, eo)
        box = path_box(path)
        if do_fill and st["brush"]:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(paint_brush(st["brush"], st["bo"], box))
            p.drawPath(qp)
        if do_stroke and st["pen"]:
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(self.make_pen(st, st["pen"], box))
            self.crisp(st, path)
            p.drawPath(qp)

    def crisp(self, st, path):
        """The page's rule for a stroke without antialiasing: straight, on pixel corners and an odd number of
        device pixels wide, it moves half a pixel."""
        if st["aa"]:
            return
        p = self.p
        m = p.worldTransform()
        if m.m12() or m.m21():
            return
        device = max(1, round(p.pen().widthF() * abs(m.m11())))
        if device % 2 == 0:
            return
        i = 0
        while i < len(path):
            c = path[i]
            i += 1
            if c == 2:
                return
            if c not in (0, 1):
                continue
            x, y = m.m11() * path[i] + m.dx(), m.m22() * path[i + 1] + m.dy()
            if abs(x - round(x)) > 1e-3 or abs(y - round(y)) > 1e-3:
                return
            i += 2
        p.setWorldTransform(QTransform(m.m11(), 0, 0, m.m22(), m.dx() + 0.5, m.dy() + 0.5))

    def paint_shape(self, st, path, eo, paint):
        self.sync(st)
        p = self.p
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(paint_brush(paint, st["bo"], path_box(path)))
        p.drawPath(to_qpath(path, eo))

    def stroke_with(self, st, path, pen):
        if not pen:
            return
        self.sync(st)
        p = self.p
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(self.make_pen(st, pen, path_box(path)))
        self.crisp(st, path)
        p.drawPath(to_qpath(path))

    def text(self, st, x, y, text):
        if not st["pen"] or not text:
            return
        self.sync(st)
        p = self.p
        size = font_px(st["font"])
        font = QFont(parse_font(st["font"]))
        if st["spacing"]:
            font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, st["spacing"])
        flags = st["flags"]
        font.setUnderline(bool(flags & 1))
        font.setStrikeOut(bool(flags & 2))
        font.setOverline(bool(flags & 4))
        pen = QPen(paint_brush(st["pen"][0], st["bo"], [x, y - size, 1, size]), 1)
        p.setFont(font)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawText(QPointF(x, y), text)

    def image(self, st, o):
        _, url, sx, sy, sw, sh, dx, dy, dw, dh = o[:10]
        self.sync(st)
        dev = math.sqrt(det(compose(self.base, st["T"])) or 1)
        probe = load_image(url, 1)
        if probe is None:
            return
        _, _, iw, ih = probe
        w = dw or (sw if sw else iw)
        h = dh or (sh if sh else ih)
        if len(o) > 10 and o[10] and w > 0 and h > 0:
            pw = max(1, min(8192, math.ceil(w * dev)))
            ph = max(1, min(8192, math.ceil(h * dev)))
            surface = QImage(pw, ph, FORMAT)
            surface.fill(Qt.GlobalColor.transparent)
            q = QPainter(surface)
            q.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            q.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            Replayer(q, (pw / w, 0, 0, ph / h, -dx * (pw / w), -dy * (ph / h)), [w, h]).image(make_state(), o[:10])
            q.end()
            self.p.drawImage(QRectF(dx, dy, w, h), gray_pixels(surface, o[10]))
            return
        k = 1
        if url.lower().endswith(".svg") and not sw:
            # A browser draws a whole vector image at the size it is asked for, not a scaled bitmap of it.
            renderer = svg_renderer(url)
            if renderer is not None:
                renderer.render(self.p, QRectF(dx, dy, w, h))
                return
        if url.lower().endswith(".svg"):
            ratio = max(w / iw if iw else 1, h / ih if ih else 1)
            k = max(1, min(16, math.ceil(dev * ratio)))
        loaded = load_image(url, k)
        if loaded is None:
            return
        raster, f, _, _ = loaded
        target = QRectF(dx, dy, w, h)
        if st["smooth"]:
            # A smooth picture made smaller takes the mean of the pixels under each new pixel, as a browser
            # does with its better filter and as QPixmap.scaled does on the desktop.
            part = raster.copy(round(sx * f), round(sy * f), round(sw * f), round(sh * f)) if sw else raster
            pw, ph = round(w * dev), round(h * dev)
            if 0 < pw < part.width() and 0 < ph < part.height():
                self.p.drawImage(target, part.scaled(pw, ph, Qt.AspectRatioMode.IgnoreAspectRatio,
                                                     Qt.TransformationMode.SmoothTransformation))
                return
        if sw:
            self.p.drawImage(target, raster, QRectF(sx * f, sy * f, sw * f, sh * f))
        else:
            self.p.drawImage(target, raster)

    def fill_all(self, st, paint):
        self.sync(st)
        w, h = self.extent
        p = self.p
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(paint_brush(paint, st["bo"], [0, 0, w, h]))
        p.drawRect(QRectF(0, 0, w, h))

    def nested(self, st, o):
        _, ops, lw, lh, sx, sy, sw, sh, dx, dy, dw, dh, layer = o[:13]
        gray = o[13] if len(o) > 13 else None
        w = sw or lw
        h = sh or lh
        tw = dw or w
        th = dh or h
        if not w or not h or not ops:
            return
        self.sync(st)
        p = self.p
        kx, ky = tw / w, th / h
        b = self.base
        m = compose(b, st["T"])
        extent = [lw or w, lh or h]
        if layer or gray:
            dev = math.sqrt(abs(b[0] * b[3] - b[1] * b[2])) * math.sqrt(det(st["T"]) or 1)
            pw = max(1, min(8192, math.ceil(tw * dev)))
            ph = max(1, min(8192, math.ceil(th * dev)))
            surface = QImage(pw, ph, FORMAT)
            surface.fill(Qt.GlobalColor.transparent)
            q = QPainter(surface)
            q.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            q.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
            Replayer(q, (pw / w, 0, 0, ph / h, -sx * (pw / w), -sy * (ph / h)), extent).run(ops)
            q.end()
            p.drawImage(QRectF(dx, dy, tw, th), gray_pixels(surface, gray) if gray else surface)
            return
        n = (m[0] * kx, m[1] * kx, m[2] * ky, m[3] * ky,
             m[0] * (dx - sx * kx) + m[2] * (dy - sy * ky) + m[4],
             m[1] * (dx - sx * kx) + m[3] * (dy - sy * ky) + m[5])
        p.save()
        p.setWorldTransform(qt_matrix(m))
        p.setClipRect(QRectF(dx, dy, tw, th), Qt.ClipOperation.IntersectClip)
        # The nested list may replace its own clips but never leaves the clip it was called under.
        p.setWorldTransform(QTransform())
        Replayer(p, n, extent, p.clipPath()).run(ops)
        p.restore()
        self.applied = None


def run_ops(p, ops, base, extent):
    Replayer(p, base, extent).run(ops)


# ------------------------------------------------------------------------------------------------- native controls

def wrap_lines(text, fm, width, wrap):
    out = []
    for raw in text.split("\n"):
        if not wrap or width <= 0:
            out.append(raw)
            continue
        cur = ""
        for word in re.findall(r"\s*\S+|\s+", raw) or [""]:
            trial = cur + word
            if cur and fm.horizontalAdvance(trial.rstrip()) > width:
                out.append(cur.rstrip())
                cur = word.lstrip()
            else:
                cur = trial
            while fm.horizontalAdvance(cur) > width and len(cur) > 1:
                n = len(cur)
                while n > 1 and fm.horizontalAdvance(cur[:n]) > width:
                    n -= 1
                out.append(cur[:n])
                cur = cur[n:]
        out.append(cur.rstrip())
    return out


_BLOCK = {"p", "div", "h1", "h2", "h3", "h4", "ul", "ol", "tr", "hr", "pre", "table", "thead", "tbody"}


class _Text(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lines = [""]
        self.skip = 0
        self.pre = 0

    def newline(self):
        if self.lines[-1] != "":
            self.lines.append("")

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        elif tag == "br":
            self.lines.append("")
        elif tag == "li":
            self.newline()
            self.lines[-1] += chr(0x2022) + " "
        elif tag in _BLOCK:
            self.newline()
            if tag == "pre":
                self.pre += 1
        elif tag in ("td", "th") and self.lines[-1]:
            self.lines[-1] += "    "

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = max(0, self.skip - 1)
        elif tag == "pre":
            self.pre = max(0, self.pre - 1)
            self.newline()
        elif tag in _BLOCK or tag == "li":
            self.newline()

    def handle_data(self, data):
        if self.skip:
            return
        if self.pre:
            parts = data.split("\n")
            self.lines[-1] += parts[0]
            self.lines += parts[1:]
            return
        data = re.sub(r"\s+", " ", data)
        if not self.lines[-1]:
            data = data.lstrip()
        self.lines[-1] += data


def html_lines(src):
    t = _Text()
    t.feed(src or "")
    t.close()
    return [ln.rstrip() for ln in t.lines]


class ScreenRenderer:
    def __init__(self, screen, scale):
        self.screen = screen
        self.S = scale
        self.widgets = screen.get("widgets", {})

    def widget(self, wid):
        return self.widgets.get(str(wid))

    def render(self):
        S = self.S
        sc = self.screen
        W, H = int(sc.get("w", 1280)), int(sc.get("h", 800))
        img = QImage(W * S, H * S, FORMAT)
        img.fill(color(sc.get("bg", "#FFFFFF")))
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        for rid in sc.get("roots", []):
            rec = self.widget(rid)
            if rec is not None and rec.get("vis", True):
                self.root(p, rec, W, H)
        p.end()
        return img

    def px(self, v):
        return v * self.S

    def shadow(self, p, x, y, w, h, dy, blur, alpha):
        # Concentric translucent rounded rectangles stand in for a gaussian box-shadow.
        steps = max(2, int(blur / 2))
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(steps, 0, -1):
            e = blur * i / steps
            c = QColor(11, 34, 66, round(255 * alpha / steps * 1.4))
            p.setBrush(c)
            p.drawRoundedRect(QRectF(self.px(x - e / 2), self.px(y + dy - e / 2 + e / 4),
                                     self.px(w + e), self.px(h + e)), self.px(e), self.px(e))
        p.restore()

    def root(self, p, rec, W, H):
        S = self.S
        g = rec["g"]
        win = rec.get("win") or {}
        kind = win.get("type", "popup")
        op = rec.get("op", 1)
        if kind == "dialog":
            if win.get("modal"):
                p.fillRect(QRectF(0, 0, W * S, H * S), QColor(11, 34, 66, round(0.18 * 255)))
            p.save()
            p.setOpacity(op)
            self.dialog_frame(p, g, win.get("title", ""))
            p.restore()
        elif win.get("shadow"):
            p.save()
            p.setOpacity(op)
            self.shadow(p, g[0], g[1], g[2], g[3], 4, 16, 0.22)
            p.restore()
        self.draw_widget(p, rec, self.px(g[0]), self.px(g[1]))

    def dialog_frame(self, p, g, title):
        S = self.S
        x, y, w, h = g[0], g[1] - 32, g[2], g[3] + 32
        self.shadow(p, x, y, w, h, 8, 28, 0.28)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color("#CBD8E6"))
        p.drawRect(QRectF(self.px(x - 1), self.px(y - 1), self.px(w + 2), self.px(h + 2)))
        p.setBrush(color(PANEL))
        p.drawRect(QRectF(self.px(x), self.px(y), self.px(w), self.px(h)))
        p.setBrush(color("#DDE6F0"))
        p.drawRect(QRectF(self.px(x), self.px(y + 31), self.px(w), self.px(1)))
        css = '600 12px "Segoe UI Variable Text", "Segoe UI", system-ui, sans-serif'
        fm = QFontMetricsF(parse_font(css))
        shown = fm.elidedText(title, Qt.TextElideMode.ElideRight, max(0.0, w - 12 - 4 - 28))
        p.save()
        p.setWorldTransform(QTransform(S, 0, 0, S, 0, 0))
        p.setFont(parse_font(css))
        p.setPen(color(INK))
        p.drawText(QPointF(x + 12, y + (31 - (fm.ascent() + fm.descent())) / 2 + fm.ascent()), shown)
        cx, cy = x + w - 4 - 14, y + 3.5 + 12
        pen = QPen(color("#3B5578"))
        pen.setWidthF(1.4)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawLine(QPointF(cx - 4, cy - 4), QPointF(cx + 4, cy + 4))
        p.drawLine(QPointF(cx + 4, cy - 4), QPointF(cx - 4, cy + 4))
        p.restore()

    def draw_widget(self, p, rec, x, y):
        """Draws a widget whose top left is at device pixel (x, y): its canvas, its native control, its children."""
        if not rec.get("vis", True):
            return
        S = self.S
        g = rec["g"]
        w, h = g[2], g[3]
        op = rec.get("op", 1)
        if op is not None and op < 1:
            tw, th = max(1, math.ceil(w * S)), max(1, math.ceil(h * S))
            tmp = QImage(tw, th, FORMAT)
            tmp.fill(Qt.GlobalColor.transparent)
            q = QPainter(tmp)
            q.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            q.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
            self.draw_content(q, rec, 0.0, 0.0)
            q.end()
            p.save()
            p.setOpacity(op)
            p.drawImage(QPointF(x, y), tmp)
            p.restore()
            return
        self.draw_content(p, rec, x, y)

    def draw_content(self, p, rec, x, y):
        S = self.S
        g = rec["g"]
        w, h = g[2], g[3]
        p.save()
        p.setWorldTransform(QTransform())
        p.setClipRect(QRectF(x, y, w * S, h * S), Qt.ClipOperation.IntersectClip)
        ops = rec.get("ops")
        pw, ph = rec.get("pw", w), rec.get("ph", h)
        if ops is not None and pw > 0 and ph > 0:
            layer = QImage(max(1, round(pw * S)), max(1, round(ph * S)), FORMAT)
            layer.fill(Qt.GlobalColor.transparent)
            q = QPainter(layer)
            q.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            q.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
            run_ops(q, ops, (S, 0, 0, S, 0, 0), [pw, ph])
            q.end()
            p.drawImage(QPointF(x, y), layer)
        kind = rec.get("kind", "box")
        if kind in ("input", "area"):
            self.editor(p, rec, x, y, kind == "area")
        elif kind == "html":
            self.html_control(p, rec, x, y)
        for cid in rec.get("ch", []):
            child = self.widget(cid)
            if child is not None:
                cg = child["g"]
                self.draw_widget(p, child, x + cg[0] * S, y + cg[1] * S)
        p.restore()

    def control_box(self, rec):
        g = rec["g"]
        pad = rec.get("pad") or [0, 0, 0, 0]
        return pad[0], pad[1], max(0.0, g[2] - pad[0] - pad[2]), max(0.0, g[3] - pad[1] - pad[3])

    def editor(self, p, rec, x, y, area):
        S = self.S
        bx, by, bw, bh = self.control_box(rec)
        text = rec.get("text") or ""
        if text:
            if rec.get("password"):
                text = chr(0x2022) * len(text.replace("\n", ""))
            col = rec.get("color") or INK
        else:
            text = rec.get("placeholder") or ""
            col = rec.get("phcolor") or "#8A9BB2"
        if not text:
            return
        css = rec.get("font") or UI_FONT
        font = parse_font(css)
        fm = QFontMetricsF(font)
        lines = wrap_lines(text, fm, bw, bool(rec.get("wrap")) if area else False)
        if not area:
            lines = lines[:1]
        line_h = fm.lineSpacing() if area else fm.ascent() + fm.descent()
        p.save()
        p.setWorldTransform(QTransform(S, 0, 0, S, x, y))
        p.setClipRect(QRectF(bx, by, bw, bh), Qt.ClipOperation.IntersectClip)
        p.setFont(font)
        p.setPen(color(col))
        align = rec.get("align", "left")
        top = by if area else by + (bh - line_h) / 2
        for i, ln in enumerate(lines):
            adv = fm.horizontalAdvance(ln)
            lx = bx if align == "left" else bx + bw - adv if align == "right" else bx + (bw - adv) / 2
            p.drawText(QPointF(lx, top + i * line_h + fm.ascent()), ln)
        p.restore()

    def html_control(self, p, rec, x, y):
        S = self.S
        bx, by, bw, bh = self.control_box(rec)
        css = rec.get("font") or UI_FONT
        font = parse_font(css)
        fm = QFontMetricsF(font)
        lines = []
        for ln in html_lines(rec.get("html", "")):
            lines += wrap_lines(ln, fm, bw, True)
        p.save()
        p.setWorldTransform(QTransform(S, 0, 0, S, x, y))
        p.setClipRect(QRectF(bx, by, bw, bh), Qt.ClipOperation.IntersectClip)
        p.setFont(font)
        p.setPen(color(rec.get("color") or INK))
        for i, ln in enumerate(lines):
            p.drawText(QPointF(bx, by + i * fm.lineSpacing() + fm.ascent()), ln)
        p.restore()


# ------------------------------------------------------------------------------------------------- requests

def handle(req):
    op = req.get("op")
    if op == "measure":
        return measure(req["font"], req["text"])
    if op == "measure_many":
        return [measure(req["font"], t) for t in req["texts"]]
    if op == "families":
        have = {f.lower() for f in QFontDatabase.families()}
        return [c for c in req["candidates"] if c.lower() in have]
    if op == "render":
        scale = int(req.get("scale", 1))
        img = ScreenRenderer(req["screen"], scale).render()
        if not img.save(req["path"], "PNG"):
            raise RuntimeError("cannot write " + req["path"])
        return True
    if op == "pixel":
        img = QImage(req["path"])
        if img.isNull():
            raise RuntimeError("cannot read " + req["path"])
        c = img.pixelColor(int(req["x"]), int(req["y"]))
        return [c.red(), c.green(), c.blue(), c.alpha()]
    if op == "diff_count":
        img = QImage(req["path"])
        if img.isNull():
            raise RuntimeError("cannot read " + req["path"])
        x, y, w, h = req["rect"]
        ref = QColor(*req["ref"])
        n = 0
        for j in range(y, y + h):
            for i in range(x, x + w):
                if img.pixelColor(i, j) != ref:
                    n += 1
        return n
    if op == "size":
        img = QImage(req["path"])
        return [img.width(), img.height()]
    if op == "image":
        import base64
        img = QImage.fromData(base64.b64decode(req["b64"]))
        if not img.isNull():
            _images[(req["key"], 1)] = (img.convertToFormat(FORMAT), 1.0, img.width(), img.height())
        return True
    if op == "pdf":
        # The first page of a PDF as a real reader shows it: its text, and its picture as a PNG file.
        from PySide6.QtCore import QSize
        from PySide6.QtPdf import QPdfDocument
        doc = QPdfDocument()
        doc.load(req["path"])
        doc.render(0, QSize(*req["size"])).save(req["png"], "PNG")
        size = doc.pagePointSize(0)
        return {"pages": doc.pageCount(), "size": [size.width(), size.height()], "text": doc.getAllText(0).text()}
    if op == "encode":
        # One display list as an image file or as RGBA bytes: what the page's `encode-ops` request gives.
        import base64
        from PySide6.QtCore import QBuffer, QIODevice
        w, h = int(req["w"]), int(req["h"])
        fmt = req.get("fmt", "png")
        root = {"id": 1, "p": 0, "g": [0, 0, w, h], "vis": True, "kind": "box", "ch": [], "op": 1.0,
                "win": {"type": "popup", "title": "", "modal": False, "shadow": False},
                "ops": req["ops"], "pw": w, "ph": h}
        screen = {"w": w, "h": h, "bg": req.get("bg") or ("#FFFFFF" if fmt == "jpg" else "rgba(0,0,0,0)"), "roots": [1],
                  "widgets": {"1": root}}
        img = ScreenRenderer(screen, int(req.get("scale", 1))).render()
        if fmt == "raw":
            img = img.convertToFormat(QImage.Format.Format_RGBA8888)
            data = bytes(img.constBits())[:img.width() * img.height() * 4]
        else:
            buffer = QBuffer()
            buffer.open(QIODevice.OpenModeFlag.WriteOnly)
            img.save(buffer, "JPG" if fmt == "jpg" else "PNG", round(100 * float(req.get("quality", 0.92))) if fmt == "jpg" else -1)
            data = bytes(buffer.data())
        return {"w": img.width(), "h": img.height(), "b64": base64.b64encode(data).decode("ascii")}
    if op == "ping":
        return True
    raise ValueError("unknown op " + str(op))


def main():
    out = sys.stdout.buffer
    sys.stdout = sys.stderr
    app()
    for line in sys.stdin.buffer:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line.decode("utf-8"))
            if req.get("op") == "quit":
                break
            reply = {"r": handle(req)}
        except Exception as exc:
            traceback.print_exc()
            reply = {"err": "%s: %s" % (type(exc).__name__, exc)}
        out.write((json.dumps(reply) + "\n").encode("utf-8"))
        out.flush()


if __name__ == "__main__":
    main()
