"""Board layout and Figure export. No widgets here: the board view and the exporter share these functions.

All board coordinates are mm. A graph is placed by its axis box: boxes of one column share the left edge and
boxes of one row share the top edge. The unit of the layout is the cell, which is the largest left margin
(tick numbers, axis titles) + the largest box width + the largest right margin, and the same for the height.
"""

import math
from dataclasses import dataclass
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import QColor, QFont

from xyplane.plot.export import is_transparent, paint_image, write_painted
from xyplane.plot.render import draw_scene
from xyplane.plot.settings import PT_PER_MM

FIGURE_FORMATS = ("png", "tif", "jpg", "pdf", "svg")
FORMAT_ALIASES = {"tiff": "tif", "jpeg": "jpg"}
DEFAULT_CELL_MM = (100.0, 80.0)
MAX_GRID = 8
LETTER_MM = 3.2
LETTER_INSET_MM = 0.6
FREE_FIT_VIEW = (1000.0, 700.0)
MIN_CARD_MM = 10.0
MAX_CARD_SCALE = 10.0


@dataclass
class Placement:
    graph_id: str
    index: int
    col: int
    row: int
    cell: QRectF
    box: QRectF
    card: QRectF
    origin: QPointF
    scale: float = 1.0


@dataclass
class Layout:
    placements: list
    cells: list
    cols: int
    rows: int
    cell_w: float
    cell_h: float
    off_h: float
    off_v: float
    width: float
    height: float
    by_column: bool = False

    def expanded(self, rect):
        """The rect grown by half of the gap on every side: the white area of a cell."""
        return rect.adjusted(-self.off_h / 2, -self.off_v / 2, self.off_h / 2, self.off_v / 2)


@dataclass
class Geometry:
    layout: Layout
    scale: float
    origin: QPointF
    content: QSizeF
    scroll_x: bool = False
    scroll_y: bool = False

    def to_view(self, pt_mm):
        return QPointF(self.origin.x() + pt_mm.x() * self.scale, self.origin.y() + pt_mm.y() * self.scale)

    def rect_to_view(self, rect):
        return QRectF(self.origin.x() + rect.x() * self.scale, self.origin.y() + rect.y() * self.scale,
                      rect.width() * self.scale, rect.height() * self.scale)

    def to_board(self, pos):
        return QPointF((pos.x() - self.origin.x()) / self.scale, (pos.y() - self.origin.y()) / self.scale)


def card_rect(scene):
    """The card of a graph in page pt: axis box, tick numbers, axis titles and the legend, with no margin."""
    r = QRectF(scene.frame)
    for axis in scene.axes.values():
        if not axis.bounds.isNull():
            r = r.united(axis.bounds)
    if scene.legend is not None:
        r = r.united(scene.legend.rect)
    return r.intersected(scene.page_rect)


def card_margins(scene):
    """(left, top, right, bottom) in mm between the card edge and the axis box."""
    card, frame = card_rect(scene), scene.frame
    return ((frame.left() - card.left()) / PT_PER_MM, (frame.top() - card.top()) / PT_PER_MM,
            (card.right() - frame.right()) / PT_PER_MM, (card.bottom() - frame.bottom()) / PT_PER_MM)


def arrange(scenes, cols, rows, off_h, off_v, by_column=False):
    """Place scenes (a list of (graph_id, Scene)) on a cols x rows grid. The grid grows when it has too few cells:
    rows grow when slots fill row by row, columns grow when they fill column by column."""
    n = len(scenes)
    cols, rows = max(int(cols), 1), max(int(rows), 1)
    if by_column:
        cols = max(cols, math.ceil(n / rows))
    else:
        rows = max(rows, math.ceil(n / cols))
    off_h, off_v = max(float(off_h), 0.0), max(float(off_v), 0.0)

    if n:
        margins = [card_margins(s) for _, s in scenes]
        max_l, max_t = max(m[0] for m in margins), max(m[1] for m in margins)
        max_r, max_b = max(m[2] for m in margins), max(m[3] for m in margins)
        box_w = max(s.frame.width() for _, s in scenes) / PT_PER_MM
        box_h = max(s.frame.height() for _, s in scenes) / PT_PER_MM
        cell_w, cell_h = max_l + box_w + max_r, max_t + box_h + max_b
    else:
        max_l = max_t = 0.0
        cell_w, cell_h = DEFAULT_CELL_MM
        margins = []

    def slot(i):
        return (i // rows, i % rows) if by_column else (i % cols, i // cols)

    def cell_rect(col, row):
        return QRectF(off_h + col * (cell_w + off_h), off_v + row * (cell_h + off_v), cell_w, cell_h)

    placements = []
    for i, (gid, scene) in enumerate(scenes):
        col, row = slot(i)
        cell = cell_rect(col, row)
        l, t, r, b = margins[i]
        fw, fh = scene.frame.width() / PT_PER_MM, scene.frame.height() / PT_PER_MM
        box = QRectF(cell.x() + max_l, cell.y() + max_t, fw, fh)
        card = QRectF(box.x() - l, box.y() - t, l + fw + r, t + fh + b)
        origin = QPointF(box.x() - scene.frame.x() / PT_PER_MM, box.y() - scene.frame.y() / PT_PER_MM)
        placements.append(Placement(gid, i, col, row, cell, box, card, origin))

    cells = []
    for j in range(cols * rows):
        col, row = slot(j)
        cells.append((j, col, row, cell_rect(col, row)))
    return Layout(placements, cells, cols, rows, cell_w, cell_h, off_h, off_v,
                  cols * cell_w + (cols + 1) * off_h, rows * cell_h + (rows + 1) * off_v, by_column)


def fit_columns(scenes, off_h, off_v, view_w, view_h):
    """The column count that draws the graphs largest in a view of view_w x view_h (any unit)."""
    n = len(scenes)
    best, best_scale = 1, -1.0
    for c in range(1, max(n, 1) + 1):
        lay = arrange(scenes, c, math.ceil(n / c) if n else 1, off_h, off_v)
        s = min(view_w / lay.width, view_h / lay.height)
        if s > best_scale + 1e-9:
            best, best_scale = c, s
    return best


def make_layout(scenes, settings, view_w, view_h):
    """The layout for the board settings ({'mode', 'cols', 'rows', 'h_offset_mm', 'v_offset_mm'}) and the
    scale in view units per mm. Grid takes the columns from the settings; every other mode (Fit, and Free,
    which exports as Fit) picks them."""
    off_h, off_v = settings["h_offset_mm"], settings["v_offset_mm"]
    if settings["mode"] != "grid":
        cols = fit_columns(scenes, off_h, off_v, view_w, view_h)
        lay = arrange(scenes, cols, math.ceil(len(scenes) / cols) if scenes else 1, off_h, off_v)
        return lay, min(view_w / lay.width, view_h / lay.height)
    cols, rows = settings["cols"], settings["rows"]
    lay = arrange(scenes, cols, rows, off_h, off_v, by_column=cols > rows)
    if lay.rows > lay.cols:
        scale = view_w / lay.width
    elif lay.cols > lay.rows:
        scale = view_h / lay.height
    else:
        scale = min(view_w / lay.width, view_h / lay.height)
    return lay, scale


def view_geometry(scenes, settings, view_w, view_h, scroll=(0.0, 0.0), top=0.0):
    """Layout, scale and origin in a view of view_w x view_h px. `top` px at the top stay free for the tabs.
    The content is centered on an axis that does not scroll. `scroll` is the offset in px of one that does."""
    avail_h = max(view_h - top, 1.0)
    lay, scale = make_layout(scenes, settings, max(view_w, 1.0), avail_h)
    cw, ch = lay.width * scale, lay.height * scale
    sx, sy = cw > view_w + 1e-6, ch > avail_h + 1e-6
    x = -min(max(scroll[0], 0.0), cw - view_w) if sx else (view_w - cw) / 2
    y = top - min(max(scroll[1], 0.0), ch - avail_h) if sy else top + (avail_h - ch) / 2
    return Geometry(lay, scale, QPointF(x, y), QSizeF(cw, ch), sx, sy)


def panel_letter(index):
    """'(a)' for 0, '(b)' for 1 ... '(z)' for 25, then '(aa)', '(ab)' ..."""
    out, n = "", index
    while True:
        out = chr(ord("a") + n % 26) + out
        n = n // 26 - 1
        if n < 0:
            return f"({out})"


def card_scale(natural_w, natural_h, size):
    """The scale of a card resized to `size` (w, h) mm: the graph keeps its aspect, so the smaller ratio wins.
    Cards stay between MIN_CARD_MM on the short side and MAX_CARD_SCALE times the natural size."""
    if size is None or natural_w <= 0 or natural_h <= 0:
        return 1.0
    s = min(size[0] / natural_w, size[1] / natural_h)
    return min(max(s, MIN_CARD_MM / min(natural_w, natural_h)), MAX_CARD_SCALE)


def free_layout(scenes, positions, off_h, off_v, sizes=None):
    """A layout whose cards sit at `positions` {graph_id: (x, y)} in mm, the top-left corner of the card. A graph
    without a position stays where the Fit arrangement puts it. `sizes` {graph_id: (w, h)} in mm resizes cards:
    the graph is drawn scaled to the card. Free layouts have no cells."""
    sizes = sizes or {}
    cols = fit_columns(scenes, off_h, off_v, *FREE_FIT_VIEW)
    base = arrange(scenes, cols, math.ceil(len(scenes) / cols) if scenes else 1, off_h, off_v)
    placements = []
    for pl in base.placements:
        x, y = positions.get(pl.graph_id, (pl.card.x(), pl.card.y()))
        s = card_scale(pl.card.width(), pl.card.height(), sizes.get(pl.graph_id))
        card = QRectF(x, y, pl.card.width() * s, pl.card.height() * s)
        box = QRectF(x + (pl.box.x() - pl.card.x()) * s, y + (pl.box.y() - pl.card.y()) * s,
                     pl.box.width() * s, pl.box.height() * s)
        origin = QPointF(x - (pl.card.x() - pl.origin.x()) * s, y - (pl.card.y() - pl.origin.y()) * s)
        placements.append(replace(pl, cell=card, box=box, card=card, origin=origin, scale=s))
    right = max((pl.card.right() for pl in placements), default=0.0)
    bottom = max((pl.card.bottom() for pl in placements), default=0.0)
    return replace(base, placements=placements, cells=[], width=right, height=bottom)


def free_geometry(layout, scale, origin):
    """The Geometry of a Free layout: `scale` view px per mm, `origin` the view position of board (0, 0)."""
    return Geometry(layout, scale, QPointF(origin), QSizeF(layout.width * scale, layout.height * scale))


def draw_layout(p, layout, scenes, k, origin, letters=False, transparent=False):
    """Draw every placed graph, cropped to its card. k is device units per mm, origin the device position of
    board (0, 0). `scenes` maps graph_id to Scene. letters: write (a), (b), (c) at the top-left of each card.
    transparent: leave the page backgrounds unpainted."""
    for pl in layout.placements:
        scene = scenes[pl.graph_id]
        card = QRectF(origin.x() + pl.card.x() * k, origin.y() + pl.card.y() * k,
                      pl.card.width() * k, pl.card.height() * k)
        page = QRectF(origin.x() + pl.origin.x() * k, origin.y() + pl.origin.y() * k,
                      scene.page_w / PT_PER_MM * k * pl.scale, scene.page_h / PT_PER_MM * k * pl.scale)
        p.save()
        p.setClipRect(card, Qt.IntersectClip)
        draw_scene(scene, p, page, transparent=transparent)
        p.restore()
    if letters:
        p.save()
        font = QFont(p.font())
        font.setBold(True)
        font.setPixelSize(max(round(LETTER_MM * k), 1))
        p.setFont(font)
        p.setPen(QColor("#000000"))
        for pl in layout.placements:
            inset = LETTER_INSET_MM * k
            rect = QRectF(origin.x() + pl.card.x() * k + inset, origin.y() + pl.card.y() * k + inset,
                          LETTER_MM * 4 * k, LETTER_MM * 1.6 * k)
            p.drawText(rect, Qt.AlignLeft | Qt.AlignTop, panel_letter(pl.index))
        p.restore()


def figure_bounds(layout):
    """The area of a Figure in mm: the occupied cells, each grown by half of the gap."""
    if not layout.placements:
        return QRectF(0, 0, layout.width, layout.height)
    rect = QRectF()
    for pl in layout.placements:
        rect = rect.united(layout.expanded(pl.cell))
    return rect


def figure_size(layout, width_mm=0.0):
    """(width, height) in mm of the exported Figure. width_mm 0 keeps the actual size of the graphs."""
    bounds = figure_bounds(layout)
    if width_mm and width_mm > 0:
        return float(width_mm), bounds.height() * width_mm / bounds.width()
    return bounds.width(), bounds.height()


def _paint_figure(layout, scenes, bounds, letters, transparent=False):
    def paint(p, rect):
        k = rect.width() / bounds.width()
        if not transparent:
            p.fillRect(rect, QColor("#FFFFFF"))
        draw_layout(p, layout, scenes, k, QPointF(-bounds.x() * k, -bounds.y() * k), letters, transparent)
    return paint


def figure_image(layout, scenes, dpi=300, width_mm=0.0, letters=False):
    """Render the Figure into a white-background QImage at `dpi`."""
    bounds = figure_bounds(layout)
    w_mm, h_mm = figure_size(layout, width_mm)
    return paint_image((w_mm * PT_PER_MM, h_mm * PT_PER_MM), dpi, _paint_figure(layout, scenes, bounds, letters))


def export_figure(layout, scenes, path, fmt=None, dpi=300, width_mm=0.0, letters=False, transparent=False):
    """Write the layout as png, tif, jpg, svg or pdf. Returns (path, width_mm, height_mm). The background is
    white, or transparent when `transparent` is set (not for JPG); tabs, numbers and empty cells are not drawn;
    panel letters only when `letters` is set."""
    path = Path(path)
    fmt = (fmt or path.suffix.lstrip(".")).lower()
    fmt = FORMAT_ALIASES.get(fmt, fmt)
    if fmt not in FIGURE_FORMATS:
        raise ValueError(f"unknown figure format: {fmt!r}")
    bounds = figure_bounds(layout)
    w_mm, h_mm = figure_size(layout, width_mm)
    clear = is_transparent(fmt, transparent)
    write_painted(path, fmt, (w_mm * PT_PER_MM, h_mm * PT_PER_MM), dpi,
                  _paint_figure(layout, scenes, bounds, letters, clear), title="Figure", transparent=clear)
    return path, w_mm, h_mm