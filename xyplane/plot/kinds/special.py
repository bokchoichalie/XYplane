"""Special coordinate graphs: Polar, Polar Contour, Smith Chart, Ternary, Ternary Contour and Vector.

Polar, Smith and Ternary kinds hide the four axes (`axes="none"`) and draw their own frame in unit coordinates:
a disc of radius 1 for the circular kinds and a triangle of side 1 for the ternary kinds. Vector keeps the
Cartesian axes and draws arrows in data units.
"""

import math
from types import SimpleNamespace

import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QPainterPath, QPolygonF
from scipy.spatial import Delaunay, QhullError

from xyplane.plot import kinds
from xyplane.plot import scale as sc
from xyplane.plot import settings as st
from xyplane.plot.render import (
    TextItem, draw_arrow_head, draw_contour, draw_markers, make_pen, text_size,
)
from xyplane.plot.statistical import PlotData

SQRT3_2 = math.sqrt(3.0) / 2.0
LABEL_GAP = 6.0
LINE_WIDTH = 0.5
MARKER_SIZE = 9.0
ARROW_HEAD = 8.0
# The key of the contour kinds sits at the right edge of the frame, so the chart leaves this strip free.
KEY_STRIP = 80.0
GRID_COLOR = st.AXIS_DEFAULTS["grid_major_color"]
GRID_WIDTH = st.AXIS_DEFAULTS["grid_major_width"]
STYLE_ITEMS = (("line", "Line"), ("symbol", "Symbol"), ("line_symbol", "Line + symbol"))
UNIT_ITEMS = (("degrees", "Degrees"), ("radians", "Radians"))
ZERO_ITEMS = ((0.0, "Right"), (90.0, "Top"), (180.0, "Left"), (270.0, "Bottom"))
SMITH_R = (0.2, 0.5, 1.0, 2.0, 5.0)
SMITH_X = (0.2, 0.5, 1.0, 2.0, 5.0)

POLAR_OPTIONS = {"angle_unit": "degrees", "direction": "ccw", "zero": 0.0, "r_auto": True, "r_min": 0.0,
                 "r_max": 1.0, "style": "line"}
POLAR_CONTOUR_OPTIONS = {k: v for k, v in POLAR_OPTIONS.items() if k != "style"}
SMITH_OPTIONS = {"input": "impedance", "style": "line"}
TERNARY_OPTIONS = {"total": 100.0, "grid_step": 0.2}
VECTOR_OPTIONS = {"angle_unit": "degrees", "length_scale": 1.0}

# The rows give the Properties controls and the range that a saved value is cut to.
POLAR_CONTOUR_ROWS = (
    ("segment", "angle_unit", "Angle unit", UNIT_ITEMS),
    ("segment", "direction", "Direction", (("ccw", "Counterclockwise"), ("cw", "Clockwise"))),
    ("combo", "zero", "Zero at", ZERO_ITEMS),
    ("check", "r_auto", "Radius range", "Auto"),
    ("num", "r_min", "Radius min", -1e9, 1e9, 1.0, 4),
    ("num", "r_max", "Radius max", -1e9, 1e9, 1.0, 4),
    ("note", None, "", "Angle labels are always shown in degrees. The radius range applies when Auto is off."),
)
POLAR_ROWS = (("combo", "style", "Style", STYLE_ITEMS),) + POLAR_CONTOUR_ROWS
SMITH_ROWS = (
    ("combo", "input", "Input", (("impedance", "Normalized impedance (R, X)"),
                                 ("gamma", "Reflection coefficient (real, imaginary)"))),
    ("combo", "style", "Style", STYLE_ITEMS),
)
TERNARY_ROWS = (
    ("segment", "total", "Sum", ((100, "100"), (1, "1"))),
    ("combo", "grid_step", "Grid step", ((0.1, "10 %"), (0.2, "20 %"), (0.25, "25 %"))),
    ("note", None, "", "Each row is scaled to a sum of 1. Rows with a negative value are not drawn."),
)
VECTOR_ROWS = (
    ("segment", "angle_unit", "Angle unit", UNIT_ITEMS),
    ("num", "length_scale", "Length scale", 0.0001, 1e6, 0.1, 4),
    ("note", None, "", "Columns in order: X, Y, angle, length. Three columns are X, angle and length (Y = 0). "
                       "Two columns are angle and length (X = row number, Y = 0). Arrows point at the angle in data units."),
)


# Coordinates

def polar_to_xy(theta, r, r_min, r_max, zero=0.0, direction=1, unit="degrees"):
    """Unit-disc coordinates (x right, y up) of angle `theta` and radius `r`. The radius `r_min` is the center and
    `r_max` is the rim. `zero` is the screen angle of theta = 0 in degrees, counterclockwise from the right, and
    `direction` is +1 for counterclockwise and -1 for clockwise."""
    theta = np.asarray(theta, dtype=float)
    if unit == "radians":
        theta = np.degrees(theta)
    phi = np.radians(zero + direction * theta)
    u = np.maximum((np.asarray(r, dtype=float) - r_min) / (r_max - r_min), 0.0)
    return u * np.cos(phi), u * np.sin(phi)


def normalize_ternary(a, b, c):
    """Fractions of the three components, summing to 1. A row with a negative or nonfinite component or a sum
    that is not positive has no place in the triangle and becomes NaN."""
    parts = np.column_stack([np.asarray(v, dtype=float) for v in (a, b, c)])
    total = parts.sum(axis=1)
    bad = ~np.isfinite(total) | (total <= 0) | (parts < 0).any(axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        fractions = parts / total[:, None]
    fractions[bad] = np.nan
    return fractions[:, 0], fractions[:, 1], fractions[:, 2]


def ternary_xy(a, b, c):
    """Triangle coordinates of component fractions. Component A is the top vertex (0.5, sqrt(3)/2), B the bottom
    left (0, 0) and C the bottom right (1, 0)."""
    fa, fb, fc = normalize_ternary(a, b, c)
    return fc + 0.5 * fa, SQRT3_2 * fa


def impedance_to_gamma(resistance, reactance):
    """Reflection coefficient of the normalized impedance z = R + jX."""
    with np.errstate(divide="ignore", invalid="ignore"):
        z = np.asarray(resistance, dtype=float) + 1j * np.asarray(reactance, dtype=float)
        return (z - 1.0) / (z + 1.0)


def smith_r_circle(r):
    """Center (x, y) and radius of the constant-resistance circle in the reflection plane."""
    return (r / (1.0 + r), 0.0), 1.0 / (1.0 + r)


def smith_x_circle(x):
    """Center (x, y) and radius of the constant-reactance circle. Only the part inside the unit disc is drawn."""
    return (1.0, 1.0 / x), abs(1.0 / x)


def vector_tips(x, y, angle, length, angle_unit="degrees", scale=1.0):
    """End points of arrows that start at (x, y). The angle counts counterclockwise from +X in data units."""
    theta = np.asarray(angle, dtype=float)
    theta = np.radians(theta) if angle_unit == "degrees" else theta
    reach = np.asarray(length, dtype=float) * scale
    return np.asarray(x, dtype=float) + reach * np.cos(theta), np.asarray(y, dtype=float) + reach * np.sin(theta)


# Shared helpers

_title = kinds.column_title


def _numeric(columns, roles=("X", "Y")):
    return [c for c in columns if c.is_numeric and c.role in roles]


def _by_roles(columns, roles):
    """The first numeric column of each role, or [] when one role has none."""
    picked = [next((c for c in columns if c.is_numeric and c.role == role), None) for role in roles]
    return picked if all(c is not None for c in picked) else []


def _paired(columns):
    n = min(len(c.values) for c in columns)
    return np.column_stack([c.values[:n] for c in columns])


def _text(scene):
    t = scene.eff["text"]
    return t["family"], t["tick_pt"], t["title_pt"], t["color"]


def _anchor(dx, dy):
    """Text anchor that puts the text outside the rim in direction (dx, dy), with y up."""
    vertical = "b" if dy > 0.3 else "t" if dy < -0.3 else "m"
    horizontal = "l" if dx > 0.3 else "r" if dx < -0.3 else "c"
    return vertical + horizontal


def _runs(px, py):
    ok = np.isfinite(px) & np.isfinite(py)
    run = []
    for j, good in enumerate(ok):
        if good:
            run.append(j)
        elif run:
            yield run
            run = []
    if run:
        yield run


def _curve_color(data, index, style, column):
    return data.color(column.id, column.name,
                      st.FIRST_LINE_COLOR if index == 0 and style == "line" else st.PALETTE[index % len(st.PALETTE)])


def _draw_curve(p, px, py, index, style, color):
    px, py = np.clip(px, -1e5, 1e5), np.clip(py, -1e5, 1e5)
    if style in ("line", "line_symbol"):
        p.setPen(make_pen(color, LINE_WIDTH, cap=Qt.RoundCap))
        p.setBrush(Qt.NoBrush)
        for run in _runs(px, py):
            if len(run) > 1:
                p.drawPolyline(QPolygonF([QPointF(px[j], py[j]) for j in run]))
    if style in ("symbol", "line_symbol"):
        draw_markers(p, px, py, st.MARKER_ORDER[index % len(st.MARKER_ORDER)], MARKER_SIZE, color)


def _frame_pen(scene):
    frame = scene.eff["frame"]
    return make_pen(frame["color"], frame["line_width"])


class _Linear:
    """A stand-in for an axis: maps unit coordinates to page pt, so the contour helper can draw in a chart."""

    def __init__(self, origin, k):
        self.origin, self.k = origin, k

    def pos(self, values):
        return self.origin + self.k * np.asarray(values, dtype=float)


def _unit_scene(scene, ox, oy, k):
    return SimpleNamespace(frame=scene.frame, axes={"x": _Linear(ox, k), "y": _Linear(oy, -k)},
                           eff=scene.eff)


def _triangulate(uv, z):
    """Points with equal positions merge, and their values average. Raises ValueError for fewer than three
    noncollinear points."""
    message = "Needs at least three noncollinear points."
    keep = np.isfinite(uv).all(axis=1) & np.isfinite(z)
    uv, z = uv[keep], z[keep]
    unique, inverse, counts = np.unique(np.round(uv, 9), axis=0, return_inverse=True, return_counts=True)
    if len(unique) < 3:
        raise ValueError(message)
    heights = np.bincount(inverse.ravel(), weights=z) / counts
    try:
        triangles = Delaunay(unique).simplices
    except QhullError:
        raise ValueError(message) from None
    return unique, heights, triangles


def _disc_path(cx, cy, radius):
    path = QPainterPath()
    path.addEllipse(QPointF(cx, cy), radius, radius)
    return path


def _with_key(scene, path):
    """The clip path plus the strip where the contour helper draws its color key."""
    f = scene.frame
    strip = QPainterPath()
    strip.addRect(f.right() - KEY_STRIP, f.top(), KEY_STRIP, f.height())
    return path.united(strip)


# Disc layout shared by Polar, Polar Contour and Smith Chart

def _disc(scene, reserve=0.0):
    """Center and radius in page pt. Room is left around the disc for the 18 pt angle labels."""
    f = scene.frame
    family, tick, _, _ = _text(scene)
    label_w = max(text_size(s, tick, family)[0] for s in ("360°", "-0.5")) + LABEL_GAP
    label_h = text_size("0", tick, family)[1] + LABEL_GAP
    width = f.width() - reserve
    radius = max(min(width / 2 - label_w, f.height() / 2 - label_h), 10.0)
    return f.left() + width / 2, f.center().y(), radius


def _shape_hit(inside):
    """The hit test of a chart that fills only part of the frame. The page shows through the rest of the frame, so a
    click there must not select the frame."""
    def hit(scene, pt, geometry):
        if inside(scene, pt):
            return ("frame",)
        return ("page",) if scene.frame.contains(pt) else None
    return hit


def _disc_hit(reserve):
    def inside(scene, pt):
        cx, cy, radius = _disc(scene, reserve)
        return math.hypot(pt.x() - cx, pt.y() - cy) <= radius
    return _shape_hit(inside)


def _label(scene, text, x, y, anchor, pt=None):
    family, tick, _, color = _text(scene)
    return TextItem(text, x, y, tick if pt is None else pt, anchor, family=family, color=color)


# Polar and Polar Contour

def _radius_range(options, r):
    r = r[np.isfinite(r)]
    manual = (not options["r_auto"]) and options["r_max"] > options["r_min"]
    if manual:
        return options["r_min"], options["r_max"]
    low, high = min(0.0, float(r.min())), float(r.max())
    if high <= low:
        high = low + 1.0
    return sc.auto_range(low, high, pad_lo=False)


def _polar_inputs(columns):
    # An X column is the angle. Without one, the first of several Y columns is the angle. A single Y column is the
    # radius, and its rows are spread evenly around the circle.
    usable = _numeric(columns)
    x = next((c for c in usable if c.role == "X"), None)
    ys = [c for c in usable if c.role == "Y"]
    if x is not None:
        return [x] + ys if ys else []
    return ys


def _polar_prepare(spec, columns):
    o = kinds.read_options(spec, POLAR_OPTIONS, POLAR_ROWS)
    if len(columns) == 1:
        radii = [columns[0]]
        n = len(columns[0].values)
        theta = np.arange(n) * ((2 * math.pi if o["angle_unit"] == "radians" else 360.0) / max(n, 1))
        angle_name = "Row number"
    else:
        theta_col, radii = columns[0], columns[1:]
        n = min(len(theta_col.values), *(len(c.values) for c in radii))
        theta = theta_col.values[:n]
        angle_name = _title(theta_col)
    r_all = np.concatenate([c.values[:n] for c in radii])
    if not np.isfinite(r_all).any() or not np.isfinite(theta[:n]).any():
        raise ValueError("No finite angle and radius values to plot.")
    lo, hi = _radius_range(o, r_all)
    direction = 1 if o["direction"] == "ccw" else -1
    series = []
    for c in radii:
        x, y = polar_to_xy(theta[:n], c.values[:n], lo, hi, o["zero"], direction, o["angle_unit"])
        series.append((c.name, x, y))
    data = PlotData(titles=(angle_name, _title(radii[0])), picked=spec.get("colors"))
    data.extents = ((0.0, 1.0), (0.0, 1.0))
    data.geometry = SimpleNamespace(series=series, lo=lo, hi=hi, zero=o["zero"], direction=direction,
                                    style=o["style"],
                                    colors=[_curve_color(data, i, o["style"], c) for i, c in enumerate(radii)])
    return data


def _draw_polar_frame(p, scene, cx, cy, radius, g):
    """Grid, rim, angle labels and radius labels of a polar chart."""
    p.setBrush(Qt.NoBrush)
    p.setPen(make_pen(GRID_COLOR, GRID_WIDTH))
    ticks = sc.make_ticks(g.lo, g.hi, minor=0)
    labels = sc.format_ticks(ticks)
    for t in ticks.major:
        u = (t - g.lo) / (g.hi - g.lo)
        if 0 < u < 1:
            p.drawEllipse(QPointF(cx, cy), radius * u, radius * u)
    for deg in range(0, 360, 30):
        phi = math.radians(g.zero + g.direction * deg)
        p.drawLine(QPointF(cx, cy), QPointF(cx + radius * math.cos(phi), cy - radius * math.sin(phi)))
    phi = math.radians(g.zero + g.direction * 15)
    for t, text in zip(ticks.major, labels):
        u = (t - g.lo) / (g.hi - g.lo)
        if 0 < u <= 1:
            _label(scene, text, cx + radius * u * math.cos(phi) + 2, cy - radius * u * math.sin(phi) - 2,
                   "bl").draw(p)


def _draw_rim(p, scene, cx, cy, radius):
    p.setBrush(Qt.NoBrush)
    p.setPen(_frame_pen(scene))
    p.drawEllipse(QPointF(cx, cy), radius, radius)


def _draw_angle_labels(p, scene, cx, cy, radius, g):
    for deg in range(0, 360, 30):
        phi = math.radians(g.zero + g.direction * deg)
        dx, dy = math.cos(phi), math.sin(phi)
        _label(scene, f"{deg}°", cx + (radius + LABEL_GAP) * dx, cy - (radius + LABEL_GAP) * dy,
               _anchor(dx, dy)).draw(p)


def _draw_polar(p, scene, g):
    cx, cy, radius = _disc(scene)
    _draw_polar_frame(p, scene, cx, cy, radius, g)
    p.save()
    p.setClipPath(_disc_path(cx, cy, radius), Qt.IntersectClip)
    for i, (_, x, y) in enumerate(g.series):
        _draw_curve(p, cx + radius * x, cy - radius * y, i, g.style, g.colors[i])
    p.restore()
    _draw_rim(p, scene, cx, cy, radius)
    _draw_angle_labels(p, scene, cx, cy, radius, g)
    if not scene.eff["legend"]["show"]:
        return
    f = scene.frame
    _, tick, _, _ = _text(scene)
    for i, ((name, _, _), color) in enumerate(zip(g.series, g.colors)):
        y = f.top() + 4 + i * tick * 1.4 + tick * 0.7
        p.setPen(make_pen(color, LINE_WIDTH))
        p.drawLine(QPointF(f.left() + 6, y), QPointF(f.left() + 30, y))
        _label(scene, name, f.left() + 36, y, "ml").draw(p)


def _polar_contour_prepare(spec, columns):
    o = kinds.read_options(spec, POLAR_CONTOUR_OPTIONS, POLAR_CONTOUR_ROWS)
    theta_col, r_col, z_col = columns
    values = _paired(columns)
    values = values[np.isfinite(values).all(axis=1)]
    if len(values) < 3:
        raise ValueError("Needs at least three finite angle, radius and Z rows.")
    lo, hi = _radius_range(o, values[:, 1])
    direction = 1 if o["direction"] == "ccw" else -1
    x, y = polar_to_xy(values[:, 0], values[:, 1], lo, hi, o["zero"], direction, o["angle_unit"])
    xy, z, triangles = _triangulate(np.column_stack((x, y)), values[:, 2])
    data = PlotData(titles=(_title(theta_col), _title(r_col)))
    data.extents = ((0.0, 1.0), (0.0, 1.0))
    data.geometry = SimpleNamespace(xy=xy, z=z, triangles=triangles, title=_title(z_col), lo=lo, hi=hi,
                                    zero=o["zero"], direction=direction)
    return data


def _draw_polar_contour(p, scene, g):
    cx, cy, radius = _disc(scene, KEY_STRIP)
    _draw_polar_frame(p, scene, cx, cy, radius, g)
    p.save()
    p.setClipPath(_with_key(scene, _disc_path(cx, cy, radius)), Qt.IntersectClip)
    draw_contour(p, _unit_scene(scene, cx, cy, radius), g.xy, g.z, g.triangles, g.title)
    p.restore()
    _draw_rim(p, scene, cx, cy, radius)
    _draw_angle_labels(p, scene, cx, cy, radius, g)


# Smith Chart

def _smith_inputs(columns):
    ys = [c for c in _numeric(columns) if c.role == "Y"]
    return ys[:2] if len(ys) >= 2 else []


def _smith_prepare(spec, columns):
    o = kinds.read_options(spec, SMITH_OPTIONS, SMITH_ROWS)
    first, second = columns[0].values, columns[1].values
    n = min(len(first), len(second))
    first, second = first[:n], second[:n]
    if not (np.isfinite(first) & np.isfinite(second)).any():
        raise ValueError("No finite values to plot.")
    if o["input"] == "impedance":
        gamma = impedance_to_gamma(first, second)
        x, y = gamma.real, gamma.imag
    else:
        x, y = first, second
    data = PlotData(titles=(_title(columns[0]), _title(columns[1])), picked=spec.get("colors"))
    data.extents = ((0.0, 1.0), (0.0, 1.0))
    data.geometry = SimpleNamespace(x=x, y=y, style=o["style"], color=data.color(
        "data", "Data", st.FIRST_LINE_COLOR if o["style"] == "line" else st.PALETTE[0]))
    return data


def _draw_smith(p, scene, g):
    cx, cy, radius = _disc(scene)
    disc = _disc_path(cx, cy, radius)
    p.setBrush(Qt.NoBrush)
    p.save()
    p.setClipPath(disc, Qt.IntersectClip)
    p.setPen(make_pen(GRID_COLOR, GRID_WIDTH))
    p.drawLine(QPointF(cx - radius, cy), QPointF(cx + radius, cy))
    for r in SMITH_R:
        (gx, gy), gr = smith_r_circle(r)
        p.drawEllipse(QPointF(cx + radius * gx, cy - radius * gy), radius * gr, radius * gr)
    for x in SMITH_X:
        for sign in (1, -1):
            (gx, gy), gr = smith_x_circle(sign * x)
            p.drawEllipse(QPointF(cx + radius * gx, cy - radius * gy), radius * gr, radius * gr)
    _draw_curve(p, cx + radius * g.x, cy - radius * g.y, 0, g.style, g.color)
    p.restore()
    _draw_rim(p, scene, cx, cy, radius)
    for r in SMITH_R:
        (gx, _), gr = smith_r_circle(r)
        _label(scene, f"{r:g}", cx + radius * (gx - gr), cy - 3, "bc").draw(p)
    for x in SMITH_X:
        for sign in (1, -1):
            point = impedance_to_gamma(0.0, sign * x)
            dx, dy = float(point.real), float(point.imag)
            _label(scene, f"{sign * x:g}", cx + (radius + LABEL_GAP) * dx, cy - (radius + LABEL_GAP) * dy,
                   _anchor(dx, dy)).draw(p)


# Ternary and Ternary Contour

def _triangle(scene, reserve=0.0):
    """Left corner x, base y and side length in page pt. Room is left for the edge labels and vertex titles."""
    f = scene.frame
    family, tick, title, _ = _text(scene)
    side = text_size("100", tick, family)[0] + 2 * LABEL_GAP
    top = text_size("A", title, family)[1] + text_size("0", tick, family)[1] / 2 + LABEL_GAP
    bottom = text_size("0", tick, family)[1] + text_size("A", title, family)[1] + 2 * LABEL_GAP
    width, height = f.width() - reserve - 2 * side, f.height() - top - bottom
    length = max(min(width, height / SQRT3_2), 10.0)
    left = f.left() + side + (width - length) / 2
    base = f.top() + top + (height + length * SQRT3_2) / 2
    return left, base, length


def _triangle_polygon(scene, reserve=0.0):
    left, base, s = _triangle(scene, reserve)
    return QPolygonF([QPointF(left + s / 2, base - s * SQRT3_2), QPointF(left, base), QPointF(left + s, base)])


def _ternary_hit(reserve):
    return _shape_hit(lambda scene, pt: _triangle_polygon(scene, reserve).containsPoint(pt, Qt.OddEvenFill))


def _ternary_options(spec):
    return kinds.read_options(spec, TERNARY_OPTIONS, TERNARY_ROWS)


def _ternary_inputs(columns):
    usable = [c for c in columns if c.is_numeric and c.role != "YErr"]
    # A Z column is the value of Ternary Contour, so it is a component only when nothing else is left.
    parts = [c for c in usable if c.role != "Z"]
    parts = parts if len(parts) >= 3 else usable
    return parts[:3] if len(parts) >= 3 else []


def _ternary_prepare(spec, columns):
    o = _ternary_options(spec)
    x, y = ternary_xy(*(c.values[:min(len(k.values) for k in columns)] for c in columns))
    if not np.isfinite(x).any():
        raise ValueError("No rows with nonnegative components and a positive sum.")
    data = PlotData(titles=tuple(_title(c) for c in columns[:2]), picked=spec.get("colors"))
    data.extents = ((0.0, 1.0), (0.0, 1.0))
    data.geometry = SimpleNamespace(x=x, y=y, names=[_title(c) for c in columns], total=float(o["total"]),
                                    step=float(o["grid_step"]), color=data.color("data", "Symbols", st.PALETTE[0]))
    return data


def _draw_ternary_frame(p, scene, g, reserve):
    left, base, s = _triangle(scene, reserve)

    def at(a, b, c):
        x, y = ternary_xy([a], [b], [c])
        return QPointF(left + s * float(x[0]), base - s * float(y[0]))

    steps = round(1 / g.step)
    fractions = [k / steps for k in range(steps + 1)]
    p.setBrush(Qt.NoBrush)
    p.setPen(make_pen(GRID_COLOR, GRID_WIDTH))
    for f in fractions[1:-1]:
        p.drawLine(at(f, 1 - f, 0), at(f, 0, 1 - f))
        p.drawLine(at(1 - f, f, 0), at(0, f, 1 - f))
        p.drawLine(at(1 - f, 0, f), at(0, 1 - f, f))
    # Each corner would carry the end of two scales. Only the full value of its own component is written there,
    # so the zero of every scale (at the other corner) is left out.
    for f in fractions:
        text = f"{f * g.total:g}"
        right = at(f, 0, 1 - f)
        left_edge = at(1 - f, f, 0)
        bottom = at(0, 1 - f, f)
        if f > 0:
            _label(scene, text, right.x() + LABEL_GAP, right.y(), "ml").draw(p)
            _label(scene, text, left_edge.x() - LABEL_GAP, left_edge.y(), "mr").draw(p)
            _label(scene, text, bottom.x(), bottom.y() + LABEL_GAP, "tc").draw(p)
    return at, (left, base, s)


def _draw_ternary_outline_and_titles(p, scene, g, at, geometry):
    left, base, s = geometry
    family, tick, title, color = _text(scene)
    p.setBrush(Qt.NoBrush)
    p.setPen(_frame_pen(scene))
    p.drawPolygon(QPolygonF([at(1, 0, 0), at(0, 1, 0), at(0, 0, 1)]))
    tick_h = text_size("0", tick, family)[1]
    names = g.names
    apex = at(1, 0, 0)
    TextItem(names[0], apex.x(), apex.y() - tick_h / 2 - 3, title, "bc", family=family, color=color).draw(p)
    TextItem(names[1], left, base + tick_h + 2 * LABEL_GAP, title, "tl", family=family, color=color).draw(p)
    TextItem(names[2], left + s, base + tick_h + 2 * LABEL_GAP, title, "tr", family=family, color=color).draw(p)


def _draw_ternary(p, scene, g):
    at, geometry = _draw_ternary_frame(p, scene, g, 0.0)
    left, base, s = geometry
    p.save()
    p.setClipPath(_polygon_path(_triangle_polygon(scene)), Qt.IntersectClip)
    draw_markers(p, left + s * g.x, base - s * g.y, st.MARKER_ORDER[0], MARKER_SIZE, g.color)
    p.restore()
    _draw_ternary_outline_and_titles(p, scene, g, at, geometry)


def _polygon_path(polygon):
    path = QPainterPath()
    path.addPolygon(polygon)
    path.closeSubpath()
    return path


def _ternary_contour_inputs(columns):
    z = next((c for c in columns if c.is_numeric and c.role == "Z"), None)
    parts = [c for c in columns if c.is_numeric and c.role not in ("Z", "YErr")]
    return parts[:3] + [z] if z is not None and len(parts) >= 3 else []


def _ternary_contour_prepare(spec, columns):
    o = _ternary_options(spec)
    n = min(len(c.values) for c in columns)
    x, y = ternary_xy(*(c.values[:n] for c in columns[:3]))
    xy, z, triangles = _triangulate(np.column_stack((x, y)), columns[3].values[:n])
    data = PlotData(titles=tuple(_title(c) for c in columns[:2]))
    data.extents = ((0.0, 1.0), (0.0, 1.0))
    data.geometry = SimpleNamespace(xy=xy, z=z, triangles=triangles, title=_title(columns[3]),
                                    names=[_title(c) for c in columns[:3]], total=float(o["total"]),
                                    step=float(o["grid_step"]))
    return data


def _draw_ternary_contour(p, scene, g):
    at, geometry = _draw_ternary_frame(p, scene, g, KEY_STRIP)
    left, base, s = geometry
    p.save()
    p.setClipPath(_with_key(scene, _polygon_path(_triangle_polygon(scene, KEY_STRIP))), Qt.IntersectClip)
    draw_contour(p, _unit_scene(scene, left, base, s), g.xy, g.z, g.triangles, g.title)
    p.restore()
    _draw_ternary_outline_and_titles(p, scene, g, at, geometry)


# Vector

def _vector_inputs(columns):
    # Four columns: X, Y, angle, length. Three: X, angle, length with Y = 0. Two: angle, length at X = row number, Y = 0.
    # The order of the columns is the order in the sheet, because the roles do not say which one is the angle.
    usable = _numeric(columns)
    return usable[:4] if len(usable) >= 2 else []


def _vector_prepare(spec, columns):
    o = kinds.read_options(spec, VECTOR_OPTIONS, VECTOR_ROWS)
    unit, scale = o["angle_unit"], o["length_scale"]
    n = min(len(c.values) for c in columns)
    if len(columns) == 4:
        x, y = columns[0].values[:n], columns[1].values[:n]
        titles = (_title(columns[0]), _title(columns[1]))
    else:
        x = columns[0].values[:n] if len(columns) == 3 else np.arange(1.0, n + 1)
        y = np.zeros(n)
        titles = (_title(columns[0]) if len(columns) == 3 else "Row number", "")
    angle, length = columns[-2].values[:n], columns[-1].values[:n]
    tx, ty = vector_tips(x, y, angle, length, unit, scale)
    if not (np.isfinite(tx) & np.isfinite(ty)).any():
        raise ValueError("No finite arrows to plot.")
    data = PlotData(titles=titles, picked=spec.get("colors"))
    data.extents = (np.concatenate([x, tx]), np.concatenate([y, ty]))
    data.geometry = SimpleNamespace(x=x, y=y, tx=tx, ty=ty, color=data.color("data", "Arrows", st.FIRST_LINE_COLOR))
    return data


def _draw_vector(p, scene, g):
    ax, ay = scene.axes["x"], scene.axes["y"]
    x0, y0 = np.clip(ax.pos(g.x), -1e5, 1e5), np.clip(ay.pos(g.y), -1e5, 1e5)
    x1, y1 = np.clip(ax.pos(g.tx), -1e5, 1e5), np.clip(ay.pos(g.ty), -1e5, 1e5)
    pen = make_pen(g.color, LINE_WIDTH, cap=Qt.RoundCap)
    for a, b, c, d in zip(x0, y0, x1, y1):
        if not all(math.isfinite(v) for v in (a, b, c, d)) or (a == c and b == d):
            continue
        p.setPen(pen)
        p.drawLine(QPointF(a, b), QPointF(c, d))
        draw_arrow_head(p, QPointF(c, d), QPointF(a, b), min(ARROW_HEAD, 0.5 * math.hypot(c - a, d - b)), g.color)


# Registration

_section = kinds.properties_section


kinds.register(kinds.PlotKind(
    "polar", "Needs a Y column.", _polar_inputs, _polar_prepare, _draw_polar, axes="none", legend=True,
    options=dict(POLAR_OPTIONS), hit=_disc_hit(0.0), sections=_section("Polar", POLAR_OPTIONS, POLAR_ROWS),
    rows=POLAR_ROWS))

kinds.register(kinds.PlotKind(
    "polar-contour", "Needs numeric X, Y and Z columns.", lambda c: _by_roles(c, ("X", "Y", "Z")),
    _polar_contour_prepare, _draw_polar_contour, axes="none", options=dict(POLAR_CONTOUR_OPTIONS),
    hit=_disc_hit(KEY_STRIP),
    sections=_section("Polar Contour", POLAR_CONTOUR_OPTIONS, POLAR_CONTOUR_ROWS), rows=POLAR_CONTOUR_ROWS,
    color_scale=True))

kinds.register(kinds.PlotKind(
    "smith", "Needs two Y columns.", _smith_inputs, _smith_prepare, _draw_smith, axes="none",
    options=dict(SMITH_OPTIONS), hit=_disc_hit(0.0), sections=_section("Smith Chart", SMITH_OPTIONS, SMITH_ROWS),
    rows=SMITH_ROWS))

kinds.register(kinds.PlotKind(
    "ternary", "Needs three numeric columns.", _ternary_inputs, _ternary_prepare, _draw_ternary, axes="none",
    options=dict(TERNARY_OPTIONS), hit=_ternary_hit(0.0), sections=_section("Ternary", TERNARY_OPTIONS, TERNARY_ROWS),
    rows=TERNARY_ROWS))

kinds.register(kinds.PlotKind(
    "ternary-contour", "Needs three component columns and a Z column.", _ternary_contour_inputs,
    _ternary_contour_prepare, _draw_ternary_contour, axes="none", options=dict(TERNARY_OPTIONS),
    hit=_ternary_hit(KEY_STRIP), sections=_section("Ternary Contour", TERNARY_OPTIONS, TERNARY_ROWS), rows=TERNARY_ROWS,
    color_scale=True))

kinds.register(kinds.PlotKind(
    "vector", "Needs angle and length columns.", _vector_inputs, _vector_prepare, _draw_vector,
    options=dict(VECTOR_OPTIONS), sections=_section("Vector", VECTOR_OPTIONS, VECTOR_ROWS), rows=VECTOR_ROWS))
