"""A Qt Style Sheet engine for the browser stand-in of PySide6.

The widget toolkit hands this module duck-typed widgets. The engine calls only these members:

    _qss_classes()      tuple of class names, the widget's own class first, then up the MRO
    objectName()        str
    property(name)      the value of a dynamic property, or None
    parentWidget()      the parent widget or None
    _qss_sheets()       [(Sheet, origin_widget_or_None)], lowest priority first: the application sheet, the
                        sheets of the ancestors from the outermost down, the widget's own sheet last
    _qss_cache          optional dict; `resolve` stores results per (sub, states) in it, and the toolkit
                        clears it when the sheets, properties, object name or parent change

The painting and geometry types are imported inside the functions that need them, so parsing and
resolving work without them.
"""

import colorsys
import re
from functools import lru_cache

__all__ = ["parse", "resolve", "Sheet", "Rule", "Style", "draw_box", "content_rect", "outer_size",
           "parse_color_rgba", "parse_linear_gradient", "PSEUDO_STATES", "SUB_CONTROLS"]

PSEUDO_STATES = frozenset("""
hover pressed checked unchecked indeterminate disabled enabled focus selected on off open closed
horizontal vertical first last middle only-one top bottom left right has-children has-siblings
adjoins-item alternate active default flat editable read-only window next-selected previous-selected
movable floatable closable edit-focus exclusive non-exclusive no-frame
""".split())

SUB_CONTROLS = frozenset("""
item tab pane indicator handle separator close-button drop-down down-arrow up-arrow up-button down-button
section branch add-line sub-line add-page sub-page title chunk groove tear scroller icon menu-indicator
menu-button text corner tab-bar left-arrow right-arrow float-button close-button right-corner left-corner
""".split())

# A state that Qt does not report as its own flag but derives from others.
_IMPLIED_STATES = {
    "enabled": lambda s: "disabled" not in s,
    "checked": lambda s: "checked" in s or "on" in s,
    "on": lambda s: "checked" in s or "on" in s,
    "unchecked": lambda s: not ("checked" in s or "on" in s or "indeterminate" in s),
    "off": lambda s: not ("checked" in s or "on" in s),
    "closed": lambda s: "open" not in s,
    "non-exclusive": lambda s: "exclusive" not in s,
}

_DEFAULT_FONT_PX = 12.0
_BORDER_KEYWORD_WIDTHS = {"thin": 1.0, "medium": 3.0, "thick": 5.0}
_BORDER_STYLES = {"none", "hidden", "dotted", "dashed", "solid", "double", "groove", "ridge", "inset",
                  "outset", "native"}
_SIDES = ("top", "right", "bottom", "left")
_CORNERS = ("top-left", "top-right", "bottom-right", "bottom-left")

_NUMBER = r"[+-]?(?:\d+\.?\d*|\.\d+)"
_LENGTH_RE = re.compile(rf"^({_NUMBER})\s*(px|pt|em|ex|mm|cm|in|pc)?$", re.I)
_UNIT_PX = {"px": 1.0, "pt": 96.0 / 72.0, "mm": 96.0 / 25.4, "cm": 96.0 / 2.54, "in": 96.0, "pc": 16.0}


# ----------------------------------------------------------------------------------------------- lexing

def _strip_comments(text):
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"/\*.*$", "", text, flags=re.S)


def _find(text, char, start, brackets):
    """Index of the first `char` at or after `start` outside quotes and, when `brackets` is true, outside
    () and []; -1 when there is none."""
    depth = 0
    quote = ""
    i = start
    n = len(text)
    while i < n:
        c = text[i]
        if quote:
            if c == "\\":
                i += 1
            elif c == quote:
                quote = ""
        elif c in "\"'":
            quote = c
        elif brackets and c in "([":
            depth += 1
        elif brackets and c in ")]":
            depth = max(0, depth - 1)
        elif c == char and depth == 0:
            return i
        i += 1
    return -1


def _split(text, sep=None):
    """Split `text` at the top level: outside quotes, (), and []. `sep` None splits at runs of white space,
    otherwise at that character."""
    parts = []
    depth = 0
    quote = ""
    cur = []
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        if quote:
            cur.append(c)
            if c == "\\" and i + 1 < n:
                i += 1
                cur.append(text[i])
            elif c == quote:
                quote = ""
        elif c in "\"'":
            quote = c
            cur.append(c)
        elif c in "([":
            depth += 1
            cur.append(c)
        elif c in ")]":
            depth = max(0, depth - 1)
            cur.append(c)
        elif depth == 0 and ((sep is None and c.isspace()) or (sep is not None and c == sep)):
            if sep is not None or cur:
                parts.append("".join(cur))
            cur = []
        else:
            cur.append(c)
        i += 1
    if sep is not None or cur:
        parts.append("".join(cur))
    return [p.strip() for p in parts] if sep is not None else parts


def _unquote(text):
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        return text[1:-1]
    return text


# ------------------------------------------------------------------------------------------------ values

def _parse_length(text, font_px=_DEFAULT_FONT_PX):
    """A length in px, or None."""
    text = text.strip().lower()
    if text in _BORDER_KEYWORD_WIDTHS:
        return _BORDER_KEYWORD_WIDTHS[text]
    m = _LENGTH_RE.match(text)
    if not m:
        return None
    value = float(m.group(1))
    unit = (m.group(2) or "px").lower()
    if unit == "em":
        return value * font_px
    if unit == "ex":
        return value * font_px * 0.5
    return value * _UNIT_PX[unit]


_SVG_COLORS = {}
for _entry in """
aliceblue f0f8ff antiquewhite faebd7 aqua 00ffff aquamarine 7fffd4 azure f0ffff beige f5f5dc bisque ffe4c4
black 000000 blanchedalmond ffebcd blue 0000ff blueviolet 8a2be2 brown a52a2a burlywood deb887
cadetblue 5f9ea0 chartreuse 7fff00 chocolate d2691e coral ff7f50 cornflowerblue 6495ed cornsilk fff8dc
crimson dc143c cyan 00ffff darkblue 00008b darkcyan 008b8b darkgoldenrod b8860b darkgray a9a9a9
darkgreen 006400 darkgrey a9a9a9 darkkhaki bdb76b darkmagenta 8b008b darkolivegreen 556b2f
darkorange ff8c00 darkorchid 9932cc darkred 8b0000 darksalmon e9967a darkseagreen 8fbc8f
darkslateblue 483d8b darkslategray 2f4f4f darkslategrey 2f4f4f darkturquoise 00ced1 darkviolet 9400d3
deeppink ff1493 deepskyblue 00bfff dimgray 696969 dimgrey 696969 dodgerblue 1e90ff firebrick b22222
floralwhite fffaf0 forestgreen 228b22 fuchsia ff00ff gainsboro dcdcdc ghostwhite f8f8ff gold ffd700
goldenrod daa520 gray 808080 grey 808080 green 008000 greenyellow adff2f honeydew f0fff0 hotpink ff69b4
indianred cd5c5c indigo 4b0082 ivory fffff0 khaki f0e68c lavender e6e6fa lavenderblush fff0f5
lawngreen 7cfc00 lemonchiffon fffacd lightblue add8e6 lightcoral f08080 lightcyan e0ffff
lightgoldenrodyellow fafad2 lightgray d3d3d3 lightgreen 90ee90 lightgrey d3d3d3 lightpink ffb6c1
lightsalmon ffa07a lightseagreen 20b2aa lightskyblue 87cefa lightslategray 778899 lightslategrey 778899
lightsteelblue b0c4de lightyellow ffffe0 lime 00ff00 limegreen 32cd32 linen faf0e6 magenta ff00ff
maroon 800000 mediumaquamarine 66cdaa mediumblue 0000cd mediumorchid ba55d3 mediumpurple 9370db
mediumseagreen 3cb371 mediumslateblue 7b68ee mediumspringgreen 00fa9a mediumturquoise 48d1cc
mediumvioletred c71585 midnightblue 191970 mintcream f5fffa mistyrose ffe4e1 moccasin ffe4b5
navajowhite ffdead navy 000080 oldlace fdf5e6 olive 808000 olivedrab 6b8e23 orange ffa500
orangered ff4500 orchid da70d6 palegoldenrod eee8aa palegreen 98fb98 paleturquoise afeeee
palevioletred db7093 papayawhip ffefd5 peachpuff ffdab9 peru cd853f pink ffc0cb plum dda0dd
powderblue b0e0e6 purple 800080 red ff0000 rosybrown bc8f8f royalblue 4169e1 saddlebrown 8b4513
salmon fa8072 sandybrown f4a460 seagreen 2e8b57 seashell fff5ee sienna a0522d silver c0c0c0
skyblue 87ceeb slateblue 6a5acd slategray 708090 slategrey 708090 snow fffafa springgreen 00ff7f
steelblue 4682b4 tan d2b48c teal 008080 thistle d8bfd8 tomato ff6347 turquoise 40e0d0 violet ee82ee
wheat f5deb3 white ffffff whitesmoke f5f5f5 yellow ffff00 yellowgreen 9acd32
""".split("\n"):
    _words = _entry.split()
    for _name, _hex in zip(_words[::2], _words[1::2]):
        _SVG_COLORS[_name] = (int(_hex[0:2], 16), int(_hex[2:4], 16), int(_hex[4:6], 16))

_COLOR_FUNCS = {"rgb", "rgba", "hsv", "hsva", "hsl", "hsla"}
_FUNC_RE = re.compile(r"^([a-z]+)\s*\((.*)\)$", re.S | re.I)


def _channel(text, scale):
    """A color channel: a number 0..scale, or a percentage; returned as 0..1."""
    text = text.strip()
    if text.endswith("%"):
        return min(1.0, max(0.0, float(text[:-1]) / 100.0))
    return min(1.0, max(0.0, float(text) / scale))


def _alpha(text):
    text = text.strip()
    if text.endswith("%"):
        return min(1.0, max(0.0, float(text[:-1]) / 100.0))
    value = float(text)
    if "." in text or value <= 1:
        return min(1.0, max(0.0, value))
    return min(1.0, value / 255.0)


def _to255(v):
    return int(round(v * 255.0))


def parse_color_rgba(text):
    """(r, g, b, a) with 0..255 integers for a QSS color, or None when `text` is no color we can resolve
    (including `palette(...)`)."""
    text = text.strip()
    low = text.lower()
    if not low:
        return None
    if low in ("transparent", "none"):
        return (0, 0, 0, 0)
    if low[0] == "#":
        digits = low[1:]
        if not re.fullmatch(r"[0-9a-f]+", digits):
            return None
        if len(digits) == 3:
            return tuple(int(d * 2, 16) for d in digits) + (255,)
        if len(digits) == 4:
            a, r, g, b = (int(d * 2, 16) for d in digits)
            return (r, g, b, a)
        if len(digits) == 6:
            return (int(digits[0:2], 16), int(digits[2:4], 16), int(digits[4:6], 16), 255)
        if len(digits) == 8:
            return (int(digits[2:4], 16), int(digits[4:6], 16), int(digits[6:8], 16), int(digits[0:2], 16))
        return None
    if low in _SVG_COLORS:
        return _SVG_COLORS[low] + (255,)
    m = _FUNC_RE.match(low)
    if not m or m.group(1) not in _COLOR_FUNCS:
        return None
    func = m.group(1)
    args = [a for a in re.split(r"[,\s/]+", m.group(2).strip()) if a]
    try:
        if func in ("rgb", "rgba"):
            if len(args) not in (3, 4):
                return None
            r, g, b = (_channel(a, 255.0) for a in args[:3])
            a = _alpha(args[3]) if len(args) == 4 else 1.0
            return (_to255(r), _to255(g), _to255(b), _to255(a))
        if len(args) not in (3, 4):
            return None
        hue = float(args[0].rstrip("deg")) % 360.0 / 360.0
        s = _channel(args[1], 255.0)
        v = _channel(args[2], 255.0)
        a = _alpha(args[3]) if len(args) == 4 else 1.0
        if func in ("hsv", "hsva"):
            r, g, b = colorsys.hsv_to_rgb(hue, s, v)
        else:
            r, g, b = colorsys.hls_to_rgb(hue, v, s)
        return (_to255(r), _to255(g), _to255(b), _to255(a))
    except ValueError:
        return None


_GRADIENT_RE = re.compile(r"^qlineargradient\s*\((.*)\)$", re.S | re.I)


def parse_linear_gradient(text):
    """(x1, y1, x2, y2, [(position, (r, g, b, a)), ...]) of a `qlineargradient(...)`, or None."""
    m = _GRADIENT_RE.match(text.strip())
    if not m:
        return None
    coords = {"x1": 0.0, "y1": 0.0, "x2": 0.0, "y2": 1.0}
    stops = []
    for part in _split(m.group(1), ","):
        key, sep, value = part.partition(":")
        key = key.strip().lower()
        value = value.strip()
        if not sep:
            return None
        if key in coords:
            try:
                coords[key] = float(value)
            except ValueError:
                return None
        elif key == "stop":
            pos, _, color = value.partition(" ")
            rgba = parse_color_rgba(color)
            try:
                position = float(pos)
            except ValueError:
                return None
            if rgba is None:
                return None
            stops.append((min(1.0, max(0.0, position)), rgba))
        elif key != "spread":
            return None
    if not stops:
        return None
    return coords["x1"], coords["y1"], coords["x2"], coords["y2"], stops


# -------------------------------------------------------------------------------------------- shorthands

def _box_values(value):
    parts = _split(value)
    if not 1 <= len(parts) <= 4:
        return None
    t = parts[0]
    r = parts[1] if len(parts) > 1 else t
    b = parts[2] if len(parts) > 2 else t
    left = parts[3] if len(parts) > 3 else r
    return t, r, b, left


def _expand_box(prop, value):
    values = _box_values(value)
    if values is None:
        return None
    return [(f"{prop}-{side}", v) for side, v in zip(_SIDES, values)]


def _expand_border_part(sides, value):
    """`border` and `border-<side>`: width, style and color in any order. An omitted part falls back to its
    initial value, as in CSS."""
    width = style = color = None
    for token in _split(value):
        low = token.lower()
        if low in _BORDER_STYLES:
            style = low
        elif _parse_length(low) is not None:
            width = token
        elif parse_color_rgba(token) is not None or low == "currentcolor" or low.startswith("palette("):
            color = token
        else:
            return None
    if style is None:
        style = "none"
    if style == "none":
        width = "0"
    elif width is None:
        width = "medium"
    out = []
    for side in sides:
        out.append((f"border-{side}-width", width))
        out.append((f"border-{side}-style", style))
        if style != "none":
            out.append((f"border-{side}-color", color or "currentcolor"))
    return out


def _expand_border_each(kind, value):
    values = _box_values(value)
    if values is None:
        return None
    if kind == "width" and any(_parse_length(v) is None for v in values):
        return None
    if kind == "style" and any(v.lower() not in _BORDER_STYLES for v in values):
        return None
    return [(f"border-{side}-{kind}", v) for side, v in zip(_SIDES, values)]


def _expand_radius(value):
    first = value.split("/")[0]
    parts = _split(first)
    if not 1 <= len(parts) <= 4:
        return None
    tl = parts[0]
    tr = parts[1] if len(parts) > 1 else tl
    br = parts[2] if len(parts) > 2 else tl
    bl = parts[3] if len(parts) > 3 else tr
    return [(f"border-{corner}-radius", v) for corner, v in zip(_CORNERS, (tl, tr, br, bl))]


def _expand_background(value):
    if value.strip().lower() == "none":
        return [("background-color", "transparent")]
    color = None
    for token in _split(value):
        low = token.lower()
        if low.startswith("url(") or low in ("none", "repeat", "no-repeat", "repeat-x", "repeat-y", "fixed",
                                             "scroll", "left", "right", "top", "bottom", "center"):
            continue
        if (low.startswith("qlineargradient(") or low.startswith("palette(") or low == "transparent"
                or parse_color_rgba(token) is not None):
            color = token
        elif _parse_length(low) is not None or low.endswith("%"):
            continue
        else:
            return None
    return [("background-color", color or "transparent")]


def _expand_font(value):
    out = {}
    family = []
    for token in _split(value):
        low = token.lower()
        if family:
            family.append(token)
        elif low in ("normal",):
            continue
        elif low in ("italic", "oblique"):
            out["font-style"] = "italic"
        elif low in ("bold", "bolder", "lighter", "light", "semibold", "demibold", "medium", "black"):
            out["font-weight"] = low
        elif re.fullmatch(r"[1-9]00", low):
            out["font-weight"] = low
        elif _parse_length(low.split("/")[0]) is not None and "font-size" not in out:
            out["font-size"] = token.split("/")[0]
        else:
            family.append(token)
    if family:
        out["font-family"] = " ".join(family)
    if not out:
        return None
    return list(out.items())


def _expand(name, value):
    """The longhand declarations of `name: value`, or None when the value cannot be parsed."""
    if name in ("margin", "padding"):
        return _expand_box(name, value)
    if name == "border":
        return _expand_border_part(_SIDES, value)
    if name in ("border-top", "border-right", "border-bottom", "border-left"):
        return _expand_border_part((name[7:],), value)
    if name == "border-width":
        return _expand_border_each("width", value)
    if name == "border-style":
        return _expand_border_each("style", value)
    if name == "border-color":
        return _expand_border_each("color", value)
    if name == "border-radius":
        return _expand_radius(value)
    if name == "background":
        return _expand_background(value)
    if name == "font":
        return _expand_font(value)
    return [(name, value)]


def _parse_declarations(text, errors):
    out = []
    for chunk in _split(text, ";"):
        if not chunk:
            continue
        name, sep, value = chunk.partition(":")
        name = name.strip()
        # Qt looks up the property named after `qproperty-` by its exact spelling.
        if not name.lower().startswith("qproperty-"):
            name = name.lower()
        value = re.sub(r"\s*!\s*important\s*$", "", value.strip(), flags=re.I)
        if not sep or not name or not value or not re.fullmatch(r"[A-Za-z-][\w-]*", name):
            errors.append(f"declaration: {chunk}")
            continue
        expanded = _expand(name, value)
        if expanded is None:
            errors.append(f"declaration: {chunk}")
            continue
        out.extend(expanded)
    return out


# ------------------------------------------------------------------------------------------------ selectors

_IDENT_RE = re.compile(r"[A-Za-z_][\w-]*")
_HYPHEN_IDENT_RE = re.compile(r"-?[A-Za-z_][\w-]*")
_NAME_RE = re.compile(r"[\w-]+")
_ATTR_RE = re.compile(r"^\s*([\w-]+)\s*(?:([~|^$*]?=)\s*(.*?))?\s*$", re.S)


class _Compound:
    __slots__ = ("tag", "classes", "ids", "attrs", "sub", "states")

    def __init__(self):
        self.tag = None
        self.classes = []
        self.ids = []
        self.attrs = []
        self.sub = ""
        self.states = []


def _parse_compound(text, i):
    """Parse one compound selector starting at `i`; return (compound, next index) or None."""
    n = len(text)
    comp = _Compound()
    start = i
    if i < n and text[i] == "*":
        i += 1
    else:
        m = _IDENT_RE.match(text, i)
        if m:
            comp.tag = m.group(0)
            i = m.end()
    while i < n:
        c = text[i]
        if c == "#":
            m = _NAME_RE.match(text, i + 1)
            if not m:
                return None
            comp.ids.append(m.group(0))
            i = m.end()
        elif c == ".":
            m = _IDENT_RE.match(text, i + 1)
            if not m:
                return None
            comp.classes.append(m.group(0))
            i = m.end()
        elif c == "[":
            j = _find(text, "]", i + 1, False)
            if j < 0:
                return None
            m = _ATTR_RE.match(text[i + 1:j])
            if not m:
                return None
            op = m.group(2)
            value = _unquote(m.group(3)) if op else None
            comp.attrs.append((m.group(1), op, value))
            i = j + 1
        elif c == ":":
            if text.startswith("::", i):
                m = _HYPHEN_IDENT_RE.match(text, i + 2)
                if not m or comp.sub:
                    return None
                comp.sub = m.group(0).lower()
                i = m.end()
            else:
                neg = text.startswith("!", i + 1)
                m = _HYPHEN_IDENT_RE.match(text, i + 1 + neg)
                if not m:
                    return None
                comp.states.append((m.group(0).lower(), neg))
                i = m.end()
        else:
            break
    if i == start:
        return None
    return comp, i


class _Selector:
    """compounds[k] and compounds[k + 1] are joined by combinators[k] (' ' or '>')."""

    __slots__ = ("compounds", "combinators", "specificity", "sub")

    def __init__(self, compounds, combinators):
        self.compounds = compounds
        self.combinators = combinators
        ids = mid = types = 0
        for c in compounds:
            ids += len(c.ids)
            mid += len(c.classes) + len(c.attrs) + len(c.states) + (1 if c.sub else 0)
            types += 1 if c.tag else 0
        self.specificity = (ids, mid, types)
        self.sub = compounds[-1].sub


def _parse_selector(text):
    text = text.strip()
    if not text:
        return None
    compounds = []
    combinators = []
    pending = None
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c.isspace():
            if compounds and pending is None:
                pending = " "
            i += 1
            continue
        if c == ">":
            if not compounds or pending == ">":
                return None
            pending = ">"
            i += 1
            continue
        got = _parse_compound(text, i)
        if got is None:
            return None
        comp, i = got
        if compounds:
            combinators.append(pending or " ")
        elif pending is not None:
            return None
        compounds.append(comp)
        pending = None
    if not compounds or pending == ">":
        return None
    for c in compounds[:-1]:
        if c.sub:
            return None
    return _Selector(compounds, combinators)


def _attr_text(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _attr_matches(widget, name, op, expected):
    value = widget.property(name)
    if value is None:
        return False
    if op is None:
        return True
    actual = _attr_text(value)
    if op == "=":
        return actual == expected
    if op == "~=":
        return expected in actual.split()
    if op == "|=":
        return actual == expected or actual.startswith(expected + "-")
    if op == "^=":
        return actual.startswith(expected)
    if op == "$=":
        return actual.endswith(expected)
    if op == "*=":
        return expected in actual
    return False


def _state_matches(name, negated, states):
    fn = _IMPLIED_STATES.get(name)
    present = fn(states) if fn else name in states
    return present != negated


def _compound_matches(comp, widget):
    if comp.tag is not None or comp.classes:
        names = widget._qss_classes()
        if comp.tag is not None and comp.tag not in names:
            return False
        for cls in comp.classes:
            if not names or names[0] != cls:
                return False
    if comp.ids:
        object_name = widget.objectName()
        for ident in comp.ids:
            if object_name != ident:
                return False
    for name, op, expected in comp.attrs:
        if not _attr_matches(widget, name, op, expected):
            return False
    return True


def _chain_matches(sel, index, widget):
    if not _compound_matches(sel.compounds[index], widget):
        return False
    if index == 0:
        return True
    parent = widget.parentWidget()
    if sel.combinators[index - 1] == ">":
        return parent is not None and _chain_matches(sel, index - 1, parent)
    while parent is not None:
        if _chain_matches(sel, index - 1, parent):
            return True
        parent = parent.parentWidget()
    return False


class Rule:
    """One selector with its declarations. A comma list in the source gives one Rule per selector."""

    __slots__ = ("selector", "declarations", "specificity", "order", "sub")

    def __init__(self, selector, declarations, order):
        self.selector = selector
        self.declarations = declarations
        self.specificity = selector.specificity
        self.order = order
        self.sub = selector.sub

    def matches(self, widget, states):
        subject = self.selector.compounds[-1]
        for name, negated in subject.states:
            if not _state_matches(name, negated, states):
                return False
        return _chain_matches(self.selector, len(self.selector.compounds) - 1, widget)


class Sheet:
    """A parsed style sheet. `rules` is in source order; `errors` lists the fragments that were skipped."""

    def __init__(self, rules, errors):
        self.rules = rules
        self.errors = errors
        self._by_sub = {}
        for rule in rules:
            self._by_sub.setdefault(rule.sub, []).append(rule)

    def rules_for(self, sub):
        return self._by_sub.get(sub, ())


@lru_cache(maxsize=1024)
def parse(text):
    """Parse `text`; never raises. What cannot be parsed is skipped and listed in `Sheet.errors`."""
    errors = []
    rules = []
    try:
        text = _strip_comments(text or "")
        if not text.strip():
            return Sheet(rules, errors)
        if "{" not in text:
            blocks = [("*", text)]
        else:
            blocks = []
            i = 0
            n = len(text)
            while i < n:
                j = _find(text, "{", i, False)
                if j < 0:
                    tail = text[i:].strip()
                    if tail:
                        errors.append(f"selector: {tail}")
                    break
                k = _find(text, "}", j + 1, True)
                if k < 0:
                    k = n
                blocks.append((text[i:j].strip(), text[j + 1:k]))
                i = k + 1
        for selector_text, body in blocks:
            if selector_text.startswith("@") or not selector_text:
                errors.append(f"selector: {selector_text}")
                continue
            declarations = _parse_declarations(body, errors)
            for part in _split(selector_text, ","):
                selector = _parse_selector(part)
                if selector is None:
                    errors.append(f"selector: {part}")
                    continue
                if declarations:
                    rules.append(Rule(selector, declarations, len(rules)))
    except Exception as exc:  # a style sheet must never break the application
        errors.append(f"internal: {exc!r}")
    return Sheet(rules, errors)


# ------------------------------------------------------------------------------------------------- resolve

def resolve(widget, sub="", states=frozenset()):
    """The declarations that apply to `widget` (or its sub-control `sub`) in `states`."""
    key = (sub, states if isinstance(states, frozenset) else frozenset(states))
    cache = getattr(widget, "_qss_cache", None)
    if cache is not None:
        hit = cache.get(key)
        if hit is not None:
            return hit
    merged = {}
    getter = getattr(widget, "_qss_sheets", None)
    for sheet, _origin in (getter() if getter else ()):
        matched = [r for r in sheet.rules_for(sub) if r.matches(widget, key[1])]
        matched.sort(key=lambda r: (r.specificity, r.order))
        for rule in matched:
            for name, value in rule.declarations:
                merged[name] = value
    style = Style(merged) if merged else _EMPTY
    if cache is not None:
        cache[key] = style
    return style


# --------------------------------------------------------------------------------------------------- Style

_FONT_PROPERTIES = ("font-family", "font-size", "font-weight", "font-style", "text-decoration")
_WEIGHT_NAMES = {"normal": 400, "bold": 700, "bolder": 700, "lighter": 300, "light": 300, "medium": 500,
                 "semibold": 600, "demibold": 600, "black": 900}


class Style:
    """The resolved declarations of one widget state. Values are read lazily and never change."""

    __slots__ = ("_d", "_memo")

    def __init__(self, declarations):
        self._d = dict(declarations)
        self._memo = {}

    @staticmethod
    def from_text(text):
        """The style a bare declaration list such as `border: 1px solid red` gives."""
        sheet = parse(text)
        merged = {}
        for rule in sheet.rules:
            merged.update(rule.declarations)
        return Style(merged) if merged else _EMPTY

    def has(self, name):
        return name in self._d

    def raw(self, name, default=None):
        return self._d.get(name, default)

    def names(self):
        return tuple(self._d)

    def is_empty(self):
        return not self._d

    def length(self, name, default=None):
        value = self._d.get(name)
        if value is None:
            return default
        px = _parse_length(value)
        return default if px is None else px

    def _rgba(self, name):
        value = self._d.get(name)
        return None if value is None else parse_color_rgba(value)

    def color(self, name, default=None):
        rgba = self._rgba(name)
        if rgba is None:
            return default
        from ._paint import QColor
        return QColor(*rgba)

    def brush(self, name, default=None):
        value = self._d.get(name)
        if value is None:
            return default
        from ._paint import QBrush, QColor
        gradient = parse_linear_gradient(value)
        if gradient is not None:
            from ._paint import QGradient, QLinearGradient
            x1, y1, x2, y2, stops = gradient
            grad = QLinearGradient(x1, y1, x2, y2)
            mode = getattr(QGradient, "ObjectBoundingMode", None)
            if mode is None:
                mode = QGradient.CoordinateMode.ObjectBoundingMode
            grad.setCoordinateMode(mode)
            for position, rgba in stops:
                grad.setColorAt(position, QColor(*rgba))
            return QBrush(grad)
        rgba = parse_color_rgba(value)
        if rgba is None:
            return default
        return QBrush(QColor(*rgba))

    def _sides(self, prefix, suffix=""):
        return tuple(self.length(f"{prefix}-{side}{suffix}", 0.0) for side in _SIDES)

    def margins(self):
        return self._sides("margin")

    def padding(self):
        return self._sides("padding")

    def border_styles(self):
        out = []
        for side in _SIDES:
            value = self._d.get(f"border-{side}-style", "none").strip().lower()
            if value in ("none", "hidden", "native"):
                out.append("none")
            elif value in ("dashed", "dotted"):
                out.append(value)
            else:
                out.append("solid")
        return tuple(out)

    def border_widths(self):
        out = []
        for side, style in zip(_SIDES, self.border_styles()):
            width = self.length(f"border-{side}-width", 3.0) if style != "none" else 0.0
            out.append(max(0.0, width))
        return tuple(out)

    def border_rgba(self):
        """The four side colors as (r, g, b, a) or None. A side without a color takes the text color."""
        text = self._rgba("color")
        out = []
        for side in _SIDES:
            value = self._d.get(f"border-{side}-color")
            rgba = parse_color_rgba(value) if value is not None else None
            out.append(rgba if rgba is not None else text)
        return tuple(out)

    def border_colors(self):
        out = []
        for rgba in self.border_rgba():
            if rgba is None:
                out.append(None)
            else:
                from ._paint import QColor
                out.append(QColor(*rgba))
        return tuple(out)

    def radii(self):
        out = []
        for corner in _CORNERS:
            value = self._d.get(f"border-{corner}-radius")
            first = value.split()[0] if value and value.split() else ""
            out.append(max(0.0, _parse_length(first) or 0.0))
        return tuple(out)

    def insets(self):
        m, b, p = self.margins(), self.border_widths(), self.padding()
        return tuple(m[i] + b[i] + p[i] for i in range(4))

    @property
    def min_width(self):
        return self.length("min-width")

    @property
    def min_height(self):
        return self.length("min-height")

    @property
    def max_width(self):
        return self.length("max-width")

    @property
    def max_height(self):
        return self.length("max-height")

    @property
    def width(self):
        return self.length("width")

    @property
    def height(self):
        return self.length("height")

    def changes_font(self):
        return any(p in self._d for p in _FONT_PROPERTIES)

    def font(self, base):
        from ._paint import QFont
        font = QFont(base)
        d = self._d
        base_px = base.pixelSize() if base.pixelSize() > 0 else None
        family = d.get("font-family")
        if family:
            names = _split(family, ",")
            if names and names[0]:
                font.setFamily(_unquote(names[0]))
        size = d.get("font-size")
        if size:
            low = size.strip().lower()
            m = _LENGTH_RE.match(low)
            if m:
                unit = (m.group(2) or "px").lower()
                value = float(m.group(1))
                if unit == "pt":
                    font.setPointSizeF(value)
                elif unit in ("em", "ex"):
                    factor = value * (0.5 if unit == "ex" else 1.0)
                    if base_px:
                        font.setPixelSize(max(1, int(round(base_px * factor))))
                    elif base.pointSizeF() > 0:
                        font.setPointSizeF(base.pointSizeF() * factor)
                else:
                    font.setPixelSize(max(1, int(round(value * _UNIT_PX[unit]))))
        weight = d.get("font-weight")
        if weight:
            low = weight.strip().lower()
            number = _WEIGHT_NAMES.get(low)
            if number is None and low.isdigit():
                number = min(900, max(100, int(low)))
            if number is not None:
                try:
                    number = QFont.Weight(number)
                except Exception:
                    pass
                font.setWeight(number)
        fstyle = d.get("font-style")
        if fstyle:
            font.setItalic(fstyle.strip().lower() in ("italic", "oblique"))
        decoration = d.get("text-decoration")
        if decoration:
            words = decoration.lower().split()
            font.setUnderline("underline" in words)
            font.setStrikeOut("line-through" in words)
        return font


_EMPTY = Style({})


# ---------------------------------------------------------------------------------------------- painting

def content_rect(rect, style):
    """`rect` minus margin, border, and padding."""
    from ._geom import QRectF
    t, r, b, l = style.insets()
    return QRectF(rect.x() + l, rect.y() + t, max(0.0, rect.width() - l - r), max(0.0, rect.height() - t - b))


def outer_size(content_w, content_h, style):
    """The widget size around a content size of `content_w` x `content_h`."""
    t, r, b, l = style.insets()
    return content_w + l + r, content_h + t + b


def _normal_radii(width, height, radii):
    """The radii as Qt uses them: two corners that do not fit on their side both lose their radius."""
    tl, tr, br, bl = radii
    if tl + tr > width:
        tl = tr = 0.0
    if bl + br > width:
        bl = br = 0.0
    if tl + bl > height:
        tl = bl = 0.0
    if tr + br > height:
        tr = br = 0.0
    return tl, tr, br, bl


def _border_clip(box, radii, widths):
    """The outline of the background of a box with round corners. It runs along the middle of the border."""
    from ._paint import QPainterPath
    x, y = box.x(), box.y()
    right, bottom = x + box.width(), y + box.height()
    tl, tr, br, bl = radii
    top, rgt, bot, lft = widths
    path = QPainterPath()
    cur_y = y + top / 2.0
    path.moveTo(x + tl, cur_y)
    path.lineTo(right - tr, cur_y)
    cur_x = right - rgt / 2.0
    path.arcTo(cur_x - 2 * tr + rgt, cur_y, 2 * tr - rgt, 2 * tr - top, 90, -90)
    path.lineTo(cur_x, bottom - br)
    cur_y = bottom - bot / 2.0
    path.arcTo(cur_x - 2 * br + rgt, cur_y - 2 * br + bot, 2 * br - rgt, 2 * br - bot, 0, -90)
    path.lineTo(x + bl, cur_y)
    cur_x = x + lft / 2.0
    path.arcTo(cur_x, bottom - 2 * bl + bot / 2.0, 2 * bl - lft, 2 * bl - bot, 270, -90)
    path.lineTo(cur_x, y + tl)
    path.arcTo(cur_x, y + top / 2.0, 2 * tl - lft, 2 * tl - top, 180, -90)
    path.closeSubpath()
    return path


def _draw_ground(painter, box, radii, widths):
    from ._geom import QRectF
    if not any(radii):
        painter.drawRect(box)
        return
    half = widths[0] / 2.0
    if len(set(radii)) == 1 and len(set(widths)) == 1 and radii[0] > half:
        # The same outline as the path below, in one short drawing command.
        painter.drawRoundedRect(QRectF(box.x() + half, box.y() + half, box.width() - 2 * half,
                                       box.height() - 2 * half), radii[0] - half, radii[0] - half)
    else:
        painter.drawPath(_border_clip(box, radii, widths))


def _fill_brush(style):
    value = style.raw("background-color")
    if value is None:
        return None
    if parse_linear_gradient(value) is None:
        rgba = parse_color_rgba(value)
        if rgba is None or rgba[3] == 0:
            return None
    return style.brush("background-color")


def draw_box(painter, rect, style, *, background=True, border=True):
    """Draw the background and border of `rect` as the Qt style sheet box model does."""
    if style.is_empty():
        return
    from ._geom import QRectF
    from ._paint import QColor, QPainter, QPen
    from ._base import Qt
    mt, mr, mb, ml = style.margins()
    bx, by = rect.x() + ml, rect.y() + mt
    bw, bh = rect.width() - ml - mr, rect.height() - mt - mb
    if bw <= 0 or bh <= 0:
        return
    radii = _normal_radii(bw, bh, style.radii())
    fill = _fill_brush(style) if background else None
    widths = style.border_widths()
    styles = style.border_styles()
    colors = tuple(c if c is not None else (0, 0, 0, 255) for c in style.border_rgba())
    drawn = []
    if border:
        for side in range(4):
            if widths[side] > 0 and styles[side] != "none" and colors[side][3] > 0:
                drawn.append(side)
    if fill is None and not drawn:
        return
    box = QRectF(bx, by, bw, bh)
    painter.save()
    try:
        if any(radii):
            painter.setRenderHint(QPainter.Antialiasing, True)
        if fill is not None:
            painter.setPen(Qt.NoPen)
            painter.setBrush(fill)
            _draw_ground(painter, box, radii, widths)
        if drawn:
            _draw_border(painter, box, radii, widths, styles, colors, drawn)
    finally:
        painter.restore()


_TOP, _RIGHT, _BOTTOM, _LEFT = range(4)


def _side_pen(color, width, style, cap):
    from ._paint import QPen
    from ._base import Qt
    pen = QPen(color)
    pen.setWidthF(width)
    pen.setStyle({"dashed": Qt.DashLine, "dotted": Qt.DotLine}.get(style, Qt.SolidLine))
    pen.setCapStyle(cap)
    return pen


def _draw_border(painter, box, radii, widths, styles, colors, drawn):
    from ._paint import QPainter
    from ._base import Qt
    for kind, shape, paint in _border_steps(box.x(), box.y(), box.width(), box.height(), radii, widths, styles,
                                            colors, tuple(drawn)):
        if kind == "strip":
            painter.fillRect(shape, paint)
        elif kind == "arcs":
            painter.strokePath(shape, paint)
        elif kind == "line":
            painter.setPen(paint)
            painter.drawLine(shape)
        else:
            painter.save()
            painter.setRenderHint(QPainter.Antialiasing, True)
            painter.setPen(Qt.NoPen)
            painter.setBrush(paint)
            painter.drawConvexPolygon(shape)
            painter.restore()


@lru_cache(maxsize=1024)
def _border_steps(x, y, box_width, box_height, radii, widths, styles, colors, drawn):
    """The sides in the order of Qt and with its shapes, so that the places where they meet look the same.

    A widget draws the same border at every paint, and the arcs of round corners take long to work out. The
    steps are kept for that reason; nothing may change the objects in them.
    """
    from ._geom import QLineF, QPointF, QRectF
    from ._paint import QColor, QPainterPath
    from ._base import Qt
    right, bottom = x + box_width, y + box_height
    tl, tr, br, bl = radii
    steps = []

    def covers(side, other):
        if styles[other] == "none" or colors[other][3] == 0:
            return True
        return styles[side] == styles[other] == "solid" and colors[side] == colors[other] and colors[side][3] == 255

    def cut(side, other, radius):
        return 0.0 if radius or covers(side, other) else widths[other]

    # Each side: its strip, then the neighbour and the radius at its start and at its end. A later side paints
    # over an earlier one.
    sides = (
        (_BOTTOM, x + bl, bottom - widths[_BOTTOM], right - br, bottom, _LEFT, bl, _RIGHT, br),
        (_RIGHT, right - widths[_RIGHT], y + tr, right, bottom - br, _TOP, tr, _BOTTOM, br),
        (_LEFT, x, y + tl, x + widths[_LEFT], bottom - bl, _TOP, tl, _BOTTOM, bl),
        (_TOP, x + tl, y, right - tr, y + widths[_TOP], _LEFT, tl, _RIGHT, tr),
    )
    for side, x1, y1, x2, y2, first, r1, second, r2 in sides:
        if side not in drawn:
            continue
        color = QColor(*colors[side])
        width = widths[side]
        half = width / 2.0
        dw1, dw2 = cut(side, first, r1), cut(side, second, r2)
        if styles[side] != "solid":
            if side in (_TOP, _BOTTOM):
                line = QLineF(x1, y1 + half, x2, y1 + half)
            else:
                line = QLineF(x1 + half, y1, x1 + half, y2)
            steps.append(("line", line, _side_pen(color, width, styles[side], Qt.FlatCap)))
        elif width == 1 or (dw1 == 0 and dw2 == 0):
            if x2 > x1 and y2 > y1:
                steps.append(("strip", QRectF(x1, y1, x2 - x1, y2 - y1), color))
        else:
            if side == _TOP:
                points = ((x1, y1), (x1 + dw1, y2), (x2 - dw2, y2), (x2, y1))
            elif side == _BOTTOM:
                points = ((x1 + dw1, y1), (x1, y2), (x2, y2), (x2 - dw2, y1))
            elif side == _LEFT:
                points = ((x1, y1), (x1, y2), (x2, y2 - dw2), (x2, y1 + dw1))
            else:
                points = ((x1, y1 + dw1), (x1, y2 - dw2), (x2, y2), (x2, y1))
            steps.append(("slant", [QPointF(px, py) for px, py in points], color))
        if not (r1 or r2):
            continue
        # Each corner is drawn as two arcs of 45 degrees, one from each of its sides.
        if side == _TOP:
            arcs = ((r1, x1 - r1 + half, y1 + half, 135, -45), (r2, x2 - r2 + half, y1 + half, 45, 45))
        elif side == _BOTTOM:
            arcs = ((r1, x1 - r1 + half, y2 - 2 * r1 + half, -90, -45),
                    (r2, x2 - r2 + half, y2 - 2 * r2 + half, -90, 45))
        elif side == _LEFT:
            arcs = ((r1, x1 + half, y1 - r1 + half, 135, 45), (r2, x1 + half, y2 - r2 + half, 180, 45))
        else:
            arcs = ((r1, x2 - 2 * r1 + half, y1 - r1 + half, 45, -45),
                    (r2, x2 - 2 * r2 + half, y2 - r2 + half, 315, 45))
        path = QPainterPath()
        for radius, ax, ay, start, sweep in arcs:
            if radius:
                rect = QRectF(ax, ay, 2 * radius - width, 2 * radius - width)
                path.arcMoveTo(rect, start)
                path.arcTo(rect, start, sweep)
        steps.append(("arcs", path, _side_pen(color, width, styles[side], Qt.SquareCap)))
    return tuple(steps)
