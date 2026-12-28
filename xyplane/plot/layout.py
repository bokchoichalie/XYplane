"""Graphs with more than one Y axis, more than one frame, or series that are offset against each other.

`Graph.settings["layout"]` holds {"kind": one of settings.LAYOUT_KINDS, ...}. A series chooses its layer with
its own `layer` key (0 is the first layer). What a layer is depends on the kind:

  double-y, multi-y   Layer n > 0 is an extra Y axis on the frame of layer 0. It shares the X axis. Layer 1 stands
                      on the right edge, the next ones stand outside it.
  panels              Each layer has its own frame on a grid. layout {cols, gap_mm}.
  stacked-panels      Layers stand in one column and share the X axis. layout {gap_mm, share_x}.
  marginal            Layer 0 is the main frame, layer 1 the histogram above it and layer 2 the histogram on its
                      right. The histograms are made from the first series. layout {bins, ratio, gap_mm}.
  offset-lines        One layer. Series k moves by k * x_offset and k * y_offset (data units).
  waterfall           Like offset-lines, and each curve hides the curves behind it. layout {x_offset, y_offset}.

Keys that are missing take the values below, so a short layout dict is valid.
"""

import math
from dataclasses import dataclass
from typing import Optional

import numpy as np
from PySide6.QtCore import QRectF

from xyplane.plot import settings as st
from xyplane.plot.settings import PT_PER_MM

MAX_LAYERS = 12
# Width that one extra Y axis outside the frame needs for its labels and title when a Multiple Y Axes page is made.
EXTRA_AXIS_WIDTH_MM = 32.0
# The gap between panels holds the tick labels and the title of the axes that face each other.
GAP_MM = {"panels": 30.0, "stacked-panels": 0.0, "marginal": 6.0}
MARGINAL_RATIO = 0.22
LABELS = {"double-y": "Double Y", "multi-y": "Multiple Y Axes", "panels": "Panels", "stacked-panels": "Stacked Panels",
          "offset-lines": "Offset Lines", "waterfall": "Waterfall", "marginal": "Marginal Plot"}
# The plot type each series of a new graph has.
SERIES_KIND = {"double-y": "line+symbol", "multi-y": "line", "panels": "line", "stacked-panels": "line",
               "offset-lines": "line", "waterfall": "line", "marginal": "scatter"}
MIN_Y_COLUMNS = {"double-y": 2, "multi-y": 3, "panels": 2, "stacked-panels": 2, "offset-lines": 2, "waterfall": 2,
                 "marginal": 1}
_COLUMN_WORDS = {1: "a", 2: "two", 3: "three"}
# The options of each layout kind with their defaults (None is automatic), and the rows with the allowed values,
# in the form of the rows of `xyplane.plot.kinds`.
OPTIONS = {"panels": {"cols": None, "gap_mm": GAP_MM["panels"]},
           "stacked-panels": {"gap_mm": GAP_MM["stacked-panels"], "share_x": True},
           "marginal": {"bins": None, "ratio": MARGINAL_RATIO, "gap_mm": GAP_MM["marginal"]},
           "offset-lines": {"x_offset": None, "y_offset": None}, "waterfall": {"x_offset": None, "y_offset": None}}
OPTION_ROWS = (("num", "cols", "Columns", 1, MAX_LAYERS), ("num", "gap_mm", "Gap", 0.0, 200.0),
               ("check", "share_x", "Share X"), ("num", "bins", "Bins", 1, 200), ("num", "ratio", "Ratio", 0.05, 0.5),
               ("num", "x_offset", "X offset", -1e12, 1e12), ("num", "y_offset", "Y offset", -1e12, 1e12))


@dataclass(frozen=True)
class LayerSpec:
    index: int
    # The layer whose axis range this layer follows, or None for its own range.
    link_x: Optional[int] = None
    link_y: Optional[int] = None
    # False for an extra Y axis: it has no X, top or right axis of its own.
    own_frame_axes: bool = True


def layer_count(settings, layout):
    """How many layers the graph draws: the highest layer a series uses, plus one."""
    kind = layout["kind"]
    if kind == "marginal":
        return 3
    if kind in st.OFFSET_LAYOUTS:
        return 1
    used = [int(s.get("layer", 0) or 0) for s in settings.get("series", []) if isinstance(s, dict)]
    count = min(max(max(used, default=0), 0) + 1, MAX_LAYERS)
    return min(count, 2) if kind == "double-y" else count


def clamp_layer(layer, count):
    return min(max(int(layer or 0), 0), count - 1)


def layer_specs(layout, count):
    kind = layout["kind"]
    specs = []
    for n in range(count):
        if kind in st.Y_AXIS_LAYOUTS:
            specs.append(LayerSpec(0) if n == 0 else LayerSpec(n, link_x=0, own_frame_axes=False))
        elif kind == "stacked-panels" and n > 0 and layout.get("share_x", True):
            specs.append(LayerSpec(n, link_x=0))
        elif kind == "marginal" and n > 0:
            specs.append(LayerSpec(n, link_x=0) if n == 1 else LayerSpec(n, link_y=0))
        else:
            specs.append(LayerSpec(n))
    return specs


def _number(value, default, lo, hi):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return default
    return min(max(float(value), lo), hi)


def gap_mm(layout):
    return _number(layout.get("gap_mm"), GAP_MM.get(layout["kind"], 0.0), 0.0, 200.0)


def grid_shape(layout, count):
    """(columns, rows) of the panels."""
    if layout["kind"] == "stacked-panels":
        return 1, count
    cols = layout.get("cols")
    cols = cols if isinstance(cols, int) and not isinstance(cols, bool) and cols >= 1 else math.ceil(math.sqrt(count))
    cols = max(1, min(cols, count))
    return cols, math.ceil(count / cols)


def layer_frames(layout, count, frame):
    """The frame of each layer in page pt. `frame` is the whole plot area."""
    kind = layout["kind"]
    if kind in st.Y_AXIS_LAYOUTS or kind in st.OFFSET_LAYOUTS:
        return [QRectF(frame) for _ in range(count)]
    gap = gap_mm(layout) * PT_PER_MM
    if kind == "marginal":
        ratio = _number(layout.get("ratio"), MARGINAL_RATIO, 0.05, 0.5)
        top_h, right_w = frame.height() * ratio, frame.width() * ratio
        main = QRectF(frame.left(), frame.top() + top_h + gap, frame.width() - right_w - gap,
                      frame.height() - top_h - gap)
        top = QRectF(main.left(), frame.top(), main.width(), top_h)
        right = QRectF(main.right() + gap, main.top(), right_w, main.height())
        return [main, top, right][:count]
    cols, rows = grid_shape(layout, count)
    cell_w = max((frame.width() - (cols - 1) * gap) / cols, 1.0)
    cell_h = max((frame.height() - (rows - 1) * gap) / rows, 1.0)
    return [QRectF(frame.left() + (n % cols) * (cell_w + gap), frame.top() + (n // cols) * (cell_h + gap), cell_w, cell_h)
            for n in range(count)]


def title_default(layout, count, layer, base):
    """Whether the automatic title of an axis shows when the layer does not say. Panels that share an axis show
    its title once."""
    if base in ("top", "right"):
        return False
    if layout is None:
        return True
    kind = layout["kind"]
    if kind == "stacked-panels" and layout.get("share_x", True) and base == "x":
        return layer == count - 1
    if kind == "marginal":
        return not ((layer == 1 and base == "x") or (layer == 2 and base == "y"))
    return True


def label_default(layout, count, layer, base):
    """Whether the tick labels of an axis show when the layer does not say. A histogram of a Marginal Plot shows
    numbers on its Count axis only; the other axis is the one of the main frame."""
    if layout is not None and layout["kind"] == "marginal" and base in ("x", "y"):
        return layer == 0 or (layer, base) in ((1, "y"), (2, "x"))
    return title_default(layout, count, layer, base)


def trims_top_label(layout, layer, base):
    """True for the Y axis of a stacked panel whose top edge touches the panel above: its top label would
    overprint the bottom label of that panel."""
    return (layout is not None and layout["kind"] == "stacked-panels" and base == "y" and layer > 0
            and gap_mm(layout) < 1.0)


def _nice(value):
    return float(f"{value:.2g}") if math.isfinite(value) and value > 0 else 1.0


def offset_steps(layout, x_ptp, y_ptp):
    """(x step, y step) between two neighbouring series, in data units. Values the layout does not hold are
    chosen from the spread of the data: Offset Lines stand apart, a Waterfall overlaps."""
    waterfall = layout["kind"] == "waterfall"
    auto_x = _nice(x_ptp * 0.05) if waterfall else 0.0
    auto_y = _nice(y_ptp * (0.15 if waterfall else 1.1))
    x, y = layout.get("x_offset"), layout.get("y_offset")
    return (float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else auto_x,
            float(y) if isinstance(y, (int, float)) and not isinstance(y, bool) else auto_y)


def histogram(values, bins=None):
    """(bin centers, counts) of the finite values. `bins` defaults to Sturges' rule, at least 5."""
    v = np.asarray(values, dtype=float)
    v = v[np.isfinite(v)]
    if not v.size:
        return np.empty(0), np.empty(0)
    n = bins if isinstance(bins, int) and not isinstance(bins, bool) and bins >= 1 else max(5, math.ceil(math.log2(v.size)) + 1)
    counts, edges = np.histogram(v, bins=min(n, 200))
    return (edges[:-1] + edges[1:]) / 2, counts.astype(float)


# The layout kinds whose series are chosen one by one in the Plot picker: one per layer for the axes and panels,
# all on one layer for the offset kinds.
SLOT_KINDS = ("double-y", "multi-y", "panels", "stacked-panels", "offset-lines", "waterfall")
ONE_LAYER_KINDS = ("offset-lines", "waterfall")


def max_slots(kind):
    """How many series the picker lets a SLOT_KINDS graph start with: one per layer, or no limit on one layer."""
    return None if kind in ONE_LAYER_KINDS else MAX_LAYERS


def slot_settings(kind, slots):
    """A new graph of a SLOT_KINDS layout from (book, sheet, X column or None, Y column) per series: the axes of
    Double Y and Multiple Y Axes, the panels, or the curves of Offset Lines and Waterfall. Each may come from its
    own sheet and use its own X column."""
    series = []
    limit = max_slots(kind)
    for n, (book, sheet, x, y) in enumerate(slots if limit is None else slots[:limit]):
        s = {"book": book.name, "sheet": sheet.name, "x": x.name if x is not None else "", "y": y.name,
             "y_id": y.id, "kind": SERIES_KIND[kind], "style": {}}
        if kind not in ONE_LAYER_KINDS:
            s["layer"] = n
        if x is not None:
            s["x_id"] = x.id
        series.append(s)
    return _finish(series, kind)

def layout_settings(book, sheet, columns, kind):
    """The settings of a new graph of a layout kind, from the selected columns."""
    series = st.make_series(book, sheet, columns, SERIES_KIND[kind])
    need = MIN_Y_COLUMNS[kind]
    if len(series) < need:
        raise ValueError(f"Needs {_COLUMN_WORDS[need]} Y column{'s' if need > 1 else ''}.")
    if kind == "marginal":
        series = series[:1]
    for k, s in enumerate(series):
        if kind == "double-y":
            s["layer"] = 0 if k == 0 else 1
        elif kind in ("multi-y", "panels", "stacked-panels"):
            s["layer"] = min(k, MAX_LAYERS - 1)
    return _finish(series, kind)


def _finish(series, kind):
    count = layer_count({"series": series}, {"kind": kind})
    layers = [{} for _ in range(count)]
    settings = {"series": series, "layers": layers, "layout": {"kind": kind}}
    # What the layout set outside its own keys, so that leaving the layout can take it back.
    applied = {}
    if kind == "multi-y":
        # Axes beyond the first extra one stand outside the frame, so their ticks point outward.
        for layer in layers[2:]:
            layer["y_tick_dir"] = "out"
        if count > 2:
            page = dict(st.DEFAULTS["page"])
            page["width_mm"] = round(page["width_mm"] + EXTRA_AXIS_WIDTH_MM * (count - 2), 2)
            settings["page"] = page
            applied["page"] = {"width_mm": page["width_mm"], "was_mm": st.DEFAULTS["page"]["width_mm"]}
    if kind in ("panels", "stacked-panels", "marginal"):
        settings["legend"] = {"show": False}
        settings["text"] = {"tick_pt": 12.0, "title_pt": 14.0}
        applied["legend"] = {"show": False}
        applied["text"] = {"tick_pt": 12.0, "title_pt": 14.0}
    if applied:
        settings["layout"]["applied"] = applied
    return settings

def _undo_applied(settings, applied):
    """Take back the values the layout set, unless the user has changed them since."""
    for key in ("legend", "text"):
        recorded, current = applied.get(key), settings.get(key)
        if isinstance(recorded, dict) and isinstance(current, dict):
            for name, value in recorded.items():
                if current.get(name) == value:
                    del current[name]
            if not current:
                settings.pop(key)
    recorded, page = applied.get("page"), settings.get("page")
    if isinstance(recorded, dict) and isinstance(page, dict) and page.get("width_mm") == recorded.get("width_mm"):
        if recorded.get("was_mm") == st.DEFAULTS["page"]["width_mm"]:
            del page["width_mm"]
        else:
            page["width_mm"] = recorded["was_mm"]
        if not page:
            settings.pop("page")


def remove_layout(settings):
    """Turn a layout graph into an ordinary one-layer graph (in place)."""
    layout = settings.pop("layout", None)
    if isinstance(layout, dict) and isinstance(layout.get("applied"), dict):
        _undo_applied(settings, layout["applied"])
    layers = settings.get("layers")
    if isinstance(layers, list):
        del layers[1:]
    for s in settings.get("series", []):
        if isinstance(s, dict):
            s.pop("layer", None)
    return settings
