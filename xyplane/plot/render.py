"""The graph renderer. build_scene() turns Graph.settings and the project data into page-space geometry
(in pt). draw_scene() paints that geometry on any QPainter. The same scene serves hit tests in the UI."""

import logging
import math
from dataclasses import dataclass, field, replace
from functools import lru_cache

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush, QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPainterPathStroker, QPen, QPolygonF, QTransform,
)

from xyplane.plot import layout as lay
from xyplane.plot import scale as sc
from xyplane.calc.reliability import prob_transform
from xyplane.model import legend_text
from xyplane.plot.color_scale import height_color
from xyplane.plot.data import ColumnIndex, SeriesData, resolve_series
from xyplane.plot.settings import (
    COLUMN_KINDS, FILL_KINDS, LINE_KINDS, NO_ERROR_KINDS, OFFSET_LAYOUTS, PT_PER_MM, SYMBOL_KINDS, Y_AXIS_LAYOUTS,
    axis_name, axis_option, canon_kind, canon_marker_fill, canon_pattern, draw_kind, drawn_color,
    effective, series_style,
)
from xyplane.calc.analysis import density_colors
from xyplane.plot.statistical import is_stat_kind, prepare

log = logging.getLogger(__name__)

_FONT_PX = 100
HIT_PT = 4.0
LEGEND_PAD = 6.0
LEGEND_SAMPLE = 36.0
LEGEND_MIN_WIDTH = 109.0
TITLE_GAP = 10.0
OUTSIDE_GAP = 3 * PT_PER_MM
ACCENT = "#0992AA"
OVERLAY_POINT_PT = 6.0
# Kinds whose look is a set of points and lines alone, so a result curve can be drawn in their style.
LIKE_INPUT_KINDS = ("scatter", "line", "line+symbol")
LIKE_INPUT_VEIL = 0.75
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
    # An axis of layer n > 0 is named "y2", "x3" ...; `base` is its kind ("x", "y", "top", "right"). `frame` is the
    # frame it belongs to, `side` the frame edge it stands on, and `offset` its distance outward from that edge (an
    # extra Y axis outside the frame). `link` names the axis whose range it follows. `color` tints the axis of a
    # series (empty for the usual black). A panel's top and right axes are not `selectable`.
    base: str = ""
    layer: int = 0
    frame: object = None
    side: str = ""
    offset: float = 0.0
    link: str = ""
    color: str = ""
    selectable: bool = True
    # Skip the label at the top edge of the frame (stacked panels that touch).
    trim_top: bool = False

    def __post_init__(self):
        self.base = self.base or self.name
        self.side = self.side or {"x": "bottom", "top": "top", "y": "left", "right": "right"}[self.base]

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
    # Per-point baseline in page pt (stacked columns, Floating Column, Fill Between); None means `base` for all.
    bases: object = None
    # Shift of the columns along the category axis (Grouped Columns), `base_x` is the left edge for Y axis drop lines.
    offset: float = 0.0
    base_x: float = 0.0
    # Sheet row of each point when the series draws only some rows (one curve of a Line Series).
    rows: object = None
    # Per-point symbol size and color from Size by, Color by and Display = Density (see _marks); None draws
    # every symbol alike.
    marks: object = None
    # The layer and its frame (None: the frame of the scene). `shift` is the (x, y) offset of Offset Lines and
    # Waterfall in data units. `cover` is a color that hides what lies behind the curve (Waterfall).
    layer: int = 0
    frame: object = None
    shift: tuple = (0.0, 0.0)
    cover: str = ""

    def drawn(self, j):
        """Page position (x, y) where point `j` is drawn. Grouped columns slide along the category axis, so the
        point is not at px, py."""
        x, y = float(self.px[j]), float(self.py[j])
        return (x, y + self.offset) if self.swapped else (x + self.offset, y)


@dataclass
class LayerScene:
    index: int
    frame: QRectF
    # The names of the axes that draw a grid on this layer.
    grid: tuple = ("x", "y")


@dataclass
class LegendScene:
    rect: QRectF
    rows: list
    pt: float
    family: str
    line_width: float
    line_color: str = "#000000"
    text_color: str = "#000000"
    fill_color: str = ""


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
    # Layers of a multi-axis or panel graph (see xyplane.plot.layout). `frame` is then the whole plot area.
    layers: list = field(default_factory=list)
    layout: object = None
    # Graph.settings["view_3d"]: the turn and tilt of the 3D box (see Box3D).
    view_3d: object = None
    # Graph.settings["floor_grid_3d"]: grid lines on the floor of the 3D box.
    floor_grid: bool = True

    @property
    def page_rect(self):
        return QRectF(0, 0, self.page_w, self.page_h)

    @property
    def layer_list(self):
        return self.layers or [LayerScene(0, self.frame)]

    def layer_at(self, pt):
        """The layer whose frame holds the page point, or None. A later layer wins where frames overlap."""
        return next((l for l in reversed(self.layer_list) if l.frame.contains(pt)), None)

    def pan_axes(self, pt):
        """[(source axis name, own axis name)] of the X and Y axes that Pan and scale moves under the page point.
        The own axis gives the frame size and direction; the source axis holds the range (an axis that follows
        another one has the other as its source)."""
        layer = self.layer_at(pt)
        if layer is None:
            return []
        out = []
        for name, ax in self.axes.items():
            if ax.base in ("x", "y") and ax.selectable and ax.frame is not None and ax.frame == layer.frame:
                source = ax.link or name
                if all(src != source for src, _ in out):
                    out.append((source, name))
        return out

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
            if ss.index is not None and _series_hit(ss, pt, ss.frame or self.frame):
                return ("series", ss.index)
        kind = self.statistical.plot_kind if self.statistical else None
        if kind is not None and kind.hit is not None:
            target = kind.hit(self, pt, self.statistical.geometry)
            if target:
                return target
        for name, ax in self.axes.items():
            if ax.selectable and ax.bounds.contains(pt):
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

    def series_parts(self, index):
        """Every scene of the series: a Line Series is drawn as one curve for each label."""
        return [s for s in self.series if s.index == index]

    def point_hit(self, ss, j, dist=0.0):
        """PointHit of point `j` (array position) of series scene `ss`."""
        x_pt, y_pt = ss.drawn(j)
        xv = float(ss.data.x[j]) - ss.shift[0] if ss.data is not None and j < len(ss.data.x) else x_pt
        yv = float(ss.data.y[j]) - ss.shift[1] if ss.data is not None and j < len(ss.data.y) else y_pt
        return PointHit(ss.index, int(ss.rows[j]) if ss.rows is not None else j, x_pt, y_pt, xv, yv, ss.name, dist)

    def locate_point(self, pt, max_dist_pt=14.0):
        """(series scene, array position, distance) of the closest visible point within `max_dist_pt`, or None."""
        best = None
        best_dist = float(max_dist_pt)
        px0, py0 = pt.x(), pt.y()
        for ss in self.series:
            if ss.index is None:
                continue
            for j in range(len(ss.px)):
                x_pt, y_pt = ss.drawn(j)
                if not (math.isfinite(x_pt) and math.isfinite(y_pt)):
                    continue
                dist = math.hypot(x_pt - px0, y_pt - py0)
                if dist <= best_dist:
                    best_dist = dist
                    best = (ss, j, dist)
        return best

    def nearest_point(self, pt, max_dist_pt=14.0):
        """Return PointHit for the closest visible point within `max_dist_pt`, or None."""
        found = self.locate_point(pt, max_dist_pt)
        return None if found is None else self.point_hit(found[0], found[1], found[2])

    def axis_values_at(self, pt):
        """(X, Y) axis values under the page point in the layer that holds it, or None outside every layer.
        The values follow each axis scale, so a log axis reads as the real value."""
        layer = self.layer_at(pt)
        if layer is None:
            return None
        out = []
        for base in ("x", "y"):
            ax = self.axes.get(axis_name(base, layer.index)) or self.axes.get(base)
            if ax is None or not hasattr(ax, "value"):
                return None
            out.append(ax.value(pt.x() if getattr(ax, "horizontal", True) else pt.y()))
        return tuple(out)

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
                    hits.append(int(ss.rows[j]) if ss.rows is not None else j)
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


def _border_pen(st, width=None):
    """The outline of a column. Black is the default; Series color follows the fill; None draws no outline."""
    if st["border_color"] == "none":
        return Qt.NoPen
    return _pen(drawn_color(st["border_color"], st["color"]), st["border_width"] if width is None else width, st["border_dash"])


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
    index = ColumnIndex(project)

    spec = graph.settings.get("stat_plot")
    statistical = None
    if isinstance(spec, dict) and is_stat_kind(spec.get("kind")):
        cols = [index.by_id.get(col_id) for col_id in spec.get("columns", [])]
        if all(c is not None for c in cols) and (cols or spec.get("kind") == "probability"):
            try:
                statistical = prepare(spec, cols)
            except (ValueError, TypeError, IndexError):
                # A project can outlive the selection or valid data that produced the graph.
                pass

    layout = None if statistical else eff["layout"]
    count = lay.layer_count(graph.settings, layout) if layout else 1
    specs = lay.layer_specs(layout, count) if layout else None
    all_s = eff["all_series"]
    items, layer_of = [], []
    # The axis titles come from the first series of a layer, hidden or not, so hiding it keeps the titles.
    title_series = {}
    for i, s in enumerate(eff["series"]):
        if layout is None and int(s.get("layer", 0) or 0) != 0:
            continue
        d = resolve_series(index, s)
        if d is None:
            continue
        raw_kind = canon_kind(s.get("kind") or all_s.get("kind"))
        kind = draw_kind(raw_kind, series_style(s, i, raw_kind, all_series=all_s))
        if kind in NO_ERROR_KINDS:
            d = replace(d, err=None)
        n_layer = lay.clamp_layer(s.get("layer"), count)
        title_series.setdefault(n_layer, (s, kind, d))
        # A hidden series leaves the drawing, the legend and the automatic axis range. Colors and symbols follow
        # the series index, so the other series keep theirs.
        if s.get("hidden"):
            continue
        if kind == "line_series" and d.labels is not None:
            parts = _label_curves(d)
            items.extend((i, s, kind, part) for part in parts)
            layer_of.extend([n_layer] * len(parts))
        else:
            items.append((i, s, kind, d))
            layer_of.append(n_layer)
    if layout and layout["kind"] == "marginal":
        _add_marginals(items, layer_of, layout, all_s)
    shifts = _offset_items(items, layout) if layout and layout["kind"] in OFFSET_LAYOUTS else [(0.0, 0.0)] * len(items)

    if statistical:
        items.extend(statistical.series)
        layer_of.extend([0] * len(statistical.series))
        shifts.extend([(0.0, 0.0)] * len(statistical.series))
    styles = [series_style(s_raw, _style_index(i, j, d), kind, all_series=all_s)
              for j, (i, s_raw, kind, d) in enumerate(items)]
    curve_keys = _color_curves(items, styles, all_s, index, eff["color_scale"])

    # Every layer: its series, extent arrays and scales. Layers that follow another layer's axis join its arrays.
    plans = []
    for n in range(count):
        opts = eff["layers"][n] if n < len(eff["layers"]) else {}
        members = [j for j in range(len(items)) if layer_of[j] == n]
        sub = [items[j] for j in members]
        sub_styles = [styles[j] for j in members]
        xscale, yscale = sc.canon_scale(opts.get("x_scale")), sc.canon_scale(opts.get("y_scale"))
        xs, ys = [], []
        if statistical and n == 0:
            if statistical.probability:
                xscale = yscale = "linear"
            x_extent, y_extent = statistical.extents
            xs.append(x_extent)
            ys.append(y_extent)
        spans = _spans(sub, sub_styles)
        slots = _slots(sub, sub_styles)
        raw_xs, raw_ys = _extent_arrays(sub, spans, xs, ys, xscale, yscale)
        ext_x = sc.data_extent(raw_xs, xscale)
        ext_y = sc.data_extent(raw_ys, yscale)
        pad_x_lo = not (any(k == "bar" for _, _, k, _ in sub) and xscale == "linear" and ext_x is not None and ext_x[0] >= 0)
        pad_y_lo = not (any(k in ("column", "area", "grouped_columns") for _, _, k, _ in sub) and yscale == "linear" and ext_y is not None and ext_y[0] >= 0)
        plans.append({"opts": opts, "members": members, "sub": sub, "spans": spans, "slots": slots, "xs": xs, "ys": ys,
                      "xscale": xscale, "yscale": yscale, "pad": {"x": pad_x_lo, "y": pad_y_lo}})

    frames = lay.layer_frames(layout, count, frame) if layout else [frame]
    axes, layer_axes, layer_scenes = {}, [], []
    for n, plan in enumerate(plans):
        spec = specs[n] if specs else None
        if spec is not None and not spec.own_frame_axes and not plan["members"]:
            layer_axes.append(None)
            continue
        own = {}
        for base, horizontal in (("x", True), ("y", False)):
            root = (spec.link_x if base == "x" else spec.link_y) if spec else None
            if spec is not None and not spec.own_frame_axes and base == "x":
                own[base] = layer_axes[0]["x"]
                continue
            source = plans[root] if root is not None else plan
            group = [source] + [p for k, p in enumerate(plans) if k != (root if root is not None else n)
                                and _links_to(specs, k, base, root if root is not None else n)]
            arrays = [a for p in group for a in p[f"{base}s"]]
            scale_name = source[f"{base}scale"]
            pad_lo = all(p["pad"][base] for p in group if p["members"] or p is source)
            auto = sc.auto_range(*(sc.data_extent(arrays, scale_name) or (None, None)), scale_name, pad_lo=pad_lo)
            rng = source["opts"].get(f"{base}_range")
            lo, hi = (float(rng[0]), float(rng[1])) if sc.valid_range(rng, scale_name) else auto
            reverse = bool(axis_option(source["opts"], base, "reverse")) if root is not None else None
            ax = _make_axis(base, horizontal, scale_name, lo, hi, auto, frames[n], plan["opts"], eff, reverse=reverse)
            ax.link = axis_name(base, root) if root is not None else ""
            own[base] = ax
        if spec is None or spec.own_frame_axes:
            for base, src in (("top", "x"), ("right", "y")):
                a = own[src]
                own[base] = _make_axis(base, base == "top", a.scale, a.lo, a.hi, a.auto, frames[n], plan["opts"], eff,
                                       reverse=bool(axis_option(plan["opts"], src, "reverse")))
        layer_axes.append(own)

    first_by_layer = dict(title_series)
    for j, (_, _, kind, d) in enumerate(items):
        first_by_layer.setdefault(layer_of[j], (items[j][1], kind, d))
    for n, own in enumerate(layer_axes):
        if own is None:
            continue
        spec = specs[n] if specs else None
        plan = plans[n]
        titles = {"x": "", "y": "", "top": "", "right": ""}
        first = first_by_layer.get(n)
        if first:
            s_raw, kind, d = first
            xcol, ycol = (d.ycol, d.xcol) if kind == "bar" else (d.xcol, d.ycol)
            titles["x"] = _col_title(xcol) if xcol is not None else "Row number"
            titles["y"] = _col_title(ycol) if ycol is not None else "Row number"
            if s_raw.get("axis_titles"):
                titles["x"], titles["y"] = s_raw["axis_titles"]
        if statistical and n == 0:
            titles["x"], titles["y"] = statistical.titles
        for base, ax in own.items():
            if n > 0 and spec is not None and not spec.own_frame_axes and base == "x":
                continue
            ax.layer, ax.frame, ax.name = n, frames[n], axis_name(base, n)
            if layout:
                ax.show_labels = bool(axis_option(plan["opts"], base, "labels", lay.label_default(layout, count, n, base)))
                ax.trim_top = lay.trims_top_label(layout, n, base)
                if not lay.title_default(layout, count, n, base):
                    titles[base] = ""
            t = plan["opts"].get(f"{base}_title")
            ax.title = t if isinstance(t, str) else titles[base]
            ax.selectable = n == 0 or base in ("x", "y")
            axes[ax.name] = ax
        layer_scenes.append(LayerScene(n, frames[n], ("x", "y") if n == 0 else tuple(
            axis_name(base, n) for base in ("x", "y") if base in own and own[base].layer == n)))
    if layout and layout["kind"] in Y_AXIS_LAYOUTS:
        _place_y_layers(axes, layer_axes, plans, styles, eff)
    if statistical:
        _stat_axes(statistical, axes, frame, eff["layer"], eff)
    _place_axis_texts(axes, frame, eff, layout)

    series = []
    for j, (i, s, kind, d) in enumerate(items):
        n = layer_of[j]
        own = layer_axes[n]
        if own is None:
            continue
        plan = plans[n]
        pos = plan["members"].index(j)
        ss = _series_scene(i, s, kind, styles[j], d, own, frames[n], own["y"].scale, own["x"].scale,
                           plan["spans"].get(pos), plan["slots"].get(pos))
        ss.layer, ss.frame, ss.shift = n, frames[n], shifts[j]
        if layout and layout["kind"] == "waterfall":
            ss.cover = eff["page"]["background"]
        series.append(ss)
        if i is not None and kind in ("scatter", "line+symbol"):
            series[-1].marks = _marks(s, all_s, d, index, eff["color_scale"])
        elif j in curve_keys:
            series[-1].marks = {"size": None, "size_key": None, "color": None, "color_key": curve_keys[j],
                                "density": False}
    legend = _make_legend(eff, series, items, frame) if eff["legend"]["show"] else None
    scene = Scene(pw, ph, eff, frame, axes, series, legend, [], statistical, layer_scenes if layout else [], layout,
                  graph.settings.get("view_3d"), graph.settings.get("floor_grid_3d", True) is not False)
    scene.annotations = [_annotation_scene(a, scene) for a in eff["annotations"]]
    return scene


def _links_to(specs, k, base, root):
    """True when layer k follows layer `root` on this axis."""
    if specs is None:
        return False
    return (specs[k].link_x if base == "x" else specs[k].link_y) == root


def _extent_arrays(items, spans, xs, ys, xscale, yscale):
    """Fill `xs` and `ys` with the arrays that set the auto range of the items of one layer. Returns the plain
    X and Y values (no error bars or baselines) that decide whether the range may start below the data."""
    raw_xs, raw_ys = [], []
    for j, (_, s_raw, kind, d) in enumerate(items):
        top = spans[j][1] if j in spans else d.y
        h, v = (top, d.x) if kind == "bar" else (d.x, top)
        masked_idx = _masked_local(s_raw, d, len(h))
        if masked_idx:
            h = np.array(h, dtype=float, copy=True)
            v = np.array(v, dtype=float, copy=True)
            h[masked_idx] = np.nan
            v[masked_idx] = np.nan
        xs.append(h)
        ys.append(v)
        raw_xs.append(h)
        raw_ys.append(v)
        if j in spans:
            (xs if kind == "bar" else ys).append(spans[j][0])
        if d.err is not None:
            (xs if kind == "bar" else ys).extend([(h if kind == "bar" else v) - d.err, (h if kind == "bar" else v) + d.err])
        if kind in ("column", "area", "grouped_columns") and yscale == "linear":
            ys.append([0.0])
        if kind == "bar" and xscale == "linear":
            xs.append([0.0])
        cat, cat_scale = (v, yscale) if kind == "bar" else (h, xscale)
        if kind in COLUMN_KINDS and cat_scale == "linear":
            sp = _min_spacing(cat)
            if sp:
                (ys if kind == "bar" else xs).append([np.nanmin(cat) - sp / 2, np.nanmax(cat) + sp / 2])
            elif len(cat) == 1 and np.isfinite(cat[0]):
                (ys if kind == "bar" else xs).append([cat[0] - 0.5, cat[0] + 0.5])
    return raw_xs, raw_ys


def _add_marginals(items, layer_of, layout, all_s):
    """Histograms of the X and Y values of the first series, for the frames above and right of the main frame."""
    first = next(((j, it) for j, it in enumerate(items) if it[0] is not None and layer_of[j] == 0), None)
    if first is None:
        return
    j, (i, s, _, d) = first
    color = series_style(s, i, "scatter", all_series=all_s)["color"]
    bins = layout.get("bins")
    style = {"color": color, "bar_width": 100.0, "opacity": 0.55}
    cx, nx = lay.histogram(d.x, bins)
    cy, ny = lay.histogram(d.y, bins)
    items.append((None, {"name": "Count of X", "style": dict(style), "axis_titles": ("", "Count")}, "column",
                  SeriesData(cx, nx, None, d.xcol, None)))
    layer_of.append(1)
    items.append((None, {"name": "Count of Y", "style": dict(style), "axis_titles": ("Count", "")}, "bar",
                  SeriesData(cy, ny, None, None, d.ycol)))
    layer_of.append(2)


def _offset_items(items, layout):
    """Move series k by k steps (Offset Lines, Waterfall). Returns the (x, y) shift of each item."""
    def spread(values):
        finite = [np.asarray(v, dtype=float)[np.isfinite(v)] for v in values]
        return max((float(np.ptp(f)) for f in finite if f.size), default=0.0)
    x_step, y_step = lay.offset_steps(layout, spread([d.x for *_, d in items]), spread([d.y for *_, d in items]))
    shifts = []
    for j, (i, s, kind, d) in enumerate(items):
        dx, dy = j * x_step, j * y_step
        items[j] = (i, s, kind, replace(d, x=d.x + dx, y=d.y + dy, y2=None if d.y2 is None else d.y2 + dy))
        shifts.append((dx, dy))
    return shifts


def _place_y_layers(axes, layer_axes, plans, styles, eff):
    """Color the Y axes after their series and put the extra Y axes side by side outside the right edge."""
    tx, tk = eff["text"], eff["ticks"]
    offset = 0.0
    for n, own in enumerate(layer_axes):
        if own is None:
            continue
        first = next((j for j in plans[n]["members"]), None)
        ay = own["y"]
        if first is not None:
            ay.color = styles[first]["color"]
        if n == 0:
            # The extra Y axis stands on the right edge, so the mirror axis of layer 0 stays hidden.
            for key, attr in (("line", "show_line"), ("ticks", "show_ticks")):
                if f"right_{key}" not in plans[0]["opts"]:
                    setattr(axes["right"], attr, False)
            # A hidden axis would otherwise take clicks meant for the extra Y axis on the same edge.
            if not axes["right"].show_line and not axes["right"].show_ticks:
                axes["right"].selectable = False
            continue
        ay.side, ay.offset = "right", offset
        label_w = max((text_size(t, tx["tick_pt"], tx["family"])[0] for t in ay.labels), default=0.0) if ay.show_labels else 0.0
        offset += tk["label_gap_pt"] + label_w + TITLE_GAP + tx["title_pt"] * 1.25 + 8.0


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
    if data.plot_kind is not None:
        hidden = data.plot_kind.axes == "none"
    else:
        hidden = bool(data.geometry) and data.geometry[0] in ("surface", "scatter-matrix")
    if hidden:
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


def _place_axis_texts(axes, frame, eff, layout=None):
    tx, tk = eff["text"], eff["ticks"]
    gap = tk["label_gap_pt"]
    # The histograms of a Marginal Plot stand close to the main frame, so a number of their Count axis can touch a
    # number of another layer's axis and read as one. That number is left out. Layer 0 comes first in `axes`.
    keep_apart = bool(layout) and layout["kind"] == "marginal"
    placed = []
    for ax in axes.values():
        layer = eff["layers"][ax.layer] if ax.layer < len(eff["layers"]) else {}
        name, side, f = ax.base, ax.side, ax.frame or frame
        edge = f.right() + ax.offset
        ax.texts = []
        family, color = tx["family"], ax.color or tx["color"]
        pt, tpt = tx["tick_pt"], tx["title_pt"]
        lcolor = axis_option(layer, name, "label_color") or color
        lbold = bool(axis_option(layer, name, "label_bold"))
        litalic = bool(axis_option(layer, name, "label_italic"))
        lrot = float(axis_option(layer, name, "label_rotation") or 0.0)
        label_w = label_h = 0.0
        if ax.show_labels:
            previous = None
            for v, text in zip(ax.ticks.major, ax.labels):
                p = float(ax.pos(v))
                if ax.trim_top and abs(p - f.top()) < 1.0:
                    continue
                if ax.layer > 0 and ax.horizontal:
                    # A narrow panel or histogram cannot hold every number side by side.
                    half = text_size(text, pt, family)[0] / 2
                    if previous is not None and p - half < previous[1] + 4.0 and p + half > previous[0] - 4.0:
                        continue
                    previous = (p - half, p + half)
                if side == "bottom":
                    item = TextItem(text, p, f.bottom() + gap, pt, "tc", lrot, family, lcolor, lbold, litalic)
                elif side == "top":
                    item = TextItem(text, p, f.top() - gap, pt, "bc", lrot, family, lcolor, lbold, litalic)
                elif side == "left":
                    item = TextItem(text, f.left() - gap, p, pt, "mr", lrot, family, lcolor, lbold, litalic)
                else:
                    item = TextItem(text, edge + gap, p, pt, "ml", lrot, family, lcolor, lbold, litalic)
                r = item.rect()
                if keep_apart and ax.layer > 0 and any(
                        o != ax.layer and r.adjusted(-4.0, -4.0, 4.0, 4.0).intersects(q) for o, q in placed):
                    continue
                placed.append((ax.layer, r))
                label_w, label_h = max(label_w, r.width()), max(label_h, r.height())
                ax.texts.append(item)
        if ax.title:
            color = axis_option(layer, name, "title_color") or color
            cx, cy = f.center().x(), f.center().y()
            if side == "bottom":
                item = TextItem(ax.title, cx, f.bottom() + gap + label_h + TITLE_GAP, tpt, "tc", family=family, color=color)
            elif side == "top":
                item = TextItem(ax.title, cx, f.top() - gap - label_h - TITLE_GAP, tpt, "bc", family=family, color=color)
            elif side == "left":
                item = TextItem(ax.title, f.left() - gap - label_w - TITLE_GAP, cy, tpt, "bc", -90.0, family, color)
            else:
                item = TextItem(ax.title, edge + gap + label_w + TITLE_GAP, cy, tpt, "bc", 90.0, family, color)
            ax.texts.append(item)
        line = {"bottom": QRectF(f.left(), f.bottom() - HIT_PT, f.width(), 2 * HIT_PT),
                "top": QRectF(f.left(), f.top() - HIT_PT, f.width(), 2 * HIT_PT),
                "left": QRectF(f.left() - HIT_PT, f.top(), 2 * HIT_PT, f.height()),
                "right": QRectF(edge - HIT_PT, f.top(), 2 * HIT_PT, f.height())}[side]
        box = line
        for t in ax.texts:
            box = box.united(t.rect())
        ax.bounds = box


def _runs(px, py):
    idx = np.flatnonzero(np.isfinite(px) & np.isfinite(py))
    return np.split(idx, np.flatnonzero(np.diff(idx) > 1) + 1) if idx.size else []


def _label_curves(d):
    """One SeriesData for each distinct Label value, in order of first appearance. Rows with an empty label
    belong to no curve."""
    rows_of = {}
    for row, name in enumerate(d.labels):
        if name != "":
            rows_of.setdefault(str(name), []).append(row)
    if not rows_of:
        return [d]
    out = []
    for k, (name, rows) in enumerate(rows_of.items()):
        rows = np.array(rows, dtype=int)
        out.append(replace(d, x=d.x[rows], y=d.y[rows], err=None if d.err is None else d.err[rows], rows=rows,
                           group=name, group_index=k))
    return out


def _color_curves(items, styles, all_s, index, scale):
    """Color by of a Line Series (style key color_by, the id of a Z column): each curve takes the height color of
    the mean Z of its rows, on the scale of the means of that series. Changes `styles` in place and returns
    {item position: (low, high, column)}, the key to draw for each colored curve."""
    keys, means = {}, {}
    for j, (i, s_raw, kind, d) in enumerate(items):
        if kind != "line_series" or d.group is None or d.rows is None:
            continue
        col_id = {**(all_s.get("style") or {}), **(s_raw.get("style") or {})}.get("color_by")
        col = index.by_id.get(col_id) if col_id else None
        if col is None or not col.is_numeric:
            continue
        values = np.asarray(col.values, dtype=float)
        z = values[d.rows[d.rows < len(values)]]
        z = z[np.isfinite(z)]
        if z.size:
            means.setdefault(i, []).append((j, float(z.mean()), col))
    for i, group in means.items():
        low, high = min(m for _, m, _ in group), max(m for _, m, _ in group)
        for j, mean, col in group:
            color = height_color((mean - low) / (high - low) if high > low else 0.5, scale).name()
            styles[j] = {**styles[j], "color": color, "marker_color": color}
            keys[j] = (low, high, col)
    return keys


def _style_index(i, j, d):
    """The position that picks the automatic color and symbol: the series index, plus the curve number inside
    a Line Series so that each curve gets its own color."""
    if i is None:
        return j
    return i + d.group_index if d.group is not None else i


def _spans(items, styles):
    """{item position: (base values, top values)} in data units for the items that have a second value: the two
    Y columns of Fill Between and Floating Column, and the running total of stacked columns."""
    spans = {}
    totals = {}
    for j, (i, _, kind, d) in enumerate(items):
        if kind in ("fill_between", "floating_column"):
            spans[j] = (d.y2 if d.y2 is not None else np.zeros(len(d.y)), d.y)
        elif kind in ("column", "bar") and i is not None and styles[j]["stack"]:
            total = totals.setdefault(kind, {})
            lower = np.array([total.get(float(c), 0.0) for c in d.x])
            spans[j] = (lower, lower + d.y)
            for c, value in zip(d.x, d.y):
                total[float(c)] = total.get(float(c), 0.0) + (float(value) if np.isfinite(value) else 0.0)
    return spans


def _slots(items, styles):
    """{item position: (slot, slot count, width %)} for Grouped Columns. The width of the first grouped series
    holds for the whole group, so the columns of one category stay together."""
    members = [j for j, (_, _, kind, _) in enumerate(items) if kind == "grouped_columns"]
    return {j: (k, len(members), styles[members[0]]["bar_width"]) for k, j in enumerate(members)}


def _masked_local(s, d, n):
    """Positions inside the drawn rows of the masked sheet rows."""
    masked = {k for k in (s.get("masked") or ()) if isinstance(k, int) and k >= 0}
    if d.rows is None:
        return [k for k in masked if k < n]
    return [pos for pos, row in enumerate(d.rows) if int(row) in masked]


def hidden_point_count(scene):
    """Points with finite data that the scene cannot place, so they are not drawn. Empty cells and points the user
    masked are not counted. Only a log axis turns a finite value into a position that does not exist."""
    total = 0
    for ss in scene.series:
        d = ss.data
        if d is None or getattr(d, "x", None) is None or getattr(d, "y", None) is None:
            continue
        x, y = np.asarray(d.x), np.asarray(d.y)
        n = min(len(x), len(y), len(ss.px), len(ss.py))
        try:
            x, y = x[:n].astype(float), y[:n].astype(float)
        except (TypeError, ValueError):
            continue
        lost = np.isfinite(x) & np.isfinite(y) & ~(np.isfinite(ss.px[:n]) & np.isfinite(ss.py[:n]))
        for k in ss.masked:
            if k < n:
                lost[k] = False
        total += int(lost.sum())
    return total


def _series_scene(i, s, kind, st, d, axes, frame, yscale, xscale, span=None, slot=None):
    swapped = kind == "bar"
    top = span[1] if span is not None else d.y
    h, v = (top, d.x) if swapped else (d.x, top)
    px = np.clip(axes["x"].pos(h), -1e6, 1e6)
    py = np.clip(axes["y"].pos(v), -1e6, 1e6)
    masked = tuple(sorted(_masked_local(s, d, len(px))))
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
    if d.rows is not None:
        # Point styles are named by sheet row; a curve of a Line Series holds some of the rows.
        local = {int(row): pos for pos, row in enumerate(d.rows)}
        point_styles = {local[k]: v for k, v in point_styles.items() if k in local}
    name = d.group if d.group is not None else s.get("name") or legend_text(d.ycol)
    ss = SeriesScene(i, kind, st, name, d, swapped, px, py, masked=masked, point_styles=point_styles, rows=d.rows)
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
    if kind in ("column", "area", "grouped_columns", "floating_column", "fill_between"):
        ss.base = frame.bottom() if yscale == "log10" else float(np.clip(axes["y"].pos(0.0), frame.top(), frame.bottom()))
    elif kind == "bar":
        ss.base = frame.left() if xscale == "log10" else float(np.clip(axes["x"].pos(0.0), frame.left(), frame.right()))
    elif kind == "drop_lines":
        ss.base, ss.base_x = frame.bottom(), frame.left()
    if span is not None:
        axis = axes["x"] if swapped else axes["y"]
        bases = np.clip(axis.pos(span[0]), -1e6, 1e6)
        if masked:
            bases = np.array(bases, dtype=float, copy=True)
            bases[list(masked)] = np.nan
        ss.bases = bases
    if kind in COLUMN_KINDS:
        sp = _min_spacing(py if swapped else px)
        width = slot[2] if slot else st["bar_width"]
        fraction = min(max(float(width), 1.0), 100.0) / 200.0
        full = max(fraction * sp, 0.5) if sp else 0.05 * (frame.height() if swapped else frame.width())
        if slot:
            k, n, _ = slot
            ss.half = full / n
            ss.offset = -full + (2 * k + 1) * full / n
        else:
            ss.half = full
    return ss


MARK_SIZE_RANGE = (0.4, 2.0)


def _marks(s, all_s, d, index, scale):
    """What Size by, Color by and Display = Density (style keys size_by, color_by, display) change for each
    point of one series, or None when none is set. `size` and `color_u` run from 0 to 1 over the Z column, and
    NaN marks a point with no Z value."""
    raw = {}
    for source in (all_s.get("style"), s.get("style")):
        if isinstance(source, dict):
            raw.update(source)
    rows = d.rows if d.rows is not None else np.arange(len(d.x))

    def unit(col_id):
        col = index.by_id.get(col_id) if col_id else None
        if col is None or not col.is_numeric:
            return None
        values = np.asarray(col.values, dtype=float)
        z = np.full(len(rows), np.nan)
        inside = rows < len(values)
        z[inside] = values[rows[inside]]
        finite = z[np.isfinite(z)]
        if not finite.size:
            return None
        lo, hi = float(finite.min()), float(finite.max())
        return (z - lo) / (hi - lo) if hi > lo else np.where(np.isfinite(z), 0.5, np.nan), lo, hi, col

    size, color = unit(raw.get("size_by")), unit(raw.get("color_by"))
    density = raw.get("display") == "density"
    if size is None and color is None and not density:
        return None
    marks = {"size": size[0] if size else None, "size_key": size[1:] if size else None,
             "color": None, "color_key": None, "density": density}
    if color is not None:
        marks["color"] = [None if not math.isfinite(u) else height_color(u, scale).name() for u in color[0]]
        marks["color_key"] = color[1:]
    if density:
        marks["color"] = density_colors(d.x, d.y)
        marks["color_key"] = None
    return marks


def _make_legend(eff, series, items, frame):
    if not series:
        return None
    lg, tx = eff["legend"], eff["text"]
    hidden = set(lg.get("hidden") or ())
    # `hidden` and `order` count the series of the settings. A Line Series draws one scene series per label, so
    # the scene series are grouped by their settings index; derived series have no index and always show.
    groups = {}
    for pos, ss in enumerate(series):
        groups.setdefault(ss.index if ss.index is not None else ("derived", pos), []).append(ss)
    order = [i for i in (lg.get("order") or []) if isinstance(i, int) and i in groups]
    seen = set()
    ordered = []
    for key in (*order, *groups):
        if key not in seen and key not in hidden:
            seen.add(key)
            ordered.extend(groups[key])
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
    elif place == "free":
        # Kept against the frame, so the legend moves with the graph when the frame moves or the page grows.
        x = frame.left() + float(lg.get("x_mm", 0.0)) * PT_PER_MM
        y = frame.top() + float(lg.get("y_mm", 0.0)) * PT_PER_MM
    else:
        x, y = frame.left() + inset_x, frame.top() + inset_y
    rows = [(ss, QRectF(x + LEGEND_PAD, y + LEGEND_PAD + n * row_h, w - 2 * LEGEND_PAD, row_h)) for n, ss in enumerate(ordered)]
    return LegendScene(QRectF(x, y, w, h), rows, pt, family, lg["line_width"], lg["line_color"],
                       lg["text_color"], lg["fill_color"] if lg["fill"] else "")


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


def _column_rect(ss, j):
    """The rectangle of column j, or None when its baseline is missing."""
    x, y = ss.px[j], ss.py[j]
    b = ss.base if ss.bases is None else ss.bases[j]
    if not math.isfinite(b):
        return None
    if ss.swapped:
        return QRectF(min(x, b), y + ss.offset - ss.half, abs(x - b), 2 * ss.half)
    return QRectF(x + ss.offset - ss.half, min(y, b), 2 * ss.half, abs(y - b))


def _fill_runs(ss):
    py = ss.py if ss.bases is None else np.where(np.isfinite(ss.bases), ss.py, np.nan)
    return _runs(ss.px, py)


def _fill_polygon(ss, run):
    """The filled area of one run: down to the baseline for Area, down to the second curve for Fill Between."""
    top = [QPointF(ss.px[j], ss.py[j]) for j in run]
    if ss.bases is not None:
        low = [QPointF(ss.px[j], ss.bases[j]) for j in reversed(run)]
    else:
        low = [QPointF(ss.px[run[-1]], ss.base), QPointF(ss.px[run[0]], ss.base)]
    return QPolygonF(top + low)


def _series_hit(ss, pt, frame):
    if not frame.adjusted(-HIT_PT, -HIT_PT, HIT_PT, HIT_PT).contains(pt):
        return False
    px, py = ss.px, ss.py
    ok = np.isfinite(px) & np.isfinite(py)
    if not ok.any():
        return False
    x, y = pt.x(), pt.y()
    if ss.kind in COLUMN_KINDS:
        for j in np.flatnonzero(ok):
            r = _column_rect(ss, j)
            if r is not None and r.contains(pt):
                return True
        return False
    if ss.kind in FILL_KINDS:
        for run in _fill_runs(ss):
            poly = _fill_polygon(ss, run)
            if poly.containsPoint(pt, Qt.OddEvenFill):
                return True
    reach = HIT_PT + 1
    if ss.kind in SYMBOL_KINDS:
        r = max(ss.style["markersize"] / 2, HIT_PT)
        if np.any((px[ok] - x) ** 2 + (py[ok] - y) ** 2 <= r * r):
            return True
        if ss.kind in ("scatter", "drop_lines"):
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


THIN_STRIP_PT = 0.05
THIN_MIN_POINTS = 2000


def _thin(px, py, run):
    """The points of `run` a polyline needs at THIN_STRIP_PT page resolution. Consecutive points in one
    vertical strip keep only the first, lowest, highest and last, so the drawn line covers the same pixels even
    at the largest zoom. Dense curves otherwise cost a Python point each and stall the painter with a wide pen."""
    run = np.asarray(run)
    if run.size < THIN_MIN_POINTS:
        return run
    x, y = px[run], py[run]
    strip = np.floor(x / THIN_STRIP_PT)
    starts = np.flatnonzero(np.r_[True, strip[1:] != strip[:-1]])
    if starts.size * 4 >= run.size:
        return run
    group = np.repeat(np.arange(starts.size), np.diff(np.r_[starts, run.size]))
    order = np.lexsort((y, group))
    ends = np.r_[starts[1:], run.size] - 1
    keep = np.concatenate((starts, ends, order[starts], order[ends]))
    return run[np.unique(keep)]


def _polyline(px, py, run):
    return QPolygonF([QPointF(px[j], py[j]) for j in _thin(px, py, run)])


def _draw_series(p, ss):
    st, kind = ss.style, ss.kind
    color, lw = st["color"], st["linewidth"]
    px, py = ss.px, ss.py
    runs = _runs(px, py)
    if ss.cover:
        p.setPen(Qt.NoPen)
        p.setBrush(_qcolor(ss.cover))
        bottom = (ss.frame.bottom() if ss.frame is not None else float(np.nanmax(py))) + 1.0
        for run in runs:
            if len(run) > 1:
                p.drawPolygon(QPolygonF([QPointF(px[j], py[j]) for j in run] +
                                        [QPointF(px[run[-1]], bottom), QPointF(px[run[0]], bottom)]))
    if kind in FILL_KINDS:
        p.setPen(Qt.NoPen)
        p.setBrush(_fill_brush(color, st["opacity"], st["fill_pattern"]))
        for run in _fill_runs(ss):
            p.drawPolygon(_fill_polygon(ss, run))
    if kind in COLUMN_KINDS:
        p.setPen(_border_pen(st))
        default_brush = _fill_brush(color, st["opacity"], st["fill_pattern"])
        for run in runs:
            for j in run:
                rect = _column_rect(ss, j)
                if rect is None:
                    continue
                override = ss.point_styles.get(int(j))
                pt_color = override.get("color") if override else None
                p.setBrush(_fill_brush(pt_color, st["opacity"], st["fill_pattern"]) if pt_color else default_brush)
                p.drawRect(rect)
    if kind in LINE_KINDS:
        p.setBrush(Qt.NoBrush)
        p.setPen(_pen(color, lw, st["dash"]))
        for run in runs:
            if len(run) > 1:
                p.drawPolyline(_polyline(px, py, run))
        if kind == "fill_between":
            # The second curve is the other edge of the filled area.
            for run in _runs(px, ss.bases):
                if len(run) > 1:
                    p.drawPolyline(_polyline(px, ss.bases, run))
    if kind == "drop_lines":
        p.setPen(_pen(color, st["drop_width"], st["drop_dash"]))
        for run in runs:
            for j in run:
                if st["drop_to"] in ("x", "both"):
                    p.drawLine(QPointF(px[j], py[j]), QPointF(px[j], ss.base))
                if st["drop_to"] in ("y", "both"):
                    p.drawLine(QPointF(px[j], py[j]), QPointF(ss.base_x, py[j]))
    if ss.err_a is not None:
        _draw_error_bars(p, ss)
    if kind in SYMBOL_KINDS:
        idx = np.concatenate(runs) if runs else np.empty(0, dtype=int)
        m_fill = st.get("marker_fill", "solid")
        m_pat = st.get("marker_pattern", "none")
        if ss.marks:
            _draw_marked(p, ss, idx, m_fill, m_pat)
        elif not ss.point_styles:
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


def _draw_marked(p, ss, idx, fill, pattern):
    """Symbols one at a time, because each point has its own size and color."""
    st, marks = ss.style, ss.marks
    lo, hi = MARK_SIZE_RANGE
    for j in idx:
        j = int(j)
        override = ss.point_styles.get(j) or {}
        size = float(override.get("size", st["markersize"]))
        if marks["size"] is not None and "size" not in override and math.isfinite(marks["size"][j]):
            size = st["markersize"] * (lo + (hi - lo) * float(marks["size"][j]))
        color = override.get("color") or (marks["color"][j] if marks["color"] is not None else None)
        _draw_markers(p, [ss.px[j]], [ss.py[j]], override.get("marker", st["marker"]), size,
                      color or st["marker_color"], override.get("marker_fill", fill), pattern)


def _draw_mark_keys(p, scene):
    """The key of Size by and Color by, once for the graph: a color bar at the top right, and the size range and
    Density note at the bottom right."""
    f = scene.frame
    notes = []
    color_key = False
    for ss in scene.series:
        marks = ss.marks
        if not marks:
            continue
        if marks["color_key"] and not color_key:
            lo, hi, col = marks["color_key"]
            _draw_height_key(p, scene, lo, hi, _col_title(col))
            color_key = True
        if marks["size_key"] and not any(n.startswith("Size") for n in notes):
            lo, hi, col = marks["size_key"]
            notes.append(f"Size: {_col_title(col)} ({lo:.4g} to {hi:.4g})")
        if marks["density"] and "Color: point density" not in notes:
            notes.append("Color: point density")
    for n, text in enumerate(reversed(notes)):
        TextItem(text, f.right() - 12, f.bottom() - 12 - n * 14, 10, "br").draw(p)


def _draw_error_bars(p, ss):
    st = ss.style
    if not st["err_show"]:
        return
    color = drawn_color(st["err_color"], st["color"])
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
            x = ss.px[j] + ss.offset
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
            edge_a = [QPointF(ss.px[j] + ss.offset, err_a[j]) for j in run]
            edge_b = [QPointF(ss.px[j] + ss.offset, err_b[j]) for j in run]
        p.drawPolygon(QPolygonF(edge_a + edge_b[::-1]))


def highlight_series(p, ss):
    """Selection mark for one series: a translucent accent halo along its data."""
    px, py = ss.px, ss.py
    halo = max(ss.style["linewidth"], 0.5) + 5
    p.setBrush(Qt.NoBrush)
    if ss.kind in COLUMN_KINDS:
        p.setPen(_pen(ACCENT, 2.0, alpha=0.9))
        for run in _runs(px, py):
            for j in run:
                rect = _column_rect(ss, j)
                if rect is not None:
                    p.drawRect(rect)
        return
    if ss.kind not in ("scatter", "drop_lines"):
        p.setPen(_pen(ACCENT, halo, alpha=0.35, cap=Qt.RoundCap))
        for run in _runs(px, py):
            if len(run) > 1:
                p.drawPolyline(_polyline(px, py, run))
    if ss.kind in SYMBOL_KINDS:
        p.setPen(_pen(ACCENT, 2.0, alpha=0.9))
        r = ss.style["markersize"] / 2 + 3
        for run in _runs(px, py):
            for j in run:
                p.drawEllipse(QPointF(px[j], py[j]), r, r)


def _draw_selection(p, scene, ss):
    p.save()
    # A panel graph clips each series to its own panel. The mark may reach a little over the frame.
    area = ss.frame if ss.frame is not None else scene.frame
    p.setClipRect(area.adjusted(-8, -8, 8, 8))
    highlight_series(p, ss)
    p.restore()


def _layer_options(scene, ax):
    layers = scene.eff["layers"]
    return layers[ax.layer] if ax.layer < len(layers) else {}


def _draw_grid(p, scene, names=("x", "y")):
    p.setBrush(Qt.NoBrush)
    for full in names:
        ax = scene.axes[full]
        layer, name, f = _layer_options(scene, ax), ax.base, ax.frame or scene.frame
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
    fr, tk = scene.eff["frame"], scene.eff["ticks"]
    p.setBrush(Qt.NoBrush)
    for ax in scene.axes.values():
        layer, name, side = _layer_options(scene, ax), ax.base, ax.side
        f = ax.frame or scene.frame
        right = f.right() + ax.offset
        if ax.show_line:
            p.setPen(_pen(ax.color or fr["color"], fr["line_width"], cap=Qt.SquareCap))
            if side == "bottom":
                p.drawLine(f.bottomLeft(), f.bottomRight())
            elif side == "top":
                p.drawLine(f.topLeft(), f.topRight())
            elif side == "left":
                p.drawLine(f.topLeft(), f.bottomLeft())
            else:
                p.drawLine(QPointF(right, f.top()), QPointF(right, f.bottom()))
        if ax.show_ticks:
            tick_color = axis_option(layer, name, "tick_color") or ax.color or fr["color"]
            tick_dir = axis_option(layer, name, "tick_dir") or "in"
            p.setPen(_pen(tick_color, tk["width_pt"]))
            lo_pos, hi_pos = min(ax.start, ax.end), max(ax.start, ax.end)
            inward = -1.0 if side in ("bottom", "right") else 1.0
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
                    if side == "bottom":
                        p.drawLine(QPointF(t, f.bottom() + d0), QPointF(t, f.bottom() + d1))
                    elif side == "top":
                        p.drawLine(QPointF(t, f.top() + d0), QPointF(t, f.top() + d1))
                    elif side == "left":
                        p.drawLine(QPointF(f.left() + d0, t), QPointF(f.left() + d1, t))
                    else:
                        p.drawLine(QPointF(right + d0, t), QPointF(right + d1, t))
        for item in ax.texts:
            item.draw(p)


def _draw_legend(p, lg):
    p.setBrush(_qcolor(lg.fill_color) if lg.fill_color else Qt.NoBrush)
    p.setPen(_pen(lg.line_color, lg.line_width, cap=Qt.SquareCap))
    p.drawRect(lg.rect)
    for ss, row in lg.rows:
        st = ss.style
        x0, cy = row.left(), row.center().y()
        if ss.kind in COLUMN_KINDS or ss.kind in FILL_KINDS:
            p.setPen(_border_pen(st, 0.5) if ss.kind in COLUMN_KINDS else _pen("#000000", 0.5))
            p.setBrush(_fill_brush(st["color"], st["opacity"], st.get("fill_pattern", "none")))
            p.drawRect(QRectF(x0, cy - row.height() * 0.3, LEGEND_SAMPLE, row.height() * 0.6))
        else:
            if ss.kind in ("line", "line+symbol", "line_series"):
                p.setPen(_pen(st["color"], st["linewidth"], st["dash"]))
                p.drawLine(QPointF(x0, cy), QPointF(x0 + LEGEND_SAMPLE, cy))
            if ss.kind in SYMBOL_KINDS:
                _draw_markers(p, [x0 + LEGEND_SAMPLE / 2], [cy], st["marker"], st["markersize"],
                              st["marker_color"], st.get("marker_fill", "solid"), st.get("marker_pattern", "none"))
        TextItem(ss.name, x0 + LEGEND_SAMPLE + 8, cy, lg.pt, "ml", family=lg.family, color=lg.text_color).draw(p)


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


def overlay_axes(scene, ov):
    """(x axis, y axis, layer frame) of an overlay in data units. It belongs to the layer of its input series
    (`input_series`) or to the layer it names (`layer`); without either, to the first layer."""
    layer = ov.get("layer")
    if layer is None and ov.get("input_series") is not None:
        source = scene.series_by_index(ov["input_series"])
        layer = source.layer if source is not None else 0
    layer = layer if isinstance(layer, int) else 0
    x_axis = scene.axes.get(axis_name("x", layer)) or scene.axes.get("x")
    y_axis = scene.axes.get(axis_name("y", layer)) or scene.axes.get("y")
    clip = next((l.frame for l in scene.layer_list if l.index == layer), scene.frame)
    return x_axis, y_axis, clip


def mark_positions(scene, ov):
    """The page x of each X mark of a marks overlay (None for a mark without a value), and the layer frame.
    None when the layer has no linear-style X axis to place them on."""
    x_axis, _, clip = overlay_axes(scene, ov)
    if x_axis is None or not hasattr(x_axis, "value") or not getattr(x_axis, "horizontal", True):
        return None
    out = []
    for v in ov["marks"]:
        px = None
        if v is not None and np.isfinite(v):
            px = float(x_axis.pos(np.asarray([v], dtype=float))[0])
            px = px if np.isfinite(px) else None
        out.append(px)
    return out, clip


def _draw_marks(p, scene, ov):
    placed = mark_positions(scene, ov)
    if placed is None:
        return
    xs, clip = placed
    color = ov.get("color", "#E53935")
    p.save()
    p.setClipRect(clip)
    shown = [x for x in xs if x is not None]
    if len(shown) == 2:
        fill = _qcolor(color, 0.08)
        p.fillRect(QRectF(min(shown), clip.top(), abs(shown[1] - shown[0]), clip.height()), fill)
    p.setPen(_pen(color, ov.get("width", 1.0), "dash"))
    for x in shown:
        p.drawLine(QPointF(x, clip.top()), QPointF(x, clip.bottom()))
    p.restore()


def _replacing(scene, overlays):
    """{series index: (lo, hi) page X span, or None for all of it} of the input series a "like_input" result
    stands in for. The series is not drawn there, so the result shows alone instead of over the original."""
    out = {}
    for ov in overlays:
        i = ov.get("input_series")
        source = scene.series_by_index(i) if ov.get("like_input") and i is not None else None
        if source is None or source.kind not in LIKE_INPUT_KINDS or ov.get("show_original"):
            continue
        out[i] = _like_span(scene, ov)
    return out


def _like_span(scene, ov):
    """The page X span (lo, hi) of the range a result covers, or None when it covers all the data."""
    if ov.get("range_x") is None:
        return None
    return tuple(sorted(float(v) for v in overlay_axes(scene, ov)[0].pos(np.asarray(ov["range_x"], float))))


def _without(ss, span):
    """The series with its points inside the page X span (all of them for None) left out."""
    if span is None:
        return None
    inside = (ss.px >= span[0]) & (ss.px <= span[1])
    if not inside.any():
        return ss
    px, py = ss.px.copy(), ss.py.copy()
    px[inside] = py[inside] = np.nan
    return replace(ss, px=px, py=py)


def _draw_like(p, source, px, py, clip, veil=None):
    """A result drawn in the style of its input series, so the reduced data reads as the graph would show it.
    `veil`, a page rect, fades the original under it for comparison."""
    p.save()
    p.setClipRect(clip)
    if veil is not None:
        p.fillRect(veil, _qcolor("#FFFFFF", LIKE_INPUT_VEIL))
    _draw_series(p, replace(source, px=px, py=py, err_a=None, err_b=None, masked=(), point_styles={}, marks=None,
                            bases=None, rows=None, cover=""))
    p.restore()


def _draw_overlays(p, scene, overlays):
    """Temporary curves on top of the series. Each is {"x", "y", "color", "width"} in data units, or
    {"series": index, "width"} to draw an existing series again, thicker and without a halo, or
    {"marks": [x or None, ...]} for vertical lines at X values, shaded between two. A curve with "points" also
    gets a dot at each point; with "like_input" it takes the style of its input series instead (see _draw_like)."""
    p.setBrush(Qt.NoBrush)
    for ov in overlays:
        clip = scene.frame
        if "marks" in ov:
            _draw_marks(p, scene, ov)
            continue
        if "series" in ov:
            ss = scene.series_by_index(ov["series"])
            if ss is None or ss.kind not in ("line", "line+symbol", "area"):
                continue
            px, py, color = ss.px, ss.py, ss.style["color"]
            dash = ss.style["dash"]
        else:
            x_axis, y_axis, clip = overlay_axes(scene, ov)
            x, y = np.asarray(ov["x"], dtype=float), np.asarray(ov["y"], dtype=float)
            n = min(len(x), len(y))
            px = np.clip(x_axis.pos(x[:n]), -1e6, 1e6)
            py = np.clip(y_axis.pos(y[:n]), -1e6, 1e6)
            source = scene.series_by_index(ov["input_series"]) if ov.get("like_input") and \
                ov.get("input_series") is not None else None
            if source is not None and source.kind in LIKE_INPUT_KINDS:
                veil = None
                if ov.get("show_original"):
                    span = _like_span(scene, ov)
                    veil = clip if span is None else \
                        QRectF(span[0], clip.top(), span[1] - span[0], clip.height()).intersected(clip)
                _draw_like(p, source, px, py, clip, veil)
                continue
            color, dash = ov.get("color", "#E53935"), "solid"
        p.save()
        p.setClipRect(clip)
        p.setPen(_pen(color, ov.get("width", 1.5), dash, cap=Qt.RoundCap))
        for run in _runs(px, py):
            if len(run) > 1:
                p.drawPolyline(_polyline(px, py, run))
        if ov.get("points"):
            p.setPen(Qt.NoPen)
            p.setBrush(_qcolor(color))
            r = OVERLAY_POINT_PT / 2
            for i in np.flatnonzero(np.isfinite(px) & np.isfinite(py)):
                p.drawEllipse(QPointF(px[i], py[i]), r, r)
            p.setBrush(Qt.NoBrush)
        p.restore()


def _draw_statistical(p, scene):
    data = scene.statistical
    if data.plot_kind is not None:
        # A module's draw can fail on data it did not expect. The graph keeps painting; the frame says so.
        p.save()
        try:
            data.plot_kind.draw(p, scene, data.geometry)
        except Exception:
            log.exception("plot kind %s failed to draw", data.plot_kind.kind)
            p.restore()
            TextItem("This plot cannot be drawn.", scene.frame.center().x(), scene.frame.center().y(), 12, "mc",
                     color="#617181").draw(p)
        else:
            p.restore()
        return
    x, y = scene.axes["x"], scene.axes["y"]
    if data.cumulative is not None:
        positions, percentages = data.cumulative
        xx, yy = x.pos(positions), scene.axes["right"].pos(percentages)
        color = data.shown("cumulative", "#BE5030")
        p.setBrush(Qt.NoBrush)
        p.setPen(_pen(color, 1.8))
        p.drawPolyline(_polyline(xx, yy, range(len(xx))))
        _draw_markers(p, xx, yy, "circle", 6, color)
    vector_color, label_color = data.shown("vectors", "#BE5030"), data.shown("vector_labels", "#87341D")
    for vx, vy, label in data.labels:
        origin, end = QPointF(x.pos(0), y.pos(0)), QPointF(x.pos(vx), y.pos(vy))
        p.setPen(_pen(vector_color, 1.5))
        p.drawLine(origin, end)
        _arrow_head(p, end, origin, 7, vector_color)
        TextItem(label, end.x() + (4 if vx >= 0 else -4), end.y(), 12,
                 "ml" if vx >= 0 else "mr", color=label_color).draw(p)
    if data.geometry:
        kind, args = data.geometry
        {"contour": _draw_contour, "surface": _draw_surface, "scatter-matrix": _draw_matrix}[kind](p, scene, *args)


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
        p.setPen(QPen(height_color(frac, scene.eff["color_scale"]), 1.5))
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
        p.fillRect(QRectF(x - 10, y + i * height / 30, 10, height / 30 + 0.2), 
                   height_color(1 - i / 29, scene.eff["color_scale"]))
    for value, pos in ((high, y), (low, y + height)):
        TextItem(f"{value:.4g}", x - 14, pos, 10, "mr").draw(p)
    TextItem(title, x, y - 7, 10, "br").draw(p)


def view_3d_numbers(view):
    """(turn, tilt) in degrees from a saved `view_3d` value. Turn wraps to 0..360. Anything that is not a finite
    number counts as 0, because a saved file can hold any text."""
    def number(key):
        try:
            value = float(view.get(key, 0.0)) if isinstance(view, dict) else 0.0
        except (TypeError, ValueError, OverflowError):
            return 0.0
        return value if math.isfinite(value) else 0.0
    return number("turn") % 360.0, number("tilt")


# Room in pt that a corner of the box keeps free for labels: left, top, right, bottom. A long axis title can still
# reach past the frame edge, as it does in the default view.
_LABEL_MARGIN = (36.0, 28.0, 36.0, 32.0)
# The elevation stops short of straight up or down, where the Z axis would shrink to a point.
MAX_ELEVATION = 89.0
BOX_COLOR = "#617181"
_FLAT_EDGE = math.tan(math.radians(20))
# Offsets (dx, dy, anchor) of a tick label and an axis title on each side of the box.
_TICK_AT = {"below": (0, 4, "tc"), "above": (0, -4, "bc"), "right": (5, 0, "ml"), "left": (-5, 0, "mr")}
_TITLE_AT = {"below": (0, 17, "tc"), "above": (0, -17, "bc"), "right": (18, 12, "tc"), "left": (-18, 12, "tc")}


@dataclass
class BoxLabel:
    axis: int
    frac: float
    title: bool
    point: tuple
    dx: float
    dy: float
    anchor: str


class Box3D:
    """The 3D axis box of a graph in the unit cube (u, v, w), drawn through a turntable camera.

    The fixed oblique picture of the 3D Surface (x = 0.08 W + 0.56 W u + 0.25 W v, up = 0.23 H - 0.11 H u +
    0.23 H v + 0.43 H w) is an orthographic projection of a box with edges (A, B, C) seen from azimuth th and
    elevation ph:
        screen x = A u cos th + B v sin th
        screen up = (-A u sin th + B v cos th) sin ph + C w cos ph
        depth (larger is farther) = (-A u sin th + B v cos th) cos ph - C w sin ph
    Matching the five coefficients gives tan th0 = 0.11 H / (0.56 W sin ph0), sin^2 ph0 = (0.11 H 0.23 H) /
    (0.56 W 0.25 W), A = 0.56 W / cos th0, B = 0.25 W / sin th0 and C = 0.43 H / cos ph0. The saved view turns
    the camera by `turn` and tilts it by `tilt` degrees around the middle of the box, whose place on the page
    stays the same. A turned box shrinks about that middle by the ratio of the room it has to the room of the
    default view (corners and label places), and never past the frame."""

    def __init__(self, frame, view=None):
        self.frame = QRectF(frame)
        w, h = self.frame.width(), self.frame.height()
        a, b, c, d, e = 0.56 * w, 0.25 * w, 0.11 * h, 0.23 * h, 0.43 * h
        # The frame must be flatter than about 2.3 : 1 (height : width) for the picture to be exact; taller frames
        # keep the nearest elevation.
        sin_phi0 = min(math.sqrt(c * d / (a * b)), 0.999)
        self.phi0 = math.asin(sin_phi0)
        self.theta0 = math.atan2(c, a * sin_phi0)
        self._a, self._b = a / math.cos(self.theta0), b / math.sin(self.theta0)
        self._c = e / math.cos(self.phi0)
        self.cx = self.frame.left() + 0.485 * w
        self.cy = self.frame.bottom() - 0.505 * h
        self.turn, self.tilt = view_3d_numbers(view)
        self.is_default = self.turn == 0.0 and self.tilt == 0.0
        self.theta = self.theta0 + math.radians(self.turn)
        limit = math.radians(MAX_ELEVATION)
        self.phi = min(max(self.phi0 + math.radians(self.tilt), -limit), limit)
        self._st, self._ct = math.sin(self.theta), math.cos(self.theta)
        self._sp, self._cp = math.sin(self.phi), math.cos(self.phi)
        self._plan()
        self._corner_limit, self._fit_value = self._fit()
        if self.is_default:
            self.scale = 1.0
        else:
            # Relative to the default view, so the box size changes smoothly around it.
            reference = Box3D(frame)._fit_value
            self.scale = min(1.0, self._corner_limit, self._fit_value / reference if reference > 0 else 1.0)

    def _raw(self, u, v, w):
        """(screen x, screen up, depth) of a point from the middle of the box, before the scale."""
        du, dv, dw = u - 0.5, v - 0.5, w - 0.5
        ground = -self._a * du * self._st + self._b * dv * self._ct
        return (self._a * du * self._ct + self._b * dv * self._st,
                ground * self._sp + self._c * dw * self._cp,
                ground * self._cp - self._c * dw * self._sp)

    def project(self, u, v, w):
        """(x, y) in page pt of unit-cube coordinates (numbers or arrays)."""
        if self.is_default:
            f = self.frame
            return (f.left() + f.width() * (0.08 + 0.56 * u + 0.25 * v),
                    f.bottom() - f.height() * (0.23 - 0.11 * u + 0.23 * v + 0.43 * w))
        x, up, _ = self._raw(u, v, w)
        return self.cx + self.scale * x, self.cy - self.scale * up

    def depth(self, u, v, w):
        """Distance from the camera in pt: larger is farther."""
        return self._raw(u, v, w)[2]

    # Where the axes stand

    def _plan(self):
        """Pick the box edges and label places. The X, Y and Z axes all start at the floor corner that is leftmost
        on the page. Its vertical edge and one of its floor edges are on the outline of the box; the other floor
        edge runs behind the data, so the labels of that axis go to its parallel floor edge on the outline instead.
        Labels go to the outer side of their edge, and the Z labels to the left."""
        if self.is_default:
            # The default view is a fixed picture that does not depend on the frame ratio.
            self.corner = (0, 0)
        else:
            # Rounding keeps a tie between two corners on one upright edge from flipping on float noise; the nearer
            # corner then wins.
            self.corner = min(((0, 0), (1, 0), (0, 1), (1, 1)),
                              key=lambda c: (round(self._raw(c[0], c[1], 0)[0], 6), self._raw(c[0], c[1], 0)[2]))
        ku, kv = self.corner
        self.x_edge = ((0, kv, 0), (1, kv, 0))
        self.y_edge = ((ku, 0, 0), (ku, 1, 0))
        self.z_edge = ((ku, kv, 0), (ku, kv, 1))
        labels = []
        corner_ticks = []
        for axis, edge in ((0, self.x_edge), (1, self.y_edge)):
            edge = self._label_edge(axis, edge)
            fixed = edge[0][1 - axis]
            normal = (0, 1 if fixed else -1) if axis == 0 else (1 if fixed else -1, 0)
            # The default view keeps its label sides at every frame ratio, as the picture itself does.
            side = ("below" if axis == 0 else "right") if self.is_default else self._side(edge, normal)
            for frac in (0, 0.5, 1):
                point = self._along(edge, frac)
                label = BoxLabel(axis, frac, False, point, *_TICK_AT[side])
                labels.append(label)
                if point[:2] == self.corner:
                    corner_ticks.append((side, label))
            labels.append(BoxLabel(axis, 0.5, True, self._along(edge, 0.5), *_TITLE_AT[side]))
        self._split_shared_corner([l for l in labels if not l.title])
        z_low = BoxLabel(2, 0, False, (ku, kv, 0), -5, 0, "mr")
        self._clear_corner(corner_ticks, z_low)
        labels.append(z_low)
        for frac in (0.5, 1):
            labels.append(BoxLabel(2, frac, False, (ku, kv, frac), -5, 0, "mr"))
        labels.append(BoxLabel(2, 1, True, (ku, kv, 1), -5, -14, "bl"))
        self.labels = labels

    def _label_edge(self, axis, edge):
        """The floor edge that carries the labels of an axis: of the axis edge and its parallel floor edge, the one
        lower on the page. That one is on the outline of the box, from above and from below."""
        if self.is_default:
            return ((0, 0, 0), (1, 0, 0)) if axis == 0 else ((1, 0, 0), (1, 1, 0))
        other = tuple(tuple(1 - c if i == 1 - axis else c for i, c in enumerate(end)) for end in edge)

        def up(e):
            return self._raw(*self._along(e, 0.5))[1]
        return other if up(other) < up(edge) - 1e-9 else edge

    def _split_shared_corner(self, ticks):
        """The X and Y label edges meet at one floor corner, where an end tick of each would read as one number.
        Each of the two moves a few pt along its own edge, away from that corner, and is anchored at its end that
        faces the corner so that the text grows away from the other one."""
        x_ends = {l.point for l in ticks if l.axis == 0 and l.frac in (0, 1)}
        shared = [l for l in ticks if l.axis == 1 and l.frac in (0, 1) and l.point in x_ends]
        if not shared:
            return
        corner = shared[0].point
        for label in ticks:
            if label.point != corner or label.frac not in (0, 1):
                continue
            end = list(corner)
            end[label.axis] = 1 - end[label.axis]
            (x0, y0, _), (x1, y1, _) = self._raw(*corner), self._raw(*end)
            length = math.hypot(x1 - x0, y1 - y0)
            if length > 1e-9:
                ex, ey = (x1 - x0) / length, -(y1 - y0) / length
                label.dx += 6 * ex
                label.dy += 6 * ey
                vertical, horizontal = label.anchor
                if horizontal == "c":
                    horizontal = "l" if ex >= 0 else "r"
                if vertical == "m":
                    vertical = "t" if ey >= 0 else "b"
                label.anchor = vertical + horizontal

    @staticmethod
    def _clear_corner(corner_ticks, z_low):
        """Three tick labels share the axis corner: the low Z label and one end of each floor axis. A floor tick
        on the left side of its edge would sit on the Z label, so the Z label moves up the Z axis; a tick below
        or above its edge moves off the corner along the page, away from the Z labels."""
        for side, label in corner_ticks:
            if side == "left":
                z_low.dy = -14
            elif side in ("below", "above"):
                label.dx, label.anchor = 2, label.anchor[0] + "l"

    @staticmethod
    def _along(edge, frac):
        (u0, v0, w0), (u1, v1, w1) = edge
        return u0 + (u1 - u0) * frac, v0 + (v1 - v0) * frac, w0 + (w1 - w0) * frac

    def _side(self, edge, normal):
        """Where the labels of a floor edge go on the page: below, above, right or left of it. An edge that runs
        flat across the page takes its labels above or below, any other edge to the side."""
        s, e = self._raw(*edge[0])[:2], self._raw(*edge[1])[:2]
        middle = self._raw(0.5, 0.5, 0)[:2]
        out = self._raw(0.5 + normal[0], 0.5 + normal[1], 0)[:2]
        down, across = -(out[1] - middle[1]), out[0] - middle[0]
        if abs(e[1] - s[1]) < _FLAT_EDGE * abs(e[0] - s[0]):
            return "below" if down >= 0 else "above"
        return "right" if across >= 0 else "left"

    def _fit(self):
        """(corner limit, label fit): the largest scales at which the eight corners stay inside the frame, and at
        which they stay inside it with room for the labels. Neither is cut at 1. The label room is the same around
        every corner, whichever side the labels are on, so the fit changes smoothly while the view turns."""
        f = self.frame

        def room(value, plus, minus):
            plus, minus = max(plus, 1e-6), max(minus, 1e-6)
            return plus / value if value > 1e-12 else minus / -value if value < -1e-12 else math.inf
        limit = fit = math.inf
        left, top, right, bottom = _LABEL_MARGIN
        for u in (0, 1):
            for v in (0, 1):
                for w in (0, 1):
                    x, up, _ = self._raw(u, v, w)
                    limit = min(limit, room(x, f.right() - self.cx, self.cx - f.left()),
                                room(up, self.cy - f.top(), f.bottom() - self.cy))
                    fit = min(fit, room(x, f.right() - right - self.cx, self.cx - f.left() - left),
                              room(up, self.cy - f.top() - top, f.bottom() - bottom - self.cy))
        return limit, fit


def tilt_limits(frame):
    """(lowest, highest) tilt in degrees that still changes the view: the elevation of the default view plus the
    tilt stays within the elevations the camera can reach."""
    phi0 = math.degrees(Box3D(frame).phi0)
    return -MAX_ELEVATION - phi0, MAX_ELEVATION - phi0


def surface_projection(frame, view=None):
    """project(u, v, w) -> (x, y) in page pt for unit-cube coordinates, the view of the 3D Surface and the 3D kinds.
    `view` is Graph.settings["view_3d"]; without it the view is the default one."""
    return Box3D(frame, view).project


def scene_box(scene):
    return Box3D(scene.frame, getattr(scene, "view_3d", None))


FLOOR_GRID_COLOR = "#B4C0CC"


def draw_box_back(p, box, grid=True):
    """The floor grid at the tick places and the three axis lines, drawn before the data so that they never
    cover it."""
    if grid:
        p.setPen(_pen(FLOOR_GRID_COLOR, 0.75))
        for frac in (0, 0.5, 1):
            p.drawLine(QPointF(*box.project(frac, 0, 0)), QPointF(*box.project(frac, 1, 0)))
            p.drawLine(QPointF(*box.project(0, frac, 0)), QPointF(*box.project(1, frac, 0)))
    p.setPen(_pen(BOX_COLOR, 0.75))
    for start, end in (box.x_edge, box.y_edge, box.z_edge):
        p.drawLine(QPointF(*box.project(*start)), QPointF(*box.project(*end)))


def draw_box_front(p, box, ranges, titles, z_title=None):
    """The tick labels and axis titles, drawn after the data. `ranges` are the (low, high) of X, Y and Z, `titles`
    those of X and Y. Without `z_title` the Z axis has no labels (the 3D Surface shows Z by color)."""
    items = []
    for label in box.labels:
        if label.axis == 2 and z_title is None:
            continue
        lo, hi = ranges[label.axis]
        px, py = box.project(*label.point)
        if label.title:
            items.append((True, TextItem(titles[label.axis] if label.axis < 2 else z_title, px + label.dx,
                                         py + label.dy, 12, label.anchor)))
        else:
            items.append((False, TextItem(f"{lo + (hi - lo) * label.frac:.4g}", px + label.dx, py + label.dy, 10,
                                          label.anchor)))
    for item in box_label_items(items):
        item.draw(p)


def box_label_items(items):
    """The labels to draw from (is title, TextItem) pairs. Near a side view the X and Y floor edges lie on one line
    and their tick labels collide, so a tick label that overlaps one already kept is dropped; titles come first and
    are always kept."""
    kept = [item for title, item in items if title]
    taken = [item.rect() for item in kept]
    for title, item in items:
        if title:
            continue
        r = item.rect()
        if not any(r.intersects(t) for t in taken):
            kept.append(item)
            taken.append(r)
    return kept


def _draw_surface(p, scene, xy, z, triangles, title):
    u, v = ((xy - xy.min(axis=0)) / np.ptp(xy, axis=0)).T
    w = (z - z.min()) / (np.ptp(z) or 1)

    box = scene_box(scene)
    sx, sy = box.project(u, v, w)
    draw_box_back(p, box, scene.floor_grid)
    # Far faces paint first.
    depth = box.depth(u, v, w)
    for tri in triangles[np.argsort(-np.mean(depth[triangles], axis=1))]:
        p.setBrush(height_color(w[tri].mean(), scene.eff["color_scale"]))
        p.drawPolygon(QPolygonF([QPointF(sx[i], sy[i]) for i in tri]))
    draw_box_front(p, box, list(zip(xy.min(axis=0), xy.max(axis=0))), scene.statistical.titles)
    _draw_height_key(p, scene, z.min(), z.max(), title)


def _draw_matrix(p, scene, columns):
    f = scene.frame
    n = len(columns)
    width, height = f.width() / n, f.height() / n
    pt = min(13, height / 5)
    ranges = [sc.auto_range(*(sc.data_extent([c.values]) or (None, None))) for c in columns]
    color = scene.statistical.shown("data", "#26738B")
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
                        p.fillRect(QRectF(area.left() + i * bar, area.bottom() - h, bar, h), QColor(color))
                TextItem(cx.name, area.center().x(), area.top(), pt, "tc").draw(p)
            else:
                size = min(len(cx.values), len(cy.values))
                xx, yy = cx.values[:size], cy.values[:size]
                valid = np.isfinite(xx) & np.isfinite(yy)
                px = area.left() + sc.to_unit(xx[valid], *ranges[col]) * area.width()
                py = area.bottom() - sc.to_unit(yy[valid], *ranges[row]) * area.height()
                _draw_markers(p, px, py, "circle", min(3.5, pt / 2), color)
            p.restore()


# Public names of the drawing helpers, for the modules of xyplane.plot.kinds.
draw_markers = _draw_markers
draw_contour = _draw_contour
draw_height_key = _draw_height_key
draw_arrow_head = _arrow_head
make_pen = _pen
make_brush = _fill_brush


def draw_scene(scene, p, rect, overlays=(), transparent=False, selected=None):
    """Paint the scene on `p`, scaled to fit `rect` and centered in it. `rect` is in device units.
    `overlays` are temporary curves for the screen; export never passes them. `transparent` leaves the page
    background unpainted. `selected` is the index of the series that gets the selection mark, also only on the
    screen."""
    s, origin = scene.fit(QRectF(rect))
    p.save()
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
    p.translate(origin)
    p.scale(s, s)
    if not transparent:
        p.fillRect(scene.page_rect, _qcolor(scene.eff["page"]["background"]))
    behind_first = scene.layout is not None and scene.layout["kind"] == "waterfall"
    for layer in scene.layer_list:
        p.save()
        p.setClipRect(layer.frame)
        _draw_grid(p, scene, layer.grid)
        replaced = _replacing(scene, overlays)
        members = [ss for ss in scene.series if ss.layer == layer.index]
        # A Waterfall paints the farthest curve first, so each nearer curve hides what lies behind it.
        for ss in (reversed(members) if behind_first else members):
            marked = selected is not None and ss.index == selected
            # The halo lies behind the curve, so the curve shows its own color. Columns get an outline on top.
            if marked and ss.kind not in COLUMN_KINDS:
                _draw_selection(p, scene, ss)
            shown = _without(ss, replaced[ss.index]) if ss.index in replaced else ss
            if shown is not None:
                _draw_series(p, shown)
            if marked and ss.kind in COLUMN_KINDS:
                _draw_selection(p, scene, ss)
        p.restore()
    p.save()
    p.setClipRect(scene.frame)
    _draw_mark_keys(p, scene)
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
