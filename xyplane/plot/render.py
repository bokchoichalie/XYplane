"""The graph renderer. build_scene() turns Graph.settings and the project data into page-space geometry
(in pt). draw_scene() paints that geometry on any QPainter. The same scene serves hit tests in the UI."""

import math
from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush, QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPainterPathStroker, QPen, QPolygonF, QTransform,
)

from xyplane.plot import scale as sc
from xyplane.calc.reliability import prob_transform
from xyplane.plot.data import ColumnIndex, resolve_series
from xyplane.plot.settings import (
    PT_PER_MM, axis_option, canon_kind, canon_marker_fill, canon_pattern, effective, series_style,
)
from xyplane.plot.statistical import PLOT_KINDS, prepare

_FONT_PX = 100
HIT_PT = 4.0
LEGEND_PAD = 6.0
LEGEND_SAMPLE = 36.0
LEGEND_MIN_WIDTH = 109.0
TITLE_GAP = 10.0
OUTSIDE_GAP = 3 * PT_PER_MM
ACCENT = "#0992AA"
DASH_PATTERNS = {"dash": [6, 3], "dot": [1, 2], "dashdot": [6, 2, 1, 2], "dashdotdot": [6, 2, 1, 2, 1, 2],
                 "shortdash": [3, 2], "shortdot": [1, 1], "shortdashdot": [3, 2, 1, 2], "longdash": [10, 4]}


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
class PointHit:
    series_index: int
    point_index: int
    px: float
    py: float
    x: float
    y: float
    series_name: str
    dist: float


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
    masked: tuple = ()
    point_styles: dict = field(default_factory=dict)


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
    statistical: object = None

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
            if ss.index is not None and _series_hit(ss, pt, self.frame):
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

    def nearest_point(self, pt, max_dist_pt=14.0):
        """Return PointHit for the closest visible point within `max_dist_pt`, or None."""
        best = None
        best_dist = float(max_dist_pt)
        px0, py0 = pt.x(), pt.y()
        for ss in self.series:
            if ss.index is None:
                continue
            for j in range(len(ss.px)):
                x_pt, y_pt = float(ss.px[j]), float(ss.py[j])
                if not (math.isfinite(x_pt) and math.isfinite(y_pt)):
                    continue
                dist = math.hypot(x_pt - px0, y_pt - py0)
                if dist <= best_dist:
                    best_dist = dist
                    xv = float(ss.data.x[j]) if ss.data is not None and j < len(ss.data.x) else x_pt
                    yv = float(ss.data.y[j]) if ss.data is not None and j < len(ss.data.y) else y_pt
                    best = PointHit(ss.index, j, x_pt, y_pt, xv, yv, ss.name, dist)
        return best

    def points_in_rect(self, rect):
        """Return `{series_index: [point_index, ...]}` for visible points inside `rect`."""
        box = rect.normalized()
        out = {}
        for ss in self.series:
            if ss.index is None:
                continue
            hits = []
            for j in range(len(ss.px)):
                x_pt, y_pt = float(ss.px[j]), float(ss.py[j])
                if math.isfinite(x_pt) and math.isfinite(y_pt) and box.contains(QPointF(x_pt, y_pt)):
                    hits.append(j)
            if hits:
                out[ss.index] = hits
        return out


_BRUSH_PATTERNS = {
    "solid": Qt.SolidPattern,
    "none": Qt.SolidPattern,
    "diag_right": Qt.BDiagPattern,
    "diag_left": Qt.FDiagPattern,
    "grid": Qt.CrossPattern,
    "diag_cross": Qt.DiagCrossPattern,
    "horiz": Qt.HorPattern,
    "vert": Qt.VerPattern,
    "dots": Qt.Dense4Pattern,
}


def _qcolor(color, alpha=1.0):
    c = QColor(color)
    if not c.isValid():
        c = QColor("#000000")
    c.setAlphaF(alpha)
    return c


def _fill_brush(color, alpha=1.0, pattern="solid"):
    return QBrush(_qcolor(color, alpha), _BRUSH_PATTERNS.get(pattern, Qt.SolidPattern))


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

    spec = graph.settings.get("stat_plot")
    statistical = None
    if isinstance(spec, dict) and spec.get("kind") in PLOT_KINDS:
        cols = [index.by_id.get(col_id) for col_id in spec.get("columns", [])]
        if all(c is not None for c in cols) and (cols or spec.get("kind") == "probability"):
            try:
                statistical = prepare(spec, cols)
            except (ValueError, TypeError, IndexError):
                # A project can outlive the selection or valid data that produced the graph.
                pass

    all_s = eff["all_series"]
    items = []
    for i, s in enumerate(eff["series"]):
        if int(s.get("layer", 0) or 0) != 0:
            continue
        d = resolve_series(index, s)
        if d is not None:
            items.append((i, s, canon_kind(s.get("kind") or all_s.get("kind")), d))

    xscale, yscale = sc.canon_scale(layer.get("x_scale")), sc.canon_scale(layer.get("y_scale"))
    xs, ys = [], []
    if statistical:
        if statistical.probability:
            xscale = yscale = "linear"
        items.extend(statistical.series)
        x_extent, y_extent = statistical.extents
        xs.append(x_extent)
        ys.append(y_extent)
    raw_xs, raw_ys = [], []
    for _, s_raw, kind, d in items:
        h, v = (d.y, d.x) if kind == "bar" else (d.x, d.y)
        masked_idx = [k for k in (s_raw.get("masked") or ()) if isinstance(k, int) and 0 <= k < len(h)]
        if masked_idx:
            h = np.array(h, dtype=float, copy=True)
            v = np.array(v, dtype=float, copy=True)
            h[masked_idx] = np.nan
            v[masked_idx] = np.nan
        xs.append(h)
        ys.append(v)
        raw_xs.append(h)
        raw_ys.append(v)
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
            elif len(cat) == 1 and np.isfinite(cat[0]):
                (ys if kind == "bar" else xs).append([cat[0] - 0.5, cat[0] + 0.5])

    ext_x = sc.data_extent(raw_xs, xscale)
    ext_y = sc.data_extent(raw_ys, yscale)
    pad_x_lo = not (any(k == "bar" for _, _, k, _ in items) and xscale == "linear" and ext_x is not None and ext_x[0] >= 0)
    pad_y_lo = not (any(k in ("column", "area") for _, _, k, _ in items) and yscale == "linear" and ext_y is not None and ext_y[0] >= 0)

    axes = {}
    for name, arrays, scale_name, pad_lo in (("x", xs, xscale, pad_x_lo), ("y", ys, yscale, pad_y_lo)):
        auto = sc.auto_range(*(sc.data_extent(arrays, scale_name) or (None, None)), scale_name, pad_lo=pad_lo)
        rng = layer.get(f"{name}_range")
        lo, hi = (float(rng[0]), float(rng[1])) if sc.valid_range(rng, scale_name) else auto
        axes[name] = _make_axis(name, name == "x", scale_name, lo, hi, auto, frame, layer, eff)
    for name, src in (("top", "x"), ("right", "y")):
        a = axes[src]
        axes[name] = _make_axis(name, name == "top", a.scale, a.lo, a.hi, a.auto, frame, layer, eff,
                                reverse=bool(axis_option(layer, src, "reverse")))

    first = items[0] if items else None
    auto_titles = {"x": "", "y": "", "top": "", "right": ""}
    if first:
        _, _, kind, d = first
        xcol, ycol = (d.ycol, d.xcol) if kind == "bar" else (d.xcol, d.ycol)
        auto_titles["x"] = _col_title(xcol) if xcol is not None else "Row number"
        auto_titles["y"] = _col_title(ycol) if ycol is not None else "Row number"
    if statistical:
        auto_titles["x"], auto_titles["y"] = statistical.titles
    for name, ax in axes.items():
        t = layer.get(f"{name}_title")
        ax.title = t if isinstance(t, str) else auto_titles[name]
    if statistical:
        _stat_axes(statistical, axes, frame, layer, eff)
    _place_axis_texts(axes, frame, eff)

    series = []
    for j, (i, s, kind, d) in enumerate(items):
        series.append(_series_scene(i, s, kind, series_style(s, i if i is not None else j, kind, all_series=all_s),
                                    d, axes, frame, yscale, xscale))
    legend = _make_legend(eff, series, items, frame) if eff["legend"]["show"] else None
    scene = Scene(pw, ph, eff, frame, axes, series, legend, [], statistical)
    scene.annotations = [_annotation_scene(a, scene) for a in eff["annotations"]]
    return scene


def _stat_axes(data, axes, frame, layer, eff):
    x, y = axes["x"], axes["y"]
    if data.probability:
        span = (x.hi - x.lo) / math.log(10)
        if 0.5 <= span <= 4:
            lo, hi = max(-323, math.floor(x.lo / math.log(10))), min(308, math.ceil(x.hi / math.log(10)))
            decades = [d + math.log10(m) for d in range(lo, hi + 1) for m in (1, 2, 5)]
        else:
            decades = sc.make_ticks(x.lo / math.log(10), x.hi / math.log(10)).major
        times = [v for v in decades if -323 <= v <= 308 and x.lo <= v * math.log(10) <= x.hi]
        for name in ("x", "top"):
            ax = axes[name]
            ax.ticks = sc.Ticks(np.asarray(times) * math.log(10))
            ax.labels = [f"{10.0 ** float(v):.4g}" for v in times]
        probabilities = np.array([0.01, 0.1, 0.5, 1, 2, 5, 10, 20, 30, 50, 63.2, 80, 90, 95, 99, 99.9, 99.99])
        points = prob_transform("weibull", probabilities / 100)
        inside = (y.lo <= points) & (points <= y.hi)
        gap = eff["text"]["tick_pt"] * 1.2
        ticks, labels = [], []
        for point, probability in zip(points[inside], probabilities[inside]):
            if not ticks or abs(y.pos(point) - y.pos(ticks[-1])) >= gap:
                ticks.append(point)
                labels.append(f"{probability:g}")
        for name in ("y", "right"):
            axes[name].ticks = sc.Ticks(ticks)
            axes[name].labels = labels
    if data.x_labels:
        positions, labels = data.x_labels
        visible = [(v, label) for v, label in zip(positions, labels) if x.lo <= v <= x.hi]
        family, pt = eff["text"]["family"], eff["text"]["tick_pt"]
        max_width = max((text_size(label, pt, family)[0] for _, label in visible), default=0)
        stride = max(1, math.ceil(len(visible) * (max_width + 6) / frame.width()))
        for name in ("x", "top"):
            axes[name].ticks = sc.Ticks([v for v, _ in visible[::stride]])
            axes[name].labels = [label for _, label in visible[::stride]]
    if data.cumulative is not None:
        axes["right"] = _make_axis("right", False, "linear", 0, 100, (0, 100), frame,
                                   {**layer, "right_labels": True, "right_step": 20}, eff)
        axes["right"].title = "Cumulative (%)"
    if data.geometry and data.geometry[0] in ("surface", "scatter-matrix"):
        data.titles = (x.title, y.title)
        for ax in axes.values():
            ax.title = ""
            ax.show_labels = ax.show_line = ax.show_ticks = False


def _make_axis(name, horizontal, scale_name, lo, hi, auto, frame, layer, eff, reverse=None):
    step = layer.get(f"{name}_step")
    step = float(step) if isinstance(step, (int, float)) and step > 0 else None
    ticks = sc.make_ticks(lo, hi, scale_name, step, axis_option(layer, name, "minor"))
    start, end = (frame.left(), frame.right()) if horizontal else (frame.bottom(), frame.top())
    rev = bool(axis_option(layer, name, "reverse")) if reverse is None else bool(reverse)
    if rev:
        start, end = end, start
    fmt = axis_option(layer, name, "label_format") or "decimal"
    dec = int(axis_option(layer, name, "label_decimals") if axis_option(layer, name, "label_decimals") is not None else -1)
    return AxisScene(name, horizontal, scale_name, lo, hi, auto, ticks,
                     sc.format_ticks(ticks, scale_name, fmt, dec), "", start, end,
                     bool(axis_option(layer, name, "line")), bool(axis_option(layer, name, "ticks")),
                     bool(axis_option(layer, name, "labels")))


def _place_axis_texts(axes, frame, eff):
    tx, tk, layer = eff["text"], eff["ticks"], eff["layer"]
    gap = tk["label_gap_pt"]
    for name, ax in axes.items():
        ax.texts = []
        family, color = tx["family"], tx["color"]
        pt, tpt = tx["tick_pt"], tx["title_pt"]
        lcolor = axis_option(layer, name, "label_color") or color
        lbold = bool(axis_option(layer, name, "label_bold"))
        litalic = bool(axis_option(layer, name, "label_italic"))
        lrot = float(axis_option(layer, name, "label_rotation") or 0.0)
        label_w = label_h = 0.0
        if ax.show_labels:
            for v, text in zip(ax.ticks.major, ax.labels):
                p = float(ax.pos(v))
                if name == "x":
                    item = TextItem(text, p, frame.bottom() + gap, pt, "tc", lrot, family, lcolor, lbold, litalic)
                elif name == "top":
                    item = TextItem(text, p, frame.top() - gap, pt, "bc", lrot, family, lcolor, lbold, litalic)
                elif name == "y":
                    item = TextItem(text, frame.left() - gap, p, pt, "mr", lrot, family, lcolor, lbold, litalic)
                else:
                    item = TextItem(text, frame.right() + gap, p, pt, "ml", lrot, family, lcolor, lbold, litalic)
                r = item.rect()
                label_w, label_h = max(label_w, r.width()), max(label_h, r.height())
                ax.texts.append(item)
        if ax.title:
            cx, cy = frame.center().x(), frame.center().y()
            if name == "x":
                item = TextItem(ax.title, cx, frame.bottom() + gap + label_h + TITLE_GAP, tpt, "tc", family=family, color=color)
            elif name == "top":
                item = TextItem(ax.title, cx, frame.top() - gap - label_h - TITLE_GAP, tpt, "bc", family=family, color=color)
            elif name == "y":
                item = TextItem(ax.title, frame.left() - gap - label_w - TITLE_GAP, cy, tpt, "bc", -90.0, family, color)
            else:
                item = TextItem(ax.title, frame.right() + gap + label_w + TITLE_GAP, cy, tpt, "bc", 90.0, family, color)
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
    masked = tuple(sorted({int(k) for k in (s.get("masked") or ()) if isinstance(k, int) and 0 <= k < len(px)}))
    if masked:
        px = np.array(px, dtype=float, copy=True)
        py = np.array(py, dtype=float, copy=True)
        px[list(masked)] = np.nan
        py[list(masked)] = np.nan
    raw_pt_styles = s.get("point_styles")
    point_styles = {}
    if isinstance(raw_pt_styles, dict):
        for k, v_style in raw_pt_styles.items():
            if str(k).isdigit() and isinstance(v_style, dict):
                point_styles[int(k)] = dict(v_style)
    name = s.get("name") or (d.ycol.comments or d.ycol.name)
    ss = SeriesScene(i, kind, st, name, d, swapped, px, py, masked=masked, point_styles=point_styles)
    if d.err is not None:
        if swapped:
            lo = np.where(h - d.err > 0, h - d.err, 1e-300) if xscale == "log10" else h - d.err
            ss.err_a, ss.err_b = np.clip(axes["x"].pos(lo), -1e6, 1e6), np.clip(axes["x"].pos(h + d.err), -1e6, 1e6)
        else:
            lo = np.where(v - d.err > 0, v - d.err, 1e-300) if yscale == "log10" else v - d.err
            ss.err_a, ss.err_b = np.clip(axes["y"].pos(lo), -1e6, 1e6), np.clip(axes["y"].pos(v + d.err), -1e6, 1e6)
        if masked:
            ss.err_a = np.array(ss.err_a, dtype=float, copy=True)
            ss.err_b = np.array(ss.err_b, dtype=float, copy=True)
            ss.err_a[list(masked)] = np.nan
            ss.err_b[list(masked)] = np.nan
    if kind in ("column", "area"):
        ss.base = frame.bottom() if yscale == "log10" else float(np.clip(axes["y"].pos(0.0), frame.top(), frame.bottom()))
    elif kind == "bar":
        ss.base = frame.left() if xscale == "log10" else float(np.clip(axes["x"].pos(0.0), frame.left(), frame.right()))
    if kind in ("column", "bar"):
        sp = _min_spacing(py if swapped else px)
        fraction = min(max(float(st["bar_width"]), 1.0), 100.0) / 200.0
        ss.half = max(fraction * sp, 0.5) if sp else 0.05 * (frame.height() if swapped else frame.width())
    return ss


def _make_legend(eff, series, items, frame):
    if not series:
        return None
    lg, tx = eff["legend"], eff["text"]
    hidden = set(lg.get("hidden") or ())
    order = [i for i in (lg.get("order") or []) if isinstance(i, int) and 0 <= i < len(series)]
    seen = set()
    ordered = []
    for idx in (*order, *range(len(series))):
        if idx not in seen and idx not in hidden:
            seen.add(idx)
            ordered.append(series[idx])
    if not ordered:
        return None
    pt, family = lg["font_pt"], tx["family"]
    sizes = [text_size(ss.name, pt, family) for ss in ordered]
    row_h = max(h for _, h in sizes) + 4
    w = max(LEGEND_MIN_WIDTH, 2 * LEGEND_PAD + LEGEND_SAMPLE + 8 + max(w for w, _ in sizes))
    h = 2 * LEGEND_PAD + row_h * len(ordered)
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
    rows = [(ss, QRectF(x + LEGEND_PAD, y + LEGEND_PAD + n * row_h, w - 2 * LEGEND_PAD, row_h)) for n, ss in enumerate(ordered)]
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


def _light_color(color):
    """The color pulled 70 % toward white, for the Light symbol fill."""
    c = _qcolor(color)
    return QColor.fromRgbF(1 - 0.3 * (1 - c.redF()), 1 - 0.3 * (1 - c.greenF()), 1 - 0.3 * (1 - c.blueF()))


def _draw_markers(p, px, py, marker, size, color, marker_fill="solid", pattern="none"):
    path, filled = marker_path(marker, size)
    fill = canon_marker_fill(marker_fill)
    pattern = canon_pattern(pattern)
    brushes = []
    if not filled:
        p.setPen(_pen(color, 1.0, cap=Qt.RoundCap))
        brushes = [Qt.NoBrush]
    else:
        p.setPen(_pen(color, 0.5 if fill == "solid" else 1.2, cap=Qt.RoundCap))
        base = {"solid": _qcolor(color), "light": _light_color(color), "white": QColor("#FFFFFF")}.get(fill)
        brushes = [QBrush(base) if base is not None else Qt.NoBrush]
        # On a solid fill the pattern is cut out in white, because a pattern in the fill color would not show.
        if pattern != "none":
            brushes.append(QBrush(QColor("#FFFFFF") if fill == "solid" else _qcolor(color), _BRUSH_PATTERNS[pattern]))
    for x, y in zip(px, py):
        if math.isfinite(x) and math.isfinite(y):
            p.save()
            p.translate(x, y)
            for brush in brushes:
                p.setBrush(brush)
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
        p.setBrush(_fill_brush(color, st["opacity"], st["fill_pattern"]))
        for run in runs:
            poly = _polyline(px, py, run)
            poly.append(QPointF(px[run[-1]], ss.base))
            poly.append(QPointF(px[run[0]], ss.base))
            p.drawPolygon(poly)
    if kind in ("column", "bar"):
        p.setPen(_pen("#000000", lw, "solid"))
        default_brush = _fill_brush(color, st["opacity"], st["fill_pattern"])
        for run in runs:
            for j in run:
                override = ss.point_styles.get(int(j))
                pt_color = override.get("color") if override else None
                p.setBrush(_fill_brush(pt_color, st["opacity"], st["fill_pattern"]) if pt_color else default_brush)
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
        idx = np.concatenate(runs) if runs else np.empty(0, dtype=int)
        m_fill = st.get("marker_fill", "solid")
        m_pat = st.get("marker_pattern", "none")
        if not ss.point_styles:
            _draw_markers(p, px[idx], py[idx], st["marker"], st["markersize"], st["marker_color"], m_fill, m_pat)
        else:
            normal = [int(j) for j in idx if int(j) not in ss.point_styles]
            if normal:
                _draw_markers(p, px[normal], py[normal], st["marker"], st["markersize"], st["marker_color"], m_fill,
                              m_pat)
            for j in idx:
                override = ss.point_styles.get(int(j))
                if override:
                    _draw_markers(
                        p,
                        [px[j]],
                        [py[j]],
                        override.get("marker", st["marker"]),
                        float(override.get("size", st["markersize"])),
                        override.get("color", st["marker_color"]),
                        override.get("marker_fill", m_fill),
                        m_pat,
                    )


def _draw_error_bars(p, ss):
    st = ss.style
    if not st["err_show"]:
        return
    color = "#000000" if st["err_color"] == "black" else st["color"]
    centre = ss.px if ss.swapped else ss.py
    # Screen y grows downward, so err_a is the minus side and err_b the plus side.
    err_a = centre if st["err_dir"] == "plus" else ss.err_a
    err_b = centre if st["err_dir"] == "minus" else ss.err_b
    if st["err_style"] == "band":
        _draw_error_band(p, ss, color, err_a, err_b)
        return
    p.setPen(_pen(color, st["err_width"]))
    cap = float(st["err_cap"]) / 2
    for j in range(len(ss.px)):
        a, b = err_a[j], err_b[j]
        if not (math.isfinite(ss.px[j]) and math.isfinite(ss.py[j]) and math.isfinite(a) and math.isfinite(b)):
            continue
        if ss.swapped:
            y = ss.py[j]
            p.drawLine(QPointF(a, y), QPointF(b, y))
            if cap > 0:
                p.drawLine(QPointF(a, y - cap), QPointF(a, y + cap))
                p.drawLine(QPointF(b, y - cap), QPointF(b, y + cap))
        else:
            x = ss.px[j]
            p.drawLine(QPointF(x, a), QPointF(x, b))
            if cap > 0:
                p.drawLine(QPointF(x - cap, a), QPointF(x + cap, a))
                p.drawLine(QPointF(x - cap, b), QPointF(x + cap, b))


def _draw_error_band(p, ss, color, err_a, err_b):
    """A translucent band between the two error edges, one polygon for each unbroken run of points."""
    ok = np.isfinite(ss.px) & np.isfinite(ss.py) & np.isfinite(err_a) & np.isfinite(err_b)
    runs = _runs(np.where(ok, ss.px, np.nan), ss.py)
    p.setPen(Qt.NoPen)
    p.setBrush(_qcolor(color, 0.25))
    for run in runs:
        if len(run) < 2:
            continue
        if ss.swapped:
            edge_a = [QPointF(err_a[j], ss.py[j]) for j in run]
            edge_b = [QPointF(err_b[j], ss.py[j]) for j in run]
        else:
            edge_a = [QPointF(ss.px[j], err_a[j]) for j in run]
            edge_b = [QPointF(ss.px[j], err_b[j]) for j in run]
        p.drawPolygon(QPolygonF(edge_a + edge_b[::-1]))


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


def _draw_grid(p, scene):
    layer, f = scene.eff["layer"], scene.frame
    p.setBrush(Qt.NoBrush)
    for name in ("x", "y"):
        ax = scene.axes[name]
        lo_pos, hi_pos = min(ax.start, ax.end), max(ax.start, ax.end)
        for flag, col_k, w_k, dash_k, values in (
            ("grid_minor", "grid_minor_color", "grid_minor_width", "grid_minor_dash", ax.ticks.minor),
            ("grid_major", "grid_major_color", "grid_major_width", "grid_major_dash", ax.ticks.major),
        ):
            if not axis_option(layer, name, flag):
                continue
            width = float(axis_option(layer, name, w_k) or 0.5)
            color = axis_option(layer, name, col_k) or "#DCE4EC"
            dash = axis_option(layer, name, dash_k) or "solid"
            p.setPen(_pen(color, width, dash))
            for v in values:
                t = float(ax.pos(v))
                if not lo_pos - 1e-6 <= t <= hi_pos + 1e-6:
                    continue
                if ax.horizontal:
                    p.drawLine(QPointF(t, f.top()), QPointF(t, f.bottom()))
                else:
                    p.drawLine(QPointF(f.left(), t), QPointF(f.right(), t))


def _draw_axes(p, scene):
    fr, tk, layer = scene.eff["frame"], scene.eff["ticks"], scene.eff["layer"]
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
            tick_color = axis_option(layer, name, "tick_color") or fr["color"]
            tick_dir = axis_option(layer, name, "tick_dir") or "in"
            p.setPen(_pen(tick_color, tk["width_pt"]))
            lo_pos, hi_pos = min(ax.start, ax.end), max(ax.start, ax.end)
            inward = -1.0 if name in ("x", "right") else 1.0
            for values, length in ((ax.ticks.minor, tk["minor_pt"]), (ax.ticks.major, tk["major_pt"])):
                if tick_dir == "out":
                    d0, d1 = 0.0, -inward * length
                elif tick_dir == "both":
                    d0, d1 = -inward * length, inward * length
                else:
                    d0, d1 = 0.0, inward * length
                for v in values:
                    t = float(ax.pos(v))
                    if not lo_pos - 1e-6 <= t <= hi_pos + 1e-6:
                        continue
                    if name == "x":
                        p.drawLine(QPointF(t, f.bottom() + d0), QPointF(t, f.bottom() + d1))
                    elif name == "top":
                        p.drawLine(QPointF(t, f.top() + d0), QPointF(t, f.top() + d1))
                    elif name == "y":
                        p.drawLine(QPointF(f.left() + d0, t), QPointF(f.left() + d1, t))
                    else:
                        p.drawLine(QPointF(f.right() + d0, t), QPointF(f.right() + d1, t))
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
            p.setBrush(_fill_brush(st["color"], st["opacity"], st.get("fill_pattern", "none")))
            p.drawRect(QRectF(x0, cy - row.height() * 0.3, LEGEND_SAMPLE, row.height() * 0.6))
        else:
            if ss.kind in ("line", "line+symbol"):
                p.setPen(_pen(st["color"], st["linewidth"], st["dash"]))
                p.drawLine(QPointF(x0, cy), QPointF(x0 + LEGEND_SAMPLE, cy))
            if ss.kind in ("scatter", "line+symbol"):
                _draw_markers(p, [x0 + LEGEND_SAMPLE / 2], [cy], st["marker"], st["markersize"],
                              st["marker_color"], st.get("marker_fill", "solid"), st.get("marker_pattern", "none"))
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


def _draw_statistical(p, scene):
    data = scene.statistical
    x, y = scene.axes["x"], scene.axes["y"]
    if data.cumulative is not None:
        positions, percentages = data.cumulative
        xx, yy = x.pos(positions), scene.axes["right"].pos(percentages)
        color = "#BE5030"
        p.setBrush(Qt.NoBrush)
        p.setPen(_pen(color, 1.8))
        p.drawPolyline(_polyline(xx, yy, range(len(xx))))
        _draw_markers(p, xx, yy, "circle", 6, color)
    for vx, vy, label in data.labels:
        origin, end = QPointF(x.pos(0), y.pos(0)), QPointF(x.pos(vx), y.pos(vy))
        p.setPen(_pen("#BE5030", 1.5))
        p.drawLine(origin, end)
        _arrow_head(p, end, origin, 7, "#BE5030")
        TextItem(label, end.x() + (4 if vx >= 0 else -4), end.y(), 12,
                 "ml" if vx >= 0 else "mr", color="#87341D").draw(p)
    if data.geometry:
        kind, args = data.geometry
        {"contour": _draw_contour, "surface": _draw_surface, "scatter-matrix": _draw_matrix}[kind](p, scene, *args)


def _height_color(frac):
    return QColor.fromHsvF(0.64 * (1 - float(np.clip(frac, 0, 1))), 0.72, 0.72)


def _draw_contour(p, scene, xy, z, triangles, title):
    x, y = scene.axes["x"], scene.axes["y"]
    vertices = np.column_stack((x.pos(xy[:, 0]), y.pos(xy[:, 1])))[triangles]
    heights = z[triangles]
    low, high = z.min(), z.max()
    if high == low:
        TextItem(f"{title} = {low:.4g}", scene.frame.center().x(), scene.frame.center().y(), 14, "mc").draw(p)
        return
    p.setBrush(Qt.NoBrush)
    for frac in np.linspace(0.1, 0.9, 9):
        level = low + (high - low) * frac
        edges = []
        for a, b in ((0, 1), (1, 2), (2, 0)):
            za, zb = heights[:, a], heights[:, b]
            mask = (za < level) != (zb < level)
            points = np.full((len(triangles), 2), np.nan)
            t = (level - za[mask]) / (zb[mask] - za[mask])
            points[mask] = vertices[mask, a] + t[:, None] * (vertices[mask, b] - vertices[mask, a])
            edges.append(points)
        p.setPen(QPen(_height_color(frac), 1.5))
        segments = np.stack(edges, axis=1)
        valid = np.isfinite(segments).all(axis=2)
        for ends in segments[valid.sum(axis=1) == 2]:
            a, b = ends[np.isfinite(ends).all(axis=1)]
            p.drawLine(QPointF(*a), QPointF(*b))
    _draw_height_key(p, scene, low, high, title)


def _draw_height_key(p, scene, low, high, title):
    f = scene.frame
    x, y = f.right() - 12, f.top() + 20
    height = min(90, f.height() * 0.45)
    for i in range(30):
        p.fillRect(QRectF(x - 10, y + i * height / 30, 10, height / 30 + 0.2), _height_color(1 - i / 29))
    for value, pos in ((high, y), (low, y + height)):
        TextItem(f"{value:.4g}", x - 14, pos, 10, "mr").draw(p)
    TextItem(title, x, y - 7, 10, "br").draw(p)


def _draw_surface(p, scene, xy, z, triangles, title):
    f = scene.frame
    u, v = ((xy - xy.min(axis=0)) / np.ptp(xy, axis=0)).T
    w = (z - z.min()) / (np.ptp(z) or 1)

    def project(u, v, w):
        return (f.left() + f.width() * (0.08 + 0.56 * u + 0.25 * v),
                f.bottom() - f.height() * (0.23 - 0.11 * u + 0.23 * v + 0.43 * w))

    sx, sy = project(u, v, w)
    p.setPen(_pen("#617181", 0.75))
    origin = QPointF(*project(0, 0, 0))
    for u1, v1, w1 in ((1, 0, 0), (0, 0, 1)):
        p.drawLine(origin, QPointF(*project(u1, v1, w1)))
    # The projection looks toward increasing v and decreasing u, so far faces paint first.
    for tri in triangles[np.argsort(-np.mean(v[triangles] - u[triangles], axis=1))]:
        p.setBrush(_height_color(w[tri].mean()))
        p.drawPolygon(QPolygonF([QPointF(sx[i], sy[i]) for i in tri]))
    p.drawLine(QPointF(*project(1, 0, 0)), QPointF(*project(1, 1, 0)))
    start, end = xy.min(axis=0), xy.max(axis=0)
    for i, (a, b) in enumerate(((1, 0), (0, 1))):
        # Draw the Y axis at the right foot of the surface where its labels remain visible.
        u0, v0 = (0, 0) if i == 0 else (1, 0)
        for frac in (0, 0.5, 1):
            value = start[i] + (end[i] - start[i]) * frac
            px, py = project(u0 + a * frac, v0 + b * frac, 0)
            TextItem(f"{value:.4g}", px + (5 if b else 0), py + (0 if b else 4), 10,
                     "ml" if b else "tc").draw(p)
        px, py = project(u0 + a * 0.5, v0 + b * 0.5, 0)
        TextItem(scene.statistical.titles[i], px + (18 if b else 0), py + (12 if b else 17), 12, "tc").draw(p)
    _draw_height_key(p, scene, z.min(), z.max(), title)


def _draw_matrix(p, scene, columns):
    f = scene.frame
    n = len(columns)
    width, height = f.width() / n, f.height() / n
    pt = min(13, height / 5)
    ranges = [sc.auto_range(*(sc.data_extent([c.values]) or (None, None))) for c in columns]
    for row, cy in enumerate(columns):
        for col, cx in enumerate(columns):
            cell = QRectF(f.left() + col * width, f.top() + row * height, width, height)
            p.setPen(_pen("#B8C5D2", 0.75))
            p.setBrush(Qt.NoBrush)
            p.drawRect(cell)
            area = cell.adjusted(4, 4, -4, -4)
            if not area.isValid():
                continue
            p.save()
            p.setClipRect(area, Qt.IntersectClip)
            if row == col:
                values = cx.values[np.isfinite(cx.values)]
                if len(values):
                    freq, _ = np.histogram(values, bins=10, range=ranges[col])
                    bar = area.width() / len(freq)
                    for i, count in enumerate(freq):
                        h = count / max(freq) * area.height() * 0.62
                        p.fillRect(QRectF(area.left() + i * bar, area.bottom() - h, bar, h), QColor("#26738B"))
                TextItem(cx.name, area.center().x(), area.top(), pt, "tc").draw(p)
            else:
                size = min(len(cx.values), len(cy.values))
                xx, yy = cx.values[:size], cy.values[:size]
                valid = np.isfinite(xx) & np.isfinite(yy)
                px = area.left() + sc.to_unit(xx[valid], *ranges[col]) * area.width()
                py = area.bottom() - sc.to_unit(yy[valid], *ranges[row]) * area.height()
                _draw_markers(p, px, py, "circle", min(3.5, pt / 2), "#26738B")
            p.restore()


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
    _draw_grid(p, scene)
    for ss in scene.series:
        _draw_series(p, ss)
    if scene.statistical:
        _draw_statistical(p, scene)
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
