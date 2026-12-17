"""Analysis picker: every analysis as a tile with a small picture, grouped like the Analyze and Statistics menus.

AnalysisPicker(window)      Non-modal dialog. A click on a tile shows it larger on the right, calculated from the
                            current data when there is any; Start (or a double click) opens it in the ANALYSIS panel,
                            where it is set up in steps.
thumbnail(op, size)         The picture of one analysis: the analysis run on built-in sample data, cached.
picture(op, chosen, ...)    Draw an input and what the analysis makes of it into a pixmap.

A picture is a real calculation, so it shows what the analysis does without a drawing kept for each one. An
analysis that only makes a table shows the first rows of that table.
"""

import logging
from dataclasses import dataclass, field as dataclass_field, replace

import numpy as np
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRectF, QSize, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen, QPixmap, QUndoStack
from PySide6.QtWidgets import (
    QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QScrollArea,
    QSizePolicy, QStackedWidget, QToolButton, QVBoxLayout, QWidget,
)

from xyplane.model import Book, Folder, Project
from xyplane.ui import analysis_samples, numbers, theme
from xyplane.plot.data import ColumnIndex
from xyplane.ui.analysis_core import (
    AnalysisError, check_inputs, name_record, new_record, resolve_inputs, run_op, store,
)
from xyplane.ui.analysis_ops import OPS, SUBMENUS
from xyplane.ui.kit import accent_button, accent_window_frame, chip_button, push_button, slim_scroll_bar
# The category rows look like those of the Plot picker.
from xyplane.ui.picker import _CategoryDelegate

log = logging.getLogger(__name__)

TILE_SIZE = QSize(124, 116)
THUMB_SIZE = QSize(108, 68)
PREVIEW_SIZE = QSize(300, 300)
CATEGORY_WIDTH = 188
SIDE_WIDTH = 336
GRID_COLUMNS = 4
INPUT_COLOR = "#9AA5B1"
RESULT_COLOR = "#E53935"
MENUS = ("Analyze", "Statistics", "DOE", "Reliability")

_thumbs = {}


def category_of(op):
    """The name of the list entry an analysis sits under: its submenu, with the menu for menus past Analyze."""
    menu, group = op.menu
    if group is None:
        return menu
    return group if menu == "Analyze" else f"{menu}: {group}"


def categories():
    """Category names in menu order, each with its analyses."""
    out = {}
    for menu in MENUS:
        for group in SUBMENUS.get(menu, ()):
            if group != "Recent":
                out.setdefault(group if menu == "Analyze" else f"{menu}: {group}", [])
    for op in OPS.values():
        out.setdefault(category_of(op), []).append(op)
    return {name: ops for name, ops in out.items() if ops}


def calculate(project, op, chosen, params=None):
    """Run the analysis with its defaults and `params` over them. Returns the Result, or None."""
    try:
        check_inputs(op, chosen)
        return run_op(project, op, chosen, op.resolve(dict(params or {})))
    except (AnalysisError, ValueError, ArithmeticError, IndexError, KeyError, TypeError):
        return None
    except Exception:
        log.debug("picture of %s failed", op.id, exc_info=True)
        return None



def thumbnail(op, size=THUMB_SIZE):
    """The picture of `op` on sample data. It is made once per analysis and size."""
    key = (op.id, size.width(), size.height())
    if key not in _thumbs:
        chosen, result, show = {}, None, ()
        sample = analysis_samples.build(op)
        if sample is not None:
            chosen, show = sample.chosen, sample.show
            result = calculate(sample.project, op, chosen, sample.params)
        _thumbs[key] = picture(op, chosen, result, size, show)
    return _thumbs[key]


# Drawing
#
# A set to draw is (x, y, kind). kind: "input" gray line; "line" and "area" red lines; "dots" red markers;
# "bars" red columns.

# Table columns that only number the rows say little, so they come after the values.
_INDEX_NAMES = ("Peak", "Row", "Step", "Run", "Index", "Leaf Order")
# Factor-design columns that are not a factor.
_NOT_FACTORS = ("Run order", "Response")
_DOT_LIMIT = 12
_DOT_INPUT = 120
# Their tables are the result; a curve drawn from two of their columns would mean nothing.
_TABLE_ONLY = ("stats.hcluster", "stats.kmeans")


def _floats(values):
    try:
        return np.asarray(values, dtype=float)
    except (TypeError, ValueError):
        return None


def _input_sets(op, chosen):
    """Every numeric input column as a gray line: against the chosen X, or the row number."""
    x_col = chosen.get("x") if getattr(chosen.get("x"), "is_numeric", False) else None
    if op.id == "curve.trace":
        cols = chosen.get("cols") or []
        if len(cols) >= 2:
            a, b = _floats(cols[0].values), _floats(cols[1].values)
            if a is not None and b is not None:
                n = min(len(a), len(b))
                return [(a[:n], b[:n], "input")]
    out = []
    for key, value in chosen.items():
        if key in ("rx", "ry"):
            continue
        for col in value if isinstance(value, list) else [value]:
            if col is None or not getattr(col, "is_numeric", False) or (key == "x" and x_col is not None):
                continue
            y = _floats(col.values)
            if y is None:
                continue
            x = _floats(x_col.values)[:len(y)] if x_col is not None else np.arange(1, len(y) + 1, dtype=float)
            n = min(len(x), len(y))
            out.append((x[:n], y[:n], "input"))
    return out


def _table_map(result):
    out = {}
    for name, values in getattr(result, "tables", None) or []:
        out.setdefault(str(name), values)
    return out


def _log(values, scale):
    if scale != "log10":
        return values
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(values > 0, np.log10(np.where(values > 0, values, 1.0)), np.nan)


def _graph_sets(result):
    """The series the result's own graph would draw, or None when it has none this picture can draw."""
    graph = getattr(result, "graph", None)
    if not graph:
        return None
    table = _table_map(result)
    out = []
    stat = graph.get("stat_plot")
    if stat and not graph.get("series"):
        names = [n for n in stat.get("columns") or [] if n in table]
        kind = stat.get("kind")
        if kind == "effects-pareto" and "Absolute Effect" in table:
            y = _floats(table["Absolute Effect"])
            if y is not None and len(y):
                out.append((np.arange(1, len(y) + 1, dtype=float), y, "bars"))
        elif kind in ("pca-scree", "pca-scores", "biplot") and len(names) >= 2:
            x, y = _floats(table[names[0]]), _floats(table[names[1]])
            if x is not None and y is not None:
                n = min(len(x), len(y))
                out.append((x[:n], y[:n], "line" if kind == "pca-scree" else "dots"))
        return out or None
    for s in graph.get("series") or []:
        if (s.get("style") or {}).get("dash"):
            continue
        x, y = _floats(table.get(s.get("x"), ())), _floats(table.get(s.get("y"), ()))
        if x is None or y is None or not len(x) or not len(y):
            continue
        n = min(len(x), len(y))
        x, y = _log(x[:n], graph.get("x_scale")), _log(y[:n], graph.get("y_scale"))
        out.append((x, y, "dots" if s.get("kind") == "scatter" else "line"))
    return out or None


def _curve_sets(result, base):
    """The result curves. A curve a graph would not show still counts when no curve is meant for the graph."""
    curves = getattr(result, "curves", None) or []
    shown = [c for c in curves if c.plot] or list(curves)
    out = []
    for curve in shown:
        y = _floats(curve.y)
        if y is None or not len(y):
            continue
        if curve.x is not None:
            x = _floats(curve.x)
        elif base:
            x = base[0][0][:len(y)]
        else:
            x = np.arange(1, len(y) + 1, dtype=float)
        n = min(len(x), len(y))
        # A short curve with its own X is a set of marked points, such as peak centers.
        kind = "dots" if curve.x is not None and n < _DOT_LIMIT else curve.kind
        out.append((x[:n], y[:n], kind))
    return out or None


def _ordered_columns(result, show):
    """The result table columns: those of `show` first, then the rest with row-number columns last."""
    cols = [(str(n), v) for n, v in getattr(result, "tables", None) or []]
    named = [next(c for c in cols if c[0] == n) for n in show if any(c[0] == n for c in cols)]
    rest = [c for c in cols if c not in named]
    rest = [c for c in rest if c[0] not in _INDEX_NAMES] + [c for c in rest if c[0] in _INDEX_NAMES]
    return named + rest


def _table_sets(columns, show):
    """The first two columns of `show` as a curve when both are numbers, such as Frequency and Amplitude."""
    # A column that only numbers the rows is no axis.
    columns = [c for c in columns if c[0] not in _INDEX_NAMES]
    if len(columns) >= 3 and (len(show) == 3 or (not show and len(columns) == 3)):
        heat = _heat_sets(columns[:3])
        if heat is not None:
            return heat
    if len(show) < 2 or len(columns) < 2:
        return None
    x, y = _floats(columns[0][1]), _floats(columns[1][1])
    if x is None or y is None:
        return None
    n = min(len(x), len(y))
    x, y = x[:n], y[:n]
    if np.count_nonzero(np.isfinite(x) & np.isfinite(y)) < 3:
        return None
    if columns[1][0] == "Count":
        kind = "bars"
    else:
        kind = "line" if n >= _DOT_LIMIT else "dots"
    return [(x, y, kind)]


def _heat_sets(columns):
    """Three numeric columns on a grid (X, Y, value) as colored cells."""
    arrays = [_floats(v) for _, v in columns]
    if any(a is None for a in arrays) or len({len(a) for a in arrays}) != 1:
        return None
    x, y, z = arrays
    good = np.isfinite(x) & np.isfinite(y) & np.isfinite(z)
    if np.count_nonzero(good) < 9 or len(np.unique(x[good])) < 3 or len(np.unique(y[good])) < 3:
        return None
    # Rows of a grid cover most of the X by Y combinations; a curve with a second value does not.
    if good.sum() < 0.8 * len(np.unique(x[good])) * len(np.unique(y[good])):
        return None
    return [(x[good], y[good], "heat", z[good])]


def design_params(op, params=None):
    """The settings a design is drawn with: `params` when given, else the example settings of the analysis."""
    return analysis_samples.make_params(op) if params is None else params


def _design_plot(op, params=None):
    """(names, values) of the first three factors of the design the analysis would make, or None."""
    from xyplane.ui import doe_ops
    try:
        made = doe_ops.make_design(op, op.resolve(design_params(op, params)), None)
    except Exception:
        return None
    factors = [c for c in made.columns if c.name not in _NOT_FACTORS and c.is_numeric][:3]
    if len(factors) < 2:
        return None
    return [c.name for c in factors], [_floats(c.values) for c in factors]


def _design_runs(op, params=None):
    """The number of runs of the design, or None when the settings cannot make one."""
    from xyplane.ui import doe_ops
    try:
        made = doe_ops.make_design(op, op.resolve(design_params(op, params)), None)
    except Exception:
        return None
    return len(made.columns[0].values) if made.columns else 0


def design_note(op, params=None):
    """What the picture of a design shows, such as "15 runs. Temperature is across, Pressure is up." """
    plot = _design_plot(op, params)
    if plot is None:
        if _design_runs(op, params) is not None:
            return "It is made as a new table on Apply. A picture needs two factors or more."
        return "This design cannot be made with these settings."
    names, values = plot
    text = f"{len(values[0])} runs. {names[0]} is across, {names[1]} is up."
    if len(names) > 2:
        text += f" {names[2]} is the marker."
    return text


def _draw_design(p, size, plot):
    """The runs of a design on its first two factors, with the factor names and the ends of their ranges.
    The third factor shows as the marker: hollow at its lowest level, filled at its highest, and beside the
    others so runs that share a place stay apart."""
    names, values = plot
    big = size.width() >= 200
    font = QFont(p.font())
    font.setPixelSize(11 if big else 8)
    p.setFont(font)
    fm = QFontMetrics(font)
    row = fm.height() + 2
    left = (max(fm.horizontalAdvance(_cell(v)) for v in (values[1].min(), values[1].max())) + 10) if big else 8
    area = QRectF(left, row, size.width() - left - 8, size.height() - 2 * row - 4)
    x, y = values[0], values[1]
    inner = 11
    x0, x1, y0, y1 = float(x.min()), float(x.max()), float(y.min()), float(y.max())

    def point(a, b):
        px = area.left() + inner + (a - x0) / ((x1 - x0) or 1.0) * (area.width() - 2 * inner)
        py = area.bottom() - inner - (b - y0) / ((y1 - y0) or 1.0) * (area.height() - 2 * inner)
        return QPointF(px, py)

    p.setPen(QPen(QColor(theme.LINE), 1))
    p.drawLine(area.bottomLeft(), area.bottomRight())
    p.drawLine(area.topLeft(), area.bottomLeft())
    levels = np.unique(values[2]) if len(values) > 2 else np.zeros(1)
    color = QColor(RESULT_COLOR)
    radius = 3.0 if big else 2.4
    step = 2 * radius + 1
    for i, (a, b) in enumerate(zip(x, y)):
        rank = int(np.searchsorted(levels, values[2][i])) if len(values) > 2 else 0
        spot = point(a, b)
        spot.setX(spot.x() + (rank - (len(levels) - 1) / 2) * step)
        fill = QColor(color)
        if len(levels) > 1:
            fill = QColor("#FFFFFF") if rank == 0 else QColor(color)
            if 0 < rank < len(levels) - 1:
                fill.setAlpha(110)
        p.setPen(QPen(color, 1.2))
        p.setBrush(fill)
        p.drawEllipse(spot, radius, radius)
    p.setBrush(Qt.NoBrush)
    p.setPen(QColor(theme.INK))
    p.drawText(QRectF(area.left(), 0, area.width(), row), Qt.AlignVCenter | Qt.AlignLeft,
               fm.elidedText(names[1], Qt.ElideRight, int(area.width())))
    foot = QRectF(area.left(), area.bottom() + 2, area.width(), row)
    if big:
        for v, align in ((x0, Qt.AlignLeft), (x1, Qt.AlignRight)):
            p.drawText(foot, Qt.AlignVCenter | align, _cell(v))
        p.drawText(QRectF(0, area.top(), left - 4, row), Qt.AlignVCenter | Qt.AlignRight, _cell(y1))
        p.drawText(QRectF(0, area.bottom() - row, left - 4, row), Qt.AlignVCenter | Qt.AlignRight, _cell(y0))
        room = area.width() - 2 * max(fm.horizontalAdvance(_cell(v)) for v in (x0, x1)) - 12
        p.drawText(QRectF(area.center().x() - room / 2, foot.top(), room, row), Qt.AlignCenter,
                   fm.elidedText(names[0], Qt.ElideRight, int(room)))
    else:
        p.drawText(foot, Qt.AlignVCenter | Qt.AlignRight, fm.elidedText(names[0], Qt.ElideRight, int(area.width())))


def _area_sets(result, inputs):
    """The part of the input under each X range the result integrates, filled."""
    if not inputs:
        return None
    table = _table_map(result)
    ranges = []
    if "Start X" in table and "End X" in table:
        ranges = list(zip(_floats(table["Start X"]), _floats(table["End X"])))
    elif "Item" in table and "Value" in table:
        items = dict(zip(table["Item"], table["Value"]))
        if "Area" in items and "X1" in items and "X2" in items:
            ranges = [(float(items["X1"]), float(items["X2"]))]
    x, y = inputs[0][0], inputs[0][1]
    out = []
    for lo, hi in ranges:
        keep = (x >= lo) & (x <= hi)
        if np.count_nonzero(keep) >= 2:
            out.append((x[keep], y[keep], "area"))
    return out or None

def _separate(inputs, results, by_row=False):
    """Whether the result needs its own axes: it lies elsewhere in X, or its Y is far larger or smaller.
    `by_row`: the input is drawn against its row number, so its X says nothing about the result's X."""
    ix = np.concatenate([s[0] for s in inputs])
    iy = np.concatenate([s[1] for s in inputs])
    rx = np.concatenate([s[0] for s in results])
    ix, iy, rx = ix[np.isfinite(ix)], iy[np.isfinite(iy)], rx[np.isfinite(rx)]
    if not (ix.size and iy.size and rx.size):
        return False
    lo, hi = max(ix.min(), rx.min()), min(ix.max(), rx.max())
    span = rx.max() - rx.min()
    if (hi - lo) < 0.5 * span if span > 0 else not ix.min() <= rx.min() <= ix.max():
        return True
    # Against row numbers, a result over a much narrower X (such as bins of the values) would be squeezed into a
    # corner. Against a real X, a narrow result such as a fit over the elastic part belongs on the input.
    if by_row and span > 0 and ix.max() > ix.min() and span < 0.25 * (ix.max() - ix.min()):
        return True
    lines = [s[1][np.isfinite(s[1])] for s in results if s[2] in ("line", "area") and len(s[1]) >= 3]
    lines = [v for v in lines if v.size]
    if not lines or iy.max() <= iy.min():
        return False
    ratio = (max(v.max() for v in lines) - min(v.min() for v in lines)) / (iy.max() - iy.min())
    return ratio > 4 or ratio < 0.25


def _mark_sets(result):
    """The highest point of a stress-strain curve, from the Item and Value table of a tensile test."""
    table = _table_map(result)
    if "Item" not in table or "Value" not in table:
        return None
    items = {str(k): v for k, v in zip(table["Item"], table["Value"])}
    x = next((v for k, v in items.items() if k.startswith("Strain at Tensile Strength")), None)
    y = next((v for k, v in items.items() if k.startswith("Tensile Strength")), None)
    if x is None or y is None:
        return None
    return [(np.array([float(x)]), np.array([float(y)]), "dots")]


def _yield_dot(result):
    """The yield point, where the offset line meets the curve, from the Item and Value table."""
    table = _table_map(result)
    items = {str(k): v for k, v in zip(table.get("Item", ()), table.get("Value", ()))}
    x = next((v for k, v in items.items() if k.startswith("Strain at Yield")), None)
    y = next((v for k, v in items.items() if k.startswith("Yield Strength")), None)
    if x is None or y is None:
        return []
    return [(np.array([float(x)]), np.array([float(y)]), "dots")]


def _row_based(result):
    """Whether every curve of the result is a value per row, which says little as a line."""
    curves = getattr(result, "curves", None) or []
    return bool(curves) and all(c.x is None for c in curves)


def _result_sets(chosen, result, inputs, columns, show):
    """(sets, alone): what to draw of the result, and whether it is drawn without the input."""
    graph = getattr(result, "graph", None) or {}
    sets = _graph_sets(result)
    if sets is not None:
        return sets, True
    if not graph.get("stat_plot"):
        sets = _area_sets(result, inputs) or _mark_sets(result)
        if sets is not None:
            return sets, False
        if not (show and chosen.get("x") is None and _row_based(result)):
            sets = _curve_sets(result, inputs)
            if sets is not None:
                sets = sets + _yield_dot(result)
    if sets is None:
        sets = _table_sets(columns, show)
    if sets is None:
        return None, False
    if any(s[2] == "heat" for s in sets):
        return sets, True
    return sets, bool(inputs) and _separate(inputs, sets, chosen.get("x") is None)

def picture(op, chosen, result, size, show=(), params=None):
    """A pixmap of the input (gray) and what the analysis makes of it (red).

    The result is drawn as its own graph does, else as its curves, else as a curve read from the table columns
    of `show`, else as a table. An analysis that makes a design draws the design of `params`, else of its example."""
    pixmap = QPixmap(size)
    pixmap.fill(QColor("#FFFFFF"))
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.Antialiasing)
    if op.make is not None:
        plot = _design_plot(op, params)
        _draw_design(p, size, plot) if plot else _draw_empty(p, size)
    elif result is None:
        _draw_empty(p, size)
    else:
        inputs = _input_sets(op, chosen)
        columns = _ordered_columns(result, show)
        if op.id == "calc.polygon" and inputs:
            x, y = inputs[0][0], inputs[0][1]
            _draw_sets(p, size, [(x, y, "shape")])
            p.end()
            return pixmap
        sets, alone = (None, False) if op.id in _TABLE_ONLY else _result_sets(chosen, result, inputs, columns, show)
        if sets is not None and inputs and not alone:
            _draw_zoomed(p, size, inputs + sets, (), picture_zoom(op, chosen, result, size, show))
        elif sets is not None:
            _draw_sets(p, size, sets if alone or not inputs else inputs + sets)
        elif columns:
            _draw_table(p, size, columns)
        elif inputs:
            _draw_sets(p, size, inputs)
        else:
            _draw_empty(p, size)
    p.end()
    return pixmap


ZOOM_SPAN = 0.08
ZOOM_MIN_WIDTH = 200
ZOOM_SIZE = (0.56, 0.5)


def zoom_window(inputs, results):
    """(x0, x1, y0, y1) of a close-up when the result covers a sliver of the input's X, else None.
    A fit over the first tenth of a percent of a long curve is a line on the axis without one."""
    if not inputs or not results:
        return None
    ix = np.concatenate([np.asarray(s[0], dtype=float) for s in inputs])
    rx = np.concatenate([np.asarray(s[0], dtype=float) for s in results])
    ix, rx = ix[np.isfinite(ix)], rx[np.isfinite(rx)]
    if ix.size < 2 or not rx.size:
        return None
    whole, span = ix.max() - ix.min(), rx.max() - rx.min()
    if whole <= 0 or span <= 0 or span >= ZOOM_SPAN * whole:
        return None
    # Further to the right than to the left, so the close-up reaches where the curve bends.
    lo, hi = max(ix.min(), rx.min() - span), min(ix.max(), rx.max() + 1.5 * span)
    # Close to the start, the close-up starts there too, so it shows where the curve begins.
    if lo - ix.min() < 2 * span:
        lo = ix.min()
    ys = []
    for x, y, *_ in inputs + results:
        x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
        keep = np.isfinite(x) & np.isfinite(y) & (x >= lo) & (x <= hi)
        ys.append(y[keep])
    ys = np.concatenate(ys)
    if not ys.size or ys.max() <= ys.min():
        return None
    pad = 0.05 * (ys.max() - ys.min())
    return float(lo), float(hi), float(ys.min() - pad), float(ys.max() + pad)


def picture_zoom(op, chosen, result, size, show=()):
    """The close-up window `picture` draws for this result, or None."""
    if size.width() < ZOOM_MIN_WIDTH or result is None or op.make is not None or op.id in _TABLE_ONLY:
        return None
    inputs = _input_sets(op, chosen)
    sets, alone = _result_sets(chosen, result, inputs, _ordered_columns(result, show), show)
    if sets is None or alone or not inputs:
        return None
    return zoom_window(inputs, sets)


def _inset_rect(size, sets, point):
    """The corner for the close-up that covers the fewest points of the sets."""
    w, h = round(size.width() * ZOOM_SIZE[0]), round(size.height() * ZOOM_SIZE[1])
    margin = 16
    corners = [QRectF(size.width() - margin - w, size.height() - margin - h, w, h),
               QRectF(size.width() - margin - w, margin, w, h),
               QRectF(margin + 8, size.height() - margin - h, w, h),
               QRectF(margin + 8, margin, w, h)]
    points = [point(a, b) for x, y, *_ in sets for a, b in zip(np.asarray(x, dtype=float), np.asarray(y, dtype=float))
              if np.isfinite(a) and np.isfinite(b)]
    return min(corners, key=lambda r: sum(r.contains(q) for q in points))


def _draw_zoomed(p, size, sets, marks, window):
    """The sets, and over them a close-up of `window` tied by lines to the part it enlarges."""
    point = _draw_sets(p, size, sets, marks)
    if window is None or point is None:
        return
    x0, x1, y0, y1 = window
    source = QRectF(point(x0, y1), point(x1, y0)).normalized()
    if source.width() < 6:
        source.adjust(-(6 - source.width()) / 2, 0, (6 - source.width()) / 2, 0)
    # The corner is chosen by the input alone, so the input picture and the result picture put it in one place.
    inset = _inset_rect(size, [s for s in sets if s[2] == "input"] or sets, point)
    accent = QColor(theme.ACCENT)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(accent, 1.0, Qt.DashLine))
    p.drawRect(source)
    soft = QColor(accent)
    soft.setAlpha(110)
    p.setPen(QPen(soft, 1.0))
    near = (source.topRight(), source.bottomRight()) if inset.left() >= source.right() else \
        (source.topLeft(), source.bottomLeft())
    p.drawLine(near[0], inset.topLeft() if inset.left() >= source.right() else inset.topRight())
    p.drawLine(near[1], inset.bottomLeft() if inset.left() >= source.right() else inset.bottomRight())
    close = QPixmap(inset.size().toSize())
    close.fill(QColor("#FFFFFF"))
    q = QPainter(close)
    q.setRenderHint(QPainter.Antialiasing)
    _draw_sets(q, close.size(), sets, marks, bounds=window)
    font = QFont(q.font())
    font.setPixelSize(10)
    q.setFont(font)
    q.setPen(QColor(theme.INK))
    q.drawText(QRectF(4, close.height() - 18, close.width() - 8, 16), Qt.AlignRight | Qt.AlignVCenter,
               f"Close-up: X {x0:.3g} to {x1:.3g}")
    q.end()
    p.drawPixmap(inset.topLeft(), close)
    # On the pixel grid, so the frame is one sharp line and not two pale ones.
    p.setPen(QPen(accent, 1.0))
    p.drawRect(inset.adjusted(0.5, 0.5, -0.5, -0.5))


def _step(values):
    """The usual distance between neighbouring distinct values."""
    steps = np.diff(np.unique(values[np.isfinite(values)]))
    return float(np.median(steps)) if steps.size else 1.0


def _draw_sets(p, size, sets, marks=(), bounds=None):
    """`marks`: ("band", x1, x2) or ("line", x) in the X of the sets, drawn behind them.
    `bounds`: (x0, x1, y0, y1) to draw instead of the whole of the sets. Returns the map from data to pixels."""
    xs = np.concatenate([np.asarray(s[0], dtype=float) for s in sets])
    ys = np.concatenate([np.asarray(s[1], dtype=float) for s in sets])
    good = np.isfinite(xs) & np.isfinite(ys)
    if bounds is not None:
        good &= (xs >= bounds[0]) & (xs <= bounds[1])
    if not good.any():
        _draw_empty(p, size)
        return None
    x0, x1 = float(xs[good].min()), float(xs[good].max())
    y0, y1 = float(ys[good].min()), float(ys[good].max())
    bar_width = 0.0
    cell = [0.0, 0.0]
    for x, y, kind, *_ in sets:
        if kind == "heat":
            cell = [_step(x), _step(y)]
        if kind == "bars":
            steps = np.diff(np.sort(x[np.isfinite(x)]))
            bar_width = max(bar_width, 0.8 * float(np.median(steps)) if steps.size and np.median(steps) > 0 else 0.8)
    if bar_width:
        x0, x1 = x0 - bar_width / 2, x1 + bar_width / 2
    x0, x1, y0, y1 = x0 - cell[0] / 2, x1 + cell[0] / 2, y0 - cell[1] / 2, y1 + cell[1] / 2
    if any(s[2] in ("bars", "area") for s in sets):
        y0, y1 = min(y0, 0.0), max(y1, 0.0)
    x1, y1 = (x1 if x1 > x0 else x0 + 1), (y1 if y1 > y0 else y0 + 1)
    # A lone point or a flat line sits in the middle of the frame, not on its edge.
    if x1 - x0 == 1 and xs[good].min() == xs[good].max():
        x0, x1 = x0 - 0.5, x1 - 0.5
    if y1 - y0 == 1 and ys[good].min() == ys[good].max() and not any(s[2] in ("bars", "area") for s in sets):
        y0, y1 = y0 - 0.5, y1 - 0.5
    if bounds is not None:
        x0, x1, y0, y1 = bounds
    pad = 10
    w, h = size.width() - 2 * pad, size.height() - 2 * pad

    def point(x, y):
        return QPointF(pad + (x - x0) / (x1 - x0) * w, pad + h - (y - y0) / (y1 - y0) * h)

    p.setPen(QPen(QColor(theme.LINE), 1))
    p.drawLine(QPointF(pad, pad + h), QPointF(pad + w, pad + h))
    p.drawLine(QPointF(pad, pad), QPointF(pad, pad + h))
    p.save()
    if bounds is not None:
        p.setClipRect(QRectF(pad, pad, w, h))
    for mark in marks:
        lo, hi = (mark[1], mark[2]) if mark[0] == "band" else (mark[1], mark[1])
        if hi < x0 or lo > x1:
            continue
        left, right = point(max(lo, x0), y0).x(), point(min(hi, x1), y0).x()
        if mark[0] == "band":
            band = QColor(theme.ACCENT)
            band.setAlpha(45)
            p.fillRect(QRectF(left, pad, max(right - left, 1.0), h), band)
        else:
            p.setPen(QPen(QColor(theme.ACCENT), 1.2, Qt.DashLine))
            p.drawLine(QPointF(left, pad), QPointF(left, pad + h))
    for x, y, kind, *more in sets:
        x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
        color = QColor(INPUT_COLOR if kind == "input" else RESULT_COLOR)
        keep = np.isfinite(x) & np.isfinite(y)
        if not keep.any():
            continue
        if kind == "heat":
            z = np.asarray(more[0], dtype=float)
            lo, hi = float(z.min()), float(z.max())
            pale, full = QColor("#FDECEA"), QColor(RESULT_COLOR)
            p.setPen(Qt.NoPen)
            for a, b, c in zip(x, y, z):
                t = (c - lo) / (hi - lo) if hi > lo else 1.0
                p.setBrush(QColor(*(round(u + (v - u) * t) for u, v in zip(pale.getRgb()[:3], full.getRgb()[:3]))))
                p.drawRect(QRectF(point(a - cell[0] / 2, b + cell[1] / 2), point(a + cell[0] / 2, b - cell[1] / 2)))
            p.setBrush(Qt.NoBrush)
            continue
        if kind == "shape":
            path = QPainterPath(point(x[keep][0], y[keep][0]))
            for a, b in zip(x[keep], y[keep]):
                path.lineTo(point(a, b))
            path.closeSubpath()
            fill = QColor(color)
            fill.setAlpha(60)
            p.fillPath(path, fill)
            p.setPen(QPen(color, 1.6))
            p.drawPath(path)
            continue
        if kind == "input" and keep.sum() <= _DOT_INPUT:
            # Points of the input stay visible under a fit that follows them.
            p.setPen(Qt.NoPen)
            p.setBrush(color)
            for a, b in zip(x[keep], y[keep]):
                p.drawEllipse(point(a, b), 1.6, 1.6)
            p.setBrush(Qt.NoBrush)
        if kind == "dots":
            radius = 2.6 if size.width() >= 200 else 2.2
            p.setPen(Qt.NoPen)
            p.setBrush(color)
            for a, b in zip(x[keep], y[keep]):
                p.drawEllipse(point(a, b), radius, radius)
            p.setBrush(Qt.NoBrush)
            continue
        if kind == "bars":
            p.setPen(Qt.NoPen)
            p.setBrush(color)
            base = max(y0, min(0.0, y1))
            for a, b in zip(x[keep], y[keep]):
                top, bottom = point(a - bar_width / 2, b), point(a + bar_width / 2, base)
                p.drawRect(QRectF(top, bottom).normalized())
            p.setBrush(Qt.NoBrush)
            continue
        if kind == "area":
            path = QPainterPath(point(x[keep][0], y0))
            for a, b in zip(x[keep], y[keep]):
                path.lineTo(point(a, b))
            path.lineTo(point(x[keep][-1], y0))
            fill = QColor(color)
            fill.setAlpha(60)
            p.fillPath(path, fill)
        p.setPen(QPen(color, 1.0 if kind == "input" else 1.6))
        path, started = QPainterPath(), False
        for a, b, ok in zip(x, y, keep):
            if not ok:
                started = False
                continue
            if started:
                path.lineTo(point(a, b))
            else:
                path.moveTo(point(a, b))
                started = True
        p.drawPath(path)
    p.restore()
    return point


def _draw_table(p, size, columns):
    """The first columns of the result table as a small grid: a header row, then values."""
    cols = [(str(name), list(values)) for name, values in columns[:3]]
    rows = 4
    pad = 6
    w, h = size.width() - 2 * pad, size.height() - 2 * pad
    cell_w, cell_h = w / max(len(cols), 1), h / (rows + 1)
    small = QFont(p.font())
    small.setPixelSize(min(11, max(8, int(cell_h * 0.6))))
    p.setFont(small)
    fm = QFontMetrics(small)
    p.fillRect(QRectF(pad, pad, w, cell_h), QColor(theme.META_BG))
    p.setPen(QPen(QColor(theme.LINE), 1))
    p.drawRect(QRectF(pad, pad, w, h))
    for r in range(1, rows + 1):
        p.drawLine(QPointF(pad, pad + r * cell_h), QPointF(pad + w, pad + r * cell_h))
    for c, (name, values) in enumerate(cols):
        left = pad + c * cell_w
        if c:
            p.drawLine(QPointF(left, pad), QPointF(left, pad + h))
        p.setPen(QColor(theme.INK))
        cells = [name] + [_cell(v) for v in values[:rows]]
        for r, text in enumerate(cells):
            box = QRectF(left + 3, pad + r * cell_h, cell_w - 6, cell_h)
            p.drawText(box, Qt.AlignVCenter | Qt.AlignLeft, fm.elidedText(text, Qt.ElideRight, int(box.width())))
        p.setPen(QPen(QColor(theme.LINE), 1))


def _cell(value):
    if isinstance(value, (float, np.floating)):
        return "" if not np.isfinite(value) else f"{value:.4g}"
    return str(value)


def _result_cell(value):
    """A value of a result table in the digits of Settings."""
    if isinstance(value, (float, np.floating)):
        return numbers.format_result(value)
    return str(value)


def _draw_empty(p, size):
    """A dashed frame for a picture that cannot be drawn, such as an analysis that failed on its data."""
    p.setPen(QPen(QColor(theme.LINE), 1, Qt.DashLine))
    p.drawRoundedRect(QRectF(6.5, 6.5, size.width() - 13, size.height() - 13), 4, 4)


# The tutorial
#
# The scenes of an analysis, drawn on its sample data: the Input, Method and Output sections of the panel as they are
# filled in and pressed through, then the Result. A scene is a picture and a caption.

REVEAL_MS = 600
MOVE_MS = 600
CLICK_MS = 250
# How long a scene stays after its motion: long enough to read a setting, shorter for a button.
HOLD_MS = {"boxes": 2000, "button": 1100, "still": 2500, "result": 3400}
HOVER_RETRY_MS = 400
LAPS = 2
STEP_TITLES = {"input": "Input", "method": "Method", "output": "Output", "result": "Result"}
_MAX_SETTINGS = 3

_tutorials = {}


def input_picture(op, chosen, size, marks=(), zoom=None):
    """The input alone, gray, with `marks` on it. Columns that are not numbers are drawn as a table.
    `zoom`: the close-up window of the result picture, so the result is drawn over the same frame."""
    pixmap = QPixmap(size)
    pixmap.fill(QColor("#FFFFFF"))
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.Antialiasing)
    sets = _input_sets(op, chosen)
    if sets:
        _draw_zoomed(p, size, sets, marks, zoom)
    else:
        columns = [(c.name, c.values) for v in chosen.values() for c in (v if isinstance(v, list) else [v])
                   if c is not None]
        _draw_table(p, size, columns) if columns else _draw_empty(p, size)
    p.end()
    return pixmap


def _value_text(field, value):
    if value is None or value == "":
        return "auto"
    if field.kind == "choice":
        return next((label for key, label in field.choices if key == value), str(value))
    if field.kind == "bool":
        return "on" if value else "off"
    if field.kind == "multi":
        return ", ".join(str(v) for v in value)
    if field.kind in ("float", "optfloat"):
        return f"{value:g}"
    return str(value)


def _setting_text(field, value):
    """A choice reads as its own name ("Low Pass"); any other setting as its label and value."""
    text = _value_text(field, value)
    if field.kind == "choice":
        return text
    label = field.label if field.label[:2].isupper() else field.label[:1].lower() + field.label[1:]
    return f"{label} {text}"


def settings_line(op, params):
    """"Method: Low Pass, cutoff 15" for the settings the sample sets, or "Default settings"."""
    values = op.resolve(params)
    parts = [_setting_text(f, values[f.key]) for f in op.fields if f.key in params and f.key not in op.marks]
    if not parts:
        return "Default settings"
    more = "..." if len(parts) > _MAX_SETTINGS else ""
    return "Method: " + ", ".join(parts[:_MAX_SETTINGS]) + more


def mark_shapes(op, params):
    """The marks of an analysis as drawn: a band between x1 and x2, a line for any other mark."""
    try:
        values = op.resolve(params)
    except AnalysisError:
        return []
    found = {k: values.get(k) for k in op.marks if isinstance(values.get(k), (int, float))}
    shapes = []
    if "x1" in found and "x2" in found:
        shapes.append(("band", min(found["x1"], found["x2"]), max(found["x1"], found["x2"])))
        found.pop("x1")
        found.pop("x2")
    return shapes + [("line", v) for v in found.values()]


def _column_text(column):
    unit = getattr(column, "unit", "")
    return f"{column.name} ({unit})" if unit and "(" not in column.name else column.name


def inputs_line(op, chosen):
    """"X: Strain (%)  Y: Stress (MPa)": each input of the analysis with the column it reads."""
    parts = []
    for item in op.inputs:
        value = chosen.get(item.key)
        columns = [c for c in (value if isinstance(value, list) else [value]) if c is not None]
        if not columns:
            continue
        label = item.label
        # "Strain (X)" names the axis, which says more here than the long label.
        if label.endswith(")") and "(" in label and len(label[label.rindex("(") + 1:-1]) <= 2:
            label = label[label.rindex("(") + 1:-1]
        parts.append(f"{label}: " + ", ".join(_column_text(c) for c in columns))
    return "  ".join(parts)


def values_line(result, show):
    """The key values of a result: its first table row in the columns of `show`, such as "Tensile Strength 461.4"."""
    table = _table_map(result)
    if not table:
        return ""
    if "Item" in show and "Value" in show and len(table.get("Item", ())) and len(table.get("Value", ())):
        return f"{table['Item'][0]} {_result_cell(table['Value'][0])}"
    names = [n for n in show if n in table and len(table[n])] or [n for n in table if len(table[n])]
    return "  ".join(f"{n} {_result_cell(table[n][0])}" for n in names[:_MAX_SETTINGS])


@dataclass
class Scene:
    """One picture of the tutorial.

    key       The chip it belongs to: input, method, output or result.
    caption   The text under the picture.
    number    The number of the balloon; `balloon` is its text. 0: no balloon.
    base      A result scene: the picture the result is drawn over, from the left.
    plain     A panel scene before its clicks: the balloon without the boxes and the ring.
    target    The ring of a panel scene in picture coordinates, or None.
    clicks    The points the cursor moves to and clicks, in picture coordinates.
    stages    The picture after each click, one per click; the last is `picture`.
    """

    key: str
    picture: QPixmap
    caption: str = ""
    number: int = 0
    balloon: str = ""
    base: QPixmap = None
    plain: QPixmap = None
    target: QRectF = None
    clicks: list = dataclass_field(default_factory=list)
    stages: list = dataclass_field(default_factory=list)


def motion_ms(scene):
    return len(scene.clicks) * (MOVE_MS + CLICK_MS)


def scene_ms(scene):
    """How long the scene shows while the scenes play."""
    if scene.base is not None or scene.key == "result":
        return REVEAL_MS + HOLD_MS["result"]
    if not scene.clicks:
        return HOLD_MS["still"]
    return motion_ms(scene) + HOLD_MS["button" if scene.target is not None else "boxes"]


def _draw_cursor(p, tip):
    """A plain arrow with its tip at `tip`."""
    shape = [(0, 0), (0, 16), (4, 12.2), (7, 18.6), (9.6, 17.4), (6.8, 11.2), (12, 11.2)]
    path = QPainterPath(QPointF(tip.x(), tip.y()))
    for x, y in shape[1:]:
        path.lineTo(QPointF(tip.x() + x, tip.y() + y))
    path.closeSubpath()
    p.setPen(QPen(QColor(theme.INK), 1.2))
    p.setBrush(QColor("#FFFFFF"))
    p.drawPath(path)
    p.setBrush(Qt.NoBrush)


def cursor_frame(scene, start, elapsed):
    """The panel scene `elapsed` ms into its motion: the cursor glides from `start` to each click point and clicks
    it. Only the box or the button clicked last is lit."""
    clicks = scene.clicks
    step = MOVE_MS + CLICK_MS
    done = min(int(elapsed // step), len(clicks))
    ripple = None
    if done >= len(clicks):
        at = clicks[-1] if clicks else start
    else:
        t = elapsed - done * step
        before, after = (start if done == 0 else clicks[done - 1]), clicks[done]
        if t < MOVE_MS:
            u = t / MOVE_MS
            e = u * u * (3 - 2 * u)
            at = QPointF(before.x() + (after.x() - before.x()) * e, before.y() + (after.y() - before.y()) * e)
        else:
            at, ripple = after, (t - MOVE_MS) / CLICK_MS
    clicked = done + (ripple is not None)
    if not clicked:
        shown = scene.plain if scene.plain is not None else scene.picture
    else:
        shown = scene.stages[clicked - 1] if len(scene.stages) >= clicked else scene.picture
    pixmap = QPixmap(shown)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.Antialiasing)
    if ripple is not None:
        ring = QColor(theme.ACCENT)
        ring.setAlpha(int(170 * (1 - ripple)))
        p.setPen(QPen(ring, 2.0))
        radius = 4 + 12 * ripple
        p.drawEllipse(at, radius, radius)
    _draw_cursor(p, at)
    p.end()
    return pixmap


WORK_PREVIEW_MIN = QSize(400, 320)
WORK_PANEL_WIDTH = 380
RESIZE_REDRAW_MS = 80
SETTING_UP_HINT = "Being set up in the Analyze dialog."


class _WorkHost:
    """What a panel asks of the window that shows it, for the panel of the work screen: it has no editor of its
    own, so the preview is the picture beside it and not overlays on a graph."""

    def own_editor(self):
        return None

    def set_analysis_widget(self, widget):
        pass

    def expand_analysis(self, expanded):
        pass


class _WorkScreen(QWidget):
    """After Start: the preview of the analysis on the user's data on the left, its panel on the right, and the
    step buttons along the bottom. Nothing is written until Apply."""

    def __init__(self, picker):
        super().__init__()
        self.picker = picker
        self.panel = self.main = self.op = self.owner = self.record_id = None
        self._show = ()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        header = QFrame()
        header.setObjectName("PickerHeader")
        header.setFixedHeight(52)
        top = QHBoxLayout(header)
        top.setContentsMargins(16, 0, 16, 0)
        top.setSpacing(10)
        self.title = QLabel()
        self.title.setObjectName("PickerHeading")
        top.addWidget(self.title)
        self.where = QLabel()
        self.where.setObjectName("PickerLabel")
        top.addWidget(self.where, 1)
        outer.addWidget(header)

        body = QHBoxLayout()
        body.setSpacing(0)
        outer.addLayout(body, 1)
        left = QVBoxLayout()
        left.setContentsMargins(16, 14, 16, 14)
        left.setSpacing(8)
        caption = QLabel("Preview with your data")
        caption.setObjectName("PickerLabel")
        left.addWidget(caption)
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumSize(WORK_PREVIEW_MIN)
        # Ignored: the picture follows the label, so the label must not take the size of the picture it shows.
        self.preview.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.preview.installEventFilter(self)
        # Drawn again once a drag of the dialog edge pauses, not at every step of it.
        self._redraw = QTimer(self)
        self._redraw.setSingleShot(True)
        self._redraw.setInterval(RESIZE_REDRAW_MS)
        self._redraw.timeout.connect(self.update_preview)
        left.addWidget(self.preview, 1)
        self.values = QLabel()
        self.values.setWordWrap(True)
        self.values.setStyleSheet(f"color: {theme.INK};")
        left.addWidget(self.values)
        body.addLayout(left, 1)
        side = QFrame()
        side.setObjectName("PickerSide")
        side.setFixedWidth(WORK_PANEL_WIDTH)
        self.side = QVBoxLayout(side)
        self.side.setContentsMargins(0, 8, 0, 0)
        body.addWidget(side)

        footer = QFrame()
        footer.setObjectName("PickerFooter")
        footer.setFixedHeight(52)
        bottom = QHBoxLayout(footer)
        bottom.setContentsMargins(16, 0, 16, 0)
        bottom.setSpacing(10)
        # Back on the left and the way on at the right, as a reader turns pages.
        self.back_button = push_button("Back", pad=14)
        self.back_button.clicked.connect(self.back)
        bottom.addWidget(self.back_button)
        note = QLabel("Nothing is written until Apply.")
        note.setObjectName("PickerLabel")
        bottom.addWidget(note, 1)
        self.panel_button = push_button("Open in Panel", pad=14)
        self.panel_button.set_tip("Go on in the Analysis & Statistics panel beside the graph")
        self.panel_button.clicked.connect(self.open_in_panel)
        self.cancel_button = push_button("Cancel", pad=14)
        self.cancel_button.set_tip("Remove this analysis and close")
        self.cancel_button.clicked.connect(self.cancel)
        self.next_button = accent_button("Next", pad=18)
        self.next_button.clicked.connect(self.next)
        for b in (self.panel_button, self.cancel_button, self.next_button):
            bottom.addWidget(b)
        outer.addWidget(footer)

    def begin(self, main, op, record):
        """Set up `record` of `op`, just added by the main panel `main`, on this screen."""
        self.main, self.op, self.record_id = main, op, record["id"]
        self.owner = main.owner
        sample = analysis_samples.build(op)
        self._show = sample.show if sample is not None else ()
        self.panel = main.clone_for(_WorkHost(), embedded=True)
        if main._draft is not None and self.owner is main._draft:
            self.panel._draft = main._draft
        self.side.addWidget(self.panel)
        self.panel.step_changed.connect(self._update_buttons)
        main._window.undo_stack.indexChanged.connect(self.update_preview)
        self.panel.show_record(self.owner, self.record_id)
        # The same form at another step beside the dialog would only confuse.
        main.set_elsewhere(SETTING_UP_HINT)
        self._fill_marks()
        self.title.setText(op.title)
        self.where.setText(f"on {self.owner.name}" if self.owner is not None and op.make is None else "")
        self.update_preview()
        self._update_buttons()

    def _fill_marks(self):
        """Fill the blank X range of the form with the range the tutorial uses. Beside a graph the range is
        dragged on it; here there is no graph to drag on."""
        rec, op = self.record(), self.op
        if rec is None or not op.marks:
            return
        try:
            chosen = resolve_inputs(op, rec.get("inputs", {}), ColumnIndex(self.main._window.project))
        except (AnalysisError, ValueError):
            return
        params = op.resolve(rec.get("params"))
        spots = analysis_samples.mark_params(op, chosen)
        keys = [k for k in op.marks if params.get(k) is None and k in spots]
        if keys:
            # Four digits, as a person would type them.
            self.panel._set_marks(self.record_id, keys, [float(f"{spots[k]:.4g}") for k in keys])

    def record(self):
        return self.panel.record(self.record_id) if self.panel is not None else None

    def eventFilter(self, obj, event):
        if obj is self.preview and event.type() == QEvent.Resize and self.panel is not None:
            self._redraw.start()
        return super().eventFilter(obj, event)

    def update_preview(self, *_):
        """Calculate the analysis as the form stands and draw it to the size of its place, with its key values
        under it."""
        rec = self.record()
        if rec is None:
            return
        op, project = self.op, self.main._window.project
        size = self.preview.size().expandedTo(WORK_PREVIEW_MIN)
        if op.make is not None:
            # The form as it stands, defaults included: the picture must be the design Apply makes, not the example.
            params = rec.get("params", {})
            self.preview.setPixmap(picture(op, {}, None, size, params=params))
            note = design_note(op, params)
            if _design_plot(op, params) is not None:
                note += " It is made as a new table on Apply."
            self.values.setText(note)
            return
        try:
            chosen = resolve_inputs(op, rec.get("inputs", {}), ColumnIndex(project))
        except (AnalysisError, ValueError):
            chosen = None
        result = calculate(project, op, chosen, rec.get("params")) if chosen is not None else None
        if result is None:
            ready = chosen is not None and any(v not in (None, []) for v in chosen.values())
            shapes = mark_shapes(op, rec.get("params"))
            self.preview.setPixmap(input_picture(op, chosen, size, shapes) if ready else QPixmap())
            self.values.setText("Fill in the steps on the right to see the result.")
            return
        self.preview.setPixmap(picture(op, chosen, result, size, self._show))
        self.values.setText(values_line(result, self._show) or "Gray is your data, red is the result.")

    def _update_buttons(self):
        if self.panel is None:
            return
        index, count = self.panel.step_position()
        last = not self.panel.stepping or index >= count - 1
        self.next_button.setText("Apply" if last else "Next")
        self.back_button.set_tip("Back to the analyses" if index == 0 else "Back to the step before")

    def back(self, *_):
        """The step before, or from the first step back to the analyses, without this one."""
        if self.panel is not None and self.panel.step_position()[0] > 0:
            self.panel.previous_step()
            return
        self.panel.remove()
        self.leave()
        self.picker.show_list()

    def next(self, *_):
        index, count = self.panel.step_position()
        if self.panel.stepping and index < count - 1:
            self.panel.next_step()
            return
        if self.panel.apply() is not None:
            self.leave()
            self.picker.close()

    def cancel(self, *_):
        self.panel.remove()
        self.leave()
        self.picker.close()

    def open_in_panel(self, *_):
        """Go on in the main panel from the same step."""
        main, owner, record_id, panel = self.main, self.owner, self.record_id, self.panel
        main.carry_steps(panel)
        self.leave()
        self.picker.close()
        main.show_record(owner, record_id)

    def leave(self):
        """Take the panel of this screen away. The record stays as it is."""
        panel, self.panel = self.panel, None
        if panel is None:
            return
        try:
            self.main._window.undo_stack.indexChanged.disconnect(self.update_preview)
        except (RuntimeError, TypeError):
            pass
        panel.dispose()
        panel.hide()
        panel.setParent(None)
        panel.deleteLater()
        self.picker.screens.setCurrentIndex(0)
        self.main.set_elsewhere(None)


BALLOON_STRIP = 34
MIN_SCALE = 0.85
PANEL_WIDTH = PREVIEW_SIZE.width()
_PANEL_HEIGHT = 900


class _SceneWindow(QObject):
    """The few things the ANALYSIS panel asks of its window, so that a panel which only draws a tutorial scene is
    tied to the sample project alone. The user's window would give it the user's undo stack, editors and records."""

    project_changed = Signal()
    current_editor_changed = Signal()

    def __init__(self, project):
        super().__init__()
        self.project = project
        self.undo_stack = QUndoStack(self)
        self.data_edit_hooks = []

    def set_analysis_widget(self, widget):
        pass

    def own_editor(self):
        return None

    def expand_analysis(self, expanded):
        pass


def _input_name(item):
    """"X" for "Strain (X)"; the label without a long note in brackets otherwise."""
    label = item.label
    if label.endswith(")") and "(" in label:
        note = label[label.rindex("(") + 1:-1]
        return note if len(note) <= 2 else label[:label.rindex("(")].strip()
    return label


def _list_text(names):
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _input_balloon(op, chosen):
    names = [_input_name(item) for item in op.inputs if chosen.get(item.key) not in (None, [])]
    return f"Choose {_list_text(names)}" if names else "Choose the input columns"


def _changed_fields(op, params):
    """The fields the sample sets to something other than their default."""
    values, defaults = op.resolve(params), op.defaults()
    return [f for f in op.fields if f.key in params and values[f.key] != defaults[f.key]]


def _set_text(field, value):
    if field.kind in ("float", "optfloat") and value is not None:
        return f"{value:.4g}"
    return _value_text(field, value)


def _method_balloon(op, params, fields):
    values = op.resolve(params)
    parts = [f"{f.label} to {_set_text(f, values[f.key])}" for f in fields[:2]]
    return "Set " + " and ".join(parts) + (" ..." if len(fields) > 2 else "")


def _scene_picture(full, crop, boxes, ring, number, text, size=PREVIEW_SIZE):
    """A panel grab cut to `crop`, with the boxes and the ring drawn over it and the balloon under it.
    Returns the picture, the same picture before the clicks (balloon only), the ring in picture coordinates
    and the points the cursor clicks, in order."""
    room = size.height() - BALLOON_STRIP
    scale = min(1.0, size.width() / crop.width(), max(MIN_SCALE, room / crop.height()))
    if crop.height() * scale > room:
        # A long form is cut to a window around what the scene points at, so its text stays readable.
        focus = QRectF()
        for r in [*boxes, *([ring] if ring is not None else [])]:
            focus = focus.united(r)
        height = room / scale
        top = min(max(focus.center().y() - height / 2, crop.top()), crop.bottom() - height)
        crop = QRectF(crop.x(), top, crop.width(), height)
    left = (size.width() - crop.width() * scale) / 2
    dpr = full.devicePixelRatio() or 1.0

    def mapped(r):
        return QRectF(left + (r.x() - crop.x()) * scale, (r.y() - crop.y()) * scale, r.width() * scale,
                      r.height() * scale)

    plain = QPixmap(size)
    plain.fill(QColor("#FFFFFF"))
    p = QPainter(plain)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    p.drawPixmap(QRectF(left, 0, crop.width() * scale, crop.height() * scale), full,
                 QRectF(crop.x() * dpr, crop.y() * dpr, crop.width() * dpr, crop.height() * dpr))
    if text:
        _draw_balloon(p, size, number, text)
    p.end()
    accent = QColor(theme.ACCENT)
    fill = QColor(accent)
    fill.setAlpha(28)
    # One picture after each click, with only what was just clicked lit: the eye follows the cursor alone.
    stages, pixmap = [], QPixmap(plain)
    for box in boxes:
        pixmap = QPixmap(plain)
        p = QPainter(pixmap)
        p.setRenderHints(QPainter.Antialiasing)
        p.setPen(QPen(accent, 1.6))
        p.setBrush(fill)
        p.drawRoundedRect(mapped(box).adjusted(-3, -3, 3, 3), 4, 4)
        p.end()
        stages.append(pixmap)
    target = None
    if ring is not None:
        target = mapped(ring)
        pixmap = QPixmap(plain)
        p = QPainter(pixmap)
        p.setRenderHints(QPainter.Antialiasing)
        soft = QColor(accent)
        soft.setAlpha(90)
        p.setPen(QPen(soft, 3.0))
        p.drawRoundedRect(target.adjusted(-6, -6, 6, 6), 9, 9)
        p.setPen(QPen(accent, 2.5))
        p.drawRoundedRect(target.adjusted(-3, -3, 3, 3), 7, 7)
        p.end()
        stages.append(pixmap)
    # A button is clicked near its right end, so the cursor leaves its name readable.
    press = [QPointF(target.right() - 5, target.center().y() + 2)] if target is not None else []
    clicks = [mapped(r).center() for r in boxes] + press
    # A box wider than the picture is clicked where it shows.
    clicks = [QPointF(min(max(c.x(), 8.0), size.width() - 8.0), c.y()) for c in clicks]
    return pixmap, plain, stages, target, clicks


def _draw_balloon(p, size, number, text):
    """A numbered badge and a line of text in the strip under the picture."""
    pill = QRectF(6, size.height() - BALLOON_STRIP + 5, size.width() - 12, BALLOON_STRIP - 10)
    p.setPen(QPen(QColor(theme.ACCENT), 1))
    p.setBrush(QColor(theme.ACCENT_BG))
    p.drawRoundedRect(pill, pill.height() / 2, pill.height() / 2)
    badge = QRectF(pill.left() + 4, pill.top() + 4, pill.height() - 8, pill.height() - 8)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(theme.ACCENT))
    p.drawEllipse(badge)
    font = QFont(p.font())
    font.setPixelSize(11)
    font.setBold(True)
    p.setFont(font)
    p.setPen(QColor("#FFFFFF"))
    p.drawText(badge, Qt.AlignCenter, str(number))
    font.setBold(False)
    font.setPixelSize(12)
    p.setFont(font)
    p.setPen(QColor(theme.INK))
    room = int(pill.right() - badge.right() - 14)
    p.drawText(QRectF(badge.right() + 8, pill.top(), room, pill.height()), Qt.AlignVCenter | Qt.AlignLeft,
               QFontMetrics(font).elidedText(text, Qt.ElideRight, room))
    p.setBrush(Qt.NoBrush)


def _rect_in(panel, widget):
    return QRectF(widget.mapTo(panel, QPoint(0, 0)), QSize(widget.width(), widget.height()))


def _panel_scenes(op, sample, captions, number=1):
    """The scenes of the real ANALYSIS panel for `op`, one or two for each of its sections, drawn on the sample.
    `sample` is None for an analysis that makes a new table, which is entered with its example settings.
    `captions` maps a section key to its caption."""
    from xyplane.ui.analysis_panel import AnalysisPanel
    owner = sample.book if sample is not None else Book("Design")
    project = sample.project if sample is not None else Project(Folder("Sample", [owner]))
    chosen, params = (sample.chosen, sample.params) if sample is not None else ({}, design_params(op))
    record = new_record(op, sample, chosen, params)
    name_record(owner, op, record)
    store(owner).append(record)
    window = _SceneWindow(project)
    panel = AnalysisPanel(window, lambda *a, **k: None, lambda project, rec, index=None: "Preview")
    scenes = []
    try:
        panel.resize(PANEL_WIDTH, _PANEL_HEIGHT)
        panel.set_owner(owner)
        names = panel.chips.labels()
        for page, name in enumerate(names):
            panel.show_step(page)
            full = panel.grab()
            last = page == len(names) - 1
            button = panel.apply_button if last else panel.next_button
            top = _rect_in(panel, panel.step_label).top() - 8
            bottom = _rect_in(panel, button).bottom() + 12
            crop = QRectF(0, max(0.0, top), PANEL_WIDTH, bottom - max(0.0, top))
            key = name.lower()
            steps = []
            if key == "input":
                boxes = [_rect_in(panel, w) for k, w in panel.inputs.items() if chosen.get(k) not in (None, [])]
                steps.append((boxes, None, _input_balloon(op, chosen)))
            elif key == "method":
                fields = [f for f in _changed_fields(op, params) if panel.fields[f.key][1].isVisibleTo(panel)]
                # The line under the picture names the settings of the sample shown on the panel, never a hidden one.
                values = op.resolve(params)
                listed = [f for f in op.fields if f.key in params and panel.fields[f.key][1].isVisibleTo(panel)]
                if op.make is None:
                    # A design to make keeps its line of default settings: they say what it will make.
                    more = "..." if len(listed) > _MAX_SETTINGS else ""
                    captions["method"] = ("Method: " + ", ".join(_setting_text(f, values[f.key])
                                                                 for f in listed[:_MAX_SETTINGS]) + more
                                          if listed else "Default settings")
                if fields:
                    boxes = [_rect_in(panel, panel.fields[f.key][1]) for f in fields]
                    steps.append((boxes, None, _method_balloon(op, params, fields)))
                else:
                    steps.append(([], None, "Keep the defaults"))
            ring = _rect_in(panel, button)
            steps.append(([], ring, "Press Apply" if last else "Press Next"))
            for boxes, target_rect, text in steps:
                shown, plain, stages, target, clicks = _scene_picture(full, crop, boxes, target_rect, number, text)
                scenes.append(Scene(key, shown, captions.get(key, ""), number, text, plain=plain, target=target,
                                    clicks=clicks, stages=stages))
                number += 1
    finally:
        panel.dispose()
        panel.deleteLater()
        window.deleteLater()
    return scenes


def tutorial_scenes(op):
    """The scenes of `op` on sample data, in order. Made once per analysis.

    The Input, Method and Output scenes are grabs of the real panel with the sample entered, so the tutorial
    follows the panel when it changes. An analysis that makes a new table has no Input scene. A result the
    calculation cannot draw stays a dashed frame."""
    if op.id in _tutorials:
        return _tutorials[op.id]
    size = PREVIEW_SIZE
    sample = analysis_samples.build(op)
    captions, base = {}, QPixmap(size)
    base.fill(QColor("#FFFFFF"))
    if sample is None:
        captions["method"] = settings_line(op, design_params(op))
        output = thumbnail(op, size)
        values = design_note(op)
    else:
        result = calculate(sample.project, op, sample.chosen, sample.params)
        output = picture(op, sample.chosen, result, size, sample.show)
        _thumbs.setdefault((op.id, size.width(), size.height()), output)
        values = values_line(result, sample.show) if result is not None else ""
        if result is None:
            values = "This cannot be calculated on the sample data."
        story = sample.story + "\n" if sample.story else ""
        captions["input"] = story + inputs_line(op, sample.chosen)
        captions["method"] = settings_line(op, sample.params)
        base = input_picture(op, sample.chosen, size, mark_shapes(op, sample.params),
                             picture_zoom(op, sample.chosen, result, size, sample.show))
        values = values or "Gray is the input, red is the result."
    captions["output"] = "Choose where the result goes."
    try:
        scenes = _panel_scenes(op, sample, captions)
    except Exception:
        log.exception("panel scenes of %s failed", op.id)
        scenes = []
    scenes.append(Scene("result", output, values, base=base))
    _tutorials[op.id] = scenes
    return scenes


# The dialog


class _Tile(QToolButton):
    """One analysis: its picture above its name."""

    def __init__(self, op, reason, picker):
        super().__init__()
        self.op = op
        self.setObjectName("AnalysisTile")
        self.setFixedSize(TILE_SIZE)
        self.setCheckable(True)
        self.setAccessibleName(op.title)
        self.setToolTip(reason or op.tip)
        self._picker = picker
        layout = QVBoxLayout(self)
        layout.setContentsMargins(7, 7, 7, 6)
        layout.setSpacing(4)
        image = QLabel()
        image.setPixmap(thumbnail(op))
        image.setAttribute(Qt.WA_TransparentForMouseEvents)
        name = QLabel(op.title)
        name.setWordWrap(True)
        name.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        name.setStyleSheet(f"font-size: 11px; color: {theme.INK if not reason else theme.TEXT2};")
        name.setAttribute(Qt.WA_TransparentForMouseEvents)
        layout.addWidget(image, 0, Qt.AlignHCenter)
        layout.addWidget(name, 1)
        self.clicked.connect(lambda: picker.choose(op))

    def mouseDoubleClickEvent(self, event):
        self._picker.choose(self.op)
        self._picker.start()


class AnalysisPicker(QDialog):
    """Browse the analyses by picture. Start opens the chosen one in the ANALYSIS panel."""

    def __init__(self, window, on_start, available):
        """`on_start(op)` opens an analysis, and `available(op)` tells whether it can run now."""
        super().__init__(window)
        self.setObjectName("AnalysisPicker")
        self.setWindowTitle("Analyze")
        self.setModal(False)
        self.resize(1120, 680)
        self._on_start, self._available = on_start, available
        self.tiles = {}
        self.chosen = None
        self.setStyleSheet(
            f"#AnalysisPicker {{ background: #FFFFFF; }}"
            f"QFrame#PickerHeader {{ border: 0; border-bottom: 1px solid {theme.LINE}; }}"
            f"QFrame#PickerFooter {{ border: 0; border-top: 1px solid {theme.LINE}; }}"
            f"QFrame#PickerSide {{ border: 0; border-left: 1px solid {theme.LINE}; }}"
            f"QLabel#PickerHeading {{ font-size: 14px; font-weight: 600; }}"
            f"QLabel#PickerLabel {{ font-size: 11px; color: {theme.TEXT2}; }}"
            f"QLineEdit#PickerSearch {{ border: 1px solid {theme.LINE2}; border-radius: 4px; padding: 0 10px;"
            f" background: #FFFFFF; }}"
            f"QListWidget#PickerCategories {{ background: {theme.PANEL}; border: 0;"
            f" border-right: 1px solid {theme.LINE}; padding-top: 8px; outline: 0; }}"
            f"QScrollArea#PickerScroll, QWidget#PickerHost {{ background: #FFFFFF; }}"
            f"QToolButton#AnalysisTile {{ border: 1px solid {theme.LINE}; border-radius: 6px; background: #FFFFFF; }}"
            f"QToolButton#AnalysisTile:hover, QToolButton#AnalysisTile:checked {{ border-color: {theme.ACCENT};"
            f" background: {theme.ACCENT_BG}; }}")

        # Two screens: the analyses to browse, and after Start the work on the chosen one.
        self.screens = QStackedWidget()
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(self.screens)
        browse = QWidget()
        self.screens.addWidget(browse)
        outer = QVBoxLayout(browse)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        header = QFrame()
        header.setObjectName("PickerHeader")
        header.setFixedHeight(52)
        top = QHBoxLayout(header)
        top.setContentsMargins(16, 0, 16, 0)
        self.search = QLineEdit()
        self.search.setObjectName("PickerSearch")
        self.search.setPlaceholderText("Search analyses")
        self.search.setAccessibleName("Search analyses")
        self.search.setClearButtonEnabled(True)
        self.search.addAction(theme.icon("Command_Search"), QLineEdit.LeadingPosition)
        self.search.setFixedSize(260, 30)
        top.addWidget(self.search)
        top.addStretch(1)
        outer.addWidget(header)

        body = QHBoxLayout()
        body.setSpacing(0)
        outer.addLayout(body, 1)
        self.groups = categories()
        self.categories = QListWidget()
        self.categories.setObjectName("PickerCategories")
        self.categories.setAccessibleName("Analysis categories")
        self.categories.setFixedWidth(CATEGORY_WIDTH)
        self.categories.setItemDelegate(_CategoryDelegate(self.categories))
        for name, ops in self.groups.items():
            item = QListWidgetItem(name, self.categories)
            item.setSizeHint(QSize(0, 30))
            item.setData(Qt.UserRole, len(ops))
        body.addWidget(self.categories)

        center = QWidget()
        center_layout = QVBoxLayout(center)
        center_layout.setContentsMargins(16, 14, 16, 14)
        center_layout.setSpacing(10)
        self.grid_title = QLabel()
        self.grid_title.setObjectName("PickerHeading")
        center_layout.addWidget(self.grid_title)
        self.scroll = QScrollArea()
        self.scroll.setObjectName("PickerScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        slim_scroll_bar(self.scroll)
        host = QWidget()
        host.setObjectName("PickerHost")
        self.grid = QGridLayout(host)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(10)
        self.grid.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.scroll.setWidget(host)
        center_layout.addWidget(self.scroll, 1)
        body.addWidget(center, 1)

        side_frame = QFrame()
        side_frame.setObjectName("PickerSide")
        side_frame.setFixedWidth(SIDE_WIDTH)
        side = QVBoxLayout(side_frame)
        side.setContentsMargins(16, 14, 16, 14)
        side.setSpacing(10)
        self.preview_title = QLabel("Choose an analysis")
        self.preview_title.setObjectName("PickerHeading")
        self.preview_title.setWordWrap(True)
        side.addWidget(self.preview_title)
        self.chip_row = QHBoxLayout()
        self.chip_row.setSpacing(4)
        self.chips = []
        side.addLayout(self.chip_row)
        self.preview = QLabel()
        self.preview.setFixedSize(PREVIEW_SIZE + QSize(2, 2))
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setStyleSheet(f"background: #FFFFFF; border: 1px solid {theme.LINE}; border-radius: 4px;")
        # Hovering the picture pauses the steps, so a user can read one.
        self.preview.installEventFilter(self)
        side.addWidget(self.preview)
        note_row = QHBoxLayout()
        note_row.setSpacing(8)
        self.preview_note = QLabel()
        self.preview_note.setObjectName("PickerLabel")
        self.preview_note.setWordWrap(True)
        # Three lines high, so the picture does not move when a caption is shorter.
        self.preview_note.setMinimumHeight(48)
        self.preview_note.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        note_row.addWidget(self.preview_note, 1)
        self.replay_button = push_button("Replay", height=22, pad=8, tip="Play the steps again")
        self.replay_button.clicked.connect(self.replay)
        note_row.addWidget(self.replay_button, 0, Qt.AlignTop)
        side.addLayout(note_row)
        # One entry per scene: its chip key. `scenes` holds the scenes themselves.
        self.steps = []
        self.scenes = []
        self.step_index = -1
        self.laps = 1
        self.playing = False
        self._hover = False
        self.reveal = QVariantAnimation(self)
        self.reveal.setDuration(REVEAL_MS)
        self.reveal.setStartValue(0.0)
        self.reveal.setEndValue(1.0)
        self.reveal.valueChanged.connect(self._set_reveal)
        # The cursor of a panel scene: the value is the time into its motion, in ms.
        self.motion = QVariantAnimation(self)
        self.motion.setStartValue(0.0)
        self.motion.valueChanged.connect(self._set_motion)
        # Each scene sets the time until the next one, so a scene with more to read stays longer.
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._tick)
        self.tip = QLabel()
        self.tip.setWordWrap(True)
        self.tip.setStyleSheet(f"color: {theme.INK};")
        side.addWidget(self.tip)
        side.addStretch(1)
        body.addWidget(side_frame)

        footer = QFrame()
        footer.setObjectName("PickerFooter")
        footer.setFixedHeight(52)
        bottom = QHBoxLayout(footer)
        bottom.setContentsMargins(16, 0, 16, 0)
        bottom.setSpacing(10)
        self.reason = QLabel()
        self.reason.setObjectName("PickerLabel")
        bottom.addWidget(self.reason, 1)
        self.cancel_button = push_button("Cancel", pad=14)
        self.cancel_button.clicked.connect(self.close)
        self.start_button = accent_button("Start", pad=18)
        self.start_button.set_tip("Set it up on your data, one step at a time, with a preview")
        self.start_button.clicked.connect(self.start)
        bottom.addWidget(self.cancel_button)
        bottom.addWidget(self.start_button)
        outer.addWidget(footer)
        self.work = _WorkScreen(self)
        self.screens.addWidget(self.work)

        self.categories.currentRowChanged.connect(lambda _: self.populate())
        self.search.textChanged.connect(lambda _: self.populate())
        self.categories.setCurrentRow(0)
        self._show_choice()

    def showEvent(self, event):
        super().showEvent(event)
        accent_window_frame(self)
        # The data, and so what each tile can do, may have changed while the dialog was hidden.
        self._reload()

    def hideEvent(self, event):
        super().hideEvent(event)
        # Closed while working: the analysis stays in the panel as it is, waiting for Apply there.
        if self.work.panel is not None:
            self.work.leave()
        self.timer.stop()
        self.motion.stop()
        self.reveal.stop()

    def refresh(self, *_):
        """Read the current data again. The chosen analysis, the category and the search stay."""
        if self.isVisible():
            self._reload()

    def _reload(self):
        self.populate()
        self._show_choice()

    def shown_ops(self):
        """The analyses the grid shows: those of the chosen category, or every match of the search."""
        text = self.search.text().strip().lower()
        if text:
            return [op for op in OPS.values() if text in op.title.lower() or text in op.tip.lower()]
        item = self.categories.currentItem()
        return list(self.groups.get(item.text(), [])) if item is not None else []

    def populate(self):
        while self.grid.count():
            widget = self.grid.takeAt(0).widget()
            if widget is not None:
                # Hidden at once so the old tiles never show under the new ones; it keeps its parent until deleted.
                widget.hide()
                widget.deleteLater()
        self.tiles = {}
        ops = self.shown_ops()
        text = self.search.text().strip()
        item = self.categories.currentItem()
        self.grid_title.setText(f"Results for “{text}”" if text else (item.text() if item else ""))
        for n, op in enumerate(ops):
            tile = _Tile(op, self.reason_for(op), self)
            tile.setChecked(op is self.chosen)
            self.tiles[op.id] = tile
            self.grid.addWidget(tile, n // GRID_COLUMNS, n % GRID_COLUMNS)

    def reason_for(self, op):
        return "" if self._available(op) else "Open a sheet or a graph with data first."

    def choose(self, op):
        self.chosen = op
        for op_id, tile in self.tiles.items():
            tile.setChecked(op_id == op.id)
        self._show_choice()

    def _show_choice(self):
        op = self.chosen
        self.start_button.setEnabled(op is not None and not self.reason_for(op))
        if op is None:
            self.reveal.stop()
            self.motion.stop()
            self.timer.stop()
            self.steps, self.scenes, self.step_index, self.playing = [], [], -1, False
            self._set_chips([])
            self.preview.setPixmap(QPixmap())
            self.preview.setText("Click an analysis to see it here.")
            self.preview_note.setText("")
            self.tip.setText("")
            self.reason.setText("")
            return
        self.preview_title.setText(op.title)
        self.tip.setText(op.tip)
        self.reason.setText(self.reason_for(op))
        self.preview.setText("")
        self.scenes = list(tutorial_scenes(op))
        self.steps = [scene.key for scene in self.scenes]
        self._set_chips(list(dict.fromkeys(self.steps)))
        self.replay()

    def _set_chips(self, keys):
        for chip in self.chips:
            chip.hide()
            chip.deleteLater()
        self.chips = []
        self.chip_keys = list(keys)
        for index, key in enumerate(keys):
            # No number on a chip: the numbered balloons count the actions, and a second count would clash.
            chip = chip_button(STEP_TITLES[key])
            # Five chips with the usual padding would not fit the width of the picture.
            chip.set_look(replace(chip.look, pad=4))
            chip.clicked.connect(lambda _=False, i=index: self.pick_step(i))
            # Longer names get more of the row, so none is cut short.
            self.chip_row.addWidget(chip, len(chip.text()))
            self.chips.append(chip)

    def step_labels(self):
        return [chip.text() for chip in self.chips]

    def step_key(self):
        return self.steps[self.step_index] if 0 <= self.step_index < len(self.steps) else ""

    def go_to(self, index):
        """Show scene `index` without changing whether the scenes play on."""
        self.reveal.stop()
        self.motion.stop()
        self.step_index = index
        scene = self.scenes[index]
        for i, chip in enumerate(self.chips):
            chip.setChecked(self.chip_keys[i] == scene.key)
        if self.playing:
            self.timer.start(scene_ms(scene))
        if scene.base is not None:
            self.preview_note.setText("")
            self._set_reveal(0.0)
            self.reveal.start()
            return
        self.preview_note.setText(scene.caption)
        if scene.clicks:
            self._set_motion(0.0)
            self.motion.setDuration(motion_ms(scene))
            self.motion.setEndValue(float(motion_ms(scene)))
            self.motion.start()
            return
        self.preview.setPixmap(scene.picture)

    def cursor_start(self):
        """Where the cursor of the shown scene sets out: the last click of the scene before, or a corner."""
        before = self.scenes[self.step_index - 1] if self.step_index > 0 else None
        if before is not None and before.clicks:
            return before.clicks[-1]
        return QPointF(PREVIEW_SIZE.width() - 40, PREVIEW_SIZE.height() - BALLOON_STRIP - 30)

    def _set_motion(self, elapsed):
        scene = self.scenes[self.step_index] if 0 <= self.step_index < len(self.scenes) else None
        if scene is None or not scene.clicks:
            return
        self.preview.setPixmap(cursor_frame(scene, self.cursor_start(), float(elapsed)))

    def _set_reveal(self, t):
        """Draw the result over the input up to the fraction `t` of the width, from the left."""
        t = float(t)
        scene = self.scenes[self.step_index]
        if t >= 1.0:
            self.preview.setPixmap(scene.picture)
            self.preview_note.setText(scene.caption)
            return
        shown = QPixmap(scene.base)
        p = QPainter(shown)
        p.setClipRect(QRectF(0, 0, shown.width() * t, shown.height()))
        p.drawPixmap(0, 0, scene.picture)
        p.end()
        self.preview.setPixmap(shown)

    def finish_reveal(self):
        """End the reveal of the result, or the motion of the cursor, at once."""
        self.reveal.stop()
        self.motion.stop()
        scene = self.scenes[self.step_index] if 0 <= self.step_index < len(self.scenes) else None
        if scene is not None and scene.base is not None:
            self._set_reveal(1.0)
        elif scene is not None and scene.clicks:
            self._set_motion(motion_ms(scene))

    def step(self):
        """Go to the next scene. After the last one it starts the next lap; the scenes stop on the Result of the
        last lap."""
        following = (self.step_index + 1) % len(self.steps)
        if following == 0:
            self.laps += 1
        self.go_to(following)
        if self.laps >= LAPS and self.steps[following] == "result":
            self.playing = False

    def pick_step(self, index):
        """A click on a chip: show the first scene of that chip and stay on it."""
        self.playing = False
        self.go_to(self.steps.index(self.chip_keys[index]))
    def replay(self):
        if not self.steps:
            return
        self.laps = 1
        self.playing = True
        self.go_to(0)

    def _tick(self):
        if not (self.playing and self.steps and self.isVisible()):
            return
        if self._hover:
            # The pointer over the picture holds the scene; look again soon.
            self.timer.start(HOVER_RETRY_MS)
            return
        self.step()

    def eventFilter(self, obj, event):
        if obj is self.preview and event.type() in (QEvent.Enter, QEvent.Leave):
            self._hover = event.type() == QEvent.Enter
        return super().eventFilter(obj, event)

    def start(self, *_):
        """Add the chosen analysis to the data and set it up on the work screen, with the preview beside it."""
        op = self.chosen
        if op is None or self.reason_for(op):
            return None
        record = self._on_start(op)
        main = getattr(self.parent(), "analysis_panel", None)
        if record is None or main is None:
            self.close()
            return record
        self.timer.stop()
        self.motion.stop()
        self.reveal.stop()
        self.work.begin(main, op, record)
        self.screens.setCurrentWidget(self.work)
        return record

    def show_list(self):
        """Back to the analyses to browse."""
        self.screens.setCurrentIndex(0)
        self._reload()

