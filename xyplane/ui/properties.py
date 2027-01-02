"""The Properties panel of a graph tab. It edits one target at a time (Plot frame, an axis, the legend, a series
or an annotation). FormatButtons (Copy graph format and Paste) lives in the page bar of the graph tab.

The panel talks to its editor (xyplane.ui.graph.GraphEditor) through: editor.graph, editor.scene, editor.target,
editor.targets(), editor.select(target), editor.set_value(path, value, text), editor.edit(text, fn, key),
editor.project and the signals selection_changed and changed.

To add a section, add a (name, builder) pair in PropertiesPanel._section_builders. A builder gets one _Section and
fills it with its row helpers (num, text, check, combo, color, info, button, note, heading, num_grid, row, add).
Every section sits in one column that is never wider than the panel."""

import copy

import numpy as np
from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QFrame, QGridLayout, QHBoxLayout, QLabel, QLayout, QMenu, QPushButton, QScrollArea, QSizePolicy,
    QStyledItemDelegate, QToolButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget, QWidgetAction,
)

from xyplane.plot import color_scale
from xyplane.plot import layout as plot_layout
from xyplane.plot import scale as axis_scale
from xyplane.plot import settings as st
from xyplane.plot.data import ColumnIndex, resolve
from xyplane.model import legend_text
from xyplane.plot.render import _draw_markers, _pen
from xyplane.plot import kinds as plot_kinds
from xyplane.plot.kinds import three_d
from xyplane.plot.statistical import is_stat_kind
from xyplane.ui import theme
from xyplane.ui.color_picker import COLOR_PRESETS, ColorPalette, ColorPicker, preset_colors
from xyplane.ui.kit import (
    SEMIBOLD, CheckBox, Dropdown, Lbl, NumberField, Popover, PropertyRow, SectionGrid, SectionTitle, SegmentedButton,
    StackedField, TextField, box_icon_button, keep_panel_edge, push_button,
)
from xyplane.ui.kit import PlotTile as KitPlotTile, fit_text
from xyplane.ui.picker import CATEGORIES, PLOT_TYPES, PlotTile, PlotType, icon_for, plot_settings, unavailable_reason

NAME_WIDTH = 84

DASH_LABELS = {"solid": "Solid", "dash": "Dash", "dot": "Dot", "dashdot": "Dash-dot", "dashdotdot": "Dash-dot-dot",
               "shortdash": "Short dash", "shortdot": "Short dot", "shortdashdot": "Short dash-dot"}
SERIES_DASH_LABELS = {"solid": "Solid", "dash": "Dash", "dot": "Dot", "dashdot": "Dash-dot", "longdash": "Long dash"}
MARKER_LABELS = {"square": "Square", "circle": "Circle", "triangle_up": "Up triangle", "triangle_down": "Down triangle",
                 "diamond": "Diamond"}
MARKER_FILL_LABELS = {"solid": "Solid", "light": "Light", "white": "White", "none": "None"}
FILL_PATTERN_LABELS = {
    "none": "None",
    "horiz": "Horizontal",
    "vert": "Vertical",
    "diag_right": "Diagonal",
    "diag_left": "Back diagonal",
    "grid": "Grid",
    "diag_cross": "Diagonal cross",
    "dots": "Dots",
}
ERR_STYLE_LABELS = {"bars": "Bars", "band": "Band"}
ERR_DIR_LABELS = {"both": "Plus and minus", "plus": "Plus", "minus": "Minus"}
ERR_COLOR_LABELS = {"series": "Series color", "black": "Black"}
USE_ALL_TIP = "Drop the value set on this series and use the All series value"
# The style keys behind each section of a series. They decide whether the section says "Set on this series."
SERIES_KEYS = {
    "Error bars": tuple(k for k in ("err_show", "err_style", "err_dir", "err_cap", "err_width", "err_color")),
    "Symbol": ("marker", "markersize", "marker_fill", "marker_pattern", "marker_color"),
    "Line": ("linewidth", "dash"),
    "Drop lines": ("drop_to", "drop_width", "drop_dash"),
    "Fill": ("opacity", "fill_pattern"),
    "Columns": ("bar_width", "bar_dir", "stack"),
    "Border": ("border_color", "border_width", "border_dash"),
    "Color": ("color", "marker_color"),
}
BAR_DIR_LABELS = {"vertical": "Vertical (Column)", "horizontal": "Horizontal (Bar)"}
# Kinds that draw a line in the series color beside the symbols, so the symbols can have a color of their own.
LINE_AND_SYMBOL_KINDS = ("line+symbol", "drop_lines")
SYMBOL_COLOR_LABELS = {"series": "Series color"}
BORDER_COLOR_LABELS = {"black": "Black", "series": "Series color", "none": "None"}
DROP_TO_LABELS = {"x": "X axis", "y": "Y axis", "both": "Both axes"}
PLACE_LABELS = {"inside_top_left": "Inside top left", "inside_top_right": "Inside top right",
                "inside_bottom_right": "Inside bottom right", "outside_left": "Outside left",
                "outside_right": "Outside right", "free": "Where dragged"}
SCALE_LABELS = {"linear": "Linear", "log10": "Log10"}
TICK_DIR_LABELS = {"in": "In", "out": "Out", "both": "Both"}
LABEL_FORMAT_LABELS = {
    "decimal": "Decimal",
    "scientific": "Scientific",
    "engineering": "Engineering",
    "thousands": "Thousands",
}


def _type_reason(ptype, columns):
    """Why a plot type tile is dimmed, or "". A type this graph can draw already needs only what it needs
    beyond X and Y: a second Y or a Label column."""
    if ptype.kind in st.KINDS and ptype.needs not in ("y2", "label"):
        return ""
    return unavailable_reason(ptype, columns)


def annotation_path(settings, ann_id, *tail):
    """Settings path of the annotation with this id, or None. A missing id never falls back to another
    annotation, so a stale edit cannot change the wrong one."""
    anns = settings.get("annotations", [])
    idx = next((n for n, a in enumerate(anns) if a.get("id") == ann_id), None)
    return None if idx is None else ("annotations", idx) + tuple(tail)


class FlowLayout(QLayout):
    """Lays widgets out left to right and starts a new line when the next one does not fit, so a narrow
    window shows every field on more lines instead of cutting them."""

    def __init__(self, parent=None, margins=(0, 0, 0, 0), spacing=6):
        super().__init__(parent)
        self._items = []
        self.setContentsMargins(*margins)
        self._gap = spacing

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index):
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._place(QRect(0, 0, width, 0), dry=True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._place(rect, dry=False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self._items:
            if not item.isEmpty():
                size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        return size + QSize(m.left() + m.right(), m.top() + m.bottom())

    def _place(self, rect, dry):
        m = self.contentsMargins()
        area = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x, y, line_h = area.x(), area.y(), 0
        for item in self._items:
            if item.isEmpty():
                continue
            hint = item.sizeHint()
            if x > area.x() and x + hint.width() > area.right() + 1:
                x, y, line_h = area.x(), y + line_h + self._gap, 0
            if not dry:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x += hint.width() + self._gap
            line_h = max(line_h, hint.height())
        return y + line_h - rect.y() + m.bottom()


class ElidedLabel(QLabel):
    """A one line label that cuts its text with "…" instead of asking for more room, so a long name never
    widens the panel."""

    def __init__(self, text="", color=theme.INK, px=0, fill=False, parent=None):
        super().__init__(text, parent)
        self._color = color
        self._px = px
        # The size hint is the full text, the minimum is 0: the label takes what the row leaves and cuts the rest.
        # `fill` makes it the last to get room, so the fields beside it keep their size when the row is short.
        self.setSizePolicy(QSizePolicy.Ignored if fill else QSizePolicy.Preferred, QSizePolicy.Preferred)

    def _paint_font(self):
        font = QFont(self.font())
        if self._px:
            font.setPixelSize(self._px)
        return font

    def sizeHint(self):
        return QSize(QFontMetrics(self._paint_font()).horizontalAdvance(self.text()), self.fontMetrics().height() + 4)

    def minimumSizeHint(self):
        return QSize(0, self.sizeHint().height())

    def paintEvent(self, event):
        p = QPainter(self)
        font = self._paint_font()
        p.setFont(font)
        p.setPen(QColor(self._color))
        shown = fit_text(QFontMetrics(font), self.text(), self.width())
        p.drawText(self.rect(), Qt.AlignVCenter | Qt.AlignLeft, shown)


def chevron_icon(direction):
    """A 2 px chevron in the ink color for the boxed arrow buttons. `direction` is left, right, up or down."""
    pix = QPixmap(32, 32)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor(theme.INK), 3.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    points = {
        "left": ((20, 8), (12, 16), (20, 24)), "right": ((12, 8), (20, 16), (12, 24)),
        "up": ((8, 20), (16, 12), (24, 20)), "down": ((8, 12), (16, 20), (24, 12)),
    }[direction]
    path = QPainterPath(QPointF(*points[0]))
    for x, y in points[1:]:
        path.lineTo(x, y)
    p.drawPath(path)
    p.end()
    return QIcon(pix)


def _arrow_button(direction, tip):
    button = box_icon_button(chevron_icon(direction), tip)
    button.setAccessibleName(tip)
    return button


class _Clipboard:
    """Copied graph format and copied series style. Two separate stores, shared by all graph tabs."""

    def __init__(self):
        self.graph_format = None
        self.graph_source = ""
        self.series_style = None
        self.series_kind = None

    def clear(self):
        self.__init__()


clipboard = _Clipboard()


def copy_graph_format(editor, scope):
    clipboard.graph_format = st.extract_format(editor.graph.settings, scope)
    clipboard.graph_source = editor.graph.name


def paste_graph_format(editor):
    if clipboard.graph_format is None:
        return False
    fmt = copy.deepcopy(clipboard.graph_format)
    editor.edit("Paste graph format", lambda s: st.apply_format(s, fmt))
    return True


class FormatButtons(QWidget):
    """Copy graph format (Style or All) and Paste for one graph editor. `editor` may change, as in the Overview,
    where the buttons follow the selected graph."""

    def __init__(self, editor=None):
        super().__init__()
        self.editor = editor
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.copy_seg = SegmentedButton(["Style", "All"], mode="press", equal=True)
        self.copy_seg.setAccessibleName("Copy graph format")
        self.copy_seg.setToolTip("Copy the format of this graph: Style only, or All but data")
        self.copy_seg.setFixedWidth(self.copy_seg.sizeHint().width())
        self.copy_seg.activated.connect(lambda i: self.copy_format("style" if i == 0 else "all"))
        row.addWidget(self.copy_seg)
        self.paste = push_button("Paste", height=26, pad=4)
        self.paste.setFixedWidth(60)
        self.paste.setAccessibleName("Paste graph format")
        self.paste.clicked.connect(self.paste_format)
        row.addWidget(self.paste)
        # A short row shows one "Format" button with the same three actions in a menu instead of the three buttons.
        self.menu_button = push_button("Format", height=26, pad=10, tip="Copy or paste the graph format")
        self.menu_button.setAccessibleName("Graph format")
        self.menu = QMenu(self.menu_button)
        self.menu.addAction("Copy Style", lambda: self.copy_format("style"))
        self.menu.addAction("Copy All", lambda: self.copy_format("all"))
        self.paste_action = self.menu.addAction("Paste", self.paste_format)
        self.menu_button.clicked.connect(
            lambda: self.menu.popup(self.menu_button.mapToGlobal(self.menu_button.rect().bottomLeft())))
        row.addWidget(self.menu_button)
        self._wide = self.copy_seg.width() + 6 + 60
        self.set_compact(False)
        self.update_paste()

    def width_for(self, compact):
        return self.menu_button.sizeHint().width() if compact else self._wide

    def set_compact(self, compact):
        self.copy_seg.setVisible(not compact)
        self.paste.setVisible(not compact)
        self.menu_button.setVisible(compact)
        self.setFixedWidth(self.width_for(compact))

    def copy_format(self, scope):
        copy_graph_format(self.editor, scope)
        self.editor.main_window.status_message(f"Copied graph format ({scope})")
        self.update_paste()

    def paste_format(self):
        if paste_graph_format(self.editor):
            self.editor.main_window.status_message("Pasted graph format")

    def update_paste(self):
        has = clipboard.graph_format is not None
        self.paste.setEnabled(has)
        self.paste_action.setEnabled(has)
        if has:
            scope = "Style only" if clipboard.graph_format["scope"] == "style" else "All but data"
            self.paste.set_tip(f"{scope} from {clipboard.graph_source}")
        else:
            self.paste.set_tip("Copy a graph format first")

    def showEvent(self, event):
        # Another tab may have copied a format while this one was hidden.
        super().showEvent(event)
        self.update_paste()


def copy_series_style(editor, index):
    s = editor.graph.settings["series"][index]
    clipboard.series_style = copy.deepcopy(s.get("style") or {})
    clipboard.series_kind = s.get("kind")


def paste_series_style(editor, index):
    if clipboard.series_style is None:
        return False
    style, kind = copy.deepcopy(clipboard.series_style), clipboard.series_kind

    def fn(settings):
        s = settings["series"][index]
        s["style"] = style
        if kind:
            s["kind"] = kind
    editor.edit("Paste series style", fn)
    return True


def _swatch(color, size=14):
    pix = QPixmap(size, size)
    pix.fill(QColor(color))
    return QIcon(pix)


class ColorButton(QToolButton):
    """A swatch button. Its menu shows the preset rows and the honeycomb; Custom opens the free picker
    (square, hue bar and hex field) in a popover below the button."""

    def __init__(self, on_change, parent=None, compact=False):
        super().__init__(parent)
        self._color = "#000000"
        self._on_change = on_change
        self._popover = None
        self.setPopupMode(QToolButton.InstantPopup)
        self.setToolButtonStyle(Qt.ToolButtonIconOnly if compact else Qt.ToolButtonTextBesideIcon)
        self.setFixedHeight(26)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        if compact:
            self.setFixedWidth(36)
        self.setStyleSheet("QToolButton { border: 1px solid %s; border-radius: 4px; padding: 0 8px;"
                           " text-align: left; background: #FFFFFF; } QToolButton::menu-indicator { image: none; }" % theme.LINE2)
        menu = QMenu(self)
        panel = QWidget(menu)
        panel.setFixedWidth(280)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        self._palette = ColorPalette(free=False)
        self._palette.picked.connect(self._pick_from_menu)
        layout.addWidget(self._palette)
        custom_btn = push_button("Custom…", height=24)
        custom_btn.clicked.connect(self._open_custom)
        layout.addWidget(custom_btn)
        action = QWidgetAction(menu)
        action.setDefaultWidget(panel)
        menu.addAction(action)
        self._panel = panel
        self.setMenu(menu)

    def _pick_from_menu(self, color):
        self.menu().close()
        self._pick(color)

    def _open_custom(self):
        self.menu().close()
        self._custom()

    def color(self):
        return self._color

    def set_color(self, color):
        self._color = color
        self.setIcon(_swatch(color))
        self.setText(color.upper())
        self._palette.set_color(color)

    def _pick(self, color):
        self.set_color(color)
        self._on_change(color)

    def _custom(self):
        popover = Popover(self)
        picker = ColorPicker()
        picker.set_color(self._color)
        picker.picked.connect(self._pick)
        popover.body_layout.addWidget(picker)
        popover.popup_below(self, width=240)
        self._popover = popover


class _FrameMinimap(QWidget):
    """Interactive page minimap showing the plot frame and allowing drag-repositioning in mm."""

    def __init__(self, editor, parent=None):
        super().__init__(parent)
        self.editor = editor
        self._drag = None
        self.setFixedHeight(110)
        self.setCursor(Qt.OpenHandCursor)
        self.setAccessibleName("Frame minimap")

    def _geom(self):
        s = self.editor.graph.settings
        d_pg, d_fr = st.DEFAULTS["page"], st.DEFAULTS["frame"]
        pw = float(st.get_path(s, ("page", "width_mm"), d_pg["width_mm"]))
        ph = float(st.get_path(s, ("page", "height_mm"), d_pg["height_mm"]))
        fl = float(st.get_path(s, ("frame", "left_mm"), d_fr["left_mm"]))
        ft = float(st.get_path(s, ("frame", "top_mm"), d_fr["top_mm"]))
        fw = float(st.get_path(s, ("frame", "width_mm"), d_fr["width_mm"]))
        fh = float(st.get_path(s, ("frame", "height_mm"), d_fr["height_mm"]))
        pad = 8.0
        avail_w = max(10.0, self.width() - 2 * pad)
        avail_h = max(10.0, self.height() - 2 * pad)
        scale = min(avail_w / max(pw, 1.0), avail_h / max(ph, 1.0))
        ox = (self.width() - pw * scale) / 2.0
        oy = (self.height() - ph * scale) / 2.0
        page_rect = QRectF(ox, oy, pw * scale, ph * scale)
        frame_rect = QRectF(ox + fl * scale, oy + ft * scale, fw * scale, fh * scale)
        return pw, ph, fl, ft, fw, fh, scale, page_rect, frame_rect

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        _, _, _, _, _, _, _, page_rect, frame_rect = self._geom()
        p.fillRect(self.rect(), QColor(theme.PANEL))
        p.setPen(QPen(QColor(theme.LINE2), 1.0))
        p.setBrush(QColor("#FFFFFF"))
        p.drawRect(page_rect)
        p.setClipRect(page_rect)
        p.setPen(QPen(QColor(theme.ACCENT), 1.5))
        p.setBrush(QColor(theme.ACCENT_BG))
        p.drawRect(frame_rect)
        p.end()

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        _, _, fl, ft, _, _, _, _, frame_rect = self._geom()
        if frame_rect.contains(event.position()):
            self._drag = (event.position(), fl, ft)
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self._drag is None:
            return
        start_pos, fl0, ft0 = self._drag
        pw, ph, _, _, fw, fh, scale, _, _ = self._geom()
        delta = event.position() - start_pos
        new_l = round(min(max(0.0, fl0 + delta.x() / scale), max(0.0, pw - fw)), 2)
        new_t = round(min(max(0.0, ft0 + delta.y() / scale), max(0.0, ph - fh)), 2)

        def fn(settings):
            st.set_path(settings, ("frame", "left_mm"), new_l)
            st.set_path(settings, ("frame", "top_mm"), new_t)

        self.editor.edit("Move frame", fn, key=("move", "frame"))

    def mouseReleaseEvent(self, _event):
        self._drag = None
        self.setCursor(Qt.OpenHandCursor)


class _RatioBox(QWidget):
    """The plot frame drawn as a box of its current ratio. Arrows on its right and bottom edge change the
    width or the height by one step."""

    HEIGHT = 136
    MARGIN = 8
    ARROW = 22
    GAP = 6

    def __init__(self, on_arrow, parent=None):
        super().__init__(parent)
        self._ratio = 1.0
        self.setFixedHeight(self.HEIGHT)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.arrows = {}
        for name, direction, dw, dh in (("Narrower", "left", -1, 0), ("Wider", "right", 1, 0),
                                        ("Shorter", "up", 0, -1), ("Taller", "down", 0, 1)):
            button = _arrow_button(direction, name)
            button.setParent(self)
            button.clicked.connect(lambda _=False, dw=dw, dh=dh: on_arrow(dw, dh))
            self.arrows[name] = button

    def set_ratio(self, ratio):
        self._ratio = max(ratio, 1e-6)
        self._place()
        self.update()

    def box(self):
        """The frame preview in widget pixels."""
        room = self.MARGIN + self.ARROW + 2 * self.GAP
        area = QRectF(self.MARGIN, self.MARGIN, max(10, self.width() - self.MARGIN - room),
                      max(10, self.height() - self.MARGIN - room))
        if area.width() / area.height() > self._ratio:
            h, w = area.height(), area.height() * self._ratio
        else:
            w, h = area.width(), area.width() / self._ratio
        return QRectF(area.left() + (area.width() - w) / 2, area.top() + (area.height() - h) / 2, w, h)

    def _place(self):
        box, a, g = self.box(), self.ARROW, self.GAP
        cx, cy = box.center().x(), box.center().y()
        spots = {"Narrower": (box.right() + g, cy - a - 1), "Wider": (box.right() + g, cy + 1),
                 "Shorter": (cx - a - 1, box.bottom() + g), "Taller": (cx + 1, box.bottom() + g)}
        for name, (x, y) in spots.items():
            self.arrows[name].move(round(x), round(y))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(theme.LINE), 1))
        p.setBrush(QColor(theme.PANEL))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 4, 4)
        box = self.box()
        p.setPen(QPen(QColor(theme.INK), 1.5))
        p.setBrush(QColor(theme.WORK))
        p.drawRect(box)
        font = QFont(self.font())
        font.setPixelSize(11)
        p.setFont(font)
        p.setPen(QColor(theme.TEXT2))
        p.drawText(box.adjusted(5, 2, -2, -2), Qt.AlignTop | Qt.AlignLeft, f"{self._ratio:.2f} : 1")


class _Sample(QWidget):
    """A small picture of one list entry. `paint(painter, rect)` draws it."""

    def __init__(self, paint, parent=None):
        super().__init__(parent)
        self._paint = paint
        self.setFixedSize(30, 20)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        self._paint(p, QRectF(self.rect()).adjusted(4, 2, -4, -2))


class _PresetButton(QToolButton):
    """A color preset as one button: its name and its colors side by side. It is checked while it is in use."""

    HEIGHT = 30
    NAME_WIDTH = 56

    def __init__(self, name, colors, parent=None, name_width=NAME_WIDTH):
        super().__init__(parent)
        self._name = name
        self._name_width = name_width
        self._colors = list(colors)
        self.setCheckable(True)
        self.setAutoExclusive(False)
        self.setFixedHeight(self.HEIGHT)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(name)
        self.setToolTip(f"{name}: {len(colors)} colors")

    def set_colors(self, colors):
        self._colors = list(colors)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        box = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(QColor(theme.ACCENT if self.isChecked() else theme.LINE2), 1))
        p.setBrush(QColor(theme.ACCENT_BG if self.isChecked() else (theme.WORK if self.underMouse() else "#FFFFFF")))
        p.drawRoundedRect(box, 4, 4)
        font = QFont(self.font())
        font.setPixelSize(11)
        font.setWeight(SEMIBOLD if self.isChecked() else QFont.Weight.Normal)
        p.setFont(font)
        p.setPen(QColor(theme.INK))
        p.drawText(QRectF(8, 0, self._name_width, self.height()), Qt.AlignVCenter | Qt.AlignLeft, self._name)
        left = 8 + self._name_width
        cell = max((self.width() - left - 8) / max(len(self._colors), 1), 1.0)
        p.setPen(Qt.NoPen)
        for n, color in enumerate(self._colors):
            p.setBrush(QColor(color))
            p.drawRect(QRectF(left + n * cell, 8, max(cell - 1, 1), self.height() - 16))


class _Section(QWidget):
    """One section: rows of a name column and a field, top to bottom. Every row has a loader that reads the
    settings again when the graph changes."""

    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.loaders = []
        self.rows = []
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(8)

    def load(self):
        for fn in self.loaders:
            fn()

    def add(self, widget, loader=None, align=None):
        """Put a widget on a row of its own and run its loader."""
        self.body.addWidget(widget, 0, align) if align is not None else self.body.addWidget(widget)
        if loader is not None:
            self.loaders.append(loader)
            loader()
        return widget

    def row(self, label, field, loader=None):
        """A name column and a field on one row."""
        field.setMinimumWidth(40)
        self.rows.append((label, field))
        self.add(PropertyRow(label, field, name_width=NAME_WIDTH), loader)
        return field

    _add = row

    def field(self, label):
        """The field of the first row with this name."""
        return next(field for name, field in self.rows if name == label)

    def num(self, label, get, put, lo, hi, step=1.0, dec=2, suffix=""):
        w = self._number(lo, hi, step, dec, suffix)

        def load():
            w.blockSignals(True)
            w.setValue(get())
            w.blockSignals(False)
        w.valueChanged.connect(lambda v: put(float(v) if dec else int(v)))
        self.row(label, w, load)
        return w

    @staticmethod
    def _number(lo, hi, step, dec, suffix):
        w = NumberField(unit=suffix.strip(), minimum=lo, maximum=hi, step=step, decimals=dec)
        w.setMinimumWidth(40)
        return w

    def num_grid(self, items, cols=2):
        """Numbers in equal columns, each with its name above it. `items` are tuples of the arguments of num()."""
        host = QWidget()
        grid = QGridLayout(host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(6)
        loaders = []
        for n, (label, get, put, lo, hi, step, dec, suffix) in enumerate(items):
            w = self._number(lo, hi, step, dec, suffix)
            w.valueChanged.connect(lambda v, put=put, dec=dec: put(float(v) if dec else int(v)))
            grid.addWidget(StackedField(label, w, gap=3), n // cols, n % cols)
            self.rows.append((label, w))

            def load(w=w, get=get):
                w.blockSignals(True)
                w.setValue(get())
                w.blockSignals(False)
            loaders.append(load)
        for c in range(cols):
            grid.setColumnStretch(c, 1)
        self.add(host, lambda: [fn() for fn in loaders])
        return host

    def text(self, label, get, put, placeholder=""):
        w = TextField(placeholder=placeholder)

        def load():
            if not w.hasFocus():
                w.setText(get())
        w.editingFinished.connect(lambda: put(w.text()))
        self.row(label, w, load)
        return w

    def check(self, label, get, put, caption=""):
        w = CheckBox(caption)

        def load():
            w.blockSignals(True)
            w.setChecked(bool(get()))
            w.blockSignals(False)
        w.toggled.connect(lambda v: put(bool(v)))
        self.row(label, w, load)
        w.setMinimumWidth(0)
        return w

    def combo(self, label, items, get, put):
        w = Dropdown()
        for value, text in items:
            w.addItem(text, value)

        def load():
            w.blockSignals(True)
            value = get()
            i = w.findData(value)
            if i < 0 and value is not None:
                # A value a file holds but the list does not offer stays visible instead of turning into the first item.
                w.addItem(str(value).replace("_", " ").capitalize(), value)
                i = w.count() - 1
            w.setCurrentIndex(max(i, 0))
            w.blockSignals(False)
        w.currentIndexChanged.connect(lambda i: put(w.itemData(i)))
        self.row(label, w, load)
        return w

    def segment(self, label, items, get, put):
        """One box of segments. `items` are (value, text) pairs."""
        w = SegmentedButton([text for _, text in items], equal=True)
        values = [value for value, _ in items]

        def load():
            w.blockSignals(True)
            value = get()
            w.setCurrentIndex(values.index(value) if value in values else 0)
            w.blockSignals(False)
        w.currentChanged.connect(lambda i: put(values[i]))
        self.row(label, w, load)
        return w

    def color(self, label, get, put):
        w = ColorButton(put)
        self.row(label, w, lambda: w.set_color(get()))
        return w

    def color_choice(self, label, items, get, put, drawn):
        """A color that is one of a few named choices or any other color: a list with a swatch button beside it.
        `get` gives the word or the hex color, and `drawn` the color on the graph. A color picked with the swatch
        shows in the list as Custom."""
        host = QWidget()
        layout = QHBoxLayout(host)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        combo = Dropdown()
        for value, text in items:
            combo.addItem(text, value)
        button = ColorButton(put, compact=True)
        button.setAccessibleName(f"Custom {label.lower()}")
        layout.addWidget(combo, 1)
        layout.addWidget(button)

        def load():
            combo.blockSignals(True)
            value = get()
            if combo.count() > len(items):
                combo.removeItem(len(items))
            if combo.findData(value) < 0:
                combo.addItem("Custom", value)
            combo.setCurrentIndex(combo.findData(value))
            combo.blockSignals(False)
            button.set_color(drawn())
        combo.currentIndexChanged.connect(lambda i: put(combo.itemData(i)))
        self.add(PropertyRow(label, host, name_width=NAME_WIDTH), load)
        self.rows += [(label, combo), (f"Custom {label.lower()}", button)]
        return combo

    def info(self, label, get):
        w = ElidedLabel()
        self.row(label, w, lambda: w.setText(str(get())))
        return w

    def button(self, text, on_click):
        w = push_button(text, height=26)
        w.clicked.connect(lambda: on_click())
        self.add(w, align=Qt.AlignLeft)
        return w

    def note(self, text):
        w = Lbl(text)
        w.setWordWrap(True)
        self.add(w)
        return w

    def heading(self, text):
        # The same small upper case title as COLUMN and VALUES in the sheet Properties.
        w = SectionTitle(text)
        self.add(w)
        return w


class SeriesList(QTreeWidget):
    """The series of a graph with a check each: clearing a check hides the series, setting it shows it again.
    With several layers the series sit under their layer."""

    MAX_ROWS = 6

    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.setAccessibleName("Shown on graph")
        self.setColumnCount(2)
        self.setHeaderHidden(True)
        self.setSelectionMode(QAbstractItemView.NoSelection)
        self.setFocusPolicy(Qt.NoFocus)
        self.setIndentation(16)
        self.setObjectName("SeriesList")
        self.setStyleSheet(f"QTreeWidget#SeriesList {{ border: 1px solid {theme.LINE2}; border-radius: 4px; }}")
        self._key = None
        self._in_change = False
        self._pending = None
        self.itemChanged.connect(self._on_changed)

    def load(self, rows, grouped):
        """`rows` lists (series index, Y column short name, label, layer, hidden)."""
        if self._in_change:
            # Qt still uses the changed item after itemChanged returns, so the rebuild waits until then.
            if self._pending is None:
                QTimer.singleShot(0, self, self._load_pending)
            self._pending = (rows, grouped)
            return
        key = (tuple(rows), grouped)
        if key == self._key:
            return
        self._key = key
        self.blockSignals(True)
        self.clear()
        layers = {}
        for index, short, label, layer, hidden in rows:
            parent = self
            if grouped:
                parent = layers.get(layer)
                if parent is None:
                    parent = layers[layer] = QTreeWidgetItem(self, [f"Layer {layer + 1}"])
                    parent.setFlags(Qt.ItemIsEnabled)
                    parent.setFirstColumnSpanned(True)
            # The short name comes first, as in the sheet header, so two series with the same label differ.
            item = QTreeWidgetItem(parent, [short, label if label != short else ""])
            item.setData(0, Qt.UserRole, index)
            item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            item.setCheckState(0, Qt.Unchecked if hidden else Qt.Checked)
            item.setForeground(0, QColor(theme.TEXT2))
            if hidden:
                item.setForeground(1, QColor(theme.TEXT2))
        self.setRootIsDecorated(grouped)
        self.expandAll()
        self.resizeColumnToContents(0)
        self.blockSignals(False)
        shown = len(rows) + len(layers)
        self.setFixedHeight(min(shown, self.MAX_ROWS) * self.sizeHintForRow(0) + 2 if shown else 0)

    def _load_pending(self):
        pending, self._pending = self._pending, None
        if pending is not None:
            self.load(*pending)

    def _on_changed(self, item, _column):
        index = item.data(0, Qt.UserRole)
        if index is not None:
            self._in_change = True
            try:
                self.editor.set_series_hidden(index, item.checkState(0) == Qt.Unchecked)
            finally:
                self._in_change = False


_INDENT_ROLE = Qt.UserRole + 1


class _GroupedListDelegate(QStyledItemDelegate):
    """Draws the Selection list rows: a layer heading in semibold gray, the rows under it indented. The style
    sheet of the list sets the row font, so the text is drawn here instead of through the item roles."""

    INDENT = 12
    PAD = 8

    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        option.text = ""

    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        heading = not (index.flags() & Qt.ItemIsEnabled)
        font = QFont(option.font)
        # The closed box shows the pick in semibold; in the open list only the headings are.
        font.setWeight(SEMIBOLD if heading else QFont.Normal)
        rect = option.rect.adjusted(self.PAD + self.INDENT * int(index.data(_INDENT_ROLE) or 0), 0, -self.PAD, 0)
        painter.save()
        painter.setFont(font)
        painter.setPen(QColor(theme.TEXT2 if heading else theme.INK))
        text = QFontMetrics(font).elidedText(str(index.data() or ""), Qt.ElideRight, rect.width())
        painter.drawText(rect, Qt.AlignVCenter | Qt.AlignLeft, text)
        painter.restore()


class PropertiesPanel(QWidget):
    """The widget shown in the PROPERTIES panel for one graph tab."""

    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self._sections = []
        self._built_for = None
        self._last_section = {}
        self._point_n = 1
        self._targets = []
        self._rows = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        top = QFrame()
        top.setObjectName("PropertiesTop")
        top.setStyleSheet(f"QFrame#PropertiesTop {{ border: 0; border-bottom: 1px solid {theme.LINE}; }}")
        top_layout = QVBoxLayout(top)
        top_layout.setContentsMargins(14, 12, 14, 10)
        top_layout.setSpacing(6)
        self.selection = Dropdown()
        self.selection.setAccessibleName("Selection")
        font = QFont(self.selection.font())
        font.setWeight(SEMIBOLD)
        self.selection.setFont(font)
        self.selection.setItemDelegate(_GroupedListDelegate(self.selection))
        self.selection.currentIndexChanged.connect(self._on_selection_picked)
        # What the graph shows comes first; Selection below picks what the sections edit.
        self.series_list = SeriesList(editor)
        self.series_field = StackedField("Shown on graph", self.series_list)
        top_layout.addWidget(self.series_field)
        top_layout.addWidget(StackedField("Selection", self.selection))
        self.path = ElidedLabel(color=theme.TEXT2, px=11)
        top_layout.addWidget(self.path)
        self.chips = SectionGrid()
        self.chips.currentChanged.connect(self._show_section)
        top_layout.addWidget(self.chips)
        outer.addWidget(top)

        host = QWidget()
        # Ignored keeps a wide row from widening the scrolled page past the panel.
        host.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self._body = QVBoxLayout(host)
        self._body.setSpacing(10)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(host)
        outer.addWidget(scroll, 1)
        # The fields keep the right edge of the Selection box above, with or without the scroll bar.
        keep_panel_edge(scroll, self._body, top=4, bottom=14)

        editor.selection_changed.connect(self.refresh)
        editor.changed.connect(self.refresh)
        self.refresh()

    # Selection and sections

    def _on_selection_picked(self, index):
        target = self._rows[index] if 0 <= index < len(self._rows) else None
        if target is not None:
            self.editor.select(self._targets[target][1])

    def _selection_rows(self, targets):
        """[(text, target number or None for a layer heading)]. With several layers the axes and series sit
        under a heading per layer, as in the list above; the frame, legend and All series come first."""
        layer_of = {}
        for n, (_, t) in enumerate(targets):
            if t[0] == "axis":
                layer_of[n] = st.split_axis(t[1])[0]
            elif t[0] == "series":
                layer_of[n] = self._layer_of_series(self.editor.graph.settings["series"][t[1]])
        layers = sorted(set(layer_of.values()))
        if len(layers) < 2:
            return [(label, n) for n, (label, _) in enumerate(targets)]
        rows = [(label, n) for n, (label, t) in enumerate(targets) if t[0] in ("frame", "legend", "all_series")]
        for layer in layers:
            rows.append((f"Layer {layer + 1}", None))
            rows += [(targets[n][0], n) for n in layer_of if layer_of[n] == layer]
        rows += [(label, n) for n, (label, t) in enumerate(targets)
                 if n not in layer_of and t[0] not in ("frame", "legend", "all_series")]
        return rows

    def refresh(self, *_):
        ed = self.editor
        targets = ed.targets()
        if targets != self._targets:
            self._targets = targets
            self._rows = [n for _, n in self._selection_rows(targets)]
            self.selection.blockSignals(True)
            self.selection.clear()
            under = False
            for row, (label, target) in enumerate(self._selection_rows(targets)):
                self.selection.addItem(label)
                item = self.selection.model().item(row)
                if target is None:
                    item.setFlags(Qt.NoItemFlags)
                    under = True
                elif under and self._targets[target][1][0] in ("axis", "series"):
                    item.setData(1, _INDENT_ROLE)
                else:
                    under = False
            self.selection.blockSignals(False)
        self._load_series_list(targets)
        current = next((n for n, (_, t) in enumerate(self._targets) if t == ed.target), None)
        i = self._rows.index(current) if current is not None and current in self._rows else -1
        if i != self.selection.currentIndex():
            self.selection.blockSignals(True)
            self.selection.setCurrentIndex(i)
            self.selection.blockSignals(False)
        key = self._structure_key()
        if key != self._built_for:
            self._rebuild(key)
        else:
            for sec in self._sections:
                sec[1].load()
        self.path.setText(self._path_text())

    def _path_text(self):
        """Where the selection lives: layer, then book and sheet for a series."""
        ed = self.editor
        t = ed.target
        if t[0] == "page":
            return ed.graph.name
        if t[0] == "frame":
            return f"{ed.graph.name} › Layer 1"
        if t[0] == "all_series":
            names = [s.get("name") or s.get("y", "") for s in ed.graph.settings.get("series", [])
                     if st.in_view(ed.graph.settings, s)]
            return "Layer 1 › " + ", ".join(names)
        if t[0] == "series":
            ser = ed.graph.settings["series"][t[1]]
            book, sheet = resolve(ser, ed.project)[:2]
            book_name = book.name if book is not None else ser.get("book", "")
            sheet_name = sheet.name if sheet is not None else ser.get("sheet", "")
            parts = [f"Layer {self._layer_of_series(ser) + 1}", book_name, sheet_name]
            if self._current_section() == "Points":
                parts.append(f"Point {self._point_n}")
            return " › ".join(parts)
        if t[0] == "axis":
            return f"Layer {st.split_axis(t[1])[0] + 1}"
        return "Layer 1"

    def _load_series_list(self, targets):
        series = self.editor.graph.settings.get("series", [])
        labels = {t[1]: label.split(": ", 1)[-1] for label, t in targets if t[0] == "series"}
        index = ColumnIndex(self.editor.project)
        rows = []
        for i, s in enumerate(series):
            if st.in_view(self.editor.graph.settings, s):
                ycol = resolve(s, self.editor.project, index)[3]
                short = ycol.name if ycol is not None else s.get("y", "")
                rows.append((i, short, labels.get(i, s.get("name") or short), self._layer_of_series(s),
                             bool(s.get("hidden"))))
        self.series_list.load(rows, len({r[3] for r in rows}) > 1)
        self.series_field.setVisible(bool(rows))

    def _layer_of_series(self, ser):
        """The layer a series is drawn on: 0 unless the graph has a layout."""
        return int(ser.get("layer", 0) or 0) if st.active_layout(self.editor.graph.settings) else 0

    def _current_section(self):
        return self._last_section.get(self.editor.target[0])

    def _structure_key(self):
        t = self.editor.target
        kind = None
        all_s = self.editor.graph.settings.get("all_series") or {}
        if t[0] == "series":
            ser = self.editor.graph.settings["series"][t[1]]
            kind = st.canon_kind(ser.get("kind") or all_s.get("kind"))
        elif t[0] == "all_series":
            # The sections follow what the series draw, so a new plot type adds or drops sections.
            kind = tuple(sorted({st.canon_kind(s.get("kind") or all_s.get("kind"))
                                 for s in self.editor.graph.settings.get("series", [])
                                 if st.in_view(self.editor.graph.settings, s)}))
        elif t[0] == "frame":
            # A registered kind adds its own sections to the Frame.
            kind = self._registered_kind()
        layout = st.active_layout(self.editor.graph.settings)
        # The layout decides which axes follow another axis and which sections the Frame has.
        frame = (self._is_surface(), self._colors_by_height(), tuple(self._color_slots().items())) \
            if t[0] == "frame" else ()
        return (t, kind, layout["kind"] if layout else None, frame)

    def _registered_kind(self):
        spec = self.editor.graph.settings.get("stat_plot")
        return plot_kinds.get(spec.get("kind")) if isinstance(spec, dict) else None

    def _is_surface(self):
        """The 3D Surface is a statistical kind that no kind module registers, so the Frame adds its section here."""
        spec = self.editor.graph.settings.get("stat_plot")
        return isinstance(spec, dict) and spec.get("kind") == "surface"

    def _color_slots(self):
        """{element key: label} of the elements of a statistical graph whose color can be picked."""
        scene = self.editor.scene
        data = scene.statistical if scene is not None else None
        return {key: slot[0] for key, slot in data.slots.items()} if data is not None else {}

    def _colors_by_height(self):
        """True when something in the graph takes its color from a height, so a color scale has an effect."""
        settings = self.editor.graph.settings
        spec = settings.get("stat_plot")
        if isinstance(spec, dict):
            registered = plot_kinds.get(spec.get("kind"))
            if registered is None:
                return spec.get("kind") in ("contour", "surface")
            # Most 3D kinds color by height only when a check of theirs says so.
            options = plot_kinds.read_options(spec, registered.options, registered.rows)
            return registered.color_scale and options.get("color_by_height", options.get("color_by_length", True))
        styles = [s.get("style") for _, s in self._layer0()] + [(settings.get("all_series") or {}).get("style")]
        return any(isinstance(style, dict) and style.get("color_by") for style in styles)

    def _rebuild(self, key):
        target, kind = key[:2]
        self._built_for = key
        self.setUpdatesEnabled(False)
        try:
            while self._body.count():
                item = self._body.takeAt(0)
                if item.widget() is not None:
                    item.widget().hide()
                    item.widget().deleteLater()
            self._sections = []
            for name, build in self._section_builders(target, kind):
                sec = _Section(self.editor)
                build(sec)
                sec.hide()
                self._body.addWidget(sec)
                self._sections.append((name, sec))
            self._body.addStretch(1)
            names = [n for n, _ in self._sections]
            self.chips.set_labels(names)
            want = self._last_section.get(target[0] if target[0] != "axis" else "axis")
            self._show_section(names.index(want) if want in names else 0)
        finally:
            self.setUpdatesEnabled(True)

    def _show_section(self, index):
        if not self._sections:
            return
        for n, (_, sec) in enumerate(self._sections):
            sec.setVisible(n == index)
        self.chips.set_current(index)
        kind = self.editor.target[0]
        self._last_section[kind] = self._sections[index][0]
        self._sections[index][1].load()
        self.path.setText(self._path_text())

    def section_names(self):
        return [n for n, _ in self._sections]

    def show_section(self, name):
        self._show_section(self.section_names().index(name))

    def section(self, name):
        return dict(self._sections)[name]

    def _section_builders(self, target, kind):
        k = target[0]
        if k == "page":
            return [("Page", self._page)]
        if k == "frame":
            out = [("Frame", self._frame), ("Position", self._position)]
            if st.active_layout(self.editor.graph.settings):
                out.append(("Layout", self._layout))
            if kind is not None and kind.sections is not None:
                out += list(kind.sections(self.editor))
            elif self._is_surface():
                out.append(("3D Surface", lambda s: three_d.view_rows(s, self.editor)))
            if self._color_slots():
                out.append(("Colors", self._stat_colors))
            if self._colors_by_height():
                out.append(("Color scale", self._color_scale))
            return out
        if k == "axis":
            ax = target[1]
            out = [("Scale", lambda s: self._axis_scale(s, ax)), ("Title", lambda s: self._axis_title(s, ax)),
                   ("Ticks", lambda s: self._axis_ticks(s, ax)), ("Labels", lambda s: self._axis_labels(s, ax))]
            if st.split_axis(ax)[1] in ("x", "y"):
                out.append(("Grid", lambda s: self._axis_grid(s, ax)))
            return out
        if k == "legend":
            return [("Legend", self._legend), ("Items", self._legend_items)]
        if k == "all_series":
            kinds = set(kind or ())
            out = [("Series", self._all_series_list), ("Plot type", self._all_series_type), ("Color", self._all_series_color)]
            if kinds & set(st.SYMBOL_KINDS):
                out.append(("Symbol", self._all_series_symbol))
            if kinds & set(st.LINE_KINDS):
                out.append(("Line", self._all_series_line))
            if "drop_lines" in kinds:
                out.append(("Drop lines", self._all_series_drop))
            if kinds & set(st.COLUMN_KINDS):
                out.append(("Columns", self._all_series_columns))
                out.append(("Border", self._all_series_border))
            if kinds & set(st.FILL_KINDS):
                out.append(("Fill", self._all_series_fill))
            if not kinds or kinds - set(st.NO_ERROR_KINDS):
                out.append(("Error bars", self._all_series_errors))
            return out
        if k == "series":
            i = target[1]
            out = [("Data", lambda s: self._series_data(s, i)), ("Plot type", lambda s: self._series_type(s, i))]
            if kind not in st.NO_ERROR_KINDS:
                out.append(("Error bars", lambda s: self._series_errors(s, i)))
            if kind in st.SYMBOL_KINDS:
                out.append(("Symbol", lambda s: self._series_symbol(s, i)))
            if kind in st.LINE_KINDS:
                out.append(("Line", lambda s: self._series_line(s, i)))
            if kind == "drop_lines":
                out.append(("Drop lines", lambda s: self._series_drop(s, i)))
            if kind in st.COLUMN_KINDS or kind in st.FILL_KINDS:
                out.append(("Fill", lambda s: self._series_fill(s, i)))
            if kind in st.COLUMN_KINDS:
                out.append(("Columns", lambda s: self._series_columns(s, i)))
                out.append(("Border", lambda s: self._series_border(s, i)))
            out.append(("Color", lambda s: self._series_color(s, i)))
            out.append(("Points", lambda s: self._series_points(s, i)))
            return out
        if k == "annot":
            ann = next((a for a in self.editor.graph.settings.get("annotations", []) if a.get("id") == target[1]), None)
            return self._annotation_sections(ann["type"] if ann else "text", target[1])
        return []

    # Field helpers

    def _get(self, path, default):
        if path is None:
            return default
        v = st.get_path(self.editor.graph.settings, path, None)
        return default if v is None else v

    def _put(self, path, text, key=None):
        return lambda v: self.editor.set_value(path, v, text, key)

    def _num(self, s, label, path, default, lo, hi, step=1.0, dec=2, suffix="", text=None):
        return s.num(label, lambda: self._get(path, default), self._put(path, text or f"Change {label.lower()}"),
                     lo, hi, step, dec, suffix)

    def _chk(self, s, label, path, default, text=None, caption=""):
        return s.check(label, lambda: self._get(path, default), self._put(path, text or f"Change {label.lower()}"),
                       caption)

    def _clr(self, s, label, path, default, text=None):
        return s.color(label, lambda: self._get(path, default), self._put(path, text or f"Change {label.lower()}"))

    def _cmb(self, s, label, items, path, default, text=None):
        return s.combo(label, items, lambda: self._get(path, default), self._put(path, text or f"Change {label.lower()}"))

    # Page, frame

    def _page(self, s):
        d = st.DEFAULTS["page"]
        self._num(s, "Width", ("page", "width_mm"), d["width_mm"], 20, 2000, 1, 2, " mm")
        self._num(s, "Height", ("page", "height_mm"), d["height_mm"], 20, 2000, 1, 2, " mm")
        self._clr(s, "Background", ("page", "background"), d["background"])

    def _stat_colors(self, s):
        """The color of each element of a statistical graph, and the color sets that go to them in order."""
        ed = self.editor
        slots = self._color_slots()
        path = ("stat_plot", "colors")

        def slot(key):
            return ed.scene.statistical.slots.get(key) if ed.scene is not None and ed.scene.statistical else None
        for key, label in slots.items():
            s.color(label, lambda key=key: (slot(key) or ("", "", "#000000"))[2],
                    self._put((*path, key), f"Change {label} color"))
        if len(slots) == 1:
            s.button("Automatic color", lambda: ed.set_value(path, st.DELETE, "Reset color"))
            return
        s.heading("Color sets")
        s.note("The colors go to the elements in order.")
        s.presets = []

        def pick(name):
            colors = preset_colors(name)
            value = st.DELETE if name == "Default" else {k: colors[n % len(colors)] for n, k in enumerate(slots)}
            # Not set_value: it joins quick changes of one value, and each color set is an Undo step of its own.
            ed.edit("Change colors", lambda settings: st.set_path(settings, path, value))
        for name, colors in COLOR_PRESETS:
            button = _PresetButton(name, colors)
            button.clicked.connect(lambda _=False, name=name: pick(name))
            s.add(button)
            s.presets.append((name, button))

        def load():
            current = self._get(path, None) or None
            for name, button in s.presets:
                colors = preset_colors(name)
                button.setChecked(current is None if name == "Default" else
                                  current == {k: colors[n % len(colors)] for n, k in enumerate(slots)})
        s.loaders.append(load)
        load()

    def _color_scale(self, s):
        """The colors of heights. The scales show from the lowest height to the highest."""
        d = st.DEFAULTS["color_scale"]
        path = ("color_scale", "map")
        s.note("Low values take the color on the left and high values the color on the right.")
        s.scales = []
        for name, label in color_scale.LABELS.items():
            button = _PresetButton(label, color_scale.sample(name, 24), name_width=100)
            button.setToolTip(label)
            button.clicked.connect(lambda _=False, name=name: self.editor.edit(
                "Change color scale", lambda settings: st.set_path(settings, path, name)))
            s.add(button)
            s.scales.append((name, button))

        def load():
            reverse = self._get(("color_scale", "reverse"), d["reverse"])
            for name, button in s.scales:
                button.set_colors(color_scale.sample(name, 24, reverse))
                button.setChecked(self._get(path, d["map"]) == name)
        s.loaders.append(load)
        load()
        self._chk(s, "Direction", ("color_scale", "reverse"), d["reverse"], "Reverse color scale", "Reverse")

    def _frame_geometry(self):
        ed = self.editor
        d_fr, d_pg = st.DEFAULTS["frame"], st.DEFAULTS["page"]
        fl = self._get(("frame", "left_mm"), d_fr["left_mm"])
        ft = self._get(("frame", "top_mm"), d_fr["top_mm"])
        fw = self._get(("frame", "width_mm"), d_fr["width_mm"])
        fh = self._get(("frame", "height_mm"), d_fr["height_mm"])
        pw = self._get(("page", "width_mm"), d_pg["width_mm"])
        ph = self._get(("page", "height_mm"), d_pg["height_mm"])
        extra_l = extra_r = extra_t = extra_b = 0.0
        if ed.scene is not None:
            f_pt = ed.scene.frame
            content = f_pt
            for ax in ed.scene.axes.values():
                content = content.united(ax.bounds)
            extra_l = max(0.0, (f_pt.left() - content.left()) / st.PT_PER_MM)
            extra_r = max(0.0, (content.right() - f_pt.right()) / st.PT_PER_MM)
            extra_t = max(0.0, (f_pt.top() - content.top()) / st.PT_PER_MM)
            extra_b = max(0.0, (content.bottom() - f_pt.bottom()) / st.PT_PER_MM)
        margins = (fl - extra_l, pw - (fl + fw + extra_r), ft - extra_t, ph - (ft + fh + extra_b))
        return margins, (extra_l, extra_r, extra_t, extra_b), (fl, ft, fw, fh), (pw, ph)

    def _resize_frame(self, new_w, new_h, text):
        d_fr, d_pg = st.DEFAULTS["frame"], st.DEFAULTS["page"]
        old_w = self._get(("frame", "width_mm"), d_fr["width_mm"])
        old_h = self._get(("frame", "height_mm"), d_fr["height_mm"])
        pw = self._get(("page", "width_mm"), d_pg["width_mm"])
        ph = self._get(("page", "height_mm"), d_pg["height_mm"])
        new_w = round(max(10.0, min(2000.0, new_w)), 2)
        new_h = round(max(10.0, min(2000.0, new_h)), 2)

        def fn(settings):
            st.set_path(settings, ("frame", "width_mm"), new_w)
            st.set_path(settings, ("frame", "height_mm"), new_h)
            st.set_path(settings, ("page", "width_mm"), round(max(20.0, pw + (new_w - old_w)), 2))
            st.set_path(settings, ("page", "height_mm"), round(max(20.0, ph + (new_h - old_h)), 2))

        self.editor.edit(text, fn)

    def _frame(self, s):
        d = st.DEFAULTS["frame"]
        self._num(s, "Line width", ("frame", "line_width"), d["line_width"], 0, 10, 0.5, 2, " pt")
        self._clr(s, "Color", ("frame", "color"), d["color"], "Change line color")

        sides = QWidget()
        side_grid = QGridLayout(sides)
        side_grid.setContentsMargins(0, 0, 0, 0)
        side_grid.setHorizontalSpacing(8)
        side_grid.setVerticalSpacing(4)
        side_boxes = []
        for n, (ax, label) in enumerate((("y", "Left"), ("top", "Top"), ("right", "Right"), ("x", "Bottom"))):
            path = ("layers", 0, f"{ax}_line")
            box = CheckBox(label)
            box.toggled.connect(lambda v, put=self._put(path, f"Show {label.lower()} side"): put(bool(v)))
            side_grid.addWidget(box, n // 2, n % 2)
            side_boxes.append((box, path))

        def load_sides():
            for box, path in side_boxes:
                box.blockSignals(True)
                box.setChecked(bool(self._get(path, True)))
                box.blockSignals(False)
        s.row("Sides", sides, load_sides)

        s.heading("Aspect ratio (width : height)")
        ratio_row = QWidget()
        rl = QHBoxLayout(ratio_row)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(4)
        rw = NumberField(minimum=0.2, maximum=5.0, step=0.1, decimals=2)
        rh = NumberField(minimum=0.2, maximum=5.0, step=0.1, decimals=2)
        rw.setAccessibleName("Ratio, width part")
        rh.setAccessibleName("Ratio, height part")
        rw.setMinimumWidth(30)
        rh.setMinimumWidth(30)
        set_btn = push_button("Set", height=26, pad=6, tip="Change the height to this ratio")
        rl.addWidget(rw, 1)
        rl.addWidget(Lbl(":"))
        rl.addWidget(rh, 1)
        rl.addWidget(set_btn)

        def load_ratio():
            w = self._get(("frame", "width_mm"), d["width_mm"])
            h = self._get(("frame", "height_mm"), d["height_mm"])
            for box in (rw, rh):
                box.blockSignals(True)
            rw.setValue(round(w / max(h, 1e-6), 2))
            rh.setValue(1.0)
            for box in (rw, rh):
                box.blockSignals(False)

        def apply_ratio(*_):
            ratio = min(max(rw.value() / max(rh.value(), 1e-6), 0.2), 5.0)
            w = self._get(("frame", "width_mm"), d["width_mm"])
            self._resize_frame(w, w / ratio, "Set aspect ratio")

        set_btn.clicked.connect(apply_ratio)
        rw.valueChanged.connect(apply_ratio)
        rh.valueChanged.connect(apply_ratio)
        # The heading names this row; without a name column the two boxes keep their digits at the narrowest panel.
        s.add(ratio_row, load_ratio)

        def arrow(dw, dh):
            self._resize_frame(self._get(("frame", "width_mm"), d["width_mm"]) + 2.0 * dw,
                               self._get(("frame", "height_mm"), d["height_mm"]) + 2.0 * dh, "Resize frame")

        ratio_box = _RatioBox(arrow)
        size_note = Lbl()
        size_note.setWordWrap(True)

        def load_box():
            w = self._get(("frame", "width_mm"), d["width_mm"])
            h = self._get(("frame", "height_mm"), d["height_mm"])
            ratio_box.set_ratio(w / max(h, 1e-6))
            size_note.setText(f"{w:.2f} × {h:.2f} mm. Each arrow changes the width or height by 2 mm. "
                              "The margins stay the same, so the page grows or shrinks with the graph.")
        s.add(ratio_box, load_box)
        s.add(size_note)
        s.button("Reset size", lambda: self._resize_frame(d["width_mm"], d["height_mm"], "Reset frame size"))

    def _position(self, s):
        d = st.DEFAULTS["frame"]
        minimap = _FrameMinimap(self.editor)
        s.add(minimap, minimap.update)
        s.note("Drag the box, or use the arrows and alignment below.")

        def shift(dx, dy):
            fl = self._get(("frame", "left_mm"), d["left_mm"])
            ft = self._get(("frame", "top_mm"), d["top_mm"])

            def fn(settings):
                st.set_path(settings, ("frame", "left_mm"), round(fl + dx, 2))
                st.set_path(settings, ("frame", "top_mm"), round(ft + dy, 2))

            self.editor.edit("Move frame", fn)

        move_row = QWidget()
        ml = QHBoxLayout(move_row)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(4)
        for name, direction, dx, dy in (("Move left", "left", -1.0, 0.0), ("Move up", "up", 0.0, -1.0),
                                        ("Move down", "down", 0.0, 1.0), ("Move right", "right", 1.0, 0.0)):
            b = _arrow_button(direction, name)
            b.clicked.connect(lambda _=False, dx=dx, dy=dy: shift(dx, dy))
            ml.addWidget(b)
        ml.addStretch(1)
        s.row("Move 1 mm", move_row)

        def align_h(mode):
            (m_l, m_r, _, _), (ex_l, ex_r, _, _), (_, _, fw, _), (pw, _) = self._frame_geometry()
            if mode == "left":
                fl = ex_l
            elif mode == "right":
                fl = pw - ex_r - fw
            else:
                fl = (m_l + m_r) / 2 + ex_l
            self.editor.set_value(("frame", "left_mm"), round(fl, 2), f"Align frame {mode}")

        def align_v(mode):
            (_, _, m_t, m_b), (_, _, ex_t, ex_b), (_, ft_cur, _, fh), (_, ph) = self._frame_geometry()
            if mode == "top":
                ft = ex_t
            elif mode == "bottom":
                ft = ph - ex_b - fh
            else:
                ft = (m_t + m_b) / 2 + ex_t
            self.editor.set_value(("frame", "top_mm"), round(ft, 2), f"Align frame {mode}")

        modes_h, modes_v = ("left", "center", "right"), ("top", "middle", "bottom")
        align_h_seg = SegmentedButton([m.title() for m in modes_h], mode="press", equal=True)
        align_h_seg.setAccessibleName("Align horizontally")
        align_h_seg.activated.connect(lambda i: align_h(modes_h[i]))
        s.add(StackedField("Align horizontally", align_h_seg))
        align_v_seg = SegmentedButton([m.title() for m in modes_v], mode="press", equal=True)
        align_v_seg.setAccessibleName("Align vertically")
        align_v_seg.activated.connect(lambda i: align_v(modes_v[i]))
        s.add(StackedField("Align vertically", align_v_seg))

        s.num_grid([(label, lambda key=key: self._get(("frame", key), d[key]),
                     self._put(("frame", key), f"Change {label.lower()}"),
                     1 if key.startswith(("w", "h")) else -500, 2000, 1, 2, "mm")
                    for label, key in (("Left", "left_mm"), ("Top", "top_mm"), ("Width", "width_mm"),
                                       ("Height", "height_mm"))])

        def set_margin(side, val):
            (m_l, m_r, m_t, m_b), _, (fl, ft, _, _), (pw, ph) = self._frame_geometry()

            def fn(settings):
                if side == "left":
                    delta = val - m_l
                    st.set_path(settings, ("frame", "left_mm"), round(fl + delta, 2))
                    st.set_path(settings, ("page", "width_mm"), round(max(20.0, pw + delta), 2))
                elif side == "right":
                    delta = val - m_r
                    st.set_path(settings, ("page", "width_mm"), round(max(20.0, pw + delta), 2))
                elif side == "top":
                    delta = val - m_t
                    st.set_path(settings, ("frame", "top_mm"), round(ft + delta, 2))
                    st.set_path(settings, ("page", "height_mm"), round(max(20.0, ph + delta), 2))
                else:
                    delta = val - m_b
                    st.set_path(settings, ("page", "height_mm"), round(max(20.0, ph + delta), 2))

            self.editor.edit(f"Change {side} margin", fn)

        def reset_margins():
            _, (ex_l, ex_r, ex_t, ex_b), (_, _, fw, fh), _ = self._frame_geometry()

            def fn(settings):
                st.set_path(settings, ("frame", "left_mm"), round(30.57 + ex_l, 2))
                st.set_path(settings, ("frame", "top_mm"), round(17.78 + ex_t, 2))
                st.set_path(settings, ("page", "width_mm"), round(61.14 + ex_l + fw + ex_r, 2))
                st.set_path(settings, ("page", "height_mm"), round(35.56 + ex_t + fh + ex_b, 2))

            self.editor.edit("Reset margins", fn)

        def reset_position():
            (m_l, m_r, m_t, m_b), (ex_l, _, ex_t, _), _, _ = self._frame_geometry()

            def fn(settings):
                st.set_path(settings, ("frame", "left_mm"), round((m_l + m_r) / 2 + ex_l, 2))
                st.set_path(settings, ("frame", "top_mm"), round((m_t + m_b) / 2 + ex_t, 2))

            self.editor.edit("Reset frame position", fn)

        s.button("Reset position", reset_position)
        s.heading("Margins")
        s.num_grid([(label, lambda idx=idx: round(self._frame_geometry()[0][idx], 2),
                     lambda v, side=side: set_margin(side, v), 0.0, 500.0, 1.0, 2, "mm")
                    for label, idx, side in (("Left", 0, "left"), ("Top", 2, "top"), ("Right", 1, "right"),
                                             ("Bottom", 3, "bottom"))])
        s.note("Space between the page edge and the tick labels or titles. The page size follows.")
        s.button("Reset margins", reset_margins)

    # Axes

    def _lp(self, ax, key):
        """Settings path of an axis option: layer n of "y2" is 1, its options are stored as `y_<key>`."""
        layer, base = st.split_axis(ax)
        return ("layers", layer, f"{base}_{key}")

    def _label_default(self, ax):
        layer, base = st.split_axis(ax)
        settings = self.editor.graph.settings
        layout = st.active_layout(settings)
        return plot_layout.label_default(layout, plot_layout.layer_count(settings, layout) if layout else 1, layer, base)

    def _axis_scale(self, s, ax):
        ed = self.editor
        statistical = ed.scene.statistical
        base = st.split_axis(ax)[1]
        if statistical and (statistical.probability or statistical.cumulative is not None and ax == "right"):
            if statistical.probability:
                s.note("Weibull probability paper uses logarithmic time and cumulative probability.")
            else:
                s.note("The cumulative percentage runs from 0 to 100.")
            s.button("Rescale", lambda: ed.rescale(ax if ax in ("x", "y") else "both"))
            return
        if base in ("top", "right"):
            s.note(f"This axis follows the {'X' if base == 'top' else 'Y'} axis.")
            return
        linked = ed.scene.axes[ax].link if ax in ed.scene.axes else ""
        if linked:
            s.note(f"This axis follows the {st.axis_label(linked)}.")
            s.button("Rescale", lambda: ed.rescale(base))
            return
        scene_axis = lambda: ed.scene.axes[ax]

        def put_range(lo=None, hi=None):
            a = scene_axis()
            new = [a.lo if lo is None else lo, a.hi if hi is None else hi]
            if axis_scale.valid_range(new, a.scale):
                ed.set_value(self._lp(ax, "range"), new, "Change axis range", key=("range", ax))

        s.num("From", lambda: scene_axis().lo, lambda v: put_range(lo=v), -1e300, 1e300, 1, 6)
        s.num("To", lambda: scene_axis().hi, lambda v: put_range(hi=v), -1e300, 1e300, 1, 6)
        step_path = self._lp(ax, "step")
        s.num("Step", lambda: self._get(step_path, 0.0) or scene_axis().ticks.step,
              lambda v: ed.set_value(step_path, v if v > 0 else st.DELETE, "Change tick step"), 0, 1e300, 1, 6)
        self._cmb(s, "Type", list(SCALE_LABELS.items()), self._lp(ax, "scale"), "linear", "Change axis scale")
        self._chk(s, "Reverse", self._lp(ax, "reverse"), False, "Reverse axis direction", "High to low")
        s.button("Rescale", lambda: ed.edit(
            "Rescale axis", lambda d: [st.set_path(d, self._lp(ax, k), st.DELETE) for k in ("range", "step")]))

    def _axis_title(self, s, ax):
        ed = self.editor
        path = self._lp(ax, "title")
        s.text("Text", lambda: self._get(path, ed.scene.axes[ax].title if ed.scene else ""),
               lambda v: ed.set_value(path, v, "Change axis title"), "Automatic")
        self._num(s, "Size", ("text", "title_pt"), st.DEFAULTS["text"]["title_pt"], 4, 100, 0.5, 1, " pt", "Change title size")
        s.color("Color",
                lambda: self._get(self._lp(ax, "title_color"), "") or self._axis_color(ax)
                or self._get(("text", "color"), st.DEFAULTS["text"]["color"]),
                self._put(self._lp(ax, "title_color"), "Change title color"))
        s.button("Automatic title", lambda: ed.set_value(path, st.DELETE, "Reset axis title"))

    def _axis_ticks(self, s, ax):
        lp = lambda key: self._lp(ax, key)
        self._chk(s, "Axis line", lp("line"), True, "Show axis line", "Show")
        self._chk(s, "Ticks", lp("ticks"), True, "Show ticks", "Show")
        self._cmb(s, "Direction", list(TICK_DIR_LABELS.items()), lp("tick_dir"), "in", "Change tick direction")
        self._num(s, "Minor ticks", lp("minor"), 1, 0, 9, 1, 0, text="Change minor ticks")
        d = st.DEFAULTS["ticks"]
        self._num(s, "Major length", ("ticks", "major_pt"), d["major_pt"], 0, 40, 1, 1, " pt")
        self._num(s, "Minor length", ("ticks", "minor_pt"), d["minor_pt"], 0, 40, 1, 1, " pt")
        self._num(s, "Width", ("ticks", "width_pt"), d["width_pt"], 0, 10, 0.5, 2, " pt", "Change tick width")
        s.color("Color",
                lambda: self._get(lp("tick_color"), "") or self._axis_color(ax)
                or self._get(("frame", "color"), st.DEFAULTS["frame"]["color"]),
                self._put(lp("tick_color"), "Change tick color"))

    def _axis_color(self, ax):
        """The color of an axis that takes its series color (Double Y, Multiple Y Axes), or ''."""
        scene = self.editor.scene
        return scene.axes[ax].color if scene is not None and ax in scene.axes else ""

    def _axis_labels(self, s, ax):
        lp = lambda key: self._lp(ax, key)
        self._chk(s, "Show", lp("labels"), self._label_default(ax), "Show tick labels", "Labels")
        self._cmb(s, "Format", list(LABEL_FORMAT_LABELS.items()), lp("label_format"), "decimal", "Change label format")
        self._cmb(s, "Decimals", [(-1, "Auto")] + [(n, str(n)) for n in range(7)],
                  lp("label_decimals"), -1, "Change label decimals")
        self._num(s, "Size", ("text", "tick_pt"), st.DEFAULTS["text"]["tick_pt"], 4, 100, 0.5, 1, " pt", "Change label size")
        self._num(s, "Gap", ("ticks", "label_gap_pt"), st.DEFAULTS["ticks"]["label_gap_pt"], 0, 60, 1, 1, " pt")
        self._num(s, "Rotation", lp("label_rotation"), 0.0, -90.0, 90.0, 15.0, 0, " °", "Change label rotation")
        s.color("Color",
                lambda: self._get(lp("label_color"), "") or self._axis_color(ax)
                or self._get(("text", "color"), st.DEFAULTS["text"]["color"]),
                self._put(lp("label_color"), "Change label color"))
        self._chk(s, "Bold", lp("label_bold"), False, "Change label weight")
        self._chk(s, "Italic", lp("label_italic"), False, "Change label slant")

    def _axis_grid(self, s, ax):
        d = st.AXIS_DEFAULTS
        lp = lambda key: self._lp(ax, key)
        self._chk(s, "Major", lp("grid_major"), False, "Show major grid", "Show")
        self._clr(s, "Major color", lp("grid_major_color"), d["grid_major_color"])
        self._cmb(s, "Major style", list(DASH_LABELS.items()), lp("grid_major_dash"),
                  d["grid_major_dash"], "Change major grid style")
        self._num(s, "Major width", lp("grid_major_width"), d["grid_major_width"], 0.1, 10.0, 0.5, 2, " pt")
        self._chk(s, "Minor", lp("grid_minor"), False, "Show minor grid", "Show")
        self._clr(s, "Minor color", lp("grid_minor_color"), d["grid_minor_color"])
        self._cmb(s, "Minor style", list(DASH_LABELS.items()), lp("grid_minor_dash"),
                  d["grid_minor_dash"], "Change minor grid style")
        self._num(s, "Minor width", lp("grid_minor_width"), d["grid_minor_width"], 0.1, 10.0, 0.5, 2, " pt")

    # Legend

    def _legend(self, s):
        d = st.DEFAULTS["legend"]
        self._chk(s, "Show", ("legend", "show"), d["show"], "Show legend")
        self._cmb(s, "Place", list(PLACE_LABELS.items()), ("legend", "place"), d["place"], "Move legend")
        self._num(s, "Font size", ("legend", "font_pt"), d["font_pt"], 4, 100, 0.5, 1, " pt")
        self._clr(s, "Text color", ("legend", "text_color"), d["text_color"], "Change legend text color")
        self._num(s, "Frame width", ("legend", "line_width"), d["line_width"], 0, 10, 0.5, 2, " pt")
        self._clr(s, "Frame color", ("legend", "line_color"), d["line_color"], "Change legend frame color")
        self._chk(s, "Background", ("legend", "fill"), d["fill"], "Fill legend", "Fill")
        self._clr(s, "Fill color", ("legend", "fill_color"), d["fill_color"], "Change legend fill color")

    def _legend_items(self, s):
        ed = self.editor
        host = QWidget()
        rows_layout = QVBoxLayout(host)
        rows_layout.setContentsMargins(0, 0, 0, 0)
        rows_layout.setSpacing(6)
        s.add(host)
        prev_key = None

        def current_order(n):
            raw = [i for i in (self._get(("legend", "order"), []) or []) if isinstance(i, int) and 0 <= i < n]
            seen = set()
            out = []
            for idx in (*raw, *range(n)):
                if idx not in seen:
                    seen.add(idx)
                    out.append(idx)
            return out

        def toggle_hidden(idx, visible):
            def fn(settings):
                hidden = set(settings.get("legend", {}).get("hidden") or [])
                if visible:
                    hidden.discard(idx)
                else:
                    hidden.add(idx)
                if hidden:
                    st.set_path(settings, ("legend", "hidden"), sorted(hidden))
                else:
                    st.set_path(settings, ("legend", "hidden"), st.DELETE)
            ed.edit("Show legend item", fn)

        def move_item(pos, delta):
            n = len(ed.graph.settings.get("series", []))
            order = current_order(n)
            target = pos + delta
            if 0 <= target < n:
                order[pos], order[target] = order[target], order[pos]
                ed.set_value(("legend", "order"), order, "Reorder legend items")

        def reset_items():
            def fn(settings):
                st.set_path(settings, ("legend", "order"), st.DELETE)
                st.set_path(settings, ("legend", "hidden"), st.DELETE)
            ed.edit("Reset legend items", fn)

        def load():
            nonlocal prev_key
            series = ed.graph.settings.get("series", [])
            n = len(series)
            order = current_order(n)
            hidden = tuple(sorted(i for i in (self._get(("legend", "hidden"), []) or []) if isinstance(i, int)))
            key = (n, tuple(order), hidden)
            if key == prev_key:
                for row_w in host.findChildren(TextField):
                    if not row_w.hasFocus():
                        idx = row_w.property("series_index")
                        if idx is not None:
                            row_w.setText(self._get(("series", idx, "name"), ""))
                            row_w.setPlaceholderText(self._auto_name(idx))
                return
            prev_key = key
            while rows_layout.count():
                old = rows_layout.takeAt(0).widget()
                old.hide()
                old.deleteLater()
            if not n:
                rows_layout.addWidget(Lbl("No series.", parent=host))
                return
            for pos, idx in enumerate(order):
                row_w = QWidget(host)
                rl = QHBoxLayout(row_w)
                rl.setContentsMargins(0, 0, 0, 0)
                rl.setSpacing(4)
                chk = CheckBox(parent=row_w)
                chk.setChecked(idx not in hidden)
                chk.setAccessibleName(f"Show series {idx + 1} in legend")
                chk.toggled.connect(lambda v, idx=idx: toggle_hidden(idx, bool(v)))
                edit = TextField(parent=row_w)
                edit.setMinimumWidth(40)
                edit.setProperty("series_index", idx)
                edit.setPlaceholderText(self._auto_name(idx))
                edit.setText(self._get(("series", idx, "name"), ""))
                edit.editingFinished.connect(
                    lambda e=edit, idx=idx: ed.set_value(("series", idx, "name"), e.text().strip() or st.DELETE,
                                                         "Change legend text"))
                up = _arrow_button("up", f"Move series {idx + 1} up")
                up.setEnabled(pos > 0)
                up.clicked.connect(lambda _=False, pos=pos: move_item(pos, -1))
                down = _arrow_button("down", f"Move series {idx + 1} down")
                down.setEnabled(pos < n - 1)
                down.clicked.connect(lambda _=False, pos=pos: move_item(pos, 1))
                rl.addWidget(chk)
                rl.addWidget(edit, 1)
                rl.addWidget(up)
                rl.addWidget(down)
                rows_layout.addWidget(row_w)
            rst = push_button("Reset items", height=26)
            rst.clicked.connect(reset_items)
            rows_layout.addWidget(rst, 0, Qt.AlignLeft)

        s.loaders.append(load)
        load()

    def _auto_name(self, i):
        sc = self.editor.scene.series_by_index(i) if self.editor.scene else None
        return legend_text(sc.data.ycol) if sc else ""

    # Series

    def _series_path(self, i, *tail):
        return ("series", i) + tail

    def _series_style_default(self, i, key):
        s = self.editor.graph.settings["series"][i]
        return st.series_style(s, i, all_series=self.editor.graph.settings.get("all_series"))[key]

    def _style_num(self, s, label, i, key, lo, hi, step, dec, suffix=""):
        path = self._series_path(i, "style", key)
        s.num(label, lambda: self._series_style_default(i, key), self._put(path, f"Change {label.lower()}"),
              lo, hi, step, dec, suffix)

    def _style_combo(self, s, label, i, key, items):
        path = self._series_path(i, "style", key)
        s.combo(label, items, lambda: self._series_style_default(i, key), self._put(path, f"Change {label.lower()}"))

    def _layer0(self):
        """The series the graph draws: those of layer 0, or all of them when the graph has a layout."""
        settings = self.editor.graph.settings
        return [(i, s) for i, s in enumerate(settings.get("series", [])) if st.in_view(settings, s)]

    def _own_keys(self, i, keys):
        style = self.editor.graph.settings["series"][i].get("style")
        return isinstance(style, dict) and any(style.get(k) not in (None, "") for k in keys)

    def _kind_is_own(self, i):
        ser = self.editor.graph.settings["series"][i]
        all_kind = (self.editor.graph.settings.get("all_series") or {}).get("kind")
        return bool(ser.get("kind") and all_kind and st.canon_kind(ser["kind"]) != st.canon_kind(all_kind))

    def _use_all_for(self, indices, keys, text="Use All series"):
        """Drop the own values of these style keys on these series, so All series gives them again.
        The key "kind" gives back the plot type."""
        def fn(settings):
            all_kind = (settings.get("all_series") or {}).get("kind")
            for i in indices:
                ser = settings["series"][i]
                for k in keys:
                    if k == "kind":
                        if all_kind:
                            ser["kind"] = all_kind
                    elif isinstance(ser.get("style"), dict):
                        ser["style"].pop(k, None)
        return self.editor.edit(text, fn)

    def _own_bar(self, s, i, keys):
        """The first row of a series section: where its values come from, and a way back to All series."""
        host = QWidget()
        row = QHBoxLayout(host)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        text = ElidedLabel(color=theme.TEXT2, px=11, fill=True)
        button = push_button("Use All series", height=24, tip=USE_ALL_TIP)
        row.addWidget(text, 1)
        row.addWidget(button)
        button.clicked.connect(lambda: self._use_all_for([i], keys))

        def load():
            own = self._kind_is_own(i) if keys == ("kind",) else self._own_keys(i, keys)
            text.setText("Set on this series." if own else "From All series.")
            button.setVisible(own)
        s.add(host, load)
        return host

    # All series

    def _all_style_path(self, key):
        return ("all_series", "style", key)

    def _all_get(self, key, default):
        return self._get(self._all_style_path(key), default)

    def _all_num(self, s, label, key, default, lo, hi, step, dec, suffix=""):
        self._num(s, label, self._all_style_path(key), default, lo, hi, step, dec, suffix,
                  f"Change all series {label.lower()}")

    def _all_kind(self):
        all_s = self.editor.graph.settings.get("all_series") or {}
        series = [s for _, s in self._layer0()]
        return st.canon_kind(all_s.get("kind") or (series[0].get("kind") if series else None))

    def _all_series_list(self, s):
        ed = self.editor
        host = QWidget()
        rows = QVBoxLayout(host)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(0)
        s.add(host)
        previous = None
        every_key = ("kind",) + tuple(k for keys in SERIES_KEYS.values() for k in keys)

        def summary(i, ser):
            style = st.series_style(ser, i, all_series=ed.graph.settings.get("all_series"))
            kind = st.canon_kind(ser.get("kind") or (ed.graph.settings.get("all_series") or {}).get("kind"))
            parts = []
            if kind in st.SYMBOL_KINDS:
                parts.append(f"{MARKER_LABELS.get(style['marker'], style['marker'])} {style['markersize']:g} pt")
            if kind in st.LINE_KINDS:
                dash = "" if style["dash"] == "solid" else SERIES_DASH_LABELS[style["dash"]].lower() + " "
                parts.append(f"{dash}line {style['linewidth']:g} pt")
            if kind == "drop_lines":
                parts.append(f"drop to {DROP_TO_LABELS[style['drop_to']].lower()}")
            if kind in st.COLUMN_KINDS:
                parts.append(f"width {style['bar_width']:g}%")
            return st.KIND_LABELS[kind] + (" · " + ", ".join(parts) if parts else ""), style["color"]

        def source(ser):
            book, sheet, _, y, _ = resolve(ser, ed.project)
            if book is None:
                return f"{ser.get('book', '')} / {ser.get('sheet', '')} (not found)"
            return f"{book.name} / {sheet.name} · {y.name if y is not None else ser.get('y', '')}"

        def own_labels(i):
            names = [name for name, keys in SERIES_KEYS.items() if self._own_keys(i, keys)]
            if self._kind_is_own(i):
                names.insert(0, "Plot type")
            return names

        everything = push_button("Use All series for every series", height=26,
                                 tip="Every series uses the values set here")
        everything.clicked.connect(lambda: self._use_all_for([i for i, _ in self._layer0()], every_key))

        def load():
            nonlocal previous
            data = []
            for i, ser in self._layer0():
                text, color = summary(i, ser)
                data.append((i, ser.get("name") or self._auto_name(i) or f"Series {i + 1}", text, color,
                             source(ser), tuple(own_labels(i))))
            everything.setVisible(any(d[5] for d in data))
            key = tuple(data)
            if key == previous:
                return
            previous = key
            while rows.count():
                old = rows.takeAt(0).widget()
                old.hide()
                old.deleteLater()
            for i, name, text, color, src, own in data:
                row = QFrame(host)
                row.setObjectName("SeriesRow")
                row.setStyleSheet(f"QFrame#SeriesRow {{ border: 0; border-bottom: 1px solid {theme.LINE}; }}")
                layout = QHBoxLayout(row)
                layout.setContentsMargins(0, 6, 0, 6)
                layout.setSpacing(8)
                chip = QLabel(row)
                chip.setFixedSize(14, 14)
                chip.setStyleSheet(f"background: {color}; border: 1px solid {theme.LINE2}; border-radius: 3px;")
                texts = QVBoxLayout()
                texts.setSpacing(1)
                title = ElidedLabel(name, color=theme.INK, px=12, fill=True)
                font = QFont(title.font())
                font.setWeight(SEMIBOLD)
                title.setFont(font)
                texts.addWidget(title)
                texts.addWidget(ElidedLabel(text, color=theme.TEXT2, px=11, fill=True))
                texts.addWidget(ElidedLabel(src, color=theme.TEXT2, px=11, fill=True))
                texts.addWidget(ElidedLabel("Own " + ", ".join(own).lower() if own else "All from here",
                                            color=theme.TEXT2, px=11, fill=True))
                buttons = QVBoxLayout()
                buttons.setSpacing(3)
                edit = push_button("Edit", height=24, tip="Edit this series alone")
                edit.clicked.connect(lambda _=False, i=i: ed.select(("series", i)))
                buttons.addWidget(edit)
                if own:
                    back = push_button("Use All series", height=24, tip="Drop the values set on this series")
                    back.clicked.connect(lambda _=False, i=i: self._use_all_for([i], every_key))
                    buttons.addWidget(back)
                layout.addWidget(chip, 0, Qt.AlignTop)
                layout.addLayout(texts, 1)
                layout.addLayout(buttons)
                rows.addWidget(row)

        s.loaders.append(load)
        s.note("Values set here go to every series. A value set on one series stays with that series until you take it back.")
        s.add(everything, align=Qt.AlignLeft)
        load()

    def _all_series_type(self, s):
        ed = self.editor
        first = next((i for i, _ in self._layer0()), 0)
        s.note("Changes the plot type of every series.")
        types = PLOT_TYPES + (PlotType("Bar", "Bar", "Column", "2D", "bar"),)
        tiles = []

        def change(ptype):
            if is_stat_kind(ptype.kind) or st.is_layout_kind(ptype.kind):
                self._convert_series_plot(first, ptype)
                return

            def fn(settings):
                st.set_path(settings, ("all_series", "kind"), ptype.kind)
                self._set_kinds(settings, [n for n, ser in enumerate(settings.get("series", [])) if isinstance(ser, dict)],
                                ptype.kind)
            ed.edit("Change all series plot type", fn)

        for category in CATEGORIES:
            heading = Lbl(category)
            font = QFont(heading.font())
            font.setWeight(SEMIBOLD)
            heading.setFont(font)
            s.add(heading)
            grid_host = QWidget()
            grid = QGridLayout(grid_host)
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setSpacing(4)
            for c in range(3):
                grid.setColumnStretch(c, 1)
            for n, ptype in enumerate(t for t in types if t.category == category):
                tile = KitPlotTile(ptype.label, icon_for(ptype))
                tile.setAccessibleName(ptype.label)
                tile.clicked.connect(lambda _=False, ptype=ptype: change(ptype))
                grid.addWidget(tile, n // 3, n % 3)
                tiles.append((ptype, tile))
            s.add(grid_host)

        def load():
            columns = self._plot_source(first)[2] if self._layer0() else []
            current = self._all_kind()
            layout = st.active_layout(ed.graph.settings)
            for ptype, tile in tiles:
                reason = _type_reason(ptype, columns)
                tile.set_available(not reason, reason)
                tile.blockSignals(True)
                tile.setChecked(ptype.kind == current or (layout is not None and ptype.kind == layout["kind"]))
                tile.blockSignals(False)
        s.loaders.append(load)
        load()
        s.tiles = tiles

    def _all_series_color(self, s):
        ed = self.editor
        s.note("Colors go to the series in order: the first series gets the first color.")
        buttons = []

        def pick(name):
            colors = preset_colors(name)

            def fn(settings):
                st.set_path(settings, ("all_series", "colors"), st.DELETE if name == "Default" else colors)
                # One color set for every series would hide the colors in order.
                for key in ("color", "marker_color"):
                    st.set_path(settings, ("all_series", "style", key), st.DELETE)
            ed.edit("Change all series colors", fn)

        for name, colors in COLOR_PRESETS:
            button = _PresetButton(name, colors)
            button.clicked.connect(lambda _=False, name=name: pick(name))
            s.add(button)
            buttons.append((name, button))

        def load():
            current = self._get(("all_series", "colors"), None)
            for name, button in buttons:
                button.setChecked(current is None if name == "Default" else current == preset_colors(name))
        s.loaders.append(load)
        load()
        s.presets = buttons

    def _turn_list(self, s, noun, get, put, fields, sample):
        """Rows of entries that series take in turn. Each row has up, down, remove and one dropdown for each of
        `fields`: (name, options, read(entry), write(entry, value) -> entry). `get()` gives the list as it applies
        now, `put(list)` stores it, `sample(painter, rect, entry, position)` draws the small picture."""
        host = QWidget()
        rows = QVBoxLayout(host)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(6)
        add = push_button(f"+ Add {noun}", height=26)
        s.add(host)
        s.add(add, align=Qt.AlignLeft)
        previous = None

        def change(fn):
            entries = copy.deepcopy(get())
            fn(entries)
            put(entries)

        def move(j, delta):
            def fn(entries):
                k = j + delta
                if 0 <= k < len(entries):
                    entries[j], entries[k] = entries[k], entries[j]
            change(fn)

        def add_entry():
            def fn(entries):
                if len(entries) < st.LIST_MAX:
                    entries.append(copy.deepcopy(entries[-1]))
            change(fn)
        add.clicked.connect(add_entry)

        def load():
            nonlocal previous
            entries = get()
            n = len(self._layer0())
            key = (repr(entries), n)
            add.setEnabled(len(entries) < st.LIST_MAX)
            if key == previous:
                return
            previous = key
            while rows.count():
                old = rows.takeAt(0).widget()
                old.hide()
                old.deleteLater()
            for j, entry in enumerate(entries):
                takers = [pos + 1 for pos in range(n) if pos % len(entries) == j]
                row = QFrame(host)
                row.setObjectName("TurnRow")
                row.setStyleSheet(f"QFrame#TurnRow {{ border: 1px solid {theme.LINE}; border-radius: 4px; }}")
                outer = QVBoxLayout(row)
                outer.setContentsMargins(6, 6, 6, 6)
                outer.setSpacing(4)
                head = QHBoxLayout()
                head.setSpacing(6)
                picture = _Sample(lambda p, r, entry=entry, j=j: sample(p, r, entry, j))
                who = ElidedLabel(f"{j + 1}   " + ("Series " + ", ".join(map(str, takers)) if takers else ""),
                                  color=theme.TEXT2, px=11, fill=True)
                up = _arrow_button("up", f"Move {noun} {j + 1} up")
                up.setEnabled(j > 0)
                up.clicked.connect(lambda _=False, j=j: move(j, -1))
                down = _arrow_button("down", f"Move {noun} {j + 1} down")
                down.setEnabled(j < len(entries) - 1)
                down.clicked.connect(lambda _=False, j=j: move(j, 1))
                remove = push_button("×", height=24, pad=6, tip="Remove")
                remove.setAccessibleName(f"Remove {noun} {j + 1}")
                remove.setEnabled(len(entries) > 1)
                remove.clicked.connect(lambda _=False, j=j: change(lambda e: e.pop(j)))
                head.addWidget(picture)
                head.addWidget(who, 1)
                for w in (up, down, remove):
                    head.addWidget(w)
                outer.addLayout(head)
                dropdowns = QHBoxLayout()
                dropdowns.setSpacing(4)
                for name, options, read, write in fields:
                    box = Dropdown()
                    box.setAccessibleName(f"{name} of {noun} {j + 1}")
                    for value, text in options:
                        box.addItem(text, value)
                    box.setCurrentIndex(max(box.findData(read(entry)), 0))
                    box.currentIndexChanged.connect(
                        lambda _=0, j=j, box=box, write=write:
                        change(lambda e: e.__setitem__(j, write(e[j], box.currentData()))))
                    dropdowns.addWidget(box, 3 if name == "Shape" else 2)
                outer.addLayout(dropdowns)
                rows.addWidget(row)
        s.loaders.append(load)
        load()
        return host

    def _put_all_list(self, key, entries, scalars, text):
        """Store an All series list. The single values of the same kind would win over it, so they go."""
        def fn(settings):
            st.set_path(settings, ("all_series", key), entries)
            for scalar in scalars:
                st.set_path(settings, ("all_series", "style", scalar), st.DELETE)
        self.editor.edit(text, fn)

    def _tint(self, j):
        """The color of the series that takes list entry j, for the small pictures."""
        series = self._layer0()
        if not series:
            return st.PALETTE[0]
        i, ser = series[min(j, len(series) - 1)]
        return st.series_style(ser, i, all_series=self.editor.graph.settings.get("all_series"))["color"]

    def _listed_symbols(self):
        stored = self._get(("all_series", "symbols"), None)
        out = []
        if isinstance(stored, list):
            out = [{"marker": e.get("marker", "square"), "fill": st.canon_marker_fill(e.get("fill")),
                    "pattern": st.canon_pattern(e.get("pattern"))} for e in stored if isinstance(e, dict)]
        return out or [{"marker": m, "fill": "solid", "pattern": "none"} for m in st.MARKER_ORDER]

    def _all_series_symbol(self, s):
        s.note("Series take these symbols in turn. With more series than symbols, the list starts again. "
               "One symbol gives every series the same one.")

        def with_value(entry, key, value):
            return {**entry, key: value}

        def sample(p, rect, entry, j):
            _draw_markers(p, [rect.center().x()], [rect.center().y()], entry["marker"], 9, self._tint(j),
                          entry["fill"], entry["pattern"])

        self._turn_list(
            s, "symbol", self._listed_symbols,
            lambda entries: self._put_all_list("symbols", entries, ("marker", "marker_fill", "marker_pattern"),
                                               "Change all series symbols"),
            [("Shape", list(MARKER_LABELS.items()), lambda e: e["marker"], lambda e, v: with_value(e, "marker", v)),
             ("Fill", list(MARKER_FILL_LABELS.items()), lambda e: e["fill"], lambda e, v: with_value(e, "fill", v)),
             ("Pattern", list(FILL_PATTERN_LABELS.items()), lambda e: e["pattern"],
              lambda e, v: with_value(e, "pattern", v))],
            sample)
        self._all_num(s, "Size", "markersize", 9.0, 1, 60, 1, 1, " pt")

    def _listed_lines(self):
        stored = self._get(("all_series", "lines"), None)
        out = [st.canon_series_dash(d) for d in stored] if isinstance(stored, list) else []
        return out or ["solid"]

    def _all_series_line(self, s):
        self._all_num(s, "Width", "linewidth", 0.5, 0.05, 20, 0.5, 2, " pt")
        s.note("Series take these line styles in turn, like the symbols.")

        def sample(p, rect, entry, j):
            p.setPen(_pen(self._tint(j), 1.5, entry))
            p.drawLine(QPointF(rect.left(), rect.center().y()), QPointF(rect.right(), rect.center().y()))

        self._turn_list(
            s, "line style", self._listed_lines,
            lambda entries: self._put_all_list("lines", entries, ("dash",), "Change all series line styles"),
            [("Style", list(SERIES_DASH_LABELS.items()), lambda e: e, lambda e, v: v)], sample)

    def _all_series_columns(self, s):
        self._all_num(s, "Width", "bar_width", st.BAR_WIDTH_DEFAULT, 1, 100, 5, 0, " %")
        s.note("Columns take this share of the space between points. Grouped Columns share one width.")
        s.combo("Direction", list(BAR_DIR_LABELS.items()), lambda: self._all_get("bar_dir", "vertical"),
                self._put(self._all_style_path("bar_dir"), "Change all series column direction"))
        s.check("Stack", lambda: self._all_get("stack", False),
                self._put(self._all_style_path("stack"), "Change all series column stacking"), "Stack on the series before")

    def _listed_borders(self):
        stored = self._get(("all_series", "borders"), None)
        out = [st.canon_series_dash(d) for d in stored] if isinstance(stored, list) else []
        return out or ["solid"]

    def _all_series_border(self, s):
        s.color_choice("Color", list(BORDER_COLOR_LABELS.items()), lambda: self._all_get("border_color", "black"),
                       self._put(self._all_style_path("border_color"), "Change all series border color"),
                       lambda: self._border_drawn(self._all_get("border_color", "black"), self._tint(0)))
        self._all_num(s, "Width", "border_width", 0.5, 0, 10, 0.5, 2, " pt")
        s.note("Series take these border styles in turn, like the line styles.")

        def sample(p, rect, entry, j):
            p.setPen(_pen("#000000", 1.5, entry))
            p.setBrush(QColor(self._tint(j)))
            p.drawRect(rect.adjusted(2, 1, -2, -1))

        self._turn_list(
            s, "border style", self._listed_borders,
            lambda entries: self._put_all_list("borders", entries, ("border_dash",), "Change all series border styles"),
            [("Style", list(SERIES_DASH_LABELS.items()), lambda e: e, lambda e, v: v)], sample)

    def _all_series_drop(self, s):
        s.combo("Drop to", list(DROP_TO_LABELS.items()), lambda: self._all_get("drop_to", "x"),
                self._put(self._all_style_path("drop_to"), "Change all series drop lines"))
        self._all_num(s, "Width", "drop_width", 0.5, 0.05, 10, 0.5, 2, " pt")
        s.combo("Style", list(SERIES_DASH_LABELS.items()), lambda: st.canon_series_dash(self._all_get("drop_dash", "dash")),
                self._put(self._all_style_path("drop_dash"), "Change all series drop line style"))

    def _all_series_fill(self, s):
        self._all_num(s, "Opacity", "opacity", 1.0, 0, 1, 0.1, 2)
        s.combo("Pattern", list(FILL_PATTERN_LABELS.items()), lambda: st.canon_pattern(self._all_get("fill_pattern", "none")),
                self._put(self._all_style_path("fill_pattern"), "Change all series fill pattern"))

    def _all_series_errors(self, s):
        s.note("Error bars are drawn for series that have a YErr column.")
        add = s.button("Add error columns to every series", self._add_error_columns)
        add.set_tip("Each series uses the first YErr column to the right of its Y column")

        def load():
            add.setVisible(any(self._error_candidate(i, ser) is not None for i, ser in self._layer0()))
        s.loaders.append(load)
        load()
        self._error_rows(s, self._all_get, self._all_style_path, lambda: self._tint(0), "all series ")

    def _error_candidate(self, i, ser):
        """The YErr column that series `ser` would take: the first one right of its Y column in the same sheet,
        before the next Y column. None when the series has an error column already, cannot take one, or the
        sheet has none."""
        if st.draw_kind(*self._kind_and_style(i, ser)) in st.NO_ERROR_KINDS:
            return None
        _, sheet, _, ycol, ecol = resolve(ser, self.editor.project)
        if ecol is not None or sheet is None or ycol is None:
            return None
        cols = list(sheet.columns)
        start = next((n for n, c in enumerate(cols) if c.id == ycol.id), None)
        if start is None:
            return None
        for c in cols[start + 1:]:
            if c.role == "Y":
                return None
            if c.role == "YErr" and c.is_numeric:
                return c
        return None

    def _kind_and_style(self, i, ser):
        all_s = self.editor.graph.settings.get("all_series")
        kind = st.canon_kind(ser.get("kind") or (all_s or {}).get("kind"))
        return kind, st.series_style(ser, i, kind, all_series=all_s)

    def _add_error_columns(self):
        plan = [(i, c) for i, ser in self._layer0() if (c := self._error_candidate(i, ser)) is not None]
        total = len(self._layer0())
        if not plan:
            self.editor.main_window.status_message("No series has a YErr column to the right of its Y column")
            return

        def fn(settings):
            hidden = ((settings.get("all_series") or {}).get("style") or {}).get("err_show") is False
            for i, col in plan:
                ser = settings["series"][i]
                ser["y_err"], ser["y_err_id"] = col.name, col.id
                if hidden:
                    # A column added on purpose shows even when All series hides error bars.
                    ser.setdefault("style", {})["err_show"] = True
        if self.editor.edit("Add error columns to every series", fn):
            self.editor.main_window.status_message(f"Added error columns to {len(plan)} of {total} series")

    def _error_rows(self, s, get, path_of, series_color, who=""):
        """Show, direction, style, cap, line width and color, for one series or for All series."""
        d = st.ERR_DEFAULTS
        put = lambda key, text: self._put(path_of(key), f"Change {who}{text}")
        s.check("Show", lambda: get("err_show", d["err_show"]), put("err_show", "error bar visibility"), "Draw error bars")
        s.combo("Direction", list(ERR_DIR_LABELS.items()), lambda: get("err_dir", d["err_dir"]),
                put("err_dir", "error bar direction"))
        s.segment("Style", list(ERR_STYLE_LABELS.items()), lambda: get("err_style", d["err_style"]),
                  put("err_style", "error bar style"))
        s.num("Cap width", lambda: get("err_cap", d["err_cap"]), put("err_cap", "error bar cap"), 0, 30, 1, 1, " pt")
        s.num("Line width", lambda: get("err_width", 0.75), put("err_width", "error bar line width"), 0.05, 10, 0.25, 2,
              " pt")
        s.color_choice("Color", list(ERR_COLOR_LABELS.items()), lambda: get("err_color", d["err_color"]),
                       put("err_color", "error bar color"),
                       lambda: st.drawn_color(get("err_color", d["err_color"]), series_color()))

    def _series_type(self, s, i):
        self._own_bar(s, i, ("kind",))
        host = QWidget()
        rows = QVBoxLayout(host)
        rows.setContentsMargins(0, 0, 0, 0)
        s.add(host)
        types = PLOT_TYPES + (PlotType("Bar", "Bar", "Column", "2D", "bar"),)
        previous = None

        def change(ptype):
            if is_stat_kind(ptype.kind) or st.is_layout_kind(ptype.kind):
                self._convert_series_plot(i, ptype)
                return
            # Grouped Columns stand side by side, so they only make sense for every series of the layer together.
            targets = [n for n, _ in self._layer0()] if ptype.kind == "grouped_columns" else [i]
            self.editor.edit("Change plot type", lambda settings: self._set_kinds(settings, targets, ptype.kind))

        def load():
            nonlocal previous
            if s.isHidden():
                return
            _, _, columns = self._plot_source(i)
            reasons = tuple(_type_reason(t, columns) for t in types)
            if reasons == previous:
                return
            previous = reasons
            host.setUpdatesEnabled(False)
            try:
                while rows.count():
                    item = rows.takeAt(0).widget()
                    item.hide()
                    item.deleteLater()
                current = st.canon_kind(self.editor.graph.settings["series"][i].get("kind"))
                layout = st.active_layout(self.editor.graph.settings)
                layout_kind = layout["kind"] if layout else None
                for category in CATEGORIES:
                    heading = QLabel(category, host)
                    heading.setObjectName("PanelTitle")
                    rows.addWidget(heading)
                    widget = QWidget(host)
                    grid = QGridLayout(widget)
                    grid.setContentsMargins(0, 0, 0, 0)
                    grid.setSpacing(4)
                    choices = [(t, reason) for t, reason in zip(types, reasons) if t.category == category]
                    for n, (ptype, reason) in enumerate(choices):
                        caption = ("Changes all series and axes"
                                   if is_stat_kind(ptype.kind) or st.is_layout_kind(ptype.kind) else "")
                        tile = PlotTile(ptype, reason, change, width=64, caption=caption, parent=widget)
                        if ptype.kind == current or ptype.kind == layout_kind:
                            tile.tile.setStyleSheet(tile.tile.styleSheet() +
                                                    f"QToolButton {{border-color: {theme.ACCENT}; background: {theme.ACCENT_BG};}}")
                        grid.addWidget(tile, n // 3, n % 3, Qt.AlignTop | Qt.AlignHCenter)
                    rows.addWidget(widget)
            finally:
                host.setUpdatesEnabled(True)

        s.loaders.append(load)

    def _set_kinds(self, settings, indices, kind):
        """Give these series the plot type. A type with a second Y or a Label takes the first fitting column of the
        sheet when the series has none yet."""
        for n in indices:
            ser = settings["series"][n]
            ser["kind"] = kind
            _, sheet, _, ycol, _ = resolve(ser, self.editor.project)
            if sheet is None:
                continue
            if kind in st.NO_ERROR_KINDS and not ser.get("y2_id"):
                other = next((c for c in sheet.columns if c.role == "Y" and c.is_numeric
                              and (ycol is None or c.id != ycol.id)), None)
                if other is not None:
                    ser["y2"], ser["y2_id"] = other.name, other.id
            if kind == "line_series" and not ser.get("label_id"):
                label = next((c for c in sheet.columns if c.role == "Label"), None)
                if label is not None:
                    ser["label"], ser["label_id"] = label.name, label.id

    def _plot_source(self, i):
        ed = self.editor
        series = ed.graph.settings["series"][i]
        book, sheet, x, y, _ = resolve(series, ed.project)
        if sheet is None:
            return None, None, []
        sheet_ids = {c.id for c in sheet.columns}
        preferred = [c for c in (x, y) if c is not None and c.id in sheet_ids]
        ids = {c.id for c in preferred}
        return book, sheet, preferred + [c for c in sheet.columns if c.id not in ids]

    def _convert_series_plot(self, i, ptype):
        ed = self.editor
        book, sheet, columns = self._plot_source(i)
        try:
            replacement = plot_settings(book, sheet, columns, ptype.kind)
        except ValueError as error:
            ed.main_window.status_message(str(error))
            return False

        def apply(settings):
            # A layout kind brings series and layers of its own; a statistical kind brings none.
            # Text size, legend and page width the old layout set go back first, so a new layout sets its own.
            plot_layout.remove_layout(settings)
            settings.pop("stat_plot", None)
            if "stat_plot" in replacement:
                settings["stat_plot"] = replacement["stat_plot"]
            settings["series"] = copy.deepcopy(replacement.get("series", []))
            settings["layers"] = copy.deepcopy(replacement.get("layers", [{}]))
            settings.setdefault("legend", {})["show"] = replacement.get("legend", {}).get("show", True)
            for key, value in replacement.items():
                # Settings a registered kind brings, such as its own series defaults.
                if key not in ("stat_plot", "series", "layers", "legend"):
                    settings[key] = copy.deepcopy(value)

        changed = ed.edit(f"Change plot type to {ptype.label}", apply)
        overview_undo = getattr(ed.parentWidget(), "use_project_undo", None)
        if changed and callable(overview_undo):
            overview_undo()
        return changed

    def _series_data(self, s, i):
        ed = self.editor
        ser = lambda: ed.graph.settings["series"][i]
        found = lambda: resolve(ser(), ed.project)

        def column_name(saved, col, fallback=""):
            """The current name of the column the series points at, not the name saved when it was plotted."""
            if col is not None:
                return col.name
            return f"{saved} (not found)" if saved else fallback

        btn = QPushButton()
        btn.setFlat(True)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setAccessibleName("Open source book")
        btn.setStyleSheet(
            f"QPushButton {{ border: 0; padding: 0; text-align: left; color: {theme.ACCENT}; background: transparent; }}"
            f"QPushButton:hover {{ text-decoration: underline; }}"
            f"QPushButton:disabled {{ color: {theme.TEXT2}; text-decoration: none; }}"
        )

        def load_book():
            book, sheet, _, _, _ = found()
            if book is None:
                btn.setText(f"{ser().get('book', '')} / {ser().get('sheet', '')} (not found)")
                btn.setEnabled(False)
            else:
                btn.setText(f"{book.name} / {sheet.name}")
                btn.setEnabled(True)

        def open_book():
            book, sheet, _, _, _ = found()
            if book is None:
                return
            editor = ed.main_window.open_item(book)
            if sheet in book.sheets and hasattr(editor, "tabs"):
                editor.tabs.setCurrentIndex(book.sheets.index(sheet))

        btn.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        btn.setFixedHeight(26)
        btn.clicked.connect(open_book)
        s.row("Book", btn, load_book)
        s.info("X", lambda: column_name(ser().get("x"), found()[2], "Row number"))
        s.info("Y", lambda: column_name(ser().get("y"), found()[3]))
        s.text("Name", lambda: self._get(self._series_path(i, "name"), self._auto_name(i)),
               lambda v: ed.set_value(self._series_path(i, "name"), v.strip() or st.DELETE, "Change series name"),
               self._auto_name(i))
        layout = st.active_layout(ed.graph.settings)
        if layout is not None and layout["kind"] in ("double-y", "multi-y", "panels", "stacked-panels"):
            self._layer_choice(s, i, layout)

        kind = self._series_kind(i)
        if kind in st.NO_ERROR_KINDS:
            self._column_choice(s, i, "Second Y", "y2", lambda c: c.role == "Y" and c.is_numeric, "None")
        else:
            s.info("Y error", lambda: column_name(ser().get("y_err"), found()[4], "None"))
        if kind == "line_series":
            self._column_choice(s, i, "Label", "label", lambda c: c.role == "Label", "None")
            self._color_by_choice(s, i)

    def _color_by_choice(self, s, i):
        """Color by of a Line Series: a Z column of the sheet, kept as the style key color_by."""
        ed = self.editor
        path = self._series_path(i, "style", "color_by")
        combo = Dropdown()
        combo.setAccessibleName("Color by")

        def load():
            _, sheet, _, _, _ = resolve(ed.graph.settings["series"][i], ed.project)
            current = self._get(path, None)
            cols = [c for c in (sheet.columns if sheet else []) if c.role == "Z" and c.is_numeric]
            combo.blockSignals(True)
            combo.clear()
            combo.addItem("None", None)
            for c in cols:
                combo.addItem(c.name, c.id)
            combo.setCurrentIndex(max(combo.findData(current), 0))
            combo.blockSignals(False)

        def put(n):
            value = combo.itemData(n)
            ed.set_value(path, st.DELETE if value is None else value, "Change color by")
        combo.currentIndexChanged.connect(put)
        s.row("Color by", combo, load)

    def _layer_choice(self, s, i, layout):
        """Which Y axis (Double Y, Multiple Y Axes) or panel (Panels, Stacked Panels) the series belongs to. The
        list always offers one more entry than the graph has, to start a new axis or panel."""
        ed = self.editor
        word = "Y axis" if layout["kind"] in st.Y_AXIS_LAYOUTS else "Panel"
        limit = 2 if layout["kind"] == "double-y" else plot_layout.MAX_LAYERS
        combo = Dropdown()
        combo.setAccessibleName(word)

        def load():
            settings = ed.graph.settings
            count = min(plot_layout.layer_count(settings, layout) + 1, limit)
            current = plot_layout.clamp_layer(settings["series"][i].get("layer"), count)
            combo.blockSignals(True)
            combo.clear()
            for n in range(count):
                combo.addItem(f"{word} {n + 1}", n)
            combo.setCurrentIndex(current)
            combo.blockSignals(False)

        def put(n):
            value = combo.itemData(n)
            if value is not None:
                ed.edit(f"Change {word.lower()} of series", lambda settings: settings["series"][i].update(layer=int(value)))
        combo.currentIndexChanged.connect(put)
        s.row(word, combo, load)

    def _layout(self, s):
        """Options of the layout: panel grid, histogram bins, series offsets."""
        ed = self.editor
        layout = st.active_layout(ed.graph.settings)
        kind = layout["kind"]
        put = lambda key, text: self._put(("layout", key), text)

        def put_whole(key, text):
            return lambda v: ed.set_value(("layout", key), int(round(v)), text)

        def drawn(layer):
            return [ss for ss in ed.scene.series if ss.layer == layer]

        def now():
            return st.active_layout(ed.graph.settings) or {"kind": kind}
        s.info("Type", lambda: plot_layout.LABELS[kind])
        if kind in st.Y_AXIS_LAYOUTS:
            s.note("Choose the Y axis of each series in its Data section. Each Y axis has its own entry in Selection.")
        if kind in ("panels", "stacked-panels", "marginal"):
            count = lambda: plot_layout.layer_count(ed.graph.settings, now())
            if kind == "panels":
                s.num("Columns", lambda: plot_layout.grid_shape(now(), count())[0],
                      put_whole("cols", "Change panel columns"), 1, plot_layout.MAX_LAYERS, 1, 0)
            s.num("Gap", lambda: plot_layout.gap_mm(now()), put("gap_mm", "Change panel gap"), 0, 200, 1, 1, " mm")
        if kind == "stacked-panels":
            s.check("Share X", lambda: bool(now().get("share_x", True)), put("share_x", "Share the X axis"),
                    "One X axis for all panels")
        if kind == "marginal":
            s.num("Bins", lambda: len(drawn(1)[0].px) if drawn(1) else 10, put_whole("bins", "Change histogram bins"),
                  1, 200, 1, 0)
            s.num("Histogram size", lambda: now().get("ratio", plot_layout.MARGINAL_RATIO),
                  put("ratio", "Change histogram size"), 0.05, 0.5, 0.05, 2)
            s.button("Automatic bins", lambda: ed.set_value(("layout", "bins"), st.DELETE, "Reset histogram bins"))
        if kind in st.OFFSET_LAYOUTS:
            def step(axis):
                shifts = [ss.shift for ss in ed.scene.series]
                return shifts[1][axis] - shifts[0][axis] if len(shifts) > 1 else 0.0
            s.num("X offset", lambda: self._get(("layout", "x_offset"), step(0)), put("x_offset", "Change X offset"),
                  -1e300, 1e300, 1, 6)
            s.num("Y offset", lambda: self._get(("layout", "y_offset"), step(1)), put("y_offset", "Change Y offset"),
                  -1e300, 1e300, 1, 6)
            s.button("Automatic offsets", lambda: ed.edit("Reset series offsets", lambda d: [
                st.set_path(d, ("layout", key), st.DELETE) for key in ("x_offset", "y_offset")]))
            s.note("Series k moves by k times the offset.")
        s.button("Use one axis set", lambda: ed.edit("Remove layout", plot_layout.remove_layout))

    def _column_choice(self, s, i, label, key, accept, none_text):
        """A dropdown of the sheet's columns that fit, stored as `key` and `key_id` on the series."""
        ed = self.editor
        combo = Dropdown()
        combo.setAccessibleName(label)

        def load():
            ser = ed.graph.settings["series"][i]
            _, sheet, _, ycol, _ = resolve(ser, ed.project)
            cols = [c for c in (sheet.columns if sheet else []) if accept(c) and (ycol is None or c.id != ycol.id)]
            current = ColumnIndex(ed.project).find(ser.get(f"{key}_id"), ser.get("book"), ser.get("sheet"), ser.get(key))
            if current is not None and all(c.id != current.id for c in cols):
                cols.append(current)
            combo.blockSignals(True)
            combo.clear()
            combo.addItem(none_text, None)
            for c in cols:
                combo.addItem(c.name, c.id)
            combo.setCurrentIndex(0 if current is None else combo.findData(current.id))
            combo.blockSignals(False)

        def put(n):
            col = ColumnIndex(ed.project).by_id.get(combo.itemData(n))

            def fn(settings):
                ser = settings["series"][i]
                if col is None:
                    ser.pop(key, None)
                    ser.pop(f"{key}_id", None)
                else:
                    ser[key], ser[f"{key}_id"] = col.name, col.id
            ed.edit(f"Change {label.lower()}", fn)
        combo.currentIndexChanged.connect(put)
        s.row(label, combo, load)

    def _series_errors(self, s, i):
        ed = self.editor
        found = lambda: resolve(ed.graph.settings["series"][i], ed.project)
        self._own_bar(s, i, SERIES_KEYS["Error bars"])
        combo = Dropdown()

        def load_errors():
            _, sheet, _, _, ecol = found()
            cols = [c for c in (sheet.columns if sheet else []) if c.role == "YErr"]
            if ecol is not None and all(c.id != ecol.id for c in cols):
                cols.append(ecol)
            combo.blockSignals(True)
            combo.clear()
            combo.addItem("None", None)
            for c in cols:
                combo.addItem(c.name, c.id)
            combo.setCurrentIndex(0 if ecol is None else combo.findData(ecol.id))
            combo.blockSignals(False)
        combo.currentIndexChanged.connect(lambda n: self._set_error_column(i, combo.itemData(n)))
        s.row("Y error", combo, load_errors)
        first = len(s.rows)
        self._error_rows(s, lambda key, default: self._series_style_default(i, key),
                         lambda key: self._series_path(i, "style", key),
                         lambda: self._series_style_default(i, "color"))
        details = [field for _, field in s.rows[first:]]

        def enable():
            has_error = found()[4] is not None
            for field in details:
                field.setEnabled(has_error)
        s.loaders.append(enable)
        enable()
        s.note("A YErr column picked with the data when plotting is drawn at once. Here you can add one later, "
               "or hide it and keep the column.")

    def _set_error_column(self, i, col_id):
        col = ColumnIndex(self.editor.project).by_id.get(col_id) if col_id else None

        def fn(settings):
            ser = settings["series"][i]
            if col is None:
                ser.pop("y_err", None)
                ser.pop("y_err_id", None)
            else:
                ser["y_err"], ser["y_err_id"] = col.name, col.id
                if ((settings.get("all_series") or {}).get("style") or {}).get("err_show") is False:
                    ser.setdefault("style", {})["err_show"] = True
        self.editor.edit("Change error bars", fn)

    def _series_line(self, s, i):
        self._own_bar(s, i, SERIES_KEYS["Line"])
        self._style_num(s, "Width", i, "linewidth", 0.05, 20, 0.5, 2, " pt")
        self._style_combo(s, "Style", i, "dash", list(SERIES_DASH_LABELS.items()))

    def _series_symbol(self, s, i):
        self._own_bar(s, i, SERIES_KEYS["Symbol"])
        self._style_combo(s, "Shape", i, "marker", list(MARKER_LABELS.items()))
        self._style_num(s, "Size", i, "markersize", 1, 60, 1, 1, " pt")
        self._style_combo(s, "Fill", i, "marker_fill", list(MARKER_FILL_LABELS.items()))
        self._style_combo(s, "Pattern", i, "marker_pattern", list(FILL_PATTERN_LABELS.items()))
        if self._series_kind(i) in LINE_AND_SYMBOL_KINDS:
            drawn = lambda: self._series_style_default(i, "marker_color")
            path = self._series_path(i, "style", "marker_color")
            s.color_choice("Color", list(SYMBOL_COLOR_LABELS.items()),
                           lambda: "series" if drawn() == self._series_style_default(i, "color") else drawn(),
                           lambda v: self.editor.set_value(path, st.DELETE if v == "series" else v,
                                                           "Change symbol color"), drawn)

    def _series_fill(self, s, i):
        self._own_bar(s, i, SERIES_KEYS["Fill"])
        self._style_num(s, "Opacity", i, "opacity", 0, 1, 0.1, 2)
        self._style_combo(s, "Pattern", i, "fill_pattern", list(FILL_PATTERN_LABELS.items()))

    def _series_columns(self, s, i):
        self._own_bar(s, i, SERIES_KEYS["Columns"])
        kind = self._series_kind(i)
        if kind == "grouped_columns":
            self._grouped_width(s, i)
            s.note("Grouped Columns share one width. The columns of a category stand side by side.")
            return
        self._style_num(s, "Width", i, "bar_width", 1, 100, 5, 0, " %")
        s.note("Columns take this share of the space between points.")
        if kind in ("column", "bar"):
            self._style_combo(s, "Direction", i, "bar_dir", list(BAR_DIR_LABELS.items()))
            path = self._series_path(i, "style", "stack")
            s.check("Stack", lambda: bool(self._series_style_default(i, "stack")), self._put(path, "Change column stacking"),
                    "Stack on the series before")

    def _series_kind(self, i):
        return self._kind_and_style(i, self.editor.graph.settings["series"][i])[0]

    def _grouped_width(self, s, i):
        """The width of Grouped Columns goes to every grouped series, so the group keeps one column width."""
        def put(value):
            def fn(settings):
                all_kind = (settings.get("all_series") or {}).get("kind")
                for ser in settings["series"]:
                    if isinstance(ser, dict) and st.canon_kind(ser.get("kind") or all_kind) == "grouped_columns":
                        ser.setdefault("style", {})["bar_width"] = value
            self.editor.edit("Change grouped columns width", fn, key=("set", "grouped", "bar_width"))
        s.num("Width", lambda: self._series_style_default(i, "bar_width"), put, 1, 100, 5, 0, " %")

    @staticmethod
    def _border_drawn(value, series_color):
        # No border has no color to show; the swatch starts from black then.
        return st.drawn_color("black" if value == "none" else value, series_color)

    def _series_border(self, s, i):
        self._own_bar(s, i, SERIES_KEYS["Border"])
        value = lambda: self._series_style_default(i, "border_color")
        s.color_choice("Color", list(BORDER_COLOR_LABELS.items()), value,
                       self._put(self._series_path(i, "style", "border_color"), "Change border color"),
                       lambda: self._border_drawn(value(), self._series_style_default(i, "color")))
        self._style_num(s, "Width", i, "border_width", 0, 10, 0.5, 2, " pt")
        self._style_combo(s, "Style", i, "border_dash", list(SERIES_DASH_LABELS.items()))

    def _series_drop(self, s, i):
        self._own_bar(s, i, SERIES_KEYS["Drop lines"])
        self._style_combo(s, "Drop to", i, "drop_to", list(DROP_TO_LABELS.items()))
        self._style_num(s, "Width", i, "drop_width", 0.05, 10, 0.5, 2, " pt")
        self._style_combo(s, "Style", i, "drop_dash", list(SERIES_DASH_LABELS.items()))

    def _series_color(self, s, i):
        """The series color: presets, shades of it, fine steps and the free picker. The symbol follows the color
        unless it has a color of its own beside a line."""
        self._own_bar(s, i, SERIES_KEYS["Color"])
        palette = ColorPalette(label="Series color")
        palette.setAccessibleName("Series color")

        def put(color):
            own_symbol = (self._series_kind(i) in LINE_AND_SYMBOL_KINDS and
                          self._series_style_default(i, "marker_color") != self._series_style_default(i, "color"))

            def fn(settings):
                style = settings["series"][i].setdefault("style", {})
                style["color"] = color
                if not own_symbol:
                    style.pop("marker_color", None)
            self.editor.edit("Change series color", fn, key=("set", "series", i, "style", "color"))

        def load():
            palette.set_color(self._series_style_default(i, "color"))
        palette.picked.connect(put)
        s.add(palette, load)
        s.palette = palette

    def _series_points(self, s, i):
        ed = self.editor
        pt_spin = NumberField(minimum=1, maximum=1, step=1, decimals=0)
        pt_spin.setAccessibleName("Point index")
        pt_spin.setValue(1)

        def cur_idx():
            return int(pt_spin.value()) - 1

        def set_pt_val(key, value, label):
            ed.set_value(self._series_path(i, "point_styles", str(cur_idx()), key), value, f"Change point {label}")

        palette = ColorPalette(label="Point color")
        palette.setAccessibleName("Point color")
        palette.picked.connect(lambda c: set_pt_val("color", c, "color"))

        size_spin = NumberField(unit="pt", minimum=1.0, maximum=30.0, step=1.0, decimals=1)
        size_spin.setAccessibleName("Point size")
        size_spin.valueChanged.connect(lambda v: set_pt_val("size", float(v), "size"))

        shape_cmb = Dropdown()
        shape_cmb.setAccessibleName("Point shape")
        for key, label in MARKER_LABELS.items():
            shape_cmb.addItem(label, key)
        shape_cmb.currentIndexChanged.connect(lambda _: set_pt_val("marker", shape_cmb.currentData(), "shape"))

        btn_row = QWidget()
        bl = QHBoxLayout(btn_row)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(4)
        rst_one = push_button("Use series style", height=26, tip="Drop the style of this point")
        rst_all = push_button("Clear point styles", height=26, tip="Every point uses the series style again")
        bl.addWidget(rst_one)
        bl.addWidget(rst_all)
        bl.addStretch(1)
        state_lbl = ElidedLabel(color=theme.TEXT2, px=11, fill=True)
        x_lbl = ElidedLabel()
        y_lbl = ElidedLabel()

        masked_row = QWidget()
        ml = QHBoxLayout(masked_row)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(6)
        masked_lbl = ElidedLabel("0 masked")
        unmask_btn = push_button("Unmask series", height=26)
        ml.addWidget(masked_lbl, 1)
        ml.addWidget(unmask_btn)

        def reset_point():
            idx_key = str(cur_idx())

            def fn(settings):
                styles = settings["series"][i].get("point_styles")
                if isinstance(styles, dict):
                    styles.pop(idx_key, None)
                    if not styles:
                        settings["series"][i].pop("point_styles", None)

            ed.edit("Reset point style", fn)

        def reset_all():
            def fn(settings):
                settings["series"][i].pop("point_styles", None)

            ed.edit("Reset all point styles", fn)

        def unmask_series():
            def fn(settings):
                settings["series"][i].pop("masked", None)

            if ed.edit("Unmask series points", fn):
                ed.main_window.commands.refresh()

        rst_one.clicked.connect(reset_point)
        rst_all.clicked.connect(reset_all)
        unmask_btn.clicked.connect(unmask_series)

        def load():
            series_list = ed.graph.settings.get("series", [])
            if not (0 <= i < len(series_list)):
                return
            ser = series_list[i]
            # A Line Series draws one curve per label; a point is named by its sheet row, which is what a click on
            # the graph reports too.
            parts = ed.scene.series_parts(i) if ed.scene else []
            count = max((int(p.rows.max()) + 1 if p.rows is not None and len(p.rows) else len(p.px) for p in parts),
                        default=1)
            pt_spin.blockSignals(True)
            pt_spin.setRange(1, max(1, count))
            pt_spin.blockSignals(False)

            idx_key = str(cur_idx())
            styles = ser.get("point_styles") if isinstance(ser.get("point_styles"), dict) else {}
            override = styles.get(idx_key) if isinstance(styles.get(idx_key), dict) else {}
            base = st.series_style(ser, i, all_series=ed.graph.settings.get("all_series"))

            default_color = base["color"] if st.canon_kind(ser.get("kind")) in st.COLUMN_KINDS else base["marker_color"]
            palette.set_color(override.get("color", default_color))

            self._point_n = cur_idx() + 1
            self.path.setText(self._path_text())
            at = None
            for part in parts:
                if part.rows is None:
                    local = cur_idx() if 0 <= cur_idx() < len(part.px) else None
                else:
                    found = np.flatnonzero(part.rows == cur_idx())
                    local = int(found[0]) if found.size else None
                if local is not None:
                    at = (part, local)
                    break
            # The drawn data of Offset Lines and Waterfall carries the shift of its curve; the sheet does not.
            for label, axis, values in ((x_lbl, 0, "x"), (y_lbl, 1, "y")):
                label.setText(f"{getattr(at[0].data, values)[at[1]] - at[0].shift[axis]:.6g}" if at else "")
            state_lbl.setText("This point has its own style." if override else "This point uses the series style.")

            size_spin.blockSignals(True)
            size_spin.setValue(float(override.get("size", base["markersize"])))
            size_spin.blockSignals(False)

            shape_cmb.blockSignals(True)
            target_marker = override.get("marker", base["marker"])
            pos = shape_cmb.findData(target_marker)
            if pos >= 0:
                shape_cmb.setCurrentIndex(pos)
            shape_cmb.blockSignals(False)

            rst_one.setEnabled(idx_key in styles)
            rst_all.setEnabled(bool(styles))

            masked_count = len(ser.get("masked") or ())
            masked_lbl.setText(f"{masked_count} masked")
            unmask_btn.setEnabled(masked_count > 0)

        pt_spin.valueChanged.connect(lambda _: load())
        s.row("Point #", pt_spin)
        s.row("X", x_lbl)
        s.row("Y", y_lbl)
        s.add(state_lbl)
        s.add(btn_row)
        s.row("Size", size_spin)
        s.row("Shape", shape_cmb)
        s.heading("Color")
        s.add(palette)
        s.row("Masked", masked_row)
        s.loaders.append(load)
        load()

    # Annotations

    def _annotation_sections(self, kind, ann_id):
        def path(*tail):
            return annotation_path(self.editor.graph.settings, ann_id, *tail)

        d = st.ANNOTATION_DEFAULTS[kind]

        def f_num(s, label, key, lo, hi, step=1.0, dec=2, suffix=""):
            s.num(label, lambda: self._get(path(key), d[key]), lambda v: self.editor.set_value(path(key), v, f"Change {label.lower()}"),
                  lo, hi, step, dec, suffix)

        def f_chk(s, label, key):
            s.check(label, lambda: self._get(path(key), d[key]), lambda v: self.editor.set_value(path(key), v, f"Change {label.lower()}"))

        def f_clr(s, label, key):
            s.color(label, lambda: self._get(path(key), d[key]), lambda v: self.editor.set_value(path(key), v, f"Change {label.lower()}"))

        def f_dash(s):
            s.combo("Style", list(DASH_LABELS.items()), lambda: self._get(path("dash"), "solid"),
                    lambda v: self.editor.set_value(path("dash"), v, "Change line style"))

        if kind == "text":
            def text(s):
                s.text("Text", lambda: self._get(path("text"), ""), lambda v: self.editor.set_value(path("text"), v, "Change text"))
                f_num(s, "Size", "font_pt", 4, 200, 0.5, 1, " pt")
                f_chk(s, "Bold", "bold")
                f_chk(s, "Italic", "italic")
                f_clr(s, "Color", "color")

            def box(s):
                f_num(s, "Border width", "box_width", 0, 10, 0.5, 2, " pt")
                f_clr(s, "Border color", "box_color")
                f_chk(s, "Fill", "fill")
                f_clr(s, "Fill color", "fill_color")
                f_num(s, "Padding", "padding", 0, 50, 1, 1, " pt")

            def position(s):
                f_num(s, "Left", "x_mm", -2000, 2000, 1, 2, " mm")
                f_num(s, "Top", "y_mm", -2000, 2000, 1, 2, " mm")
                f_num(s, "Rotation", "rotation", -360, 360, 5, 1, "°")
            return [("Text", text), ("Box", box), ("Position", position)]
        if kind in ("line", "arrow"):
            def line(s):
                f_clr(s, "Color", "color")
                f_num(s, "Width", "width", 0.05, 20, 0.5, 2, " pt")
                f_dash(s)

            def ends(s):
                f_chk(s, "Arrow at start", "head_start")
                f_chk(s, "Arrow at end", "head_end")
                f_num(s, "Size", "head_size", 2, 100, 1, 1, " pt")

            def position(s):
                for label, key in (("Start X", "x1"), ("Start Y", "y1"), ("End X", "x2"), ("End Y", "y2")):
                    f_num(s, label, key, -1e300, 1e300, 1, 6)
                s.note("Positions are in data units.")
            return [("Line", line), ("Ends", ends), ("Position", position)]

        def line(s):
            f_clr(s, "Color", "color")
            f_num(s, "Width", "width", 0, 20, 0.5, 2, " pt")
            f_dash(s)

        def fill(s):
            f_chk(s, "Fill", "fill")
            f_clr(s, "Color", "fill_color")
            f_num(s, "Opacity", "fill_opacity", 0, 1, 0.1, 2)

        def position(s):
            for label, key in (("Left", "x_mm"), ("Top", "y_mm"), ("Width", "w_mm"), ("Height", "h_mm")):
                f_num(s, label, key, -2000, 2000, 1, 2, " mm")
        return [("Line", line), ("Fill", fill), ("Position", position)]




