"""Heatmap and the five 3D kinds that share the oblique view of the 3D Surface.

Every 3D kind draws in the unit cube that `Box3D` (xyplane.plot.render) maps to the frame, so a Surface, a 3D Scatter
and a 3D Bars graph have the same axis box, tick positions and color key, and turn together with
Graph.settings["view_3d"]. The axes of the graph stay hidden (`axes="none"`) and each kind draws the box itself.
"""

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPolygonF

from xyplane.plot import kinds, scale as sc, statistical
from xyplane.plot.render import (Box3D, draw_arrow_head, draw_box_back, draw_box_front, draw_height_key,
                                 draw_markers, height_color, make_pen, view_3d_numbers)

MAX_CELLS = 250_000
MAX_BARS = 20_000
MAX_CURVES = 200
NEEDS_XYZ = "Needs numeric X, Y and Z columns."
NEEDS_VECTOR = "Needs numeric X, Y and Z columns (a second X, Y and Z set gives the end points)."
NEEDS_HEATMAP = "Needs a Z column."

_column_title = kinds.column_title


# Values

def unit(values, lo, hi):
    """Values mapped to 0..1 across lo..hi. A zero span maps to 0.5 so the points stay inside the box."""
    v = np.asarray(values, float)
    span = hi - lo
    return (v - lo) / span if span > 0 else np.full(v.shape, 0.5)


def min_spacing(values):
    """The smallest gap between distinct sorted values, or 1 when there is a single value."""
    u = np.unique(np.asarray(values, float))
    return float(np.diff(u).min()) if len(u) > 1 else 1.0


def box_range(values, pad=True, include=()):
    """Round box ends around the finite values (and the extra `include` values), as the 2D axes pick them."""
    a = np.concatenate([np.ravel(np.asarray(values, float)), np.asarray(include, float)])
    ext = sc.data_extent([a])
    return sc.auto_range(*(ext or (None, None)), pad_lo=pad, pad_hi=pad)


def cell_edges(centers):
    """Cell borders around sorted centers: midpoints inside, half a gap beyond the ends."""
    c = np.asarray(centers, float)
    if len(c) == 1:
        return np.array([c[0] - 0.5, c[0] + 0.5])
    mid = (c[:-1] + c[1:]) / 2
    return np.concatenate([[c[0] - (mid[0] - c[0])], mid, [c[-1] + (c[-1] - mid[-1])]])


def make_grid(x, y, z, require_grid=True):
    """(xs, ys, matrix) from XYZ rows. matrix[j, i] is the mean Z at (xs[i], ys[j]); cells without data are NaN.
    A heatmap needs at least half of its cells filled, because scattered points would give a speckled image."""
    xs, ix = np.unique(x, return_inverse=True)
    ys, iy = np.unique(y, return_inverse=True)
    if len(xs) * len(ys) > MAX_CELLS:
        raise ValueError("Too many cells to plot.")
    cells = len(np.unique(np.column_stack((ix.ravel(), iy.ravel())), axis=0))
    if require_grid and cells < 0.5 * len(xs) * len(ys):
        raise ValueError("Needs X and Y values on a grid.")
    total = np.zeros((len(ys), len(xs)))
    count = np.zeros_like(total)
    np.add.at(total, (iy.ravel(), ix.ravel()), z)
    np.add.at(count, (iy.ravel(), ix.ravel()), 1)
    with np.errstate(invalid="ignore", divide="ignore"):
        return xs, ys, np.where(count > 0, total / count, np.nan)


def sparse_cells(x, y, z):
    """(x, y, mean z) of every X, Y position that holds data. Positions without data cost nothing, so scattered
    points make bars the same way a full grid does."""
    pairs, inverse = np.unique(np.column_stack((x, y)), axis=0, return_inverse=True)
    inverse = inverse.ravel()
    return pairs[:, 0], pairs[:, 1], np.bincount(inverse, weights=z) / np.bincount(inverse)


def bar_footprint(centers, width):
    """Half width of a bar along one axis: `width` is the share of the smallest gap between bars."""
    return min_spacing(centers) * width / 2


# Inputs

def _role(columns, role, skip=()):
    return [c for c in columns if c.is_numeric and c.role == role and c not in skip]


def xyz_inputs(columns):
    picks = [next(iter(_role(columns, r)), None) for r in "XYZ"]
    return picks if all(c is not None for c in picks) else []


def vector_inputs(columns):
    xs, ys, zs = (_role(columns, r) for r in "XYZ")
    if not (xs and ys and zs):
        return []
    # A second X, Y and Z column give the end points. One set gives vectors from the origin.
    return [xs[0], ys[0], zs[0]] + ([xs[1], ys[1], zs[1]] if len(xs) > 1 and len(ys) > 1 and len(zs) > 1 else [])


def heatmap_inputs(columns):
    xs, ys, zs = (_role(columns, r) for r in "XYZ")
    if xs and ys and zs:
        return [xs[0], ys[0], zs[0]]
    # Without both X and Y the Z columns are the columns of a matrix.
    return zs


def _rows(columns, keep_gaps=False):
    """The values of the columns as rows. Rows with a missing value are dropped, or with `keep_gaps` kept as NaN
    next to a mask of the complete rows."""
    n = min(len(c.values) for c in columns)
    a = np.column_stack([np.asarray(c.values[:n], float) for c in columns])
    ok = np.isfinite(a).all(axis=1)
    if not ok.any():
        raise ValueError("No complete rows to plot.")
    return (a, ok) if keep_gaps else a[ok]


# The 3D box

class View:
    """Data values to page pt in the view of the 3D Surface. `view` is Graph.settings["view_3d"]."""

    def __init__(self, frame, ranges, view=None, floor_grid=True):
        self.box = Box3D(frame, view)
        self.floor_grid = floor_grid
        self.project = self.box.project
        self.ranges = ranges

    def units(self, x, y, z):
        return tuple(unit(v, *r) for v, r in zip((x, y, z), self.ranges))

    def point(self, x, y, z):
        return self.project(*self.units(x, y, z))

    def depth(self, x, y, z=None):
        """Larger is farther. Without `z` the point is at the middle of the box height."""
        u, v = unit(x, *self.ranges[0]), unit(y, *self.ranges[1])
        w = 0.5 if z is None else unit(z, *self.ranges[2])
        return self.box.depth(u, v, w)


def _view(scene, g):
    return View(scene.frame, g["ranges"], getattr(scene, "view_3d", None), getattr(scene, "floor_grid", True))


def _geometry(ranges, **extra):
    return {"ranges": ranges, **extra}


def _box_back(p, view):
    draw_box_back(p, view.box, view.floor_grid)


def _box_front(p, scene, view, g):
    """The tick labels and axis titles. The positions match the 3D Surface. The Z title stands above
    the Z axis, so it is there when the color key is off."""
    draw_box_front(p, view.box, view.ranges, scene.statistical.titles, g["z_title"])
    if g.get("key"):
        draw_height_key(p, scene, *g["key"])


# Properties

def view_rows(s, editor):
    """The View rows of a 3D kind: Turn and Tilt in degrees from the default view, and a button back to it."""
    def values():
        turn, tilt = view_3d_numbers(editor.graph.settings.get("view_3d"))
        low, high = editor.tilt_limits()
        return turn, min(max(tilt, low), high)

    def put(label, index):
        def apply(v):
            turn, tilt = values()
            new = [turn, tilt]
            new[index] = float(v)
            editor.set_view_3d(*new, key=("set", "view_3d", label), text=f"Change {label}")
        return apply
    s.heading("View")
    s.num("Turn", lambda: values()[0], put("Turn", 0), -360.0, 360.0, 1.0, 1, "°")
    low, high = editor.tilt_limits()
    s.num("Tilt", lambda: values()[1], put("Tilt", 1), round(low - 0.05, 1), round(high + 0.05, 1), 1.0, 1, "°")
    s.button("Reset view", lambda: editor.reset_view_3d())
    s.check("Floor grid", lambda: editor.graph.settings.get("floor_grid_3d", True) is not False,
            lambda on: editor.set_floor_grid(bool(on)), "Show")


def _with_view(sections):
    """`sections` of a kind with the View rows added after its own rows."""
    def wrapped(editor):
        ((name, build),) = sections(editor)

        def build_all(s):
            build(s)
            view_rows(s, editor)
        return [(name, build_all)]
    return wrapped


# Kinds

def _xyz_data(spec, columns, defaults, rows, ranges_of):
    a = _rows(columns[:3])
    data = statistical.PlotData(titles=tuple(_column_title(c) for c in columns[:2]))
    data.extents = (a[:, 0], a[:, 1])
    return data, a, kinds.read_options(spec, defaults, rows), ranges_of(a)


def _height_ranges(a):
    return tuple(box_range(a[:, i]) for i in range(3))


SCATTER_OPTIONS = {"size": 9.0, "color": "#515151", "color_by_height": False, "drop_lines": False}
SCATTER_ROWS = (("num", "size", "Symbol size", 1.0, 40.0, 0.5, 1, " pt"),
                ("color", "color", "Color"),
                ("check", "color_by_height", "Height", "Color by height"),
                ("check", "drop_lines", "Drop lines", "Show drop lines"))


def _prepare_scatter(spec, columns):
    data, a, o, ranges = _xyz_data(spec, columns, SCATTER_OPTIONS, SCATTER_ROWS, _height_ranges)
    z_title = _column_title(columns[2])
    key = (ranges[2][0], ranges[2][1], z_title) if o["color_by_height"] else None
    data.geometry = _geometry(ranges, points=a, options=o, key=key, z_title=z_title)
    return data


def _draw_scatter(p, scene, g):
    view, o = _view(scene, g), g["options"]
    scale = scene.eff["color_scale"]
    a = g["points"]
    sx, sy = view.point(a[:, 0], a[:, 1], a[:, 2])
    w = unit(a[:, 2], *g["ranges"][2])
    _box_back(p, view)
    if o["drop_lines"]:
        fx, fy = view.point(a[:, 0], a[:, 1], np.full(len(a), g["ranges"][2][0]))
        p.setPen(make_pen("#B8C5D2", 0.5))
        for i in range(len(a)):
            p.drawLine(QPointF(sx[i], sy[i]), QPointF(fx[i], fy[i]))
    for i in np.argsort(-view.depth(a[:, 0], a[:, 1], a[:, 2]), kind="stable"):
        color = height_color(w[i], scale).name() if o["color_by_height"] else o["color"]
        draw_markers(p, [sx[i]], [sy[i]], "square", o["size"], color)
    _box_front(p, scene, view, g)


BARS_OPTIONS = {"bar_width": 0.6, "color": "#515151", "color_by_height": True}
BARS_ROWS = (("num", "bar_width", "Bar width", 0.1, 1.0, 0.05, 2),
             ("color", "color", "Color"),
             ("check", "color_by_height", "Height", "Color by height"))


def _prepare_bars(spec, columns):
    def ranges_of(a):
        hx, hy = (min_spacing(a[:, i]) / 2 for i in (0, 1))
        z = a[:, 2]
        base = (min(0.0, z.min()), max(0.0, z.max()))
        return (box_range(a[:, 0], pad=False, include=[a[:, 0].min() - hx, a[:, 0].max() + hx]),
                box_range(a[:, 1], pad=False, include=[a[:, 1].min() - hy, a[:, 1].max() + hy]),
                sc.auto_range(*base, pad_lo=z.min() < 0, pad_hi=True))
    data, a, o, ranges = _xyz_data(spec, columns, BARS_OPTIONS, BARS_ROWS, ranges_of)
    bx, by, bz = sparse_cells(a[:, 0], a[:, 1], a[:, 2])
    if len(bx) > MAX_BARS:
        raise ValueError(f"Too many bars to plot. The most is {MAX_BARS}.")
    data.extents = (np.array([ranges[0][0], ranges[0][1]]), np.array([ranges[1][0], ranges[1][1]]))
    z_title = _column_title(columns[2])
    key = (ranges[2][0], ranges[2][1], z_title) if o["color_by_height"] else None
    data.geometry = _geometry(ranges, bars=(bx, by, bz), xs=np.unique(bx), ys=np.unique(by), options=o, key=key,
                              z_title=z_title)
    return data


# Shade (QColor.darker factor) of each bar face by its outward normal, whichever way the view is turned.
FACE_SHADE = {(0, -1, 0): 112, (1, 0, 0): 135, (0, 0, 1): 100, (0, 1, 0): 118, (-1, 0, 0): 128, (0, 0, -1): 145}


def visible_normals(box):
    """The outward normals of the three faces of a bar that face the camera: the Y side, the X side and the
    top or bottom. A face is visible when its normal points toward the camera, where the depth gets smaller."""
    middle = box.depth(0.5, 0.5, 0.5)

    def toward(dx, dy, dz):
        return box.depth(0.5 + dx, 0.5 + dy, 0.5 + dz) - middle < 0
    return [(0, -1 if toward(0, -1, 0) else 1, 0), (1 if toward(1, 0, 0) else -1, 0, 0),
            (0, 0, 1 if toward(0, 0, 1) else -1)]


def bar_face(normal, x0, x1, y0, y1, z0, z1):
    """The four corners of the face of the bar box x0..x1, y0..y1, z0..z1 that has this outward normal."""
    nx, ny, nz = normal
    if nx:
        x = x1 if nx > 0 else x0
        return [(x, y0, z0), (x, y1, z0), (x, y1, z1), (x, y0, z1)]
    if ny:
        y = y1 if ny > 0 else y0
        return [(x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1)]
    z = z1 if nz > 0 else z0
    return [(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z)]


def _draw_bars(p, scene, g):
    view, o = _view(scene, g), g["options"]
    scale = scene.eff["color_scale"]
    bx, by, bz = g["bars"]
    hx, hy = bar_footprint(g["xs"], o["bar_width"]), bar_footprint(g["ys"], o["bar_width"])
    zlo, zhi = g["ranges"][2]
    base = min(max(0.0, zlo), zhi)
    _box_back(p, view)
    p.setPen(make_pen("#0B2242", 0.5))
    faces = visible_normals(view.box)
    # Bars stand on the same level, so the footprints decide which bar is in front. A tall bar far behind must not
    # be painted over a short bar in front of it.
    for i in np.argsort(-view.depth(bx, by, np.full(len(bx), base)), kind="stable"):
        x, y, z = bx[i], by[i], bz[i]
        color = height_color(float(unit(z, zlo, zhi)), scale) if o["color_by_height"] else QColor(o["color"])
        box = (x - hx, x + hx, y - hy, y + hy, min(base, z), max(base, z))
        for normal in faces:
            p.setBrush(color.darker(FACE_SHADE[normal]))
            p.drawPolygon(QPolygonF([QPointF(*view.point(*c)) for c in bar_face(normal, *box)]))
    _box_front(p, scene, view, g)


TRAJECTORY_OPTIONS = {"line_width": 0.5, "color": "#000000", "color_by_height": False}
TRAJECTORY_ROWS = (("num", "line_width", "Line width", 0.1, 10.0, 0.25, 2, " pt"),
                   ("color", "color", "Color"),
                   ("check", "color_by_height", "Height", "Color by height"))


def _prepare_trajectory(spec, columns):
    a, ok = _rows(columns[:3], keep_gaps=True)
    if not (ok[:-1] & ok[1:]).any():
        raise ValueError("Needs at least two complete rows next to each other.")
    o = kinds.read_options(spec, TRAJECTORY_OPTIONS, TRAJECTORY_ROWS)
    ranges = _height_ranges(a[ok])
    z_title = _column_title(columns[2])
    key = (ranges[2][0], ranges[2][1], z_title) if o["color_by_height"] else None
    data = statistical.PlotData(titles=tuple(_column_title(c) for c in columns[:2]))
    data.extents = (a[ok, 0], a[ok, 1])
    data.geometry = _geometry(ranges, points=a, ok=ok, options=o, key=key, z_title=z_title)
    return data


def _draw_trajectory(p, scene, g):
    view, o = _view(scene, g), g["options"]
    scale = scene.eff["color_scale"]
    a, ok = g["points"], g["ok"]
    sx, sy = view.point(a[:, 0], a[:, 1], a[:, 2])
    w = unit(a[:, 2], *g["ranges"][2])
    _box_back(p, view)
    p.setBrush(Qt.NoBrush)
    for i in range(len(a) - 1):
        # A row with a missing value breaks the line, as in the 2D line kinds.
        if not (ok[i] and ok[i + 1]):
            continue
        color = height_color((w[i] + w[i + 1]) / 2, scale).name() if o["color_by_height"] else o["color"]
        p.setPen(make_pen(color, o["line_width"], cap=Qt.RoundCap))
        p.drawLine(QPointF(sx[i], sy[i]), QPointF(sx[i + 1], sy[i + 1]))
    _box_front(p, scene, view, g)


VECTOR_OPTIONS = {"line_width": 0.5, "head_size": 7.0, "color": "#000000", "color_by_length": False}
VECTOR_ROWS = (("num", "line_width", "Line width", 0.1, 10.0, 0.25, 2, " pt"),
               ("num", "head_size", "Head size", 2.0, 30.0, 0.5, 1, " pt"),
               ("color", "color", "Color"),
               ("check", "color_by_length", "Length", "Color by length"))


def _prepare_vector(spec, columns):
    a = _rows(columns)
    o = kinds.read_options(spec, VECTOR_OPTIONS, VECTOR_ROWS)
    start = a[:, :3] if len(columns) == 6 else np.zeros_like(a[:, :3])
    end = a[:, 3:] if len(columns) == 6 else a[:, :3]
    # Both ends set the box so that no arrow leaves it.
    both = np.vstack([start, end])
    ranges = tuple(box_range(both[:, i]) for i in range(3))
    length = np.linalg.norm(end - start, axis=1)
    key = (float(length.min()), float(length.max()), "Length") if o["color_by_length"] else None
    data = statistical.PlotData(titles=tuple(_column_title(c) for c in columns[:2]))
    data.extents = (both[:, 0], both[:, 1])
    data.geometry = _geometry(ranges, start=start, end=end, length=length, options=o, key=key,
                              z_title=_column_title(columns[2]))
    return data


def _draw_vector(p, scene, g):
    view, o = _view(scene, g), g["options"]
    scale = scene.eff["color_scale"]
    s, e = g["start"], g["end"]
    sx, sy = view.point(s[:, 0], s[:, 1], s[:, 2])
    ex, ey = view.point(e[:, 0], e[:, 1], e[:, 2])
    low, high = g["length"].min(), g["length"].max()
    _box_back(p, view)
    for i in np.argsort(-view.depth((s[:, 0] + e[:, 0]) / 2, (s[:, 1] + e[:, 1]) / 2,
                                    (s[:, 2] + e[:, 2]) / 2), kind="stable"):
        color = height_color(float(unit(g["length"][i], low, high)), scale).name() if o["color_by_length"] else o["color"]
        tail, tip = QPointF(sx[i], sy[i]), QPointF(ex[i], ey[i])
        p.setPen(make_pen(color, o["line_width"], cap=Qt.RoundCap))
        p.drawLine(tail, tip)
        draw_arrow_head(p, tip, tail, o["head_size"], color)
    _box_front(p, scene, view, g)


WATERFALL_OPTIONS = {"line_width": 0.5, "color": "#000000", "fill": True, "color_by_height": False}
WATERFALL_ROWS = (("num", "line_width", "Line width", 0.1, 10.0, 0.25, 2, " pt"),
                  ("color", "color", "Color"),
                  ("check", "fill", "Fill", "Fill under curves"),
                  ("check", "color_by_height", "Height", "Color by height"))


def _prepare_waterfall(spec, columns):
    a = _rows(columns[:3])
    o = kinds.read_options(spec, WATERFALL_OPTIONS, WATERFALL_ROWS)
    levels = np.unique(a[:, 1])
    if len(levels) > MAX_CURVES:
        raise ValueError(f"Needs at most {MAX_CURVES} distinct Y values.")
    curves = []
    for level in levels:
        rows = a[a[:, 1] == level]
        rows = rows[np.argsort(rows[:, 0], kind="stable")]
        curves.append((float(level), rows[:, 0], rows[:, 2]))
    if not any(len(x) > 1 for _, x, _ in curves):
        raise ValueError("Needs at least two points with the same Y value.")
    z = a[:, 2]
    ranges = (box_range(a[:, 0]), box_range(a[:, 1]),
              sc.auto_range(min(0.0, z.min()), max(0.0, z.max()), pad_lo=z.min() < 0, pad_hi=True))
    z_title = _column_title(columns[2])
    key = (ranges[2][0], ranges[2][1], z_title) if o["color_by_height"] else None
    data = statistical.PlotData(titles=tuple(_column_title(c) for c in columns[:2]))
    data.extents = (a[:, 0], a[:, 1])
    data.geometry = _geometry(ranges, curves=curves, options=o, key=key, z_title=z_title)
    return data


def _draw_waterfall(p, scene, g):
    view, o = _view(scene, g), g["options"]
    scale = scene.eff["color_scale"]
    floor = g["ranges"][2][0]
    _box_back(p, view)
    # Far curves paint first, and a white fill under each curve hides what stands behind it.
    middle = sum(g["ranges"][0]) / 2
    for level, x, z in sorted(g["curves"], key=lambda c: -float(view.depth(middle, c[0], floor))):
        sx, sy = view.point(x, np.full(len(x), level), z)
        if o["fill"] and len(x) > 1:
            fx, fy = view.point(x[[-1, 0]], np.full(2, level), np.full(2, floor))
            poly = [QPointF(a, b) for a, b in zip(sx, sy)] + [QPointF(a, b) for a, b in zip(fx, fy)]
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#FFFFFF"))
            p.drawPolygon(QPolygonF(poly))
        p.setBrush(Qt.NoBrush)
        w = unit(z, *g["ranges"][2])
        for i in range(len(x) - 1):
            color = height_color((w[i] + w[i + 1]) / 2, scale).name() if o["color_by_height"] else o["color"]
            p.setPen(make_pen(color, o["line_width"], cap=Qt.RoundCap))
            p.drawLine(QPointF(sx[i], sy[i]), QPointF(sx[i + 1], sy[i + 1]))
    _box_front(p, scene, view, g)


# Heatmap

HEATMAP_OPTIONS = {"color_min": None, "color_max": None}


def _prepare_heatmap(spec, columns):
    o = kinds.read_options(spec, HEATMAP_OPTIONS)
    o = {key: kinds.number(value, None) for key, value in o.items()}
    if len(columns) == 3 and columns[0].role == "X" and columns[1].role == "Y":
        a = _rows(columns)
        xs, ys, cells = make_grid(a[:, 0], a[:, 1], a[:, 2])
        titles = (_column_title(columns[0]), _column_title(columns[1]))
        title = _column_title(columns[2])
    else:
        n = max(len(c.values) for c in columns)
        if n * len(columns) > MAX_CELLS:
            raise ValueError("Too many cells to plot.")
        cells = np.full((n, len(columns)), np.nan)
        for j, c in enumerate(columns):
            cells[:len(c.values), j] = c.values
        cells[~np.isfinite(cells)] = np.nan
        if not np.isfinite(cells).any():
            raise ValueError("No finite values to plot.")
        xs, ys = np.arange(1.0, len(columns) + 1), np.arange(1.0, n + 1)
        titles = ("Column", "Row")
        title = _column_title(columns[0]) if len(columns) == 1 else "Value"
    finite = cells[np.isfinite(cells)]
    low, high = color_range(float(finite.min()), float(finite.max()), o)
    xe, ye = cell_edges(xs), cell_edges(ys)
    data = statistical.PlotData(titles=titles)
    data.extents = (xe, ye)
    data.geometry = {"xe": xe, "ye": ye, "cells": cells, "low": low, "high": high,
                     "data_low": float(finite.min()), "data_high": float(finite.max()), "title": title}
    return data


def color_range(low, high, options):
    """The color scale ends: a typed end replaces the data end. The ends stay apart so the scale has a width."""
    lo = low if options.get("color_min") is None else float(options["color_min"])
    hi = high if options.get("color_max") is None else float(options["color_max"])
    return (lo, hi if hi > lo else lo + 1.0)


def _draw_heatmap(p, scene, g):
    x, y = scene.axes["x"], scene.axes["y"]
    cells, low, high = g["cells"], g["low"], g["high"]
    scale = scene.eff["color_scale"]
    xp, yp = x.pos(g["xe"]), y.pos(g["ye"])
    p.setPen(Qt.NoPen)
    for j in range(cells.shape[0]):
        for i in range(cells.shape[1]):
            if np.isfinite(cells[j, i]):
                p.setBrush(height_color(float(unit(cells[j, i], low, high)), scale))
                # A quarter pt of overlap hides the seams that antialiasing leaves between cells.
                p.drawRect(QRectF(QPointF(xp[i], yp[j]), QPointF(xp[i + 1], yp[j + 1])).normalized()
                           .adjusted(-0.25, -0.25, 0.25, 0.25))
    kinds.draw_color_bar(p, scene, low, high, g["title"])


# Properties

def _heatmap_sections(editor):
    def options():
        return editor.graph.settings.get("stat_plot", {}).get("options", {})

    def data_range():
        try:
            g = editor.scene.statistical.geometry
            return g["data_low"], g["data_high"]
        except (AttributeError, KeyError, TypeError):
            return 0.0, 1.0

    def put(key, label):
        return lambda v: editor.set_value(("stat_plot", "options", key), v, f"Change {label}")

    def auto_get():
        return options().get("color_min") is None and options().get("color_max") is None

    def auto_put(on):
        low, high = (None, None) if on else data_range()
        editor.set_value(("stat_plot", "options", "color_min"), low, "Change Color range")
        editor.set_value(("stat_plot", "options", "color_max"), high, "Change Color range")

    def build(s):
        s.check("Auto range", auto_get, auto_put, "Use the data range")
        s.num("Minimum", lambda: options().get("color_min") if options().get("color_min") is not None
              else data_range()[0], put("color_min", "Minimum"), -1e12, 1e12, 1.0, 4)
        s.num("Maximum", lambda: options().get("color_max") if options().get("color_max") is not None
              else data_range()[1], put("color_max", "Maximum"), -1e12, 1e12, 1.0, 4)
    return [("Heatmap", build)]


# Registration

for _kind, _needs, _inputs, _prepare, _draw, _defaults, _option_rows, _title in (
    ("scatter-3d", NEEDS_XYZ, xyz_inputs, _prepare_scatter, _draw_scatter, SCATTER_OPTIONS, SCATTER_ROWS,
     "3D Scatter"),
    ("bars-3d", NEEDS_XYZ, xyz_inputs, _prepare_bars, _draw_bars, BARS_OPTIONS, BARS_ROWS, "3D Bars"),
    ("trajectory-3d", NEEDS_XYZ, xyz_inputs, _prepare_trajectory, _draw_trajectory, TRAJECTORY_OPTIONS,
     TRAJECTORY_ROWS, "3D Trajectory"),
    ("vector-3d", NEEDS_VECTOR, vector_inputs, _prepare_vector, _draw_vector, VECTOR_OPTIONS, VECTOR_ROWS,
     "3D Vector"),
    ("waterfall-3d", NEEDS_XYZ, xyz_inputs, _prepare_waterfall, _draw_waterfall, WATERFALL_OPTIONS, WATERFALL_ROWS,
     "3D Waterfall"),
):
    kinds.register(kinds.PlotKind(_kind, _needs, _inputs, _prepare, _draw, axes="none", options=dict(_defaults),
                                  sections=_with_view(kinds.properties_section(_title, _defaults, _option_rows)),
                                  rows=_option_rows, color_scale=True))

kinds.register(kinds.PlotKind("heatmap", NEEDS_HEATMAP, heatmap_inputs, _prepare_heatmap, _draw_heatmap,
                              options=dict(HEATMAP_OPTIONS), sections=_heatmap_sections, color_scale=True))
