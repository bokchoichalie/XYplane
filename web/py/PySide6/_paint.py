"""Painting classes of the stand-in Qt: colors, pens, brushes, fonts, paths, the painter and the paint devices.

QPainter records what it draws as a display list. A display list is a Python list of JSON-serializable lists
`[opcode, ...]` that the page replays on a Canvas 2D context (`web/js/paint.js`, `replay`) or writes as SVG
(`toSVG`). Both sides read this table; keep it identical to the one at the top of paint.js.

  Coordinates are logical units of the painter. Colors are CSS strings. Angles are in degrees.
  A path is a flat number list read command by command: 0 x y (move), 1 x y (line), 2 x1 y1 x2 y2 x y (cubic),
  3 (close the subpath). A paint is a CSS color string, a gradient or a hatch (see below).

  State
    ["s"]                                  save the state
    ["r"]                                  restore the state saved last
    ["T", a, b, c, d, e, f]                world transform, the canvas matrix order: x' = a x + c y + e
    ["p", pen]                             pen; pen is 0 (no pen) or [paint, width, cap, join, miter, dash, offset, cosmetic]
                                           cap 0 flat 1 square 2 round; join 0 miter 1 bevel 2 round; dash is 0 or a list
                                           in units of the pen width; width 0 or cosmetic: 1 px wide whatever the scale
    ["b", paint]                           brush; 0 is no brush
    ["f", css, flags, spacing]             font; flags bit 0 underline, bit 1 strike-out, bit 2 overline; spacing in px
    ["o", alpha]                           opacity 0..1
    ["a", aa, smooth]                      render hints: antialiasing and smooth pixmap transform, 0 or 1
    ["m", mode]                            composition mode, a canvas globalCompositeOperation name
    ["bo", x, y]                           brush origin
    ["c", op, evenodd, path]               clip to a path in base coordinates (T is ignored); op 0 replaces the clip, 1 intersects
    ["cr", op, x, y, w, h]                 clip to a rectangle; op as above
    ["cn"]                                 no clip
    ["z"]                                  reset the whole state to the defaults of a new painter, and drop the saved states
  Paint
    "#rrggbb" or "rgba(r,g,b,a)"           a color
    ["g", 0, x1, y1, x2, y2, spread, mode, stops]                   linear gradient
    ["g", 1, cx, cy, r, fx, fy, fr, spread, mode, stops]            radial gradient
    ["g", 2, cx, cy, angle, spread, mode, stops]                    conical gradient
        spread 0 pad 1 reflect 2 repeat; mode 0 logical 1 device (treated as logical) 2 object bounding box;
        stops is [pos, css, pos, css, ...]
    ["h", style, fg, bg]                   hatch; style is the Qt.BrushStyle number 2..14 (dense, hor, ver, cross, bdiag,
                                           fdiag, diagcross); bg is "" for a transparent ground
  Drawing (the current pen strokes, the current brush fills)
    ["L", x1, y1, x2, y2]                  line, pen only
    ["LS", [x1, y1, x2, y2, ...]]          lines
    ["R", x, y, w, h]                      rectangle
    ["RR", x, y, w, h, rx, ry]             rounded rectangle, radii in logical units
    ["E", cx, cy, rx, ry]                  ellipse
    ["PG", [x, y, ...], evenodd]           closed polygon
    ["PL", [x, y, ...]]                    polyline, pen only
    ["PT", [x, y, ...]]                    points, pen only: a dot as wide as the pen
    ["P", path, evenodd]                   path
    ["PS", path]                           path, pen only
    ["FR", x, y, w, h, paint]              rectangle filled with the paint; no pen
    ["FP", path, evenodd, paint]           path filled with the paint; no pen
    ["SP", path, pen]                      path stroked with the pen; no brush
    ["t", x, y, text]                      text with its baseline at y, filled with the pen color
    ["I", url, sx, sy, sw, sh, dx, dy, dw, dh]   an image by url; sw 0 is the whole image; dw 0 is its own size
    ["N", ops, lw, lh, sx, sy, sw, sh, dx, dy, dw, dh, layer]   a display list (an image painted with a QPainter) drawn
                                           into the target rectangle; the source rectangle is in the list's own units
                                           and the list is clipped to it; layer 1 means it needs its own surface
                                           "I" and "N" take one more value, "#rrggbb": the picture of a disabled
                                           control, shown in the grays Qt makes from that background colour
    ["fill", paint]                        first op of an image display list: the fill of the whole image
"""

import math
import os
import re
import struct
import sys

from ._base import QtBase, QEnum, Qt
from ._geom import *  # noqa: F401,F403
from ._geom import (QLine, QLineF, QMargins, QMarginsF, QPoint, QPointF, QPolygon, QPolygonF, QRect, QRectF, QSize,
                    QSizeF, QTransform, _round, _fuzzy_zero, _fuzzy_eq, _crossing)

__all__ = [
    "QColor", "QPen", "QBrush", "QGradient", "QLinearGradient", "QRadialGradient", "QConicalGradient", "QFont",
    "QFontInfo", "QFontMetrics", "QFontMetricsF", "QPainterPath", "QPainterPathStroker", "QPainter", "QImage", "QPixmap",
    "QBitmap", "QRegion", "QPicture", "QTextOption", "set_text_measurer",
]

_USHRT = 65535
_QT_KAPPA = 0.5522847498


def _enum(owner, name):
    """The Qt enum member `owner.name`, looked up on the class so it carries its enum name and value."""
    return getattr(owner, name)


def _etype(v):
    return getattr(v, "etype", "")


def _is_enum(v, etype):
    return getattr(v, "etype", "") == etype


def _div257(x):
    return (x + 128 - ((x + 128) >> 8)) >> 8


def _f32(x):
    return struct.unpack("f", struct.pack("f", x))[0]


def _fin(*vals):
    for v in vals:
        if v != v or v in (math.inf, -math.inf):
            return False
    return True


def _num(v):
    """Numbers go into the display list rounded to four decimals; whole numbers stay ints."""
    r = round(v, 4)
    return int(r) if r == int(r) and abs(r) < 1e15 else r


# ------------------------------------------------------------------------------------------------- QColor

_NAMED = {}
for _entry in """
    aliceblue:f0f8ff;antiquewhite:faebd7;aqua:00ffff;aquamarine:7fffd4;azure:f0ffff;beige:f5f5dc;
    bisque:ffe4c4;black:000000;blanchedalmond:ffebcd;blue:0000ff;blueviolet:8a2be2;brown:a52a2a;
    burlywood:deb887;cadetblue:5f9ea0;chartreuse:7fff00;chocolate:d2691e;coral:ff7f50;
    cornflowerblue:6495ed;cornsilk:fff8dc;crimson:dc143c;cyan:00ffff;darkblue:00008b;darkcyan:008b8b;
    darkgoldenrod:b8860b;darkgray:a9a9a9;darkgreen:006400;darkgrey:a9a9a9;darkkhaki:bdb76b;
    darkmagenta:8b008b;darkolivegreen:556b2f;darkorange:ff8c00;darkorchid:9932cc;darkred:8b0000;
    darksalmon:e9967a;darkseagreen:8fbc8f;darkslateblue:483d8b;darkslategray:2f4f4f;darkslategrey:2f4f4f;
    darkturquoise:00ced1;darkviolet:9400d3;deeppink:ff1493;deepskyblue:00bfff;dimgray:696969;
    dimgrey:696969;dodgerblue:1e90ff;firebrick:b22222;floralwhite:fffaf0;forestgreen:228b22;
    fuchsia:ff00ff;gainsboro:dcdcdc;ghostwhite:f8f8ff;gold:ffd700;goldenrod:daa520;gray:808080;
    green:008000;greenyellow:adff2f;grey:808080;honeydew:f0fff0;hotpink:ff69b4;indianred:cd5c5c;
    indigo:4b0082;ivory:fffff0;khaki:f0e68c;lavender:e6e6fa;lavenderblush:fff0f5;lawngreen:7cfc00;
    lemonchiffon:fffacd;lightblue:add8e6;lightcoral:f08080;lightcyan:e0ffff;lightgoldenrodyellow:fafad2;
    lightgray:d3d3d3;lightgreen:90ee90;lightgrey:d3d3d3;lightpink:ffb6c1;lightsalmon:ffa07a;
    lightseagreen:20b2aa;lightskyblue:87cefa;lightslategray:778899;lightslategrey:778899;
    lightsteelblue:b0c4de;lightyellow:ffffe0;lime:00ff00;limegreen:32cd32;linen:faf0e6;magenta:ff00ff;
    maroon:800000;mediumaquamarine:66cdaa;mediumblue:0000cd;mediumorchid:ba55d3;mediumpurple:9370db;
    mediumseagreen:3cb371;mediumslateblue:7b68ee;mediumspringgreen:00fa9a;mediumturquoise:48d1cc;
    mediumvioletred:c71585;midnightblue:191970;mintcream:f5fffa;mistyrose:ffe4e1;moccasin:ffe4b5;
    navajowhite:ffdead;navy:000080;oldlace:fdf5e6;olive:808000;olivedrab:6b8e23;orange:ffa500;
    orangered:ff4500;orchid:da70d6;palegoldenrod:eee8aa;palegreen:98fb98;paleturquoise:afeeee;
    palevioletred:db7093;papayawhip:ffefd5;peachpuff:ffdab9;peru:cd853f;pink:ffc0cb;plum:dda0dd;
    powderblue:b0e0e6;purple:800080;red:ff0000;rosybrown:bc8f8f;royalblue:4169e1;saddlebrown:8b4513;
    salmon:fa8072;sandybrown:f4a460;seagreen:2e8b57;seashell:fff5ee;sienna:a0522d;silver:c0c0c0;
    skyblue:87ceeb;slateblue:6a5acd;slategray:708090;slategrey:708090;snow:fffafa;springgreen:00ff7f;
    steelblue:4682b4;tan:d2b48c;teal:008080;thistle:d8bfd8;tomato:ff6347;transparent:000000;
    turquoise:40e0d0;violet:ee82ee;wheat:f5deb3;white:ffffff;whitesmoke:f5f5f5;yellow:ffff00;
    yellowgreen:9acd32;
""".replace("\n", "").replace(" ", "").split(";"):
    if _entry:
        _n, _v = _entry.split(":")
        _NAMED[_n] = int(_v, 16)

# Qt.GlobalColor members by value: color0, color1, black, white, darkGray, gray, lightGray, red, green, blue, cyan,
# magenta, yellow, darkRed, darkGreen, darkBlue, darkCyan, darkMagenta, darkYellow, transparent.
_GLOBAL_COLORS = [0xffffffff, 0xff000000, 0xff000000, 0xffffffff, 0xff808080, 0xffa0a0a4, 0xffc0c0c0, 0xffff0000,
                  0xff00ff00, 0xff0000ff, 0xff00ffff, 0xffff00ff, 0xffffff00, 0xff800000, 0xff008000, 0xff000080,
                  0xff008080, 0xff800080, 0xff808000, 0x00000000]

_HEX = re.compile(r"^#([0-9a-fA-F]+)$")

_INVALID, _RGB, _HSV, _CMYK, _HSL = 0, 1, 2, 3, 4


class QColor(QtBase):
    """A color kept as Qt keeps it: a spec and four 16-bit channels (alpha first)."""

    def __init__(self, *args):
        self._spec = _INVALID
        self._c = [_USHRT, 0, 0, 0]
        n = len(args)
        if n == 0:
            return
        if n == 1:
            a = args[0]
            if isinstance(a, QColor):
                self._spec, self._c = a._spec, list(a._c)
            elif isinstance(a, str):
                self.setNamedColor(a)
            elif _is_enum(a, "GlobalColor"):
                v = _GLOBAL_COLORS[int(a)] if 0 <= int(a) < len(_GLOBAL_COLORS) else 0xff000000
                self._set_argb(v)
            elif isinstance(a, int):
                self._set_argb(a | 0xff000000)
            else:
                raise TypeError(f"QColor cannot be made from {type(a).__name__}")
            return
        if n == 2 and isinstance(args[0], (int, QEnum)) and _is_enum(args[0], "GlobalColor"):
            self._set_argb(_GLOBAL_COLORS[int(args[0])])
            return
        self.setRgb(*args)

    # --- construction helpers
    def _set_argb(self, v):
        self._spec = _RGB
        self._c = [((v >> 24) & 255) * 257, ((v >> 16) & 255) * 257, ((v >> 8) & 255) * 257, (v & 255) * 257]

    @staticmethod
    def _make(spec, a, x, y, z):
        c = QColor()
        c._spec = spec
        c._c = [a, x, y, z]
        return c

    def __copy__(self):
        return QColor(self)

    def __deepcopy__(self, memo):
        return QColor(self)

    def __reduce__(self):
        return QColor, (self.name(QColor.HexArgb),)

    def __repr__(self):
        r, g, b, a = self._rgb16()
        return (f"PySide6.QtGui.QColor.fromRgbF({r / _USHRT:f}, {g / _USHRT:f}, {b / _USHRT:f}, {a / _USHRT:f})"
                if self._spec else "PySide6.QtGui.QColor()")

    # --- names
    def setNamedColor(self, name):
        s = name.replace(" ", "")
        m = _HEX.match(s)
        if m:
            digits = m.group(1)
            n = len(digits)
            if n in (3, 6, 8, 9, 12):
                if n == 3:
                    r, g, b = (int(d, 16) * 17 for d in digits)
                    return self._set_argb(0xff000000 | r << 16 | g << 8 | b)
                if n == 6:
                    return self._set_argb(0xff000000 | int(digits, 16))
                if n == 8:
                    return self._set_argb(int(digits, 16))
                k = n // 3
                r, g, b = (int(digits[i * k:(i + 1) * k], 16) for i in range(3))
                scale = (1 << (4 * k)) - 1
                self._spec = _RGB
                self._c = [_USHRT, _round(r * _USHRT / scale), _round(g * _USHRT / scale), _round(b * _USHRT / scale)]
                return None
            self._spec = _INVALID
            return None
        key = s.lower()
        if key == "transparent":
            return self._set_argb(0)
        v = _NAMED.get(key)
        if v is None:
            self._spec = _INVALID
            return None
        return self._set_argb(0xff000000 | v)

    @staticmethod
    def fromString(name, *args):
        c = QColor()
        c.setNamedColor(name)
        return c

    @staticmethod
    def isValidColorName(name):
        c = QColor()
        c.setNamedColor(name)
        return c._spec != _INVALID

    isValidColor = isValidColorName

    @staticmethod
    def colorNames():
        return sorted(_NAMED)

    def name(self, fmt=None):
        r, g, b, a = self._rgb8()
        if fmt is not None and int(fmt) == 1:
            return f"#{a:02x}{r:02x}{g:02x}{b:02x}"
        return f"#{r:02x}{g:02x}{b:02x}"

    # --- state
    def isValid(self):
        return self._spec != _INVALID

    def spec(self):
        return QColor.Spec(self._spec)

    def _rgb16(self):
        """(r, g, b, a) of the 16-bit rgb form."""
        s = self._spec
        a, x, y, z = self._c
        if s == _RGB or s == _INVALID:
            return x, y, z, a
        if s == _HSV:
            if y == 0 or x == _USHRT:
                return z, z, z, a
            h = 0.0 if x == 36000 else _f32(x / 6000.0)
            sat = _f32(y / 65535.0)
            v = _f32(z / 65535.0)
            i = int(h)
            f = _f32(h - i)
            p = _f32(v * _f32(1.0 - sat))
            if i & 1:
                q = _f32(v * _f32(1.0 - _f32(sat * f)))
                rgb = {1: (q, v, p), 3: (p, q, v), 5: (v, p, q)}[i]
            else:
                t = _f32(v * _f32(1.0 - _f32(sat * _f32(1.0 - f))))
                rgb = {0: (v, t, p), 2: (p, v, t), 4: (t, p, v)}[i]
            return (_round(_f32(rgb[0] * 65535.0)), _round(_f32(rgb[1] * 65535.0)), _round(_f32(rgb[2] * 65535.0)), a)
        if s == _HSL:
            if y == 0 or x == _USHRT:
                return z, z, z, a
            h = 0.0 if x == 36000 else _f32(x / 36000.0)
            sat = _f32(y / 65535.0)
            l = _f32(z / 65535.0)
            temp2 = _f32(l * _f32(1.0 + sat)) if l < 0.5 else _f32(_f32(l + sat) - _f32(l * sat))
            temp1 = _f32(_f32(2.0 * l) - temp2)
            third = _f32(1.0 / 3.0)
            out = []
            for t3 in (_f32(h + third), h, _f32(h - third)):
                if t3 < 0.0:
                    t3 = _f32(t3 + 1.0)
                elif t3 > 1.0:
                    t3 = _f32(t3 - 1.0)
                six = _f32(t3 * 6.0)
                if six < 1.0:
                    v = _f32(temp1 + _f32(_f32(temp2 - temp1) * six))
                elif _f32(t3 * 2.0) < 1.0:
                    v = temp2
                elif _f32(t3 * 3.0) < 2.0:
                    v = _f32(temp1 + _f32(_f32(_f32(temp2 - temp1) * _f32(_f32(2.0 / 3.0) - t3)) * 6.0))
                else:
                    v = temp1
                if sat == 1.0 and z == 32768 and v < 2e-5:
                    v = 0.0
                out.append(_round(_f32(v * 65535.0)))
            return out[0], out[1], out[2], a        # cmyk: channels are c, m, y with the black in the extra slot
        c, m, yy, k = self._cmyk_raw
        return (_round((1.0 - min(1.0, c / 65535.0 * (1 - k / 65535.0) + k / 65535.0)) * _USHRT),
                _round((1.0 - min(1.0, m / 65535.0 * (1 - k / 65535.0) + k / 65535.0)) * _USHRT),
                _round((1.0 - min(1.0, yy / 65535.0 * (1 - k / 65535.0) + k / 65535.0)) * _USHRT), a)

    def _rgb8(self):
        r, g, b, a = self._rgb16()
        return _div257(r), _div257(g), _div257(b), _div257(a)

    # --- conversions
    def toRgb(self):
        if self._spec in (_RGB, _INVALID):
            return QColor(self)
        r, g, b, a = self._rgb16()
        return QColor._make(_RGB, a, r, g, b)

    def toHsv(self):
        if self._spec in (_HSV, _INVALID):
            return QColor(self)
        r, g, b, a = self._rgb16()
        mx, mn = max(r, g, b), min(r, g, b)
        delta = mx - mn
        if delta == 0:
            return QColor._make(_HSV, a, _USHRT, 0, mx)
        sat = _qround(delta / mx * 65535.0)
        return QColor._make(_HSV, a, _hue100(r, g, b, mx, delta), sat, mx)

    def toHsl(self):
        if self._spec in (_HSL, _INVALID):
            return QColor(self)
        r, g, b, a = self._rgb16()
        mx, mn = max(r, g, b), min(r, g, b)
        delta = mx - mn
        total = mx + mn
        light = _qround(total / 2.0)
        if delta == 0:
            return QColor._make(_HSL, a, _USHRT, 0, light)
        if total < _USHRT:
            sat = _qround(delta / total * 65535.0)
        else:
            sat = _qround(delta / (131070.0 - total) * 65535.0)
        return QColor._make(_HSL, a, _hue100(r, g, b, mx, delta), sat, light)
    def toCmyk(self):
        r, g, b, a = self._rgb16()
        c, m, y = 1.0 - r / 65535.0, 1.0 - g / 65535.0, 1.0 - b / 65535.0
        k = min(c, m, y)
        if not _fuzzy_zero(k - 1):
            c, m, y = (c - k) / (1.0 - k), (m - k) / (1.0 - k), (y - k) / (1.0 - k)
        else:
            c = m = y = 0.0
        out = QColor._make(_CMYK, a, _round(c * _USHRT), _round(m * _USHRT), _round(y * _USHRT))
        out._cmyk_raw = (out._c[1], out._c[2], out._c[3], _round(k * _USHRT))
        return out

    def convertTo(self, spec):
        spec = int(spec)
        if self._spec == _INVALID or spec == self._spec:
            return QColor(self)
        return {_RGB: self.toRgb, _HSV: self.toHsv, _HSL: self.toHsl, _CMYK: self.toCmyk}.get(spec, self.toRgb)()

    # --- rgb access
    def red(self):
        return self._rgb8()[0]

    def green(self):
        return self._rgb8()[1]

    def blue(self):
        return self._rgb8()[2]

    def alpha(self):
        return _div257(self._c[0])

    def redF(self):
        return _f32(self._rgb16()[0] / 65535.0)

    def greenF(self):
        return _f32(self._rgb16()[1] / 65535.0)

    def blueF(self):
        return _f32(self._rgb16()[2] / 65535.0)

    def alphaF(self):
        return _f32(self._c[0] / 65535.0)

    def rgb(self):
        r, g, b, _ = self._rgb8()
        return 0xff000000 | (r << 16) | (g << 8) | b

    def rgba(self):
        r, g, b, a = self._rgb8()
        return (a << 24) | (r << 16) | (g << 8) | b

    def getRgb(self):
        return self._rgb8()

    def getRgbF(self):
        r, g, b, a = self._rgb16()
        return (_f32(r / 65535.0), _f32(g / 65535.0), _f32(b / 65535.0), _f32(a / 65535.0))

    def setRgb(self, *args):
        if len(args) == 1:
            self._set_argb(int(args[0]) | 0xff000000)
            return
        r, g, b = (int(v) for v in args[:3])
        a = int(args[3]) if len(args) > 3 else 255
        if not all(0 <= v <= 255 for v in (r, g, b, a)):
            self._spec = _INVALID
            self._c = [0, 0, 0, 0]
            return
        self._spec = _RGB
        self._c = [a * 257, r * 257, g * 257, b * 257]

    def setRgba(self, v):
        self._set_argb(int(v))

    def setRgbF(self, r, g, b, a=1.0):
        if not all(0.0 <= v <= 1.0 for v in (r, g, b, a)):
            r, g, b, a = (min(1.0, max(0.0, v)) for v in (r, g, b, a))
        self._spec = _RGB
        self._c = [_round(a * _USHRT), _round(r * _USHRT), _round(g * _USHRT), _round(b * _USHRT)]

    @staticmethod
    def fromRgb(*args):
        c = QColor()
        c.setRgb(*args)
        return c

    @staticmethod
    def fromRgba(v):
        c = QColor()
        c._set_argb(int(v))
        return c

    @staticmethod
    def fromRgbF(r, g, b, a=1.0):
        c = QColor()
        c.setRgbF(r, g, b, a)
        return c

    def _to_rgb_inplace(self):
        if self._spec not in (_RGB, _INVALID):
            r = self.toRgb()
            self._spec, self._c = r._spec, r._c

    def setRed(self, v):
        self._to_rgb_inplace()
        self._c[1] = int(v) * 257

    def setGreen(self, v):
        self._to_rgb_inplace()
        self._c[2] = int(v) * 257

    def setBlue(self, v):
        self._to_rgb_inplace()
        self._c[3] = int(v) * 257

    def setRedF(self, v):
        self._to_rgb_inplace()
        self._c[1] = _round(v * _USHRT)

    def setGreenF(self, v):
        self._to_rgb_inplace()
        self._c[2] = _round(v * _USHRT)

    def setBlueF(self, v):
        self._to_rgb_inplace()
        self._c[3] = _round(v * _USHRT)

    def setAlpha(self, v):
        v = int(v)
        if 0 <= v <= 255:
            self._c[0] = v * 257

    def setAlphaF(self, v):
        if 0.0 <= v <= 1.0:
            self._c[0] = _round(v * _USHRT)

    # --- hsv / hsl access
    def _hsv(self):
        return self if self._spec == _HSV else self.toHsv()

    def _hsl(self):
        return self if self._spec == _HSL else self.toHsl()

    def hsvHue(self):
        h = self._hsv()._c[1]
        return -1 if h == _USHRT else h // 100

    hue = hsvHue

    def hsvSaturation(self):
        return _div257(self._hsv()._c[2])

    saturation = hsvSaturation

    def value(self):
        return _div257(self._hsv()._c[3])

    def hsvHueF(self):
        h = self._hsv()._c[1]
        return -1.0 if h == _USHRT else _f32(h / 36000.0)

    hueF = hsvHueF

    def hsvSaturationF(self):
        return _f32(self._hsv()._c[2] / 65535.0)

    saturationF = hsvSaturationF

    def valueF(self):
        return _f32(self._hsv()._c[3] / 65535.0)

    def hslHue(self):
        h = self._hsl()._c[1]
        return -1 if h == _USHRT else h // 100

    def hslSaturation(self):
        return _div257(self._hsl()._c[2])

    def lightness(self):
        return _div257(self._hsl()._c[3])

    def hslHueF(self):
        h = self._hsl()._c[1]
        return -1.0 if h == _USHRT else _f32(h / 36000.0)

    def hslSaturationF(self):
        return _f32(self._hsl()._c[2] / 65535.0)

    def lightnessF(self):
        return _f32(self._hsl()._c[3] / 65535.0)

    def getHsv(self):
        c = self._hsv()
        h = -1 if c._c[1] == _USHRT else c._c[1] // 100
        return (h, _div257(c._c[2]), _div257(c._c[3]), _div257(c._c[0]))

    def getHsvF(self):
        c = self._hsv()
        h = -1.0 if c._c[1] == _USHRT else _f32(c._c[1] / 36000.0)
        return (h, _f32(c._c[2] / 65535.0), _f32(c._c[3] / 65535.0), _f32(c._c[0] / 65535.0))

    def getHsl(self):
        c = self._hsl()
        h = -1 if c._c[1] == _USHRT else c._c[1] // 100
        return (h, _div257(c._c[2]), _div257(c._c[3]), _div257(c._c[0]))

    def getHslF(self):
        c = self._hsl()
        h = -1.0 if c._c[1] == _USHRT else _f32(c._c[1] / 36000.0)
        return (h, _f32(c._c[2] / 65535.0), _f32(c._c[3] / 65535.0), _f32(c._c[0] / 65535.0))

    def _set_hs(self, spec, h, s, v, a):
        if h < -1 or h > 359 or not (0 <= s <= 255 and 0 <= v <= 255 and 0 <= a <= 255):
            self._spec = _INVALID
            return
        self._spec = spec
        self._c = [a * 257, _USHRT if h == -1 else (h % 360) * 100, s * 257, v * 257]

    def _set_hs_f(self, spec, h, s, v, a):
        if ((h < 0.0 or h > 1.0) and h != -1.0) or not (0.0 <= s <= 1.0 and 0.0 <= v <= 1.0 and 0.0 <= a <= 1.0):
            self._spec = _INVALID
            return
        hue = _USHRT if h == -1.0 else _round(h * 36000)
        self._spec = spec
        self._c = [_round(a * _USHRT), hue, _round(s * _USHRT), _round(v * _USHRT)]

    def setHsv(self, h, s, v, a=255):
        self._set_hs(_HSV, int(h), int(s), int(v), int(a))

    def setHsvF(self, h, s, v, a=1.0):
        self._set_hs_f(_HSV, h, s, v, a)

    def setHsl(self, h, s, l, a=255):
        self._set_hs(_HSL, int(h), int(s), int(l), int(a))

    def setHslF(self, h, s, l, a=1.0):
        self._set_hs_f(_HSL, h, s, l, a)

    @staticmethod
    def fromHsv(h, s, v, a=255):
        c = QColor()
        c.setHsv(h, s, v, a)
        return c

    @staticmethod
    def fromHsvF(h, s, v, a=1.0):
        c = QColor()
        c.setHsvF(h, s, v, a)
        return c

    @staticmethod
    def fromHsl(h, s, l, a=255):
        c = QColor()
        c.setHsl(h, s, l, a)
        return c

    @staticmethod
    def fromHslF(h, s, l, a=1.0):
        c = QColor()
        c.setHslF(h, s, l, a)
        return c

    # --- lighter and darker
    def lighter(self, factor=150):
        if factor <= 0:
            return QColor(self)
        if factor < 100:
            return self.darker(10000 // factor)
        hsv = self.toHsv()
        if hsv._spec == _INVALID:
            return QColor(self)
        s = hsv._c[2]
        v = (factor * hsv._c[3]) // 100
        if v > _USHRT:
            s -= v - _USHRT
            if s < 0:
                s = 0
            v = _USHRT
        hsv._c[2], hsv._c[3] = s, v
        return hsv.convertTo(self._spec)

    def darker(self, factor=200):
        if factor <= 0:
            return QColor(self)
        if factor < 100:
            return self.lighter(10000 // factor)
        hsv = self.toHsv()
        if hsv._spec == _INVALID:
            return QColor(self)
        hsv._c[3] = (hsv._c[3] * 100) // factor
        return hsv.convertTo(self._spec)

    # --- comparison
    def _key(self):
        c = self._c
        if self._spec == _HSL:
            return (self._spec, c[0], c[1] % 36000, c[2], c[3])
        return (self._spec, c[0], c[1], c[2], c[3])

    def __eq__(self, o):
        return isinstance(o, QColor) and self._key() == o._key()

    def __ne__(self, o):
        return not self.__eq__(o)

    def __hash__(self):
        return hash(self._key())

    # --- the CSS form the canvas takes
    def _css(self):
        if self._spec == _INVALID:
            return "#000000"
        r, g, b, a = self._rgb8()
        if a >= 255:
            return f"#{r:02x}{g:02x}{b:02x}"
        return f"rgba({r},{g},{b},{round(a / 255.0, 4):g})"


def _qround(x):
    return int(x + 0.5) if x >= 0 else int(x - 0.5)


def _hue100(r, g, b, mx, delta):
    """The hue in hundredths of a degree of a color given as 16-bit channels."""
    if r == mx:
        h = (g - b) / delta
    elif g == mx:
        h = 2.0 + (b - r) / delta
    else:
        h = 4.0 + (r - g) / delta
    h *= 60.0
    if h < 0.0:
        h += 360.0
    return _qround(h * 100.0)

def _color_of(v):
    """A QColor from what Qt accepts where a color goes: QColor, Qt.GlobalColor, a name, a QRgb."""
    if isinstance(v, QColor):
        return v
    return QColor(v)


# ------------------------------------------------------------------------------------------ enum numbers
# The numbers of the Qt enum members this module compares with, so that a missing enum table cannot break it.

_NO_PEN, _SOLID_LINE, _DASH_LINE, _DOT_LINE, _DASH_DOT_LINE, _DASH_DOT_DOT_LINE, _CUSTOM_DASH_LINE = 0, 1, 2, 3, 4, 5, 6
_FLAT_CAP, _SQUARE_CAP, _ROUND_CAP = 0, 0x10, 0x20
_MITER_JOIN, _BEVEL_JOIN, _ROUND_JOIN, _SVG_MITER_JOIN = 0, 0x40, 0x80, 0x100
_NO_BRUSH, _SOLID_PATTERN = 0, 1
_LINEAR_GRADIENT_PATTERN, _RADIAL_GRADIENT_PATTERN, _CONICAL_GRADIENT_PATTERN, _TEXTURE_PATTERN = 15, 16, 17, 24
_AL_LEFT, _AL_RIGHT, _AL_HCENTER, _AL_JUSTIFY = 1, 2, 4, 8
_AL_TOP, _AL_BOTTOM, _AL_VCENTER = 0x20, 0x40, 0x80
_TXT_SINGLE_LINE, _TXT_DONT_CLIP, _TXT_WORD_WRAP, _TXT_WRAP_ANYWHERE = 0x100, 0x200, 0x1000, 0x2000
_ELIDE_LEFT, _ELIDE_RIGHT, _ELIDE_MIDDLE = 0, 1, 2
_WINDING_FILL = 1
_REPLACE_CLIP, _INTERSECT_CLIP, _NO_CLIP = 1, 2, 0

_DASH_PATTERNS = {
    _DASH_LINE: [4.0, 2.0], _DOT_LINE: [1.0, 2.0], _DASH_DOT_LINE: [4.0, 2.0, 1.0, 2.0],
    _DASH_DOT_DOT_LINE: [4.0, 2.0, 1.0, 2.0, 1.0, 2.0],
}


def _member(owner, enum_name, value):
    """The member of `owner.enum_name` with this value, so the getter returns what Qt returns."""
    try:
        return getattr(owner, enum_name)(int(value))
    except AttributeError:
        return QEnum(int(value), "", enum_name)


# ----------------------------------------------------------------------------------------------- gradients

class QGradient(QtBase):
    """A color ramp. The subclasses add the geometry."""

    _kind = 3

    def __init__(self, *args):
        self._stops = []
        self._spread = 0
        self._coord_mode = 0
        self._interp_mode = 0
        if args and isinstance(args[0], QGradient):
            o = args[0]
            self._stops = [(p, QColor(c)) for p, c in o._stops]
            self._spread, self._coord_mode, self._interp_mode = o._spread, o._coord_mode, o._interp_mode

    def _copy_fields(self, o):
        self._stops = [(p, QColor(c)) for p, c in o._stops]
        self._spread, self._coord_mode, self._interp_mode = o._spread, o._coord_mode, o._interp_mode

    def type(self):
        return _member(QGradient, "Type", self._kind)

    def setColorAt(self, pos, color):
        if not (0.0 <= pos <= 1.0):
            return
        color = QColor(color)
        for i, (p, _) in enumerate(self._stops):
            if p == pos:
                self._stops[i] = (pos, color)
                return
        self._stops.append((float(pos), color))
        self._stops.sort(key=lambda s: s[0])

    def setStops(self, stops):
        self._stops = []
        for pos, color in stops:
            self.setColorAt(pos, color)

    def stops(self):
        return [(p, QColor(c)) for p, c in self._stops_or_default()]

    def _stops_or_default(self):
        return self._stops or [(0.0, QColor(0, 0, 0)), (1.0, QColor(255, 255, 255))]

    def spread(self):
        return _member(QGradient, "Spread", self._spread)

    def setSpread(self, s):
        self._spread = int(s)

    def coordinateMode(self):
        return _member(QGradient, "CoordinateMode", self._coord_mode)

    def setCoordinateMode(self, m):
        self._coord_mode = int(m)

    def interpolationMode(self):
        return _member(QGradient, "InterpolationMode", self._interp_mode)

    def setInterpolationMode(self, m):
        self._interp_mode = int(m)

    def _stops_flat(self):
        stops = self._stops_or_default()
        out = []
        for p, c in stops:
            out += [_num(p), c._css()]
        return out

    def _same(self, o):
        return (type(self) is type(o) and self._spread == o._spread and self._coord_mode == o._coord_mode
                and len(self._stops) == len(o._stops)
                and all(a[0] == b[0] and a[1] == b[1] for a, b in zip(self._stops, o._stops)))

    def __eq__(self, o):
        return isinstance(o, QGradient) and self._same(o)

    def __ne__(self, o):
        return not self.__eq__(o)

    __hash__ = object.__hash__


def _pt_args(args, n):
    """Read n points or number pairs from the start of `args`; returns the values and the rest."""
    out = []
    i = 0
    for _ in range(n):
        a = args[i]
        if isinstance(a, (QPoint, QPointF)):
            out.append((float(a.x()), float(a.y())))
            i += 1
        else:
            out.append((float(args[i]), float(args[i + 1])))
            i += 2
    return out, args[i:]


class QLinearGradient(QGradient):
    _kind = 0

    def __init__(self, *args):
        super().__init__()
        self._a = (0.0, 0.0)
        self._b = (1.0, 1.0)
        if args and isinstance(args[0], QLinearGradient):
            self._copy_fields(args[0])
            self._a, self._b = args[0]._a, args[0]._b
        elif args:
            pts, _ = _pt_args(args, 2)
            self._a, self._b = pts

    def start(self):
        return QPointF(*self._a)

    def finalStop(self):
        return QPointF(*self._b)

    def setStart(self, *p):
        self._a = _pt_args(p, 1)[0][0]

    def setFinalStop(self, *p):
        self._b = _pt_args(p, 1)[0][0]

    def _same(self, o):
        return super()._same(o) and self._a == o._a and self._b == o._b

    def _paint(self):
        return ["g", 0, _num(self._a[0]), _num(self._a[1]), _num(self._b[0]), _num(self._b[1]), self._spread,
                self._coord_mode, self._stops_flat()]


class QRadialGradient(QGradient):
    _kind = 1

    def __init__(self, *args):
        super().__init__()
        self._c = (0.0, 0.0)
        self._r = 1.0
        self._f = (0.0, 0.0)
        self._fr = 0.0
        if args and isinstance(args[0], QRadialGradient):
            o = args[0]
            self._copy_fields(o)
            self._c, self._r, self._f, self._fr = o._c, o._r, o._f, o._fr
        elif args:
            first_pt = isinstance(args[0], (QPoint, QPointF))
            if first_pt:
                self._c = (float(args[0].x()), float(args[0].y()))
                self._r = float(args[1])
                self._f = self._c
                if len(args) == 3:
                    self._f = _pt_args(args[2:], 1)[0][0]
                elif len(args) == 4:
                    self._f = _pt_args(args[2:], 1)[0][0]
                    self._fr = float(args[3])
            else:
                self._c = (float(args[0]), float(args[1]))
                self._r = float(args[2])
                self._f = self._c
                if len(args) >= 5:
                    self._f = (float(args[3]), float(args[4]))
                if len(args) >= 6:
                    self._fr = float(args[5])
            if self._fr == 0.0:
                self._f = self._clamped_focal()

    def _clamped_focal(self):
        # a focal point on or outside the circle makes the gradient undefined, so Qt pulls it just inside
        dx, dy = self._f[0] - self._c[0], self._f[1] - self._c[1]
        dist = math.hypot(dx, dy)
        limit = self._r * 0.999
        if dist > limit and dist > 0:
            k = limit / dist
            return (self._c[0] + dx * k, self._c[1] + dy * k)
        return self._f

    def center(self):
        return QPointF(*self._c)

    def setCenter(self, *p):
        self._c = _pt_args(p, 1)[0][0]

    def radius(self):
        return self._r

    centerRadius = radius

    def setRadius(self, r):
        self._r = float(r)

    setCenterRadius = setRadius

    def focalPoint(self):
        return QPointF(*self._f)

    def setFocalPoint(self, *p):
        self._f = _pt_args(p, 1)[0][0]

    def focalRadius(self):
        return self._fr

    def setFocalRadius(self, r):
        self._fr = float(r)

    def _same(self, o):
        return super()._same(o) and (self._c, self._r, self._f, self._fr) == (o._c, o._r, o._f, o._fr)

    def _paint(self):
        return ["g", 1, _num(self._c[0]), _num(self._c[1]), _num(self._r), _num(self._f[0]), _num(self._f[1]),
                _num(self._fr), self._spread, self._coord_mode, self._stops_flat()]


class QConicalGradient(QGradient):
    _kind = 2

    def __init__(self, *args):
        super().__init__()
        self._c = (0.0, 0.0)
        self._angle = 0.0
        if args and isinstance(args[0], QConicalGradient):
            self._copy_fields(args[0])
            self._c, self._angle = args[0]._c, args[0]._angle
        elif args:
            pts, rest = _pt_args(args, 1)
            self._c = pts[0]
            self._angle = float(rest[0])

    def center(self):
        return QPointF(*self._c)

    def setCenter(self, *p):
        self._c = _pt_args(p, 1)[0][0]

    def angle(self):
        return self._angle

    def setAngle(self, a):
        self._angle = float(a)

    def _same(self, o):
        return super()._same(o) and (self._c, self._angle) == (o._c, o._angle)

    def _paint(self):
        return ["g", 2, _num(self._c[0]), _num(self._c[1]), _num(self._angle), self._spread, self._coord_mode,
                self._stops_flat()]


# --------------------------------------------------------------------------------------------------- QBrush

class QBrush(QtBase):
    def __init__(self, *args):
        self._style = _NO_BRUSH
        self._color = QColor(0, 0, 0)
        self._gradient = None
        self._transform = QTransform()
        self._texture = None
        if not args:
            return
        a = args[0]
        if isinstance(a, QBrush):
            self._style, self._color = a._style, QColor(a._color)
            self._gradient = _copy_gradient(a._gradient)
            self._transform = QTransform(a._transform)
            self._texture = a._texture
        elif isinstance(a, QGradient):
            self._gradient = _copy_gradient(a)
            self._style = _LINEAR_GRADIENT_PATTERN + a._kind
        elif _is_enum(a, "BrushStyle"):
            self._style = int(a)
        elif isinstance(a, (QPixmap, QImage)):
            self._texture = a
            self._style = _TEXTURE_PATTERN
        else:
            self._color = QColor(a)
            self._style = int(args[1]) if len(args) > 1 else _SOLID_PATTERN
            if len(args) > 1 and isinstance(args[1], (QPixmap, QImage)):
                self._texture = args[1]
                self._style = _TEXTURE_PATTERN

    def __copy__(self):
        return QBrush(self)

    def style(self):
        return _member(Qt, "BrushStyle", self._style)

    def setStyle(self, s):
        self._style = int(s)

    def color(self):
        return QColor(self._color)

    def setColor(self, c):
        self._color = QColor(c)

    def gradient(self):
        return _copy_gradient(self._gradient)

    def texture(self):
        return self._texture if self._texture is not None else QPixmap()

    def setTexture(self, pix):
        self._texture = pix
        self._style = _TEXTURE_PATTERN

    def transform(self):
        return QTransform(self._transform)

    def setTransform(self, t):
        self._transform = QTransform(t)

    def isOpaque(self):
        if self._style == _NO_BRUSH:
            return False
        if self._gradient is not None:
            if isinstance(self._gradient, QRadialGradient) and self._gradient._fr != 0.0:
                return False
            return all(c._c[0] == _USHRT for _, c in self._gradient._stops_or_default())
        return self._style == _SOLID_PATTERN and self._color._c[0] == _USHRT

    def __eq__(self, o):
        if not isinstance(o, QBrush):
            return False
        if self._style != o._style or self._transform != o._transform:
            return False
        if self._gradient is not None or o._gradient is not None:
            return self._gradient is not None and o._gradient is not None and self._gradient._same(o._gradient)
        return self._color == o._color

    def __ne__(self, o):
        return not self.__eq__(o)

    def __hash__(self):
        return hash((self._style, self._color))

    def _paint(self, bg=""):
        """The paint value of the display list for this brush; `bg` is the ground of a hatch."""
        s = self._style
        if s == _NO_BRUSH or s == _TEXTURE_PATTERN:
            return 0
        if s == _SOLID_PATTERN:
            return self._color._css()
        if s >= _LINEAR_GRADIENT_PATTERN:
            return self._gradient._paint() if self._gradient is not None else 0
        return ["h", s, self._color._css(), bg]


def _copy_gradient(g):
    if g is None:
        return None
    return type(g)(g)


def _brush_of(v):
    """A QBrush from what Qt accepts where a brush goes."""
    if isinstance(v, QBrush):
        return v
    if isinstance(v, QGradient):
        return QBrush(v)
    if _is_enum(v, "BrushStyle"):
        return QBrush(v)
    return QBrush(QColor(v))


# ----------------------------------------------------------------------------------------------------- QPen

class QPen(QtBase):
    def __init__(self, *args):
        self._brush = QBrush(QColor(0, 0, 0), _SOLID_PATTERN)
        self._width = 1.0
        self._style = _SOLID_LINE
        self._cap = _SQUARE_CAP
        self._join = _BEVEL_JOIN
        self._miter = 2.0
        self._dash = []
        self._offset = 0.0
        self._cosmetic = False
        if not args:
            return
        a = args[0]
        if isinstance(a, QPen):
            self._brush = QBrush(a._brush)
            self._width, self._style, self._cap, self._join = a._width, a._style, a._cap, a._join
            self._miter, self._dash, self._offset, self._cosmetic = a._miter, list(a._dash), a._offset, a._cosmetic
            return
        if _is_enum(a, "PenStyle"):
            self._style = int(a)
            return
        self._brush = QBrush(a) if isinstance(a, QBrush) else QBrush(QColor(a), _SOLID_PATTERN)
        if len(args) > 1:
            self._width = float(args[1])
        if len(args) > 2:
            self._style = int(args[2])
        if len(args) > 3:
            self._cap = int(args[3])
        if len(args) > 4:
            self._join = int(args[4])

    def __copy__(self):
        return QPen(self)

    def style(self):
        return _member(Qt, "PenStyle", self._style)

    def setStyle(self, s):
        self._style = int(s)

    def width(self):
        return _round(self._width)

    def widthF(self):
        return self._width

    def setWidth(self, w):
        self._width = float(int(w))

    def setWidthF(self, w):
        if w < 0.0:
            return
        self._width = float(w)

    def color(self):
        return self._brush.color()

    def setColor(self, c):
        self._brush = QBrush(QColor(c), _SOLID_PATTERN)

    def brush(self):
        return QBrush(self._brush)

    def setBrush(self, b):
        self._brush = QBrush(_brush_of(b))

    def capStyle(self):
        return _member(Qt, "PenCapStyle", self._cap)

    def setCapStyle(self, c):
        self._cap = int(c)

    def joinStyle(self):
        return _member(Qt, "PenJoinStyle", self._join)

    def setJoinStyle(self, j):
        self._join = int(j)

    def miterLimit(self):
        return self._miter

    def setMiterLimit(self, m):
        self._miter = float(m)

    def dashPattern(self):
        if self._style == _CUSTOM_DASH_LINE:
            return list(self._dash)
        return list(_DASH_PATTERNS.get(self._style, []))

    def setDashPattern(self, pattern):
        pattern = [float(p) for p in pattern]
        if not pattern:
            return
        if len(pattern) % 2:
            pattern.append(1.0)
        self._dash = pattern
        self._style = _CUSTOM_DASH_LINE

    def dashOffset(self):
        return self._offset

    def setDashOffset(self, o):
        if self._style != _CUSTOM_DASH_LINE:
            self._dash = list(_DASH_PATTERNS.get(self._style, []))
            self._style = _CUSTOM_DASH_LINE
        self._offset = float(o)

    def isSolid(self):
        return self._brush._style == _SOLID_PATTERN

    def isCosmetic(self):
        return self._cosmetic or self._width == 0

    def setCosmetic(self, c):
        self._cosmetic = bool(c)

    def __eq__(self, o):
        return (isinstance(o, QPen) and self._style == o._style and self._width == o._width and self._cap == o._cap
                and self._join == o._join and self._miter == o._miter and self._brush == o._brush
                and self.dashPattern() == o.dashPattern() and self._offset == o._offset
                and self._cosmetic == o._cosmetic)

    def __ne__(self, o):
        return not self.__eq__(o)

    def __hash__(self):
        return hash((self._style, self._width, self._cap, self._join))

    def _op(self):
        """The pen value of the display list: 0 or [paint, width, cap, join, miter, dash, offset, cosmetic]."""
        if self._style == _NO_PEN:
            return 0
        paint = self._brush._paint()
        if paint == 0:
            return 0
        dash = self.dashPattern() if self._style != _SOLID_LINE else []
        cap = 1 if self._cap == _SQUARE_CAP else 2 if self._cap == _ROUND_CAP else 0
        join = 1 if self._join == _BEVEL_JOIN else 2 if self._join == _ROUND_JOIN else 0
        return [paint, _num(self._width), cap, join, _num(self._miter), [_num(d) for d in dash] if dash else 0,
                _num(self._offset), 1 if self._cosmetic else 0]


def _pen_of(v):
    if isinstance(v, QPen):
        return v
    if _is_enum(v, "PenStyle"):
        return QPen(v)
    if isinstance(v, QBrush):
        return QPen(v)
    return QPen(QColor(v))


# ----------------------------------------------------------------------------------------------- text measure

_MEASURER = None
_MEASURE_CACHE = {}

# Advance widths in 1/1000 em of the Helvetica family, for the approximation used without a measurer.
_WIDTHS = {
    " ": 278, "!": 278, '"': 355, "#": 556, "$": 556, "%": 889, "&": 667, "'": 191, "(": 333, ")": 333, "*": 389,
    "+": 584, ",": 278, "-": 333, ".": 278, "/": 278, ":": 278, ";": 278, "<": 584, "=": 584, ">": 584, "?": 556,
    "@": 1015, "A": 667, "B": 667, "C": 722, "D": 722, "E": 667, "F": 611, "G": 778, "H": 722, "I": 278, "J": 500,
    "K": 667, "L": 556, "M": 833, "N": 722, "O": 778, "P": 667, "Q": 778, "R": 722, "S": 667, "T": 611, "U": 722,
    "V": 667, "W": 944, "X": 667, "Y": 667, "Z": 611, "[": 278, "\\": 278, "]": 278, "^": 469, "_": 556, "`": 333,
    "a": 556, "b": 556, "c": 500, "d": 556, "e": 556, "f": 278, "g": 556, "h": 556, "i": 222, "j": 222, "k": 500,
    "l": 222, "m": 833, "n": 556, "o": 556, "p": 556, "q": 556, "r": 333, "s": 500, "t": 278, "u": 556, "v": 500,
    "w": 722, "x": 500, "y": 500, "z": 500, "{": 334, "|": 260, "}": 334, "~": 584,
}
for _d in "0123456789":
    _WIDTHS[_d] = 556
_ASCENT_EM, _DESCENT_EM, _LINE_GAP_EM = 0.905, 0.212, 0.033
_X_HEIGHT_EM, _CAP_HEIGHT_EM = 0.519, 0.716


def set_text_measurer(fn):
    """Install `fn(css_font, text) -> (advance, ascent, descent[, overhang[, ink[, leading]]])` in px, or None for
    the built-in approximation. The ascent and descent are those of the font (what canvas calls fontBoundingBox),
    not of the text. The overhang is how far the ink of the last character goes past the advance (0 when it does
    not). The ink is how far the text itself rises above the base line. The leading is the space the font puts
    between two lines; a measurer that cannot read it leaves it out."""
    global _MEASURER
    _MEASURER = fn
    _MEASURE_CACHE.clear()


def _char_em(ch):
    w = _WIDTHS.get(ch)
    if w is not None:
        return w / 1000.0
    o = ord(ch)
    if o < 32:
        return 0.0
    if 0x2E80 <= o <= 0x9FFF or 0xAC00 <= o <= 0xD7AF or 0xFF00 <= o <= 0xFFEF or 0x3000 <= o <= 0x30FF:
        return 1.0
    if 0x300 <= o <= 0x36F:
        return 0.0
    return 0.556


# The space some fonts ask for between two lines, as a part of the font size. A canvas does not tell it.
_LINE_GAPS = {"bahnschrift": 0.2002, "batang": 0.1484, "dotum": 0.1484, "gulim": 0.1484, "sitka text": 0.25}
_BOX_PX = 2048


def _font_box(font):
    """(ascent, descent, leading) of `font` in px. Qt rounds the height of a line as a whole and its two parts
    one by one, so the leading of a font that asks for no space between lines can still be -1 or 1."""
    css = font._css()
    key = (css, None, "Hg")
    box = _MEASURE_CACHE.get(key)
    if box is None:
        px = font._px_size()
        if _MEASURER is None:
            box = (_ASCENT_EM * px, _DESCENT_EM * px, _LINE_GAP_EM * px)
        else:
            measured = _MEASURER(css, "Hg")
            ascent, descent = measured[1], measured[2]
            if len(measured) > 5:
                leading = measured[5]
            else:
                # The page gives whole pixels at this size. The same font at a big size gives the exact height.
                big = QFont(font)
                big.setPixelSize(_BOX_PX)
                whole = _MEASURER(big._css(), "Hg")
                gap = _LINE_GAPS.get(font.family().lower(), 0.0)
                leading = _round((whole[1] + whole[2]) * px / _BOX_PX + gap * px) - _round(ascent) - _round(descent)
            box = (ascent, descent, leading)
        _MEASURE_CACHE[key] = box
    return box


def _ink_em(font, sample, fallback):
    """How far the ink of `sample` rises above the base line, as a part of the font size. The font is measured
    big: at the size of a label the page gives whole pixels."""
    if _MEASURER is None:
        return fallback
    big = QFont(font)
    big.setPixelSize(_BOX_PX)
    css = big._css()
    key = (css, "ink", sample)
    part = _MEASURE_CACHE.get(key)
    if part is None:
        measured = _MEASURER(css, sample)
        part = measured[4] / _BOX_PX if len(measured) > 4 and measured[4] > 0 else fallback
        _MEASURE_CACHE[key] = part
    return part


def _measure(font, text):
    """(advance, ascent, descent, overhang) in px of `text` in `font`, with the letter spacing of the font
    included."""
    css = font._css()
    spacing = font._spacing_px()
    key = (css, spacing, text)
    r = _MEASURE_CACHE.get(key)
    if r is not None:
        return r
    shown = font._shown(text)
    overhang = 0.0
    if _MEASURER is not None:
        measured = _MEASURER(css, shown) if shown else (0.0, 0.0, 0.0)
        advance = measured[0]
        if len(measured) > 3:
            overhang = measured[3]
        ascent, descent = _font_box(font)[:2]
    else:
        px = font._px_size()
        em = sum(_char_em(c) for c in shown)
        if font._weight > 500:
            em *= 1.06
        if font._capitalization == 3:
            em *= 0.92
        advance = em * px * (font._stretch / 100.0 if font._stretch else 1.0)
        ascent, descent = _ASCENT_EM * px, _DESCENT_EM * px
    advance += spacing * len(shown)
    r = _MEASURE_CACHE[key] = (advance, ascent, descent, overhang)
    return r


# ----------------------------------------------------------------------------------------------------- QFont

_LEGACY_WEIGHTS = [(0, 100), (12, 200), (25, 300), (50, 400), (57, 500), (63, 600), (75, 700), (81, 800), (87, 900)]


def _legacy_weight(w):
    # short font strings carry the weight on the 0..99 scale of the older Qt
    if w > 99:
        return 900
    out = 100
    for limit, value in _LEGACY_WEIGHTS:
        if w >= limit:
            out = value
    return out


# The bit of the resolve mask that says a property was set, and the fields that hold the property.
_FONT_PARTS = ((0x20000, ("_families",)), (0x2, ("_pt", "_px")), (0x4, ("_hint",)), (0x8, ("_strategy",)),
               (0x10, ("_weight",)), (0x20, ("_style",)), (0x40, ("_underline",)), (0x80, ("_overline",)),
               (0x100, ("_strike",)), (0x200, ("_fixed",)), (0x400, ("_stretch",)), (0x800, ("_kerning",)),
               (0x1000, ("_capitalization",)), (0x2000, ("_spacing", "_spacing_abs")), (0x4000, ("_word_spacing",)),
               (0x8000, ("_hinting",)), (0x10000, ("_style_name",)))


class QFont(QtBase):
    DEFAULT_FAMILY = "Segoe UI"
    DEFAULT_POINT_SIZE = 9.0
    # The font of the application: a font made without arguments is a copy of it.
    _q_app = None

    def __init__(self, *args):
        self._q_mask = 0
        if not args and QFont._q_app is not None:
            self.__dict__.update({k: (list(v) if isinstance(v, list) else v)
                                  for k, v in QFont._q_app.__dict__.items()})
            self._q_mask = 0
            return
        self._families = [QFont.DEFAULT_FAMILY]
        self._pt = QFont.DEFAULT_POINT_SIZE
        self._px = -1
        self._weight = 400
        self._style = 0
        self._underline = self._strike = self._overline = False
        self._fixed = False
        self._kerning = True
        self._spacing_abs = False
        self._spacing = 0.0
        self._word_spacing = 0.0
        self._stretch = 0
        self._capitalization = 0
        self._hint = 5
        self._strategy = 1
        self._hinting = 0
        self._style_name = ""
        if not args:
            return
        a = args[0]
        if isinstance(a, QFont):
            self.__dict__.update({k: (list(v) if isinstance(v, list) else v) for k, v in a.__dict__.items()})
            return
        families = list(a) if isinstance(a, (list, tuple)) else [a]
        self._families = [str(f) for f in families]
        self._q_mask = 0x20000
        pt = int(args[1]) if len(args) > 1 else -1
        self._pt = float(pt) if pt > 0 else 12.0
        if pt > 0:
            self._q_mask |= 0x2
        if len(args) > 2 and args[2] != -1:
            self._weight = int(args[2])
            self._q_mask |= 0x30
        if len(args) > 3:
            self._style = 1 if args[3] else 0
            if args[3]:
                self._q_mask |= 0x20

    def __copy__(self):
        return QFont(self)

    def __reduce__(self):
        return QFont, (list(self._families), self._pt if self._pt > 0 else -1)

    # --- family
    def family(self):
        return self._families[0] if self._families else ""

    def setFamily(self, f):
        self._families = [str(f)]
        self._q_mask |= 0x20000

    def families(self):
        return list(self._families)

    def setFamilies(self, fams):
        self._families = [str(f) for f in fams]
        self._q_mask |= 0x20000

    def styleName(self):
        return self._style_name

    def setStyleName(self, n):
        self._style_name = str(n)
        self._q_mask |= 0x10000

    def defaultFamily(self):
        return QFont.DEFAULT_FAMILY

    def lastResortFamily(self):
        return "sans-serif"

    # --- size
    def pointSize(self):
        return _round(self._pt) if self._pt > 0 else -1

    def pointSizeF(self):
        return self._pt

    def setPointSize(self, p):
        if p <= 0:
            return
        self._pt, self._px = float(int(p)), -1
        self._q_mask |= 0x2

    def setPointSizeF(self, p):
        if p <= 0:
            return
        self._pt, self._px = float(p), -1
        self._q_mask |= 0x2

    def pixelSize(self):
        return self._px

    def setPixelSize(self, p):
        if p <= 0:
            return
        self._px, self._pt = int(p), -1.0
        self._q_mask |= 0x2

    # --- weight and style
    def weight(self):
        return _member(QFont, "Weight", self._weight)

    def setWeight(self, w):
        self._weight = int(w)
        self._q_mask |= 0x10

    def bold(self):
        return self._weight > 500

    def setBold(self, b):
        self._weight = 700 if b else 400
        self._q_mask |= 0x10

    def italic(self):
        return self._style != 0

    def setItalic(self, b):
        self._style = 1 if b else 0
        self._q_mask |= 0x20

    def style(self):
        return _member(QFont, "Style", self._style)

    def setStyle(self, s):
        self._style = int(s)
        self._q_mask |= 0x20

    def underline(self):
        return self._underline

    def setUnderline(self, b):
        self._underline = bool(b)
        self._q_mask |= 0x40

    def strikeOut(self):
        return self._strike

    def setStrikeOut(self, b):
        self._strike = bool(b)
        self._q_mask |= 0x100

    def overline(self):
        return self._overline

    def setOverline(self, b):
        self._overline = bool(b)
        self._q_mask |= 0x80

    def fixedPitch(self):
        return self._fixed

    def setFixedPitch(self, b):
        self._fixed = bool(b)
        self._q_mask |= 0x200

    def kerning(self):
        return self._kerning

    def setKerning(self, b):
        self._kerning = bool(b)
        self._q_mask |= 0x800

    def letterSpacing(self):
        return self._spacing

    def letterSpacingType(self):
        return _member(QFont, "SpacingType", 1 if self._spacing_abs else 0)

    def setLetterSpacing(self, kind, spacing):
        self._spacing_abs = int(kind) == 1
        self._spacing = float(spacing)
        self._q_mask |= 0x2000

    def wordSpacing(self):
        return self._word_spacing

    def setWordSpacing(self, s):
        self._word_spacing = float(s)
        self._q_mask |= 0x4000

    def capitalization(self):
        return _member(QFont, "Capitalization", self._capitalization)

    def setCapitalization(self, c):
        self._capitalization = int(c)
        self._q_mask |= 0x1000

    def stretch(self):
        return self._stretch

    def setStretch(self, s):
        self._stretch = int(s)
        self._q_mask |= 0x400

    def styleHint(self):
        return _member(QFont, "StyleHint", self._hint)

    def setStyleHint(self, hint, strategy=None):
        self._hint = int(hint)
        if strategy is not None:
            self._strategy = int(strategy)
        self._q_mask |= 0xc

    def styleStrategy(self):
        return _member(QFont, "StyleStrategy", self._strategy)

    def setStyleStrategy(self, s):
        self._strategy = int(s)
        self._q_mask |= 0x8

    def hintingPreference(self):
        return _member(QFont, "HintingPreference", self._hinting)

    def setHintingPreference(self, h):
        self._hinting = int(h)
        self._q_mask |= 0x8000

    def resolveMask(self):
        return self._q_mask

    def setResolveMask(self, mask):
        self._q_mask = int(mask)

    def resolve(self, other=None):
        """`other` with the properties that were set on this font."""
        if other is None:
            return QFont(self)
        font = QFont(other)
        for bit, fields in _FONT_PARTS:
            if self._q_mask & bit:
                for field in fields:
                    value = getattr(self, field)
                    setattr(font, field, list(value) if isinstance(value, list) else value)
        font._q_mask = self._q_mask
        return font

    def exactMatch(self):
        return True

    def isCopyOf(self, o):
        return self == o

    def toString(self):
        def num(v):
            return f"{v:g}"

        return ",".join([self.family(), num(self._pt), str(self._px), str(self._hint), str(self._weight), str(self._style),
                         str(int(self._underline)), str(int(self._strike)), str(int(self._fixed)), "0",
                         str(self._capitalization), str(1 if self._spacing_abs else 0), num(self._spacing),
                         num(self._word_spacing), str(self._stretch), str(self._strategy), self._style_name, "0", "0"])

    def fromString(self, s):
        p = s.split(",")
        if len(p) < 9:
            return False
        self._families = [p[0]]
        self._pt = float(p[1])
        self._px = int(p[2])
        self._hint = int(p[3])
        self._weight = int(p[4]) if len(p) >= 16 else _legacy_weight(int(p[4]))
        self._style = int(p[5])
        self._underline, self._strike, self._fixed = bool(int(p[6])), bool(int(p[7])), bool(int(p[8]))
        if len(p) >= 17:
            self._capitalization = int(p[10])
            self._spacing_abs = p[11] == "1"
            self._spacing = float(p[12])
            self._word_spacing = float(p[13])
            self._stretch = int(p[14])
            self._strategy = int(p[15])
            self._style_name = p[16]
        self._q_mask = 0xfffff
        return True

    def _key(self):
        return (tuple(self._families), self._pt, self._px, self._weight, self._style, self._underline, self._strike,
                self._overline, self._fixed, self._spacing_abs, self._spacing, self._word_spacing, self._stretch,
                self._capitalization, self._hint, self._strategy, self._style_name)

    def __eq__(self, o):
        return isinstance(o, QFont) and self._key() == o._key()

    def __ne__(self, o):
        return not self.__eq__(o)

    def __lt__(self, o):
        return self._key() < o._key()

    def __hash__(self):
        return hash(self._key())

    # --- what the canvas needs
    def _px_size(self):
        return float(self._px) if self._px > 0 else self._pt * 96.0 / 72.0

    def _spacing_px(self):
        if self._spacing_abs:
            return self._spacing
        if self._spacing == 0.0 or self._spacing == 100.0:
            return 0.0
        return (self._spacing - 100.0) / 100.0 * 0.5 * self._px_size()

    def _shown(self, text):
        c = self._capitalization
        if c == 1:
            return text.upper()
        if c == 2:
            return text.lower()
        if c == 4:
            return " ".join(w[:1].upper() + w[1:] for w in text.split(" "))
        return text

    def _css(self):
        parts = []
        if self._style == 1:
            parts.append("italic")
        elif self._style == 2:
            parts.append("oblique")
        if self._capitalization == 3:
            parts.append("small-caps")
        if self._weight != 400:
            parts.append(str(self._weight))
        stretch = {50: "ultra-condensed", 62: "extra-condensed", 75: "condensed", 87: "semi-condensed",
                   112: "semi-expanded", 125: "expanded", 150: "extra-expanded", 200: "ultra-expanded"}.get(self._stretch)
        if stretch:
            parts.append(stretch)
        size = self._px_size()
        parts.append(f"{round(size, 3):g}px")
        names = [f'"{f}"' if not re.fullmatch(r"[A-Za-z][A-Za-z0-9-]*", f) or " " in f else f for f in self._families]
        generic = {1: "serif", 2: "monospace", 3: "fantasy", 7: "monospace", 6: "cursive", 8: "fantasy"}.get(self._hint, "sans-serif")
        if self._fixed:
            generic = "monospace"
        parts.append(", ".join(names + [generic]))
        return " ".join(parts)

    def _flags(self):
        return (1 if self._underline else 0) | (2 if self._strike else 0) | (4 if self._overline else 0)


# -------------------------------------------------------------------------------------------- font metrics

# A browser measures text in fractions of a pixel, and widgets are sized in whole pixels from the rounded advance.
# Text that is wider than its place by less than the rounding still fits: it must not be cut or wrapped.
_FIT_SLACK = 0.5


def _layout_lines(font, text, width, flags):
    """Split `text` into lines the way a QPainter lays out a text block: on newlines and, when the flags say
    so, at spaces so that no line is wider than `width` (and anywhere when the flags allow it)."""
    flags = int(flags)
    if flags & _TXT_SINGLE_LINE:
        text = text.replace("\n", " ")
    paragraphs = text.split("\n")
    if not (flags & (_TXT_WORD_WRAP | _TXT_WRAP_ANYWHERE)) or width is None:
        return paragraphs
    width += _FIT_SLACK
    lines = []
    for para in paragraphs:
        if para == "":
            lines.append("")
            continue
        words = re.findall(r"\S+\s*|\s+", para)
        cur = ""
        for w in words:
            trial = cur + w
            if cur and _measure(font, trial.rstrip())[0] > width:
                lines.append(cur.rstrip() if cur.strip() else cur)
                cur = w
            else:
                cur = trial
            if _measure(font, cur.rstrip())[0] > width and (flags & (_TXT_WRAP_ANYWHERE | _TXT_WORD_WRAP)):
                # a single word wider than the line breaks by characters only when the flags allow it
                if flags & _TXT_WRAP_ANYWHERE or len(cur.strip()) > 1 and " " not in cur.strip() and flags & _TXT_WRAP_ANYWHERE:
                    piece = ""
                    for ch in cur:
                        if piece and _measure(font, piece + ch)[0] > width:
                            lines.append(piece)
                            piece = ch
                        else:
                            piece += ch
                    cur = piece
        lines.append(cur.rstrip() if cur.strip() else cur)
    return lines


def _ceil_px(width):
    """A laid-out width in whole pixels: Qt takes the rectangle that holds the text, so it rounds up."""
    return int(math.ceil(width - 1e-6))


class _MetricsBase(QtBase):
    _F = float

    def __init__(self, font):
        if isinstance(font, _MetricsBase):
            font = font._font
        self._font = QFont(font) if not isinstance(font, QFont) else QFont(font)

    def _asc(self):
        return _measure(self._font, "Hg")[1]

    def _desc(self):
        return _measure(self._font, "Hg")[2]

    def _leading(self):
        return _font_box(self._font)[2]

    def _adv(self, text):
        return _measure(self._font, text)[0]

    def _laid_out_width(self, line):
        """The width Qt's text layout gives a line: the advance and what the last character draws past it."""
        measured = _measure(self._font, line)
        return measured[0] + measured[3]

    def _lines(self, rect_w, flags, text):
        return _layout_lines(self._font, text, rect_w, flags)

    def _line_h(self):
        return self._asc() + self._desc() + self._leading()

    # --- shared behavior over the float values; the int class rounds them
    def font(self):
        return QFont(self._font)

    def inFont(self, ch):
        return True

    def inFontUcs4(self, ch):
        return True

    def _block(self, rect, flags, text):
        """(x, y, w, h) of the laid-out block inside `rect` (a QRectF or None)."""
        flags = int(flags)
        width = rect.width() if rect is not None else None
        lines = self._lines(width, flags, text)
        widths = [self._laid_out_width(l) for l in lines]
        w = max(widths) if widths else 0.0
        n = len(lines)
        h = n * (self._asc() + self._desc()) + (n - 1) * self._leading() if n else 0.0
        if rect is None:
            return 0.0, -self._asc(), w, h
        if flags & _AL_RIGHT:
            x = rect.right() - w
        elif flags & _AL_HCENTER:
            x = rect.left() + (rect.width() - w) / 2
        else:
            x = rect.left()
        if flags & _AL_BOTTOM:
            y = rect.bottom() - h
        elif flags & _AL_VCENTER:
            y = rect.top() + (rect.height() - h) / 2
        else:
            y = rect.top()
        return x, y, w, h

    def elidedText(self, text, mode, width, flags=0):
        mode = int(mode)
        n = len(text)
        if mode == 3 or n <= 1 or self._adv(text) <= width + _FIT_SLACK:
            return text
        ell = "…"
        room = width - _round(self._adv(ell))
        if room < 0:
            return ""
        if mode == _ELIDE_RIGHT:
            def taken(k):
                return _round(self._adv(text[:k]))
        elif mode == _ELIDE_LEFT:
            def taken(k):
                return _round(self._adv(text[n - k:]))
        else:
            def taken(k):
                return _round(self._adv(text[:k])) + _round(self._adv(text[n - k:]))
        # Qt takes characters until they fill the room beside the ellipsis, and then drops the last one: a
        # character that fills the room exactly does not stay.
        lo, hi = 1, n
        while lo < hi:
            mid = (lo + hi) // 2
            if taken(mid) >= room:
                hi = mid
            else:
                lo = mid + 1
        keep = lo - 1
        if mode == _ELIDE_RIGHT:
            return text[:keep] + ell
        if mode == _ELIDE_LEFT:
            return ell + text[n - keep:]
        return text[:keep] + ell + text[n - keep:]


class QFontMetricsF(_MetricsBase):
    def horizontalAdvance(self, text, length=-1):
        return self._adv(text if length < 0 else text[:length])

    width = horizontalAdvance

    def ascent(self):
        return self._asc()

    def descent(self):
        return self._desc()

    def height(self):
        return self._asc() + self._desc()

    def leading(self):
        return self._leading()

    def lineSpacing(self):
        return self._asc() + self._desc() + self._leading()

    def averageCharWidth(self):
        return self._adv("abcdefghijklmnopqrstuvwxyz") / 26.0

    def xHeight(self):
        return _ink_em(self._font, "x", _X_HEIGHT_EM) * self._font._px_size()

    def capHeight(self):
        return _ink_em(self._font, "H", _CAP_HEIGHT_EM) * self._font._px_size()

    def maxWidth(self):
        return self._adv("W") * 1.4

    def lineWidth(self):
        return max(1.0, self._font._px_size() / 14.0)

    def underlinePos(self):
        return max(1.0, 0.1 * self._font._px_size())

    def overlinePos(self):
        return self._asc() + 1.0

    def strikeOutPos(self):
        return self._asc() / 3.0

    def minLeftBearing(self):
        return 0.0

    def minRightBearing(self):
        return 0.0

    def leftBearing(self, ch):
        return 0.0

    def rightBearing(self, ch):
        # Only the negative side is known: how far the character draws past its advance.
        return -_measure(self._font, ch)[3]

    def horizontalAdvanceOfChar(self, ch):
        return self._adv(ch)

    def boundingRect(self, *args):
        if len(args) == 1:
            if isinstance(args[0], str):
                return QRectF(0.0, -self._asc(), self._adv(args[0]), self._asc() + self._desc())
            raise TypeError("boundingRect needs a string")
        rect, flags, text = args
        rect = QRectF(rect)
        x, y, w, h = self._block(rect, flags, text)
        return QRectF(x, y, w, h)

    def tightBoundingRect(self, text):
        if not text:
            return QRectF()
        px = self._font._px_size()
        tall = any(c.isupper() or c.isdigit() or c in "bdfhklt'\"" for c in text)
        top = _CAP_HEIGHT_EM * px if tall else _X_HEIGHT_EM * px
        if any(c in "bdfhkl" for c in text):
            top = max(top, 0.73 * px)
        bottom = 0.21 * px if any(c in "gjpqy,;()[]{}|" for c in text) else 0.0
        return QRectF(0.0, -top, max(self._adv(text) - 0.04 * px, 0.0), top + bottom)

    def size(self, flags, text, tabstops=0, tabarray=None):
        x, y, w, h = self._block(QRectF(0, 0, 100000, 100000) if int(flags) & _TXT_WORD_WRAP else None, 0, text) \
            if not int(flags) & _TXT_WORD_WRAP else self._block(QRectF(0, 0, 100000, 100000), flags, text)
        return QSizeF(w, h)


class QFontMetrics(_MetricsBase):
    def horizontalAdvance(self, text, length=-1):
        return _round(self._adv(text if length < 0 else text[:length]))

    width = horizontalAdvance

    def ascent(self):
        return _round(self._asc())

    def descent(self):
        return _round(self._desc())

    def height(self):
        return _round(self._asc()) + _round(self._desc())

    def leading(self):
        return _round(self._leading())

    def lineSpacing(self):
        return _round(self._leading()) + _round(self._asc()) + _round(self._desc())

    def averageCharWidth(self):
        return _round(self._adv("abcdefghijklmnopqrstuvwxyz") / 26.0)

    def xHeight(self):
        return _round(_ink_em(self._font, "x", _X_HEIGHT_EM) * self._font._px_size())

    def capHeight(self):
        return _round(_ink_em(self._font, "H", _CAP_HEIGHT_EM) * self._font._px_size())

    def maxWidth(self):
        return _round(self._adv("W") * 1.4)

    def lineWidth(self):
        return max(1, _round(self._font._px_size() / 14.0))

    def underlinePos(self):
        return max(1, _round(0.1 * self._font._px_size()))

    def overlinePos(self):
        return _round(self._asc()) + 1

    def strikeOutPos(self):
        return max(1, int(self._asc()) // 3)

    def minLeftBearing(self):
        return 0

    def minRightBearing(self):
        return 0

    def leftBearing(self, ch):
        return 0

    def rightBearing(self, ch):
        return -_round(_measure(self._font, ch)[3])

    def horizontalAdvanceOfChar(self, ch):
        return _round(self._adv(ch))

    def boundingRect(self, *args):
        n = len(args)
        if n == 1:
            if isinstance(args[0], str):
                return QRect(0, -_round(self._asc()), _round(self._adv(args[0])), self.height())
            raise TypeError("boundingRect needs a string")
        if n == 3:
            rect, flags, text = args
        elif n == 6:
            rect, flags, text = QRect(args[0], args[1], args[2], args[3]), args[4], args[5]
        else:
            raise TypeError("boundingRect takes (text), (rect, flags, text) or (x, y, w, h, flags, text)")
        x, y, w, h = self._block(QRectF(rect), flags, text)
        return QRect(_round(x), _round(y), _ceil_px(w), _round(h))

    def tightBoundingRect(self, text):
        r = QFontMetricsF(self._font).tightBoundingRect(text)
        return QRect(_round(r.x()), _round(r.y()), _round(r.width()), _round(r.height()))

    def size(self, flags, text, tabstops=0, tabarray=None):
        s = QFontMetricsF(self._font).size(flags, text)
        return QSize(_ceil_px(s.width()), _round(s.height()))


class QFontInfo(QtBase):
    def __init__(self, font):
        self._font = QFont(font)

    def family(self):
        return self._font.family()

    def pointSize(self):
        return self._font.pointSize() if self._font._pt > 0 else _round(self._font._px * 72.0 / 96.0)

    def pointSizeF(self):
        return self._font._pt if self._font._pt > 0 else self._font._px * 72.0 / 96.0

    def pixelSize(self):
        return _round(self._font._px_size())

    def weight(self):
        return self._font.weight()

    def bold(self):
        return self._font.bold()

    def italic(self):
        return self._font.italic()

    def style(self):
        return self._font.style()

    def underline(self):
        return self._font.underline()

    def strikeOut(self):
        return self._font.strikeOut()

    def fixedPitch(self):
        return self._font.fixedPitch()

    def styleHint(self):
        return self._font.styleHint()

    def exactMatch(self):
        return True

    def styleName(self):
        return self._font.styleName()


class QTextOption(QtBase):
    """The layout options a text draw can take: alignment and wrapping."""

    def __init__(self, alignment=None):
        self._align = int(alignment) if alignment is not None else _AL_LEFT
        self._wrap = 1
        self._flags = 0

    def alignment(self):
        return _member(Qt, "AlignmentFlag", self._align)

    def setAlignment(self, a):
        self._align = int(a)

    def wrapMode(self):
        return _member(QTextOption, "WrapMode", self._wrap)

    def setWrapMode(self, m):
        self._wrap = int(m)

    def flags(self):
        return self._flags

    def setFlags(self, f):
        self._flags = int(f)

    def _text_flags(self):
        f = self._align
        if self._wrap in (1, 4):
            f |= _TXT_WORD_WRAP
        elif self._wrap == 3:
            f |= _TXT_WRAP_ANYWHERE | _TXT_WORD_WRAP
        return f


# ------------------------------------------------------------------------------------------- QPainterPath

_MOVE, _LINE, _CURVE, _CURVE_DATA = 0, 1, 2, 3
_ARC_ITERATIONS = 2


def _t_for_arc_angle(angle):
    """The Bezier parameter at which a quarter-circle approximation reaches `angle` degrees."""
    k = _QT_KAPPA
    if _fuzzy_zero(angle):
        return 0.0
    if _fuzzy_eq(angle, 90.0):
        return 1.0
    rad = math.radians(angle)
    cos_a, sin_a = math.cos(rad), math.sin(rad)
    tc = angle / 90.0
    for _ in range(_ARC_ITERATIONS):
        tc -= (((((2 - 3 * k) * tc + 3 * (k - 1)) * tc) * tc + 1 - cos_a)
               / (((6 - 9 * k) * tc + 6 * (k - 1)) * tc))
    ts = tc
    for _ in range(_ARC_ITERATIONS):
        ts -= (((((3 * k - 2) * ts - 6 * k + 3) * ts + 3 * k) * ts - sin_a)
               / (((9 * k - 6) * ts + 12 * k - 6) * ts + 3 * k))
    return 0.5 * (tc + ts)


def _bez_coeffs(t):
    m = 1.0 - t
    return m * m * m, m * m * t * 3, m * t * t * 3, t * t * t


def _ellipse_coords(r, angle, length):
    """The points of the ellipse inside rect `r` at `angle` and at `angle + length`, in degrees."""
    cx, cy = r.x() + r.width() / 2, r.y() + r.height() / 2
    w2, h2 = r.width() / 2, r.height() / 2
    out = []
    for ang in (angle, angle + length):
        theta = ang - 360 * math.floor(ang / 360)
        t = theta / 90
        quadrant = int(t)
        t -= quadrant
        t = _t_for_arc_angle(90 * t)
        if quadrant & 1:
            t = 1 - t
        a, b, c, d = _bez_coeffs(t)
        px, py = a + b + c * _QT_KAPPA, d + c + b * _QT_KAPPA
        if quadrant in (1, 2):
            px = -px
        if quadrant in (0, 1):
            py = -py
        out.append((cx + w2 * px, cy + h2 * py))
    return out


def _bez_pt(p, t):
    a, b, c, d = _bez_coeffs(t)
    return (a * p[0][0] + b * p[1][0] + c * p[2][0] + d * p[3][0], a * p[0][1] + b * p[1][1] + c * p[2][1] + d * p[3][1])


def _bez_on_interval(p, t0, t1):
    """The control points of the part of the cubic `p` between t0 and t1 (de Casteljau, as QBezier does)."""
    if t0 == 0 and t1 == 1:
        return list(p)

    def split(q, t):
        a = [(q[i][0] + (q[i + 1][0] - q[i][0]) * t, q[i][1] + (q[i + 1][1] - q[i][1]) * t) for i in range(3)]
        b = [(a[i][0] + (a[i + 1][0] - a[i][0]) * t, a[i][1] + (a[i + 1][1] - a[i][1]) * t) for i in range(2)]
        c = (b[0][0] + (b[1][0] - b[0][0]) * t, b[0][1] + (b[1][1] - b[0][1]) * t)
        return [q[0], a[0], b[0], c], [c, b[1], a[2], q[3]]

    q = list(p)
    if t0 > 0:
        q = split(q, t0)[1]
    if t1 < 1:
        q = split(q, (t1 - t0) / (1 - t0))[0] if t0 < 1 else q
    return q


def _curves_for_arc(r, start, sweep):
    """(start point, flat list of cubic control points) for an elliptical arc, as QPainterPath builds it."""
    x, y, w, h = r.x(), r.y(), r.width(), r.height()
    w2, h2 = w / 2, h / 2
    w2k, h2k = w2 * _QT_KAPPA, h2 * _QT_KAPPA
    pts = [(x + w, y + h2), (x + w, y + h2 + h2k), (x + w2 + w2k, y + h), (x + w2, y + h), (x + w2 - w2k, y + h),
           (x, y + h2 + h2k), (x, y + h2), (x, y + h2 - h2k), (x + w2 - w2k, y), (x + w2, y), (x + w2 + w2k, y),
           (x + w, y + h2 - h2k), (x + w, y + h2)]
    sweep = max(-360.0, min(360.0, sweep))
    if start == 0.0 and sweep == 360.0:
        return pts[12], [pts[i] for i in range(11, -1, -1)]
    if start == 0.0 and sweep == -360.0:
        return pts[0], [pts[i] for i in range(1, 13)]
    start_seg = int(math.floor(start / 90))
    end_seg = int(math.floor((start + sweep) / 90))
    start_t = (start - start_seg * 90) / 90
    end_t = (start + sweep - end_seg * 90) / 90
    delta = 1 if sweep > 0 else -1
    if delta < 0:
        start_t = 1.0 - start_t
        end_t = 1.0 - end_t
    if _fuzzy_zero(start_t - 1):
        start_t = 0.0
        start_seg += delta
    if _fuzzy_zero(end_t):
        end_t = 1.0
        end_seg -= delta
    start_t = _t_for_arc_angle(start_t * 90)
    end_t = _t_for_arc_angle(end_t * 90)
    split_start = not _fuzzy_zero(start_t)
    split_end = not _fuzzy_zero(end_t - 1)
    end = end_seg + delta
    if start_seg == end:
        quadrant = 3 - ((start_seg % 4) + 4) % 4
        j = 3 * quadrant
        return (pts[j + 3] if delta > 0 else pts[j]), []
    start_pt, end_pt = _ellipse_coords(r, start, sweep)
    out = []
    i = start_seg
    while i != end:
        quadrant = 3 - ((i % 4) + 4) % 4
        j = 3 * quadrant
        b = [pts[j + 3], pts[j + 2], pts[j + 1], pts[j]] if delta > 0 else [pts[j], pts[j + 1], pts[j + 2], pts[j + 3]]
        if start_seg == end_seg and _fuzzy_eq(start_t, end_t):
            return start_pt, []
        if i == start_seg:
            if i == end_seg and split_end:
                b = _bez_on_interval(b, start_t, end_t)
            elif split_start:
                b = _bez_on_interval(b, start_t, 1)
        elif i == end_seg and split_end:
            b = _bez_on_interval(b, 0, end_t)
        out += [b[1], b[2], b[3]]
        i += delta
    out[-1] = end_pt
    return start_pt, out


def _axis_extrema(p0, p1, p2, p3):
    a = -p0 + 3 * p1 - 3 * p2 + p3
    b = 2 * (p0 - 2 * p1 + p2)
    c = p1 - p0
    ts = []
    if abs(a) < 1e-12:
        if abs(b) > 1e-12:
            ts.append(-c / b)
    else:
        disc = b * b - 4 * a * c
        if disc >= 0:
            s = math.sqrt(disc)
            ts += [(-b + s) / (2 * a), (-b - s) / (2 * a)]
    return [t for t in ts if 0 < t < 1]


def _bez_bounds(p):
    """(xmin, ymin, xmax, ymax) of a cubic, from its end points and the extrema of both axes."""
    xs, ys = [p[0][0], p[3][0]], [p[0][1], p[3][1]]
    for t in _axis_extrema(p[0][0], p[1][0], p[2][0], p[3][0]):
        xs.append(_bez_pt(p, t)[0])
    for t in _axis_extrema(p[0][1], p[1][1], p[2][1], p[3][1]):
        ys.append(_bez_pt(p, t)[1])
    return min(xs), min(ys), max(xs), max(ys)


def _is_finite(*vals):
    return all(v == v and abs(v) != math.inf for v in vals)


def _xy(args):
    """(x, y, rest) from a leading point or a leading number pair."""
    a = args[0]
    if isinstance(a, (QPoint, QPointF)):
        return float(a.x()), float(a.y()), args[1:]
    return float(a), float(args[1]), args[2:]


def _rect_of(args):
    """(QRectF, rest) from a leading rectangle or four numbers."""
    a = args[0]
    if isinstance(a, (QRect, QRectF)):
        return QRectF(a), args[1:]
    return QRectF(float(a), float(args[1]), float(args[2]), float(args[3])), args[4:]


class _Element:
    """One element of a path: its type and its point."""

    def __init__(self, kind, x, y):
        self.type = QPainterPath.ElementType(kind)
        self.x = x
        self.y = y

    def isMoveTo(self):
        return int(self.type) == _MOVE

    def isLineTo(self):
        return int(self.type) == _LINE

    def isCurveTo(self):
        return int(self.type) == _CURVE

    def __eq__(self, o):
        return isinstance(o, _Element) and int(self.type) == int(o.type) and self.x == o.x and self.y == o.y

    def __ne__(self, o):
        return not self.__eq__(o)

    __hash__ = None

    def __repr__(self):
        return f"QPainterPath.Element(({self.x}, {self.y}) type={self.type!r})"


_Element.__name__ = "Element"


def _flatten(elements, steps=None):
    """[(points, closed)] for each subpath; cubics become polylines."""
    subs = []
    cur = None
    start = None
    i = 0
    n = len(elements)
    while i < n:
        kind, x, y = elements[i]
        if kind == _MOVE:
            if cur is not None and len(cur) > 0:
                subs.append(cur)
            cur = [(x, y)]
            start = (x, y)
        elif kind == _LINE:
            if cur is None:
                cur = [(0.0, 0.0)]
                start = cur[0]
            cur.append((x, y))
        elif kind == _CURVE:
            if cur is None:
                cur = [(0.0, 0.0)]
                start = cur[0]
            p0 = cur[-1]
            c2, e = elements[i + 1], elements[i + 2]
            ctrl = [p0, (x, y), (c2[1], c2[2]), (e[1], e[2])]
            length = sum(math.hypot(ctrl[k + 1][0] - ctrl[k][0], ctrl[k + 1][1] - ctrl[k][1]) for k in range(3))
            m = steps or max(32, min(200, int(length / 0.5) + 1))
            marks = {s / m for s in range(1, m + 1)}
            for axis in (0, 1):
                for e in _axis_extrema(*(q[axis] for q in ctrl)):
                    if 1e-6 < e < 1 - 1e-6 and all(abs(e - k) > 1e-6 for k in marks):
                        marks.add(e)
            for s in sorted(marks):
                cur.append(_bez_pt(ctrl, s))
            i += 2
        i += 1
    if cur is not None and len(cur) > 0:
        subs.append(cur)
    return [(pts, len(pts) > 2 and abs(pts[0][0] - pts[-1][0]) < 1e-12 and abs(pts[0][1] - pts[-1][1]) < 1e-12)
            for pts in subs]


def _area(pts):
    return 0.5 * sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1]
                     for i in range(len(pts)))


class QPainterPath(QtBase):
    class Element(_Element):
        pass

    def __init__(self, arg=None):
        self._e = []
        self._require_move = False
        self._cstart = 0
        self._fill = 0
        if isinstance(arg, QPainterPath):
            self._e = [list(e) for e in arg._e]
            self._require_move, self._cstart, self._fill = arg._require_move, arg._cstart, arg._fill
        elif arg is not None:
            self.moveTo(arg)

    def __copy__(self):
        return QPainterPath(self)

    __deepcopy__ = lambda self, memo: QPainterPath(self)

    # --- state
    def _ensure(self):
        if not self._e:
            self._e.append([_MOVE, 0.0, 0.0])

    def isEmpty(self):
        return not self._e or (len(self._e) == 1 and self._e[0][0] == _MOVE)

    def elementCount(self):
        return len(self._e)

    def elementAt(self, i):
        e = self._e[i]
        return _Element(e[0], e[1], e[2])

    def setElementPositionAt(self, i, x, y):
        if 0 <= i < len(self._e):
            self._e[i][1], self._e[i][2] = float(x), float(y)

    def currentPosition(self):
        return QPointF(self._e[-1][1], self._e[-1][2]) if self._e else QPointF()

    def fillRule(self):
        return Qt.FillRule(self._fill)

    def setFillRule(self, rule):
        self._ensure()
        self._fill = int(rule)

    def clear(self):
        self._e = []
        self._require_move = False
        self._cstart = 0

    def reserve(self, n):
        pass

    def capacity(self):
        return max(len(self._e), 16)

    def isClosed(self):
        return len(self._e) > 1 and self._e[0][1:] == self._e[-1][1:]

    def _maybe_move(self):
        if self._require_move:
            last = list(self._e[-1])
            last[0] = _MOVE
            self._e.append(last)
            self._require_move = False

    # --- building
    def moveTo(self, *args):
        x, y, _ = _xy(args)
        if not _is_finite(x, y):
            return
        self._ensure()
        self._require_move = False
        if self._e[-1][0] == _MOVE:
            self._e[-1][1], self._e[-1][2] = x, y
        else:
            self._e.append([_MOVE, x, y])
        self._cstart = len(self._e) - 1

    def lineTo(self, *args):
        x, y, _ = _xy(args)
        if not _is_finite(x, y):
            return
        self._ensure()
        self._maybe_move()
        if _fuzzy_eq(x, self._e[-1][1]) and _fuzzy_eq(y, self._e[-1][2]):
            return
        self._e.append([_LINE, x, y])

    def cubicTo(self, *args):
        if len(args) == 3:
            (x1, y1, _), (x2, y2, _), (x3, y3, _) = _xy((args[0],)), _xy((args[1],)), _xy((args[2],))
        else:
            x1, y1, x2, y2, x3, y3 = (float(v) for v in args)
        if not _is_finite(x1, y1, x2, y2, x3, y3):
            return
        self._ensure()
        self._maybe_move()
        self._e += [[_CURVE, x1, y1], [_CURVE_DATA, x2, y2], [_CURVE_DATA, x3, y3]]

    def quadTo(self, *args):
        if len(args) == 2:
            (cx, cy, _), (ex, ey, _) = _xy((args[0],)), _xy((args[1],))
        else:
            cx, cy, ex, ey = (float(v) for v in args)
        if not _is_finite(cx, cy, ex, ey):
            return
        self._ensure()
        px, py = self._e[-1][1], self._e[-1][2]
        self.cubicTo((px + 2 * cx) / 3, (py + 2 * cy) / 3, (ex + 2 * cx) / 3, (ey + 2 * cy) / 3, ex, ey)

    def closeSubpath(self):
        if self.isEmpty():
            return
        self._require_move = True
        first, last = self._e[self._cstart], self._e[-1]
        if first[1] != last[1] or first[2] != last[2]:
            if _fuzzy_eq(first[1], last[1]) and _fuzzy_eq(first[2], last[2]):
                last[1], last[2] = first[1], first[2]
            else:
                self._e.append([_LINE, first[1], first[2]])

    def arcTo(self, *args):
        r, rest = _rect_of(args)
        start, sweep = float(rest[0]), float(rest[1])
        if r.isNull():
            return
        sp, curves = _curves_for_arc(r, start, sweep)
        self.lineTo(sp[0], sp[1])
        for i in range(0, len(curves), 3):
            self.cubicTo(curves[i][0], curves[i][1], curves[i + 1][0], curves[i + 1][1], curves[i + 2][0], curves[i + 2][1])

    def arcMoveTo(self, *args):
        r, rest = _rect_of(args)
        if r.isNull():
            return
        pt = _ellipse_coords(r, float(rest[0]), 0.0)[0]
        self.moveTo(pt[0], pt[1])

    def addRect(self, *args):
        r, _ = _rect_of(args)
        if not _is_finite(r.x(), r.y(), r.width(), r.height()) or r.isNull():
            return
        self._ensure()
        self.moveTo(r.x(), r.y())
        self._e += [[_LINE, r.x() + r.width(), r.y()], [_LINE, r.x() + r.width(), r.y() + r.height()],
                    [_LINE, r.x(), r.y() + r.height()], [_LINE, r.x(), r.y()]]
        self._require_move = True

    def addEllipse(self, *args):
        if len(args) == 3 and isinstance(args[0], (QPoint, QPointF)):
            c = args[0]
            r = QRectF(c.x() - args[1], c.y() - args[2], 2 * args[1], 2 * args[2])
        elif len(args) == 4 and not isinstance(args[0], (QPoint, QPointF)):
            r = QRectF(*(float(v) for v in args))
        else:
            r = QRectF(args[0])
        if not _is_finite(r.x(), r.y(), r.width(), r.height()) or r.isNull():
            return
        self._ensure()
        start, curves = _curves_for_arc(r, 0.0, -360.0)
        self.moveTo(start[0], start[1])
        for i in range(0, 12, 3):
            self.cubicTo(curves[i][0], curves[i][1], curves[i + 1][0], curves[i + 1][1], curves[i + 2][0], curves[i + 2][1])
        self._require_move = True

    def addRoundedRect(self, *args):
        r, rest = _rect_of(args)
        r = r.normalized()
        rx, ry = float(rest[0]), float(rest[1])
        mode = int(rest[2]) if len(rest) > 2 else 0
        if r.isNull():
            return
        if mode == 0:
            w, h = r.width() / 2, r.height() / 2
            rx = 0 if w == 0 else 100 * min(rx, w) / w
            ry = 0 if h == 0 else 100 * min(ry, h) / h
        else:
            rx, ry = min(rx, 100), min(ry, 100)
        if rx <= 0 or ry <= 0:
            self.addRect(r)
            return
        x, y, w, h = r.x(), r.y(), r.width(), r.height()
        rxx2, ryy2 = w * rx / 100, h * ry / 100
        self._ensure()
        self.arcMoveTo(x, y, rxx2, ryy2, 180)
        self.arcTo(x, y, rxx2, ryy2, 180, -90)
        self.arcTo(x + w - rxx2, y, rxx2, ryy2, 90, -90)
        self.arcTo(x + w - rxx2, y + h - ryy2, rxx2, ryy2, 0, -90)
        self.arcTo(x, y + h - ryy2, rxx2, ryy2, 270, -90)
        self.closeSubpath()
        self._require_move = True

    def addPolygon(self, poly):
        pts = list(poly)
        if not pts:
            return
        self._ensure()
        self.moveTo(pts[0].x(), pts[0].y())
        for p in pts[1:]:
            self._e.append([_LINE, float(p.x()), float(p.y())])

    def addRegion(self, region):
        for r in region.rects():
            self.addRect(QRectF(r))

    def addPath(self, other):
        if other.isEmpty():
            return
        self._ensure()
        if self._e[-1][0] == _MOVE:
            self._e.pop()
        cstart = len(self._e) + other._cstart
        first = len(self._e)
        self._e += [list(e) for e in other._e]
        if first != 0:
            self._e[first][0] = _MOVE
        self._cstart = cstart
        self._require_move = other._require_move

    def connectPath(self, other):
        if other.isEmpty():
            return
        self._ensure()
        first = True
        for e in other._e:
            if first:
                first = False
                self._maybe_move()
                self._e.append([_LINE, e[1], e[2]])
            else:
                self._e.append(list(e))
        self._require_move = other._require_move

    def addText(self, *args):
        raise NotImplementedError("QPainterPath.addText needs glyph outlines; the browser build draws text with drawText")

    # --- geometry
    def translate(self, *args):
        dx, dy, _ = _xy(args)
        for e in self._e:
            e[1] += dx
            e[2] += dy

    def translated(self, *args):
        out = QPainterPath(self)
        out.translate(*args)
        return out

    def _transformed(self, t):
        out = QPainterPath(self)
        for e in out._e:
            p = t.map(QPointF(e[1], e[2]))
            e[1], e[2] = p.x(), p.y()
        return out

    def toReversed(self):
        out = QPainterPath()
        out._fill = self._fill
        n = len(self._e)
        if n == 0:
            return out
        e = self._e
        i = n - 1
        out.moveTo(e[i][1], e[i][2])
        while i > 0:
            kind = e[i][0]
            if kind == _LINE:
                out.lineTo(e[i - 1][1], e[i - 1][2])
                i -= 1
            elif kind == _MOVE:
                out.moveTo(e[i - 1][1], e[i - 1][2])
                i -= 1
            else:
                out.cubicTo(e[i - 1][1], e[i - 1][2], e[i - 2][1], e[i - 2][2], e[i - 3][1], e[i - 3][2])
                i -= 3
        return out
    def _extent(self, exact):
        if not self._e:
            return QRectF()
        xs, ys = [], []
        i = 0
        n = len(self._e)
        while i < n:
            kind, x, y = self._e[i]
            if kind == _CURVE and i + 2 < n:
                p0 = (self._e[i - 1][1], self._e[i - 1][2]) if i > 0 else (0.0, 0.0)
                c = [p0, (x, y), (self._e[i + 1][1], self._e[i + 1][2]), (self._e[i + 2][1], self._e[i + 2][2])]
                if exact:
                    x0, y0, x1, y1 = _bez_bounds(c)
                    xs += [x0, x1]
                    ys += [y0, y1]
                else:
                    xs += [q[0] for q in c]
                    ys += [q[1] for q in c]
                i += 3
                continue
            if kind == _MOVE and i > 0 and _fuzzy_eq(x, self._e[i - 1][1]) and _fuzzy_eq(y, self._e[i - 1][2]):
                i += 1
                continue
            xs.append(x)
            ys.append(y)
            i += 1
        return QRectF(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))

    def boundingRect(self):
        return self._extent(True)

    def controlPointRect(self):
        return self._extent(False)

    def _winding(self, px, py):
        w = 0
        last = last_start = (0.0, 0.0)
        i = 0
        n = len(self._e)
        while i < n:
            kind, x, y = self._e[i]
            if kind == _MOVE:
                if i > 0:
                    w = _crossing(last[0], last[1], last_start[0], last_start[1], px, py, w)
                last_start = last = (x, y)
            elif kind == _LINE:
                w = _crossing(last[0], last[1], x, y, px, py, w)
                last = (x, y)
            elif kind == _CURVE and i + 2 < n:
                c = [last, (x, y), (self._e[i + 1][1], self._e[i + 1][2]), (self._e[i + 2][1], self._e[i + 2][2])]
                w = _curve_winding(c, px, py, w)
                last = c[3]
                i += 2
            i += 1
        if last != last_start:
            w = _crossing(last[0], last[1], last_start[0], last_start[1], px, py, w)
        return w

    def contains(self, arg):
        if isinstance(arg, (QPoint, QPointF)):
            if self.isEmpty() or not self.controlPointRect().contains(QPointF(arg)):
                return False
            w = self._winding(float(arg.x()), float(arg.y()))
            return w != 0 if self._fill == _WINDING_FILL else (w % 2) != 0
        if isinstance(arg, (QRect, QRectF)):
            r = QRectF(arg)
            corners = [QPointF(r.left(), r.top()), QPointF(r.right(), r.top()), QPointF(r.right(), r.bottom()),
                       QPointF(r.left(), r.bottom())]
            return all(self.contains(c) for c in corners) and not self._edges_cross_rect(r)
        if isinstance(arg, QPainterPath):
            return all(self.contains(QPointF(p[0], p[1])) for pts, _ in _flatten(arg._e) for p in pts)
        raise TypeError("contains takes a point, a rectangle or a path")

    def _edges_cross_rect(self, r):
        for pts, _ in _flatten(self._e):
            for a, b in zip(pts, pts[1:]):
                if _seg_in_rect_interior(a, b, r):
                    return True
        return False

    def intersects(self, arg):
        if isinstance(arg, (QRect, QRectF)):
            r = QRectF(arg)
            if self.isEmpty() or not r.intersects(self.controlPointRect()):
                return False
            if self.contains(r.center()):
                return True
            for pts, _ in _flatten(self._e):
                if any(r.contains(QPointF(p[0], p[1])) for p in pts):
                    return True
                for a, b in zip(pts, pts[1:]):
                    if _seg_hits_rect(a, b, r):
                        return True
            return False
        if isinstance(arg, QPainterPath):
            if self.isEmpty() or arg.isEmpty() or not self.controlPointRect().intersects(arg.controlPointRect()):
                return False
            return (any(self.contains(QPointF(p[0], p[1])) for pts, _ in _flatten(arg._e) for p in pts)
                    or any(arg.contains(QPointF(p[0], p[1])) for pts, _ in _flatten(self._e) for p in pts))
        raise TypeError("intersects takes a rectangle or a path")

    # --- boolean operations
    def _as_rect(self):
        if len(self._e) == 5 and self._e[0][0] == _MOVE and all(e[0] == _LINE for e in self._e[1:]):
            x0, y0 = self._e[0][1:]
            if self._e[4][1:] == [x0, y0] and self._e[1][2] == y0 and self._e[3][1] == x0 and self._e[2][1] == self._e[1][1] \
                    and self._e[2][2] == self._e[3][2]:
                return QRectF(min(x0, self._e[2][1]), min(y0, self._e[2][2]), abs(self._e[2][1] - x0), abs(self._e[2][2] - y0))
        return None

    def _polys(self):
        return [pts[:-1] if closed else pts for pts, closed in _flatten(self._e) if len(pts) > 2]

    def united(self, other):
        """Both outlines in one path with a common orientation, filled with the winding rule. For fills and
        clips it covers the union; it is not a boundary-merged path."""
        out = QPainterPath()
        out._fill = _WINDING_FILL
        for src in (self, other):
            for pts, closed in _flatten(src._e):
                if len(pts) < 3:
                    continue
                ring = pts[:-1] if closed else pts
                if _area(ring) < 0:
                    ring = ring[::-1]
                out.moveTo(*ring[0])
                for p in ring[1:]:
                    out.lineTo(*p)
                out.closeSubpath()
        return out

    def _clip_to_rect(self, r):
        out = QPainterPath()
        out._fill = self._fill
        for ring in self._polys():
            clipped = _clip_poly_rect(ring, r)
            if len(clipped) >= 3:
                out.moveTo(*clipped[0])
                for p in clipped[1:]:
                    out.lineTo(*p)
                out.closeSubpath()
        return out

    def intersected(self, other):
        r = other._as_rect()
        if r is not None:
            return self._clip_to_rect(r)
        r = self._as_rect()
        if r is not None:
            return other._clip_to_rect(r)
        raise NotImplementedError("QPainterPath.intersected supports a rectangle on one side only")

    def subtracted(self, other):
        r = other._as_rect()
        if r is None:
            raise NotImplementedError("QPainterPath.subtracted supports a rectangle as the subtrahend only")
        out = QPainterPath()
        out._fill = self._fill
        for ring in self._polys():
            parts = []
            for side in range(4):
                parts += _clip_poly_halfplane(ring, r, side)
            for poly in parts:
                if len(poly) >= 3:
                    out.moveTo(*poly[0])
                    for p in poly[1:]:
                        out.lineTo(*p)
                    out.closeSubpath()
        return out

    def simplified(self):
        out = QPainterPath(self)
        out._fill = _WINDING_FILL
        return out

    def __or__(self, o):
        return self.united(o)

    def __and__(self, o):
        return self.intersected(o)

    def __sub__(self, o):
        return self.subtracted(o)

    # --- polygons and arc length
    def toSubpathPolygons(self, matrix=None):
        out = []
        for pts, _ in _flatten(self._e):
            if matrix is None:
                out.append(QPolygonF([QPointF(*p) for p in pts]))
            else:
                out.append(QPolygonF([matrix.map(QPointF(*p)) for p in pts]))
        return out
    def toFillPolygons(self, matrix=None):
        out = []
        for poly in self.toSubpathPolygons(matrix):
            if len(poly) and poly[0] != poly[-1]:
                poly.append(QPointF(poly[0]))
            out.append(poly)
        return out

    def toFillPolygon(self, matrix=None):
        out = QPolygonF()
        for poly in self.toFillPolygons(matrix):
            out += list(poly)
        return out

    def _lengths(self):
        """[(a, b, start length, segment length)] over the flattened outline."""
        segs, total = [], 0.0
        for pts, _ in _flatten(self._e, 64):
            for a, b in zip(pts, pts[1:]):
                d = math.hypot(b[0] - a[0], b[1] - a[1])
                segs.append((a, b, total, d))
                total += d
        return segs, total

    def length(self):
        return self._lengths()[1]

    def _at_length(self, length):
        segs, total = self._lengths()
        if not segs:
            return None
        length = max(0.0, min(total, length))
        for a, b, s, d in segs:
            if length <= s + d or (a, b, s, d) == segs[-1]:
                t = 0.0 if d == 0 else (length - s) / d
                return a, b, t
        return None

    def pointAtPercent(self, t):
        hit = self._at_length(self.length() * max(0.0, min(1.0, t)))
        if hit is None:
            return QPointF()
        a, b, u = hit
        return QPointF(a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u)

    def angleAtPercent(self, t):
        hit = self._at_length(self.length() * max(0.0, min(1.0, t)))
        if hit is None:
            return 0.0
        a, b, _ = hit
        ang = math.degrees(math.atan2(-(b[1] - a[1]), b[0] - a[0]))
        return ang % 360.0

    def slopeAtPercent(self, t):
        hit = self._at_length(self.length() * max(0.0, min(1.0, t)))
        if hit is None:
            return 0.0
        a, b, _ = hit
        dx = b[0] - a[0]
        return math.inf if dx == 0 else (b[1] - a[1]) / dx

    def percentAtLength(self, length):
        total = self.length()
        return 0.0 if total == 0 else max(0.0, min(1.0, length / total))

    # --- comparison
    def __eq__(self, o):
        return isinstance(o, QPainterPath) and self._fill == o._fill and self._e == o._e

    def __ne__(self, o):
        return not self.__eq__(o)

    __hash__ = None

    def __iadd__(self, o):
        self.addPath(o)
        return self

    def __add__(self, o):
        out = QPainterPath(self)
        out.addPath(o)
        return out

    # --- the display-list form
    def _flat(self, matrix=None):
        """The path as a flat command list of the display list; a subpath that returns to its start is closed."""
        def pt(x, y):
            if matrix is None:
                return x, y
            q = matrix.map(QPointF(x, y))
            return q.x(), q.y()

        e = self._e
        n = len(e)
        out = []
        start = None
        last = 0
        i = 0
        while i < n:
            kind, x, y = e[i]
            if kind == _MOVE:
                if start is not None and last > start and e[last][1:] == e[start][1:]:
                    out.append(3)
                start = i
                p = pt(x, y)
                out += [0, _num(p[0]), _num(p[1])]
                last = i
            elif kind == _LINE:
                p = pt(x, y)
                out += [1, _num(p[0]), _num(p[1])]
                last = i
            elif kind == _CURVE and i + 2 < n:
                a, b, c = pt(x, y), pt(e[i + 1][1], e[i + 1][2]), pt(e[i + 2][1], e[i + 2][2])
                out += [2, _num(a[0]), _num(a[1]), _num(b[0]), _num(b[1]), _num(c[0]), _num(c[1])]
                i += 2
                last = i
            i += 1
        if start is not None and last > start and e[last][1:] == e[start][1:]:
            out.append(3)
        return out

def _curve_winding(c, px, py, w):
    """The winding contribution of a cubic, by subdividing until it is flat enough to count as a line."""
    x0, y0, x1, y1 = _bez_bounds(c)
    if py < y0 or py > y1:
        return w
    if x0 > px:
        return w
    if x1 - x0 < 0.01 and y1 - y0 < 0.01 or (x1 - x0 < 1e-3) or (y1 - y0 < 1e-3):
        return _crossing(c[0][0], c[0][1], c[3][0], c[3][1], px, py, w)
    a = _bez_on_interval(c, 0, 0.5)
    b = _bez_on_interval(c, 0.5, 1)
    w = _curve_winding(a, px, py, w)
    return _curve_winding(b, px, py, w)


def _seg_hits_rect(a, b, r):
    """Whether the segment a-b touches the rectangle `r`."""
    x0, y0, x1, y1 = r.left(), r.top(), r.right(), r.bottom()
    t0, t1 = 0.0, 1.0
    dx, dy = b[0] - a[0], b[1] - a[1]
    for p, q in ((-dx, a[0] - x0), (dx, x1 - a[0]), (-dy, a[1] - y0), (dy, y1 - a[1])):
        if p == 0:
            if q < 0:
                return False
        else:
            t = q / p
            if p < 0:
                t0 = max(t0, t)
            else:
                t1 = min(t1, t)
            if t0 > t1:
                return False
    return True


def _seg_in_rect_interior(a, b, r):
    x0, y0, x1, y1 = r.left(), r.top(), r.right(), r.bottom()
    m = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    return x0 < m[0] < x1 and y0 < m[1] < y1


def _clip_poly_halfplane(ring, r, side):
    """The part of the polygon outside `r` on one side, taking the sides in turn so the parts do not overlap."""
    x0, y0, x1, y1 = r.left(), r.top(), r.right(), r.bottom()
    poly = ring
    for s in range(side):
        poly = _clip_keep(poly, s, x0, y0, x1, y1, True)
        if len(poly) < 3:
            return []
    part = _clip_keep(poly, side, x0, y0, x1, y1, False)
    return [part] if len(part) >= 3 else []


def _clip_keep(poly, side, x0, y0, x1, y1, inside):
    """Sutherland-Hodgman against one side line of the rectangle; keeps the inner or the outer side."""
    def value(p):
        return (p[0] - x0, x1 - p[0], p[1] - y0, y1 - p[1])[side]

    def sign(v):
        return v >= 0 if inside else v <= 0

    out = []
    n = len(poly)
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        va, vb = value(a), value(b)
        if sign(va):
            out.append(a)
        if (va > 0 and vb < 0) or (va < 0 and vb > 0):
            t = va / (va - vb)
            out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
    return out


def _clip_poly_rect(ring, r):
    poly = ring
    for side in range(4):
        poly = _clip_keep(poly, side, r.left(), r.top(), r.right(), r.bottom(), True)
        if len(poly) < 3:
            return []
    return poly


# ----------------------------------------------------------------------------------------------- stroker

class QPainterPathStroker(QtBase):
    def __init__(self, pen=None):
        self._width = 1.0
        self._cap = _SQUARE_CAP
        self._join = _BEVEL_JOIN
        self._miter = 2.0
        self._style = _SOLID_LINE
        self._dash = []
        self._offset = 0.0
        self._curve_threshold = 0.25
        if isinstance(pen, QPen):
            self._width, self._cap, self._join = pen._width, pen._cap, pen._join
            self._miter, self._style, self._dash = pen._miter, pen._style, pen.dashPattern()
            self._offset = pen._offset

    def setWidth(self, w):
        self._width = float(w)

    def width(self):
        return self._width

    def setCapStyle(self, c):
        self._cap = int(c)

    def capStyle(self):
        return _member(Qt, "PenCapStyle", self._cap)

    def setJoinStyle(self, j):
        self._join = int(j)

    def joinStyle(self):
        return _member(Qt, "PenJoinStyle", self._join)

    def setMiterLimit(self, m):
        self._miter = float(m)

    def miterLimit(self):
        return self._miter

    def setCurveThreshold(self, t):
        self._curve_threshold = float(t)

    def curveThreshold(self):
        return self._curve_threshold

    def setDashPattern(self, p):
        if isinstance(p, (list, tuple)):
            self._dash = [float(v) for v in p]
            self._style = _CUSTOM_DASH_LINE
        else:
            self._style = int(p)
            self._dash = list(_DASH_PATTERNS.get(self._style, []))

    def dashPattern(self):
        return list(self._dash)

    def setDashOffset(self, o):
        self._offset = float(o)

    def dashOffset(self):
        return self._offset

    def _dashed(self, pts, closed):
        """The pieces of a polyline cut by the dash pattern (in units of the width)."""
        pattern = [d * self._width for d in self._dash]
        if not pattern or sum(pattern) <= 0 or self._style == _SOLID_LINE:
            return [(pts, closed)]
        if closed:
            pts = list(pts)
        pieces, cur = [], []
        idx, remain, on = 0, pattern[0], True
        off = self._offset * self._width % sum(pattern) if len(pattern) % 2 == 0 else 0.0
        while off > 0:
            if off >= remain:
                off -= remain
                idx = (idx + 1) % len(pattern)
                remain = pattern[idx]
                on = not on
            else:
                remain -= off
                off = 0
        if on:
            cur = [pts[0]]
        for a, b in zip(pts, pts[1:]):
            d = math.hypot(b[0] - a[0], b[1] - a[1])
            pos = 0.0
            while d - pos > remain:
                pos += remain
                t = pos / d
                p = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
                if on:
                    cur.append(p)
                    pieces.append((cur, False))
                    cur = []
                else:
                    cur = [p]
                on = not on
                idx = (idx + 1) % len(pattern)
                remain = pattern[idx]
            remain -= d - pos
            if on:
                cur.append(b)
        if on and len(cur) > 1:
            pieces.append((cur, False))
        return pieces

    def createStroke(self, path):
        """A path that covers the stroke: one oriented piece per segment, join and cap, filled with the winding rule."""
        out = QPainterPath()
        out._fill = _WINDING_FILL
        hw = self._width / 2.0
        for pts, closed in _flatten(path._e):
            clean = [pts[0]]
            for p in pts[1:]:
                if abs(p[0] - clean[-1][0]) > 1e-9 or abs(p[1] - clean[-1][1]) > 1e-9:
                    clean.append(p)
            near = abs(clean[0][0] - clean[-1][0]) < 1e-9 and abs(clean[0][1] - clean[-1][1]) < 1e-9
            is_closed = closed or (len(clean) > 2 and near)
            if len(clean) == 1:
                continue
            if is_closed and near:
                clean = clean[:-1]
            for seg, seg_closed in self._dashed(clean, is_closed):
                self._stroke_polyline(out, seg, seg_closed, hw)
        if not out._e and path._e:
            out.moveTo(path._e[0][1], path._e[0][2])
        return out

    def _stroke_polyline(self, out, pts, closed, hw):
        n = len(pts)
        segs = list(zip(pts, pts[1:])) + ([(pts[-1], pts[0])] if closed and n > 2 else [])
        for a, b in segs:
            dx, dy = b[0] - a[0], b[1] - a[1]
            d = math.hypot(dx, dy)
            if d < 1e-9:
                continue
            nx, ny = -dy / d * hw, dx / d * hw
            _add_ring(out, [(a[0] + nx, a[1] + ny), (b[0] + nx, b[1] + ny), (b[0] - nx, b[1] - ny), (a[0] - nx, a[1] - ny)])
        joins = range(n) if closed and n > 2 else range(1, n - 1)
        for i in joins:
            prev, cur, nxt = pts[i - 1], pts[i], pts[(i + 1) % n]
            self._join_at(out, prev, cur, nxt, hw)
        if not closed or n <= 2:
            if self._cap != _FLAT_CAP:
                self._cap_point(out, pts[0], pts[1], hw)
                self._cap_point(out, pts[-1], pts[-2], hw)

    def _cap_point(self, out, p, toward, hw):
        if self._cap == _ROUND_CAP:
            _add_circle(out, p, hw)
            return
        if toward is None:
            _add_ring(out, [(p[0] - hw, p[1] - hw), (p[0] + hw, p[1] - hw), (p[0] + hw, p[1] + hw), (p[0] - hw, p[1] + hw)])
            return
        dx, dy = p[0] - toward[0], p[1] - toward[1]
        d = math.hypot(dx, dy)
        if d == 0:
            return
        ux, uy = dx / d * hw, dy / d * hw
        nx, ny = -uy, ux
        _add_ring(out, [(p[0] + nx, p[1] + ny), (p[0] + nx + ux, p[1] + ny + uy), (p[0] - nx + ux, p[1] - ny + uy),
                        (p[0] - nx, p[1] - ny)])

    def _join_at(self, out, a, p, b, hw):
        d1x, d1y = p[0] - a[0], p[1] - a[1]
        d2x, d2y = b[0] - p[0], b[1] - p[1]
        l1, l2 = math.hypot(d1x, d1y), math.hypot(d2x, d2y)
        if l1 < 1e-9 or l2 < 1e-9:
            return
        d1x, d1y, d2x, d2y = d1x / l1, d1y / l1, d2x / l2, d2y / l2
        cross = d1x * d2y - d1y * d2x
        dot = d1x * d2x + d1y * d2y
        if abs(cross) < 1e-12 and dot > 0:
            return
        # a gentle bend comes from a flattened curve, where the exact outline is smooth; a miter follows it best
        smooth = dot > 0.95
        if self._join == _ROUND_JOIN and not smooth:
            _add_circle(out, p, hw)
            return
        s = 1.0 if cross > 0 else -1.0
        # the outer side is the side away from the turn
        o1 = (p[0] - s * (-d1y) * hw, p[1] - s * d1x * hw)
        o2 = (p[0] - s * (-d2y) * hw, p[1] - s * d2x * hw)
        if smooth or self._join in (_MITER_JOIN, _SVG_MITER_JOIN):
            cos_half = math.sqrt(max(0.0, (1 + dot) / 2))  # cos of half the turning angle
            if cos_half > 1e-9:
                miter_len = 1.0 / cos_half
                if smooth or miter_len <= self._miter:
                    mx, my = (o1[0] + o2[0]) / 2 - p[0], (o1[1] + o2[1]) / 2 - p[1]
                    ml = math.hypot(mx, my)
                    if ml > 0:
                        k = hw / cos_half / ml
                        tip = (p[0] + mx * k, p[1] + my * k)
                        _add_ring(out, [p, o1, tip, o2])
                        return
        _add_ring(out, [p, o1, o2])


def _add_ring(path, pts):
    if abs(_area(pts)) < 1e-18:
        return
    if _area(pts) < 0:
        pts = pts[::-1]
    path.moveTo(*pts[0])
    for p in pts[1:]:
        path.lineTo(*p)
    path.closeSubpath()


def _add_circle(path, c, r):
    if r <= 0:
        return
    ring = QPainterPath()
    start, curves = _curves_for_arc(QRectF(c[0] - r, c[1] - r, 2 * r, 2 * r), 0.0, 360.0)
    ring.moveTo(*start)
    for i in range(0, 12, 3):
        ring.cubicTo(*curves[i], *curves[i + 1], *curves[i + 2])
    ring.closeSubpath()
    if _area(_flatten(ring._e)[0][0]) < 0:
        ring = ring.toReversed()
    path.addPath(ring)

# --------------------------------------------------------------------------------------------- paint devices

_RESET_MSG = "{} is not available in the browser build: pixels exist only on the page canvas"

# Drawings saved with QPixmap.save, by absolute path: (file stamp, width, height, display list).
_saved = {}
# Image files that were loaded, by path: (file stamp, version).
_file_versions = {}
# image_loaded(key): the page gets the file as it is now. What is written to the file later is another image.
image_loaded = None
FILE_VERSION_MARK = "\x00"


def _file_stamp(path):
    try:
        info = os.stat(path)
    except OSError:
        return None
    return info.st_mtime_ns, info.st_size


def _file_key(path):
    """The name the page knows an image file by. The page keeps an image under its name for good, so a file
    that was written again since it was last loaded gets a new name: the path and a version after a mark
    that no path contains."""
    stamp = _file_stamp(path)
    known = _file_versions.get(path)
    if known is None:
        _file_versions[path] = (stamp, 0)
        return path
    version = known[1]
    if known[0] != stamp:
        version += 1
        _file_versions[path] = (stamp, version)
    return f"{path}{FILE_VERSION_MARK}{version}" if version else path
# save_hook(device, path, args) -> True when the host wrote the image itself.
save_hook = None
# A valid 1 x 1 transparent PNG.
_PLACEHOLDER_PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360000002000001e221bc330000000049454e44ae426082")


class _Device(QtBase):
    """A surface that a QPainter records into: its display list starts with the fill of the whole surface."""

    def __init__(self):
        self._w = 0
        self._h = 0
        self._ops = []
        self._url = ""
        self._dpr = 1.0
        self._format = 0
        self._dpm = 3780

    def _paint_ops(self):
        return self._ops

    def width(self):
        return self._w

    def height(self):
        return self._h

    def size(self):
        return QSize(self._w, self._h)

    def rect(self):
        return QRect(0, 0, self._w, self._h)

    def isNull(self):
        return self._w <= 0 and self._h <= 0 and not self._url

    def depth(self):
        return 32

    def devicePixelRatio(self):
        return self._dpr

    def devicePixelRatioF(self):
        return self._dpr

    def setDevicePixelRatio(self, r):
        self._dpr = float(r)

    def paintEngine(self):
        return None

    def _init_surface(self, w, h, fill="rgba(0,0,0,0)"):
        self._w, self._h = max(0, int(w)), max(0, int(h))
        self._ops = [["fill", fill]]

    def _init_args(self, args):
        """Read (w, h), (QSize,) or (path,) from the constructor arguments; returns the rest."""
        if not args:
            return ()
        a = args[0]
        if isinstance(a, (QSize, QSizeF)):
            self._init_surface(a.width(), a.height())
            return args[1:]
        if isinstance(a, str):
            self.load(a)
            return args[1:]
        if isinstance(a, _Device):
            self._copy_from(a)
            return ()
        if isinstance(a, (int, float)) and len(args) >= 2 and isinstance(args[1], (int, float)):
            self._init_surface(a, args[1])
            return args[2:]
        return args

    def _copy_from(self, o):
        self._w, self._h, self._url, self._dpr, self._format = o._w, o._h, o._url, o._dpr, o._format
        self._dpm = o._dpm
        self._ops = [list(op) for op in o._ops]

    def fill(self, color=None):
        if color is None:
            color = Qt.white if isinstance(self, QPixmap) else Qt.transparent
        css = _fill_css(color)
        self._ops = [["fill", css]]
        self._url = ""

    def isDetached(self):
        return True

    def detach(self):
        pass

    def cacheKey(self):
        return id(self)

    def _nested(self, sx, sy, sw, sh, dx, dy, dw, dh, layer):
        return ["N", self._ops, self._w, self._h, sx, sy, sw, sh, dx, dy, dw, dh, layer]

    def _image_op(self, sx, sy, sw, sh, dx, dy, dw, dh, layer):
        if self._url and len(self._ops) == 1:
            return ["I", self._url, sx, sy, sw, sh, dx, dy, dw, dh]
        return self._nested(sx, sy, sw, sh, dx, dy, dw, dh, layer)

    def save(self, path, *args, **kwargs):
        """Keep the drawing under the file name. There are no pixels to encode here, so the file itself is a
        placeholder; loading the same path again gives the drawing back, and `save_hook` lets the host write
        a real image where the user asked for one."""
        if not isinstance(path, (str, os.PathLike)):
            return self._q_save_to_device(path, *args)
        path = str(path)
        if save_hook is not None and save_hook(self, path, args):
            return True
        try:
            with open(path, "wb") as handle:
                handle.write(_PLACEHOLDER_PNG)
        except OSError:
            return False
        _saved[os.path.normcase(os.path.abspath(path))] = (
            _file_stamp(path), self._w, self._h, [list(op) for op in self._ops])
        return True

    def _q_save_to_device(self, device, fmt="png", quality=-1):
        """The encoded image goes into a QIODevice: here the bytes are the point, so the page makes them."""
        from ._export import image_bytes
        if isinstance(fmt, (bytes, bytearray)):
            fmt = bytes(fmt).decode("ascii")
        try:
            data = image_bytes(self, fmt or "png", 0.92 if quality < 0 else quality / 100)
        except OSError:
            return False
        return device.write(data) == len(data)

    def toImage(self):
        return _as_image(self)

    def toPixmap(self):
        return _as_pixmap(self)

    def _crop(self, rect):
        cls = type(self)
        out = cls()
        r = QRect(rect).intersected(self.rect()) if rect is not None else self.rect()
        out._init_surface(r.width(), r.height())
        out._ops.append(self._image_op(r.x(), r.y(), r.width(), r.height(), 0, 0, r.width(), r.height(), 0))
        return out

    def copy(self, *args):
        if not args:
            return self._crop(None)
        if len(args) == 4:
            return self._crop(QRect(*args))
        return self._crop(args[0])

    def scaled(self, *args):
        if isinstance(args[0], (QSize, QSizeF)):
            size, rest = args[0], args[1:]
        else:
            size, rest = QSize(args[0], args[1]), args[2:]
        mode = int(rest[0]) if rest else 0
        target = QSize(size.width(), size.height())
        if mode:
            target = self.size().scaled(target, Qt.AspectRatioMode(mode))
        out = type(self)()
        out._init_surface(target.width(), target.height())
        if len(rest) > 1 and int(rest[1]) == int(Qt.SmoothTransformation):
            # The scaled picture keeps its smooth look under a painter that does not ask for one.
            out._ops.append(["a", 0, 1])
        out._ops.append(self._image_op(0, 0, 0, 0, 0, 0, target.width(), target.height(), 0))
        if self._w and self._h and not (self._url and len(self._ops) == 1):
            out._ops[-1][4:12] = [0, 0, self._w, self._h, 0, 0, target.width(), target.height()]
        return out

    def scaledToWidth(self, w, mode=0):
        return self.scaled(w, round(w * self._h / self._w) if self._w else 0)

    def scaledToHeight(self, h, mode=0):
        return self.scaled(round(h * self._w / self._h) if self._h else 0, h)

    def transformed(self, *args, **kwargs):
        raise NotImplementedError(_RESET_MSG.format(f"{type(self).__name__}.transformed"))

    def _q_rgba(self):
        """(R, G, B, A bytes, width) of the drawing. The page makes the pixels from the display list; they are
        kept until the drawing changes."""
        ops = self._ops
        kept = self.__dict__.get("_q_pixel_cache")
        if kept is None or kept[0] is not ops or kept[1] != len(ops):
            if self._w <= 0 or self._h <= 0:
                return b"", 0
            from ._export import _pixels
            data, width, _ = _pixels(ops, self._w, self._h)
            kept = self.__dict__["_q_pixel_cache"] = (ops, len(ops), data, width)
        return kept[2], kept[3]

    def pixel(self, *args):
        x, y = (args[0].x(), args[0].y()) if len(args) == 1 else args
        data, width = self._q_rgba()
        at = (int(y) * width + int(x)) * 4
        return (data[at + 3] << 24) | (data[at] << 16) | (data[at + 1] << 8) | data[at + 2]

    def pixelColor(self, *args):
        return QColor.fromRgba(self.pixel(*args))

    def setPixel(self, *args):
        raise NotImplementedError(_RESET_MSG.format(f"{type(self).__name__}.setPixel"))

    def setPixelColor(self, *args):
        raise NotImplementedError(_RESET_MSG.format(f"{type(self).__name__}.setPixelColor"))

    def load(self, path, *args):
        path = str(path)
        saved = _saved.get(os.path.normcase(os.path.abspath(path)))
        if saved is not None and saved[0] == _file_stamp(path):
            self._w, self._h = saved[1], saved[2]
            self._ops = [list(op) for op in saved[3]]
            self._url = ""
            return True
        from ._gui import _image_dots_per_meter, _image_size
        self._w, self._h = _image_size(path)
        if not self._w or not self._h:
            self._w = self._h = 0
            self._ops = []
            self._url = ""
            return False
        self._dpm = _image_dots_per_meter(path) or self._dpm
        self._url = _file_key(path)
        self._ops = [["I", self._url, 0, 0, 0, 0, 0, 0, 0, 0]]
        if image_loaded is not None:
            image_loaded(self._url)
        return True

    def loadFromData(self, *args, **kwargs):
        raise NotImplementedError(_RESET_MSG.format(f"{type(self).__name__}.loadFromData"))

    def cacheKey(self):
        return id(self)


# QImage.Format values: ARGB32_Premultiplied and RGBA8888_Premultiplied; RGBX8888, RGBA8888 and its premultiplied form.
_PREMULTIPLIED_FORMATS = (6, 18)
_RGBA_FORMATS = (16, 17, 18)


def _premultiplied(data):
    alpha = data[3::4]
    if not alpha or min(alpha) == 255:
        return data
    out = bytearray(data)
    for channel in range(3):
        out[channel::4] = bytes((value * a + 127) // 255 for value, a in zip(data[channel::4], alpha))
    return bytes(out)


def _fill_css(color):
    if isinstance(color, QBrush):
        return color._paint() or "rgba(0,0,0,0)"
    return _color_of(color)._css()


class QImage(_Device):
    def __init__(self, *args):
        super().__init__()
        rest = self._init_args(args)
        if rest and isinstance(rest[0], int):
            self._format = int(rest[0])

    def format(self):
        return _member(QImage, "Format", self._format)

    def convertToFormat(self, fmt, *args):
        out = type(self)(self)
        out._format = int(fmt)
        return out

    def hasAlphaChannel(self):
        return True

    def dotsPerMeterX(self):
        return self._dpm

    dotsPerMeterY = dotsPerMeterX

    def setDotsPerMeterX(self, dots):
        self._dpm = int(dots)

    setDotsPerMeterY = setDotsPerMeterX

    def isGrayscale(self):
        return False

    def sizeInBytes(self):
        return self._w * self._h * 4

    def bytesPerLine(self):
        return self._w * 4

    def mirrored(self, *args, **kwargs):
        raise NotImplementedError(_RESET_MSG.format("QImage.mirrored"))

    def constBits(self):
        """The pixels in the byte order of the format: R, G, B, A for the RGBA formats, B, G, R, A for the
        others, with the colours multiplied by alpha where the format says so."""
        data, _ = self._q_rgba()
        if self._format in _PREMULTIPLIED_FORMATS:
            data = _premultiplied(data)
        if self._format not in _RGBA_FORMATS:
            swapped = bytearray(data)
            swapped[0::4], swapped[2::4] = data[2::4], data[0::4]
            data = bytes(swapped)
        return memoryview(data)

    bits = constBits

    def __eq__(self, other):
        if not isinstance(other, QImage):
            return NotImplemented
        if (self._w, self._h) != (other._w, other._h):
            return False
        return self._ops == other._ops or self._q_rgba()[0] == other._q_rgba()[0]

    __hash__ = QtBase.__hash__

    def __copy__(self):
        return QImage(self)

    @staticmethod
    def fromData(*args, **kwargs):
        raise NotImplementedError(_RESET_MSG.format("QImage.fromData"))


class QPixmap(_Device):
    def __init__(self, *args):
        super().__init__()
        self._init_args(args)

    @staticmethod
    def fromImage(image, flags=None):
        out = QPixmap(image)
        return out

    @staticmethod
    def fromData(*args, **kwargs):
        raise NotImplementedError(_RESET_MSG.format("QPixmap.fromData"))

    def convertFromImage(self, image, flags=None):
        self._copy_from(image)
        return True

    def createMaskFromColor(self, *args):
        raise NotImplementedError(_RESET_MSG.format("QPixmap.createMaskFromColor"))

    def setMask(self, mask):
        pass

    def mask(self):
        return QBitmap()

    def hasAlphaChannel(self):
        return True

    def hasAlpha(self):
        return True

    def __copy__(self):
        return QPixmap(self)


class QBitmap(QPixmap):
    pass


def _as_image(dev):
    if isinstance(dev, QImage):
        return dev
    out = QImage()
    out._copy_from(dev)
    return out


def _as_pixmap(dev):
    if isinstance(dev, QPixmap):
        return dev
    out = QPixmap()
    out._copy_from(dev)
    return out


class QPicture(QtBase):
    """A recorded display list that can be painted onto another device."""

    def __init__(self, *args):
        self._ops = []
        self._w = self._h = 0
        self._bounds = QRect()

    def _paint_ops(self):
        return self._ops

    def width(self):
        return self._w

    def height(self):
        return self._h

    def isNull(self):
        return not self._ops

    def boundingRect(self):
        return QRect(self._bounds)

    def setBoundingRect(self, r):
        self._bounds = QRect(r)

    def data(self):
        raise NotImplementedError(_RESET_MSG.format("QPicture.data"))

    def play(self, painter):
        painter.drawPicture(0, 0, self)


# -------------------------------------------------------------------------------------------------- QRegion

class QRegion(QtBase):
    """A set of rectangles. Boolean operations are exact for rectangles; an ellipse region keeps its bounding box."""

    Rectangle, Ellipse = 0, 1

    def __init__(self, *args):
        self._rects = []
        if not args:
            return
        a = args[0]
        if isinstance(a, QRegion):
            self._rects = [QRect(r) for r in a._rects]
        elif isinstance(a, (QRect, QRectF)):
            r = QRect(a) if isinstance(a, QRect) else a.toRect()
            if not r.isEmpty():
                self._rects = [r]
        elif isinstance(a, (QPolygon, QPolygonF, list)):
            r = QPolygonF(a).boundingRect().toRect() if not isinstance(a, QPolygon) else a.boundingRect()
            if not r.isEmpty():
                self._rects = [r]
        elif isinstance(a, int) and len(args) >= 4:
            r = QRect(a, args[1], args[2], args[3])
            if not r.isEmpty():
                self._rects = [r]

    def __copy__(self):
        return QRegion(self)

    def isEmpty(self):
        return not self._rects

    isNull = isEmpty

    def rects(self):
        return [QRect(r) for r in self._rects]

    def rectCount(self):
        return len(self._rects)

    def boundingRect(self):
        if not self._rects:
            return QRect()
        out = self._rects[0]
        for r in self._rects[1:]:
            out = out.united(r)
        return QRect(out)

    def contains(self, arg):
        if isinstance(arg, (QPoint, QPointF)):
            return any(r.contains(arg if isinstance(arg, QPoint) else arg.toPoint()) for r in self._rects)
        r = QRect(arg)
        return any(q.contains(r) for q in self._rects)

    def intersects(self, arg):
        other = arg if isinstance(arg, QRegion) else QRegion(arg)
        return any(a.intersects(b) for a in self._rects for b in other._rects)

    def translate(self, *args):
        d = args[0] if len(args) == 1 else QPoint(*args)
        self._rects = [r.translated(d) for r in self._rects]

    def translated(self, *args):
        out = QRegion(self)
        out.translate(*args)
        return out

    def united(self, other):
        out = QRegion(self)
        o = other if isinstance(other, QRegion) else QRegion(other)
        out._rects += [QRect(r) for r in o._rects]
        return out

    def intersected(self, other):
        o = other if isinstance(other, QRegion) else QRegion(other)
        out = QRegion()
        for a in self._rects:
            for b in o._rects:
                r = a.intersected(b)
                if not r.isEmpty():
                    out._rects.append(r)
        return out

    def subtracted(self, other):
        o = other if isinstance(other, QRegion) else QRegion(other)
        parts = [QRect(r) for r in self._rects]
        for cut in o._rects:
            nxt = []
            for r in parts:
                if not r.intersects(cut):
                    nxt.append(r)
                    continue
                i = r.intersected(cut)
                if i.top() > r.top():
                    nxt.append(QRect(r.left(), r.top(), r.width(), i.top() - r.top()))
                if i.bottom() < r.bottom():
                    nxt.append(QRect(r.left(), i.bottom() + 1, r.width(), r.bottom() - i.bottom()))
                if i.left() > r.left():
                    nxt.append(QRect(r.left(), i.top(), i.left() - r.left(), i.height()))
                if i.right() < r.right():
                    nxt.append(QRect(i.right() + 1, i.top(), r.right() - i.right(), i.height()))
            parts = nxt
        out = QRegion()
        out._rects = parts
        return out

    def xored(self, other):
        return self.united(other).subtracted(self.intersected(other))

    __or__ = united
    __and__ = intersected
    __sub__ = subtracted
    __xor__ = xored
    __add__ = united

    def __eq__(self, o):
        if not isinstance(o, QRegion):
            return False
        return self.subtracted(o).isEmpty() and o.subtracted(self).isEmpty()

    def __ne__(self, o):
        return not self.__eq__(o)

    __hash__ = None

    def __iter__(self):
        return iter(self.rects())


# -------------------------------------------------------------------------------------------------- QPainter

_COMPOSITION = {
    "SourceOver": "source-over", "DestinationOver": "destination-over", "Clear": "destination-out",
    "Source": "copy", "Destination": "destination-over", "SourceIn": "source-in", "DestinationIn": "destination-in",
    "SourceOut": "source-out", "DestinationOut": "destination-out", "SourceAtop": "source-atop",
    "DestinationAtop": "destination-atop", "Xor": "xor", "Plus": "lighter", "Multiply": "multiply",
    "Screen": "screen", "Overlay": "overlay", "Darken": "darken", "Lighten": "lighten", "ColorDodge": "color-dodge",
    "ColorBurn": "color-burn", "HardLight": "hard-light", "SoftLight": "soft-light", "Difference": "difference",
    "Exclusion": "exclusion",
}

_AA, _TEXT_AA, _SMOOTH = 1, 2, 4


def _composition_css(mode):
    name = getattr(mode, "name", "") or ""
    if not name:
        try:
            name = QPainter.CompositionMode(int(mode)).name
        except AttributeError:
            name = ""
    return _COMPOSITION.get(name.replace("CompositionMode_", ""), "source-over")


def _n4(v):
    return _num(v)


def _n9(v):
    r = round(v, 9)
    return int(r) if r == int(r) else r


def _pts_flat(points):
    out = []
    for p in points:
        out += [_n4(p.x()), _n4(p.y())]
    return out


def _as_points(arg):
    """A list of (x, y) from a polygon or a list of points."""
    return [(float(p.x()), float(p.y())) for p in arg]


class _State:
    __slots__ = ("pen", "brush", "font", "opacity", "hints", "comp", "border", "xf", "clip", "clip_on", "bg_mode", "bg",
                 "emitted", "materialized")

    def copy(self):
        o = _State()
        for k in self.__slots__:
            setattr(o, k, getattr(self, k))
        return o


class QPainter(QtBase):
    """Records what is drawn as a display list instead of drawing it. See the table at the top of this file."""

    # The background colour of the disabled look ("#rrggbb") while the pictures drawn are those of a disabled control.
    _q_gray = None

    def __init__(self, device=None):
        self._dev = None
        self._ops = None
        self._active = False
        self._stack = []
        self._st = None
        self._device_size = (0, 0)
        if device is not None:
            self.begin(device)

    # --- lifetime
    def begin(self, device):
        if self._active:
            return False
        self._dev = device
        getter = getattr(device, "_paint_ops", None)
        self._ops = getter() if getter is not None else []
        self._device_size = (int(device.width()) if hasattr(device, "width") else 0,
                             int(device.height()) if hasattr(device, "height") else 0)
        st = _State()
        st.pen = QPen()
        st.brush = QBrush()
        st.font = QFont()
        st.opacity = 1.0
        st.hints = 0
        st.comp = "source-over"
        st.border = (0.0, 0.0)
        st.xf = QTransform()
        st.clip = ()
        st.clip_on = True
        st.bg_mode = 0
        st.bg = QBrush(QColor(255, 255, 255))
        st.emitted = _Emitted()
        st.materialized = True
        self._st = st
        self._stack = []
        self._active = True
        if any(op[0] != "fill" for op in self._ops):
            self._ops.append(["z"])
        # A widget hands the painter its font and text color, as in Qt.
        prepare = getattr(device, "_init_painter", None)
        if prepare is not None:
            prepare(self)
        return True

    def end(self):
        if not self._active:
            return False
        while self._stack:
            self.restore()
        self._active = False
        # A device that is a file (PDF, SVG) is written when its painter is done.
        finish = getattr(self._dev, "_painter_ended", None)
        if finish is not None:
            finish()
        return True

    def isActive(self):
        return self._active

    def device(self):
        return self._dev

    def paintEngine(self):
        return None

    def __del__(self):
        pass

    # --- save and restore
    def save(self):
        self._stack.append(self._st)
        st = self._st.copy()
        st.xf = QTransform(self._st.xf)
        st.emitted = self._st.emitted.copy()
        st.materialized = False
        self._st = st

    def restore(self):
        if not self._stack:
            return
        top = self._st
        prev = self._stack.pop()
        if top.materialized:
            self._ops.append(["r"])
            restored = top.emitted.saved
        else:
            restored = top.emitted
        restored.saved = prev.emitted.saved
        prev.emitted = restored
        self._st = prev

    def _materialize(self):
        """Emit the saves that were asked for but have no ops after them yet."""
        pending = [s for s in self._stack + [self._st] if not s.materialized]
        for s in pending:
            self._ops.append(["s"])
            s.materialized = True
            s.emitted.saved = s.emitted.copy()

    # --- state setters
    def setPen(self, pen):
        self._st.pen = QPen(_pen_of(pen))

    def pen(self):
        return QPen(self._st.pen)

    def setBrush(self, brush):
        self._st.brush = QBrush(_brush_of(brush))

    def brush(self):
        return QBrush(self._st.brush)

    def setFont(self, font):
        self._st.font = QFont(font)

    def font(self):
        return QFont(self._st.font)

    def setOpacity(self, o):
        self._st.opacity = max(0.0, min(1.0, float(o)))

    def opacity(self):
        return self._st.opacity

    def setRenderHint(self, hint, on=True):
        h = int(hint)
        self._st.hints = (self._st.hints | h) if on else (self._st.hints & ~h)

    def setRenderHints(self, hints, on=True):
        self.setRenderHint(hints, on)

    def renderHints(self):
        return QPainter.RenderHint(self._st.hints)

    def testRenderHint(self, hint):
        return bool(self._st.hints & int(hint))

    def setCompositionMode(self, mode):
        self._st.comp = _composition_css(mode)

    def compositionMode(self):
        for name, css in _COMPOSITION.items():
            if css == self._st.comp:
                return getattr(QPainter, "CompositionMode_" + name)
        return QPainter.CompositionMode_SourceOver

    def setBackground(self, brush):
        self._st.bg = QBrush(_brush_of(brush))

    def background(self):
        return QBrush(self._st.bg)

    def setBackgroundMode(self, mode):
        self._st.bg_mode = int(mode)

    def backgroundMode(self):
        return Qt.BGMode(self._st.bg_mode)

    def setBrushOrigin(self, *args):
        x, y, _ = _xy(args)
        self._st.border = (x, y)

    def brushOrigin(self):
        return QPointF(*self._st.border).toPoint()

    def setLayoutDirection(self, d):
        pass

    def setRedrawIntervalHint(self, *args):
        pass

    # --- transform
    def worldTransform(self):
        return QTransform(self._st.xf)

    transform = worldTransform
    deviceTransform = worldTransform
    combinedTransform = worldTransform

    def setWorldTransform(self, t, combine=False):
        self._st.xf = (QTransform(t) * self._st.xf) if combine else QTransform(t)

    setTransform = setWorldTransform

    def setWorldMatrixEnabled(self, on):
        pass

    setViewTransformEnabled = setWorldMatrixEnabled

    def worldMatrixEnabled(self):
        return True

    def resetTransform(self):
        self._st.xf = QTransform()

    def translate(self, *args):
        x, y, _ = _xy(args)
        self._st.xf.translate(x, y)

    def scale(self, sx, sy):
        self._st.xf.scale(sx, sy)

    def rotate(self, a):
        self._st.xf.rotate(a)

    def shear(self, sh, sv):
        self._st.xf.shear(sh, sv)

    def window(self):
        return QRect(0, 0, *self._device_size)

    viewport = window

    def setWindow(self, *args):
        pass

    setViewport = setWindow

    # --- clip
    def hasClipping(self):
        return bool(self._st.clip) and self._st.clip_on

    def setClipping(self, on):
        self._st.clip_on = bool(on)

    def _clip_entry(self, kind, data, evenodd):
        return (kind, data, evenodd, tuple(round(v, 9) for v in self._xf_tuple()))

    def _xf_tuple(self):
        t = self._st.xf
        return (t.m11(), t.m12(), t.m21(), t.m22(), t.dx(), t.dy())

    def _set_clip(self, entry, op):
        op = int(op)
        if op == _NO_CLIP:
            self._st.clip = ()
        elif op == _INTERSECT_CLIP:
            self._st.clip = self._st.clip + (entry,)
        else:
            self._st.clip = (entry,)
        self._st.clip_on = True

    def setClipRect(self, *args):
        r, rest = _rect_of(args)
        op = rest[0] if rest else _REPLACE_CLIP
        if not _is_finite(r.x(), r.y(), r.width(), r.height()):
            return
        self._set_clip(self._clip_entry("r", (r.x(), r.y(), r.width(), r.height()), 0), op)

    def setClipPath(self, path, op=_REPLACE_CLIP):
        self._set_clip(self._clip_entry("p", path._flat(), 1 if path._fill == 0 else 0), op)

    def setClipRegion(self, region, op=_REPLACE_CLIP):
        path = QPainterPath()
        for r in region.rects():
            path.addRect(QRectF(r))
        path._fill = _WINDING_FILL
        self.setClipPath(path, op)

    def clipPath(self):
        if not self._st.clip:
            return QPainterPath()
        return QPainterPath()

    def clipBoundingRect(self):
        return QRectF()

    def clipRegion(self):
        return QRegion()

    # --- emission
    def _sync(self, pen=False, brush=False, font=False):
        st = self._st
        em = st.emitted
        self._materialize()
        ops = self._ops
        # clip first: it is in base coordinates
        want = st.clip if st.clip_on else ()
        if want != em.clip:
            if want[:len(em.clip)] == em.clip and em.clip:
                new = want[len(em.clip):]
                for entry in new:
                    ops.append(_clip_op(entry, _INTERSECT_CLIP))
            elif not want:
                ops.append(["cn"])
            else:
                for i, entry in enumerate(want):
                    ops.append(_clip_op(entry, _REPLACE_CLIP if i == 0 else _INTERSECT_CLIP))
            em.clip = want
        xf = tuple(_n9(v) for v in self._xf_tuple())
        if xf != em.xf:
            ops.append(["T", *xf])
            em.xf = xf
        if st.opacity != em.opacity:
            ops.append(["o", _n4(st.opacity)])
            em.opacity = st.opacity
        aa = (1 if st.hints & _AA else 0, 1 if st.hints & _SMOOTH else 0)
        if aa != em.aa:
            ops.append(["a", *aa])
            em.aa = aa
        if st.comp != em.comp:
            ops.append(["m", st.comp])
            em.comp = st.comp
        bo = (_n4(st.border[0]), _n4(st.border[1]))
        if brush and bo != em.border:
            ops.append(["bo", *bo])
            em.border = bo
        if pen:
            p = st.pen._op()
            if p != em.pen:
                ops.append(["p", p])
                em.pen = p
        if brush:
            b = st.brush._paint(st.bg._color._css() if st.bg_mode == 1 and st.bg._style == _SOLID_PATTERN else "")
            if b != em.brush:
                ops.append(["b", b])
                em.brush = b
        if font:
            f = st.font
            val = (f._css(), f._flags(), _n4(f._spacing_px()))
            if val != em.font:
                ops.append(["f", *val])
                em.font = val

    def _emit(self, op, pen=False, brush=False, font=False):
        self._sync(pen, brush, font)
        self._ops.append(op)

    def _has_pen(self):
        return self._st.pen._op() != 0

    def _has_brush(self):
        return self._st.brush._style != _NO_BRUSH and self._st.brush._paint() != 0

    # --- shapes
    def drawLine(self, *args):
        if len(args) == 1:
            ln = args[0]
            x1, y1, x2, y2 = ln.x1(), ln.y1(), ln.x2(), ln.y2()
        elif len(args) == 2:
            x1, y1, x2, y2 = args[0].x(), args[0].y(), args[1].x(), args[1].y()
        else:
            x1, y1, x2, y2 = args
        if self._has_pen():
            self._emit(["L", _n4(x1), _n4(y1), _n4(x2), _n4(y2)], pen=True)

    def drawLines(self, *args):
        a = args[0]
        flat = []
        if a and isinstance(a[0], (QLine, QLineF)):
            for ln in a:
                flat += [_n4(ln.x1()), _n4(ln.y1()), _n4(ln.x2()), _n4(ln.y2())]
        elif a and isinstance(a[0], (QPoint, QPointF)):
            for i in range(0, len(a) - 1, 2):
                flat += [_n4(a[i].x()), _n4(a[i].y()), _n4(a[i + 1].x()), _n4(a[i + 1].y())]
        if flat and self._has_pen():
            self._emit(["LS", flat], pen=True)

    def drawRect(self, *args):
        r, _ = _rect_of(args)
        if self._has_pen() or self._has_brush():
            self._emit(["R", _n4(r.x()), _n4(r.y()), _n4(r.width()), _n4(r.height())], pen=True, brush=True)

    def drawRects(self, rects):
        for r in rects:
            self.drawRect(r)

    def drawRoundedRect(self, *args):
        r, rest = _rect_of(args)
        rx, ry = float(rest[0]), float(rest[1])
        mode = int(rest[2]) if len(rest) > 2 else 0
        if mode == 1:
            rx, ry = rx * r.width() / 200.0, ry * r.height() / 200.0
        rx, ry = min(rx, r.width() / 2), min(ry, r.height() / 2)
        if self._has_pen() or self._has_brush():
            self._emit(["RR", _n4(r.x()), _n4(r.y()), _n4(r.width()), _n4(r.height()), _n4(rx), _n4(ry)],
                       pen=True, brush=True)

    def drawEllipse(self, *args):
        if len(args) == 3 and isinstance(args[0], (QPoint, QPointF)):
            cx, cy, rx, ry = args[0].x(), args[0].y(), float(args[1]), float(args[2])
        else:
            r, _ = _rect_of(args)
            cx, cy, rx, ry = r.x() + r.width() / 2, r.y() + r.height() / 2, r.width() / 2, r.height() / 2
        if self._has_pen() or self._has_brush():
            self._emit(["E", _n4(cx), _n4(cy), _n4(rx), _n4(ry)], pen=True, brush=True)

    def drawPoint(self, *args):
        x, y, _ = _xy(args)
        if self._has_pen():
            self._emit(["PT", [_n4(x), _n4(y)]], pen=True)

    def drawPoints(self, points, *args):
        if self._has_pen() and len(points):
            self._emit(["PT", _pts_flat(points)], pen=True)

    def drawPolygon(self, points, rule=0, *args):
        if isinstance(rule, (QEnum, int)) and not isinstance(rule, bool):
            evenodd = 0 if int(rule) == _WINDING_FILL else 1
        else:
            evenodd = 1
        if len(points) and (self._has_pen() or self._has_brush()):
            self._emit(["PG", _pts_flat(points), evenodd], pen=True, brush=True)

    def drawConvexPolygon(self, points, *args):
        self.drawPolygon(points, Qt.WindingFill)

    def drawPolyline(self, points, *args):
        if len(points) and self._has_pen():
            self._emit(["PL", _pts_flat(points)], pen=True)

    def drawPath(self, path):
        if path.isEmpty() or not (self._has_pen() or self._has_brush()):
            return
        self._emit(["P", path._flat(), 1 if path._fill == 0 else 0], pen=True, brush=True)

    def fillPath(self, path, brush):
        paint = _brush_of(brush)._paint(self._bg_css())
        if path.isEmpty() or paint == 0:
            return
        self._emit(["FP", path._flat(), 1 if path._fill == 0 else 0, paint])

    def strokePath(self, path, pen):
        op = _pen_of(pen)._op()
        if path.isEmpty() or op == 0:
            return
        self._emit(["SP", path._flat(), op])

    def _bg_css(self):
        st = self._st
        return st.bg._color._css() if st.bg_mode == 1 and st.bg._style == _SOLID_PATTERN else ""

    def fillRect(self, *args):
        if isinstance(args[0], (QRect, QRectF)):
            r, fill = QRectF(args[0]), args[1]
        else:
            r, rest = _rect_of(args)
            fill = rest[0]
        if isinstance(args[0], (QRect, QRectF)) and len(args) > 2:
            raise TypeError("fillRect takes (rect, brush) or (x, y, w, h, brush)")
        if _is_enum(fill, "BrushStyle"):
            brush = QBrush(self._st.brush._color, fill)
        else:
            brush = _brush_of(fill)
        paint = brush._paint(self._bg_css())
        if paint == 0:
            return
        self._emit(["FR", _n4(r.x()), _n4(r.y()), _n4(r.width()), _n4(r.height()), paint])

    def eraseRect(self, *args):
        r, _ = _rect_of(args)
        self.save()
        self.setCompositionMode(QPainter.CompositionMode_Source)
        self.fillRect(r, QColor(0, 0, 0, 0))
        self.restore()

    def _arc_path(self, args, kind):
        r, rest = _rect_of(args)
        start, length = rest[0] / 16.0, rest[1] / 16.0
        path = QPainterPath()
        if kind == "pie":
            path.moveTo(r.center())
            path.arcTo(r, start, length)
            path.closeSubpath()
        elif kind == "chord":
            path.arcMoveTo(r, start)
            path.arcTo(r, start, length)
            path.closeSubpath()
        else:
            path.arcMoveTo(r, start)
            path.arcTo(r, start, length)
        return path

    def drawArc(self, *args):
        path = self._arc_path(args, "arc")
        if self._has_pen() and not path.isEmpty():
            self._emit(["PS", path._flat()], pen=True)

    def drawPie(self, *args):
        self.drawPath(self._arc_path(args, "pie"))

    def drawChord(self, *args):
        self.drawPath(self._arc_path(args, "chord"))

    # --- text
    def _lines_at(self, rect, flags, text):
        """[(x, baseline, line)] of the text laid out in `rect`, and the bounding rectangle of the block."""
        fm = QFontMetricsF(self._st.font)
        flags = int(flags)
        asc, desc, lead = fm._asc(), fm._desc(), fm._leading()
        lines = fm._lines(rect.width(), flags, text)
        n = len(lines)
        block_h = n * (asc + desc) + max(0, n - 1) * lead
        if flags & _AL_BOTTOM:
            top = rect.bottom() - block_h
        elif flags & _AL_VCENTER:
            top = rect.top() + (rect.height() - block_h) / 2
        else:
            top = rect.top()
        out = []
        widest = 0.0
        left_edge = None
        for i, line in enumerate(lines):
            w = fm._adv(line)
            widest = max(widest, w)
            if flags & _AL_RIGHT:
                x = rect.right() - w
            elif flags & _AL_HCENTER:
                x = rect.left() + (rect.width() - w) / 2
            else:
                x = rect.left()
            left_edge = x if left_edge is None else min(left_edge, x)
            out.append((x, top + asc + i * (asc + desc + lead), line))
        box = QRectF(left_edge if left_edge is not None else rect.left(), top, widest, block_h)
        return out, box

    def _emit_text(self, x, y, text):
        if text == "" or not self._has_pen():
            return
        self._emit(["t", _n4(x), _n4(y), text], pen=True, font=True)

    def drawText(self, *args):
        a = args[0]
        if isinstance(a, (QPoint, QPointF)) and len(args) == 2:
            return self._draw_text_at(a.x(), a.y(), args[1])
        if isinstance(a, (int, float)) and len(args) == 3 and isinstance(args[2], str):
            return self._draw_text_at(a, args[1], args[2])
        if isinstance(a, (QRect, QRectF)):
            rect = QRectF(a)
            if len(args) == 3 and isinstance(args[2], str):
                flags, text = args[1], args[2]
            elif len(args) == 3 and isinstance(args[1], str):
                flags, text = args[2]._text_flags() if isinstance(args[2], QTextOption) else 0, args[1]
            else:
                raise TypeError("drawText takes (rect, flags, text) or (rect, text, QTextOption)")
        elif isinstance(a, (int, float)) and len(args) >= 6:
            rect = QRectF(a, args[1], args[2], args[3])
            flags, text = args[4], args[5]
        else:
            raise TypeError("drawText takes (point, text), (x, y, text), (rect, flags, text) or (x, y, w, h, flags, text)")
        lines, box = self._lines_at(rect, flags, text)
        for x, y, line in lines:
            self._emit_text(x, y, line)
        return box

    def _draw_text_at(self, x, y, text):
        fm = QFontMetricsF(self._st.font)
        for i, line in enumerate(text.split("\n")):
            self._emit_text(x, y + i * (fm._asc() + fm._desc() + fm._leading()), line)

    def drawStaticText(self, *args):
        raise NotImplementedError("QStaticText is not available in the browser build; use drawText")

    def fontMetrics(self):
        return QFontMetrics(self._st.font)

    def fontInfo(self):
        return QFontInfo(self._st.font)

    def boundingRect(self, *args):
        a = args[0]
        if isinstance(a, (QRect, QRectF)):
            rect = QRectF(a)
            if isinstance(args[1], str):
                flags, text = (args[2]._text_flags() if len(args) > 2 and isinstance(args[2], QTextOption) else 0), args[1]
            else:
                flags, text = args[1], args[2]
        else:
            rect = QRectF(a, args[1], args[2], args[3])
            flags, text = args[4], args[5]
        _, box = self._lines_at(rect, flags, text)
        return box if isinstance(args[0], (QRectF, int, float)) and not isinstance(args[0], QRect) else box.toRect()

    # --- images
    def _draw_image(self, dev, target, source, args_flags=None):
        if dev is None or (dev._w <= 0 and dev._h <= 0 and not dev._url):
            return
        sw_full, sh_full = dev._w, dev._h
        if source is None:
            sx, sy, sw, sh = 0.0, 0.0, 0.0, 0.0
            full = True
        else:
            sx, sy, sw, sh = source.x(), source.y(), source.width(), source.height()
            full = False
            if sw <= 0 or sh <= 0:
                sx, sy, sw, sh = 0.0, 0.0, float(sw_full), float(sh_full)
        if target is None:
            dx, dy = 0.0, 0.0
            dw, dh = (sw if sw else sw_full), (sh if sh else sh_full)
            return self._emit_image(dev, sx, sy, sw, sh, dx, dy, dw, dh)
        return self._emit_image(dev, sx, sy, sw, sh, target.x(), target.y(), target.width(), target.height())

    def _emit_image(self, dev, sx, sy, sw, sh, dx, dy, dw, dh):
        layer = 1 if (self._st.comp != "source-over" or self._st.opacity < 1.0) else 0
        op = dev._image_op(_n4(sx), _n4(sy), _n4(sw), _n4(sh), _n4(dx), _n4(dy), _n4(dw), _n4(dh), layer)
        if self._q_gray:
            op = op + [self._q_gray]
        self._emit(op)

    def _pixmap_args(self, args, kind):
        """Normalize the drawPixmap/drawImage overloads to (device, target rect or point, source rect)."""
        a = args[0]
        if isinstance(a, (QRect, QRectF)):
            dev = args[1]
            src = QRectF(args[2]) if len(args) > 2 and isinstance(args[2], (QRect, QRectF)) else None
            return dev, QRectF(a), src
        if isinstance(a, (QPoint, QPointF)):
            dev = args[1]
            src = QRectF(args[2]) if len(args) > 2 and isinstance(args[2], (QRect, QRectF)) else None
            target = QRectF(a.x(), a.y(), src.width() if src else dev._w, src.height() if src else dev._h)
            return dev, target, src
        nums = [v for v in args if isinstance(v, (int, float))]
        dev = next(v for v in args if isinstance(v, (_Device, QPicture)))
        pos = args.index(dev)
        head = list(args[:pos])
        tail = list(args[pos + 1:])
        if len(head) == 2:
            x, y = head
            if tail:
                sx, sy = tail[0], tail[1]
                sw = tail[2] if len(tail) > 2 else -1
                sh = tail[3] if len(tail) > 3 else -1
                src = QRectF(sx, sy, sw if sw > 0 else dev._w - sx, sh if sh > 0 else dev._h - sy)
            else:
                src = None
            target = QRectF(x, y, src.width() if src else dev._w, src.height() if src else dev._h)
            return dev, target, src
        x, y, w, h = head
        if tail:
            sx, sy = tail[0], tail[1]
            sw = tail[2] if len(tail) > 2 else 0
            sh = tail[3] if len(tail) > 3 else 0
            src = QRectF(sx, sy, sw if sw > 0 else dev._w - sx, sh if sh > 0 else dev._h - sy)
        else:
            src = None
        return dev, QRectF(x, y, w if w > 0 else dev._w, h if h > 0 else dev._h), src

    def drawPixmap(self, *args):
        dev, target, src = self._pixmap_args(args, "pixmap")
        self._draw_image(dev, target, src)

    def drawImage(self, *args):
        dev, target, src = self._pixmap_args(args, "image")
        self._draw_image(dev, target, src)

    def drawTiledPixmap(self, *args):
        a = args[0]
        if isinstance(a, (QRect, QRectF)):
            rect, pm = QRectF(a), args[1]
            off = args[2] if len(args) > 2 else QPointF()
        else:
            rect, pm = QRectF(a, args[1], args[2], args[3]), args[4]
            off = args[5] if len(args) > 5 else QPointF()
        if pm._w <= 0 or pm._h <= 0:
            return
        self.save()
        self.setClipRect(rect, Qt.IntersectClip)
        y = rect.top() - (off.y() % pm._h)
        while y < rect.bottom():
            x = rect.left() - (off.x() % pm._w)
            while x < rect.right():
                self._draw_image(pm, QRectF(x, y, pm._w, pm._h), None)
                x += pm._w
            y += pm._h
        self.restore()

    def drawPicture(self, *args):
        pic = args[-1]
        x, y, _ = _xy(args[:-1]) if len(args) > 1 else (0.0, 0.0, ())
        if not pic._ops:
            return
        self._emit(["N", pic._ops, 0, 0, 0, 0, 0, 0, _n4(x), _n4(y), 0, 0, 0])

    def drawGlyphRun(self, *args):
        raise NotImplementedError("glyph runs are not available in the browser build; use drawText")


class _Emitted:
    """What the replayer holds right now, as far as the recorder has told it."""

    def __init__(self):
        self.clip = ()
        self.xf = (1, 0, 0, 1, 0, 0)
        self.opacity = 1.0
        self.aa = (0, 0)
        self.comp = "source-over"
        self.border = (0, 0)
        self.pen = QPen()._op()
        self.brush = 0
        self.font = (QFont()._css(), 0, 0)
        self.saved = None

    def copy(self):
        o = _Emitted()
        o.__dict__.update(self.__dict__)
        return o


def _clip_op(entry, op):
    kind, data, evenodd, m = entry
    m = tuple(_n9(v) for v in m)
    if kind == "r":
        x, y, w, h = data
        if abs(m[1]) < 1e-12 and abs(m[2]) < 1e-12:
            x0, y0 = x * m[0] + m[4], y * m[3] + m[5]
            x1, y1 = (x + w) * m[0] + m[4], (y + h) * m[3] + m[5]
            return ["cr", op - 1, _n4(min(x0, x1)), _n4(min(y0, y1)), _n4(abs(x1 - x0)), _n4(abs(y1 - y0))]
        path = [0, x, y, 1, x + w, y, 1, x + w, y + h, 1, x, y + h, 3]
        return ["c", op - 1, 0, _map_flat(path, m)]
    return ["c", op - 1, evenodd, _map_flat(data, m)]


def _map_flat(flat, m):
    """A flat path command list mapped by the matrix (a, b, c, d, e, f) of the canvas order."""
    a, b, c, d, e, f = m
    out = []
    i = 0
    n = len(flat)
    while i < n:
        cmd = flat[i]
        out.append(cmd)
        i += 1
        count = {0: 1, 1: 1, 2: 3, 3: 0}[cmd]
        for _ in range(count):
            x, y = flat[i], flat[i + 1]
            out += [_n4(a * x + c * y + e), _n4(b * x + d * y + f)]
            i += 2
    return out


