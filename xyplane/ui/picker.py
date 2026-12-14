"""The graph picker: a non-modal panel with a tile for each graph type, grouped in categories.
Tiles that cannot be drawn from the selected columns are dimmed and say why."""

from dataclasses import dataclass
from typing import Callable, Optional

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFrame, QGraphicsOpacityEffect, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QPushButton, QScrollArea, QSizePolicy, QStyle, QStyledItemDelegate, QToolButton, QVBoxLayout, QWidget,
)

from xyplane import plot
from xyplane.model import Graph, column_letter
from xyplane.plot import layout as plot_layout
from xyplane.plot import settings as st
from xyplane.plot import kinds, statistical
from xyplane.ui import theme
from xyplane.ui.kit import CheckBox, ColumnChip, Dropdown, SegmentedButton, push_button, slim_scroll_bar

PLOT48_DIR = theme.ROOT / "icons" / "plot48"
COLUMNS = 5
GRID_GAP = 8
CATEGORY_WIDTH = 188
PREVIEW_WIDTH = 268
TILE_HEIGHT = 76
RECENT_MAX = 6
CATEGORIES = ("2D", "Multi-axis & Panels", "Statistics & Quality", "Contour & 3D", "Special Coordinates")
PREVIEW_HINT = "Hover a graph type to preview it with the selected data."
PREVIEW_SIZE = QSize(234, 158)
recent = []
_ICON_CACHE = {}


@dataclass(frozen=True)
class PlotType:
    id: str
    label: str
    icon: str
    category: str
    kind: Optional[str] = None
    needs: str = ""

    @property
    def implemented(self):
        """True when the renderer can draw the kind: a series kind, a built-in statistical kind, or one that a
        module of `xyplane.plot.kinds` registered. The other tiles keep their kind name for that module."""
        return self.kind is not None and (self.kind in st.KINDS or st.is_layout_kind(self.kind)
                                          or statistical.is_stat_kind(self.kind))


def _t(label, icon, category, kind=None, needs="", plot_id=None):
    return PlotType(plot_id or icon, label, icon, category, kind, needs)


PLOT_TYPES = (
    _t("Line", "Line", "2D", "line", "y"),
    _t("Scatter", "Scatter", "2D", "scatter", "y"),
    _t("Line + Symbol", "Line_and_Symbol", "2D", "line+symbol", "y"),
    _t("Line Series", "Line_Series", "2D", "line_series", "label"),
    _t("Drop Lines", "Drop_Lines", "2D", "drop_lines", "y"),
    _t("Area", "Area", "2D", "area", "y"),
    _t("Fill Between", "Fill_Between", "2D", "fill_between", "y2"),
    _t("Column", "Column", "2D", "column", "y"),
    _t("Grouped Columns", "Grouped_Columns", "2D", "grouped_columns", "y2"),
    _t("Floating Column", "Floating_Column", "2D", "floating_column", "y2"),
    # Tiles of the layout kinds draw through `xyplane.plot.layout`. A tile of any other kind below is on once
    # a module in `xyplane.plot.kinds` registers its name.
    _t("Double Y", "Double_Y", "Multi-axis & Panels", "double-y", "y2"),
    _t("Multiple Y Axes", "Multiple_Y_Axes", "Multi-axis & Panels", "multi-y", "y3"),
    _t("Panels", "Panels", "Multi-axis & Panels", "panels", "y2"),
    _t("Stacked Panels", "Stacked_Panels", "Multi-axis & Panels", "stacked-panels", "y2"),
    _t("Offset Lines", "Offset_Lines", "Multi-axis & Panels", "offset-lines", "y2"),
    _t("Waterfall", "Waterfall", "Multi-axis & Panels", "waterfall", "y2"),
    _t("Box", "Box", "Statistics & Quality", "box-plot", "y"),
    _t("Grouped Box", "Grouped_Box", "Statistics & Quality", "grouped-box", "label"),
    _t("Violin", "Violin", "Statistics & Quality", "violin", "y"),
    _t("Histogram", "Histogram", "Statistics & Quality", "histogram", "y"),
    _t("Strip", "Strip", "Statistics & Quality", "strip", "y"),
    _t("Interval Plot", "Interval_Plot", "Statistics & Quality", "interval", "y"),
    _t("Pareto", "Pareto", "Statistics & Quality", "pareto"),
    _t("Effects Pareto", "Pareto", "Statistics & Quality", "effects-pareto", plot_id="Effects_Pareto"),
    _t("Control Chart", "Control_Chart", "Statistics & Quality", "control-chart", "y"),
    _t("Weibull Plot", "Probability_Plot", "Statistics & Quality", "probability"),
    _t("Q-Q Plot", "Q-Q_Plot", "Statistics & Quality", "qq-plot", "y"),
    _t("2D Kernel Density", "2D_Kernel_Density", "Statistics & Quality", "kde-2d", "y2"),
    _t("Marginal Plot", "Marginal_Plot", "Statistics & Quality", "marginal", "y"),
    _t("Scatter Matrix", "Scatter_Matrix", "Statistics & Quality", "scatter-matrix"),
    _t("PCA Scores", "Scatter", "Statistics & Quality", "pca-scores", plot_id="PCA_Scores"),
    _t("PCA Loadings", "Vector", "Statistics & Quality", "pca-loadings", plot_id="PCA_Loadings"),
    _t("PCA Biplot", "Vector", "Statistics & Quality", "biplot", plot_id="Biplot"),
    _t("Scree Plot", "Line_and_Symbol", "Statistics & Quality", "pca-scree", plot_id="Scree"),
    _t("Dendrogram", "Line", "Statistics & Quality", "dendrogram", plot_id="Dendrogram"),
    _t("Main Effects", "Line_and_Symbol", "Statistics & Quality", "main-effects", plot_id="Main_Effects"),
    _t("Interaction", "Line_Series", "Statistics & Quality", "interaction", plot_id="Interaction"),
    _t("Response Surface", "3D_Surface", "Statistics & Quality", "surface", plot_id="Response_Surface"),
    _t("Parallel Plot", "Parallel_Plot", "Statistics & Quality", "parallel", "num3"),
    _t("Contour", "Contour", "Contour & 3D", "contour"),
    _t("Heatmap", "Heatmap", "Contour & 3D", "heatmap", "z"),
    _t("3D Surface", "3D_Surface", "Contour & 3D", "surface"),
    _t("3D Scatter", "3D_Scatter", "Contour & 3D", "scatter-3d", "z"),
    _t("3D Bars", "3D_Bars", "Contour & 3D", "bars-3d", "z"),
    _t("3D Trajectory", "3D_Trajectory", "Contour & 3D", "trajectory-3d", "z"),
    _t("3D Vector", "3D_Vector", "Contour & 3D", "vector-3d", "z"),
    _t("3D Waterfall", "3D_Waterfall", "Contour & 3D", "waterfall-3d", "z"),
    _t("Polar", "Polar", "Special Coordinates", "polar", "y"),
    _t("Polar Contour", "Polar_Contour", "Special Coordinates", "polar-contour", "z"),
    _t("Smith Chart", "Smith_Chart", "Special Coordinates", "smith", "y2"),
    _t("Ternary", "Ternary", "Special Coordinates", "ternary", "num3"),
    _t("Ternary Contour", "Ternary_Contour", "Special Coordinates", "ternary-contour", "z"),
    _t("Vector", "Vector", "Special Coordinates", "vector", "y2"),
)
BY_ID = {t.id: t for t in PLOT_TYPES}

# Subheadings inside a category. A category that is not listed has one group without a heading.
GROUPS = {
    "2D": (
        ("Lines & Area", ("Line", "Scatter", "Line_and_Symbol", "Line_Series", "Drop_Lines", "Area", "Fill_Between")),
        ("Column", ("Column", "Grouped_Columns", "Floating_Column")),
    ),
    "Statistics & Quality": (
        ("Distribution", ("Box", "Grouped_Box", "Violin", "Histogram", "Strip", "Interval_Plot")),
        ("Fit check", ("Q-Q_Plot", "Probability_Plot")),
        ("Multivariate", ("Marginal_Plot", "2D_Kernel_Density", "Scatter_Matrix", "Parallel_Plot", "PCA_Scores",
                          "PCA_Loadings", "Biplot", "Scree", "Dendrogram")),
        ("Quality", ("Control_Chart", "Pareto", "Effects_Pareto")),
        ("Design of experiments", ("Main_Effects", "Interaction", "Response_Surface")),
    ),
    "Contour & 3D": (
        ("Contour & Map", ("Contour", "Heatmap")),
        ("3D", ("3D_Surface", "3D_Scatter", "3D_Bars", "3D_Trajectory", "3D_Vector", "3D_Waterfall")),
    ),
}

_NEED_TEXT = {"y": "Needs a Y column.", "y2": "Needs two Y columns.", "y3": "Needs three Y columns.",
              "z": "Needs a Z column.", "label": "Needs a Label column.", "num3": "Needs three numeric columns."}


def category_groups(category):
    """The (heading, types) pairs shown for a category, in display order."""
    if category in GROUPS:
        return [(title, [BY_ID[i] for i in ids]) for title, ids in GROUPS[category]]
    return [("", [t for t in PLOT_TYPES if t.category == category])]


def unavailable_reason(ptype, columns):
    """Why the type cannot be drawn from these columns, or '' when it can."""
    cols = columns or []
    if statistical.is_stat_kind(ptype.kind):
        if not cols:
            return "Select columns in a sheet first."
        return "" if statistical.selected_inputs(ptype.kind, cols) else statistical.needs_text(ptype.kind)
    numeric = [c for c in cols if c.is_numeric]
    ys = [c for c in cols if c.role == "Y" and c.is_numeric]
    count = {"y": len(ys) >= 1, "y2": len(ys) >= 2, "y3": len(ys) >= 3,
             "z": any(c.role == "Z" for c in cols), "label": any(c.role == "Label" for c in cols),
             "num3": len(numeric) >= 3}
    if not cols and ptype.needs:
        return "Select columns in a sheet first."
    if ptype.needs and not count[ptype.needs]:
        return _NEED_TEXT[ptype.needs]
    return "" if ptype.implemented else "Not available yet."


def icon_for(ptype):
    icon = _ICON_CACHE.get(ptype.icon)
    if icon is None:
        icon = QIcon(str(PLOT48_DIR / f"{ptype.icon}.svg"))
        _ICON_CACHE[ptype.icon] = icon
    return icon


def remember(ptype_id):
    if ptype_id in recent:
        recent.remove(ptype_id)
    recent.insert(0, ptype_id)
    del recent[RECENT_MAX:]


def preview_image(book, sheet, columns, kind, size=QSize(300, 225), project=None):
    """The graph drawn from the selected columns, for the picker preview."""
    from xyplane.model import Folder, Project
    graph = Graph("preview", plot_settings(book, sheet, columns, kind))
    books = [book]
    for b, *_ in getattr(columns, "slots", None) or ():
        if not any(b is known for known in books):
            books.append(b)
    proj = project or Project(Folder("Project", books))
    image = QImage(size, QImage.Format_ARGB32)
    image.fill(0xFFFFFFFF)
    p = QPainter(image)
    try:
        plot.render(graph, proj, p, QRectF(0, 0, size.width(), size.height()))
    finally:
        p.end()
    return image


ERR_KINDS = ("line", "scatter", "line+symbol", "column")
MARK_KINDS = ("scatter", "line+symbol")
DEFAULT_OPTIONS = {"err_style": "bars", "size_by": False, "color_by": False, "display": "points",
                   "series_color_by": False}


class ChosenColumns(list):
    """The columns the picker chips leave on. The Plot click hands `selection` to code that calls
    `plot_settings(book, sheet, columns, kind)`, so the Options travel on the list itself."""

    def __init__(self, columns=(), options=None, slots=None):
        super().__init__(columns)
        self.options = dict(DEFAULT_OPTIONS, **(options or {}))
        # Double Y, Multiple Y Axes and the panels: one (book, sheet, X or None, Y) per axis or panel, chosen
        # under the preview.
        self.slots = slots


def _apply_options(series, columns, kind, options):
    z = next((c for c in columns if c.role == "Z" and c.is_numeric), None)
    for s in series:
        style = s.setdefault("style", {})
        if kind in ERR_KINDS and kind != "column" and options["err_style"] == "band" and s.get("y_err"):
            style["err_style"] = "band"
        if kind in MARK_KINDS and z is not None:
            if options["size_by"]:
                style["size_by"] = z.id
            if options["color_by"]:
                style["color_by"] = z.id
        if kind == "line_series" and z is not None and options["series_color_by"]:
            style["color_by"] = z.id
        if kind in MARK_KINDS and options["display"] == "density":
            style["display"] = "density"


def plot_settings(book, sheet, columns, kind):
    if statistical.is_stat_kind(kind):
        settings = statistical.settings_for(kind, columns)
        registered = kinds.get(kind)
        if registered is not None:
            if "legend" not in settings:
                settings["legend"] = {"show": registered.legend}
        elif kind not in ("interaction", "probability", "effects-pareto"):
            settings["legend"] = {"show": False}
        return settings
    if st.is_layout_kind(kind):
        slots = getattr(columns, "slots", None)
        if kind in plot_layout.SLOT_KINDS and slots:
            return plot_layout.slot_settings(kind, slots)
        return plot_layout.layout_settings(book, sheet, columns, kind)
    if kind not in st.KINDS and any(t.kind == kind for t in PLOT_TYPES):
        # Without this a tile kind that nothing draws yet would plot as Line + Symbol.
        raise ValueError("Not available yet.")
    series = st.make_series(book, sheet, columns, kind)
    options = getattr(columns, "options", None)
    if options:
        _apply_options(series, columns, st.canon_kind(kind), options)
    return {"series": series, "layers": [{}]}


class ChipToggle(ColumnChip):
    """A column chip that a click turns on or off. A chip that cannot change has no mark."""

    toggled = Signal(bool)

    def __init__(self, letter, text, role, on, toggleable, parent=None):
        super().__init__(letter, text, role, parent)
        self._on, self._toggleable = on, toggleable
        self.mark = QLabel("✓" if on else "+", self)
        self.mark.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.mark.setVisible(toggleable)
        self.layout().addWidget(self.mark)
        self.setAccessibleName(f"{letter} {text}")
        if toggleable:
            self.setFocusPolicy(Qt.StrongFocus)
            self.setCursor(Qt.PointingHandCursor)
        if not on:
            self.setStyleSheet(self.styleSheet() + f" QFrame#KitColumnChip {{ border-color: {theme.LINE2};"
                               f" background: #FFFFFF; }}")

    def isOn(self):
        return self._on

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self._toggleable:
            self.toggled.emit(not self._on)
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        if self._toggleable and event.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter):
            self.toggled.emit(not self._on)
            return
        super().keyPressEvent(event)


class PlotTile(QWidget):
    """A tile with its reason line below. A `width` gives a fixed-size tile; without it the tile fills its grid cell."""

    def __init__(self, ptype, reason, on_click, on_hover=None, *, width=None, caption="", parent=None):
        super().__init__(parent)
        self.ptype, self.reason = ptype, reason
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.tile = QToolButton(self)
        if width is None:
            self.tile.setFixedHeight(TILE_HEIGHT)
            self.tile.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        else:
            self.tile.setFixedSize(width, 88 if width < 88 else TILE_HEIGHT)
        self.tile.setEnabled(not reason)
        self.tile.setAccessibleName(ptype.label)
        self.tile.setFocusPolicy(Qt.StrongFocus)
        self.tile.clicked.connect(lambda: on_click(ptype))
        tile_layout = QVBoxLayout(self.tile)
        tile_layout.setContentsMargins(4, 6, 4, 6)
        tile_layout.setSpacing(4)
        picture = QLabel(self.tile)
        picture.setPixmap(icon_for(ptype).pixmap(32, 32))
        picture.setAttribute(Qt.WA_TransparentForMouseEvents)
        name = QLabel(ptype.label, self.tile)
        name.setWordWrap(True)
        name.setAlignment(Qt.AlignHCenter | Qt.AlignVCenter)
        name.setAttribute(Qt.WA_TransparentForMouseEvents)
        name.setStyleSheet(f"font-size: 11px; color: {theme.INK};")
        tile_layout.addWidget(picture, 0, Qt.AlignHCenter)
        tile_layout.addWidget(name, 1)
        self.tile.setStyleSheet(
            f"QToolButton {{ border: 1px solid {theme.LINE}; border-radius: 6px; background: #FFFFFF; font-size: 11px; }}"
            f"QToolButton:hover, QToolButton[picked=\"true\"] {{ border-color: {theme.ACCENT}; background: {theme.ACCENT_BG}; }}"
            f"QToolButton:disabled {{ background: #FFFFFF; }}")
        if reason:
            effect = QGraphicsOpacityEffect(self.tile)
            effect.setOpacity(0.45)
            self.tile.setGraphicsEffect(effect)
        self.tile.installEventFilter(self)
        self._on_hover = on_hover
        if width is None:
            layout.addWidget(self.tile)
        else:
            layout.addWidget(self.tile, 0, Qt.AlignHCenter)
        self.note = QLabel(reason or caption, self)
        self.note.setObjectName("EmptyHint")
        self.note.setWordWrap(True)
        self.note.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self.note.setStyleSheet("font-size: 10px;")
        if width is None:
            layout.addWidget(self.note)
        else:
            self.note.setFixedWidth(self.tile.width())
            layout.addWidget(self.note, 0, Qt.AlignHCenter)
        self.note.setVisible(bool(reason or caption))
        if reason:
            self.tile.setToolTip(reason)

    def set_picked(self, picked):
        self.tile.setProperty("picked", "true" if picked else "false")
        self.tile.style().unpolish(self.tile)
        self.tile.style().polish(self.tile)

    def eventFilter(self, obj, event):
        if self._on_hover is not None and obj is self.tile and event.type() in (event.Type.Enter, event.Type.FocusIn):
            self._on_hover(self.ptype)
        return super().eventFilter(obj, event)


class _CategoryDelegate(QStyledItemDelegate):
    """A category row: the name on the left, its type count on the right, an accent bar when current."""

    def paint(self, painter, option, index):
        current = bool(option.state & QStyle.State_Selected)
        painter.save()
        if current:
            painter.fillRect(option.rect, QColor(theme.ACCENT_BG))
            painter.fillRect(option.rect.x(), option.rect.y(), 3, option.rect.height(), QColor(theme.ACCENT))
        area = option.rect.adjusted(14, 0, -14, 0)
        font = QFont(option.font)
        font.setWeight(QFont.DemiBold if current else QFont.Normal)
        painter.setFont(font)
        painter.setPen(QColor(theme.INK))
        painter.drawText(area, Qt.AlignVCenter | Qt.AlignLeft, index.data())
        small = QFont(option.font)
        small.setPixelSize(11)
        painter.setFont(small)
        painter.setPen(QColor(theme.TEXT2))
        painter.drawText(area, Qt.AlignVCenter | Qt.AlignRight, str(index.data(Qt.UserRole)))
        painter.restore()


class _ChipScroll(QScrollArea):
    """A one-row scroll area without a scroll bar. The wheel moves it sideways, so many chips do not widen the
    dialog."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.NoFrame)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setFixedHeight(28)
        self.setMinimumWidth(120)
        self.setStyleSheet("QScrollArea { background: transparent; }")

    def sizeHint(self):
        return QSize(120, 28)

    def wheelEvent(self, event):
        bar = self.horizontalScrollBar()
        delta = event.angleDelta().y() or event.angleDelta().x()
        if bar.maximum() > 0 and delta:
            bar.setValue(bar.value() - delta)
            event.accept()
        else:
            event.ignore()


# What one choice under the preview is called, per layout kind.
_SLOT_WORD = {"double-y": "axis", "multi-y": "axis", "panels": "panel", "stacked-panels": "panel",
              "offset-lines": "curve", "waterfall": "curve"}


class PlotPicker(QDialog):
    """Non-modal graph picker. `selection` is (book, sheet, columns) or None; `on_pick(ptype)` runs on a click."""

    def __init__(self, selection, on_pick: Callable, parent=None, graphs=(), sheets=()):
        """`sheets` lists the (book, sheet) pairs of the project, for the axis choices of Double Y."""
        super().__init__(parent)
        self.setObjectName("PlotPicker")
        self.setWindowTitle("Plot")
        self.setModal(False)
        self.resize(956, 682)
        self._full = selection
        self._sheets = list(sheets)
        self._axes = None
        self._axes_built = False
        self._chip_cols = []
        self._chip_on = {}
        self._opts = dict(DEFAULT_OPTIONS)
        self._on_pick = on_pick
        self.cells = {}
        self.selected_type = None
        self.setStyleSheet(
            f"#PlotPicker {{ background: #FFFFFF; }}"
            f"QFrame#PickerHeader {{ border: 0; border-bottom: 1px solid {theme.LINE}; }}"
            f"QFrame#PickerFooter {{ border: 0; border-top: 1px solid {theme.LINE}; }}"
            f"QLabel#PickerLabel {{ font-size: 11px; color: {theme.TEXT2}; }}"
            f"QLabel#PickerHeading {{ font-size: 14px; font-weight: 600; }}"
            f"QLabel#PickerGroup {{ font-size: 11px; font-weight: 600; color: {theme.TEXT2}; }}"
            f"QLineEdit#PickerSearch {{ border: 1px solid {theme.LINE2}; border-radius: 4px; padding: 0 10px;"
            f" background: #FFFFFF; }}"
            f"QListWidget#PickerCategories {{ background: {theme.PANEL}; border: 0; border-right: 1px solid {theme.LINE};"
            f" border-radius: 0; padding-top: 8px; outline: 0; }}"
            f"QFrame#PickerPreview {{ border: 0; border-left: 1px solid {theme.LINE}; }}"
            f"QScrollArea#PickerScroll, QWidget#PickerHost {{ background: #FFFFFF; }}"
            f"QComboBox#PlotInto {{ border: 1px solid {theme.LINE2}; border-radius: 4px; padding: 0 6px;"
            f" background: #FFFFFF; }}"
            f"QPushButton#PickerCancel {{ border: 1px solid {theme.LINE2}; border-radius: 4px; padding: 0 14px;"
            f" background: #FFFFFF; }}"
            f"QPushButton#PickerPlot {{ border: 0; border-radius: 4px; padding: 0 18px; background: {theme.INK};"
            f" color: #FFFFFF; font-weight: 600; }}"
            f"QPushButton#PickerPlot:disabled {{ background: {theme.DISABLED}; }}")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        header = QFrame()
        header.setObjectName("PickerHeader")
        header.setFixedHeight(52)
        top = QHBoxLayout(header)
        top.setContentsMargins(16, 0, 16, 0)
        top.setSpacing(10)
        self.search = QLineEdit()
        self.search.setObjectName("PickerSearch")
        self.search.setPlaceholderText("Search plot types")
        self.search.setAccessibleName("Search plot types")
        self.search.setClearButtonEnabled(True)
        self.search.addAction(theme.icon("Command_Search"), QLineEdit.LeadingPosition)
        self.search.setFixedSize(260, 30)
        top.addWidget(self.search)
        self.summary = QLabel(self._summary_text())
        self.summary.setObjectName("PickerLabel")
        self.summary.setTextFormat(Qt.PlainText)
        self.summary.setWordWrap(True)
        self.summary.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        top.addWidget(self.summary, 1)
        top.addStretch(1)
        self.chip_bar = QWidget()
        self.chip_layout = QHBoxLayout(self.chip_bar)
        self.chip_layout.setContentsMargins(0, 0, 0, 0)
        self.chip_layout.setSpacing(10)
        self.chip_scroll = _ChipScroll()
        self.chip_scroll.setWidget(self.chip_bar)
        top.addWidget(self.chip_scroll, 3)
        outer.addWidget(header)

        body = QHBoxLayout()
        body.setSpacing(0)
        outer.addLayout(body, 1)

        self.categories = QListWidget()
        self.categories.setObjectName("PickerCategories")
        self.categories.setAccessibleName("Plot categories")
        self.categories.setItemDelegate(_CategoryDelegate(self.categories))
        self.categories.addItems(("Recent", *CATEGORIES))
        self.categories.setFixedWidth(CATEGORY_WIDTH)
        for row in range(self.categories.count()):
            item = self.categories.item(row)
            item.setSizeHint(QSize(0, 32))
            if row:
                item.setData(Qt.UserRole, sum(t.category == item.text() for t in PLOT_TYPES))
        self.categories.setCurrentRow(0 if recent else 1)
        body.addWidget(self.categories)

        center = QWidget()
        center_layout = QVBoxLayout(center)
        center_layout.setContentsMargins(16, 14, 16, 14)
        center_layout.setSpacing(10)
        heading = QHBoxLayout()
        heading.setSpacing(8)
        self.grid_title = QLabel()
        self.grid_title.setObjectName("PickerHeading")
        self.grid_note = QLabel()
        self.grid_note.setObjectName("PickerLabel")
        heading.addWidget(self.grid_title)
        heading.addWidget(self.grid_note)
        heading.addStretch(1)
        center_layout.addLayout(heading)
        self.scroll = QScrollArea()
        self.scroll.setObjectName("PickerScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setMinimumWidth(COLUMNS * 80 + (COLUMNS - 1) * GRID_GAP + 18)
        host = QWidget()
        host.setObjectName("PickerHost")
        self._host_layout = QVBoxLayout(host)
        self._host_layout.setContentsMargins(0, 0, 0, 0)
        self._host_layout.setSpacing(12)
        self.scroll.setWidget(host)
        center_layout.addWidget(self.scroll, 1)
        body.addWidget(center, 1)

        preview_panel = QFrame()
        preview_panel.setObjectName("PickerPreview")
        preview_panel.setFixedWidth(PREVIEW_WIDTH)
        side = QVBoxLayout(preview_panel)
        side.setContentsMargins(16, 14, 16, 14)
        side.setSpacing(10)
        self.preview_title = QLabel("Preview")
        self.preview_title.setObjectName("PickerHeading")
        side.addWidget(self.preview_title)
        self.preview = QLabel(PREVIEW_HINT)
        self.preview.setObjectName("EmptyHint")
        self.preview.setWordWrap(True)
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setFixedSize(PREVIEW_SIZE + QSize(2, 2))
        self.preview.setStyleSheet(f"background: #FFFFFF; border: 1px solid {theme.LINE}; border-radius: 4px;")
        side.addWidget(self.preview)
        self.options_box = QWidget()
        options_layout = QVBoxLayout(self.options_box)
        options_layout.setContentsMargins(0, 0, 0, 0)
        options_layout.setSpacing(6)
        options_title = QLabel("Options")
        options_title.setObjectName("PickerGroup")
        options_layout.addWidget(options_title)
        self.options_rows = QVBoxLayout()
        self.options_rows.setSpacing(6)
        options_layout.addLayout(self.options_rows)
        self.options_box.hide()
        side.addWidget(self.options_box)
        self.mapping_box = QWidget()
        self.mapping_grid = QGridLayout(self.mapping_box)
        self.mapping_grid.setContentsMargins(0, 0, 0, 0)
        self.mapping_grid.setHorizontalSpacing(0)
        self.mapping_grid.setVerticalSpacing(4)
        self.mapping_grid.setColumnMinimumWidth(0, 44)
        self.mapping_grid.setColumnStretch(1, 1)
        side.addWidget(self.mapping_box)
        self.axes_box = QWidget()
        self.axes_rows = QVBoxLayout(self.axes_box)
        self.axes_rows.setContentsMargins(0, 0, 0, 0)
        self.axes_rows.setSpacing(8)
        # Many axes or panels do not fit under the preview, so their choices scroll.
        self.axes_scroll = QScrollArea()
        self.axes_scroll.setWidgetResizable(True)
        self.axes_scroll.setFrameShape(QFrame.NoFrame)
        self.axes_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.axes_scroll.setWidget(self.axes_box)
        slim_scroll_bar(self.axes_scroll)
        self.axes_scroll.viewport().setAutoFillBackground(False)
        self.axes_box.setAutoFillBackground(False)
        self.axes_scroll.hide()
        side.addWidget(self.axes_scroll, 1)
        self.side_stretch = side.count()
        side.addStretch(1)
        body.addWidget(preview_panel)

        footer = QFrame()
        footer.setObjectName("PickerFooter")
        footer.setFixedHeight(52)
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(16, 0, 16, 0)
        footer_layout.setSpacing(10)
        plot_into = QLabel("Plot into")
        plot_into.setObjectName("PickerLabel")
        footer_layout.addWidget(plot_into)
        self.target_combo = QComboBox()
        self.target_combo.setObjectName("PlotInto")
        self.target_combo.setAccessibleName("Plot into")
        self.target_combo.setMinimumWidth(180)
        self.target_combo.setFixedHeight(28)
        footer_layout.addWidget(self.target_combo)
        footer_layout.addStretch(1)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setObjectName("PickerCancel")
        self.cancel_button.setFixedHeight(30)
        self.cancel_button.clicked.connect(self.close)
        self.plot_button = QPushButton("Plot")
        self.plot_button.setObjectName("PickerPlot")
        self.plot_button.setFixedHeight(30)
        self.plot_button.clicked.connect(self._plot_selected)
        footer_layout.addWidget(self.cancel_button)
        footer_layout.addWidget(self.plot_button)
        outer.addWidget(footer)

        self.set_graphs(graphs)
        self._rebuild_chips()
        self.categories.itemSelectionChanged.connect(self._category_changed)
        self.categories.itemClicked.connect(lambda _: self.search.clear())
        self.search.textChanged.connect(self.populate)
        self.populate()

    @property
    def selection(self):
        """(book, sheet, columns) with only the columns whose chips are on, or None. For Double Y, Multiple Y
        Axes and the panels the columns also carry the choice of each axis or panel (`slots`), and book and
        sheet are those of the first one."""
        if self._slotted():
            slots = self.slot_choices()
            if slots is None:
                return None
            cols = [c for _, _, x, y in slots for c in (x, y) if c is not None]
            return slots[0][0], slots[0][1], ChosenColumns(cols, self._opts, slots=slots)
        if not self._full:
            return None
        book, sheet, _ = self._full
        return book, sheet, ChosenColumns(self._chosen(), self._opts)

    # The axes of Double Y and Multiple Y Axes, and the panels: one sheet, X and Y each

    def set_sheets(self, sheets):
        self._sheets = list(sheets)
        self._reset_axes()

    def _slotted(self):
        return (self.selected_type is not None and self.selected_type.kind in plot_layout.SLOT_KINDS
                and bool(self._sheets))

    def _reset_axes(self):
        self._axes = None
        self._axes_built = False

    @staticmethod
    def _numeric(sheet):
        return [c for c in sheet.columns if c.is_numeric]

    @staticmethod
    def _slot_titles(kind, count):
        if kind == "double-y":
            return ["Left axis", "Right axis"]
        word = _SLOT_WORD[kind].capitalize() if kind != "multi-y" else "Y axis"
        return [f"{word} {n}" for n in range(1, count + 1)]

    def _missing_text(self):
        kind = self.selected_type.kind if self.selected_type is not None else "double-y"
        return f"Choose a Y column for each {_SLOT_WORD.get(kind, 'axis')}."

    def _next_y(self, sheet, used, x=None):
        """The first Y column of `sheet` (any numeric column but X when it has none) not in `used`."""
        nums = self._numeric(sheet)
        ys = [c for c in nums if c.role == "Y"] or [c for c in nums if c is not x and c.role != "X"]
        return next((c for c in ys if not any(c is u for u in used)), None)

    def _ensure_axes(self):
        kind = self.selected_type.kind if self.selected_type is not None else None
        if not self._sheets or kind not in plot_layout.SLOT_KINDS:
            return
        if self._axes is not None and self._axes["kind"] == kind:
            return
        if self._full:
            book, sheet, _ = self._full
            chosen = [c for c in self._chosen() if c.is_numeric]
        else:
            book, sheet = next(((b, s) for b, s in self._sheets if self._numeric(s)), self._sheets[0])
            chosen = []
        xs = [c for c in chosen if c.role == "X"]
        x = xs[0] if xs else next((c for c in self._numeric(sheet) if c.role == "X"), None)
        ys = [c for c in chosen if c.role == "Y"]
        least = plot_layout.MIN_Y_COLUMNS[kind]
        limit = plot_layout.max_slots(kind)
        count = least if kind == "double-y" else max(least, len(ys) if limit is None else min(len(ys), limit))
        used = list(ys[:count])
        while len(used) < count:
            used.append(self._next_y(sheet, used, x))
        self._axes = {"kind": kind, "slots": [{"book": book, "sheet": sheet, "x": x, "y": y, "same": n > 0}
                                              for n, y in enumerate(used)]}
        self._axes_built = False

    def slot_choices(self):
        """One (book, sheet, X or None, Y) per axis or panel, or None while a Y is missing."""
        self._ensure_axes()
        if self._axes is None:
            return None
        first = self._axes["slots"][0]
        out = []
        for slot in self._axes["slots"]:
            src = first if slot["same"] else slot
            y = slot["y"]
            if y is None or not any(y is c for c in src["sheet"].columns):
                return None
            out.append((src["book"], src["sheet"], src["x"], y))
        return out

    def _reason(self, ptype):
        if ptype.kind in plot_layout.SLOT_KINDS and self._sheets:
            return "" if any(self._numeric(s) for _, s in self._sheets) else "The project has no numeric columns."
        return unavailable_reason(ptype, self._columns())

    def _set_slot(self, n, part, value):
        slots = self._axes["slots"]
        slot = slots[n]
        if part == "same":
            slot["same"] = bool(value)
            if not value:
                slot.update(book=slots[0]["book"], sheet=slots[0]["sheet"], x=slots[0]["x"])
        elif part == "sheet":
            book, sheet = value
            x = next((c for c in self._numeric(sheet) if c.role == "X"), None)
            slot.update(book=book, sheet=sheet, x=x, y=self._next_y(sheet, [], x))
            if n == 0:
                # The axes that follow the first one take Y columns of its new sheet.
                used = [slot["y"]]
                for other in slots[1:]:
                    if other["same"]:
                        other["y"] = self._next_y(sheet, used, x)
                        used.append(other["y"])
        elif part == "add":
            first = slots[0]
            used = [s["y"] for s in slots]
            slots.append({"book": first["book"], "sheet": first["sheet"], "x": first["x"],
                          "y": self._next_y(first["sheet"], used, first["x"]), "same": True})
        elif part == "remove":
            slots.pop()
        else:
            slot["x" if part == "x" else "y"] = value
        self._after_slot_change()

    def _after_slot_change(self):
        self._refresh_axes(rebuild=True)
        if self.selected_type is None:
            return
        ok = not self._reason(self.selected_type) and self.slot_choices() is not None
        self.plot_button.setEnabled(ok)
        if ok:
            self._draw_preview(self.selected_type)
        else:
            self.preview.setText(self._missing_text())

    def _refresh_axes(self, rebuild=False):
        self._ensure_axes()
        on = self._slotted() and self._axes is not None
        self.axes_scroll.setVisible(on)
        self.mapping_box.setVisible(not on)
        # The axis list takes the free height of the panel; the X/Y list leaves it empty below.
        self.axes_scroll.parentWidget().layout().setStretch(self.side_stretch, 0 if on else 1)
        if not on or (self._axes_built and not rebuild):
            return
        while self.axes_rows.count():
            item = self.axes_rows.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        kind, slots = self._axes["kind"], self._axes["slots"]
        titles = self._slot_titles(kind, len(slots))
        for n, slot in enumerate(slots):
            self.axes_rows.addWidget(self._slot_group(n, titles[n], titles[0]))
        if kind != "double-y":
            buttons = QWidget()
            row = QHBoxLayout(buttons)
            row.setContentsMargins(0, 2, 0, 0)
            row.setSpacing(6)
            word = _SLOT_WORD[kind]
            add = push_button(f"Add {word}")
            limit = plot_layout.max_slots(kind)
            add.setEnabled(limit is None or len(slots) < limit)
            add.clicked.connect(lambda: self._set_slot(0, "add", None))
            remove = push_button(f"Remove {word}")
            remove.setEnabled(len(slots) > plot_layout.MIN_Y_COLUMNS[kind])
            remove.clicked.connect(lambda: self._set_slot(len(self._axes["slots"]) - 1, "remove", None))
            row.addWidget(add)
            row.addWidget(remove)
            row.addStretch(1)
            self.axes_rows.addWidget(buttons)
        self.axes_rows.addStretch(1)
        # The rows keep their height; the list scrolls instead of squeezing them under a short preview panel.
        self.axes_rows.activate()
        self.axes_box.setMinimumHeight(self.axes_rows.sizeHint().height())
        self._axes_built = True

    def _slot_group(self, n, title, first_title):
        slot = self._axes["slots"][n]
        first = self._axes["slots"][0]
        box = QWidget()
        grid = QGridLayout(box)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(0)
        grid.setVerticalSpacing(4)
        grid.setColumnMinimumWidth(0, 44)
        grid.setColumnStretch(1, 1)
        head = QLabel(title)
        head.setObjectName("PickerGroup")
        grid.addWidget(head, 0, 0, 1, 2)
        row = 1
        same = n > 0 and slot["same"]
        if n > 0:
            name = first_title if first_title.startswith("Y ") else first_title[0].lower() + first_title[1:]
            check = CheckBox(f"Same sheet and X as {name}")
            check.setChecked(same)
            check.toggled.connect(lambda on: self._set_slot(n, "same", on))
            grid.addWidget(check, row, 0, 1, 2)
            row += 1
        src = first if same else slot
        sheet = src["sheet"]
        nums = self._numeric(sheet)
        letter = {c.id: k for k, c in enumerate(sheet.columns)}

        def name_of(c):
            return f"{column_letter(letter.get(c.id, 0))} · {c.name}"

        def add(label, combo):
            nonlocal row
            name = QLabel(label)
            name.setObjectName("PickerLabel")
            grid.addWidget(name, row, 0)
            grid.addWidget(combo, row, 1)
            row += 1

        if not same:
            sheets = Dropdown()
            for b, s in self._sheets:
                sheets.addItem(f"{b.name} / {s.name}", (b, s))
            sheets.setCurrentIndex(next((k for k, (b, s) in enumerate(self._sheets) if s is sheet), 0))
            sheets.currentIndexChanged.connect(lambda k: self._set_slot(n, "sheet", self._sheets[k]))
            add("Sheet", sheets)
            xs = Dropdown()
            xs.addItem("Row number", None)
            for c in nums:
                xs.addItem(name_of(c), c)
            xs.setCurrentIndex(next((k + 1 for k, c in enumerate(nums) if c is slot["x"]), 0))
            xs.currentIndexChanged.connect(lambda k: self._set_slot(n, "x", xs.itemData(k)))
            add(f"X{n + 1}", xs)
        ys = Dropdown()
        for c in nums:
            ys.addItem(name_of(c), c)
        ys.setCurrentIndex(next((k for k, c in enumerate(nums) if c is slot["y"]), -1))
        ys.currentIndexChanged.connect(lambda k: self._set_slot(n, "y", ys.itemData(k)))
        add(f"Y{n + 1}", ys)
        return box
    def _chosen(self):
        return [c for c in self._chip_cols if self._chip_on.get(c.id)]

    def _columns(self):
        return self._chosen()

    def _summary_text(self):
        return "No columns selected. Select columns in a sheet, then open the picker."

    def _rebuild_chips(self, state=None):
        """One chip per selected column, plus the sheet's unselected YErr and Z columns as off chips, so a
        column the user left out can still be added. `state` maps column id to on and keeps earlier toggles."""
        while self.chip_layout.count():
            item = self.chip_layout.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()
        self._chip_cols, self._chip_on = [], {}
        self._reset_axes()
        has = bool(self._full and self._full[2])
        self.summary.setVisible(not has)
        self.chip_scroll.setVisible(has)
        if not has:
            self._update_mapping()
            return
        _, sheet, picked = self._full
        picked_ids = {c.id for c in picked}
        order = {c.id: n for n, c in enumerate(sheet.columns)}
        extras = [c for c in sheet.columns if c.id not in picked_ids and c.role in ("YErr", "Z") and c.is_numeric]
        self._chip_cols = sorted(list(picked) + extras, key=lambda c: order.get(c.id, 1 << 30))
        self._chip_on = state or {c.id: c.id in picked_ids for c in self._chip_cols}
        caption = QLabel("Columns")
        caption.setObjectName("PickerLabel")
        # The chips sit at the right of the header while they fit, as they did before the row could scroll.
        self.chip_layout.addStretch(1)
        self.chip_layout.addWidget(caption)
        # The last Y that is on stays on, but a Y that is off can still be turned on.
        sole_y = sum(c.role == "Y" and self._chip_on[c.id] for c in self._chip_cols) == 1
        for c in self._chip_cols:
            fixed = c.role == "X" or (c.role == "Y" and sole_y and self._chip_on[c.id])
            chip = ChipToggle(column_letter(order.get(c.id, 0)), f"{c.name} · {c.role}", c.role,
                              self._chip_on[c.id], not fixed)
            chip.toggled.connect(lambda on, col=c: self._chip_toggled(col, on))
            self.chip_layout.addWidget(chip)
        self._update_mapping()

    def _chip_toggled(self, col, on):
        previous = self.selected_type
        scroll = self.scroll.verticalScrollBar().value()
        self._rebuild_chips(dict(self._chip_on, **{col.id: on}))
        self.populate()
        # The new tiles have no size until the layout runs, so a scroll position set now would be clamped.
        QTimer.singleShot(0, lambda: self.scroll.verticalScrollBar().setValue(scroll))
        if previous is not None and not self._reason(previous):
            self._hovered(previous)

    def set_graphs(self, graphs):
        prev = self.target_graph()
        self.target_combo.clear()
        self.target_combo.addItem("New graph", None)
        for g in graphs:
            self.target_combo.addItem(g.name, g)
        if prev is not None:
            idx = self.target_combo.findData(prev)
            if idx >= 0:
                self.target_combo.setCurrentIndex(idx)

    def target_graph(self):
        return self.target_combo.currentData()

    def set_selection(self, selection):
        self._full = selection
        self._rebuild_chips()
        self.populate()

    def _mapping_rows(self):
        """(role, text, plain text) rows for the chosen columns. The text carries the column letter."""
        cols = self._columns()
        if not cols:
            return []
        order = {c.id: n for n, c in enumerate(self._full[1].columns)}

        def lettered(c):
            return f"{column_letter(order.get(c.id, 0))} · {c.name}"
        by_role = {}
        for c in cols:
            by_role.setdefault(c.role, []).append(c)
        rows = [("X", lettered(by_role["X"][0]), by_role["X"][0].name) if "X" in by_role
                else ("X", "Row number", "Row number")]
        for role in ("Y", "YErr", "Z", "Label"):
            if role in by_role:
                rows.append((role, ", ".join(lettered(c) for c in by_role[role]),
                             ", ".join(c.name for c in by_role[role])))
        return rows

    def mapping_text(self):
        rows = self._mapping_rows()
        if not rows:
            return "Select columns in a sheet to map X, Y, YErr, or Z."
        return "\n".join(f"{role}: {plain}" for role, _, plain in rows)

    def _update_mapping(self):
        while self.mapping_grid.count():
            item = self.mapping_grid.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()
        rows = self._mapping_rows()
        if not rows:
            hint = QLabel(self.mapping_text())
            hint.setObjectName("PickerLabel")
            hint.setWordWrap(True)
            self.mapping_grid.addWidget(hint, 0, 0, 1, 2)
            return
        for n, (role, text, _) in enumerate(rows):
            tag = QLabel(role)
            tag.setObjectName("PickerLabel")
            value = QLabel(text)
            value.setTextFormat(Qt.PlainText)
            value.setWordWrap(True)
            self.mapping_grid.addWidget(tag, n, 0, Qt.AlignTop)
            self.mapping_grid.addWidget(value, n, 1)

    def _option_rows(self, ptype):
        """(key, label, items, current index, enabled, note) for the Options of `ptype`."""
        cols = self._columns()
        sheet = self._full[1] if self._full else None
        order = {c.id: n for n, c in enumerate(sheet.columns)} if sheet else {}
        yerr = next((c for c in cols if c.role == "YErr" and c.is_numeric), None)
        z = next((c for c in cols if c.role == "Z" and c.is_numeric), None)

        def add_hint(role):
            off = next((c for c in self._chip_cols if c.role == role and not self._chip_on.get(c.id)), None)
            return f" Add {column_letter(order[off.id])} above." if off is not None else ""

        def z_text():
            return f"{column_letter(order.get(z.id, 0))} {z.name}" if z is not None else "Z column"
        z_note = "" if z is not None else "Needs a Z column." + add_hint("Z")
        opts, rows = self._opts, []
        kind = ptype.kind
        if kind in ERR_KINDS:
            band = opts["err_style"] == "band" and kind != "column"
            note = (f"Drawn from {column_letter(order.get(yerr.id, 0))} (YErr)." if yerr is not None
                    else "Add a YErr column to show errors." + add_hint("YErr"))
            rows.append(("err_style", "Error bars", ["Bars", "Band"], int(band),
                         yerr is not None and kind != "column", note))
        if kind in MARK_KINDS:
            rows.append(("size_by", "Size by", ["None", z_text()], int(bool(opts["size_by"] and z)),
                         z is not None, z_note))
            rows.append(("color_by", "Color by", ["None", z_text()], int(bool(opts["color_by"] and z)),
                         z is not None, ""))
            rows.append(("display", "Display", ["Points", "Density"], int(opts["display"] == "density"), True, ""))
        if ptype.id == "Line_Series":
            rows.append(("series_color_by", "Color by", ["None", z_text()],
                         int(bool(opts["series_color_by"] and z)), z is not None, z_note))
        return rows

    def _refresh_options(self):
        while self.options_rows.count():
            item = self.options_rows.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()
        ptype = self.selected_type
        rows = self._option_rows(ptype) if ptype is not None and not self._reason(ptype) else []
        self.options_box.setVisible(bool(rows))
        for key, label, items, current, enabled, note in rows:
            block = QWidget()
            column = QVBoxLayout(block)
            column.setContentsMargins(0, 0, 0, 0)
            column.setSpacing(2)
            line = QGridLayout()
            line.setContentsMargins(0, 0, 0, 0)
            line.setHorizontalSpacing(0)
            line.setColumnMinimumWidth(0, 70)
            line.setColumnStretch(1, 1)
            name = QLabel(label)
            name.setObjectName("PickerLabel")
            control = SegmentedButton(items, current=current)
            control.setAccessibleName(label)
            control.setEnabled(enabled)
            control.currentChanged.connect(lambda index, k=key: self._option_changed(k, index))
            line.addWidget(name, 0, 0)
            line.addWidget(control, 0, 1, Qt.AlignLeft)
            column.addLayout(line)
            if note:
                hint = QLabel(note)
                hint.setObjectName("PickerLabel")
                hint.setWordWrap(True)
                hint.setStyleSheet("font-size: 10px;")
                hint.setContentsMargins(70, 0, 0, 0)
                column.addWidget(hint)
            self.options_rows.addWidget(block)

    def _option_changed(self, key, index):
        self._opts[key] = ("band" if index else "bars") if key == "err_style" else (
            ("density" if index else "points") if key == "display" else bool(index))
        if self.selected_type is not None:
            self._draw_preview(self.selected_type)

    def _category_changed(self):
        if self.search.text():
            self.search.clear()
        else:
            self.populate()

    def populate(self):
        while self._host_layout.count():
            item = self._host_layout.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()
        self.cells = {}
        self.selected_type = None
        known_recent = [BY_ID[i] for i in recent if i in BY_ID]
        self.categories.item(0).setData(Qt.UserRole, len(known_recent))
        query = self.search.text().casefold().split()
        if query:
            found = [t for t in PLOT_TYPES if all(word in t.label.casefold() for word in query)]
            self._page("Search results", [("", found)], "No matching plot types.")
            self.grid_title.setText("Results")
            self.grid_note.setText(f"{len(found)} found")
        else:
            cat = self.categories.currentItem().text()
            if cat == "Recent":
                self._page(cat, [("", known_recent)], "Nothing plotted yet.")
                count = len(known_recent)
            else:
                groups = category_groups(cat)
                self._page(cat, groups)
                count = sum(len(types) for _, types in groups)
            self.grid_title.setText(cat)
            self.grid_note.setText(f"{count} type" if count == 1 else f"{count} types")
        self._host_layout.addStretch(1)
        self.scroll.verticalScrollBar().setValue(0)
        self.preview_title.setText("Preview")
        self.preview.setText(PREVIEW_HINT)
        first = next((c.ptype for c in self.cells.values() if not self._reason(c.ptype)), None)
        self._pick(first)
        self.plot_button.setEnabled(first is not None)

    def _page(self, page, groups, empty=""):
        if not any(types for _, types in groups):
            hint = QLabel(empty)
            hint.setObjectName("EmptyHint")
            self._host_layout.addWidget(hint)
            return
        for title, types in groups:
            section = QWidget()
            column = QVBoxLayout(section)
            column.setContentsMargins(0, 0, 0, 0)
            column.setSpacing(6)
            if title:
                head = QLabel(title)
                head.setObjectName("PickerGroup")
                column.addWidget(head)
            grid_host = QWidget()
            grid = QGridLayout(grid_host)
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setSpacing(GRID_GAP)
            for n in range(COLUMNS):
                grid.setColumnStretch(n, 1)
            for n, t in enumerate(types):
                cell = PlotTile(t, self._reason(t), self._clicked, self._hovered,
                                parent=grid_host)
                grid.addWidget(cell, n // COLUMNS, n % COLUMNS, Qt.AlignTop)
                self.cells.setdefault((page, t.id), cell)
            column.addWidget(grid_host)
            self._host_layout.addWidget(section)

    def _pick(self, ptype):
        self.selected_type = ptype
        for cell in self.cells.values():
            cell.set_picked(cell.ptype is ptype)
        self._refresh_options()
        self._refresh_axes()

    def cell(self, ptype_id, category=None):
        return next(cell for (group, key), cell in self.cells.items()
                    if key == ptype_id and (category is None or group == category))

    def _clicked(self, ptype):
        if self._on_pick(ptype):
            self.close()

    def _plot_selected(self):
        if self.selected_type is not None and not self._reason(self.selected_type):
            self._clicked(self.selected_type)

    def _hovered(self, ptype):
        self.preview_title.setText(ptype.label)
        reason = self._reason(ptype)
        if reason:
            self.plot_button.setEnabled(False)
            self.preview.setText(reason)
            return
        self._pick(ptype)
        self.plot_button.setEnabled(True)
        self._draw_preview(ptype)

    def _draw_preview(self, ptype):
        selection = self.selection
        if selection is None:
            self.preview.setText(self._missing_text())
            return
        book, sheet, cols = selection
        try:
            image = preview_image(book, sheet, cols, ptype.kind, PREVIEW_SIZE)
        except ValueError as error:
            self.preview.setText(str(error))
            return
        self.preview.setPixmap(QPixmap.fromImage(image))
