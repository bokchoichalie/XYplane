"""Registry of plot kinds that are not ordinary series (statistics, 3D, special coordinates).

To add a kind, add one module to this package. Every module here is imported on first use, so no list
needs a change. The module calls `register(PlotKind(...))` once for each kind it adds. The picker tile,
the plot command, the renderer and the plot type list in Properties find the kind by its name.

The picker tiles already carry their kind names (see `PLOT_TYPES` in `xyplane/ui/picker.py`). Register
a module under the name of the tile and the tile turns on. The graph stores
`settings["stat_plot"] = {"kind": name, "columns": [column id, ...], "options": {...}}`.

    import numpy as np
    from PySide6.QtCore import QPointF
    from xyplane.plot import kinds, statistical
    from xyplane.plot.render import draw_markers   # import names from the module; `xyplane.plot.render` is a function

    def inputs(columns):
        # The columns the kind plots, or [] when the selection cannot be plotted.
        numeric = [c for c in columns if c.is_numeric]
        return numeric[:2] if len(numeric) >= 2 else []

    def prepare(spec, columns):
        # Runs on every scene build. Raise ValueError when the data cannot be drawn.
        data = statistical.PlotData(titles=(columns[0].name, columns[1].name))
        data.extents = (columns[0].values, columns[1].values)   # data range for the auto axis range
        data.geometry = (columns[0].values, columns[1].values)  # anything draw() needs
        return data

    def draw(p, scene, geometry):
        # `p` is a QPainter in page pt, clipped to scene.frame. `scene.axes["x"].pos(values)` maps data
        # to page pt (cartesian kinds). Use the helpers named below for color, markers and text.
        x, y = geometry
        draw_markers(p, scene.axes["x"].pos(x), scene.axes["y"].pos(y), "circle", 6, "#1A6FDF")

    kinds.register(kinds.PlotKind("my-kind", "Needs two numeric columns.", inputs, prepare, draw))

Fields of PlotKind, after `kind`, `needs`, `inputs`, `prepare`, `draw`:
  axes      "cartesian" (default) keeps the four axes, and the graph draws `PlotData.series` as usual.
            "none" hides every axis and tick: 3D, polar and ternary kinds draw their own frame in `draw`.
  legend    True shows the legend (rows come from `PlotData.series`). The default is False.
  options   Default `stat_plot["options"]`, for example {"bins": 10}. The renderer gives them to
            `prepare` as spec["options"].
  hit       hit(scene, pt, geometry) -> target tuple such as ("frame",), or None. Optional.
  sections  sections(editor) -> [(name, build(section))]. They are added after the Frame sections of the
            graph in Properties. `section` has the usual helpers (num, combo, check, segment, note).
            Change an option with `editor.set_value(("stat_plot", "options", key), value, "Change ...")`
            and read it with `editor.graph.settings["stat_plot"].get("options", {})`.
  defaults  Extra graph settings merged when the graph is created, for example {"all_series": {...}}.
  rows      The rows of `options` (see `properties_section`). They give the allowed values to callers that have
            no Properties panel.
  color_scale  True when the kind colors by height, so Properties offers the color scales.

A kind lets the user pick a color by asking `data.color(key, label, automatic)` for it in `prepare`, with
`PlotData(picked=spec.get("colors"))`.

Helpers for `draw` live in `xyplane.plot.render` under public names: `draw_markers(p, px, py, marker, size,
color)`, `height_color(0..1, scene.eff["color_scale"])`, `draw_contour`, `draw_height_key(p, scene, low, high, title)`, `draw_arrow_head`,
`surface_projection(frame)`, `TextItem`, `text_size`, `make_pen`, `make_brush`, `marker_path`.
Import them with `from xyplane.plot.render import ...`. Each kind module can import `render` and `statistical`
at its top, because modules load only after both exist. Do not edit render.py, statistical.py, picker.py or
properties.py to add a kind.

Helpers in this package, so every kind reads options, titles axes and builds its section the same way:
  column_title(col)                       axis title of a column: long name and "(unit)".
  read_options(spec, defaults, rows)      saved options over the defaults, each value checked against its row.
  properties_section(title, defaults, rows)   the `sections` of a kind. A row is (control, key, label, *args):
                                          ("num", key, label, lo, hi, step, decimals, suffix),
                                          ("combo" or "segment", key, label, ((value, text), ...)),
                                          ("check", key, label, caption), ("color", key, label) and
                                          ("note", None, "", text).
  draw_color_bar(p, scene, low, high, title)  the height color key outside the right edge of the frame.
"""

import importlib
import math
import pkgutil
from dataclasses import dataclass, field
from typing import Callable, Optional

from PySide6.QtGui import QColor

_REGISTRY = {}
_loaded = False
_loading = False


@dataclass
class PlotKind:
    kind: str
    needs: str
    inputs: Callable
    prepare: Callable
    draw: Callable
    axes: str = "cartesian"
    legend: bool = False
    options: dict = field(default_factory=dict)
    hit: Optional[Callable] = None
    sections: Optional[Callable] = None
    defaults: dict = field(default_factory=dict)
    rows: tuple = ()
    color_scale: bool = False


def register(plot_kind):
    """Add a kind. A later registration of the same name replaces the earlier one."""
    if plot_kind.axes not in ("cartesian", "none"):
        raise ValueError(f"axes must be 'cartesian' or 'none', not {plot_kind.axes!r}")
    _REGISTRY[plot_kind.kind] = plot_kind
    return plot_kind


def unregister(kind):
    _REGISTRY.pop(kind, None)


def _load():
    global _loaded, _loading
    if _loaded or _loading:
        return
    # A module that fails to import must fail again on the next lookup, not leave a half-filled registry.
    _loading = True
    try:
        for info in pkgutil.iter_modules(__path__):
            if not info.name.startswith("_"):
                importlib.import_module(f"{__name__}.{info.name}")
        _loaded = True
    finally:
        _loading = False


def get(kind):
    """The PlotKind registered under this name, or None."""
    _load()
    return _REGISTRY.get(kind)


def has(kind):
    return get(kind) is not None


def names():
    _load()
    return set(_REGISTRY)


# Shared by the kind modules

def column_title(col):
    """The axis title of a column: the long name when there is one, then the unit in parentheses."""
    base = col.long_name or col.name
    return f"{base} ({col.unit})" if col.unit else base


def number(value, default, lo=None, hi=None, integer=False):
    """`value` as a finite number cut to lo..hi, or `default` when it is not a number. A saved file can hold any text."""
    try:
        v = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if not math.isfinite(v):
        return default
    if lo is not None:
        v = max(v, lo)
    if hi is not None:
        v = min(v, hi)
    return int(round(v)) if integer else v


def choice(value, allowed, default):
    try:
        return value if value in allowed else default
    except (TypeError, ValueError):
        return default


def flag(value, default):
    return bool(value) if isinstance(value, (bool, int)) else default


def color_text(value, default):
    return value if isinstance(value, str) and QColor(value).isValid() else default


def read_options(spec, defaults, rows=()):
    """The options of `spec` over `defaults`. A value that does not fit its row (see `properties_section`) is
    replaced by the default, or cut to the range of the Properties control. Keys that are not in `defaults` are dropped."""
    saved = spec.get("options") if isinstance(spec.get("options"), dict) else {}
    merged = {key: saved.get(key, default) for key, default in defaults.items()}
    for control, key, _, *args in rows:
        if key not in defaults:
            continue
        default, value = defaults[key], merged[key]
        if control == "num":
            integer = isinstance(default, int) and not isinstance(default, bool)
            merged[key] = number(value, default, args[0], args[1], integer)
        elif control in ("combo", "segment"):
            merged[key] = choice(value, [v for v, _ in args[0]], default)
        elif control == "check":
            merged[key] = flag(value, default)
        elif control == "color":
            merged[key] = color_text(value, default)
    return merged


def properties_section(title, defaults, rows):
    """`sections` of a kind: one Properties section named like the picker tile, with a control for each row."""
    def sections(editor):
        def current():
            return read_options(editor.graph.settings.get("stat_plot") or {}, defaults, rows)

        def build(s):
            for control, key, label, *args in rows:
                if control == "note":
                    s.note(args[0])
                    continue
                get = lambda key=key: current()[key]
                put = lambda value, key=key, label=label: editor.set_value(
                    ("stat_plot", "options", key), value, f"Change {label}")
                if control in ("combo", "segment"):
                    getattr(s, control)(label, args[0], get, put)
                elif control == "check":
                    s.check(label, get, put, *args)
                elif control == "color":
                    s.color(label, get, put)
                else:
                    s.num(label, get, put, *args)
        return [(title, build)]
    return sections


def draw_color_bar(p, scene, low, high, title):
    """The height color key outside the right edge of the frame, so the data stay visible."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from xyplane.plot import scale as sc
    from xyplane.plot.render import TextItem, height_color, make_pen

    p.save()
    p.setClipRect(scene.page_rect)
    f = scene.frame
    left, width, steps = f.right() + 14, 12.0, 60
    for i in range(steps):
        p.fillRect(QRectF(left, f.top() + i * f.height() / steps, width, f.height() / steps + 0.2),
                   height_color(1 - i / (steps - 1), scene.eff["color_scale"]))
    p.setBrush(Qt.NoBrush)
    p.setPen(make_pen("#617181", 0.75))
    p.drawRect(QRectF(left, f.top(), width, f.height()))
    for v in sc.make_ticks(low, high).major:
        if low <= v <= high:
            py = f.bottom() - (v - low) / (high - low) * f.height()
            p.drawLine(QPointF(left + width - 3, py), QPointF(left + width, py))
            TextItem(f"{v:.4g}", left + width + 5, py, 10, "ml").draw(p)
    TextItem(title, left, f.top() - 8, 12, "bl").draw(p)
    p.restore()
