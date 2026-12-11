"""The Properties panel of a graph tab. It edits one target at a time (Page, Plot frame, an axis, the legend,
a series or an annotation) and holds the Copy graph format row.

The panel talks to its editor (xyplane.ui.graph.GraphEditor) through: editor.graph, editor.scene, editor.target,
editor.targets(), editor.select(target), editor.set_value(path, value, text), editor.edit(text, fn, key),
editor.project and the signals selection_changed and changed."""

import copy

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox, QFormLayout, QFrame, QGridLayout, QHBoxLayout,
    QLabel, QLayout, QLineEdit, QMenu, QPushButton, QScrollArea, QSpinBox, QStackedWidget, QToolButton, QVBoxLayout,
    QWidget, QWidgetAction,
)

from xyplane.plot import scale as axis_scale
from xyplane.plot import settings as st
from xyplane.plot.data import ColumnIndex, resolve
from xyplane.plot.statistical import PLOT_KINDS
from xyplane.ui import theme
from xyplane.ui.picker import CATEGORIES, PLOT_TYPES, PlotTile, PlotType, plot_settings, unavailable_reason

DASH_LABELS = {"solid": "Solid", "dash": "Dash", "dot": "Dot", "dashdot": "Dash-dot", "dashdotdot": "Dash-dot-dot",
               "shortdash": "Short dash", "shortdot": "Short dot", "shortdashdot": "Short dash-dot"}
MARKER_LABELS = {"square": "Square", "circle": "Circle", "triangle_up": "Up triangle", "triangle_down": "Down triangle",
                 "diamond": "Diamond", "plus": "Plus", "cross": "Cross", "star": "Star", "hexagon": "Hexagon"}
MARKER_FILL_LABELS = {"filled": "Filled", "hollow": "Hollow"}
FILL_PATTERN_LABELS = {
    "solid": "Solid",
    "diag_right": "Diagonal /",
    "diag_left": "Diagonal \\",
    "cross": "Crosshatch",
    "horiz": "Horizontal",
    "vert": "Vertical",
    "dots": "Dots",
}
PLACE_LABELS = {"inside_top_left": "Inside top left", "inside_top_right": "Inside top right",
                "inside_bottom_right": "Inside bottom right", "outside_left": "Outside left",
                "outside_right": "Outside right"}
SCALE_LABELS = {"linear": "Linear", "log10": "Log10"}
TICK_DIR_LABELS = {"in": "In", "out": "Out", "both": "Both"}
LABEL_FORMAT_LABELS = {
    "decimal": "Decimal",
    "scientific": "Scientific",
    "engineering": "Engineering",
    "thousands": "Thousands",
}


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


_HONEYCOMB_ROWS = (
    ("#FFFFFF", "#F2F4F8", "#DCE3EC", "#B8C4D4", "#6E7F96"),
    ("#FCE4E4", "#F7B2B2", "#F14040", "#C92A2A", "#7D1D1D", "#FFE8CC"),
    ("#FFF3BF", "#FCC419", "#CC9900", "#FB6501", "#D9480F", "#8E8E00", "#7D4E4E"),
    ("#E6FCF5", "#69DB7C", "#37AD6B", "#6FB802", "#2B8A3E", "#087F5B"),
    ("#E7F5FF", "#74C0FC", "#00CBCC", "#6699CC", "#1A6FDF", "#1864AB", "#0B2242"),
    ("#F3D9FA", "#DA77F2", "#B177DE", "#7950F2", "#4B308E"),
)


def _swatch(color, size=14):
    pix = QPixmap(size, size)
    pix.fill(QColor(color))
    return QIcon(pix)


class ColorButton(QToolButton):
    """A swatch button whose menu presents presets, a staggered honeycomb grid, and a Custom color dialog."""

    def __init__(self, on_change, parent=None):
        super().__init__(parent)
        self._color = "#000000"
        self._on_change = on_change
        self.setPopupMode(QToolButton.InstantPopup)
        self.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.setStyleSheet("QToolButton { border: 1px solid %s; border-radius: 4px; padding: 2px 8px;"
                           " text-align: left; background: #FFFFFF; } QToolButton::menu-indicator { image: none; }" % theme.LINE2)
        menu = QMenu(self)
        panel = QWidget(menu)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        preset_lbl = QLabel("Presets")
        preset_lbl.setStyleSheet(f"color: {theme.TEXT2}; font-size: 11px; font-weight: 600;")
        layout.addWidget(preset_lbl)
        presets_grid = QGridLayout()
        presets_grid.setContentsMargins(0, 0, 0, 0)
        presets_grid.setSpacing(4)
        presets = list(st.PALETTE) + ["#000000", "#FFFFFF"]
        for idx, color in enumerate(presets):
            presets_grid.addWidget(self._make_swatch(color, 20, radius=4), idx // 7, idx % 7)
        layout.addLayout(presets_grid)

        honey_lbl = QLabel("Honeycomb")
        honey_lbl.setStyleSheet(f"color: {theme.TEXT2}; font-size: 11px; font-weight: 600;")
        layout.addWidget(honey_lbl)
        honey_box = QVBoxLayout()
        honey_box.setContentsMargins(0, 0, 0, 0)
        honey_box.setSpacing(3)
        for row_colors in _HONEYCOMB_ROWS:
            row_w = QWidget()
            rl = QHBoxLayout(row_w)
            pad_x = max(0, (7 - len(row_colors)) * 11)
            rl.setContentsMargins(pad_x, 0, pad_x, 0)
            rl.setSpacing(4)
            for color in row_colors:
                rl.addWidget(self._make_swatch(color, 18, radius=9))
            honey_box.addWidget(row_w, 0, Qt.AlignHCenter)
        layout.addLayout(honey_box)

        custom_btn = QPushButton("Custom…")
        custom_btn.setFixedHeight(24)
        custom_btn.clicked.connect(self._open_custom)
        layout.addWidget(custom_btn)

        action = QWidgetAction(menu)
        action.setDefaultWidget(panel)
        menu.addAction(action)
        self._panel = panel
        self.setMenu(menu)

    def _make_swatch(self, color, size, radius=4):
        btn = QToolButton()
        btn.setObjectName("ColorSwatch")
        btn.setProperty("swatchColor", color)
        btn.setFixedSize(size, size)
        btn.setToolTip(color.upper())
        btn.setAccessibleName(color.upper())
        btn.setCursor(Qt.PointingHandCursor)
        btn.setStyleSheet(
            f"QToolButton {{ background: {color}; border: 1px solid {theme.LINE2}; border-radius: {radius}px; }}"
            f"QToolButton:hover {{ border: 2px solid {theme.INK}; }}"
        )
        btn.clicked.connect(lambda _=False, c=color: self._pick_from_menu(c))
        return btn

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

    def _pick(self, color):
        self.set_color(color)
        self._on_change(color)

    def _custom(self):
        chosen = QColorDialog.getColor(QColor(self._color), self, "Color")
        if chosen.isValid():
            self._pick(chosen.name().upper())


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


class _Section(QWidget):
    """One section: a form whose fields reload from the settings when the graph changes."""

    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.loaders = []
        self.form = QFormLayout(self)
        self.form.setContentsMargins(12, 8, 12, 8)
        self.form.setSpacing(6)
        self.form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.form.setRowWrapPolicy(QFormLayout.DontWrapRows)
        self.form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)

    def load(self):
        for fn in self.loaders:
            fn()

    def _add(self, label, widget, loader):
        widget.setMinimumWidth(40)
        self.form.addRow(label, widget)
        self.loaders.append(loader)
        loader()

    def num(self, label, get, put, lo, hi, step=1.0, dec=2, suffix=""):
        w = QDoubleSpinBox() if dec else QSpinBox()
        w.setRange(lo, hi) if dec else w.setRange(int(lo), int(hi))
        w.setSingleStep(step if dec else int(step))
        if dec:
            w.setDecimals(dec)
        if suffix:
            w.setSuffix(suffix)
        w.setKeyboardTracking(False)

        def load():
            w.blockSignals(True)
            w.setValue(get() if dec else int(get()))
            w.blockSignals(False)
        w.valueChanged.connect(lambda v: put(float(v) if dec else int(v)))
        self._add(label, w, load)
        return w

    def text(self, label, get, put, placeholder=""):
        w = QLineEdit()
        w.setPlaceholderText(placeholder)

        def load():
            if not w.hasFocus():
                w.setText(get())
        w.editingFinished.connect(lambda: put(w.text()))
        self._add(label, w, load)
        return w

    def check(self, label, get, put):
        w = QCheckBox()

        def load():
            w.blockSignals(True)
            w.setChecked(bool(get()))
            w.blockSignals(False)
        w.toggled.connect(lambda v: put(bool(v)))
        self._add(label, w, load)
        return w

    def combo(self, label, items, get, put):
        w = QComboBox()
        for value, text in items:
            w.addItem(text, value)

        def load():
            w.blockSignals(True)
            i = w.findData(get())
            w.setCurrentIndex(max(i, 0))
            w.blockSignals(False)
        w.currentIndexChanged.connect(lambda i: put(w.itemData(i)))
        self._add(label, w, load)
        return w

    def color(self, label, get, put):
        w = ColorButton(put)
        self._add(label, w, lambda: w.set_color(get()))
        return w

    def info(self, label, get):
        w = QLabel()
        w.setTextInteractionFlags(Qt.TextSelectableByMouse)
        w.setMinimumWidth(40)
        self._add(label, w, lambda: w.setText(str(get())))
        return w

    def button(self, text, on_click):
        w = QPushButton(text)
        w.clicked.connect(lambda: on_click())
        self.form.addRow(w)
        return w

    def note(self, text):
        w = QLabel(text)
        w.setObjectName("EmptyHint")
        w.setWordWrap(True)
        self.form.addRow(w)
        return w


class PropertiesPanel(QWidget):
    """The widget shown in the PROPERTIES panel for one graph tab."""

    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self._sections = []
        self._built_for = None
        self._last_section = {}
        self._targets = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        top = QWidget()
        top_layout = QVBoxLayout(top)
        top_layout.setContentsMargins(12, 8, 12, 8)
        top_layout.setSpacing(6)
        self.selection = QComboBox()
        self.selection.setAccessibleName("Selection")
        self.selection.currentIndexChanged.connect(self._on_selection_picked)
        top_layout.addWidget(self.selection)
        self._buttons_host = QWidget()
        self._buttons = FlowLayout(self._buttons_host, spacing=4)
        top_layout.addWidget(self._buttons_host)
        outer.addWidget(top)
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setStyleSheet(f"color: {theme.LINE};")
        outer.addWidget(line)

        self._stack = QStackedWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(self._stack)
        outer.addWidget(scroll, 1)

        bottom = QWidget()
        bottom.setObjectName("FormatRow")
        row = QHBoxLayout(bottom)
        row.setContentsMargins(12, 6, 12, 6)
        row.setSpacing(0)
        label = QLabel("Copy graph format")
        label.setWordWrap(True)  # a narrow panel wraps the label instead of clipping it
        row.addWidget(label)
        row.addSpacing(8)
        self.copy_style = QPushButton("Style")
        self.copy_all = QPushButton("All")
        for b, scope in ((self.copy_style, "style"), (self.copy_all, "all")):
            b.setStyleSheet(f"QPushButton {{ border: 1px solid {theme.LINE2}; padding: 3px 8px; background: #FFFFFF; }}"
                            f"QPushButton:hover {{ border-color: {theme.ACCENT}; }}")
            b.clicked.connect(lambda _=False, sc=scope: self.copy_format(sc))
            row.addWidget(b)
        row.addStretch(1)
        self.paste = QPushButton("Paste")
        self.paste.setStyleSheet(self.copy_style.styleSheet())
        self.paste.clicked.connect(self.paste_format)
        row.addWidget(self.paste)
        bottom.setStyleSheet(f"QWidget#FormatRow {{ border-top: 1px solid {theme.LINE}; background: {theme.PANEL}; }}")
        outer.addWidget(bottom)

        editor.selection_changed.connect(self.refresh)
        editor.changed.connect(self.refresh)
        self.refresh()

    # Copy graph format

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
        if has:
            scope = "Style only" if clipboard.graph_format["scope"] == "style" else "All but data"
            self.paste.setToolTip(f"{scope} from {clipboard.graph_source}")
        else:
            self.paste.setToolTip("Copy a graph format first")

    # Selection and sections

    def _on_selection_picked(self, index):
        if index >= 0:
            self.editor.select(self._targets[index][1])

    def refresh(self, *_):
        ed = self.editor
        targets = ed.targets()
        if targets != self._targets:
            self._targets = targets
            self.selection.blockSignals(True)
            self.selection.clear()
            for label, _ in targets:
                self.selection.addItem(label)
            self.selection.blockSignals(False)
        i = next((n for n, (_, t) in enumerate(self._targets) if t == ed.target), -1)
        if i >= 0 and i != self.selection.currentIndex():
            self.selection.blockSignals(True)
            self.selection.setCurrentIndex(i)
            self.selection.blockSignals(False)
        key = self._structure_key()
        if key != self._built_for:
            self._rebuild(key)
        else:
            for sec in self._sections:
                sec[1].load()
        self.update_paste()

    def _structure_key(self):
        t = self.editor.target
        kind = None
        if t[0] == "series":
            ser = self.editor.graph.settings["series"][t[1]]
            all_s = self.editor.graph.settings.get("all_series") or {}
            kind = st.canon_kind(ser.get("kind") or all_s.get("kind"))
        return (t, kind)

    def _rebuild(self, key):
        target, kind = key
        self._built_for = key
        self.setUpdatesEnabled(False)
        try:
            while self._stack.count():
                w = self._stack.widget(0)
                self._stack.removeWidget(w)
                w.deleteLater()
            while self._buttons.count():
                old = self._buttons.takeAt(0).widget()
                old.hide()
                old.deleteLater()
            self._sections = []
            group = QButtonGroup(self)
            group.setExclusive(True)
            self._group = group
            for n, (name, build) in enumerate(self._section_builders(target, kind)):
                sec = _Section(self.editor)
                build(sec)
                self._stack.addWidget(sec)
                self._sections.append((name, sec))
                b = QPushButton(name)
                b.setCheckable(True)
                b.setStyleSheet(
                    f"QPushButton {{ border: 1px solid {theme.LINE2}; border-radius: 4px; padding: 3px 10px; background: #FFFFFF; }}"
                    f"QPushButton:checked {{ background: {theme.ACCENT_BG}; border-color: {theme.ACCENT}; }}")
                group.addButton(b, n)
                self._buttons.addWidget(b)
            group.idClicked.connect(self._show_section)
            names = [n for n, _ in self._sections]
            want = self._last_section.get(target[0] if target[0] != "axis" else "axis")
            self._show_section(names.index(want) if want in names else 0)
        finally:
            self.setUpdatesEnabled(True)

    def _show_section(self, index):
        if not self._sections:
            return
        self._stack.setCurrentIndex(index)
        button = self._group.button(index)
        if button:
            button.setChecked(True)
        kind = self.editor.target[0]
        self._last_section[kind] = self._sections[index][0]
        self._sections[index][1].load()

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
            return [("Frame", self._frame), ("Position", self._position)]
        if k == "axis":
            ax = target[1]
            out = [("Scale", lambda s: self._axis_scale(s, ax)), ("Title", lambda s: self._axis_title(s, ax)),
                   ("Ticks", lambda s: self._axis_ticks(s, ax)), ("Labels", lambda s: self._axis_labels(s, ax))]
            if ax in ("x", "y"):
                out.append(("Grid", lambda s: self._axis_grid(s, ax)))
            return out
        if k == "legend":
            return [("Legend", self._legend), ("Items", self._legend_items)]
        if k == "all_series":
            return [
                ("Plot type", self._all_series_type),
                ("Line", self._all_series_line),
                ("Symbol", self._all_series_symbol),
                ("Fill", self._all_series_fill),
            ]
        if k == "series":
            i = target[1]
            out = [("Plot type", lambda s: self._series_type(s, i)), ("Data", lambda s: self._series_data(s, i))]
            if kind in ("line", "line+symbol", "area"):
                out.append(("Line", lambda s: self._series_line(s, i)))
            if kind in ("scatter", "line+symbol"):
                out.append(("Symbol", lambda s: self._series_symbol(s, i)))
            if kind in ("column", "bar", "area"):
                out.append(("Fill", lambda s: self._series_fill(s, i)))
            if kind in ("column", "bar"):
                out.append(("Border", lambda s: self._series_border(s, i)))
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

    def _chk(self, s, label, path, default, text=None):
        return s.check(label, lambda: self._get(path, default), self._put(path, text or f"Change {label.lower()}"))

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
        self._num(s, "Line width", ("frame", "line_width"), d["line_width"], 0, 10, 0.25, 2, " pt")
        self._clr(s, "Line color", ("frame", "color"), d["color"])
        for ax, label in (("x", "Bottom"), ("top", "Top"), ("y", "Left"), ("right", "Right")):
            self._chk(s, f"{label} side", ("layers", 0, f"{ax}_line"), True, f"Show {label.lower()} side")

        ratio_row = QWidget()
        rl = QHBoxLayout(ratio_row)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(4)
        rw = QDoubleSpinBox()
        rw.setRange(0.2, 5.0)
        rw.setDecimals(2)
        rw.setSingleStep(0.1)
        rh = QDoubleSpinBox()
        rh.setRange(0.2, 5.0)
        rh.setDecimals(2)
        rh.setSingleStep(0.1)
        set_btn = QPushButton("Set")
        set_btn.setFixedWidth(40)
        rl.addWidget(rw, 1)
        rl.addWidget(QLabel(":"))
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

        def apply_ratio():
            ratio = min(max(rw.value() / max(rh.value(), 1e-6), 0.2), 5.0)
            w = self._get(("frame", "width_mm"), d["width_mm"])
            self._resize_frame(w, w / ratio, "Set aspect ratio")

        set_btn.clicked.connect(apply_ratio)
        rw.editingFinished.connect(apply_ratio)
        rh.editingFinished.connect(apply_ratio)
        s._add("Ratio", ratio_row, load_ratio)

        size_lbl = QLabel()
        s._add("Size", size_lbl, lambda: size_lbl.setText(
            f"{self._get(('frame', 'width_mm'), d['width_mm']):.2f} × "
            f"{self._get(('frame', 'height_mm'), d['height_mm']):.2f} mm"))

        nudge_row = QWidget()
        nl = QHBoxLayout(nudge_row)
        nl.setContentsMargins(0, 0, 0, 0)
        nl.setSpacing(4)
        for text, dw, dh in (("−W", -2.0, 0.0), ("+W", 2.0, 0.0), ("−H", 0.0, -2.0), ("+H", 0.0, 2.0)):
            b = QPushButton(text)
            b.setToolTip(f"Resize frame {text} (2 mm)")
            b.clicked.connect(lambda _=False, dw=dw, dh=dh: self._resize_frame(
                self._get(("frame", "width_mm"), d["width_mm"]) + dw,
                self._get(("frame", "height_mm"), d["height_mm"]) + dh,
                "Resize frame"))
            nl.addWidget(b, 1)
        s.form.addRow("±2 mm", nudge_row)
        s.button("Reset size", lambda: self._resize_frame(d["width_mm"], d["height_mm"], "Reset frame size"))

    def _position(self, s):
        d = st.DEFAULTS["frame"]
        minimap = _FrameMinimap(self.editor)
        s.form.addRow(minimap)
        s.loaders.append(minimap.update)
        for label, key in (("Left", "left_mm"), ("Top", "top_mm"), ("Width", "width_mm"), ("Height", "height_mm")):
            self._num(s, label, ("frame", key), d[key], 1 if key.startswith(("w", "h")) else -500, 2000, 1, 2, " mm")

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
        for text, dx, dy in (("←", -1.0, 0.0), ("→", 1.0, 0.0), ("↑", 0.0, -1.0), ("↓", 0.0, 1.0)):
            b = QPushButton(text)
            b.setToolTip("Move frame 1 mm")
            b.clicked.connect(lambda _=False, dx=dx, dy=dy: shift(dx, dy))
            ml.addWidget(b, 1)
        s.form.addRow("Move 1 mm", move_row)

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

        ah_row = QWidget()
        ahl = QHBoxLayout(ah_row)
        ahl.setContentsMargins(0, 0, 0, 0)
        ahl.setSpacing(4)
        for label, mode in (("Left", "left"), ("Center", "center"), ("Right", "right")):
            b = QPushButton(label)
            b.clicked.connect(lambda _=False, m=mode: align_h(m))
            ahl.addWidget(b, 1)
        s.form.addRow("Align H", ah_row)

        av_row = QWidget()
        avl = QHBoxLayout(av_row)
        avl.setContentsMargins(0, 0, 0, 0)
        avl.setSpacing(4)
        for label, mode in (("Top", "top"), ("Middle", "middle"), ("Bottom", "bottom")):
            b = QPushButton(label)
            b.clicked.connect(lambda _=False, m=mode: align_v(m))
            avl.addWidget(b, 1)
        s.form.addRow("Align V", av_row)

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

        for idx, (label, side) in enumerate((("Margin L", "left"), ("Margin R", "right"),
                                             ("Margin T", "top"), ("Margin B", "bottom"))):
            s.num(label, lambda idx=idx: round(self._frame_geometry()[0][idx], 2),
                  lambda v, side=side: set_margin(side, v), 0.0, 500.0, 1.0, 2, " mm")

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

        reset_row = QWidget()
        rsl = QHBoxLayout(reset_row)
        rsl.setContentsMargins(0, 0, 0, 0)
        rsl.setSpacing(6)
        b_pos = QPushButton("Reset position")
        b_pos.clicked.connect(reset_position)
        b_mar = QPushButton("Reset margins")
        b_mar.clicked.connect(reset_margins)
        rsl.addWidget(b_pos, 1)
        rsl.addWidget(b_mar, 1)
        s.form.addRow(reset_row)

    # Axes

    def _axis_scale(self, s, ax):
        ed = self.editor
        statistical = ed.scene.statistical
        if statistical and (statistical.probability or statistical.cumulative is not None and ax == "right"):
            if statistical.probability:
                s.note("Weibull probability paper uses logarithmic time and cumulative probability.")
            else:
                s.note("The cumulative percentage runs from 0 to 100.")
            s.button("Rescale", lambda: ed.rescale(ax if ax in ("x", "y") else "both"))
            return
        if ax in ("top", "right"):
            s.note(f"This axis follows the {'X' if ax == 'top' else 'Y'} axis.")
            return
        scene_axis = lambda: ed.scene.axes[ax]

        def put_range(lo=None, hi=None):
            a = scene_axis()
            new = [a.lo if lo is None else lo, a.hi if hi is None else hi]
            if axis_scale.valid_range(new, a.scale):
                ed.set_value(("layers", 0, f"{ax}_range"), new, "Change axis range", key=("range", ax))

        s.num("From", lambda: scene_axis().lo, lambda v: put_range(lo=v), -1e300, 1e300, 1, 6)
        s.num("To", lambda: scene_axis().hi, lambda v: put_range(hi=v), -1e300, 1e300, 1, 6)
        step_path = ("layers", 0, f"{ax}_step")
        s.num("Step", lambda: self._get(step_path, 0.0) or scene_axis().ticks.step,
              lambda v: ed.set_value(step_path, v if v > 0 else st.DELETE, "Change tick step"), 0, 1e300, 1, 6)
        self._cmb(s, "Type", list(SCALE_LABELS.items()), ("layers", 0, f"{ax}_scale"), "linear", "Change axis scale")
        self._chk(s, "Reverse", ("layers", 0, f"{ax}_reverse"), False, "Reverse axis direction")
        s.button("Rescale", lambda: ed.edit(
            "Rescale axis", lambda d: [st.set_path(d, ("layers", 0, f"{ax}_{k}"), st.DELETE) for k in ("range", "step")]))

    def _axis_title(self, s, ax):
        ed = self.editor
        path = ("layers", 0, f"{ax}_title")
        s.text("Text", lambda: self._get(path, ed.scene.axes[ax].title if ed.scene else ""),
               lambda v: ed.set_value(path, v, "Change axis title"), "Automatic")
        self._num(s, "Size", ("text", "title_pt"), st.DEFAULTS["text"]["title_pt"], 4, 100, 1, 1, " pt", "Change title size")
        s.button("Automatic title", lambda: ed.set_value(path, st.DELETE, "Reset axis title"))

    def _axis_ticks(self, s, ax):
        self._chk(s, "Axis line", ("layers", 0, f"{ax}_line"), True, "Show axis line")
        self._chk(s, "Ticks", ("layers", 0, f"{ax}_ticks"), True, "Show ticks")
        self._cmb(s, "Direction", list(TICK_DIR_LABELS.items()), ("layers", 0, f"{ax}_tick_dir"), "in",
                  "Change tick direction")
        self._num(s, "Minor ticks", ("layers", 0, f"{ax}_minor"), 1, 0, 9, 1, 0, text="Change minor ticks")
        d = st.DEFAULTS["ticks"]
        self._num(s, "Major length", ("ticks", "major_pt"), d["major_pt"], 0, 40, 1, 1, " pt")
        self._num(s, "Minor length", ("ticks", "minor_pt"), d["minor_pt"], 0, 40, 1, 1, " pt")
        self._num(s, "Width", ("ticks", "width_pt"), d["width_pt"], 0, 10, 0.25, 2, " pt", "Change tick width")
        s.color("Color",
                lambda: self._get(("layers", 0, f"{ax}_tick_color"), "")
                or self._get(("frame", "color"), st.DEFAULTS["frame"]["color"]),
                self._put(("layers", 0, f"{ax}_tick_color"), "Change tick color"))

    def _axis_labels(self, s, ax):
        self._chk(s, "Show", ("layers", 0, f"{ax}_labels"), ax in ("x", "y"), "Show tick labels")
        self._cmb(s, "Format", list(LABEL_FORMAT_LABELS.items()), ("layers", 0, f"{ax}_label_format"), "decimal",
                  "Change label format")
        dec = self._num(s, "Decimals", ("layers", 0, f"{ax}_label_decimals"), -1, -1, 6, 1, 0,
                        text="Change label decimals")
        dec.setSpecialValueText("Auto")
        self._num(s, "Size", ("text", "tick_pt"), st.DEFAULTS["text"]["tick_pt"], 4, 100, 1, 1, " pt", "Change label size")
        self._num(s, "Gap", ("ticks", "label_gap_pt"), st.DEFAULTS["ticks"]["label_gap_pt"], 0, 60, 1, 1, " pt")
        self._num(s, "Rotation", ("layers", 0, f"{ax}_label_rotation"), 0.0, -90.0, 90.0, 15.0, 0, " °",
                  "Change label rotation")
        s.color("Color",
                lambda: self._get(("layers", 0, f"{ax}_label_color"), "")
                or self._get(("text", "color"), st.DEFAULTS["text"]["color"]),
                self._put(("layers", 0, f"{ax}_label_color"), "Change label color"))
        self._chk(s, "Bold", ("layers", 0, f"{ax}_label_bold"), False, "Change label weight")
        self._chk(s, "Italic", ("layers", 0, f"{ax}_label_italic"), False, "Change label slant")

    def _axis_grid(self, s, ax):
        d = st.AXIS_DEFAULTS
        self._chk(s, "Major grid", ("layers", 0, f"{ax}_grid_major"), False, "Show major grid")
        self._clr(s, "Major color", ("layers", 0, f"{ax}_grid_major_color"), d["grid_major_color"])
        self._cmb(s, "Major style", list(DASH_LABELS.items()), ("layers", 0, f"{ax}_grid_major_dash"),
                  d["grid_major_dash"], "Change major grid style")
        self._num(s, "Major width", ("layers", 0, f"{ax}_grid_major_width"), d["grid_major_width"], 0.1, 10.0, 0.25, 2, " pt")
        self._chk(s, "Minor grid", ("layers", 0, f"{ax}_grid_minor"), False, "Show minor grid")
        self._clr(s, "Minor color", ("layers", 0, f"{ax}_grid_minor_color"), d["grid_minor_color"])
        self._cmb(s, "Minor style", list(DASH_LABELS.items()), ("layers", 0, f"{ax}_grid_minor_dash"),
                  d["grid_minor_dash"], "Change minor grid style")
        self._num(s, "Minor width", ("layers", 0, f"{ax}_grid_minor_width"), d["grid_minor_width"], 0.1, 10.0, 0.25, 2, " pt")

    # Legend

    def _legend(self, s):
        d = st.DEFAULTS["legend"]
        self._chk(s, "Show", ("legend", "show"), d["show"], "Show legend")
        self._cmb(s, "Place", list(PLACE_LABELS.items()), ("legend", "place"), d["place"], "Move legend")
        self._num(s, "Font size", ("legend", "font_pt"), d["font_pt"], 4, 100, 1, 1, " pt")
        self._num(s, "Frame width", ("legend", "line_width"), d["line_width"], 0, 10, 0.25, 2, " pt")

    def _legend_items(self, s):
        ed = self.editor
        host = QWidget()
        rows_layout = QVBoxLayout(host)
        rows_layout.setContentsMargins(0, 0, 0, 0)
        rows_layout.setSpacing(6)
        s.form.addRow(host)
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
                for row_w in host.findChildren(QLineEdit):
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
                rows_layout.addWidget(QLabel("No series.", host))
                return
            for pos, idx in enumerate(order):
                row_w = QWidget(host)
                rl = QHBoxLayout(row_w)
                rl.setContentsMargins(0, 0, 0, 0)
                rl.setSpacing(4)
                chk = QCheckBox(row_w)
                chk.setChecked(idx not in hidden)
                chk.setAccessibleName(f"Show series {idx + 1} in legend")
                chk.toggled.connect(lambda v, idx=idx: toggle_hidden(idx, bool(v)))
                edit = QLineEdit(row_w)
                edit.setProperty("series_index", idx)
                edit.setPlaceholderText(self._auto_name(idx))
                edit.setText(self._get(("series", idx, "name"), ""))
                edit.editingFinished.connect(
                    lambda e=edit, idx=idx: ed.set_value(("series", idx, "name"), e.text().strip() or st.DELETE,
                                                         "Change legend text"))
                up = QToolButton(row_w)
                up.setText("↑")
                up.setFixedSize(22, 22)
                up.setEnabled(pos > 0)
                up.setAccessibleName(f"Move series {idx + 1} up")
                up.clicked.connect(lambda _=False, pos=pos: move_item(pos, -1))
                down = QToolButton(row_w)
                down.setText("↓")
                down.setFixedSize(22, 22)
                down.setEnabled(pos < n - 1)
                down.setAccessibleName(f"Move series {idx + 1} down")
                down.clicked.connect(lambda _=False, pos=pos: move_item(pos, 1))
                rl.addWidget(chk)
                rl.addWidget(edit, 1)
                rl.addWidget(up)
                rl.addWidget(down)
                rows_layout.addWidget(row_w)
            rst = QPushButton("Reset items", host)
            rst.clicked.connect(reset_items)
            rows_layout.addWidget(rst)

        s.loaders.append(load)
        load()

    def _auto_name(self, i):
        sc = self.editor.scene.series_by_index(i) if self.editor.scene else None
        return sc.data.ycol.comments or sc.data.ycol.name if sc else ""

    # Series

    def _series_path(self, i, *tail):
        return ("series", i) + tail

    def _series_style_default(self, i, key):
        s = self.editor.graph.settings["series"][i]
        return st.series_style(s, i, all_series=self.editor.graph.settings.get("all_series"))[key]

    def _style_num(self, s, label, i, key, lo, hi, step, dec, suffix=""):
        path = self._series_path(i, "style", key)
        s.num(label, lambda: self._get(path, self._series_style_default(i, key)), self._put(path, f"Change {label.lower()}"),
              lo, hi, step, dec, suffix)

    def _style_color(self, s, label, i, key):
        path = self._series_path(i, "style", key)
        s.color(label, lambda: self._get(path, self._series_style_default(i, key)), self._put(path, f"Change {label.lower()}"))

    def _all_series_type(self, s):
        ed = self.editor
        kind_cmb = QComboBox()
        kind_cmb.setAccessibleName("All series plot type")
        for key, label in st.KIND_LABELS.items():
            kind_cmb.addItem(label, key)

        def load_kind():
            all_s = ed.graph.settings.get("all_series") or {}
            series = ed.graph.settings.get("series") or []
            cur = all_s.get("kind") or (series[0].get("kind") if series else "line+symbol")
            cur = st.canon_kind(cur)
            kind_cmb.blockSignals(True)
            pos = kind_cmb.findData(cur)
            if pos >= 0:
                kind_cmb.setCurrentIndex(pos)
            kind_cmb.blockSignals(False)

        def set_all_kind():
            chosen = kind_cmb.currentData()

            def fn(settings):
                st.set_path(settings, ("all_series", "kind"), chosen)
                for ser in settings.get("series", []):
                    if isinstance(ser, dict):
                        ser["kind"] = chosen

            ed.edit("Change all series plot type", fn)

        kind_cmb.currentIndexChanged.connect(lambda _: set_all_kind())
        s._add("Type", kind_cmb, load_kind)

        def reset_overrides():
            def fn(settings):
                for ser in settings.get("series", []):
                    if isinstance(ser, dict):
                        ser.pop("style", None)

            ed.edit("Reset series style overrides", fn)

        s.button("Reset series overrides", reset_overrides)

    def _all_series_line(self, s):
        self._clr(s, "Color", ("all_series", "style", "color"), st.PALETTE[0], "Change all series color")
        self._num(s, "Width", ("all_series", "style", "linewidth"), 0.5, 0.05, 20, 0.25, 2, " pt",
                  "Change all series line width")
        self._cmb(s, "Style", list(DASH_LABELS.items()), ("all_series", "style", "dash"), "solid",
                  "Change all series line style")

    def _all_series_symbol(self, s):
        self._cmb(s, "Shape", list(MARKER_LABELS.items()), ("all_series", "style", "marker"),
                  st.MARKER_ORDER[0], "Change all series symbol")
        self._num(s, "Size", ("all_series", "style", "markersize"), 9.0, 1, 60, 1, 1, " pt",
                  "Change all series symbol size")
        self._clr(s, "Color", ("all_series", "style", "marker_color"), st.PALETTE[0],
                  "Change all series symbol color")
        self._cmb(s, "Fill", list(MARKER_FILL_LABELS.items()), ("all_series", "style", "marker_fill"),
                  "filled", "Change all series symbol fill")

    def _all_series_fill(self, s):
        self._clr(s, "Color", ("all_series", "style", "color"), st.PALETTE[0], "Change all series fill color")
        self._num(s, "Opacity", ("all_series", "style", "opacity"), 1.0, 0, 1, 0.1, 2, "",
                  "Change all series opacity")
        self._cmb(s, "Pattern", list(FILL_PATTERN_LABELS.items()), ("all_series", "style", "fill_pattern"),
                  "solid", "Change all series fill pattern")

    def _series_type(self, s, i):
        host = QWidget()
        rows = QVBoxLayout(host)
        rows.setContentsMargins(0, 0, 0, 0)
        s.form.addRow(host)
        types = PLOT_TYPES + (PlotType("Bar", "Bar", "Column", "2D", "bar"),)
        previous = None

        def change(ptype):
            if ptype.kind in PLOT_KINDS:
                self._convert_series_plot(i, ptype)
            else:
                self.editor.set_value(self._series_path(i, "kind"), ptype.kind, "Change plot type")

        def load():
            nonlocal previous
            if s.isHidden():
                return
            _, _, columns = self._plot_source(i)
            reasons = tuple("" if t.kind in st.KINDS else unavailable_reason(t, columns) for t in types)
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
                        caption = "Changes all series and axes" if ptype.kind in PLOT_KINDS else ""
                        tile = PlotTile(ptype, reason, change, width=64, caption=caption, parent=widget)
                        if ptype.kind == current:
                            tile.tile.setStyleSheet(tile.tile.styleSheet() +
                                                    f"QToolButton {{border-color: {theme.ACCENT}; background: {theme.ACCENT_BG};}}")
                        grid.addWidget(tile, n // 3, n % 3, Qt.AlignTop | Qt.AlignHCenter)
                    rows.addWidget(widget)
            finally:
                host.setUpdatesEnabled(True)

        s.loaders.append(load)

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
            settings["stat_plot"] = replacement["stat_plot"]
            settings["series"] = []
            settings["layers"] = [{}]
            settings.setdefault("legend", {})["show"] = replacement.get("legend", {}).get("show", True)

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

        btn.clicked.connect(open_book)
        s._add("Book", btn, load_book)
        s.info("X", lambda: column_name(ser().get("x"), found()[2], "Row number"))
        s.info("Y", lambda: column_name(ser().get("y"), found()[3]))
        s.text("Name", lambda: self._get(self._series_path(i, "name"), self._auto_name(i)),
               lambda v: ed.set_value(self._series_path(i, "name"), v.strip() or st.DELETE, "Change series name"),
               self._auto_name(i))

        combo = QComboBox()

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
        s._add("Y error", combo, load_errors)

    def _set_error_column(self, i, col_id):
        col = ColumnIndex(self.editor.project).by_id.get(col_id) if col_id else None

        def fn(settings):
            ser = settings["series"][i]
            if col is None:
                ser.pop("y_err", None)
                ser.pop("y_err_id", None)
            else:
                ser["y_err"], ser["y_err_id"] = col.name, col.id
        self.editor.edit("Change error bars", fn)

    def _series_line(self, s, i):
        self._style_color(s, "Color", i, "color")
        self._style_num(s, "Width", i, "linewidth", 0.05, 20, 0.25, 2, " pt")
        path = self._series_path(i, "style", "dash")
        s.combo("Style", list(DASH_LABELS.items()), lambda: self._get(path, "solid"), self._put(path, "Change line style"))

    def _series_symbol(self, s, i):
        path = self._series_path(i, "style", "marker")
        s.combo("Shape", list(MARKER_LABELS.items()), lambda: self._get(path, self._series_style_default(i, "marker")),
                self._put(path, "Change symbol"))
        self._style_num(s, "Size", i, "markersize", 1, 60, 1, 1, " pt")
        self._style_color(s, "Color", i, "marker_color")
        fill_path = self._series_path(i, "style", "marker_fill")
        s.combo("Fill", list(MARKER_FILL_LABELS.items()),
                lambda: self._get(fill_path, self._series_style_default(i, "marker_fill")),
                self._put(fill_path, "Change symbol fill"))

    def _series_fill(self, s, i):
        self._style_color(s, "Color", i, "color")
        self._style_num(s, "Opacity", i, "opacity", 0, 1, 0.1, 2)
        pat_path = self._series_path(i, "style", "fill_pattern")
        s.combo("Pattern", list(FILL_PATTERN_LABELS.items()),
                lambda: self._get(pat_path, self._series_style_default(i, "fill_pattern")),
                self._put(pat_path, "Change fill pattern"))

    def _series_border(self, s, i):
        self._style_num(s, "Border width", i, "linewidth", 0, 10, 0.25, 2, " pt")

    def _series_points(self, s, i):
        ed = self.editor
        pt_spin = QSpinBox()
        pt_spin.setAccessibleName("Point index")
        pt_spin.setMinimum(1)
        pt_spin.setKeyboardTracking(False)

        def cur_idx():
            return pt_spin.value() - 1

        def set_pt_val(key, value, label):
            ed.set_value(self._series_path(i, "point_styles", str(cur_idx()), key), value, f"Change point {label}")

        color_btn = ColorButton(lambda c: set_pt_val("color", c, "color"))
        color_btn.setAccessibleName("Point color")

        size_spin = QDoubleSpinBox()
        size_spin.setAccessibleName("Point size")
        size_spin.setRange(1.0, 30.0)
        size_spin.setSingleStep(1.0)
        size_spin.setDecimals(1)
        size_spin.setSuffix(" pt")
        size_spin.setKeyboardTracking(False)
        size_spin.valueChanged.connect(lambda v: set_pt_val("size", float(v), "size"))

        shape_cmb = QComboBox()
        shape_cmb.setAccessibleName("Point shape")
        for key, label in MARKER_LABELS.items():
            shape_cmb.addItem(label, key)
        shape_cmb.currentIndexChanged.connect(lambda _: set_pt_val("marker", shape_cmb.currentData(), "shape"))

        btn_row = QWidget()
        bl = QHBoxLayout(btn_row)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(4)
        rst_one = QPushButton("Reset point")
        rst_all = QPushButton("Reset all")
        bl.addWidget(rst_one, 1)
        bl.addWidget(rst_all, 1)

        masked_row = QWidget()
        ml = QHBoxLayout(masked_row)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(6)
        masked_lbl = QLabel("0 masked")
        unmask_btn = QPushButton("Unmask series")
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
            ss = ed.scene.series_by_index(i) if ed.scene else None
            count = len(ss.px) if ss is not None else 1
            pt_spin.blockSignals(True)
            pt_spin.setMaximum(max(1, count))
            pt_spin.blockSignals(False)

            idx_key = str(cur_idx())
            styles = ser.get("point_styles") if isinstance(ser.get("point_styles"), dict) else {}
            override = styles.get(idx_key) if isinstance(styles.get(idx_key), dict) else {}
            base = st.series_style(ser, i)

            default_color = base["color"] if st.canon_kind(ser.get("kind")) in ("column", "bar") else base["marker_color"]
            color_btn.set_color(override.get("color", default_color))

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
        s.form.addRow("Point #", pt_spin)
        s.form.addRow("Color", color_btn)
        s.form.addRow("Size", size_spin)
        s.form.addRow("Shape", shape_cmb)
        s.form.addRow(btn_row)
        s.form.addRow("Masked", masked_row)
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
                f_num(s, "Size", "font_pt", 4, 200, 1, 1, " pt")
                f_chk(s, "Bold", "bold")
                f_chk(s, "Italic", "italic")
                f_clr(s, "Color", "color")

            def box(s):
                f_num(s, "Border width", "box_width", 0, 10, 0.25, 2, " pt")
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
                f_num(s, "Width", "width", 0.05, 20, 0.25, 2, " pt")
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
            f_num(s, "Width", "width", 0, 20, 0.25, 2, " pt")
            f_dash(s)

        def fill(s):
            f_chk(s, "Fill", "fill")
            f_clr(s, "Color", "fill_color")
            f_num(s, "Opacity", "fill_opacity", 0, 1, 0.1, 2)

        def position(s):
            for label, key in (("Left", "x_mm"), ("Top", "y_mm"), ("Width", "w_mm"), ("Height", "h_mm")):
                f_num(s, label, key, -2000, 2000, 1, 2, " mm")
        return [("Line", line), ("Fill", fill), ("Position", position)]




