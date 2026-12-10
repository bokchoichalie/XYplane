"""The graph renderer. build_scene() turns Graph.settings and the project data into page-space geometry
(in pt). draw_scene() paints that geometry on any QPainter. The same scene serves hit tests in the UI."""

import math
from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPainterPathStroker, QPen, QPolygonF, QTransform

from xyplane.plot import scale as sc
from xyplane.plot.data import ColumnIndex, resolve_series
from xyplane.plot.settings import PT_PER_MM, axis_option, canon_kind, effective, series_style

_FONT_PX = 100
HIT_PT = 4.0
LEGEND_PAD = 6.0
LEGEND_SAMPLE = 36.0
LEGEND_MIN_WIDTH = 109.0
TITLE_GAP = 10.0
OUTSIDE_GAP = 3 * PT_PER_MM
ACCENT = "#0992AA"
DASH_PATTERNS = {"dash": [6, 3], "dot": [1, 2], "dashdot": [6, 2, 1, 2], "dashdotdot": [6, 2, 1, 2, 1, 2],
                 "shortdash": [3, 2], "shortdot": [1, 1], "shortdashdot": [3, 2, 1, 2]}


# Text

@lru_cache(maxsize=64)
def _font(family, bold, italic):
    font = QFont(family)
    font.setPixelSize(_FONT_PX)
    font.setBold(bold)
    font.setItalic(italic)
    m = QFontMetricsF(font)
    return font, m, m.ascent(), m.descent()


def text_size(text, pt, family="Arial", bold=False, italic=False):
    """Width and height in pt of one line of text."""
    _, m, asc, desc = _font(family, bold, italic)
    k = pt / _FONT_PX
    return m.horizontalAdvance(text) * k, (asc + desc) * k


def _anchor_offset(w, h, anchor):
    return {"l": 0.0, "c": w / 2, "r": w}[anchor[1]], {"t": 0.0, "m": h / 2, "b": h}[anchor[0]]


@dataclass
class TextItem:
    text: str
    x: float
    y: float
    pt: float
    anchor: str = "tl"
    rotation: float = 0.0
    family: str = "Arial"
    color: str = "#000000"
    bold: bool = False
    italic: bool = False

    def rect(self):
        w, h = text_size(self.text, self.pt, self.family, self.bold, self.italic)
        ax, ay = _anchor_offset(w, h, self.anchor)
        t = QTransform().translate(self.x, self.y).rotate(self.rotation)
        return t.mapRect(QRectF(-ax, -ay, w, h))

    def draw(self, p):
        font, m, asc, desc = _font(self.family, self.bold, self.italic)
        k = self.pt / _FONT_PX
        ax, ay = _anchor_offset(m.horizontalAdvance(self.text), asc + desc, self.anchor)
        p.save()
        p.translate(self.x, self.y)
        p.rotate(self.rotation)
        p.scale(k, k)
        p.setFont(font)
        p.setPen(QColor(self.color))
        p.drawText(QPointF(-ax, -ay + asc), self.text)
        p.restore()


# Scene

@dataclass
class AxisScene:
    name: str
    horizontal: bool
    scale: str
    lo: float
    hi: float
    auto: tuple
    ticks: sc.Ticks
    labels: list
    title: str
    start: float
    end: float
    show_line: bool = True
    show_ticks: bool = True
    show_labels: bool = False
    texts: list = field(default_factory=list)
    bounds: QRectF = field(default_factory=QRectF)

    def pos(self, values):
        return self.start + sc.to_unit(values, self.lo, self.hi, self.scale) * (self.end - self.start)

    def value(self, pos):
        return float(sc.from_unit((pos - self.start) / (self.end - self.start), self.lo, self.hi, self.scale))


@dataclass
class SeriesScene:
    index: int
    kind: str
    style: dict
    name: str
    data: object
    swapped: bool
    px: np.ndarray
    py: np.ndarray
    err_a: object = None
    err_b: object = None
    base: float = 0.0
    half: float = 3.0


@dataclass
class LegendScene:
    rect: QRectF
    rows: list
    pt: float
    family: str
    line_width: float


@dataclass
class AnnotationScene:
    ann: dict
    bounds: QRectF
    hit: QPainterPath
    points: tuple = ()


@dataclass
class Scene:
    page_w: float
    page_h: float
    eff: dict
    frame: QRectF
    axes: dict
    series: list
    legend: object
    annotations: list

    @property
    def page_rect(self):
        return QRectF(0, 0, self.page_w, self.page_h)

    def fit(self, rect):
        """Scale (device units per pt) and top-left corner that center the page in rect."""
        s = min(rect.width() / self.page_w, rect.height() / self.page_h)
        return s, QPointF(rect.x() + (rect.width() - self.page_w * s) / 2, rect.y() + (rect.height() - self.page_h * s) / 2)

    def hit_test(self, pt):
        """The target under the page point: ('legend',), ('annot', id), ('series', i), ('axis', name),
        ('frame',), ('page',) or None outside the page."""
        if self.legend and self.legend.rect.contains(pt):
            return ("legend",)
        for a in reversed(self.annotations):
            if a.hit.contains(pt):
                return ("annot", a.ann["id"])
        for ss in reversed(self.series):
            if _series_hit(ss, pt, self.frame):
                return ("series", ss.index)
        for name in ("x", "y", "top", "right"):
            if self.axes[name].bounds.contains(pt):
                return ("axis", name)
        if self.frame.contains(pt):
            return ("frame",)
        return ("page",) if self.page_rect.contains(pt) else None

    def bounds(self, target):
        """The box that marks a selected target, or None (series are highlighted along their data)."""
        kind = target[0]
        if kind == "page":
            return self.page_rect
        if kind == "frame":
            return self.frame
        if kind == "axis":
            return self.axes[target[1]].bounds
        if kind == "legend":
            return self.legend.rect if self.legend else None
        if kind == "annot":
            return next((a.bounds for a in self.annotations if a.ann["id"] == target[1]), None)
        return None

    def series_by_index(self, index):
        return next((s for s in self.series if s.index == index), None)


def _qcolor(color, alpha=1.0):
    c = QColor(color)
    if not c.isValid():
        c = QColor("#000000")
    c.setAlphaF(alpha)
    return c


def _pen(color, width, dash="solid", alpha=1.0, cap=Qt.FlatCap):
    pen = QPen(_qcolor(color, alpha), max(float(width), 0.05))
    pen.setCapStyle(cap)
    pen.setJoinStyle(Qt.RoundJoin)
    if dash in DASH_PATTERNS:
        pen.setDashPattern([float(v) for v in DASH_PATTERNS[dash]])
    return pen


def _min_spacing(pos):
    u = np.unique(pos[np.isfinite(pos)])
    return float(np.diff(u).min()) if len(u) > 1 else None


def _col_title(col):
    base = col.long_name or col.name
    return f"{base} ({col.unit})" if col.unit else base


def build_scene(graph, project):
    eff = effective(graph.settings)
    k = PT_PER_MM
    pg, fr = eff["page"], eff["frame"]
    pw, ph = max(pg["width_mm"], 1.0) * k, max(pg["height_mm"], 1.0) * k
    frame = QRectF(fr["left_mm"] * k, fr["top_mm"] * k, max(fr["width_mm"], 1.0) * k, max(fr["height_mm"], 1.0) * k)
    layer = eff["layer"]
    index = ColumnIndex(project)

    items = []
    for i, s in enumerate(eff["series"]):
        if int(s.get("layer", 0) or 0) != 0:
            continue
        d = resolve_series(index, s)
        if d is not None:
            items.append((i, s, canon_kind(s.get("kind")), d))

    xscale, yscale = sc.canon_scale(layer.get("x_scale")), sc.canon_scale(layer.get("y_scale"))
    xs, ys = [], []
    for _, _, kind, d in items:
        h, v = (d.y, d.x) if kind == "bar" else (d.x, d.y)
        xs.append(h)
        ys.append(v)
        if d.err is not None:
            (xs if kind == "bar" else ys).extend([(h if kind == "bar" else v) - d.err, (h if kind == "bar" else v) + d.err])
        if kind in ("column", "area") and yscale == "linear":
            ys.append([0.0])
        if kind == "bar" and xscale == "linear":
            xs.append([0.0])
        cat, cat_scale = (v, yscale) if kind == "bar" else (h, xscale)
        if kind in ("column", "bar") and cat_scale == "linear":
            sp = _min_spacing(cat)
            if sp:
                (ys if kind == "bar" else xs).append([np.nanmin(cat) - sp / 2, np.nanmax(cat) + sp / 2])

    axes = {}
    for name, arrays, scale_name in (("x", xs, xscale), ("y", ys, yscale)):
        auto = sc.auto_range(*(sc.data_extent(arrays, scale_name) or (None, None)), scale_name)
        rng = layer.get(f"{name}_range")
        lo, hi = (float(rng[0]), float(rng[1])) if sc.valid_range(rng, scale_name) else auto
        axes[name] = _make_axis(name, name == "x", scale_name, lo, hi, auto, frame, layer, eff)
    for name, src in (("top", "x"), ("right", "y")):
        a = axes[src]
        axes[name] = _make_axis(name, name == "top", a.scale, a.lo, a.hi, a.auto, frame, layer, eff)

    first = items[0] if items else None
    auto_titles = {"x": "", "y": "", "top": "", "right": ""}
    if first:
        _, _, kind, d = first
        xcol, ycol = (d.ycol, d.xcol) if kind == "bar" else (d.xcol, d.ycol)
        auto_titles["x"] = _col_title(xcol) if xcol is not None else "Row number"
        auto_titles["y"] = _col_title(ycol) if ycol is not None else "Row number"
    for name, ax in axes.items():
        t = layer.get(f"{name}_title")
        ax.title = t if isinstance(t, str) else auto_titles[name]
    _place_axis_texts(axes, frame, eff)

    series = []
    for i, s, kind, d in items:
        series.append(_series_scene(i, s, kind, series_style(s, i, kind), d, axes, frame, yscale, xscale))
    legend = _make_legend(eff, series, items, frame) if eff["legend"]["show"] else None
    scene = Scene(pw, ph, eff, frame, axes, series, legend, [])
    scene.annotations = [_annotation_scene(a, scene) for a in eff["annotations"]]
    return scene


def _make_axis(name, horizontal, scale_name, lo, hi, auto, frame, layer, eff):
    step = layer.get(f"{name}_step")
    step = float(step) if isinstance(step, (int, float)) and step > 0 else None
    ticks = sc.make_ticks(lo, hi, scale_name, step, axis_option(layer, name, "minor"))
    start, end = (frame.left(), frame.right()) if horizontal else (frame.bottom(), frame.top())
    return AxisScene(name, horizontal, scale_name, lo, hi, auto, ticks, sc.format_ticks(ticks, scale_name), "", start, end,
                     bool(axis_option(layer, name, "line")), bool(axis_option(layer, name, "ticks")),
                     bool(axis_option(layer, name, "labels")))


def _place_axis_texts(axes, frame, eff):
    tx, tk = eff["text"], eff["ticks"]
    gap = tk["label_gap_pt"]
    for name, ax in axes.items():
        ax.texts = []
        family, color = tx["family"], tx["color"]
        pt, tpt = tx["tick_pt"], tx["title_pt"]
        label_w = label_h = 0.0
        if ax.show_labels:
            for v, text in zip(ax.ticks.major, ax.labels):
                p = float(ax.pos(v))
                if name == "x":
                    item = TextItem(text, p, frame.bottom() + gap, pt, "tc", family=family, color=color)
                elif name == "top":
                    item = TextItem(text, p, frame.top() - gap, pt, "bc", family=family, color=color)
                elif name == "y":
                    item = TextItem(text, frame.left() - gap, p, pt, "mr", family=family, color=color)
                else:
                    item = TextItem(text, frame.right() + gap, p, pt, "ml", family=family, color=color)
                w, h = text_size(text, pt, family)
                label_w, label_h = max(label_w, w), max(label_h, h)
                ax.texts.append(item)
        if ax.title:
            _, th = text_size(ax.title, tpt, family)
            cx, cy = frame.center().x(), frame.center().y()
            if name == "x":
                item = TextItem(ax.title, cx, frame.bottom() + gap + label_h + TITLE_GAP, tpt, "tc", family=family, color=color)
            elif name == "top":
                item = TextItem(ax.title, cx, frame.top() - gap - label_h - TITLE_GAP, tpt, "bc", family=family, color=color)
            elif name == "y":
                item = TextItem(ax.title, frame.left() - gap - label_w - TITLE_GAP, cy, tpt, "bc", -90.0, family, color)
            else:
                item = TextItem(ax.title, frame.right() + gap + label_w + TITLE_GAP + th, cy, tpt, "bc", 90.0, family, color)
            ax.texts.append(item)
        line = {"x": QRectF(frame.left(), frame.bottom() - HIT_PT, frame.width(), 2 * HIT_PT),
                "top": QRectF(frame.left(), frame.top() - HIT_PT, frame.width(), 2 * HIT_PT),
                "y": QRectF(frame.left() - HIT_PT, frame.top(), 2 * HIT_PT, frame.height()),
                "right": QRectF(frame.right() - HIT_PT, frame.top(), 2 * HIT_PT, frame.height())}[name]
        box = line
        for t in ax.texts:
            box = box.united(t.rect())
        ax.bounds = box


def _runs(px, py):
    idx = np.flatnonzero(np.isfinite(px) & np.isfinite(py))
    return np.split(idx, np.flatnonzero(np.diff(idx) > 1) + 1) if idx.size else []


def _series_scene(i, s, kind, st, d, axes, frame, yscale, xscale):
    swapped = kind == "bar"
    h, v = (d.y, d.x) if swapped else (d.x, d.y)
    px = np.clip(axes["x"].pos(h), -1e6, 1e6)
    py = np.clip(axes["y"].pos(v), -1e6, 1e6)
    name = s.get("name") or (d.ycol.comments or d.ycol.name)
    ss = SeriesScene(i, kind, st, name, d, swapped, px, py)
    if d.err is not None:
        if swapped:
            lo = np.where(h - d.err > 0, h - d.err, 1e-300) if xscale == "log10" else h - d.err
            ss.err_a, ss.err_b = np.clip(axes["x"].pos(lo), -1e6, 1e6), np.clip(axes["x"].pos(h + d.err), -1e6, 1e6)
        else:
            lo = np.where(v - d.err > 0, v - d.err, 1e-300) if yscale == "log10" else v - d.err
            ss.err_a, ss.err_b = np.clip(axes["y"].pos(lo), -1e6, 1e6), np.clip(axes["y"].pos(v + d.err), -1e6, 1e6)
    if kind in ("column", "area"):
        ss.base = frame.bottom() if yscale == "log10" else float(np.clip(axes["y"].pos(0.0), frame.top(), frame.bottom()))
    elif kind == "bar":
        ss.base = frame.left() if xscale == "log10" else float(np.clip(axes["x"].pos(0.0), frame.left(), frame.right()))
    if kind in ("column", "bar"):
        sp = _min_spacing(py if swapped else px)
        ss.half = max(0.4 * sp, 0.5) if sp else 0.05 * (frame.height() if swapped else frame.width())
    return ss


def _make_legend(eff, series, items, frame):
    if not series:
        return None
    lg, tx = eff["legend"], eff["text"]
    pt, family = lg["font_pt"], tx["family"]
    sizes = [text_size(ss.name, pt, family) for ss in series]
    row_h = max(h for _, h in sizes) + 4
    w = max(LEGEND_MIN_WIDTH, 2 * LEGEND_PAD + LEGEND_SAMPLE + 8 + max(w for w, _ in sizes))
    h = 2 * LEGEND_PAD + row_h * len(series)
    place = lg["place"]
    inset_x, inset_y = 37.0, 30.0
    edge = eff["frame"]["line_width"] / 2
    if place == "inside_top_right":
        x, y = frame.right() - inset_x - w, frame.top() + inset_y
    elif place == "inside_bottom_right":
        x, y = frame.right() - inset_x - w, frame.bottom() - inset_y - h
    elif place == "outside_left":
        x, y = frame.left() - edge, frame.top() - OUTSIDE_GAP - h
    elif place == "outside_right":
        x, y = frame.right() + edge - w, frame.top() - OUTSIDE_GAP - h
    else:
        x, y = frame.left() + inset_x, frame.top() + inset_y
    rows = [(ss, QRectF(x + LEGEND_PAD, y + LEGEND_PAD + n * row_h, w - 2 * LEGEND_PAD, row_h)) for n, ss in enumerate(series)]
    return LegendScene(QRectF(x, y, w, h), rows, pt, family, lg["line_width"])


def _annotation_scene(a, scene):
    kind = a["type"]
    k = PT_PER_MM
    stroker = QPainterPathStroker()
    stroker.setWidth(2 * HIT_PT)
    path = QPainterPath()
    if kind == "text":
        w, h = text_size(a.get("text", ""), a["font_pt"], a.get("family", "Arial"), a["bold"], a["italic"])
        pad = a["padding"] if (a["fill"] or a["box_width"] > 0) else 0.0
        local = QRectF(-pad, -pad, w + 2 * pad, h + 2 * pad)
        t = QTransform().translate(a["x_mm"] * k, a["y_mm"] * k).rotate(a["rotation"])
        poly = t.map(local)
        path.addPolygon(poly)
        path.closeSubpath()
        return AnnotationScene(a, poly.boundingRect(), path)
    if kind in ("line", "arrow"):
        p1 = QPointF(float(scene.axes["x"].pos(a["x1"])), float(scene.axes["y"].pos(a["y1"])))
        p2 = QPointF(float(scene.axes["x"].pos(a["x2"])), float(scene.axes["y"].pos(a["y2"])))
        path.moveTo(p1)
        path.lineTo(p2)
        return AnnotationScene(a, QRectF(p1, p2).normalized().adjusted(-HIT_PT, -HIT_PT, HIT_PT, HIT_PT),
                               stroker.createStroke(path), (p1, p2))
    rect = QRectF(a["x_mm"] * k, a["y_mm"] * k, a["w_mm"] * k, a["h_mm"] * k).normalized()
    if kind == "rect":
        path.addRect(rect)
    else:
        path.addEllipse(rect)
    hit = path if a["fill"] else stroker.createStroke(path)
    return AnnotationScene(a, rect.adjusted(-HIT_PT, -HIT_PT, HIT_PT, HIT_PT), hit)


def _series_hit(ss, pt, frame):
    if not frame.adjusted(-HIT_PT, -HIT_PT, HIT_PT, HIT_PT).contains(pt):
        return False
    px, py = ss.px, ss.py
    ok = np.isfinite(px) & np.isfinite(py)
    if not ok.any():
        return False
    x, y = pt.x(), pt.y()
    if ss.kind in ("column", "bar"):
        for cx, cy in zip(px[ok], py[ok]):
            r = QRectF(cx - ss.half, min(cy, ss.base), 2 * ss.half, abs(cy - ss.base)) if not ss.swapped else \
                QRectF(min(cx, ss.base), cy - ss.half, abs(cx - ss.base), 2 * ss.half)
            if r.contains(pt):
                return True
        return False
    if ss.kind == "area":
        for run in _runs(px, py):
            poly = QPolygonF([QPointF(px[j], py[j]) for j in run] + [QPointF(px[run[-1]], ss.base), QPointF(px[run[0]], ss.base)])
            if poly.containsPoint(pt, Qt.OddEvenFill):
                return True
    reach = HIT_PT + 1
    if ss.kind in ("scatter", "line+symbol"):
        r = max(ss.style["markersize"] / 2, HIT_PT)
        if np.any((px[ok] - x) ** 2 + (py[ok] - y) ** 2 <= r * r):
            return True
        if ss.kind == "scatter":
            return False
    for run in _runs(px, py):
        if len(run) == 1:
            continue
        ax_, ay_, bx_, by_ = px[run[:-1]], py[run[:-1]], px[run[1:]], py[run[1:]]
        dx, dy = bx_ - ax_, by_ - ay_
        L2 = dx * dx + dy * dy
        t = np.where(L2 > 0, ((x - ax_) * dx + (y - ay_) * dy) / np.where(L2 > 0, L2, 1), 0.0)
        t = np.clip(t, 0.0, 1.0)
        dist2 = (ax_ + t * dx - x) ** 2 + (ay_ + t * dy - y) ** 2
        if np.any(dist2 <= reach * reach):
            return True
    return False


# Painting

def marker_path(name, size):
    """(path, filled) of a marker centered on the origin. size is the full width in pt."""
    r = size / 2
    path = QPainterPath()
    filled = True
    if name == "square":
        path.addRect(-r, -r, size, size)
    elif name in ("triangle_up", "triangle_down", "triangle_left", "triangle_right"):
        pts = [(0, -r), (r, r), (-r, r)]
        angle = {"triangle_up": 0, "triangle_right": 90, "triangle_down": 180, "triangle_left": 270}[name]
        t = QTransform().rotate(angle)
        poly = QPolygonF([t.map(QPointF(x, y)) for x, y in pts])
        path.addPolygon(poly)
        path.closeSubpath()
    elif name == "diamond":
        path.addPolygon(QPolygonF([QPointF(0, -r), QPointF(r, 0), QPointF(0, r), QPointF(-r, 0)]))
        path.closeSubpath()
    elif name in ("pentagon", "hexagon", "star"):
        n = 6 if name == "hexagon" else 5
        pts = []
        for j in range(n * (2 if name == "star" else 1)):
            rad = r * (0.45 if name == "star" and j % 2 else 1.0)
            a = -math.pi / 2 + j * math.pi / (n if name == "star" else n / 2)
            pts.append(QPointF(rad * math.cos(a), rad * math.sin(a)))
        path.addPolygon(QPolygonF(pts))
        path.closeSubpath()
    elif name in ("plus", "cross", "asterisk", "hline", "vline"):
        filled = False
        if name in ("plus", "asterisk"):
            path.moveTo(-r, 0), path.lineTo(r, 0), path.moveTo(0, -r), path.lineTo(0, r)
        if name in ("cross", "asterisk"):
            path.moveTo(-r, -r), path.lineTo(r, r), path.moveTo(-r, r), path.lineTo(r, -r)
        if name == "hline":
            path.moveTo(-r, 0), path.lineTo(r, 0)
        if name == "vline":
            path.moveTo(0, -r), path.lineTo(0, r)
    else:
        path.addEllipse(QPointF(0, 0), r, r)
    return path, filled


def _draw_markers(p, px, py, marker, size, color):
    path, filled = marker_path(marker, size)
    p.setBrush(_qcolor(color) if filled else Qt.NoBrush)
    p.setPen(_pen(color, 0.5 if filled else 1.0, cap=Qt.RoundCap))
    for x, y in zip(px, py):
        if math.isfinite(x) and math.isfinite(y):
            p.save()
            p.translate(x, y)
            p.drawPath(path)
            p.restore()


def _polyline(px, py, run):
    return QPolygonF([QPointF(px[j], py[j]) for j in run])


def _draw_series(p, ss):
    st, kind = ss.style, ss.kind
    color, lw = st["color"], st["linewidth"]
    px, py = ss.px, ss.py
    runs = _runs(px, py)
    if kind == "area":
        p.setPen(Qt.NoPen)
        p.setBrush(_qcolor(color, st["opacity"]))
        for run in runs:
            poly = _polyline(px, py, run)
            poly.append(QPointF(px[run[-1]], ss.base))
            poly.append(QPointF(px[run[0]], ss.base))
            p.drawPolygon(poly)
    if kind in ("column", "bar"):
        p.setPen(_pen("#000000", lw, "solid"))
        p.setBrush(_qcolor(color, st["opacity"]))
        for run in runs:
            for j in run:
                if ss.swapped:
                    p.drawRect(QRectF(min(px[j], ss.base), py[j] - ss.half, abs(px[j] - ss.base), 2 * ss.half))
                else:
                    p.drawRect(QRectF(px[j] - ss.half, min(py[j], ss.base), 2 * ss.half, abs(py[j] - ss.base)))
    if kind in ("line", "line+symbol", "area"):
        p.setBrush(Qt.NoBrush)
        p.setPen(_pen(color, lw, st["dash"]))
        for run in runs:
            if len(run) > 1:
                p.drawPolyline(_polyline(px, py, run))
    if ss.err_a is not None:
        _draw_error_bars(p, ss)
    if kind in ("scatter", "line+symbol"):
        idx = np.concatenate(runs) if runs else []
        _draw_markers(p, px[idx], py[idx], st["marker"], st["markersize"], st["marker_color"])


def _draw_error_bars(p, ss):
    p.setPen(_pen(ss.style["color"], max(ss.style["linewidth"], 0.75)))
    cap = 3.0
    for j in range(len(ss.px)):
        a, b = ss.err_a[j], ss.err_b[j]
        if not (math.isfinite(ss.px[j]) and math.isfinite(ss.py[j]) and math.isfinite(a) and math.isfinite(b)):
            continue
        if ss.swapped:
            y = ss.py[j]
            p.drawLine(QPointF(a, y), QPointF(b, y))
            p.drawLine(QPointF(a, y - cap), QPointF(a, y + cap))
            p.drawLine(QPointF(b, y - cap), QPointF(b, y + cap))
        else:
            x = ss.px[j]
            p.drawLine(QPointF(x, a), QPointF(x, b))
            p.drawLine(QPointF(x - cap, a), QPointF(x + cap, a))
            p.drawLine(QPointF(x - cap, b), QPointF(x + cap, b))


def highlight_series(p, ss):
    """Selection mark for one series: a translucent accent halo along its data."""
    px, py = ss.px, ss.py
    halo = max(ss.style["linewidth"], 0.5) + 5
    p.setBrush(Qt.NoBrush)
    if ss.kind in ("column", "bar"):
        p.setPen(_pen(ACCENT, 2.0, alpha=0.9))
        for run in _runs(px, py):
            for j in run:
                if ss.swapped:
                    p.drawRect(QRectF(min(px[j], ss.base), py[j] - ss.half, abs(px[j] - ss.base), 2 * ss.half))
                else:
                    p.drawRect(QRectF(px[j] - ss.half, min(py[j], ss.base), 2 * ss.half, abs(py[j] - ss.base)))
        return
    if ss.kind != "scatter":
        p.setPen(_pen(ACCENT, halo, alpha=0.35, cap=Qt.RoundCap))
        for run in _runs(px, py):
            if len(run) > 1:
                p.drawPolyline(_polyline(px, py, run))
    if ss.kind in ("scatter", "line+symbol"):
        p.setPen(_pen(ACCENT, 2.0, alpha=0.9))
        r = ss.style["markersize"] / 2 + 3
        for run in _runs(px, py):
            for j in run:
                p.drawEllipse(QPointF(px[j], py[j]), r, r)


def _draw_axes(p, scene):
    fr, tk = scene.eff["frame"], scene.eff["ticks"]
    f = scene.frame
    p.setBrush(Qt.NoBrush)
    for name, ax in scene.axes.items():
        if ax.show_line:
            p.setPen(_pen(fr["color"], fr["line_width"], cap=Qt.SquareCap))
            if name == "x":
                p.drawLine(f.bottomLeft(), f.bottomRight())
            elif name == "top":
                p.drawLine(f.topLeft(), f.topRight())
            elif name == "y":
                p.drawLine(f.topLeft(), f.bottomLeft())
            else:
                p.drawLine(f.topRight(), f.bottomRight())
        if ax.show_ticks:
            p.setPen(_pen(fr["color"], tk["width_pt"]))
            lo_pos, hi_pos = min(ax.start, ax.end), max(ax.start, ax.end)
            for values, length in ((ax.ticks.minor, tk["minor_pt"]), (ax.ticks.major, tk["major_pt"])):
                for v in values:
                    t = float(ax.pos(v))
                    if not lo_pos - 1e-6 <= t <= hi_pos + 1e-6:
                        continue
                    if name == "x":
                        p.drawLine(QPointF(t, f.bottom()), QPointF(t, f.bottom() - length))
                    elif name == "top":
                        p.drawLine(QPointF(t, f.top()), QPointF(t, f.top() + length))
                    elif name == "y":
                        p.drawLine(QPointF(f.left(), t), QPointF(f.left() + length, t))
                    else:
                        p.drawLine(QPointF(f.right(), t), QPointF(f.right() - length, t))
        for item in ax.texts:
            item.draw(p)


def _draw_legend(p, lg):
    p.setBrush(Qt.NoBrush)
    p.setPen(_pen("#000000", lg.line_width, cap=Qt.SquareCap))
    p.drawRect(lg.rect)
    for ss, row in lg.rows:
        st = ss.style
        x0, cy = row.left(), row.center().y()
        if ss.kind in ("column", "bar", "area"):
            p.setPen(_pen("#000000", 0.5))
            p.setBrush(_qcolor(st["color"], st["opacity"]))
            p.drawRect(QRectF(x0, cy - row.height() * 0.3, LEGEND_SAMPLE, row.height() * 0.6))
        else:
            if ss.kind in ("line", "line+symbol"):
                p.setPen(_pen(st["color"], st["linewidth"], st["dash"]))
                p.drawLine(QPointF(x0, cy), QPointF(x0 + LEGEND_SAMPLE, cy))
            if ss.kind in ("scatter", "line+symbol"):
                _draw_markers(p, [x0 + LEGEND_SAMPLE / 2], [cy], st["marker"], st["markersize"], st["marker_color"])
        TextItem(ss.name, x0 + LEGEND_SAMPLE + 8, cy, lg.pt, "ml", family=lg.family).draw(p)


def _arrow_head(p, tip, frm, size, color):
    d = tip - frm
    n = math.hypot(d.x(), d.y())
    if n == 0:
        return
    ux, uy = d.x() / n, d.y() / n
    base = QPointF(tip.x() - ux * size, tip.y() - uy * size)
    w = size * 0.35
    p.setBrush(_qcolor(color))
    p.drawPolygon(QPolygonF([tip, QPointF(base.x() - uy * w, base.y() + ux * w), QPointF(base.x() + uy * w, base.y() - ux * w)]))


def _draw_annotation(p, a_scene):
    a, kind = a_scene.ann, a_scene.ann["type"]
    k = PT_PER_MM
    if kind == "text":
        w, h = text_size(a.get("text", ""), a["font_pt"], a.get("family", "Arial"), a["bold"], a["italic"])
        p.save()
        p.translate(a["x_mm"] * k, a["y_mm"] * k)
        p.rotate(a["rotation"])
        if a["fill"] or a["box_width"] > 0:
            pad = a["padding"]
            p.setBrush(_qcolor(a["fill_color"]) if a["fill"] else Qt.NoBrush)
            p.setPen(_pen(a["box_color"], a["box_width"]) if a["box_width"] > 0 else Qt.NoPen)
            p.drawRect(QRectF(-pad, -pad, w + 2 * pad, h + 2 * pad))
        TextItem(a.get("text", ""), 0, 0, a["font_pt"], "tl", family=a.get("family", "Arial"), color=a["color"],
                 bold=a["bold"], italic=a["italic"]).draw(p)
        p.restore()
    elif kind in ("line", "arrow"):
        p1, p2 = a_scene.points
        p.setPen(_pen(a["color"], a["width"], a["dash"], cap=Qt.RoundCap))
        p.drawLine(p1, p2)
        p.setPen(_pen(a["color"], a["width"]))
        if a["head_end"]:
            _arrow_head(p, p2, p1, a["head_size"], a["color"])
        if a["head_start"]:
            _arrow_head(p, p1, p2, a["head_size"], a["color"])
    else:
        r = QRectF(a["x_mm"] * k, a["y_mm"] * k, a["w_mm"] * k, a["h_mm"] * k).normalized()
        p.setPen(_pen(a["color"], a["width"], a["dash"]) if a["width"] > 0 else Qt.NoPen)
        p.setBrush(_qcolor(a["fill_color"], a["fill_opacity"]) if a["fill"] else Qt.NoBrush)
        p.drawRect(r) if kind == "rect" else p.drawEllipse(r)


def _draw_overlays(p, scene, overlays):
    """Temporary curves on top of the series. Each is {"x", "y", "color", "width"} in data units, or
    {"series": index, "width"} to draw an existing series again, thicker and without a halo."""
    p.setBrush(Qt.NoBrush)
    for ov in overlays:
        if "series" in ov:
            ss = scene.series_by_index(ov["series"])
            if ss is None or ss.kind not in ("line", "line+symbol", "area"):
                continue
            px, py, color = ss.px, ss.py, ss.style["color"]
            dash = ss.style["dash"]
        else:
            x, y = np.asarray(ov["x"], dtype=float), np.asarray(ov["y"], dtype=float)
            n = min(len(x), len(y))
            px = np.clip(scene.axes["x"].pos(x[:n]), -1e6, 1e6)
            py = np.clip(scene.axes["y"].pos(y[:n]), -1e6, 1e6)
            color, dash = ov.get("color", "#E53935"), "solid"
        p.setPen(_pen(color, ov.get("width", 1.5), dash, cap=Qt.RoundCap))
        for run in _runs(px, py):
            if len(run) > 1:
                p.drawPolyline(_polyline(px, py, run))


def draw_scene(scene, p, rect, overlays=()):
    """Paint the scene on `p`, scaled to fit `rect` and centered in it. `rect` is in device units.
    `overlays` are temporary curves for the screen; export never passes them."""
    s, origin = scene.fit(QRectF(rect))
    p.save()
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
    p.translate(origin)
    p.scale(s, s)
    p.fillRect(scene.page_rect, _qcolor(scene.eff["page"]["background"]))
    p.save()
    p.setClipRect(scene.frame)
    for ss in scene.series:
        _draw_series(p, ss)
    _draw_overlays(p, scene, overlays)
    p.restore()
    _draw_axes(p, scene)
    if scene.legend:
        _draw_legend(p, scene.legend)
    p.save()
    p.setClipRect(scene.page_rect)
    for a in scene.annotations:
        _draw_annotation(p, a)
    p.restore()
    p.restore()


def render(graph, project, painter, rect, overlays=()):
    """Draw the graph on `painter` inside `rect` (device units). The page is scaled to fit and centered.
    `overlays` are drawn above the series (see draw_scene)."""
    draw_scene(build_scene(graph, project), painter, rect, overlays)
