"""The color scales that turn a height (0 to 1) into a color: contours, heatmaps, 3D graphs and Color by.

Graph.settings["color_scale"] = {"map": name, "reverse": bool} picks one for the whole graph. Every scale except
Spectrum is computed in the OKLCH color space. A sequential scale changes its lightness at a steady rate, so it also
reads in gray print and for readers with a color vision deficiency. A diverging scale is lightest in the middle and
equally dark at both ends."""

import math
from functools import lru_cache

import numpy as np
from PySide6.QtGui import QColor

DEFAULT = "spectrum"
LABELS = {"spectrum": "Spectrum", "blue_yellow": "Blue to yellow", "red_yellow": "Red to yellow", "blues": "Blues",
          "grays": "Grays", "blue_red": "Blue and red", "purple_green": "Purple and green"}
STEPS = 256


def _mix(t, *stops):
    """The value at t of evenly spaced stops."""
    return float(np.interp(t, np.linspace(0, 1, len(stops)), stops))


def _diverging(t, low_hue, high_hue):
    away = abs(2 * t - 1)
    return 0.90 - 0.50 * away, 0.16 * away, low_hue if t < 0.5 else high_hue


# Each gives (lightness, chroma, hue in degrees) at t. Chroma is cut to what the screen can show.
_SCALES = {
    "blue_yellow": lambda t: (_mix(t, 0.27, 0.93), _mix(t, 0.12, 0.11, 0.12, 0.17), _mix(t, 285, 235, 165, 102)),
    "red_yellow": lambda t: (_mix(t, 0.22, 0.95), _mix(t, 0.08, 0.20, 0.19, 0.13), _mix(t, 15, 27, 55, 102)),
    "blues": lambda t: (_mix(t, 0.90, 0.30), _mix(t, 0.04, 0.13, 0.09), 250),
    "grays": lambda t: (_mix(t, 0.90, 0.20), 0.0, 0),
    "blue_red": lambda t: _diverging(t, 255, 27),
    "purple_green": lambda t: _diverging(t, 310, 150),
}


def _linear_rgb(lightness, chroma, hue):
    a, b = chroma * math.cos(math.radians(hue)), chroma * math.sin(math.radians(hue))
    long = (lightness + 0.3963377774 * a + 0.2158037573 * b) ** 3
    medium = (lightness - 0.1055613458 * a - 0.0638541728 * b) ** 3
    short = (lightness - 0.0894841775 * a - 1.2914855480 * b) ** 3
    return (4.0767416621 * long - 3.3077115913 * medium + 0.2309699292 * short,
            -1.2684380046 * long + 2.6097574011 * medium - 0.3413193965 * short,
            -0.0041960863 * long - 0.7034186147 * medium + 1.7076147010 * short)


def _oklch_color(lightness, chroma, hue):
    rgb = _linear_rgb(lightness, chroma, hue)
    while chroma > 0 and not all(-1e-4 <= v <= 1.0001 for v in rgb):
        chroma = max(chroma - 0.002, 0.0)
        rgb = _linear_rgb(lightness, chroma, hue)
    rgb = [min(max(v, 0.0), 1.0) for v in rgb]
    return QColor.fromRgbF(*(12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055 for v in rgb))


@lru_cache(maxsize=None)
def _table(name):
    return [_oklch_color(*_SCALES[name](i / (STEPS - 1))) for i in range(STEPS)]


def height_color(frac, scale=None):
    """The color of a height from 0 (lowest) to 1 (highest). `scale` is a "color_scale" setting; anything that is not
    a known scale gives Spectrum."""
    scale = scale if isinstance(scale, dict) else {}
    frac = float(np.clip(frac, 0, 1))
    if scale.get("reverse") is True:
        frac = 1 - frac
    name = scale.get("map")
    if not isinstance(name, str) or name not in _SCALES:
        return QColor.fromHsvF(0.64 * (1 - frac), 0.72, 0.72)
    return _table(name)[int(round(frac * (STEPS - 1)))]


def sample(name, count, reverse=False):
    """`count` colors from the low end to the high end, as hex text."""
    return [height_color(i / (count - 1), {"map": name, "reverse": reverse}).name() for i in range(count)]
