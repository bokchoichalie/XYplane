"""Parallel Plot: one vertical axis for each numeric column and one polyline for each row."""

import numpy as np
from PySide6.QtCore import QPointF
from PySide6.QtGui import QPolygonF

from xyplane.plot import kinds, statistical
from xyplane.plot import scale as sc
from xyplane.plot.render import TextItem, height_color, make_pen, text_size

MAX_COLUMNS = 12
GAP = 6.0
# Free space kept between the titles of two neighboring axes.
TITLE_SPACE = 8.0
LINE_WIDTH = 0.5
NOTE_COLOR = "#4A5A6A"


def inputs(columns):
    numeric = [c for c in columns if c.is_numeric]
    return numeric[:MAX_COLUMNS] if len(numeric) >= 3 else []


def prepare(spec, columns):
    if len(columns) < 3 or any(not c.is_numeric for c in columns):
        raise ValueError("Needs three numeric columns.")
    n = min(len(c.values) for c in columns)
    table = np.column_stack([np.asarray(c.values[:n], dtype=float) for c in columns])
    table = table[np.isfinite(table).all(axis=1)]
    if not len(table):
        raise ValueError("No complete rows to plot.")
    ranges = [sc.auto_range(float(col.min()), float(col.max())) for col in table.T]
    data = statistical.PlotData(titles=("", ""))
    data.extents = ([0.0, 1.0], [0.0, 1.0])
    data.geometry = ([kinds.column_title(c) for c in columns], table, ranges)
    return data


def _fit(text, pt, family, limit):
    """The text cut with an ellipsis until it is no wider than `limit`."""
    if text_size(text, pt, family)[0] <= limit:
        return text
    while len(text) > 1 and text_size(text + "…", pt, family)[0] > limit:
        text = text[:-1]
    return text + "…"


def title_fit(name, k, n, xs, page, text):
    """(text, pt, x, anchor) of the title of axis k. A title wider than the space between two axes first shrinks to
    the tick label size and is cut with an ellipsis only after that. The first and the last title may reach past
    the frame into the page margin, so they stay whole longer: they then stand beside their axis, away from the
    neighbor, instead of centered on it."""
    family, title_pt, tick_pt = text["family"], text["title_pt"], text["tick_pt"]
    step = (xs[-1] - xs[0]) / (n - 1)
    inner = max(step - TITLE_SPACE, 1.0)
    outer = max(step / 2 - TITLE_SPACE / 2, 1.0)
    first, last = k == 0, k == n - 1
    if first:
        room = outer + max(xs[0] - page.left() - GAP, 0.0)
    elif last:
        room = outer + max(page.right() - GAP - xs[-1], 0.0)
    else:
        room = inner
    room = max(room, inner)
    pt = title_pt
    if text_size(name, pt, family)[0] > inner and tick_pt < title_pt:
        pt = tick_pt
    name = _fit(name, pt, family, room)
    if text_size(name, pt, family)[0] <= inner:
        return name, pt, xs[k], "bc"
    # The edge of the title that faces the neighbor stays half a gap short of the middle between the two axes.
    return (name, pt, xs[0] + outer, "br") if first else (name, pt, xs[-1] - outer, "bl")


def draw(p, scene, geometry):
    names, table, ranges = geometry
    f = scene.frame
    text, frame, tick_style = scene.eff["text"], scene.eff["frame"], scene.eff["ticks"]
    family, tick_pt, title_pt, color = text["family"], text["tick_pt"], text["title_pt"], text["color"]
    n = len(names)
    ticks = [sc.make_ticks(*ranges[k], "linear", None, 0) for k in range(n)]
    labels = [sc.format_ticks(t, "linear") for t in ticks]
    tick_len = tick_style["major_pt"] / 2
    # Each axis owns one slot of the frame width, and its title may fill the slot. The margin is half a slot at least,
    # so the first and the last title stay inside the frame. The tick labels of the first axis also need room.
    slot = f.width() / n
    side = max(max(text_size(s, tick_pt, family)[0] for s in labels[0]) + tick_len + 2 * GAP, slot / 2)
    top = f.top() + text_size("0", title_pt, family)[1] + 2 * GAP
    bottom = f.bottom() - text_size("0", tick_pt, family)[1] - 2 * GAP
    left, right = f.left() + side, f.right() - side
    xs = [left + k * (right - left) / (n - 1) for k in range(n)]
    units = np.column_stack([sc.to_unit(table[:, k], *ranges[k]) for k in range(n)])
    ys = bottom - units * (bottom - top)
    first = units[:, 0]
    for row in np.argsort(first):
        p.setPen(make_pen(height_color(float(first[row]), scene.eff["color_scale"]).name(), LINE_WIDTH, alpha=0.8))
        p.drawPolyline(QPolygonF([QPointF(xs[k], ys[row, k]) for k in range(n)]))
    for k in range(n):
        p.setPen(make_pen(frame["color"], frame["line_width"]))
        p.drawLine(QPointF(xs[k], top), QPointF(xs[k], bottom))
        p.setPen(make_pen(frame["color"], tick_style["width_pt"]))
        for value, label in zip(ticks[k].major, labels[k]):
            y = bottom - float(sc.to_unit(value, *ranges[k])) * (bottom - top)
            p.drawLine(QPointF(xs[k] - tick_len, y), QPointF(xs[k], y))
            TextItem(label, xs[k] - tick_len - GAP, y, tick_pt, "mr", family=family, color=color).draw(p)
        title, pt, x, anchor = title_fit(names[k], k, n, xs, scene.page_rect, text)
        # The clip of a kind is the frame, and the end titles may leave it.
        p.save()
        p.setClipRect(scene.page_rect)
        TextItem(title, x, top - GAP, pt, anchor, family=family, color=color).draw(p)
        p.restore()
    note = _fit(f"Color: {names[0]}", tick_pt, family, f.width() / 2)
    TextItem(note, f.right() - GAP, f.bottom() - 2, tick_pt, "br", family=family, color=NOTE_COLOR).draw(p)


kinds.register(kinds.PlotKind("parallel", "Needs three numeric columns.", inputs, prepare, draw, axes="none",
                             color_scale=True))
