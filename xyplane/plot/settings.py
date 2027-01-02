"""Graph.settings: defaults, lookups and graph-format copy.

Keys (all optional, missing keys take the defaults below):
  page {width_mm, height_mm, background}
  frame {left_mm, top_mm, width_mm, height_mm, line_width, color}
  text {family, tick_pt, title_pt, color}      ticks {major_pt, minor_pt, width_pt, label_gap_pt}
  legend {show, place, font_pt, line_width, line_color, text_color, fill, fill_color}
  color_scale {map, reverse}  The colors of heights (see xyplane.plot.color_scale).
  series [{book, sheet, x, y, y_err, x_id, y_id, y_err_id, kind, style{}, name, layer, hidden,
           y2, y2_id (Fill Between, Floating Column), label, label_id (Line Series)}]
    `hidden` True keeps the series in the graph but does not draw it. Missing is shown.
  all_series {kind, style{}, colors[hex], symbols[{marker, fill, pattern}], lines[dash], borders[dash]}
    Values for every series.
    A series' own style wins; the lists are used by series position and start again at the end.
  layers [{x_range, x_scale, x_step, x_title, x_minor, x_ticks, x_labels, x_line, y_*, top_*, right_*}]
  layout {kind, ...}  Several Y axes or several frames (see LAYOUT_KINDS and xyplane.plot.layout). Series choose
    their layer with `layer`. Without this key only layers[0] is drawn and series on other layers are ignored.
  annotations [{id, type, name, ...}]
  stat_plot {kind, columns: [column id, ...], report, options, colors}  Statistical graph inputs. Report plots use
    analysis output. `colors` {element key: hex} holds the picked colors (see PlotData.color).
  view_3d {turn, tilt}  Degrees from the default view of a 3D graph. Missing or 0, 0 is the default view.
  floor_grid_3d  False hides the floor grid of a 3D graph. Missing is on.
An axis of layer n > 0 is named like its layer-0 axis plus the number n + 1 ("y2", "x3"). Its options are the
`{x,y,top,right}_*` keys of layers[n].
"""

import copy
import re
import uuid

from xyplane.model import x_for

PT_PER_MM = 72.0 / 25.4
# The stat_plot kinds that draw a 3D box (see xyplane.plot.render.Box3D).
KINDS_3D = ("surface", "scatter-3d", "bars-3d", "trajectory-3d", "vector-3d", "waterfall-3d")

PALETTE = ("#515151", "#F14040", "#1A6FDF", "#37AD6B", "#B177DE", "#CC9900",
           "#00CBCC", "#7D4E4E", "#8E8E00", "#FB6501", "#6699CC", "#6FB802")
FIRST_LINE_COLOR = "#000000"
MARKER_ORDER = ("square", "circle", "triangle_up", "triangle_down", "diamond")
MARKER_FILLS = ("solid", "light", "white", "none")
# Files saved before the symbol fill list existed hold "filled" and "hollow".
_MARKER_FILL_ALIASES = {"filled": "solid", "hollow": "white"}
FILL_PATTERNS = ("none", "horiz", "vert", "diag_right", "diag_left", "grid", "diag_cross", "dots")
# The old "cross" was a square crosshatch, which is what "grid" is now; "cross" no longer means that.
_PATTERN_ALIASES = {"solid": "none", "cross": "grid"}
DASHES = ("solid", "dash", "dot", "dashdot", "dashdotdot", "shortdash", "shortdot", "shortdashdot")
SERIES_DASHES = ("solid", "dash", "dot", "dashdot", "longdash")
_SERIES_DASH_ALIASES = {"dashdotdot": "dashdot", "shortdash": "dash", "shortdot": "dot", "shortdashdot": "dashdot"}
ERR_STYLES = ("bars", "band")
ERR_DIRECTIONS = ("both", "plus", "minus")
# The error bar color and the border color are one of these words or a hex color.
ERR_COLORS = ("series", "black")
LIST_MAX = 10
ERR_DEFAULTS = {"err_show": True, "err_style": "bars", "err_dir": "both", "err_cap": 6.0, "err_color": "series"}
BAR_WIDTH_DEFAULT = 80.0
KINDS = ("line", "scatter", "line+symbol", "column", "bar", "area",
         "drop_lines", "line_series", "fill_between", "grouped_columns", "floating_column")
KIND_LABELS = {"line": "Line", "scatter": "Scatter", "line+symbol": "Line + Symbol",
               "column": "Column", "bar": "Bar", "area": "Area", "drop_lines": "Drop Lines",
               "line_series": "Line Series", "fill_between": "Fill Between",
               "grouped_columns": "Grouped Columns", "floating_column": "Floating Column"}
# Which kinds draw which element. The Properties sections and the renderer both read these.
COLUMN_KINDS = ("column", "bar", "grouped_columns", "floating_column")
SYMBOL_KINDS = ("scatter", "line+symbol", "drop_lines")
LINE_KINDS = ("line", "line+symbol", "area", "line_series", "fill_between")
FILL_KINDS = ("area", "fill_between")
# These two take a second Y column instead of an error column.
NO_ERROR_KINDS = ("fill_between", "floating_column")
BAR_DIRECTIONS = ("vertical", "horizontal")
BORDER_COLORS = ("black", "series", "none")
DROP_TARGETS = ("x", "y", "both")
_KIND_ALIASES = {"symbol": "scatter", "box": "column", "hist": "column", "line_symbol": "line+symbol"}
# "free" is where the user dragged the legend: legend x_mm, y_mm from the top left of the frame to its top left.
LEGEND_PLACES = ("inside_top_left", "inside_top_right", "inside_bottom_right", "outside_left", "outside_right", "free")
AXES = ("x", "y", "top", "right")
AXIS_LABELS = {"x": "X axis", "y": "Y axis", "top": "Top axis", "right": "Right axis"}
# Graph kinds that need more than one layer or an offset between series. Y_AXIS_LAYOUTS add Y axes to one frame,
# PANEL_LAYOUTS give each layer its own frame, OFFSET_LAYOUTS shift the series of one layer against each other.
Y_AXIS_LAYOUTS = ("double-y", "multi-y")
PANEL_LAYOUTS = ("panels", "stacked-panels", "marginal")
OFFSET_LAYOUTS = ("offset-lines", "waterfall")
LAYOUT_KINDS = Y_AXIS_LAYOUTS + PANEL_LAYOUTS + OFFSET_LAYOUTS
ANNOTATION_TYPES = ("text", "line", "arrow", "rect", "ellipse")
ANNOTATION_LABELS = {"text": "Text", "line": "Line", "arrow": "Arrow", "rect": "Rectangle", "ellipse": "Ellipse"}

DEFAULTS = {
    "page": {"width_mm": 272.29, "height_mm": 208.45, "background": "#FFFFFF"},
    "frame": {"left_mm": 55.26, "top_mm": 18.48, "width_mm": 185.76, "height_mm": 149.61,
              "line_width": 1.5, "color": "#000000"},
    "text": {"family": "Arial", "tick_pt": 18.0, "title_pt": 22.0, "color": "#000000"},
    "ticks": {"major_pt": 8.0, "minor_pt": 4.0, "width_pt": 1.5, "label_gap_pt": 10.0},
    "legend": {"show": True, "place": "inside_top_left", "font_pt": 22.0, "line_width": 0.5,
               "line_color": "#000000", "text_color": "#000000", "fill": False, "fill_color": "#FFFFFF"},
    "color_scale": {"map": "spectrum", "reverse": False},
}
AXIS_DEFAULTS = {
    "scale": "linear", "minor": 1, "ticks": True, "line": True, "reverse": False,
    "tick_dir": "in", "tick_color": "", "title_color": "",
    "label_format": "decimal", "label_decimals": -1, "label_rotation": 0.0,
    "label_color": "", "label_bold": False, "label_italic": False,
    "grid_major": False, "grid_major_color": "#DCE4EC", "grid_major_dash": "solid", "grid_major_width": 0.5,
    "grid_minor": False, "grid_minor_color": "#EEF2F6", "grid_minor_dash": "dot", "grid_minor_width": 0.5,
}

ANNOTATION_DEFAULTS = {
    "text": {"text": "Text", "x_mm": 100.0, "y_mm": 100.0, "font_pt": 18.0, "bold": False, "italic": False,
             "color": "#000000", "rotation": 0.0, "box_width": 0.0, "box_color": "#000000", "fill": False,
             "fill_color": "#FFFFFF", "padding": 3.0, "family": "Arial"},
    "line": {"x1": 0.0, "y1": 0.0, "x2": 1.0, "y2": 1.0, "color": "#000000", "width": 1.5, "dash": "solid",
             "head_start": False, "head_end": False, "head_size": 10.0},
    "arrow": {"x1": 0.0, "y1": 0.0, "x2": 1.0, "y2": 1.0, "color": "#000000", "width": 1.5, "dash": "solid",
              "head_start": False, "head_end": True, "head_size": 10.0},
    "rect": {"x_mm": 100.0, "y_mm": 100.0, "w_mm": 30.0, "h_mm": 20.0, "color": "#000000", "width": 1.0,
             "dash": "solid", "fill": False, "fill_color": "#FFFFFF", "fill_opacity": 1.0},
    "ellipse": {"x_mm": 100.0, "y_mm": 100.0, "w_mm": 30.0, "h_mm": 20.0, "color": "#000000", "width": 1.0,
                "dash": "solid", "fill": False, "fill_color": "#FFFFFF", "fill_opacity": 1.0},
}

_MISSING = object()
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def canon_kind(kind):
    kind = _KIND_ALIASES.get(kind, kind)
    return kind if kind in KINDS else "line+symbol"


def merged(defaults, given):
    out = copy.deepcopy(defaults)
    if isinstance(given, dict):
        out.update(copy.deepcopy(given))
    return out


def effective(settings):
    """The settings with every default filled in. The result is a copy; edit Graph.settings, not this."""
    eff = {k: merged(v, settings.get(k)) for k, v in DEFAULTS.items()}
    layers = settings.get("layers")
    eff["layer"] = dict(layers[0]) if isinstance(layers, list) and layers and isinstance(layers[0], dict) else {}
    eff["layers"] = [dict(l) if isinstance(l, dict) else {} for l in layers] if isinstance(layers, list) and layers else [{}]
    eff["layout"] = active_layout(settings)
    eff["series"] = [s for s in settings.get("series", []) if isinstance(s, dict)]
    eff["all_series"] = copy.deepcopy(settings["all_series"]) if isinstance(settings.get("all_series"), dict) else {}
    eff["annotations"] = [a for a in settings.get("annotations", []) if isinstance(a, dict) and a.get("type") in ANNOTATION_TYPES]
    return eff


def is_layout_kind(kind):
    return kind in LAYOUT_KINDS


def active_layout(settings):
    """The layout dict of a graph, or None for an ordinary one-layer graph. A graph with a statistical plot never
    has a layout."""
    layout = settings.get("layout")
    if isinstance(layout, dict) and layout.get("kind") in LAYOUT_KINDS and not settings.get("stat_plot"):
        return layout
    return None


def in_view(settings, series):
    """True when the series is drawn: on layer 0, or on any layer when the graph has a layout."""
    return isinstance(series, dict) and (int(series.get("layer", 0) or 0) == 0 or active_layout(settings) is not None)


def axis_name(base, layer=0):
    return base if layer == 0 else f"{base}{layer + 1}"


def split_axis(name):
    """(layer, base) of an axis name: "x" -> (0, "x"), "y3" -> (2, "y"), "top2" -> (1, "top")."""
    base = name.rstrip("0123456789")
    digits = name[len(base):]
    return (max(int(digits) - 1, 0) if digits else 0), base


def axis_label(name):
    layer, base = split_axis(name)
    return AXIS_LABELS[base] if layer == 0 else f"{AXIS_LABELS[base]} {layer + 1}"


def axis_option(layer, axis, key, default=_MISSING):
    full = f"{axis}_{key}"
    if full in layer:
        return layer[full]
    if default is not _MISSING:
        return default
    if key == "labels":
        return axis in ("x", "y")
    return AXIS_DEFAULTS.get(key)


def canon_marker_fill(value):
    value = _MARKER_FILL_ALIASES.get(value, value)
    return value if value in MARKER_FILLS else "solid"


def canon_pattern(value):
    value = _PATTERN_ALIASES.get(value, value)
    return value if value in FILL_PATTERNS else "none"


def _word_or_hex(value, words, default):
    return value if value in words or (isinstance(value, str) and _HEX.match(value)) else default


def drawn_color(value, series_color):
    """The color that a border or error bar color setting draws: a hex color, or the word for one."""
    return {"series": series_color, "black": "#000000"}.get(value, value)


def canon_series_dash(value):
    value = _SERIES_DASH_ALIASES.get(value, value)
    return value if value in SERIES_DASHES else "solid"


def _listed(all_series, key, index):
    """The entry of an All series list that series `index` takes. A series past the end starts the list again."""
    items = all_series.get(key) if isinstance(all_series, dict) else None
    if isinstance(items, list) and items:
        return items[index % len(items)]
    return None


def series_style(series, index, kind=None, all_series=None):
    """The full style of one series. Highest first: the series' own values, the single values of All series, the
    All series lists (colors, symbols, line styles) by position, then automatic values."""
    base_kind = all_series.get("kind") if isinstance(all_series, dict) else None
    kind = canon_kind((series.get("kind") or base_kind) if kind is None else kind)
    base_st = all_series.get("style") if isinstance(all_series, dict) and isinstance(all_series.get("style"), dict) else {}
    st = series.get("style") if isinstance(series.get("style"), dict) else {}

    def pick(key, fallback):
        if key in st and st[key] not in (None, ""):
            return st[key]
        if key in base_st and base_st[key] not in (None, ""):
            return base_st[key]
        return fallback

    listed_color = _listed(all_series, "colors", index)
    auto = listed_color if isinstance(listed_color, str) else (
        FIRST_LINE_COLOR if index == 0 and kind == "line" else PALETTE[index % len(PALETTE)])
    color = pick("color", auto)
    symbol = _listed(all_series, "symbols", index)
    symbol = symbol if isinstance(symbol, dict) else {}
    listed_dash = _listed(all_series, "lines", index)
    listed_border = _listed(all_series, "borders", index)
    linewidth = pick("linewidth", 0.5)
    out = {
        "color": color,
        "linewidth": linewidth,
        "dash": canon_series_dash(pick("dash", listed_dash if isinstance(listed_dash, str) else "solid")),
        "marker": pick("marker", symbol.get("marker") or MARKER_ORDER[index % len(MARKER_ORDER)]),
        "markersize": pick("markersize", 9.0),
        "marker_color": pick("marker_color", color),
        "marker_fill": canon_marker_fill(pick("marker_fill", symbol.get("fill", "solid"))),
        "marker_pattern": canon_pattern(pick("marker_pattern", symbol.get("pattern", "none"))),
        "opacity": pick("opacity", 0.4 if kind in FILL_KINDS else 1.0),
        "fill_pattern": canon_pattern(pick("fill_pattern", "none")),
        "bar_width": pick("bar_width", BAR_WIDTH_DEFAULT),
        "bar_dir": pick("bar_dir", "horizontal" if kind == "bar" else "vertical"),
        "stack": bool(pick("stack", False)),
        # A file saved before the border had its own keys took the border width from the line width.
        "border_color": pick("border_color", "black"),
        "border_width": pick("border_width", linewidth),
        "border_dash": canon_series_dash(pick("border_dash", listed_border if isinstance(listed_border, str) else "solid")),
        "drop_to": pick("drop_to", "x"),
        "drop_width": pick("drop_width", 0.5),
        "drop_dash": canon_series_dash(pick("drop_dash", "dash")),
        "err_show": bool(pick("err_show", ERR_DEFAULTS["err_show"])),
        "err_style": pick("err_style", ERR_DEFAULTS["err_style"]),
        "err_dir": pick("err_dir", ERR_DEFAULTS["err_dir"]),
        "err_cap": pick("err_cap", ERR_DEFAULTS["err_cap"]),
        "err_width": pick("err_width", max(linewidth, 0.75)),
        "err_color": pick("err_color", ERR_DEFAULTS["err_color"]),
    }
    for key, allowed in (("err_style", ERR_STYLES), ("err_dir", ERR_DIRECTIONS)):
        if out[key] not in allowed:
            out[key] = ERR_DEFAULTS[key]
    for key, allowed, fallback in (("bar_dir", BAR_DIRECTIONS, "horizontal" if kind == "bar" else "vertical"),
                                   ("drop_to", DROP_TARGETS, "x")):
        if out[key] not in allowed:
            out[key] = fallback
    out["err_color"] = _word_or_hex(out["err_color"], ERR_COLORS, ERR_DEFAULTS["err_color"])
    out["border_color"] = _word_or_hex(out["border_color"], BORDER_COLORS, "black")
    return out


def draw_kind(kind, style):
    """The kind the renderer draws. A Column or Bar series whose Direction says otherwise is drawn the other way."""
    if kind in ("column", "bar"):
        return "bar" if style["bar_dir"] == "horizontal" else "column"
    return kind


def new_id():
    return uuid.uuid4().hex[:8]


def new_annotation(kind, settings, **values):
    """A new annotation dict named "Text 1", "Arrow 2" and so on. The caller stores it."""
    n = 1 + sum(1 for a in settings.get("annotations", []) if a.get("type") == kind)
    names = {a.get("name") for a in settings.get("annotations", [])}
    while f"{ANNOTATION_LABELS[kind]} {n}" in names:
        n += 1
    ann = {"id": new_id(), "type": kind, "name": f"{ANNOTATION_LABELS[kind]} {n}"}
    ann.update(copy.deepcopy(ANNOTATION_DEFAULTS[kind]))
    ann.update(values)
    return ann


def get_path(root, path, default=None):
    cur = root
    for key in path:
        try:
            cur = cur[key]
        except (KeyError, IndexError, TypeError):
            return default
    return cur


def set_path(root, path, value):
    """Set root[path[0]][path[1]]... and create the dicts on the way. `DELETE` removes the key."""
    cur = root
    for key, nxt in zip(path[:-1], path[1:]):
        if isinstance(cur, list):
            while len(cur) <= key:
                cur.append({})
        elif not isinstance(cur.get(key), (dict, list)):
            cur[key] = [] if isinstance(nxt, int) else {}
        cur = cur[key]
    if value is DELETE:
        if isinstance(cur, dict):
            cur.pop(path[-1], None)
    else:
        cur[path[-1]] = value


class _Delete:
    def __repr__(self):
        return "DELETE"


DELETE = _Delete()


def make_series(book, sheet, columns, kind):
    """Series dicts for a Plot command. Each numeric Y-role column is a Y, drawn against the nearest X to its
    left (among the selected X columns when the selection has any, else in the sheet; see model.x_for), and a
    YErr column goes to the nearest Y before it."""
    sheet_order = {c.id: n for n, c in enumerate(sheet.columns)}
    cols = sorted(columns, key=lambda c: sheet_order.get(c.id, 1 << 30))
    chosen_xs = [c for c in cols if c.role == "X" and c.is_numeric] or None
    ys = [c for c in cols if c.role == "Y" and c.is_numeric]
    if not ys:
        raise ValueError("Select at least one numeric Y column.")
    kind = canon_kind(kind)
    label = None
    if kind == "line_series":
        label = next((c for c in cols if c.role == "Label"), None) or next((c for c in sheet.columns if c.role == "Label"), None)
        if label is None:
            raise ValueError("Line Series needs a Label column.")
    seconds = {}
    if kind in NO_ERROR_KINDS:
        # Y columns pair up in order: the first of a pair is Y, the second is Second Y.
        if len(ys) < 2:
            raise ValueError(f"{KIND_LABELS[kind]} needs two Y columns.")
        seconds = {ys[n].id: ys[n + 1] for n in range(0, len(ys) - 1, 2)}
        ys = [ys[n] for n in range(0, len(ys) - 1, 2)]
    if kind == "grouped_columns" and len(ys) < 2:
        raise ValueError("Grouped Columns needs two Y columns.")
    out = []
    for y in ys:
        xcol = x_for(sheet.columns, y, chosen_xs)
        s = {"book": book.name, "sheet": sheet.name, "x": xcol.name if xcol else "", "y": y.name,
             "y_id": y.id, "kind": kind, "style": {}, "layer": 0}
        if xcol is not None:
            s["x_id"] = xcol.id
        if y.id in seconds:
            s["y2"], s["y2_id"] = seconds[y.id].name, seconds[y.id].id
        if label is not None:
            s["label"], s["label_id"] = label.name, label.id
        out.append(s)
    for e in (c for c in cols if c.role == "YErr" and c.is_numeric and kind not in NO_ERROR_KINDS):
        before = [s for s in out if sheet_order.get(s["y_id"], -1) < sheet_order.get(e.id, 1 << 30)]
        if before and "y_err" not in before[-1]:
            before[-1]["y_err"], before[-1]["y_err_id"] = e.name, e.id
    return out


# Graph format: what "Copy graph format" keeps.

_STYLE_AXIS_KEYS = ("minor", "ticks", "labels", "line")
_ALL_AXIS_KEYS = ("range", "scale", "step")


def extract_format(settings, scope):
    """A copy of the look of a graph. scope 'style' keeps only the look; 'all' adds ranges, scales, sizes
    and legend position. Data references, axis title text and annotations are never copied."""
    if scope not in ("style", "all"):
        raise ValueError(f"scope must be 'style' or 'all', not {scope!r}")
    eff = effective(settings)
    layer = eff["layer"]
    fmt = {"scope": scope,
           "text": copy.deepcopy(eff["text"]), "ticks": copy.deepcopy(eff["ticks"]),
           "frame": {k: eff["frame"][k] for k in ("line_width", "color")},
           "legend": {k: eff["legend"][k] for k in DEFAULTS["legend"] if k != "place"},
           "color_scale": copy.deepcopy(eff["color_scale"]),
           "axes": {ax: {k: layer[f"{ax}_{k}"] for k in _STYLE_AXIS_KEYS if f"{ax}_{k}" in layer} for ax in AXES},
           "series": [copy.deepcopy(s.get("style") or {}) for s in eff["series"]]}
    # The axes of the other layers of a multi-axis or panel graph are named "y2", "x3" and so on.
    # Range, scale and step of a layer's axis count even when no style key sits beside them.
    names = _STYLE_AXIS_KEYS + (_ALL_AXIS_KEYS if scope == "all" else ())
    for n, other in enumerate(eff["layers"][1:], start=1):
        for base in AXES:
            keys = {k: other[f"{base}_{k}"] for k in names if f"{base}_{k}" in other}
            if keys:
                fmt["axes"][axis_name(base, n)] = keys
    if scope == "all":
        fmt["frame"].update({k: eff["frame"][k] for k in ("left_mm", "top_mm", "width_mm", "height_mm")})
        fmt["page"] = {k: eff["page"][k] for k in ("width_mm", "height_mm", "background")}
        fmt["legend"]["place"] = eff["legend"]["place"]
        fmt["legend"].update({k: eff["legend"][k] for k in ("x_mm", "y_mm") if k in eff["legend"]})
        for ax in fmt["axes"]:
            n, base = split_axis(ax)
            source = layer if n == 0 else (eff["layers"][n] if n < len(eff["layers"]) else {})
            fmt["axes"][ax].update({k: source[f"{base}_{k}"] for k in _ALL_AXIS_KEYS if f"{base}_{k}" in source})
        fmt["kinds"] = [s.get("kind") for s in eff["series"]]
    return copy.deepcopy(fmt)


def apply_format(settings, fmt):
    """Paste a format onto settings (in place). Series styles go on in order; extra series go back to automatic."""
    for key in ("text", "ticks", "frame", "legend", "color_scale", "page"):
        if key in fmt:
            settings.setdefault(key, {}).update(copy.deepcopy(fmt[key]))
    layers = settings.setdefault("layers", [])
    if not layers:
        layers.append({})
    for ax, keys in fmt.get("axes", {}).items():
        n, base = split_axis(ax)
        while len(layers) <= n:
            layers.append({})
        layer = layers[n]
        stale = [f"{base}_{k}" for k in _STYLE_AXIS_KEYS + (_ALL_AXIS_KEYS if fmt.get("scope") == "all" else ())]
        for name in stale:
            layer.pop(name, None)
        layer.update({f"{base}_{k}": copy.deepcopy(v) for k, v in keys.items()})
    for i, s in enumerate(settings.get("series", [])):
        s["style"] = copy.deepcopy(fmt["series"][i]) if i < len(fmt["series"]) else {}
        kinds = fmt.get("kinds")
        if kinds and i < len(kinds) and kinds[i]:
            s["kind"] = kinds[i]
    return settings
