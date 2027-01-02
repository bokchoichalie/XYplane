"""Read and change the look of a graph by name, for callers that have no Properties panel.

`describe(settings)` lists the look and `change(settings, changes)` takes the same keys:

  page, frame, text, ticks, legend, color_scale   {key: value}
  axes         {"x": {key: value}, "y2": {...}}         keys of AXIS_KEYS
  series       {position or name: {key: value}}         None instead of the dict removes the series
  all_series   {key: value}                             values for every series, and lists by position
  options      {key: value}                             the options of the graph kind
  colors       {element key: color}                     the elements of a statistical graph
  annotations  {name or id: {key: value}}               None instead of the dict removes the annotation
  view_3d      {"turn": degrees, "tilt": degrees}       3D kinds
  floor_grid_3d   true or false                         3D kinds

The value None puts a key back to automatic. The limits are those of the Properties panel. A key or a value that does
not fit raises ValueError, and nothing changes.
"""

import copy
import math

from PySide6.QtGui import QColor

from xyplane.plot import color_scale, kinds, scale
from xyplane.plot import layout as plot_layout
from xyplane.plot import settings as st

MARKERS = st.MARKER_ORDER + ("triangle_left", "triangle_right", "pentagon", "hexagon", "star", "plus", "cross",
                             "asterisk", "hline", "vline")
SECTIONS = ("page", "frame", "text", "ticks", "legend", "color_scale")
AXIS_KEYS = {"range": None, "step": None, "title": None, "labels": True, **st.AXIS_DEFAULTS}
STYLE_KEYS = {**st.series_style({}, 0, "line+symbol"), "size_by": None, "color_by": None, "display": "points"}
SERIES_KEYS = {"name": "", "kind": "", "hidden": False, "layer": 0, "masked": [], "x": "", "y": "", "yerr": ""}
LIST_KEYS = {"colors": "color", "symbols": "marker", "lines": "dash", "borders": "border_dash"}

_DASH_KEYS = ("dash", "border_dash", "drop_dash")
_CHOICES = {
    "place": st.LEGEND_PLACES, "scale": ("linear", "log10"), "tick_dir": ("in", "out", "both"),
    "label_format": ("decimal", "scientific", "engineering", "thousands"),
    "grid_major_dash": st.DASHES, "grid_minor_dash": st.DASHES, "marker": MARKERS, "marker_fill": st.MARKER_FILLS,
    "marker_pattern": st.FILL_PATTERNS, "fill_pattern": st.FILL_PATTERNS, "bar_dir": st.BAR_DIRECTIONS,
    "map": tuple(color_scale.LABELS), "drop_to": st.DROP_TARGETS, "err_style": st.ERR_STYLES,
    "err_dir": st.ERR_DIRECTIONS, "display": ("points", "density"),
    **{key: st.SERIES_DASHES for key in _DASH_KEYS},
}
# Colors that also take a word.
_COLOR_WORDS = {"border_color": st.BORDER_COLORS, "err_color": st.ERR_COLORS}
# Limits of numbers, as the Properties panel has them. Other numbers go from 0 to 1000.
_LIMITS = {
    "page.width_mm": (20, 2000), "page.height_mm": (20, 2000), "frame.width_mm": (1, 2000),
    "frame.height_mm": (1, 2000), "frame.left_mm": (0, 2000), "frame.top_mm": (0, 2000),
    "tick_pt": (4, 100), "title_pt": (4, 100), "font_pt": (4, 200), "x_mm": (-2000, 2000), "y_mm": (-2000, 2000),
    "w_mm": (-2000, 2000), "h_mm": (-2000, 2000), "minor": (0, 9), "label_decimals": (-1, 15),
    "label_rotation": (-90, 90), "rotation": (-360, 360), "opacity": (0, 1), "fill_opacity": (0, 1),
    "markersize": (1, 60), "bar_width": (1, 100), "linewidth": (0.05, 20), "err_cap": (0, 30),
    "layer": (0, plot_layout.MAX_LAYERS - 1), "turn": (-360, 360), "tilt": (-90, 90),
    **{key: (-1e300, 1e300) for key in ("x1", "y1", "x2", "y2")},
}
_WHOLE = ("minor", "label_decimals", "layer")
_REMOVE = object()


# Checks

def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _is_color(value):
    return isinstance(value, str) and QColor(value).isValid()


def _listed(values):
    return ", ".join(str(v) for v in values)


def _known(given, allowed, what):
    if not isinstance(given, dict):
        raise ValueError(f"{what} must be an object of keys and values.")
    unknown = [k for k in given if k not in allowed]
    if unknown:
        raise ValueError(f"Unknown key '{unknown[0]}' in {what}. Keys: {_listed(allowed)}.")


def _checked(key, value, default, section="", choices=None):
    """`value` when it fits `key`; the default tells the type."""
    choices = choices or _CHOICES.get(key)
    if choices is not None:
        if value not in choices:
            raise ValueError(f"{key} must be one of: {_listed(choices)}.")
        return value
    if isinstance(default, bool):
        if not isinstance(value, bool):
            raise ValueError(f"{key} must be true or false.")
        return value
    if isinstance(default, (int, float)):
        low, high = _LIMITS.get(f"{section}.{key}") or _LIMITS.get(key) or (0, 1000)
        if not _is_number(value) or not low <= value <= high or (key in _WHOLE and value != int(value)):
            raise ValueError(f"{key} must be a {'whole ' if key in _WHOLE else ''}number from {low:g} to {high:g}.")
        return int(value) if key in _WHOLE else value
    if key in _COLOR_WORDS:
        if value not in _COLOR_WORDS[key] and not _is_color(value):
            raise ValueError(f"{key} must be one of: {_listed(_COLOR_WORDS[key])}, or a color such as '#1A6FDF'.")
        return value if value in _COLOR_WORDS[key] else QColor(value).name()
    if key.endswith("color") or key == "background":
        # An empty axis color follows the text or frame color.
        if not _is_color(value) and not (value == "" and default == ""):
            raise ValueError(f"{key} must be a color such as '#1A6FDF'.")
        return value
    if not isinstance(value, str):
        raise ValueError(f"{key} must be text.")
    return value


def _put(target, key, value):
    if value is _REMOVE:
        target.pop(key, None)
    else:
        target[key] = value


# Options of a graph kind

def kind_options(kind):
    """(defaults, rows) of the options that `kind` has; both are empty for a kind without options."""
    registered = kinds.get(kind)
    if registered is not None:
        return registered.options, [r for r in registered.rows if r[1] in registered.options]
    defaults = plot_layout.OPTIONS.get(kind, {})
    return defaults, [r for r in plot_layout.OPTION_ROWS if r[1] in defaults]


def option_summary(kind):
    """{option: {"default", and "choices" or "min" and "max"}} of a graph kind."""
    defaults, rows = kind_options(kind)
    out = {key: {"default": default} for key, default in defaults.items()}
    for control, key, _label, *args in rows:
        if control == "num":
            out[key].update(min=args[0], max=args[1])
        elif control in ("combo", "segment"):
            out[key]["choices"] = [value for value, _text in args[0]]
        elif control == "check":
            out[key]["choices"] = [True, False]
    return out


def check_options(kind, given):
    """`given` when every option belongs to `kind` and has an allowed value."""
    defaults, rows = kind_options(kind)
    if not isinstance(given, dict):
        raise ValueError("options must be an object of keys and values.")
    for key in given:
        if key not in defaults:
            have = f"Options: {_listed(defaults)}." if defaults else "It has no options."
            raise ValueError(f"Kind '{kind}' has no option '{key}'. {have}")
    row_of = {row[1]: row for row in rows}
    out = {}
    for key, value in given.items():
        default = defaults[key]
        control, _key, _label, *args = row_of.get(key, ("num", key, "", -1e300, 1e300))
        if value is None:
            out[key] = copy.deepcopy(default)
        elif control == "num":
            whole = (isinstance(default, int) and not isinstance(default, bool)) or key in ("cols", "bins")
            if not _is_number(value) or not args[0] <= value <= args[1] or (whole and value != int(value)):
                raise ValueError(f"{key} must be a {'whole ' if whole else ''}number from {args[0]:g} to {args[1]:g}.")
            out[key] = int(value) if whole else value
        elif control in ("combo", "segment"):
            choices = [v for v, _text in args[0]]
            if value not in choices:
                raise ValueError(f"{key} must be one of: {_listed(choices)}.")
            out[key] = value
        else:
            out[key] = _checked("color" if control == "color" else key, value, default)
    return out


def graph_kind(settings):
    """The kind that owns the options of a graph: its statistical kind or its layout, or None."""
    spec = settings.get("stat_plot")
    if isinstance(spec, dict):
        return spec.get("kind")
    layout = st.active_layout(settings)
    return layout["kind"] if layout else None


def _options_store(settings):
    if isinstance(settings.get("stat_plot"), dict):
        return settings["stat_plot"].setdefault("options", {})
    return settings["layout"]


# Read

def _layer_count(settings):
    layout = st.active_layout(settings)
    return plot_layout.layer_count(settings, layout) if layout else 1


def axis_names(settings):
    """The axes of a graph: x, y, top, right, and one more set for each further layer (y2, x2, ...)."""
    return [st.axis_name(base, n) for n in range(_layer_count(settings)) for base in st.AXES]


def _series(settings):
    return [s for s in settings.get("series", []) if isinstance(s, dict)]


def describe(settings):
    """The look of a graph. Sections and series carry every value; an axis carries the keys that are set, and
    `axis_keys` lists the others with their defaults."""
    eff = st.effective(settings)
    axes = {}
    for name in axis_names(settings):
        n, base = st.split_axis(name)
        layer = eff["layers"][n] if n < len(eff["layers"]) else {}
        axes[name] = {key: copy.deepcopy(layer[f"{base}_{key}"]) for key in AXIS_KEYS if f"{base}_{key}" in layer}
    series = []
    for i, s in enumerate(eff["series"]):
        style = s.get("style") if isinstance(s.get("style"), dict) else {}
        everyone = eff["all_series"]
        series.append({"position": i, "name": s.get("name", ""), "x": s.get("x", ""), "y": s.get("y", ""),
                       "yerr": s.get("y_err", ""), "kind": st.canon_kind(s.get("kind") or everyone.get("kind")),
                       "hidden": bool(s.get("hidden")), "layer": s.get("layer", 0),
                       "masked": list(s.get("masked") or ()), "display": style.get("display", "points"),
                       **st.series_style(s, i, all_series=everyone)})
    out = {**{key: eff[key] for key in SECTIONS}, "axes": axes, "axis_keys": dict(AXIS_KEYS), "series": series,
           "all_series": eff["all_series"], "annotations": copy.deepcopy(eff["annotations"])}
    kind = graph_kind(settings)
    if kind is not None:
        defaults, _rows = kind_options(kind)
        store = _options_store(copy.deepcopy(settings))
        out["kind"] = kind
        out["options"] = {key: store.get(key, default) for key, default in defaults.items()}
    if kind in st.KINDS_3D:
        out["view_3d"] = {"turn": 0.0, "tilt": 0.0, **(settings.get("view_3d") or {})}
        out["floor_grid_3d"] = settings.get("floor_grid_3d", True)
    return out


# Change

def _change_axis(settings, name, values):
    names = axis_names(settings)
    if name not in names:
        raise ValueError(f"Unknown axis '{name}'. Axes: {_listed(names)}.")
    _known(values, AXIS_KEYS, f"axis {name}")
    n, base = st.split_axis(name)
    layers = settings.setdefault("layers", [])
    while len(layers) <= n:
        layers.append({})
    layer = layers[n]
    for key, value in values.items():
        if value is None:
            value = _REMOVE
        elif key == "range":
            if not isinstance(value, (list, tuple)) or len(value) != 2:
                raise ValueError("range must be [minimum, maximum].")
            value = [float(v) if _is_number(v) else math.nan for v in value]
        elif key == "step":
            if not _is_number(value) or value <= 0:
                raise ValueError("step must be a number above 0.")
        elif key == "title":
            value = str(value)
        else:
            value = _checked(key, value, AXIS_KEYS[key])
        _put(layer, f"{base}_{key}", value)
    if "range" in values and "step" not in values:
        # A step from the old range would not fit the new one.
        layer.pop(f"{base}_step", None)
    rng = layer.get(f"{base}_range")
    if rng is not None and not scale.valid_range(rng, layer.get(f"{base}_scale", "linear")):
        raise ValueError("Invalid range: minimum must be below maximum, and above 0 on a log axis.")


def _change_style(style, values, column=None):
    for key, value in values.items():
        if value is None:
            value = _REMOVE
        elif key in ("size_by", "color_by"):
            if column is None:
                raise ValueError(f"{key} works on one series.")
            value = column(value).id
        else:
            value = _checked(key, value, STYLE_KEYS[key])
        _put(style, key, value)


def series_position(settings, ref):
    """The position of a series named by its position, its name or its Y column."""
    series = settings.get("series", [])
    if isinstance(ref, int) or str(ref).isdigit():
        if 0 <= int(ref) < len(series):
            return int(ref)
        raise ValueError(f"No series at position {ref}. The graph has {len(series)} (the first is 0).")
    found = [i for i, s in enumerate(series) if isinstance(s, dict) and ref in (s.get("name"), s.get("y"))]
    if len(found) != 1:
        have = _listed(f"{i}: {s.get('name') or s.get('y')}" for i, s in enumerate(series) if isinstance(s, dict))
        raise ValueError(f"{'Several series are' if found else 'No series is'} named '{ref}'. "
                         f"Series: {have or 'none'}.")
    return found[0]


def _change_series(settings, ref, values, find_column):
    s = settings["series"][series_position(settings, ref)]
    _known(values, {**SERIES_KEYS, **STYLE_KEYS}, f"series {ref}")

    def column(name):
        return find_column(s, name)

    for key in [k for k in values if k in SERIES_KEYS]:
        value = values[key]
        if key in ("x", "y", "yerr"):
            store = "y_err" if key == "yerr" else key
            if value is None and key == "y":
                raise ValueError("A series needs a Y column.")
            col = None if value is None else column(value)
            _put(s, store, _REMOVE if col is None else col.name)
            _put(s, f"{store}_id", _REMOVE if col is None else col.id)
            continue
        if value is None:
            value = _REMOVE
        elif key == "kind":
            _checked(key, value, "", choices=st.KINDS)
            partner = "y2_id" if value in st.NO_ERROR_KINDS else "label_id" if value == "line_series" else None
            if partner and not s.get(partner):
                raise ValueError(f"A series of the kind {value} needs one more column. Make a new graph of that kind.")
        elif key == "masked":
            if not isinstance(value, (list, tuple)) or not all(_is_number(v) and v >= 0 and v == int(v) for v in value):
                raise ValueError("masked must be a list of row numbers (the first row is 0).")
            value = sorted({int(v) for v in value})
        else:
            value = _checked(key, value, SERIES_KEYS[key])
            if key == "layer" and value and not st.active_layout(settings):
                raise ValueError("Only a graph with several axes or panels has more than one layer.")
        _put(s, key, value)
    style = s["style"] = s["style"] if isinstance(s.get("style"), dict) else {}
    _change_style(style, {k: v for k, v in values.items() if k in STYLE_KEYS}, column)


def _change_all_series(settings, values):
    _known(values, {"kind": "", **LIST_KEYS, **STYLE_KEYS}, "all_series")
    target = settings.setdefault("all_series", {})
    for key, value in values.items():
        if key in STYLE_KEYS:
            continue
        if value is None:
            value = _REMOVE
        elif key == "kind":
            _checked(key, value, "", choices=st.KINDS)
        else:
            if not isinstance(value, (list, tuple)) or not 1 <= len(value) <= st.LIST_MAX:
                raise ValueError(f"{key} must be a list of 1 to {st.LIST_MAX} values.")
            if key == "symbols":
                for item in value:
                    _known(item, ("marker", "fill", "pattern"), "a symbol")
                    for part, name in (("marker", "marker"), ("fill", "marker_fill"), ("pattern", "marker_pattern")):
                        if part in item:
                            _checked(name, item[part], "")
            else:
                for item in value:
                    _checked(LIST_KEYS[key], item, "#000000")
            value = copy.deepcopy(list(value))
        _put(target, key, value)
    _change_style(target.setdefault("style", {}), {k: v for k, v in values.items() if k in STYLE_KEYS})


def checked_annotation(kind, values):
    """`values` when each key belongs to an annotation of this type and fits."""
    if kind not in st.ANNOTATION_TYPES:
        raise ValueError(f"Unknown annotation '{kind}'. Types: {_listed(st.ANNOTATION_TYPES)}.")
    defaults = {"name": "", **st.ANNOTATION_DEFAULTS[kind]}
    _known(values, defaults, f"a {kind} annotation")
    # An annotation line has more dash patterns than a series line.
    return {key: _checked(key, value, defaults[key], choices=st.DASHES if key == "dash" else None)
            for key, value in values.items()}


def _change_annotation(settings, ref, values):
    found = [a for a in settings.get("annotations", []) if isinstance(a, dict) and ref in (a.get("id"), a.get("name"))]
    if len(found) != 1:
        have = _listed(a.get("name") for a in settings.get("annotations", []) if isinstance(a, dict))
        raise ValueError(f"{'Several annotations are' if found else 'No annotation is'} named '{ref}'. "
                         f"Annotations: {have or 'none'}.")
    if values is None:
        settings["annotations"] = [a for a in settings["annotations"] if a is not found[0]]
        if not settings["annotations"]:
            del settings["annotations"]
    else:
        found[0].update(checked_annotation(found[0]["type"], values))


def change(settings, changes, find_column=None):
    """Apply `changes` (see the module text) to `settings` in place. `find_column(series, name)` gives the Column
    that a series change names."""
    _known(changes, SECTIONS + ("axes", "series", "all_series", "options", "colors", "annotations", "view_3d",
                      "floor_grid_3d"),
           "the changes")
    work = copy.deepcopy(settings)
    for section in SECTIONS:
        if section not in changes:
            continue
        defaults = dict(st.DEFAULTS[section], **({"x_mm": 0.0, "y_mm": 0.0} if section == "legend" else {}))
        _known(changes[section], defaults, section)
        target = work.setdefault(section, {})
        for key, value in changes[section].items():
            _put(target, key, _REMOVE if value is None else _checked(key, value, defaults[key], section))
    for part in ("axes", "series", "annotations"):
        if part in changes and not isinstance(changes[part], dict):
            raise ValueError(f"{part} must be an object with one entry for each of them.")
    for name, values in changes.get("axes", {}).items():
        _change_axis(work, name, values)
    if "all_series" in changes:
        _change_all_series(work, changes["all_series"])
    gone = []
    for ref, values in changes.get("series", {}).items():
        if values is None:
            gone.append(series_position(work, ref))
        else:
            _change_series(work, ref, values, find_column)
    for i in sorted(set(gone), reverse=True):
        del work["series"][i]
    if "options" in changes:
        kind = graph_kind(work)
        if kind is None:
            raise ValueError("This graph has no options. Use series, axes or legend.")
        options = check_options(kind, changes["options"])
        store = _options_store(work)
        for key, value in options.items():
            _put(store, key, _REMOVE if value is None and kind not in kinds.names() else value)
    if "colors" in changes:
        if not isinstance(work.get("stat_plot"), dict):
            raise ValueError("colors works on a statistical graph. Use the color of a series.")
        if not isinstance(changes["colors"], dict):
            raise ValueError("colors must be an object of elements and colors.")
        colors = work["stat_plot"].setdefault("colors", {})
        for key, value in changes["colors"].items():
            _put(colors, key, _REMOVE if value is None else _checked("color", value, "#000000"))
    for ref, values in changes.get("annotations", {}).items():
        _change_annotation(work, ref, values)
    for key in ("view_3d", "floor_grid_3d"):
        if key not in changes:
            continue
        if graph_kind(work) not in st.KINDS_3D:
            raise ValueError(f"{key} works on a 3D graph.")
        if key == "view_3d":
            _known(changes[key], ("turn", "tilt"), key)
            view = {k: _checked(k, v, 0.0) for k, v in changes[key].items()}
            work[key] = {"turn": 0.0, "tilt": 0.0, **(work.get(key) or {}), **view}
        else:
            work[key] = _checked(key, changes[key], True)
    settings.clear()
    settings.update(work)
