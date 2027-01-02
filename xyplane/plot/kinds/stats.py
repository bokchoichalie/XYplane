"""Statistics plot kinds: Box, Grouped Box, Violin, Histogram, Strip, Interval Plot, Q-Q Plot, Control Chart and
2D Kernel Density. Each kind registers once at the bottom of the module."""

import math
from types import SimpleNamespace

import numpy as np
from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QPolygonF
from scipy import stats as sps

from xyplane.plot import kinds
from xyplane.plot.render import TextItem, draw_contour, draw_markers, make_brush, make_pen
from xyplane.plot.settings import PALETTE
from xyplane.plot.statistical import PlotData

LIMIT_COLOR = PALETTE[1]
CENTER_COLOR = PALETTE[3]
# Sigma of an individual value from the mean moving range of two neighbours (d2 for subgroup size 2).
D2_PAIR = 1.128
MAX_BINS = 200
WHISKERS = (("tukey", "1.5 IQR"), ("minmax", "Min to max"), ("p5_95", "5th to 95th percentile"))

BOX_OPTIONS = {"whisker": "tukey", "box_width": 50, "show_mean": True}
VIOLIN_OPTIONS = {"bandwidth": 1.0, "violin_width": 80, "inner": "box"}
HISTOGRAM_OPTIONS = {"bins": 10, "y": "count"}
STRIP_OPTIONS = {"jitter": 40, "show_mean": True}
INTERVAL_OPTIONS = {"interval": "ci", "level": 95.0}
QQ_OPTIONS = {"line": True}
CONTROL_OPTIONS = {"estimate": "moving_range", "sigma": 3.0}
KDE_OPTIONS = {"bandwidth": 1.0, "show_points": True}

# The rows give the Properties controls and the range that a saved value is cut to.
BOX_ROWS = (("combo", "whisker", "Whiskers", WHISKERS), ("num", "box_width", "Box width", 10, 100, 5, 0, " %"),
            ("check", "show_mean", "Mean", "Show mean marker"))
VIOLIN_ROWS = (("num", "bandwidth", "Bandwidth", 0.1, 5.0, 0.1, 2, " x"),
               ("num", "violin_width", "Violin width", 10, 100, 5, 0, " %"),
               ("segment", "inner", "Inside", (("box", "Box"), ("none", "None"))))
HISTOGRAM_ROWS = (("num", "bins", "Bins", 1, MAX_BINS, 1, 0, ""),
                  ("segment", "y", "Height", (("count", "Count"), ("percent", "Percent"), ("density", "Density"))))
STRIP_ROWS = (("num", "jitter", "Spread", 0, 100, 5, 0, " %"), ("check", "show_mean", "Mean", "Show mean line"))
INTERVAL_ROWS = (("segment", "interval", "Interval", (("ci", "CI"), ("se", "SE"), ("sd", "SD"))),
                 ("num", "level", "CI level", 50, 99.9, 1, 1, " %"))
QQ_ROWS = (("check", "line", "Reference", "Show quartile line"),)
CONTROL_ROWS = (("segment", "estimate", "Sigma from", (("moving_range", "Moving range"), ("std", "Std dev"))),
                ("num", "sigma", "Limit", 1, 6, 0.5, 1, " sigma"))
KDE_ROWS = (("num", "bandwidth", "Bandwidth", 0.1, 5.0, 0.1, 2, " x"),
            ("check", "show_points", "Points", "Show data points"))


# Shared helpers

_title = kinds.column_title


def _clean(values):
    v = np.asarray(values, float)
    return v[np.isfinite(v)]


def _y_columns(columns):
    return [c for c in columns if c.is_numeric and c.role == "Y"]


def _options(spec, defaults, rows):
    """The saved options over the defaults, so a file from before an option existed still draws."""
    return kinds.read_options(spec, defaults, rows)


def _color(data, i, column):
    """The color of the element that stands for a column, the i-th of the graph."""
    return data.color(column.id, column.name, PALETTE[i % len(PALETTE)])


def _px(axis, value):
    return float(axis.pos(np.array([value], float))[0])


def _label_text(v):
    """A number as text without losing digits, so 1000001 and 1000002 stay two groups."""
    if not math.isfinite(v):
        return ""
    return str(int(v)) if v == int(v) and abs(v) < 1e15 else f"{v:.15g}"


def _labels_text(values):
    values = np.asarray(values)
    if values.dtype.kind == "f":
        return [_label_text(v) for v in values]
    return [str(v).strip() for v in values]


def _group_data(columns):
    """(column, finite values) of every column that holds a number."""
    groups = [(c, _clean(c.values)) for c in columns]
    groups = [g for g in groups if g[1].size]
    if not groups:
        raise ValueError("No numeric values to plot.")
    return groups


def _category_extent(count):
    return (0.5, count + 0.5)


def _single_title(columns):
    """The title of the one column that is drawn, or "Value" for several."""
    return _title(columns[0]) if len(columns) == 1 else "Value"


def _y_span(arrays):
    flat = np.concatenate([np.asarray(a, float).ravel() for a in arrays])
    return flat[np.isfinite(flat)]


def _line(p, ax, ay, x0, y0, x1, y1):
    p.drawLine(QPointF(_px(ax, x0), _px(ay, y0)), QPointF(_px(ax, x1), _px(ay, y1)))


# Box and Grouped Box

def box_stats(values, rule="tukey"):
    """Quartiles by linear interpolation. Tukey whiskers end at the most extreme values within 1.5 IQR of the
    quartiles, and the values past a whisker are the outliers."""
    v = _clean(values)
    if not v.size:
        return None
    q1, median, q3 = (float(q) for q in np.percentile(v, (25, 50, 75)))
    if rule == "minmax":
        low, high = float(v.min()), float(v.max())
    elif rule == "p5_95":
        low, high = (float(q) for q in np.percentile(v, (5, 95)))
    else:
        iqr = q3 - q1
        inside = v[(v >= q1 - 1.5 * iqr) & (v <= q3 + 1.5 * iqr)]
        low, high = float(inside.min()), float(inside.max())
    return {"n": int(v.size), "mean": float(v.mean()), "q1": q1, "median": median, "q3": q3,
            "low": low, "high": high, "outliers": np.sort(v[(v < low) | (v > high)])}


def _box_values(boxes):
    return _y_span([[b["stats"][k] for k in ("low", "high", "q1", "q3")] + list(b["stats"]["outliers"])
                    for b in boxes])


def _inputs_numeric(columns):
    return _y_columns(columns)


def _inputs_first(columns):
    return _y_columns(columns)[:1]


def _inputs_xy(columns):
    """An X column and a Y column, or two Y columns."""
    pool = [c for c in columns if c.is_numeric and c.role in ("X", "Y")]
    xs, ys = ([c for c in pool if c.role == role] for role in ("X", "Y"))
    if xs and ys:
        return [xs[0], ys[0]]
    return pool[:2] if len(pool) >= 2 else []


def _inputs_grouped(columns):
    label = next((c for c in columns if c.role == "Label"), None)
    ys = _y_columns(columns)
    return [label] + ys if label is not None and ys else []


def _prepare_box(spec, columns):
    o = _options(spec, BOX_OPTIONS, BOX_ROWS)
    groups = _group_data(columns)
    data = PlotData(titles=("", _single_title([c for c, _ in groups])), picked=spec.get("colors"))
    boxes = [{"x": i + 1.0, "w": o["box_width"] / 100, "color": _color(data, i, c),
              "stats": box_stats(v, o["whisker"])} for i, (c, v) in enumerate(groups)]
    data.x_labels = (np.arange(1, len(groups) + 1), [c.name for c, _ in groups])
    data.extents = (_category_extent(len(groups)), _box_values(boxes))
    data.geometry = (boxes, o)
    return data


def _prepare_grouped_box(spec, columns):
    o = _options(spec, BOX_OPTIONS, BOX_ROWS)
    label, ys = columns[0], columns[1:]
    rows = min(len(label.values), *(len(c.values) for c in ys))
    names = _labels_text(label.values[:rows])
    categories = list(dict.fromkeys(n for n in names if n))
    if not categories:
        raise ValueError("No nonempty labels to group by.")
    names = np.array(names)
    width = o["box_width"] / 100 / len(ys)
    data = PlotData(picked=spec.get("colors"))
    colors = [_color(data, j, c) for j, c in enumerate(ys)]
    boxes, drawn = [], set()
    for i, category in enumerate(categories):
        for j, c in enumerate(ys):
            stats = box_stats(c.values[:rows][names == category], o["whisker"])
            if stats is not None:
                drawn.add(j)
                boxes.append({"x": i + 1.0 + (j - (len(ys) - 1) / 2) * width, "w": width, "color": colors[j],
                              "stats": stats})
    if not boxes:
        raise ValueError("No numeric values to plot.")
    data.titles = (_title(label), _single_title([c for j, c in enumerate(ys) if j in drawn]))
    data.x_labels = (np.arange(1, len(categories) + 1), categories)
    data.extents = (_category_extent(len(categories)), _box_values(boxes))
    data.geometry = (boxes, o)
    for j, c in enumerate(ys):
        # An empty series gives the legend its row and swatch without drawing anything.
        data.add(c.name, [np.nan], [np.nan], "scatter", {"color": colors[j], "marker": "square",
                                                         "marker_fill": "light"})
    return data


def _draw_boxes(p, scene, geometry):
    boxes, o = geometry
    ax, ay = scene.axes["x"], scene.axes["y"]
    for b in boxes:
        s, color = b["stats"], b["color"]
        left, right = _px(ax, b["x"] - b["w"] / 2), _px(ax, b["x"] + b["w"] / 2)
        cx = _px(ax, b["x"])
        q1, q3, median, low, high = (_px(ay, s[k]) for k in ("q1", "q3", "median", "low", "high"))
        cap = abs(right - left) / 4
        p.setPen(make_pen(color, 0.5))
        p.drawLine(QPointF(cx, q3), QPointF(cx, high))
        p.drawLine(QPointF(cx, q1), QPointF(cx, low))
        p.drawLine(QPointF(cx - cap, high), QPointF(cx + cap, high))
        p.drawLine(QPointF(cx - cap, low), QPointF(cx + cap, low))
        p.setBrush(make_brush(color, 0.3))
        p.drawRect(QRectF(min(left, right), min(q1, q3), abs(right - left), abs(q1 - q3)))
        p.setPen(make_pen(color, 1.5))
        p.drawLine(QPointF(left, median), QPointF(right, median))
        if o["show_mean"]:
            draw_markers(p, [cx], [_px(ay, s["mean"])], "diamond", 7, color, "white")
        if len(s["outliers"]):
            draw_markers(p, [cx] * len(s["outliers"]), ay.pos(s["outliers"]), "circle", 6, color, "none")


# Violin

def violin_density(values, bandwidth=1.0, points=100):
    """(grid, density) of a Gaussian kernel estimate over the data range. The bandwidth is a multiple of Scott's
    rule. None when the values do not vary."""
    v = _clean(values)
    if v.size < 2 or v.min() == v.max():
        return None
    try:
        kde = sps.gaussian_kde(v)
    except np.linalg.LinAlgError:
        return None
    kde.set_bandwidth(kde.factor * max(float(bandwidth), 0.05))
    grid = np.linspace(v.min(), v.max(), int(points))
    return grid, kde(grid)


def _prepare_violin(spec, columns):
    o = _options(spec, VIOLIN_OPTIONS, VIOLIN_ROWS)
    groups = _group_data(columns)
    data = PlotData(titles=("", _single_title([c for c, _ in groups])), picked=spec.get("colors"))
    shapes = []
    for i, (c, v) in enumerate(groups):
        q1, median, q3 = (float(q) for q in np.percentile(v, (25, 50, 75)))
        shape = violin_density(v, o["bandwidth"])
        if shape is not None:
            shape = (shape[0], shape[1] / shape[1].max())
        shapes.append({"x": i + 1.0, "color": _color(data, i, c), "shape": shape, "value": float(v[0]),
                       "q1": q1, "median": median, "q3": q3})
    data.x_labels = (np.arange(1, len(groups) + 1), [c.name for c, _ in groups])
    data.extents = (_category_extent(len(groups)), _y_span([v for _, v in groups]))
    data.geometry = (shapes, o)
    return data


def _draw_violins(p, scene, geometry):
    shapes, o = geometry
    ax, ay = scene.axes["x"], scene.axes["y"]
    half = o["violin_width"] / 200
    for s in shapes:
        color, cx = s["color"], _px(ax, s["x"])
        p.setPen(make_pen(color, 0.5))
        if s["shape"] is None:
            p.drawLine(QPointF(_px(ax, s["x"] - half), _px(ay, s["value"])),
                       QPointF(_px(ax, s["x"] + half), _px(ay, s["value"])))
            continue
        grid, density = s["shape"]
        ys = ay.pos(grid)
        right = ax.pos(s["x"] + density * half)
        left = ax.pos(s["x"] - density * half)
        points = [QPointF(x, y) for x, y in zip(right, ys)] + [QPointF(x, y) for x, y in zip(left[::-1], ys[::-1])]
        p.setBrush(make_brush(color, 0.3))
        p.drawPolygon(QPolygonF(points))
        if o["inner"] == "box":
            q1, q3 = _px(ay, s["q1"]), _px(ay, s["q3"])
            p.setBrush(make_brush(color, 1.0))
            p.drawRect(QRectF(cx - 2.5, min(q1, q3), 5, abs(q1 - q3)))
            draw_markers(p, [cx], [_px(ay, s["median"])], "circle", 5, "#FFFFFF")


# Histogram

def histogram_bins(values, bins=10):
    """(counts, edges) over equal-width bins that span the data."""
    v = _clean(values)
    lo, hi = float(v.min()), float(v.max())
    if lo == hi:
        lo, hi = lo - 0.5, hi + 0.5
    return np.histogram(v, bins=kinds.number(bins, 10, 1, MAX_BINS, integer=True), range=(lo, hi))


def _prepare_histogram(spec, columns):
    o = _options(spec, HISTOGRAM_OPTIONS, HISTOGRAM_ROWS)
    v = _clean(columns[0].values)
    if not v.size:
        raise ValueError("No numeric values to plot.")
    counts, edges = histogram_bins(v, o["bins"])
    if o["y"] == "percent":
        heights, title = counts * (100.0 / v.size), "Percent (%)"
    elif o["y"] == "density":
        heights, title = counts / (v.size * np.diff(edges)), "Density"
    else:
        heights, title = counts.astype(float), "Count"
    data = PlotData(titles=(_title(columns[0]), title), picked=spec.get("colors"))
    data.extents = ((edges[0], edges[-1]), ())
    # Touching columns make a histogram, so the bar width fills the whole bin.
    data.add(title, (edges[:-1] + edges[1:]) / 2, heights, "column", {"color": PALETTE[0], "bar_width": 100},
             key=columns[0].id)
    return data


# Strip

def _prepare_strip(spec, columns):
    o = _options(spec, STRIP_OPTIONS, STRIP_ROWS)
    groups = _group_data(columns)
    data = PlotData(titles=("", _single_title([c for c, _ in groups])), picked=spec.get("colors"))
    data.x_labels = (np.arange(1, len(groups) + 1), [c.name for c, _ in groups])
    data.extents = (_category_extent(len(groups)), ())
    means = []
    for i, (c, v) in enumerate(groups):
        # A fixed seed keeps the points where they were on every redraw.
        offsets = (np.random.default_rng(i).random(v.size) - 0.5) * o["jitter"] / 100
        color = _color(data, i, c)
        data.add(c.name, i + 1 + offsets, v, "scatter",
                 {"color": color, "marker": "circle", "markersize": 7, "marker_fill": "light"})
        means.append((i + 1.0, float(v.mean()), color))
    data.geometry = (means, o)
    return data


def _draw_strip(p, scene, geometry):
    means, o = geometry
    if not o["show_mean"]:
        return
    ax, ay = scene.axes["x"], scene.axes["y"]
    for x, mean, color in means:
        p.setPen(make_pen(color, 1.5))
        _line(p, ax, ay, x - 0.3, mean, x + 0.3, mean)


# Interval Plot

def interval_stats(values, interval="ci", level=95.0):
    """(mean, low, high). The CI is the t interval of the mean; SE and SD give mean +- 1 SE or 1 SD. The bounds are
    NaN for one value, because its spread is undefined."""
    v = _clean(values)
    n = v.size
    mean = float(v.mean())
    sd = float(v.std(ddof=1)) if n > 1 else math.nan
    if interval == "sd":
        half = sd
    elif interval == "se":
        half = sd / math.sqrt(n) if n > 1 else math.nan
    else:
        half = sps.t.ppf(0.5 + level / 200, n - 1) * sd / math.sqrt(n) if n > 1 else math.nan
    return mean, mean - half, mean + half


def _prepare_interval(spec, columns):
    o = _options(spec, INTERVAL_OPTIONS, INTERVAL_ROWS)
    groups = _group_data(columns)
    data = PlotData(titles=("", _single_title([c for c, _ in groups])), picked=spec.get("colors"))
    points = [(i + 1.0, *interval_stats(v, o["interval"], o["level"]), _color(data, i, c))
              for i, (c, v) in enumerate(groups)]
    data.x_labels = (np.arange(1, len(groups) + 1), [c.name for c, _ in groups])
    data.extents = (_category_extent(len(groups)), _y_span([p[1:4] for p in points]))
    data.geometry = points
    return data


def _draw_interval(p, scene, points):
    ax, ay = scene.axes["x"], scene.axes["y"]
    for x, mean, low, high, color in points:
        p.setPen(make_pen(color, 1.5))
        if math.isfinite(low) and math.isfinite(high):
            _line(p, ax, ay, x, low, x, high)
            cx, cap = _px(ax, x), 5
            for value in (low, high):
                p.drawLine(QPointF(cx - cap, _px(ay, value)), QPointF(cx + cap, _px(ay, value)))
        draw_markers(p, [_px(ax, x)], [_px(ay, mean)], "circle", 9, color)


# Q-Q Plot

def qq_points(values):
    """(theoretical normal quantiles, sorted values), with plotting positions (i - 0.5) / n."""
    v = np.sort(_clean(values))
    return sps.norm.ppf((np.arange(1, v.size + 1) - 0.5) / v.size), v


def _prepare_qq(spec, columns):
    o = _options(spec, QQ_OPTIONS, QQ_ROWS)
    theory, v = qq_points(columns[0].values)
    if v.size < 3:
        raise ValueError("Needs at least three values.")
    data = PlotData(titles=("Theoretical quantiles (normal)", _title(columns[0])), picked=spec.get("colors"))
    data.add(columns[0].name, theory, v, "scatter",
             {"color": PALETTE[0], "marker": "circle", "marker_fill": "light"}, key=columns[0].id)
    if o["line"]:
        # The line through the quartiles resists outliers, unlike a least-squares line.
        q1, q3 = np.percentile(v, (25, 75))
        z1, z3 = sps.norm.ppf((0.25, 0.75))
        slope = (q3 - q1) / (z3 - z1)
        ends = np.array([theory[0], theory[-1]])
        data.add("Reference", ends, q1 + slope * (ends - z1), "line", {"color": LIMIT_COLOR, "linewidth": 1.0},
                 key="reference")
    return data


# Control Chart

def control_limits(values, estimate="moving_range", sigma=3.0):
    """(center, lower, upper) of an individuals chart. Sigma comes from the mean moving range divided by d2 (1.128),
    or from the sample standard deviation. A missing value stays in its row: the moving range skips the two
    differences that touch it, so no range spans a gap."""
    v = np.asarray(values, float)
    v = np.where(np.isfinite(v), v, np.nan)
    center = float(np.nanmean(v))
    if estimate == "std":
        s = float(np.nanstd(v, ddof=1))
    else:
        moves = np.abs(np.diff(v))
        moves = moves[np.isfinite(moves)]
        if not moves.size:
            raise ValueError("Needs two values in neighboring rows.")
        s = float(moves.mean()) / D2_PAIR
    return center, center - sigma * s, center + sigma * s


def _prepare_control(spec, columns):
    o = _options(spec, CONTROL_OPTIONS, CONTROL_ROWS)
    raw = np.asarray(columns[0].values, float)
    v = np.where(np.isfinite(raw), raw, np.nan)
    present = np.flatnonzero(np.isfinite(v))
    if present.size < 2:
        raise ValueError("Needs at least two values.")
    center, lower, upper = control_limits(v, o["estimate"], o["sigma"])
    # The observation number is the sheet row, so a missing value leaves a gap instead of renumbering the rest.
    x = np.arange(1, v.size + 1, dtype=float)
    ends = [float(present[0] + 1), float(present[-1] + 1)]
    data = PlotData(titles=("Observation", _title(columns[0])), picked=spec.get("colors"))
    data.add(columns[0].name, x, v, "line+symbol",
             {"color": PALETTE[0], "marker": "circle", "marker_fill": "light"}, key=columns[0].id)
    data.add("Center line", ends, [center] * 2, "line", {"color": CENTER_COLOR, "linewidth": 1.0}, key="center")
    limit_color = data.color("limits", "Limits", LIMIT_COLOR)
    data.add("Lower limit", ends, [lower] * 2, "line", {"color": limit_color, "dash": "dash", "linewidth": 1.0})
    data.add("Upper limit", ends, [upper] * 2, "line", {"color": limit_color, "dash": "dash", "linewidth": 1.0})
    data.geometry = (x, v, center, lower, upper)
    return data


def limit_decimals(*values):
    """Decimal places that give the largest magnitude of the values four significant digits. The limit labels
    share them, so the three numbers line up."""
    largest = max((abs(v) for v in values if np.isfinite(v)), default=0.0)
    if largest == 0:
        return 3
    return max(0, 3 - math.floor(math.log10(largest)))


def _draw_control(p, scene, geometry):
    x, v, center, lower, upper = geometry
    ax, ay, frame = scene.axes["x"], scene.axes["y"], scene.frame
    limit_color = scene.statistical.shown("limits", LIMIT_COLOR)
    center_color = scene.statistical.shown("center", CENTER_COLOR)
    out = (v < lower) | (v > upper)
    if out.any():
        draw_markers(p, ax.pos(x[out]), ay.pos(v[out]), "circle", 9, limit_color)
    text = scene.eff["text"]
    decimals = limit_decimals(upper, center, lower)
    for name, value, color in (("UCL", upper, limit_color), ("CL", center, center_color), ("LCL", lower, limit_color)):
        TextItem(f"{name} = {value:.{decimals}f}", frame.right() - 4, _px(ay, value) - 2, text["tick_pt"], "br",
                 family=text["family"], color=color).draw(p)


# 2D Kernel Density

KDE_REACH = 3.0
POINT_COLOR = "#A0A0A0"
# draw_contour puts its lowest line at a tenth of the range above the minimum, and the minimum here is 0.
KDE_LOWEST_LEVEL = 0.1


def kde2d_grid(x, y, bandwidth=1.0, size=80):
    """(gx, gy, z) with z[i, j] the density at (gx[i], gy[j]). The grid reaches KDE_REACH kernel standard
    deviations past the data on each axis, so the density at its edge is far below the lowest contour level and
    every contour closes inside the grid."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    if x.size < 3 or np.ptp(x) == 0 or np.ptp(y) == 0:
        raise ValueError("Needs at least three points that vary in both columns.")
    try:
        kde = sps.gaussian_kde(np.vstack([x, y]))
    except np.linalg.LinAlgError:
        raise ValueError("Needs two columns that do not lie on one line.") from None
    kde.set_bandwidth(kde.factor * max(float(bandwidth), 0.05))
    reach_x, reach_y = KDE_REACH * np.sqrt(np.diag(kde.covariance))
    gx = np.linspace(x.min() - reach_x, x.max() + reach_x, size)
    gy = np.linspace(y.min() - reach_y, y.max() + reach_y, size)
    mx, my = np.meshgrid(gx, gy, indexing="ij")
    return gx, gy, kde(np.vstack([mx.ravel(), my.ravel()])).reshape(size, size)


def kde_extents(pairs, gx, gy, z):
    """The axis range: the points and the lowest contour, one grid step wider. The far edge of the grid would
    leave a wide empty margin around the contours."""
    inside = z >= KDE_LOWEST_LEVEL * z.max()
    ix, iy = np.flatnonzero(inside.any(axis=1)), np.flatnonzero(inside.any(axis=0))
    x0, x1 = gx[max(ix[0] - 1, 0)], gx[min(ix[-1] + 1, len(gx) - 1)]
    y0, y1 = gy[max(iy[0] - 1, 0)], gy[min(iy[-1] + 1, len(gy) - 1)]
    return ((min(x0, pairs[:, 0].min()), max(x1, pairs[:, 0].max())),
            (min(y0, pairs[:, 1].min()), max(y1, pairs[:, 1].max())))


def _grid_triangles(size):
    i, j = np.meshgrid(np.arange(size - 1), np.arange(size - 1), indexing="ij")
    a = (i * size + j).ravel()
    b, c = a + size, a + 1
    return np.concatenate([np.column_stack([a, b, c]), np.column_stack([b, b + 1, c])])


def _prepare_kde(spec, columns):
    o = _options(spec, KDE_OPTIONS, KDE_ROWS)
    n = min(len(columns[0].values), len(columns[1].values))
    pairs = np.column_stack([columns[0].values[:n], columns[1].values[:n]])
    pairs = pairs[np.isfinite(pairs).all(axis=1)]
    gx, gy, z = kde2d_grid(pairs[:, 0], pairs[:, 1], o["bandwidth"])
    mx, my = np.meshgrid(gx, gy, indexing="ij")
    data = PlotData(titles=(_title(columns[0]), _title(columns[1])), picked=spec.get("colors"))
    if o["show_points"]:
        data.color("points", "Points", POINT_COLOR)
    data.extents = kde_extents(pairs, gx, gy, z)
    # The tails fall to 1e-50 and below, which would print as the low end of the density key.
    z = np.where(z < 1e-3 * z.max(), 0.0, z)
    data.geometry = (pairs, np.column_stack([mx.ravel(), my.ravel()]), z.ravel(), _grid_triangles(len(gx)), o)
    return data


def _draw_kde(p, scene, geometry):
    pairs, xy, z, triangles, o = geometry
    if o["show_points"]:
        draw_markers(p, scene.axes["x"].pos(pairs[:, 0]), scene.axes["y"].pos(pairs[:, 1]), "circle", 4,
                     scene.statistical.shown("points", POINT_COLOR))
    # The key of `draw_contour` stands inside the frame, over the data. A stand-in frame far to the right sends that
    # key outside the clip, and the color bar of the kinds package draws the key beside the frame instead.
    far = scene.frame.translated(1e5, 0)
    draw_contour(p, SimpleNamespace(frame=far, axes=scene.axes, eff=scene.eff), xy, z, triangles, "Density")
    if z.max() > z.min():
        kinds.draw_color_bar(p, scene, float(z.min()), float(z.max()), "Density")


# Registration

def _register(kind, needs, inputs, prepare, draw, options, rows, title, legend=False, color_scale=False):
    kinds.register(kinds.PlotKind(kind, needs, inputs, prepare, draw, legend=legend, options=dict(options),
                                  sections=kinds.properties_section(title, options, rows), rows=rows,
                                  color_scale=color_scale))


def _no_draw(p, scene, geometry):
    """Kinds made of ordinary series have nothing more to paint."""


_register("box-plot", "Needs a Y column.", _inputs_numeric, _prepare_box, _draw_boxes, BOX_OPTIONS, BOX_ROWS, "Box")
_register("grouped-box", "Needs a Label column and a Y column.", _inputs_grouped, _prepare_grouped_box, _draw_boxes,
          BOX_OPTIONS, BOX_ROWS, "Grouped Box", legend=True)
_register("violin", "Needs a Y column.", _inputs_numeric, _prepare_violin, _draw_violins, VIOLIN_OPTIONS,
          VIOLIN_ROWS, "Violin")
_register("histogram", "Needs a Y column.", _inputs_first, _prepare_histogram, _no_draw, HISTOGRAM_OPTIONS,
          HISTOGRAM_ROWS, "Histogram")
_register("strip", "Needs a Y column.", _inputs_numeric, _prepare_strip, _draw_strip, STRIP_OPTIONS, STRIP_ROWS, "Strip")
_register("interval", "Needs a Y column.", _inputs_numeric, _prepare_interval, _draw_interval, INTERVAL_OPTIONS,
          INTERVAL_ROWS, "Interval Plot")
_register("qq-plot", "Needs a Y column.", _inputs_first, _prepare_qq, _no_draw, QQ_OPTIONS, QQ_ROWS, "Q-Q Plot")
_register("control-chart", "Needs a Y column.", _inputs_first, _prepare_control, _draw_control, CONTROL_OPTIONS,
          CONTROL_ROWS, "Control Chart")
_register("kde-2d", "Needs X and Y columns, or two Y columns.", _inputs_xy, _prepare_kde, _draw_kde, KDE_OPTIONS,
          KDE_ROWS, "2D Kernel Density", color_scale=True)
